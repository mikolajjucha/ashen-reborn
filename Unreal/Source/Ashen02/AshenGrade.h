#pragma once

#include "CoreMinimal.h"
#include "Components/ExponentialHeightFogComponent.h"
#include "Components/PointLightComponent.h"
#include "Dom/JsonObject.h"
#include "Misc/FileHelper.h"
#include "Misc/Paths.h"
#include "Serialization/JsonSerializer.h"
#include "Engine/ExponentialHeightFog.h"
#include "Engine/PostProcessVolume.h"
#include "Camera/PlayerCameraManager.h"
#include "Curves/CurveFloat.h"
#include "Engine/TextureCube.h"
#include "Engine/World.h"
#include "EngineUtils.h"
#include "GameFramework/PlayerController.h"
#include "HAL/IConsoleManager.h"
#include "HAL/PlatformMisc.h"
#include "AshenL01Lights.h"
#include "AshenLightLib.h"

namespace Ashen {

// Light and picture of every map, one model for all: the same tone curve and the
// same rule of exposure. The eye adapts to a part of the brightness in view
// ("eye" in patterns.json), so a dark corner opens, a white wall calms down and
// a night stays darker than a day. The only thing taken from the map is the
// strength of its own sun or moon (light_environment). RB_EYE=0 is a fixed
// exposure. Softer lamps, thin volumetric fog and a little grain. Lamp colours and intensities stay.
// RB_LOOK=0 keeps the old picture; RB_LOOK_<NAME> overrides one value.
// (AshenLook.h is something else: the camera input predictor.)
class FLook {
 bool Active=false;
 TWeakObjectPtr<UExponentialHeightFogComponent> Fog;
 FLinearColor Far=FLinearColor::Black;
 int32 Shown=0;
 TWeakObjectPtr<APostProcessVolume> Picture;
 float Dark=-1.f;
 double Settle=0.;
 float SunSeen=-2.f;
 bool Quick=false;

 static float Setting(const TCHAR* Name,float Default){
  const FString V=FPlatformMisc::GetEnvironmentVariable(Name);
  return V.IsEmpty()?Default:FCString::Atof(*V);
 }
 static void Console(const TCHAR* Name,float Value){
  if(IConsoleVariable* V=IConsoleManager::Get().FindConsoleVariable(Name))
   V->Set(*FString::SanitizeFloat(Value),ECVF_SetByCode);
 }

 void Grade(UWorld* W){
  auto* Volume=W->SpawnActor<APostProcessVolume>();
  if(!Volume)return;
  Volume->bUnbound=true;Volume->Priority=10.f;Picture=Volume;
  FPostProcessSettings& S=Volume->Settings;
#define LOOK(Field,Value) S.bOverride_##Field=true;S.Field=(Value)
  // Compresses lit areas and lifts dark corners per pixel neighbourhood.
  LOOK(LocalExposureHighlightContrastScale,Setting(TEXT("RB_LOOK_HIGHLIGHT"),.6f));
  LOOK(LocalExposureShadowContrastScale,Setting(TEXT("RB_LOOK_SHADOW"),.8f));
  LOOK(LocalExposureDetailStrength,Setting(TEXT("RB_LOOK_DETAIL"),1.08f));
  LOOK(AutoExposureBias,Setting(TEXT("RB_LOOK_EXPOSURE"),-.5f));
  // Film curve with a longer shoulder than the default 0.26 / 0.88.
  LOOK(FilmSlope,Setting(TEXT("RB_LOOK_SLOPE"),.84f));
  LOOK(FilmShoulder,Setting(TEXT("RB_LOOK_SHOULDER"),.42f));
  LOOK(FilmToe,Setting(TEXT("RB_LOOK_TOE"),.5f));
  LOOK(BloomIntensity,Setting(TEXT("RB_LOOK_BLOOM"),1.f));
  LOOK(LumenAmbientOcclusionIntensity,1.f);
  LOOK(LumenFinalGatherQuality,Setting(TEXT("RB_LOOK_GI"),1.f));
  LOOK(MotionBlurAmount,0.f);
  LOOK(SceneFringeIntensity,0.f);
  LOOK(FilmGrainIntensity,Setting(TEXT("RB_LOOK_GRAIN"),.1f));
  if(FLightLib::Directed()){
   LOOK(ColorGainShadows,FVector4(.79f,.93f,1.20f,1.f));
   LOOK(ColorCorrectionShadowsMax,.18f);
   LOOK(ColorGainHighlights,FVector4(1.09f,1.f,.88f,1.f));
   LOOK(ColorContrast,FVector4(1.f,1.f,1.f,1.06f));
  }
#undef LOOK
  S.AmbientCubemap=LoadObject<UTextureCube>(nullptr,TEXT("/Engine/EngineResources/GrayLightTextureCube.GrayLightTextureCube"),nullptr,LOAD_NoWarn);
  Shade(0.f);
 }

