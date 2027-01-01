#pragma once
#include "Async/Async.h"
#include "Containers/Queue.h"
#include "Engine/GameViewportClient.h"
#include "Framework/Application/SlateApplication.h"
#include "HAL/FileManager.h"
#include "ImageUtils.h"
#include "Misc/FileHelper.h"
#include "Misc/Paths.h"
#include "Misc/ScopeLock.h"
#include "Rendering/SlateRenderer.h"
#include "RenderingThread.h"
#include "RHIGPUReadback.h"
#include "Slate/SlateViewportProvider.h"
#include "UnrealClient.h"
#include <time.h>

namespace Ashen {
struct FMarkWrite {
 struct FRequest {
  FString Path,Json;
  uint64 RequestedFrame=0,Frame=0,Pressed=0,Copy=0;
  uint32 Q=0;
  const TCHAR* Route=TEXT("gpu");
  const TCHAR* Error=nullptr;
 };
 struct FRead {
  FRequest Request;
  TUniquePtr<FRHIGPUTextureReadback> GPU;
  FIntPoint Size;
  EPixelFormat Format;
 };
 const bool AsyncReadback=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_MARK_READBACK"))!=TEXT("0");
 const bool AsyncLegacyPNG=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_ASYNC_MARK"))!=TEXT("0");
 FDelegateHandle ViewportRendered,LegacyCapture,LegacyDone;
 FViewport* GameViewport=nullptr;
 TOptional<FRequest> Armed,Legacy; // game thread
 TQueue<FRequest,EQueueMode::Spsc> Retries; // render thread -> game thread
 TArray<FRead,TInlineAllocator<3>> Reads; // render thread
 TArray<TFuture<void>> GameJobs,RenderJobs;
 TAtomic<int32> Queued{0};
 TAtomic<bool> UseLegacy{false};
 FCriticalSection MarkFiles;

 static uint64 Stamp(){
  timespec T;
  clock_gettime(CLOCK_MONOTONIC,&T);
  return uint64(T.tv_sec)*1000000000+T.tv_nsec;
 }
 void Bind(FViewport* Viewport){
  if(!AsyncReadback||!Viewport)return;
  GameViewport=Viewport;
  ViewportRendered=UGameViewportClient::OnViewportRendered().AddRaw(this,&FMarkWrite::Drawn);
 }
 void Service(uint32 Q){
  if(!FScreenshotRequest::IsScreenshotRequested()&&!Legacy.IsSet()){
   FRequest Retry;
   if(Retries.Dequeue(Retry)){
    Retry.Frame=GFrameCounter;Retry.Q=Q;
    RequestLegacy(MoveTemp(Retry));
   }
  }
 }
 bool Request(const FString& Path,FString Json,uint64 Pressed,uint32 Q){
  const bool GPU=GameViewport&&!UseLegacy.Load();
  if(Queued.Load()>=3||Armed.IsSet()||(!GPU&&(Legacy.IsSet()||FScreenshotRequest::IsScreenshotRequested())))return false;
  FRequest R{Path,MoveTemp(Json),GFrameCounter,GFrameCounter,Pressed,0,Q};
  ++Queued;
  if(GPU)Armed=MoveTemp(R);
  else RequestLegacy(MoveTemp(R));
  return true;
 }
 void Expire(){
  if(!Armed.IsSet()||Armed->Frame==GFrameCounter)return;
  Armed->Error=TEXT("no_viewport_draw");
  Write(GameJobs,MoveTemp(Armed.GetValue()));Armed.Reset();
 }
 void Retry(FRequest R,const TCHAR* Error){
  UE_LOG(LogTemp,Warning,TEXT("Ashen: mark %s switching to legacy capture (%s)"),*R.Path,Error);
  UseLegacy.Store(true);
  R.Route=TEXT("fallback");R.Error=Error;
  Retries.Enqueue(MoveTemp(R));
 }
 // FViewport::Draw broadcasts after the scene/canvas, just before Unreal's
 // blocking ProcessScreenShots. The texture is still available on the RT.
 void Drawn(FViewport* Viewport){
  if(Viewport!=GameViewport)return;
  Expire();
  if(!Armed.IsSet())return;
  FRequest Request=MoveTemp(Armed.GetValue());Armed.Reset();
  const TSharedPtr<SWindow> Window=GEngine->GameViewport->GetWindow();
  ISlateViewportProvider* Provider=Window.IsValid()?FSlateApplication::Get().GetRenderer()->GetViewportProvider(*Window):nullptr;
  const FIntPoint Extent=Viewport->GetRenderTargetTextureSizeXY();
  ENQUEUE_RENDER_COMMAND(CopyAshenMark)([this,Viewport,Provider,Extent,Request=MoveTemp(Request)](FRHICommandListImmediate& RHICmdList) mutable {
   FRHITexture* Target=Viewport->GetShaderResourceTexture().GetReference();
   if(!Target&&Provider)Target=Provider->GetBackBufferResource();
   Request.Copy=Stamp();
   if(!Target||Target->IsMultisampled()||Extent.X<=0||Extent.Y<=0||
      uint32(Extent.X)>Target->GetSizeX()||uint32(Extent.Y)>Target->GetSizeY()){
    Retry(MoveTemp(Request),TEXT("no_readable_surface"));return;
   }
   const EPixelFormat Format=Target->GetFormat();
   if(Format!=PF_B8G8R8A8&&Format!=PF_R8G8B8A8&&Format!=PF_A2B10G10R10){
    UE_LOG(LogTemp,Warning,TEXT("Ashen: mark GPU surface format=%s"),GetPixelFormatString(Format));
    Retry(MoveTemp(Request),TEXT("unsupported_format"));return;
   }
   FRead& R=Reads.Add_GetRef({MoveTemp(Request),MakeUnique<FRHIGPUTextureReadback>(TEXT("AshenMark")),Extent,Format});
   RHICmdList.Transition(FRHITransitionInfo(Target,ERHIAccess::Unknown,ERHIAccess::CopySrc));
   R.GPU->EnqueueCopy(RHICmdList,Target,FResolveRect(0,0,Extent.X,Extent.Y));
   RHICmdList.Transition(FRHITransitionInfo(Target,ERHIAccess::CopySrc,ERHIAccess::RTV));
  });
 }

