#pragma once

#include "CoreMinimal.h"
#include "Components/HierarchicalInstancedStaticMeshComponent.h"
#include "Components/StaticMeshComponent.h"
#include "Engine/StaticMesh.h"
#include "Engine/StaticMeshActor.h"
#include "Engine/Texture.h"
#include "Engine/World.h"
#include "GameFramework/Actor.h"
#include "HAL/PlatformMisc.h"
#include "Materials/MaterialInstanceDynamic.h"
#include "Materials/MaterialInterface.h"
#include "Misc/FileHelper.h"
#include "Misc/Paths.h"
#include "Serialization/JsonSerializer.h"
#include "AshenMaps.h"

namespace Ashen {

// Full crowns for the trees and bushes of the maps (Tools/trees.sh). The trunks
// stay the game's own; sprays of leaves and thin limbs are added as instances
// already cut to the walls, and the few old leaf cards are hidden. Nothing here
// collides. RB_TREES=0: the trees of the original.
// The same data lets a trunk down until its foot is on the ground and keeps the
// painted collar of the birches (RB_TREE_FEET=0: neither). Under the leaves the
// map scattered lies litter, soft at the rim (RB_LITTER=0: the bare decal).
class FTrees {
 static constexpr int32 Floats=16,Custom=5,Limb=3,Shoots=100;
 static constexpr const TCHAR* Species[]={TEXT("birch"),TEXT("rust"),TEXT("olive")};
 struct FMap{
  TArray<TWeakObjectPtr<UHierarchicalInstancedStaticMeshComponent>> Parts;
  bool Loaded=false,Visible=false;
 };
 FMap Maps[MapCount];
 uint32 ShownMap=MAX_uint32;
 static bool On(const TCHAR* Name){return FPlatformMisc::GetEnvironmentVariable(Name)!=TEXT("0");}
 const bool Enabled=On(TEXT("RB_TREES")),Feet=On(TEXT("RB_TREE_FEET")),Litter=On(TEXT("RB_LITTER"));

 static UStaticMesh* Mesh(int32 Kind,bool Shadow){
  const FString Name=FString::Printf(TEXT("SM_%s_%d%s"),Species[Kind/4],Kind%4,Shadow?TEXT("_S"):TEXT(""));
  return LoadObject<UStaticMesh>(nullptr,*FString::Printf(TEXT("/Game/Trees/%s.%s"),*Name,*Name),nullptr,LOAD_NoWarn|LOAD_Quiet);
 }

 // Shadow: coarse cards that do not sway, so the shadow pages stay cached.
 static UHierarchicalInstancedStaticMeshComponent* Part(AActor* Owner,UStaticMesh* M,const TArray<FTransform>& At,const TArray<float>& Data,int32 Far,bool Shadow){
  auto* C=NewObject<UHierarchicalInstancedStaticMeshComponent>(Owner);
  C->SetStaticMesh(M);
  C->SetMobility(EComponentMobility::Movable);
  C->SetCollisionEnabled(ECollisionEnabled::NoCollision);
  C->SetCanEverAffectNavigation(false);
  C->SetCastShadow(Shadow);
  C->bAffectDistanceFieldLighting=false;
  C->bAffectDynamicIndirectLighting=false;
  C->bVisibleInRayTracing=false;
  C->bReceivesDecals=false;
  if(Shadow){
   C->bRenderInMainPass=false;C->bRenderInDepthPass=false;
   C->bEvaluateWorldPositionOffset=false;
   C->ShadowCacheInvalidationBehavior=EShadowCacheInvalidationBehavior::Static;
  }else C->SetWorldPositionOffsetDisableDistance(3500);
  if(!Shadow)C->SetNumCustomDataFloats(Custom);
  if(Far>0)C->SetCullDistances(Far*3/4,Far);
  C->bAutoRebuildTreeOnInstanceChanges=false;
  C->SetupAttachment(Owner->GetRootComponent());
  C->RegisterComponent();
  C->AddInstances(At,false,true);
  // The bulk call is hidden by an overload of the hierarchical component.
  if(!Shadow&&At.Num()>0)static_cast<UInstancedStaticMeshComponent*>(C)->SetCustomData(0,At.Num()-1,TConstArrayView<float>(Data));
  C->BuildTreeIfOutdated(false,true);
  C->SetVisibility(false);
  return C;
 }