 // L00: the corridor where the game teaches Dark Vision. Its lightmaps are zero
 // from wall to wall (x 576..1150, y -2200..-1380), so it keeps the older, black
 // picture. 1 inside, 0 from 130 units outside. RB_DARK_ROOM=0 lights it too.
 static float DarkRoom(const FVector& Camera){
  const FBox Room(FVector(560,-2190,60),FVector(1160,-1380,620));
  const FVector Eye(Camera.X/2.54+1408.,320.-Camera.Y/2.54,Camera.Z/2.54-416.);
  return 1.f-FMath::SmoothStep(0.f,130.f,float(FMath::Sqrt(Room.ComputeSquaredDistanceToPoint(Eye))));
 }
 // Keep=1: inside the corridor of Dark Vision, no trace of even light.
 void Shade(float Keep){
  auto* V=Picture.Get();
  if(!V)return;
  Dark=Keep;
  // Even light on surfaces only (times their own colour), the same on every map.
  if(V->Settings.AmbientCubemap){
   V->Settings.bOverride_AmbientCubemapIntensity=true;
   // Maps without a sun of their own (crypts) have no sky to fill their corners.
   const bool Crypt=FLightLib::Get().Sunless(Shown);
   const float Level=FLightLib::Directed()?(Crypt?.18f:.006f):(Crypt?Eye(TEXT("crypt"),TEXT("RB_EYE_CRYPT"),.3f):.08f);
   V->Settings.AmbientCubemapIntensity=Setting(TEXT("RB_LOOK_AMBIENT"),Level)*(1.f-Keep);
  }
  Limits();
 }
 static float Eye(const TCHAR* Key,const TCHAR* Name,float Old){
  const FString V=FPlatformMisc::GetEnvironmentVariable(Name);
  return V.IsEmpty()?FLightLib::Number(FLightLib::Get().Section(TEXT("eye")),Key,Old):FCString::Atof(*V);
 }
 // log2(exposure) = base - share*(EV-pivot): share 0 is a fixed exposure, 1 makes
 // every view equally bright. Weak suns (moons) lower the base.
 void Limits(){
  auto* V=Picture.Get();
  static const bool On=Setting(TEXT("RB_EYE"),1.f)!=0.f;
  if(!V||!On)return;
  FPostProcessSettings& S=V->Settings;
  const float Share=FMath::Clamp(Eye(TEXT("share"),TEXT("RB_EYE_SHARE"),.6f),0.f,1.f),Pivot=Eye(TEXT("pivot"),TEXT("RB_EYE_PIVOT"),-2.4f);
  const float Night=Eye(TEXT("night"),TEXT("RB_EYE_NIGHT"),.25f)*FLightLib::Get().Dim(Shown);
  UCurveFloat* C=NewObject<UCurveFloat>(V);
  for(const float EV:{-10.f,20.f})C->FloatCurve.AddKey(EV,(1.f-Share)*EV+Share*Pivot-Night);
  S.bOverride_AutoExposureBiasCurve=true;S.AutoExposureBiasCurve=C;
  S.bOverride_AutoExposureMethod=true;S.AutoExposureMethod=AEM_Histogram;
  // The corridor of Dark Vision may not open up by itself.
  S.bOverride_AutoExposureMinBrightness=true;S.AutoExposureMinBrightness=FMath::Lerp(Eye(TEXT("min"),TEXT("RB_EYE_MIN"),-4.f),Pivot,FMath::Max(Dark,0.f));
  S.bOverride_AutoExposureMaxBrightness=true;S.AutoExposureMaxBrightness=Eye(TEXT("max"),TEXT("RB_EYE_MAX"),4.f);
  S.bOverride_AutoExposureLowPercent=true;S.AutoExposureLowPercent=Eye(TEXT("low"),TEXT("RB_EYE_LOW"),30.f);
  S.bOverride_AutoExposureHighPercent=true;S.AutoExposureHighPercent=Eye(TEXT("high"),TEXT("RB_EYE_HIGH"),95.f);
  Speed(Quick);
 }
 void Speed(bool Now){
  Quick=Now;
  if(auto* V=Picture.Get()){
   FPostProcessSettings& S=V->Settings;
   S.bOverride_AutoExposureSpeedUp=S.bOverride_AutoExposureSpeedDown=true;
   S.AutoExposureSpeedUp=Now?30.f:Eye(TEXT("up"),TEXT("RB_EYE_UP"),2.f);S.AutoExposureSpeedDown=Now?30.f:Eye(TEXT("down"),TEXT("RB_EYE_DOWN"),1.2f);
  }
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
   // The volume drops the flat fog colour. The game's own shadows are neutral
   // (about 5500 K), so the far dark gets a faint stone grey, not navy.
   // RB_LOOK_BLUE=0.35 with RB_LOOK_HAZE=0 is the older blue picture.
   Fog=F;
   Far=F->FogInscatteringLuminance*Setting(TEXT("RB_LOOK_BLUE"),0.f)+
    FLinearColor(.36f,.36f,.31f)*Setting(TEXT("RB_LOOK_HAZE"),.12f);
   F->SetVolumetricFogEmissive(Far);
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
  UE_LOG(LogTemp,Display,TEXT("Look on HWRT=%d inline=%d MegaLights=%d directed=%d"),
   int32(IsRayTracingEnabled()),int32(GRHISupportsInlineRayTracing),int32(FLightLib::Mega()),int32(FLightLib::Directed()));
 }

