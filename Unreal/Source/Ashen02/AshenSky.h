#pragma once

#include "CoreMinimal.h"
#include "Components/DirectionalLightComponent.h"
#include "Components/ExponentialHeightFogComponent.h"
#include "Components/SkyLightComponent.h"
#include "Components/StaticMeshComponent.h"
#include "Dom/JsonObject.h"
#include "Engine/DirectionalLight.h"
#include "Engine/ExponentialHeightFog.h"
#include "Engine/PostProcessVolume.h"
#include "Engine/SkyLight.h"
#include "Engine/StaticMesh.h"
#include "Engine/StaticMeshActor.h"
#include "Engine/Texture2D.h"
#include "Engine/World.h"
#include "EngineUtils.h"
#include "HAL/PlatformMisc.h"
#include "Materials/MaterialInstanceDynamic.h"
#include "Misc/FileHelper.h"
#include "ProceduralMeshComponent.h"
#include "Serialization/JsonSerializer.h"

namespace Ashen {
// Source sky: 2D cube, 3D skybox room, sun from light_environment and fog.
// Data: Private/Sky (Tools/sky_export.py), assets: /Game/Sky.
class FSky {
 // The 3D skybox is drawn this many times farther from the eye. The picture
 // does not change and it can never cover the map.
 static constexpr float Push=50.f;
 // The shared height fog stops here, so it never paints over the sky. Both
 // maps are smaller than this, so nothing inside them changes.
 static constexpr float FogCutoff=40000.f;

 struct FMap {
  TWeakObjectPtr<AActor> Dome,Room;
  TWeakObjectPtr<ADirectionalLight> Sun;
  TWeakObjectPtr<ASkyLight> Fill;
  TSharedPtr<FJsonObject> Info;
 };
 FMap Maps[2];
 TWeakObjectPtr<UExponentialHeightFogComponent> Fog;
 int32 Active=-1;
 // L00 far background (RB_FAR=0 restores it). Its 3D skybox shows only as
 // loose slabs and beams over a black sky, and the near haze left that sky
 // brighter than the towers, which then stood out as hard cut-outs.
 TWeakObjectPtr<APostProcessVolume> Far;
 bool Quiet=false;
 // Original shared fog, restored for L00: its interiors must not change.
 float Density=0.f,Falloff=0.f,Start=0.f,Opacity=1.f;
 FLinearColor Inscattering=FLinearColor::Black;
 bool Loaded=false;

 static float Setting(const TCHAR* Name,float Default){
  const FString V=FPlatformMisc::GetEnvironmentVariable(Name);
  return V.IsEmpty()?Default:FCString::Atof(*V);
 }
 static bool Numbers(const TSharedPtr<FJsonObject>& O,const TCHAR* Key,TArray<double>& Out,int32 Min){
  const TArray<TSharedPtr<FJsonValue>>* V=nullptr;
  if(!O.IsValid()||!O->TryGetArrayField(Key,V)||V->Num()<Min)return false;
  Out.Reset();
  for(const auto& I:*V){
   double D=0.;if(!I->TryGetNumber(D)||!FMath::IsFinite(D))return false;
   Out.Add(D);
  }
  return true;
 }
 static FLinearColor Srgb(const TArray<double>& C){
  return FLinearColor::FromSRGBColor(FColor(uint8(C[0]),uint8(C[1]),uint8(C[2])));
 }
 static UMaterialInterface* Material(const TCHAR* Name){
  return LoadObject<UMaterialInterface>(nullptr,*FString::Printf(TEXT("/Game/Sky/%s.%s"),Name,Name),nullptr,LOAD_NoWarn);
 }
 static UTexture2D* Texture(const FString& Name){
  return LoadObject<UTexture2D>(nullptr,*FString::Printf(TEXT("/Game/Sky/%s.%s"),*Name,*Name),nullptr,LOAD_NoWarn);
 }