 // The cards of the old leaves, known by the list of leaf materials (Z2).
 // The collar at the foot of a birch is painted with the leaves: M_Foot keeps
 // that part of their picture.
 static UTexture* Picture(const UMaterialInterface* M){
  TArray<FMaterialParameterInfo> Infos;TArray<FGuid> Ids;
  M->GetAllTextureParameterInfo(Infos,Ids);
  for(const FMaterialParameterInfo& I:Infos){
   UTexture* T=nullptr;
   if(M->GetTextureParameterValue(FHashedMaterialParameterInfo(I),T)&&T&&T->SRGB&&T->GetName().Contains(TEXT("lea")))return T;
  }
  TArray<UTexture*> Used;  // a material without parameters
  M->GetUsedTextures(Used);
  for(UTexture* T:Used)if(T&&T->SRGB&&T->GetName().Contains(TEXT("lea")))return T;
  return nullptr;
 }
 int32 HideLeaves(const FString& Base,const TSharedPtr<FJsonObject>& Info,const TArray<AStaticMeshActor*>& Actors)const{
  const TArray<TSharedPtr<FJsonValue>>* Names=nullptr;
  auto* None=LoadObject<UMaterialInterface>(nullptr,TEXT("/Game/Trees/M_None.M_None"),nullptr,LOAD_NoWarn|LOAD_Quiet);
  TArray<FString> Rows;
  if(!None||!Info->TryGetArrayField(TEXT("hide"),Names)||
     !FFileHelper::LoadFileToStringArray(Rows,*(Base/TEXT("LeafLook/instances.txt"))))return 0;
  TSet<FString> Trees,Collars,Leaves(Rows);
  for(const auto& N:*Names)Trees.Add(N->AsString());
  auto* Foot=Feet?LoadObject<UMaterialInterface>(nullptr,TEXT("/Game/Trees/M_Foot.M_Foot"),nullptr,LOAD_NoWarn|LOAD_Quiet):nullptr;
  if(Foot&&Info->TryGetArrayField(TEXT("foot"),Names))for(const auto& N:*Names)Collars.Add(N->AsString());
  TMap<UTexture*,UMaterialInterface*> Made;
  int32 Hidden=0,Kept=0;
  for(AStaticMeshActor* A:Actors){
   UStaticMeshComponent* C=A?A->GetStaticMeshComponent():nullptr;
   if(!C||!C->GetStaticMesh()||!Trees.Contains(C->GetStaticMesh()->GetName()))continue;
   for(int32 I=0;I<C->GetNumMaterials();++I){
    const UMaterialInterface* Old=C->GetMaterial(I);
    if(!Old)continue;
    FString Path=Old->GetOutermost()->GetName();
    Path.ReplaceInline(TEXT("/Game/LeafLook/"),TEXT("/Game/"));
    if(!Leaves.Contains(Path))continue;
    UMaterialInterface* New=None;
    if(Collars.Contains(C->GetStaticMesh()->GetName()))if(UTexture* T=Picture(Old)){
     UMaterialInterface*& Same=Made.FindOrAdd(T);
     if(!Same){auto* D=UMaterialInstanceDynamic::Create(Foot,A);D->SetTextureParameterValue(TEXT("D"),T);Same=D;}
     New=Same;++Kept;
    }
    C->SetMaterial(I,New);++Hidden;
   }
  }
  UE_LOG(LogTemp,Display,TEXT("Trees collars=%d of %d meshes, pictures=%d"),Kept,Collars.Num(),Made.Num());
  return Hidden;
 }

