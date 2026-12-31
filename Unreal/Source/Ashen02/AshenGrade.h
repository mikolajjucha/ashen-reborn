#pragma once

#include "CoreMinimal.h"
#include "Components/ExponentialHeightFogComponent.h"
#include "Components/PointLightComponent.h"
#include "Engine/ExponentialHeightFog.h"
#include "Engine/PostProcessVolume.h"
#include "Engine/World.h"
#include "EngineUtils.h"
#include "HAL/IConsoleManager.h"
#include "HAL/PlatformMisc.h"

namespace Ashen {

// Light and picture of both maps: fixed tone curve with local exposure (no
// eye adaptation, so nothing pulses), softer lamps, thin
// volumetric fog and a little grain. Lamp colours and intensities stay.
// RB_LOOK=0 keeps the old picture; RB_LOOK_<NAME> overrides one value.
// (AshenLook.h is something else: the camera input predictor.)
class FLook {
 bool Active=false;
 TWeakObjectPtr<UExponentialHeightFogComponent> Fog;
 FLinearColor Blue=FLinearColor::Black;
 int32 Shown=0;

 static float Setting(const TCHAR* Name,float Default){
  const FString V=FPlatformMisc::GetEnvironmentVariable(Name);
  return V.IsEmpty()?Default:FCString::Atof(*V);
 }
 static void Console(const TCHAR* Name,float Value){
  if(IConsoleVariable* V=IConsoleManager::Get().FindConsoleVariable(Name))
   V->Set(*FString::SanitizeFloat(Value),ECVF_SetByCode);
 }

 static void Grade(UWorld* W){
  auto* Volume=W->SpawnActor<APostProcessVolume>();
  if(!Volume)return;
  Volume->bUnbound=true;Volume->Priority=10.f;
  FPostProcessSettings& S=Volume->Settings;
#define LOOK(Field,Value) S.bOverride_##Field=true;S.Field=(Value)
  // Compresses lit areas and lifts dark corners per pixel neighbourhood.
  LOOK(LocalExposureHighlightContrastScale,Setting(TEXT("RB_LOOK_HIGHLIGHT"),.53f));
  LOOK(LocalExposureShadowContrastScale,Setting(TEXT("RB_LOOK_SHADOW"),.9f));
  LOOK(LocalExposureDetailStrength,Setting(TEXT("RB_LOOK_DETAIL"),1.08f));
  LOOK(AutoExposureBias,Setting(TEXT("RB_LOOK_EXPOSURE"),-.5f));
  // Film curve with a longer shoulder than the default 0.26 / 0.88.
  LOOK(FilmSlope,Setting(TEXT("RB_LOOK_SLOPE"),.84f));
  LOOK(FilmShoulder,Setting(TEXT("RB_LOOK_SHOULDER"),.42f));
  LOOK(FilmToe,Setting(TEXT("RB_LOOK_TOE"),.55f));
  LOOK(BloomIntensity,Setting(TEXT("RB_LOOK_BLOOM"),1.f));
  LOOK(LumenAmbientOcclusionIntensity,1.f);
  LOOK(LumenFinalGatherQuality,Setting(TEXT("RB_LOOK_GI"),1.f));
  LOOK(MotionBlurAmount,0.f);
  LOOK(SceneFringeIntensity,0.f);
  LOOK(FilmGrainIntensity,Setting(TEXT("RB_LOOK_GRAIN"),.1f));
#undef LOOK
 }

 void Haze(UWorld* W){
  const float Scale=Setting(TEXT("RB_LOOK_FOG"),.2f);
  if(Scale<=0.f)return;
  // Only the volumetric switches: AshenSky owns density and colour per map.
  for(TActorIterator<AExponentialHeightFog> It(W);It;++It){
   auto* F=It->GetComponent();
   F->SetVolumetricFog(true);
   F->SetVolumetricFogExtinctionScale(Scale);
   F->SetVolumetricFogScatteringDistribution(.35f);
   F->SetVolumetricFogDistance(3000.f);
   // The volume drops the flat fog colour; give the far dark its blue back.
   Fog=F;
   Blue=F->FogInscatteringLuminance*Setting(TEXT("RB_LOOK_BLUE"),.35f);
   F->SetVolumetricFogEmissive(Blue);
  }
 }

public:
 bool IsActive() const{return Active;}

 // Call once, after the shared height fog exists.
 void Load(UWorld* W){
  if(!W||Active||Setting(TEXT("RB_LOOK"),1.f)==0.f)return;
  Active=true;
  // Bigger sources need more shadow rays to stay smooth.
  Console(TEXT("r.Shadow.Virtual.SMRT.RayCountLocal"),Setting(TEXT("RB_LOOK_RAYS"),8.f));
  Console(TEXT("r.Shadow.Virtual.SMRT.SamplesPerRayLocal"),4.f);
  Console(TEXT("r.ContactShadows"),1.f);
  Grade(W);
  Haze(W);
  UE_LOG(LogTemp,Display,TEXT("Look on"));
 }

 // Call after AshenSky switched maps. L01_A's own fog starts 25 m away, so
 // the near glow of L00 would veil it.
 void Map(int32 Index){
  if(!Active||Index==Shown)return;
  Shown=Index;
  if(auto* F=Fog.Get())F->SetVolumetricFogEmissive(Index==0?Blue:FLinearColor::Black);
 }

 // The map's own lamps, after their intensity and colour are set.
 void Soften(const TArray<UPointLightComponent*>& Lamps){
  if(!Active)return;
  const float Radius=Setting(TEXT("RB_LOOK_SOURCE"),48.f);
  const float Soft=Setting(TEXT("RB_LOOK_SOFT"),24.f);
  const float Contact=Setting(TEXT("RB_LOOK_CONTACT"),0.f);
  const float Glow=Setting(TEXT("RB_LOOK_GLOW"),.8f);
  for(UPointLightComponent* C:Lamps){
   if(!C)continue;
   C->SetSourceRadius(Radius);
   C->SetSoftSourceRadius(Soft);
   C->SetVolumetricScatteringIntensity(Glow);
   if(C->CastShadows&&Contact>0.f){
    // Off by default: the traces (cm) outlined lamps and dithered edges.
    C->ContactShadowLengthInWS=true;
    C->ContactShadowLength=Contact;
    C->MarkRenderStateDirty();
   }
  }
 }
};

} // namespace Ashen