 // File: "AS02", sections of (name, vertices of 11 floats, indices).
 static AActor* Mesh(UWorld* W,const FString& Path,const TSharedPtr<FJsonObject>& Info){
  TArray<uint8> Bytes;
  if(!FFileHelper::LoadFileToArray(Bytes,*Path)||Bytes.Num()<8||Bytes.Num()>(32<<20)||
     FMemory::Memcmp(Bytes.GetData(),"AS02",4))return nullptr;
  int64 At=4;
  auto Read=[&](void* To,int64 Size){
   if(Size<0||At+Size>Bytes.Num())return false;
   FMemory::Memcpy(To,Bytes.GetData()+At,Size);At+=Size;return true;
  };
  uint32 Count=0;
  if(!Read(&Count,4)||Count>64)return nullptr;
  auto* A=W->SpawnActor<AActor>();
  if(!A)return nullptr;
  auto* C=NewObject<UProceduralMeshComponent>(A);
  A->SetRootComponent(C);
  C->SetMobility(EComponentMobility::Movable);
  C->SetCollisionEnabled(ECollisionEnabled::NoCollision);
  C->SetCastShadow(false);
  // An unlit sky must not glow into Lumen and brighten the rooms.
  C->bAffectDynamicIndirectLighting=false;
  C->bAffectDistanceFieldLighting=false;
  C->bVisibleInRayTracing=false;
  C->TranslucencySortPriority=-100;
  C->RegisterComponent();

  const FString Lightmap=Info->GetStringField(TEXT("lightmap"));
  TArray<double> Colour;
  const TSharedPtr<FJsonObject>* SkyFog=nullptr;
  FLinearColor FogColour=FLinearColor::Black;
  double FogStart=0.,FogEnd=1.e9;
  if(Info->TryGetObjectField(TEXT("sky_fog"),SkyFog)&&Numbers(*SkyFog,TEXT("color"),Colour,3)){
   FogColour=Srgb(Colour);
   if((*SkyFog)->GetIntegerField(TEXT("enabled"))){
    FogStart=(*SkyFog)->GetNumberField(TEXT("start"));
    FogEnd=(*SkyFog)->GetNumberField(TEXT("end"));
   }
  }
  int32 Section=0;
  for(uint32 S=0;S<Count;S++){
   uint32 Length=0,Vertices=0,IndexCount=0;
   if(!Read(&Length,4)||!Length||Length>200)break;
   TArray<ANSICHAR> Raw;Raw.SetNumZeroed(Length+1);
   if(!Read(Raw.GetData(),Length)||!Read(&Vertices,4)||!Read(&IndexCount,4)||
      Vertices>200000||IndexCount>600000||IndexCount%3)break;
   TArray<float> V;V.SetNumUninitialized(Vertices*11);
   TArray<int32> Indices;Indices.SetNumUninitialized(IndexCount);
   if(!Read(V.GetData(),int64(Vertices)*44)||!Read(Indices.GetData(),int64(IndexCount)*4))break;
   bool Valid=true;
   for(int32 I:Indices)Valid&=I>=0&&uint32(I)<Vertices;
   for(float F:V)Valid&=FMath::IsFinite(F);
   if(!Valid)break;
   FString Kind,Name;
   if(!FString(ANSI_TO_TCHAR(Raw.GetData())).Split(TEXT("|"),&Kind,&Name))break;
   auto* Parent=Material(Kind==TEXT("sky")?TEXT("M_SkyBox"):Kind==TEXT("trans")?TEXT("M_SkyFog"):
     Kind==TEXT("water")?TEXT("M_SkySea"):TEXT("M_SkyRoom"));
   if(!Parent)continue;
   auto* M=UMaterialInstanceDynamic::Create(Parent,A);
   if(Kind!=TEXT("water")){
    auto* T=Texture(Name);
    if(!T)continue;
    M->SetTextureParameterValue(TEXT("Tex"),T);
   }else{
    M->SetVectorParameterValue(TEXT("Deep"),FLinearColor(0.035f,0.06f,0.055f));
    M->SetVectorParameterValue(TEXT("Horizon"),FogColour*1.5f);
    M->SetVectorParameterValue(TEXT("Zenith"),FogColour*0.6f);
   }
   if(Kind!=TEXT("sky")){
    if(auto* T=Texture(Lightmap))M->SetTextureParameterValue(TEXT("Light"),T);
    M->SetScalarParameterValue(TEXT("Push"),Push);
    M->SetScalarParameterValue(TEXT("FogStart"),FogStart);
    M->SetScalarParameterValue(TEXT("FogEnd"),FogEnd);
    M->SetVectorParameterValue(TEXT("FogColor"),FogColour);
   }
   M->SetScalarParameterValue(TEXT("Gain"),Setting(TEXT("RB_SKY_GAIN"),1.f));
   TArray<FVector> P;TArray<FVector2D> UV,UV2,None;TArray<FLinearColor> Shade;
   for(uint32 I=0;I<Vertices;I++){
    const float* Q=V.GetData()+I*11;
    P.Emplace(Q[0],Q[1],Q[2]);UV.Emplace(Q[3],Q[4]);UV2.Emplace(Q[5],Q[6]);
    Shade.Emplace(Q[7],Q[8],Q[9],Q[10]);
   }
   C->CreateMeshSection_LinearColor(Section,P,Indices,TArray<FVector>(),UV,UV2,None,None,Shade,
     TArray<FProcMeshTangent>(),false,false);
   C->SetMaterial(Section,M);
   Section++;
  }
  A->SetActorHiddenInGame(true);
  return A;
 }