 void Write(TArray<TFuture<void>>& Jobs,FRequest Request,TArray<FColor> Pixels={},FIntPoint Size=FIntPoint::ZeroValue,
            EPixelFormat Format=PF_Unknown,uint64 ReadAt=0,bool NativeOK=false){
  Jobs.RemoveAll([](const TFuture<void>& J){return J.IsReady();});
  Jobs.Add(Async(EAsyncExecution::ThreadPool,
   [this,Request=MoveTemp(Request),Pixels=MoveTemp(Pixels),Size,Format,ReadAt,NativeOK]() mutable {
    const uint64 EncodeAt=Stamp();
    if(Format==PF_R8G8B8A8)for(FColor& C:Pixels)Swap(C.R,C.B);
    if(Format==PF_A2B10G10R10)for(FColor& C:Pixels){
     uint32 Packed;
     FMemory::Memcpy(&Packed,&C,sizeof(Packed));
     C=FColor::MakeRequantizeFrom1010102(Packed&1023u,(Packed>>10)&1023u,(Packed>>20)&1023u,3u);
    }
    for(FColor& C:Pixels)C.A=255;
    TArray64<uint8> Encoded;
    FImageUtils::PNGCompressImageArray(Size.X,Size.Y,Pixels,Encoded);
    const uint64 PngAt=Stamp();
    const bool Ok=NativeOK||(Encoded.Num()&&FFileHelper::SaveArrayToFile(Encoded,*Request.Path));
    const uint64 WrittenAt=Stamp();
    const TCHAR* Error=Ok?TEXT("null"):Request.Error?Request.Error:TEXT("png_write");
    if(!Ok)UE_LOG(LogTemp,Error,TEXT("Ashen: failed to capture %s (%s)"),*Request.Path,Error);
    const FString Result=Ok?TEXT("true"):TEXT("false");
    const FString ErrorJson=Ok?TEXT("null"):FString::Printf(TEXT("\"%s\""),Error);
    const FString FormatName=GetPixelFormatString(Format);
    const FString Dir=FPaths::GetPath(Request.Path);
    Request.Json+=FString::Printf(TEXT(",\"ok\":%s,\"error\":%s,\"capture_frame\":%llu,\"capture_q\":%u,\"capture_path\":\"%s\"}\n"),
     *Result,*ErrorJson,Request.Frame,Request.Q,Request.Route);
    const FString Timing=FString::Printf(TEXT("{\"requested_frame\":%llu,\"frame\":%llu,\"capture_q\":%u,\"screenshot\":\"%s\",\"path\":\"%s\",\"format\":\"%s\",\"press_ns\":%llu,\"copy_ns\":%llu,\"read_ns\":%llu,\"encode_ns\":%llu,\"png_ns\":%llu,\"written_ns\":%llu,\"ok\":%s,\"error\":%s}\n"),
     Request.RequestedFrame,Request.Frame,Request.Q,*FPaths::GetCleanFilename(Request.Path),Request.Route,*FormatName,
     Request.Pressed,Request.Copy,ReadAt,EncodeAt,PngAt,WrittenAt,*Result,*ErrorJson);
    {
     FScopeLock Lock(&MarkFiles);
     const auto Append=[&Dir](const FString& Text,const TCHAR* Name){
      return FFileHelper::SaveStringToFile(Text,*(Dir/Name),FFileHelper::EEncodingOptions::ForceUTF8WithoutBOM,
                                          &IFileManager::Get(),FILEWRITE_Append);
     };
     const bool MarkSaved=Append(Request.Json,TEXT("marks.jsonl"));
     if(!Append(Timing,TEXT("marks-capture.jsonl"))||!MarkSaved)
      UE_LOG(LogTemp,Error,TEXT("Ashen: failed to write metadata for %s"),*Request.Path);
    }
    --Queued;
   }));
 }
 void Poll(){
  for(int32 I=0;I<Reads.Num();){
   FRead& R=Reads[I];
   if(!R.GPU->IsReady()){++I;continue;}
   int32 Pitch=0,Height=0;
   const FColor* Mapped=static_cast<const FColor*>(R.GPU->Lock(Pitch,&Height));
   TArray<FColor> Pixels;
   if(Mapped&&Pitch>=R.Size.X&&Height>=R.Size.Y){
    Pixels.SetNumUninitialized(R.Size.X*R.Size.Y);
    for(int32 Y=0;Y<R.Size.Y;++Y)
     FMemory::Memcpy(Pixels.GetData()+Y*R.Size.X,Mapped+Y*Pitch,R.Size.X*sizeof(FColor));
   }
   if(Mapped)R.GPU->Unlock();
   if(Pixels.IsEmpty())Retry(MoveTemp(R.Request),TEXT("readback_map"));
   else Write(RenderJobs,MoveTemp(R.Request),MoveTemp(Pixels),R.Size,R.Format,Stamp());
   Reads.RemoveAt(I);
  }
 }

