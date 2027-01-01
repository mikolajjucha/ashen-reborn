#pragma once

#include "CoreMinimal.h"
#include "AshenMaps.h"
#include "Components/LocalFogVolumeComponent.h"
#include "Dom/JsonObject.h"
#include "Engine/World.h"
#include "GameFramework/Actor.h"
#include "HAL/IConsoleManager.h"
#include "HAL/PlatformMisc.h"
#include "Misc/FileHelper.h"
#include "Misc/Paths.h"
#include "Serialization/JsonSerializer.h"

namespace Ashen {

// Low patches of fog in crypts, caves, graveyards and over water: places from
// Private/<Tag>LowFog/lowfog.json (Tools/lowfog.py), look from
// Unreal/Config/LightLib/lowfog.json. Local Fog Volumes with their own colour
// only (albedo black), so no lamp turns them into milk; the engine cuts them
// softly on the geometry. The nearest ones are on, with a passage.
// RB_LOW_FOG=0 off, RB_LOW_FOG_LEVEL scales the cover.
class FLowFog {
 using FObject=TSharedPtr<FJsonObject>;
 struct FPatch {
  FVector Centre=FVector::ZeroVector;
  float Radius=600.f,Density=0.f,Height=0.f,Presence=0.f,Shown=-1.f;
  bool Wanted=false;
  TWeakObjectPtr<ULocalFogVolumeComponent> Volume;
 };
 struct FMapFog {bool Tried=false;TArray<FPatch> Patches;int32 Near=6;float Range=4000.f,Fade=1.2f;};
 FMapFog Maps[MapCount];
 double Last=0.;
 float Wait=0.f;
 int32 Shown=INDEX_NONE;
 FVector LastCamera=FVector::ZeroVector;

 static float Setting(const TCHAR* Name,float Default){
  const FString V=FPlatformMisc::GetEnvironmentVariable(Name);
  return V.IsEmpty()?Default:FCString::Atof(*V);
 }
 static FObject Read(const FString& Path){
  FString Text;FObject Root;
  if(!FFileHelper::LoadFileToString(Text,*Path,FFileHelper::EHashOptions::None,FILEREAD_Silent)||
     !FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Text),Root))return nullptr;
  return Root;
 }
 static float Number(const FObject& O,const TCHAR* Key,float Fallback){
  double V=0.;return O.IsValid()&&O->TryGetNumberField(Key,V)&&FMath::IsFinite(V)?float(V):Fallback;
 }
 static FObject Child(const FObject& O,const TCHAR* Key){
  const FObject* C=nullptr;
  return O.IsValid()&&O->TryGetObjectField(Key,C)?*C:FObject();
 }
 static bool Triple(const FObject& O,const TCHAR* Key,FVector& Out){
  const TArray<TSharedPtr<FJsonValue>>* V=nullptr;
  if(!O.IsValid()||!O->TryGetArrayField(Key,V)||V->Num()!=3)return false;
  Out=FVector((*V)[0]->AsNumber(),(*V)[1]->AsNumber(),(*V)[2]->AsNumber());
  return !Out.ContainsNaN();
 }
 // The engine starts them 10 m from the eye and also voxelises them into the
 // volumetric fog of L00 to L02, where they would look different.
 static void Console(const TCHAR* Name,int32 Value){
  if(auto* V=IConsoleManager::Get().FindConsoleVariable(Name))V->Set(Value,ECVF_SetByCode);
 }

