#pragma once

#include "CoreMinimal.h"
#include "Components/PrimitiveComponent.h"
#include "Engine/World.h"
#include "EngineUtils.h"
#include "GameFramework/PlayerController.h"
#include "PipelineStateCache.h"

namespace Ashen {

// The driver's disk cache works independently of UE component precaching.
class FPsoWarmup {
 bool CacheOn=true,WarmupOn=true,Started=false,Submitted=false,MenuSaved=false;
 int32 DelayTicks=20;
 TArray<TWeakObjectPtr<UPrimitiveComponent>> Queue;
 int32 Cursor=0,Precached=0;
 double WorkMs=0.;

public:
 void Init(){
  CacheOn=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_PSO_CACHE"))!=TEXT("0");
  WarmupOn=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_PSO_WARMUP"))!=TEXT("0");
  if(WarmupOn&&!PipelineStateCache::IsPSOPrecachingEnabled()){
   WarmupOn=false;
   UE_LOG(LogTemp,Display,TEXT("Reborn PSO component precaching unavailable, skipping component scan"));
  }
 }
 void Begin(UWorld* W){
  if(Started||!WarmupOn||!W)return;
  Started=true;
  Queue.Reset();Cursor=0;Precached=0;WorkMs=0.;Submitted=false;
  for(TActorIterator<AActor> It(W);It;++It){
   AActor* A=*It;
   if(!A)continue;
   TInlineComponentArray<UPrimitiveComponent*> Comps(A);
   for(UPrimitiveComponent* C:Comps)if(C&&C->IsRegistered())Queue.Add(C);
  }
 }
 void Tick(UWorld* W){
  if(!WarmupOn||Submitted)return;
  if(DelayTicks>0){--DelayTicks;return;}
  if(!Started)Begin(W);
  if(WarmupOn&&Started&&!Submitted){
   const double T0=FPlatformTime::Seconds();
   constexpr int32 Batch=24;
   for(int32 N=0;N<Batch&&Cursor<Queue.Num();++N){
    if(UPrimitiveComponent* C=Queue[Cursor++].Get()){
     C->PrecachePSOs();
     ++Precached;
    }
   }
   WorkMs+=(FPlatformTime::Seconds()-T0)*1000.;
   if(Cursor>=Queue.Num()){
    Submitted=true;
    UE_LOG(LogTemp,Display,TEXT("Reborn PSO component calls=%d work_ms=%.1f"),Precached,WorkMs);
   }
  }
 }
 // Only while the menu or the black loading curtain still covers the scene.
 void SaveCovered(APlayerController* PC,uint32 Map,bool Backdrop){
  if(!CacheOn||!PC||(Backdrop&&MenuSaved))return;
  if(Backdrop)MenuSaved=true;
  const double T0=FPlatformTime::Seconds();
  PC->ConsoleCommand(TEXT("r.Vulkan.SavePipelineCache"));
  UE_LOG(LogTemp,Display,TEXT("Reborn PSO cache request map=%u menu=%d save_ms=%.2f"),
   Map,int32(Backdrop),1000.*(FPlatformTime::Seconds()-T0));
 }
 void SaveOnExit(APlayerController* PC){
  // FVulkanDynamicRHI::Shutdown already saves when launched via ashen.
  if(!CacheOn||!PC||FParse::Param(FCommandLine::Get(),TEXT("savevulkanpsocacheonexit")))return;
  PC->ConsoleCommand(TEXT("r.Vulkan.SavePipelineCache"));
 }
};

} // namespace Ashen
