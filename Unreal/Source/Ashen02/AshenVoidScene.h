#pragma once

// Light of a scene played in the void: Source shows a figure in front of a
// black sky and nothing of the level (SC01 flag 4, AshenScenes.h hides it).
// The everyday picture is wrong there: the eye adapts to the empty frame, the
// fog of the map turns black into grey and the fill at the camera flattens the
// face. So for the length of such a scene, on any map: a fixed exposure, no
// fog, no even light, none of the level's lamps, and two lamps that cast
// shadows, placed against the camera where the game's own stand in such a room
// (L00, entities 1690519 and 1690524): a short key from the side, which the
// figure walks into, and a cool rim from behind on the other side.
// RB_VOID_SCENE=0 keeps the everyday light; RB_VOID_<NAME> tunes.

#include "CoreMinimal.h"
#include "Components/LightComponentBase.h"
#include "Components/PointLightComponent.h"
#include "Components/SpotLightComponent.h"
#include "Engine/Engine.h"
#include "Engine/GameViewportClient.h"
#include "Engine/PointLight.h"
#include "Engine/PostProcessVolume.h"
#include "Engine/SpotLight.h"
#include "Engine/World.h"
#include "EngineUtils.h"
#include "HAL/PlatformMisc.h"

namespace Ashen {

class FVoidScene {
 TWeakObjectPtr<APostProcessVolume> Picture;
 TWeakObjectPtr<APointLight> Key;
 TWeakObjectPtr<ASpotLight> Rim;
 TArray<TWeakObjectPtr<ULightComponentBase>> Dark;
 double Again=0.;
 bool On=false,Fog=true,Haze=true,Air=true,Sky=true;

 static float Setting(const TCHAR* Name,float Default){
  const FString V=FPlatformMisc::GetEnvironmentVariable(Name);
  return V.IsEmpty()?Default:FCString::Atof(*V);
 }
 static void Lamp(UPointLightComponent* C,float Candela,float Reach,float Size,const FLinearColor& Colour){
  C->SetMobility(EComponentMobility::Movable);
  C->SetIntensityUnits(ELightUnits::Candelas);C->SetIntensity(Candela);
  C->SetAttenuationRadius(Reach);C->SetSourceRadius(Size);C->SetSoftSourceRadius(0.f);
  C->SetLightColor(Colour);C->SetCastShadows(true);
  C->SetIndirectLightingIntensity(0.f);C->SetVolumetricScatteringIntensity(0.f);
  // Every channel: figures (0 and 2) and whatever they carry.
  C->SetLightingChannels(true,true,true);
 }
 void Build(UWorld* W){
  if(!Key.IsValid())if(auto* A=W->SpawnActor<APointLight>()){
   Key=A;Lamp(CastChecked<UPointLightComponent>(A->GetLightComponent()),Setting(TEXT("RB_VOID_KEY"),14.f),
    Setting(TEXT("RB_VOID_REACH"),400.f),7.f,FLinearColor(1.f,.86f,.70f));
  }
  if(!Rim.IsValid())if(auto* A=W->SpawnActor<ASpotLight>()){
   Rim=A;auto* C=CastChecked<USpotLightComponent>(A->GetLightComponent());
   Lamp(C,Setting(TEXT("RB_VOID_RIM"),22.f),700.f,10.f,FLinearColor(.50f,.60f,1.f));
   C->SetInnerConeAngle(30.f);C->SetOuterConeAngle(55.f);
  }
  if(!Picture.IsValid())if(auto* V=W->SpawnActor<APostProcessVolume>()){
   Picture=V;
   // Above the everyday picture (10) and Dark Vision (20).
   V->bUnbound=true;V->Priority=30.f;
   FPostProcessSettings& S=V->Settings;
#define VOID_SET(Field,Value) S.bOverride_##Field=true;S.Field=(Value)
   VOID_SET(AutoExposureMethod,AEM_Manual);
   VOID_SET(AutoExposureApplyPhysicalCameraExposure,0);
   VOID_SET(AutoExposureBias,Setting(TEXT("RB_VOID_EXPOSURE"),0.f));
   VOID_SET(AutoExposureBiasCurve,nullptr);
   VOID_SET(LocalExposureHighlightContrastScale,1.f);
   VOID_SET(LocalExposureShadowContrastScale,1.f);
   VOID_SET(LocalExposureDetailStrength,1.f);
   VOID_SET(BloomIntensity,Setting(TEXT("RB_VOID_BLOOM"),.12f));
   VOID_SET(AmbientCubemapIntensity,0.f);
   VOID_SET(FilmGrainIntensity,0.f);
   VOID_SET(ColorGainShadows,FVector4(1.,1.,1.,1.));
   VOID_SET(ColorGainHighlights,FVector4(1.,1.,1.,1.));
#undef VOID_SET
  }
 }