 // The sky room also sits at 1:1 inside the map sectors, where it would float
 // in front of the new sky. Scene switching hides actors, so hide components.
 static int32 HideRoom(UWorld* W,const TSharedPtr<FJsonObject>& Info,int32 Map){
  const TArray<TSharedPtr<FJsonValue>>* Room=nullptr;
  if(!Info->TryGetArrayField(TEXT("room_ue"),Room)||Room->Num()!=2)return 0;
  FVector Corner[2];
  for(int32 I=0;I<2;I++){
   const auto& V=(*Room)[I]->AsArray();
   if(V.Num()!=3)return 0;
   Corner[I]=FVector(V[0]->AsNumber(),V[1]->AsNumber(),V[2]->AsNumber());
  }
  const FBox Box=FBox(Corner[0],Corner[1]).ExpandBy(10.);
  int32 Hidden=0;
  for(TActorIterator<AStaticMeshActor> It(W);It;++It){
   auto* C=It->GetStaticMeshComponent();
   const UStaticMesh* M=C->GetStaticMesh();
   if(!M||M->GetPathName().Contains(TEXT("L01"))!=(Map==1))continue;
   const FBox B=It->GetComponentsBoundingBox(true);
   if(B.IsValid&&Box.IsInsideOrOn(B.Min)&&Box.IsInsideOrOn(B.Max)){C->SetVisibility(false);Hidden++;}
  }
  return Hidden;
 }

 void Lights(UWorld* W,const TSharedPtr<FJsonObject>& Info,FMap& Map){
  const TSharedPtr<FJsonObject>* Light=nullptr;
  TArray<double> Colour,Travel,Fill;
  if(!Info->TryGetObjectField(TEXT("light"),Light)||!Numbers(*Light,TEXT("color"),Colour,3)||
     !Numbers(*Light,TEXT("travel_ue"),Travel,3)||!Numbers(*Light,TEXT("ambient"),Fill,3))return;
  if(auto* Sun=W->SpawnActor<ADirectionalLight>(FVector::ZeroVector,FVector(Travel[0],Travel[1],Travel[2]).Rotation())){
   auto* C=CastChecked<UDirectionalLightComponent>(Sun->GetLightComponent());
   C->SetMobility(EComponentMobility::Movable);
   C->SetLightColor(Srgb(Colour));
   C->SetIntensity(Setting(TEXT("RB_SUN"),2.5f));
   C->SetCastShadows(true);
   C->SetVisibility(false);
   Map.Sun=Sun;
  }
  // _ambient: the sky's own light, captured from the new sky and occluded by Lumen.
  if(auto* Sky=W->SpawnActor<ASkyLight>(FVector::ZeroVector,FRotator::ZeroRotator)){
   auto* C=Sky->GetLightComponent();
   C->SetMobility(EComponentMobility::Movable);
   C->SkyDistanceThreshold=30000.f;
   C->SetLightColor(Srgb(Fill));
   C->SetIntensity(Setting(TEXT("RB_SKY_LIGHT"),1.f));
   C->SetVisibility(false);
   Map.Fill=Sky;
  }
 }

