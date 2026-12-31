#pragma once
#include "Async/Async.h"
#include "ImageUtils.h"
#include "Engine/GameViewportClient.h"
#include "UnrealClient.h"
namespace Ashen {
struct FMarkWrite {
 FDelegateHandle Capture,Done;
 TArray<TFuture<void>> Jobs;
 void Detach(){
  UGameViewportClient::OnScreenshotCaptured().Remove(Capture);
  FScreenshotRequest::OnScreenshotRequestProcessed().Remove(Done);
  Capture.Reset();Done.Reset();
 }
 void Close(){Detach();for(auto& Job:Jobs)Job.Wait();Jobs.Reset();}
 void Request(const FString& Path){
  Jobs.RemoveAll([](const TFuture<void>& J){return J.IsReady();});
  auto& Delegate=UGameViewportClient::OnScreenshotCaptured();
  if(!Delegate.IsBound()&&Jobs.Num()<3&&FPlatformMisc::GetEnvironmentVariable(TEXT("RB_ASYNC_MARK"))!=TEXT("0")){
   Capture=Delegate.AddLambda([this,Path](int32 W,int32 H,const TArray<FColor>& Pixels){
    Jobs.Add(Async(EAsyncExecution::ThreadPool,[Path,W,H,Copy=Pixels](){
     TArray64<uint8> Encoded;
     FImageUtils::PNGCompressImageArray(W,H,Copy,Encoded);
     if(!Encoded.Num()||!FFileHelper::SaveArrayToFile(Encoded,*Path))
      UE_LOG(LogTemp,Error,TEXT("Ashen: failed to write %s"),*Path);
    }));
   });
   Done=FScreenshotRequest::OnScreenshotRequestProcessed().AddLambda([this](){Detach();});
  }
  FScreenshotRequest::RequestScreenshot(Path,false,false);
 }
};
}
