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
 FLinearColor Far=FLinearColor::Black;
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
  UE_LOG(LogTemp,Display,TEXT("Look on"));
 }

 // Call after AshenSky switched maps. L01_A's own fog starts 25 m away, so
 // the near glow of L00 would veil it.
 void Map(int32 Index){
  if(!Active||Index==Shown)return;
  Shown=Index;
  if(auto* F=Fog.Get())F->SetVolumetricFogEmissive(Index==0?Far:FLinearColor::Black);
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
 void Soften(const TArray<UPointLightComponent*>& Lamps,int32 Map){
  if(!Active)return;
  const float Radius=Setting(TEXT("RB_LOOK_SOURCE"),48.f);
  const float Soft=Setting(TEXT("RB_LOOK_SOFT"),24.f);
  const float Contact=Setting(TEXT("RB_LOOK_CONTACT"),0.f);
  const float Glow=Setting(TEXT("RB_LOOK_GLOW"),.8f);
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
   C->SetSourceRadius(Radius);
   C->SetSoftSourceRadius(Soft);
   C->SetVolumetricScatteringIntensity(Seen?Glow:FillGlow());
   if(C->CastShadows&&Contact>0.f){
    // Off by default: the traces (cm) outlined lamps and dithered edges.
    C->ContactShadowLengthInWS=true;
    C->ContactShadowLength=Contact;
    C->MarkRenderStateDirty();
   }
  }
  UE_LOG(LogTemp,Display,TEXT("Look map=%d halos=%d/%d sources=%d"),Map,Lit,Lamps.Num(),Shining.Num());
 }
};

} // namespace Ashen