 // Trees standing over a slope go down by what Tools/trees.py measured.
 static int32 LetDown(const TSharedPtr<FJsonObject>& Info,const TArray<AStaticMeshActor*>& Actors){
  const TArray<TSharedPtr<FJsonValue>>* Rows=nullptr;
  if(!Info->TryGetArrayField(TEXT("sink"),Rows))return 0;
  struct FRow{FString Mesh[2];FVector At;double Down;bool Done=false;};
  TArray<FRow> All;
  for(const auto& V:*Rows){
   const auto& R=V->AsArray();
   if(R.Num()==6)All.Add({{R[0]->AsString(),R[1]->AsString()},FVector(R[2]->AsNumber(),R[3]->AsNumber(),R[4]->AsNumber()),R[5]->AsNumber()});
  }
  int32 Moved=0;
  for(AStaticMeshActor* A:Actors){
   UStaticMeshComponent* C=A?A->GetStaticMeshComponent():nullptr;
   if(!C||!C->GetStaticMesh())continue;
   const FVector At=C->GetComponentLocation();
   for(FRow& R:All){
    if(R.Done||FVector::DistSquared(R.At,At)>1.)continue;
    const FString Name=C->GetStaticMesh()->GetName();
    if(Name!=R.Mesh[0]&&Name!=R.Mesh[1])continue;
    const auto Was=C->Mobility;
    C->SetMobility(EComponentMobility::Movable);
    C->AddWorldOffset(FVector(0,0,-R.Down));
    C->SetMobility(Was);
    R.Done=true;++Moved;break;
   }
  }
  return Moved;
 }

 // Fallen leaves are decals with bare ground between them, black in the shade.
 static int32 LayLitter(const TArray<AStaticMeshActor*>& Actors){
  auto* Parent=LoadObject<UMaterialInterface>(nullptr,TEXT("/Game/Trees/M_Litter.M_Litter"),nullptr,LOAD_NoWarn|LOAD_Quiet);
  if(!Parent)return 0;
  int32 Laid=0;
  for(AStaticMeshActor* A:Actors){
   UStaticMeshComponent* C=A?A->GetStaticMeshComponent():nullptr;
   if(!C||!C->GetStaticMesh()||!C->GetStaticMesh()->GetName().StartsWith(TEXT("Decal_")))continue;
   UMaterialInterface* Old=C->GetMaterial(0);
   if(!Old||!Old->GetName().Contains(TEXT("leaves")))continue;
   if(UTexture* T=Picture(Old)){
    auto* D=UMaterialInstanceDynamic::Create(Parent,A);
    D->SetTextureParameterValue(TEXT("Tex"),T);C->SetMaterial(0,D);++Laid;
   }
  }
  return Laid;
 }