 void Darken(UWorld* W){
  Again=FPlatformTime::Seconds()+.5;
  for(TActorIterator<AActor> It(W);It;++It){
   if(*It==Key.Get()||*It==Rim.Get())continue;
   TInlineComponentArray<ULightComponentBase*> Parts(*It);
   for(auto* C:Parts)if(!C->bHiddenInGame){C->SetHiddenInGame(true);Dark.Add(C);}
  }
 }

public:
 // Every live frame after AshenScenes.h. Want: the level is hidden. Returns
 // true in the frame of a change.
 bool Tick(UWorld* W,const FTransform& Camera,bool Want){
  static const bool Allowed=Setting(TEXT("RB_VOID_SCENE"),1.f)!=0.f;
  Want=Want&&Allowed&&W;
  if(Want!=On){if(Want)Begin(W,Camera);else End();return true;}
  // The map goes on loading behind the scene and brings lamps of its own.
  if(On&&FPlatformTime::Seconds()>Again)Darken(W);
  return false;
 }
 int32 Darkened() const{return Dark.Num();}
 void Begin(UWorld* W,const FTransform& Camera){
  On=true;
  Build(W);
  Darken(W);
  // Level: only the heading of the camera, so a tilted shot keeps its lamps up.
  const FTransform At(FRotator(0.f,Camera.Rotator().Yaw,0.f),Camera.GetLocation());
  if(auto* A=Key.Get()){
   A->SetActorLocation(At.TransformPosition(FVector(Setting(TEXT("RB_VOID_KEY_X"),7.f),Setting(TEXT("RB_VOID_KEY_Y"),115.f),Setting(TEXT("RB_VOID_KEY_Z"),22.f))));
   A->GetLightComponent()->SetVisibility(true);
  }
  if(auto* A=Rim.Get()){
   const FVector From=At.TransformPosition(FVector(330.f,-85.f,60.f)),To=At.TransformPosition(FVector(130.f,20.f,-10.f));
   A->SetActorLocationAndRotation(From,(To-From).Rotation());
   A->GetLightComponent()->SetVisibility(true);
  }
  if(auto* V=Picture.Get()){V->bEnabled=true;V->BlendWeight=1.f;}
  if(GEngine&&GEngine->GameViewport){
   FEngineShowFlags& F=GEngine->GameViewport->EngineShowFlags;
   Fog=F.Fog;Haze=F.VolumetricFog;Air=F.Atmosphere;Sky=F.SkyLighting;
   F.SetFog(false);F.SetVolumetricFog(false);F.SetAtmosphere(false);F.SetSkyLighting(false);
  }
 }
 void End(){
  if(!On)return;
  On=false;
  for(const auto& C:Dark)if(C.IsValid())C->SetHiddenInGame(false);
  Dark.Reset();
  if(auto* A=Key.Get())A->GetLightComponent()->SetVisibility(false);
  if(auto* A=Rim.Get())A->GetLightComponent()->SetVisibility(false);
  if(auto* V=Picture.Get()){V->bEnabled=false;V->BlendWeight=0.f;}
  if(GEngine&&GEngine->GameViewport){
   FEngineShowFlags& F=GEngine->GameViewport->EngineShowFlags;
   F.SetFog(Fog);F.SetVolumetricFog(Haze);F.SetAtmosphere(Air);F.SetSkyLighting(Sky);
  }
 }
};

} // namespace Ashen
