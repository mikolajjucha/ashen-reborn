#pragma once

#include "CoreMinimal.h"
#include "Components/PrimitiveComponent.h"
#include "Engine/World.h"
#include "EngineUtils.h"
#include "GameFramework/PlayerController.h"

namespace Ashen {

// Persistent Vulkan PSO cache save + incremental menu-time PSO precaching.
// Switches: RB_PSO_CACHE=0 disables saving VulkanPSO.cache,
//           RB_PSO_WARMUP=0 disables incremental component PrecachePSOs().
class FPsoWarmup {
 bool CacheOn=true,WarmupOn=true,Started=false,Submitted=false,SavedOnce=false;
 int32 DelayTicks=20;
 TArray<TWeakObjectPtr<UPrimitiveComponent>> Queue;
 int32 Cursor=0,Precached=0;
 double StartSec=0.,DoneSec=0.,WorkMs=0.;

public:
 void Init(){
  CacheOn=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_PSO_CACHE"))!=TEXT("0");
  WarmupOn=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_PSO_WARMUP"))!=TEXT("0");
 }
 void Begin(UWorld* W){
  if(Started||!WarmupOn||!W)return;
  Started=true;StartSec=FPlatformTime::Seconds();
  Queue.Reset();Cursor=0;Precached=0;WorkMs=0.;Submitted=false;
  for(TActorIterator<AActor> It(W);It;++It){
   AActor* A=*It;
   if(!A)continue;
   TInlineComponentArray<UPrimitiveComponent*> Comps(A);
   for(UPrimitiveComponent* C:Comps)if(C&&C->IsRegistered())Queue.Add(C);
  }
 }
 void Tick(UWorld* W,APlayerController* PC){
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
    Submitted=true;DoneSec=FPlatformTime::Seconds();
    UE_LOG(LogTemp,Display,TEXT("Reborn PSO warmup submitted comps=%d work_ms=%.1f"),Precached,WorkMs);
   }
  }
  if(CacheOn&&!SavedOnce&&PC&&((Submitted&&FPlatformTime::Seconds()-DoneSec>=1.5)||(!WarmupOn&&StartSec>0.&&FPlatformTime::Seconds()-StartSec>=3.0))){
   SavedOnce=true;
   PC->ConsoleCommand(TEXT("r.Vulkan.SavePipelineCache"));
   UE_LOG(LogTemp,Display,TEXT("Reborn PSO cache saved after warmup"));
  }else if(CacheOn&&!WarmupOn&&StartSec<=0.){
   StartSec=FPlatformTime::Seconds();
  }
 }
 void SaveOnExit(APlayerController* PC){
  if(!CacheOn||!PC)return;
  PC->ConsoleCommand(TEXT("r.Vulkan.SavePipelineCache"));
 }
};

} // namespace Ashen