 static void Show(FMap& M,bool On){
  if(M.Visible==On)return;
  M.Visible=On;
  for(const auto& C:M.Parts)if(C.IsValid())C->SetVisibility(On);
 }

public:
 // After the static actors of the map stand and have their materials.
 void Load(UWorld* W,const FString& Base,uint32 MapId,const TArray<AStaticMeshActor*>& Actors){
  if(!W||MapId==0||MapId>=uint32(MapCount)||Maps[MapId].Loaded)return;
  FMap& M=Maps[MapId];
  M.Loaded=true;
  if(Litter)UE_LOG(LogTemp,Display,TEXT("Trees %s litter=%d"),MapTag(MapId),LayLitter(Actors));
  if(!Enabled)return;
  const double T0=FPlatformTime::Seconds();
  const FString File=Base/TEXT("Trees")/MapTag(MapId);
  TArray<uint8> Raw;FString Text;TSharedPtr<FJsonObject> Info;
  if(!FFileHelper::LoadFileToArray(Raw,*(File+TEXT(".bin")),FILEREAD_Silent)||Raw.Num()<8||FMemory::Memcmp(Raw.GetData(),"TR02",4)!=0||
     !FFileHelper::LoadFileToString(Text,*(File+TEXT(".json")))||
     !FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Text),Info)||!Info.IsValid())return;
  int32 Groups=0,Count=0;int64 Pos=8;
  FMemory::Memcpy(&Groups,Raw.GetData()+4,4);
  AActor* Owner=W->SpawnActor<AActor>();
  if(!Owner)return;
  Owner->SetRootComponent(NewObject<USceneComponent>(Owner));
  Owner->GetRootComponent()->RegisterComponent();
  bool Whole=true;
  for(int32 G=0;G<Groups;++G){
   int32 Head[3];  // kind, far, count
   if(Pos+12>Raw.Num()){Whole=false;break;}
   FMemory::Memcpy(Head,Raw.GetData()+Pos,12);Pos+=12;
   const int64 Size=int64(Head[2])*Floats*4;
   const bool Shoot=Head[0]>=Shoots;
   if(Shoot)Head[0]-=Shoots;
   if(Head[0]<0||Head[0]>=4*int32(UE_ARRAY_COUNT(Species))||Head[2]<0||Pos+Size>Raw.Num()){Whole=false;break;}
   const float* R=reinterpret_cast<const float*>(Raw.GetData()+Pos);Pos+=Size;
   if(Shoot&&!Feet)continue;
   TArray<FTransform> At;TArray<float> Data;
   At.Reserve(Head[2]);Data.Reserve(Head[2]*Custom);
   for(int32 I=0;I<Head[2];++I,R+=Floats){
    At.Emplace(FQuat(R[3],R[4],R[5],R[6]).GetNormalized(),FVector(R[0],R[1],R[2]+(Feet?0.f:R[15])),FVector(R[7],R[8],R[9]));
    Data.Append(R+10,Custom);
   }
   UStaticMesh* Near=Mesh(Head[0],false);
   if(!Near){Whole=false;continue;}
   // Limbs are lost among the leaves from afar.
   const bool Wood=Head[0]%4==Limb;
   M.Parts.Add(Part(Owner,Near,At,Data,Head[1]>0?Head[1]:Wood?9000:0,false));
   // Small bushes cast no shadow of their own: the old cards still do.
   if(Head[1]==0&&!Wood)if(UStaticMesh* Coarse=Mesh(Head[0],true))M.Parts.Add(Part(Owner,Coarse,At,Data,0,true));
   Count+=Head[2];
  }
  const int32 Hidden=Count>0&&Whole?HideLeaves(Base,Info,Actors):0;
  const int32 Down=Feet&&Whole?LetDown(Info,Actors):0;
  UE_LOG(LogTemp,Display,TEXT("Trees %s trees=%d instances=%d hidden=%d down=%d whole=%d load_ms=%.1f"),MapTag(MapId),
         int32(Info->GetNumberField(TEXT("trees"))),Count,Hidden,Down,Whole?1:0,1000.*(FPlatformTime::Seconds()-T0));
 }

 void Hide(){if(ShownMap<uint32(MapCount))Show(Maps[ShownMap],false);ShownMap=MAX_uint32;}
 // The map was left and its actors are gone.
 void Unload(uint32 MapId){
  if(MapId>=uint32(MapCount))return;
  if(ShownMap==MapId)ShownMap=MAX_uint32;
  for(const auto& C:Maps[MapId].Parts)if(C.IsValid())if(AActor* A=C->GetOwner())A->Destroy();
  Maps[MapId]=FMap();
 }
 void Tick(uint32 MapId,bool Visible){
  if(!Visible||MapId>=uint32(MapCount)){Hide();return;}
  if(ShownMap!=MapId){Hide();ShownMap=MapId;}
  Show(Maps[MapId],true);
 }
};

} // namespace Ashen