 // Call after AshenSky switched maps. L01_A's own fog starts 25 m away, so
 // the near glow of L00 would veil it.
 void Map(int32 Index){
  if(!Active)return;
  FLightLib::Get().HangTick(Index);
  if(auto* V=Picture.Get())if(const auto* Player=V->GetWorld()->GetFirstPlayerController();Player&&Player->PlayerCameraManager)
   FLightLib::Get().Windows(V->GetWorld(),Index,Player->PlayerCameraManager->GetCameraLocation());
  if(Index==0)if(auto* V=Picture.Get()){
   static const bool Room=Setting(TEXT("RB_DARK_ROOM"),1.f)!=0.f;
   const auto* Player=Room?V->GetWorld()->GetFirstPlayerController():nullptr;
   const float Keep=Player&&Player->PlayerCameraManager?DarkRoom(Player->PlayerCameraManager->GetCameraLocation()):0.f;
   if(Shown==0&&Keep!=Dark)Shade(Keep);
  }
  const double Now=FPlatformTime::Seconds();
  if(Quick&&Now>Settle)Speed(false);
  // The sun of a map may be read after the map is shown.
  const float Sun=FLightLib::Get().Sunless(Index)?-1.f:FLightLib::Get().Dim(Index);
  const bool Late=Sun!=SunSeen;
  SunSeen=Sun;
  if(FLightLib::Directed()&&(Index!=Shown||Late)){
   const bool Day=DayMap(Index),Night=!Day&&Sun>=0.f;
   if(auto* V=Picture.Get())V->Settings.FilmToe=Setting(TEXT("RB_LOOK_TOE"),Night?.405f:.44f);
   if(auto* F=Fog.Get()){
    F->SetVolumetricFogExtinctionScale(Day?.12f:Night?Setting(TEXT("RB_LOOK_FOG"),.39f):.2f);
    F->SetVolumetricFogStartDistance(Night?600.f:0.f);
    F->SetVolumetricFogNearFadeInDistance(Night?500.f:0.f);
   }
  }
  if(Index==Shown&&Settle>0.){if(Late)Shade(FMath::Max(Dark,0.f));return;}
  Shown=Index;
  // The console line of the host switched the adaptation off; same priority here.
  static const bool On=Setting(TEXT("RB_EYE"),1.f)!=0.f;
  if(On)if(IConsoleVariable* V=IConsoleManager::Get().FindConsoleVariable(TEXT("r.EyeAdaptationQuality")))V->Set(TEXT("2"),ECVF_SetByConsole);
  // A new map is seen at once at its own exposure.
  Settle=Now+1.5;Quick=true;
  if(auto* F=Fog.Get()){
   F->SetVolumetricFogEmissive(Index==0?Far:FLinearColor::Black);
  }
  Shade(0.f);
 }