 // L00 keeps the shared fog. L01_A: env_fog_controller 81 102 123, linear
 // from 1000 to 8000 units, approximated by an exponential with half
 // transmission near the middle of that range.
 void ApplyFog(int32 Map){
  auto* F=Fog.Get();
  if(!F)return;
  const bool Outside=Map==1;
  F->SetFogDensity(Outside?0.11f:Density);
  F->SetFogHeightFalloff(Outside?0.01f:Falloff);
  F->SetStartDistance(Outside?2540.f:Start);
  F->SetFogMaxOpacity(Outside?0.9f:Opacity);
  // L00: this flat colour shows only past the 30 m haze volume. The first
  // blue one painted the tower tops as flat cut-outs on the black sky
  // (RB_FARFOG=0 returns to it); a trace of stone grey lets them go dark.
  const bool Neutral=Setting(TEXT("RB_FARFOG"),1.f)!=0.f;
  F->SetFogInscatteringColor(Outside?FLinearColor(0.084f,0.133f,0.198f):
   Neutral?FLinearColor(.36f,.36f,.31f)*Setting(TEXT("RB_FARFOG_LEVEL"),.03f):Inscattering);
  F->SetFogCutoffDistance(FogCutoff);
 }

public:
 void Load(UWorld* W,const FString& Base){
  // RB_SKY=0 keeps the old picture (for comparisons).
  if(!W||Loaded||Setting(TEXT("RB_SKY"),1.f)==0.f)return;
  FString Text;TSharedPtr<FJsonObject> Root;
  const TArray<TSharedPtr<FJsonValue>>* List=nullptr;
  if(!FFileHelper::LoadFileToString(Text,*(Base/TEXT("Sky/sky.json")))||
     !FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Text),Root)||!Root.IsValid()||
     !Root->TryGetArrayField(TEXT("maps"),List)||List->Num()!=2||!Material(TEXT("M_SkyBox")))return;
  for(TActorIterator<AExponentialHeightFog> It(W);It;++It){
   auto* F=It->GetComponent();
   Fog=F;
   Density=F->FogDensity;Falloff=F->FogHeightFalloff;Start=F->StartDistance;
   Opacity=F->FogMaxOpacity;Inscattering=F->FogInscatteringLuminance;
   break;
  }
  for(int32 I=0;I<2;I++){
   const auto Info=(*List)[I]->AsObject();
   if(!Info.IsValid())continue;
   const FString Tag=I?TEXT("L01"):TEXT("L00");
   Maps[I].Dome=Mesh(W,Base/TEXT("Sky")/(Tag+TEXT("_sky.bin")),Info);
   Maps[I].Room=Mesh(W,Base/TEXT("Sky")/(Tag+TEXT("_room.bin")),Info);
   if(auto* Room=Maps[I].Room.Get())Room->SetActorScale3D(FVector(Push));
   Maps[I].Info=Info;
   const int32 Hidden=Maps[I].Room.IsValid()?HideRoom(W,Info,I):0;
   Lights(W,Info,Maps[I]);
   UE_LOG(LogTemp,Display,TEXT("Sky %s dome=%d room=%d hidden=%d sun=%d"),*Tag,
     Maps[I].Dome.IsValid(),Maps[I].Room.IsValid(),Hidden,Maps[I].Sun.IsValid());
  }
  Quiet=Setting(TEXT("RB_FAR"),1.f)!=0.f;
  if(Quiet){
   auto* Dim=LoadObject<UMaterialInterface>(nullptr,TEXT("/Game/L00Far/M_Far.M_Far"),nullptr,LOAD_NoWarn);
   auto* Volume=Dim?W->SpawnActor<APostProcessVolume>():nullptr;
   if(Volume){
    Volume->bUnbound=true;Volume->bEnabled=false;
    auto* M=UMaterialInstanceDynamic::Create(Dim,Volume);
    M->SetScalarParameterValue(TEXT("Start"),Setting(TEXT("RB_FAR_START"),1500.f));
    M->SetScalarParameterValue(TEXT("End"),Setting(TEXT("RB_FAR_END"),3200.f));
    M->SetScalarParameterValue(TEXT("Keep"),Setting(TEXT("RB_FAR_KEEP"),.8f));
    Volume->Settings.WeightedBlendables.Array.Add(FWeightedBlendable(1.f,M));
    Far=Volume;
   }
   UE_LOG(LogTemp,Display,TEXT("Far dark=%d"),Far.IsValid());
  }
  Loaded=true;
 }

 // The scene of this map was spawned after Load (RB_DEFER_L01).
 int32 HideLate(UWorld* W,int32 Map){
  return Loaded&&W&&Maps[Map].Info.IsValid()&&Maps[Map].Room.IsValid()?HideRoom(W,Maps[Map].Info,Map):0;
 }

 // Cheap to call every frame; works only on a change.
 void Show(int32 MapIndex,bool Visible){
  const int32 Wanted=Loaded&&Visible&&(MapIndex==0||MapIndex==1)?MapIndex:-1;
  if(Wanted==Active)return;
  Active=Wanted;
  for(int32 I=0;I<2;I++){
   const bool On=I==Active;
   if(auto* A=Maps[I].Dome.Get())A->SetActorHiddenInGame(!On);
   if(auto* A=Maps[I].Room.Get())A->SetActorHiddenInGame(!On||(Quiet&&I==0));
   if(auto* A=Maps[I].Sun.Get())A->GetLightComponent()->SetVisibility(On);
   if(auto* A=Maps[I].Fill.Get())A->GetLightComponent()->SetVisibility(On);
  }
  if(auto* V=Far.Get())V->bEnabled=Active==0;
  if(Active<0)return;
  ApplyFog(Active);
  if(auto* A=Maps[Active].Fill.Get())A->GetLightComponent()->RecaptureSky();
 }

 void Tick(const FVector& Camera){
  if(Active<0)return;
  if(auto* A=Maps[Active].Dome.Get())A->SetActorLocation(Camera);
  // Vertices are at the apparent size: world = eye + Push*(vertex - eye).
  if(auto* A=Maps[Active].Room.Get())A->SetActorLocation(Camera*(1.-Push));
 }
};
}