 void RequestLegacy(FRequest R){
  if(R.Error==nullptr)R.Route=TEXT("legacy");
  R.Error=nullptr;R.Copy=Stamp();
  Legacy=MoveTemp(R);
  auto& Delegate=UGameViewportClient::OnScreenshotCaptured();
  if(AsyncLegacyPNG&&!Delegate.IsBound()){
   LegacyCapture=Delegate.AddLambda([this](int32 W,int32 H,const TArray<FColor>& Pixels){
    Write(GameJobs,MoveTemp(Legacy.GetValue()),Pixels,FIntPoint(W,H),PF_B8G8R8A8,Stamp());
    Legacy.Reset();
   });
  }
  LegacyDone=FScreenshotRequest::OnScreenshotRequestProcessed().AddLambda([this](){
   DetachLegacy();
   if(!Legacy.IsSet())return;
   const bool Ok=IFileManager::Get().FileSize(*Legacy->Path)>0;
   if(!Ok)Legacy->Error=TEXT("legacy_no_png");
   Write(GameJobs,MoveTemp(Legacy.GetValue()),{},FIntPoint::ZeroValue,PF_Unknown,Stamp(),Ok);
   Legacy.Reset();
  });
  FScreenshotRequest::RequestScreenshot(Legacy->Path,false,false);
 }
 void DetachLegacy(){
  UGameViewportClient::OnScreenshotCaptured().Remove(LegacyCapture);LegacyCapture.Reset();
  FScreenshotRequest::OnScreenshotRequestProcessed().Remove(LegacyDone);LegacyDone.Reset();
 }
 void Close(){
  if(ViewportRendered.IsValid()){
   UGameViewportClient::OnViewportRendered().Remove(ViewportRendered);ViewportRendered.Reset();
   if(Queued.Load()){
    // Only session shutdown may wait for a capture.
    ENQUEUE_RENDER_COMMAND(DrainAshenMarks)([this](FRHICommandListImmediate& RHICmdList){
     if(!Reads.IsEmpty())RHICmdList.SubmitAndBlockUntilGPUIdle();
     Poll();
     for(FRead& R:Reads){
      R.Request.Error=TEXT("readback_not_ready_on_exit");Write(RenderJobs,MoveTemp(R.Request));
     }
     Reads.Reset();
    });
    FlushRenderingCommands();
   }
   GameViewport=nullptr;
  }
  DetachLegacy();
  for(auto* Request:{&Armed,&Legacy})if(Request->IsSet()){
   Request->GetValue().Error=TEXT("exited_before_viewport_draw");
   Write(GameJobs,MoveTemp(Request->GetValue()));Request->Reset();
  }
  FRequest RetryRequest;
  while(Retries.Dequeue(RetryRequest)){
   RetryRequest.Error=TEXT("exited_before_fallback");Write(GameJobs,MoveTemp(RetryRequest));
  }
  for(auto* Jobs:{&GameJobs,&RenderJobs}){
   for(auto& Job:*Jobs)Job.Wait();
   Jobs->Reset();
  }
 }
};
}