 // In-scatter of a light with no visible source: it shows as a ball of light
 // hanging in the fog. RB_LOOK_GLOW_FILL=0.8 brings those back.
 float FillGlow() const{return Active?Setting(TEXT("RB_LOOK_GLOW_FILL"),0.f):1.f;}

private:
 // A visible source in Source units: a point, or the segment of a spotlight beam.
 struct FVisible {FVector A,B;};

 static FVector ToWorld(double X,double Y,double Z){return FVector(X-1408.,320.-Y,Z+416.)*2.54;}
 static bool Read(const FString& Path,TSharedPtr<FJsonObject>& Root){
  FString Json;
  return FFileHelper::LoadFileToString(Json,*Path)&&
   FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Json),Root)&&Root.IsValid();
 }
 static bool Triple(const TArray<TSharedPtr<FJsonValue>>& V,FVector& Out){
  if(V.Num()!=3)return false;
  Out=FVector(V[0]->AsNumber(),V[1]->AsNumber(),V[2]->AsNumber());return true;
 }
 static bool Field(const TSharedPtr<FJsonObject>& O,const TCHAR* Key,FVector& Out){
  const TArray<TSharedPtr<FJsonValue>>* V=nullptr;
  return O.IsValid()&&O->TryGetArrayField(Key,V)&&Triple(*V,Out);
 }

 // Everything the player can see shining on one map: flames and glow sprites
 // (Fire), lamp props (L00 only), spotlight beams and sprites of AshenFx.
 static TArray<FVisible> Sources(int32 Map){
  TArray<FVisible> Out;
  const FString Base=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_BASE"));
  TSharedPtr<FJsonObject> Root;const TArray<TSharedPtr<FJsonValue>>* Rows=nullptr;FVector P,Q;
  if(Read(Base/TEXT("Fire/fire.json"),Root)&&Root->TryGetArrayField(TEXT("maps"),Rows))
   for(const auto& Entry:*Rows){
    const auto O=Entry->AsObject();const TArray<TSharedPtr<FJsonValue>>* Items=nullptr;
    if(!O.IsValid()||int32(O->GetNumberField(TEXT("index")))!=Map||!O->TryGetArrayField(TEXT("rows"),Items))continue;
    for(const auto& Item:*Items)if(Field(Item->AsObject(),TEXT("origin"),P)){
     const FVector At=ToWorld(P.X,P.Y,P.Z);Out.Add({At,At});
    }
   }
  if(Map!=0)return Out;
  const TSharedPtr<FJsonObject>* Paths=nullptr;
  if(Read(Base/TEXT("props.json"),Root)&&Root->TryGetObjectField(TEXT("paths"),Paths)&&
     Root->TryGetArrayField(TEXT("inst"),Rows)){
   TSet<FString> Lamps;
   for(const auto& Pair:(*Paths)->Values){
    const FString Model(*Pair.Key);
    if((Model.Contains(TEXT("lightsrc/"))&&!Model.Contains(TEXT("steam")))||
       Model.Contains(TEXT("firecamp"))||Model.Contains(TEXT("candlestick")))Lamps.Add(Pair.Value->AsString());
   }
   for(const auto& Row:*Rows){
    const TArray<TSharedPtr<FJsonValue>>* Cells=nullptr;const TArray<TSharedPtr<FJsonValue>>* Pos=nullptr;
    if(Row->TryGetArray(Cells)&&Cells->Num()>1&&Lamps.Contains((*Cells)[0]->AsString())&&
       (*Cells)[1]->TryGetArray(Pos)&&Triple(*Pos,P)){
     const FVector At=ToWorld(P.X,P.Y,P.Z);Out.Add({At,At});
    }
   }
  }
  // AshenFx data is already in world centimetres.
  if(FPlatformMisc::GetEnvironmentVariable(TEXT("RB_FX"))!=TEXT("0")&&Read(Base/TEXT("L00Fx/fx.json"),Root)){
   if(Root->TryGetArrayField(TEXT("beams"),Rows))for(const auto& Row:*Rows)
    if(Field(Row->AsObject(),TEXT("start"),P)&&Field(Row->AsObject(),TEXT("end"),Q))Out.Add({P,Q});
   if(Root->TryGetArrayField(TEXT("sprites"),Rows))for(const auto& Row:*Rows){
    const auto O=Row->AsObject();FString Kind;
    if(O.IsValid()&&O->TryGetStringField(TEXT("kind"),Kind)&&Kind!=TEXT("glint")&&Field(O,TEXT("pos"),P))Out.Add({P,P});
   }
  }
  return Out;
 }