public:
 static bool Enabled(){
  static const bool On=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_LOW_FOG"))!=TEXT("0");
  return On;
 }

 void Load(UWorld* W,const FString& Base,int32 Map){
  if(!W||Map<0||Map>=MapCount||!Enabled()||Maps[Map].Tried)return;
  FMapFog& M=Maps[Map];
  M.Tried=true;
  const FObject Root=Read(Base/(FString(MapTag(Map))+TEXT("LowFog/lowfog.json")));
  const FObject Config=Read(FPaths::ProjectConfigDir()/TEXT("LightLib/lowfog.json"));
  const TArray<TSharedPtr<FJsonValue>>* Rows=nullptr;
  FString Name;FVector Fog;
  if(!Root.IsValid()||!Config.IsValid()||!Root->TryGetStringField(TEXT("map"),Name)||Name!=MapName(Map)||
     !Root->TryGetArrayField(TEXT("volumes"),Rows)||!Triple(Root,TEXT("color"),Fog))return;
  const FObject Classes=Child(Config,TEXT("classes")),Budget=Child(Config,TEXT("budget"));
  M.Near=FMath::Clamp(int32(Number(Budget,TEXT("near"),6.f)),0,16);
  M.Range=Number(Budget,TEXT("range"),40.f)*100.f;
  M.Fade=FMath::Max(Number(Budget,TEXT("fade"),1.2f),.01f);
  const float Scale=Setting(TEXT("RB_LOW_FOG_LEVEL"),1.f);
  const FLinearColor Base0=FLinearColor::FromSRGBColor(FColor(uint8(Fog.X),uint8(Fog.Y),uint8(Fog.Z)));
  for(const auto& Row:*Rows){
   const FObject O=Row->Type==EJson::Object?Row->AsObject():FObject();
   FString Kind;FVector At,Tint(1,1,1),Lum(.01,.05,0);
   if(!O.IsValid()||!O->TryGetStringField(TEXT("t"),Kind)||!Triple(O,TEXT("p"),At))continue;
   const FObject Class=Child(Classes,*Kind);
   if(!Class.IsValid())continue;
   Triple(Class,TEXT("tint"),Tint);
   const TArray<TSharedPtr<FJsonValue>>* L=nullptr;
   if(Class->TryGetArrayField(TEXT("lum"),L)&&L->Num()==2)Lum=FVector((*L)[0]->AsNumber(),(*L)[1]->AsNumber(),0);
   const float Radius=FMath::Clamp(Number(O,TEXT("r"),600.f),150.f,1200.f);
   const float Cover=FMath::Clamp(Number(Class,TEXT("cover"),.25f)*Scale,0.f,.7f);
   const float Height=FMath::Clamp(Number(Class,TEXT("height"),50.f),10.f,Radius*.5f);
   if(Cover<=0.f)continue;
   // The hue of the map's own fog, as bright as the class allows.
   FLinearColor Colour=Base0*FLinearColor(Tint.X,Tint.Y,Tint.Z);
   const float Bright=Colour.GetLuminance();
   const float Want=FMath::Clamp(Bright,float(Lum.X),float(Lum.Y));
   Colour=Bright>1e-4f?Colour*(Want/Bright):FLinearColor(Tint.X,Tint.Y,Tint.Z)*Want;
   // The engine multiplies the cover of the sphere by that of the height
   // layer and counts the result per metre of the radius. The layer is made
   // full, so the sphere alone decides, at any angle of view.
   const float Unit=1.f-FMath::Exp(FMath::Loge(1.f-Cover)/(Radius/100.f));
   FPatch P;
   P.Radius=Radius;
   P.Centre=At+FVector(0,0,Height*.5f);
   P.Density=-FMath::Loge(1.f-FMath::Min(Unit,.97f));
   P.Height=Number(Class,TEXT("full"),5.f);
   AActor* Actor=W->SpawnActor<AActor>();
   if(!Actor)continue;
   auto* C=NewObject<ULocalFogVolumeComponent>(Actor);
   Actor->SetRootComponent(C);
   C->SetWorldLocation(P.Centre);
   C->SetWorldScale3D(FVector(Radius/ULocalFogVolumeComponent::GetBaseVolumeSize()));
   C->RadialFogExtinction=0.f;C->HeightFogExtinction=0.f;
   // Falloff in the unit sphere: the density falls by e over Height.
   C->HeightFogFalloff=FMath::Clamp(100.f*Radius/Height,1.f,5000.f);
   C->HeightFogOffset=0.f;
   C->FogAlbedo=FLinearColor::Black;
   C->FogEmissive=Colour;
   C->SetVisibility(false);
   C->RegisterComponent();
   P.Volume=C;
   M.Patches.Add(P);
  }
  if(M.Patches.IsEmpty())return;
  Console(TEXT("r.LocalFogVolume.GlobalStartDistance"),0);
  Console(TEXT("r.LocalFogVolume.RenderIntoVolumetricFog"),0);
  UE_LOG(LogTemp,Display,TEXT("LowFog %s patches=%d near=%d"),MapName(Map),M.Patches.Num(),M.Near);
 }

 void Tick(const FVector& Camera,int32 Map,bool Visible){
  const int32 Here=Visible&&Map>=0&&Map<MapCount&&!Maps[Map].Patches.IsEmpty()?Map:INDEX_NONE;
  // Maps share the world: the patches of the one left behind go off.
  if(Shown!=Here){
   if(Shown!=INDEX_NONE)for(auto& P:Maps[Shown].Patches){
    P.Presence=0.f;P.Shown=-1.f;P.Wanted=false;
    if(auto* C=P.Volume.Get())C->SetVisibility(false);
   }
   Shown=Here;Wait=0.f;LastCamera=FVector(1.e9,0.,0.);
  }
  if(Here==INDEX_NONE)return;
  FMapFog& M=Maps[Here];
  const double Now=FPlatformTime::Seconds();
  const float Real=Last>0.?FMath::Clamp(float(Now-Last),0.f,.1f):0.f;
  Last=Now;Wait-=Real;
  const bool Jumped=FVector::DistSquared(Camera,LastCamera)>FMath::Square(500.);
  LastCamera=Camera;
  if(Wait<=0.f||Jumped){
   Wait=.25f;
   TArray<TPair<float,int32>,TInlineAllocator<16>> Order;
   for(int32 I=0;I<M.Patches.Num();++I){
    FPatch& P=M.Patches[I];
    const float D=float(FVector::Dist(Camera,P.Centre))-P.Radius;
    // One in use stays a little longer, so none blinks at the limit.
    if(D<M.Range)Order.Emplace(D-(P.Wanted?200.f:0.f),I);
    P.Wanted=false;
   }
   Order.Sort([](const TPair<float,int32>& A,const TPair<float,int32>& B){return A.Key<B.Key;});
   for(int32 N=0;N<FMath::Min(Order.Num(),M.Near);++N)M.Patches[Order[N].Value].Wanted=true;
  }
  for(FPatch& P:M.Patches){
   auto* C=P.Volume.Get();
   if(!C)continue;
   const float To=P.Wanted?1.f:0.f;
   P.Presence=Jumped?To:FMath::FInterpConstantTo(P.Presence,To,Real,1.f/M.Fade);
   // Thinner when the eye is in it, and none appears at the edge of the range.
   const float D=float(FVector::Dist(Camera,P.Centre));
   const float Inside=.6f+.4f*FMath::Clamp(D/P.Radius,0.f,1.f);
   const float Reach=FMath::Clamp((M.Range+P.Radius-D)/800.f,0.f,1.f);
   const float Level=P.Presence*Inside*Reach;
   // Every change rebuilds the render state: only steps which can be seen.
   if(FMath::Abs(Level-P.Shown)<.02f&&!(Level==0.f&&P.Shown!=0.f))continue;
   P.Shown=Level;
   C->SetRadialFogExtinction(P.Density*Level);
   C->SetHeightFogExtinction(P.Height*Level);
   C->SetVisibility(Level>0.f);
  }
 }

 // The actors belong to the map and go with it (UnloadMap).
 void Unload(int32 Map){
  if(Map<0||Map>=MapCount)return;
  if(Shown==Map)Shown=INDEX_NONE;
  for(auto& P:Maps[Map].Patches)if(auto* C=P.Volume.Get();C&&C->GetOwner())C->GetOwner()->Destroy();
  Maps[Map]=FMapFog();
 }
};

} // namespace Ashen
