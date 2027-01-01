#pragma once

#include "CoreMinimal.h"
#include "AshenMaps.h"
#include "Components/StaticMeshComponent.h"
#include "Dom/JsonObject.h"
#include "Engine/StaticMesh.h"
#include "Engine/World.h"
#include "GameFramework/Actor.h"
#include "HAL/PlatformMisc.h"
#include "Materials/MaterialInstanceDynamic.h"
#include "Misc/FileHelper.h"
#include "Misc/Paths.h"
#include "Serialization/JsonSerializer.h"

namespace Ashen {

// Ivy on the outer walls: one mesh per sector, /Game/Ivy/<Tag>/, listed in
// Private/<Tag>Ivy/meta.json (Tools/ivy.py, ivy_import.py), drawn with the settings of
// Unreal/Config/LightLib/ivy.json. Two levels, no collision, nothing moves; only large
// sectors cast a shadow. RB_IVY=0, or a map without data, leaves the walls bare.
class FIvy {
 using FObject=TSharedPtr<FJsonObject>;
 struct FMapIvy{
  TArray<TWeakObjectPtr<UStaticMeshComponent>> Sectors;
  bool Tried=false,Visible=false;
 };
 FMapIvy Maps[MapCount];
 int32 Shown=-1;

 static FObject Read(const FString& Path){
  FString Text;FObject Root;
  if(!FFileHelper::LoadFileToString(Text,*Path,FFileHelper::EHashOptions::None,FILEREAD_Silent)||
     !FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Text),Root))return nullptr;
  return Root;
 }
 static FObject Child(const FObject& O,const TCHAR* Key){
  const FObject* C=nullptr;
  return O.IsValid()&&O->TryGetObjectField(Key,C)?*C:FObject();
 }
 static float Number(const FObject& O,const TCHAR* Key,float Fallback){
  double V=0.;return O.IsValid()&&O->TryGetNumberField(Key,V)&&FMath::IsFinite(V)?float(V):Fallback;
 }
 static void Show(FMapIvy& M,bool On){
  if(M.Visible==On)return;
  M.Visible=On;
  for(const auto& C:M.Sectors)if(C.IsValid())C->SetVisibility(On);
 }

public:
 // While the map loads.
 void Load(UWorld* W,const FString& Base,int32 Map){
  static const bool Enabled=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_IVY"))!=TEXT("0");
  if(!Enabled||!W||Map<0||Map>=MapCount||Maps[Map].Tried)return;
  FMapIvy& M=Maps[Map];
  M.Tried=true;
  const FString Tag=MapTag(Map),Folder=Base/(Tag+TEXT("Ivy"));
  if(!FPaths::FileExists(Folder/TEXT("ready")))return;
  const double T0=FPlatformTime::Seconds();
  const FObject Meta=Read(Folder/TEXT("meta.json")),Config=Read(FPaths::ProjectConfigDir()/TEXT("LightLib/ivy.json"));
  const TArray<TSharedPtr<FJsonValue>>* Rows=nullptr;
  if(!Meta.IsValid()||!Meta->TryGetArrayField(TEXT("sectors"),Rows)||Rows->IsEmpty())return;
  const FObject Draw=Child(Config,TEXT("draw")),Own=Child(Child(Child(Config,TEXT("maps")),MapName(Map)),TEXT("draw")),Look=Child(Config,TEXT("look"));
  const float Far=Number(Own,TEXT("far"),Number(Draw,TEXT("far"),8500.f));
  const float Shade=Number(Own,TEXT("shadow_area"),Number(Draw,TEXT("shadow_area"),2.f));
  auto* Parent=LoadObject<UMaterialInterface>(nullptr,TEXT("/Game/Ivy/M_Ivy.M_Ivy"),nullptr,LOAD_NoWarn|LOAD_Quiet);
  AActor* Actor=Parent?W->SpawnActor<AActor>():nullptr;
  if(!Actor)return;
  auto* MID=UMaterialInstanceDynamic::Create(Parent,Actor);
  MID->SetScalarParameterValue(TEXT("Shade"),Number(Look,TEXT("shade"),.3f));
  MID->SetScalarParameterValue(TEXT("Through"),Number(Look,TEXT("through"),.22f));
  MID->SetScalarParameterValue(TEXT("Gain"),Number(Look,TEXT("gain"),1.f));
  int64 Tris=0;
  for(const auto& V:*Rows){
   const FObject* Row=nullptr;FString Name;
   if(!V->TryGetObject(Row)||!(*Row)->TryGetStringField(TEXT("name"),Name))continue;
   auto* Mesh=LoadObject<UStaticMesh>(nullptr,*FString::Printf(TEXT("/Game/Ivy/%s/%s.%s"),*Tag,*Name,*Name),nullptr,LOAD_NoWarn|LOAD_Quiet);
   if(!Mesh)continue;
   auto* C=NewObject<UStaticMeshComponent>(Actor);
   if(Actor->GetRootComponent())C->SetupAttachment(Actor->GetRootComponent());else Actor->SetRootComponent(C);
   C->SetStaticMesh(Mesh);C->SetMaterial(0,MID);
   C->SetMobility(EComponentMobility::Movable);
   C->SetCollisionEnabled(ECollisionEnabled::NoCollision);
   C->SetCanEverAffectNavigation(false);
   C->SetCastShadow(Number(*Row,TEXT("area"),0.f)>=Shade);
   C->bAffectDistanceFieldLighting=false;C->bAffectDynamicIndirectLighting=false;
   C->bVisibleInRayTracing=false;C->bReceivesDecals=false;
   // The distance is measured to the middle of the sector.
   C->SetCullDistance(Far+float(Mesh->GetBounds().SphereRadius));
   C->RegisterComponent();C->SetVisibility(false);
   M.Sectors.Add(C);
   Tris+=Mesh->GetNumTriangles(0);
  }
  UE_LOG(LogTemp,Display,TEXT("Ivy %s sectors=%d/%d tris=%lld load_ms=%.1f"),*Tag,M.Sectors.Num(),Rows->Num(),Tris,1000.*(FPlatformTime::Seconds()-T0));
 }

 void Hide(){if(Shown>=0)Show(Maps[Shown],false);Shown=-1;}
 // The map was left and its actors are gone.
 void Unload(int32 Map){
  if(Map<0||Map>=MapCount)return;
  if(Shown==Map)Shown=-1;
  Maps[Map]=FMapIvy();
 }
 void Tick(int32 Map,bool Visible){
  const int32 Want=Visible&&Map>=0&&Map<MapCount&&Maps[Map].Sectors.Num()?Map:-1;
  if(Shown==Want)return;
  Hide();Shown=Want;if(Want>=0)Show(Maps[Want],true);
 }
};

} // namespace Ashen