public:
 // The map's own lamps, after their intensity and colour are set. Only a lamp
 // next to something visibly shining keeps its halo in the fog.
 void Soften(TArray<UPointLightComponent*>& Lamps,int32 Map){
  if(!Active)return;
  // Daylight can drown the old 108 cd fire lights. Large burning areas without
  // a nearby lamp get one soft source per cluster, anchored to actual env_fire.
  if(FLightLib::Directed()&&DayMap(Map)&&Picture.IsValid()){
   TArray<FVector> LitFires;
   for(const FVector& P:FLightLib::Get().Hearths(Map)){
    const FVector At=ToWorld(P.X,P.Y,P.Z)+FVector(0,0,105);
    if(LitFires.ContainsByPredicate([&](const FVector& Q){return FVector::DistSquared(At,Q)<400.*400.;}))continue;
    UPointLightComponent* Bulb=nullptr;
    for(auto* Lamp:Lamps)if(Lamp&&!Lamp->IsA<USpotLightComponent>()&&Lamp->GetLightColor().B<.2f&&
      FVector::DistSquared(At,Lamp->GetComponentLocation())<235.*235.){Bulb=Lamp;break;}
    if(!Bulb){
     auto* A=Picture->GetWorld()->SpawnActor<APointLight>(At,FRotator::ZeroRotator);
     if(!A)continue;
     Bulb=CastChecked<UPointLightComponent>(A->GetLightComponent());
     Bulb->SetMobility(EComponentMobility::Movable);Bulb->SetVisibility(false);
     // SetIntensityUnits does not convert the default 5000 unitless units.
     Bulb->SetIntensityUnits(ELightUnits::Candelas);Bulb->SetIntensity(370.f);
     Bulb->SetAttenuationRadius(950.f);
     Bulb->SetLightColor(FLinearColor(1.f,.31f,.064f));
     Bulb->MaxDrawDistance=6000.f;Bulb->MaxDistanceFadeRange=1000.f;
     Lamps.Add(Bulb);
    }
    Bulb->SetCastShadows(true);Bulb->SetIntensity(FMath::Max(Bulb->Intensity,185.f));
    Bulb->SetAttenuationRadius(FMath::Max(Bulb->AttenuationRadius,950.f));
    LitFires.Add(At);
   }
   UE_LOG(LogTemp,Display,TEXT("Daylight hearth groups=%d"),LitFires.Num());
  }
  const float Radius=Setting(TEXT("RB_LOOK_SOURCE"),48.f);
  const float Soft=Setting(TEXT("RB_LOOK_SOFT"),24.f);
  const float Contact=Setting(TEXT("RB_LOOK_CONTACT"),0.f);
  const float Glow=FLightLib::Directed()&&DayMap(Map)?.68f:Setting(TEXT("RB_LOOK_GLOW"),.8f);
  const float Reach=Setting(TEXT("RB_LOOK_GLOW_REACH"),150.f);
  const TArray<FVisible> Shining=Sources(Map);
  int32 Lit=0;
  for(UPointLightComponent* C:Lamps){
   if(!C)continue;
   const FVector At=C->GetComponentLocation();
   // Without any source list (missing data) the old look stays.
   bool Seen=Shining.IsEmpty();
   for(const FVisible& S:Shining)
    if(FVector::DistSquared(At,FMath::ClosestPointOnSegment(At,S.A,S.B))<FMath::Square(double(Reach))){Seen=true;break;}
   Lit+=Seen;
   if(FLightLib::Mega()){
    C->SetCastShadows(true);
    C->SetCastVolumetricShadow(true);
   }
   C->SetSourceRadius(Radius);
   C->SetSoftSourceRadius(Soft);
   C->SetVolumetricScatteringIntensity(Seen?Glow:FLightLib::Mega()?.35f:FillGlow());
   if(C->CastShadows&&Contact>0.f){
    // Off by default: the traces (cm) outlined lamps and dithered edges.
    C->ContactShadowLengthInWS=true;
    C->ContactShadowLength=Contact;
    C->MarkRenderStateDirty();
   }
  }
  FLightLib::Get().Clear(Lamps,Map);FLightLib::Get().Hanging(Lamps,Map);
  UE_LOG(LogTemp,Display,TEXT("Look map=%d halos=%d/%d sources=%d"),Map,Lit,Lamps.Num(),Shining.Num());
 }
};

} // namespace Ashen
