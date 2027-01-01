#pragma once

#include "Components/InstancedStaticMeshComponent.h"
#include "CoreMinimal.h"
#include "Engine/StaticMesh.h"
#include "Engine/StaticMeshActor.h"
#include "Engine/World.h"
#include "HAL/FileManager.h"
#include "HAL/PlatformMisc.h"
#include "Misc/FileHelper.h"
#include "Misc/Paths.h"
#include "Serialization/JsonSerializer.h"

// Bone floors, piles and walls of L00 with real relief, plus single bones of
// the game lying on them (Tools/l00_bones.sh). Drawing only: no collision, the
// floor itself belongs to Source. RB_BONES=0 or a missing import keeps the
// old picture. /Game/L00Bones2 is the finer second pass (same tool); it is used
// when imported, RB_BONES_FINE=0 returns to the first.
namespace Ashen {
class FBones {
 FString Set=TEXT("L00Bones");
 UStaticMesh* Asset(const FString& Name) const{
  return LoadObject<UStaticMesh>(nullptr,*FString::Printf(TEXT("/Game/%s/%s.%s"),*Set,*Name,*Name),nullptr,
   LOAD_NoWarn|LOAD_Quiet|LOAD_NoRedirects);
 }
 static AStaticMeshActor* Actor(UWorld* W,UStaticMesh* M){
  AStaticMeshActor* A=W->SpawnActor<AStaticMeshActor>(FVector::ZeroVector,FRotator::ZeroRotator);
  if(!A)return nullptr;
  auto* C=A->GetStaticMeshComponent();
  C->SetMobility(EComponentMobility::Movable);A->SetActorEnableCollision(false);
  C->SetStaticMesh(M);C->SetMobility(EComponentMobility::Static);
  return A;
 }
public:
 int32 Floors=0,Models=0,Loose=0;
 TArray<UInstancedStaticMeshComponent*> LooseComps;
 const FString& SetName() const{return Set;}
 const TArray<UInstancedStaticMeshComponent*>& LooseComponents() const{return LooseComps;}

 // Call once the L00 scene is loaded. Works on original and refined sectors
 // alike: only their bone slots are hidden, the relief surface takes its place.
 // New actors join the scene's list, so scene switching hides them too.
 void Load(UWorld* W,const FString& Base,TArray<AStaticMeshActor*>& Static){
  if(!W||FPlatformMisc::GetEnvironmentVariable(TEXT("RB_BONES"))==TEXT("0"))return;
  if(FPlatformMisc::GetEnvironmentVariable(TEXT("RB_BONES_FINE"))!=TEXT("0")&&
     IFileManager::Get().FileSize(*(Base/TEXT("L00Bones2/ready.json")))>0&&
     LoadObject<UMaterialInterface>(nullptr,TEXT("/Game/L00Bones2/Materials/M_Hide.M_Hide"),nullptr,LOAD_NoWarn|LOAD_Quiet))
   Set=TEXT("L00Bones2");
  if(IFileManager::Get().FileSize(*(Base/Set/TEXT("ready.json")))<=0)return;
  auto* Hide=LoadObject<UMaterialInterface>(nullptr,*FString::Printf(TEXT("/Game/%s/Materials/M_Hide.M_Hide"),*Set),nullptr,LOAD_NoWarn|LOAD_Quiet);
  if(!Hide)return;
  TArray<AStaticMeshActor*> Added;
  for(AStaticMeshActor* A:Static){
   auto* C=A->GetStaticMeshComponent();
   const UStaticMesh* Old=C->GetStaticMesh();
   if(!Old||!Old->GetPathName().StartsWith(TEXT("/Game/L00")))continue;
   const FString Name=Old->GetName();
   if(Name.StartsWith(TEXT("Detail"))){
    if(UStaticMesh* M=Asset(Name)){
     C->SetMobility(EComponentMobility::Movable);
     C->EmptyOverrideMaterials();C->SetStaticMesh(M);
     C->SetMobility(EComponentMobility::Static);++Models;
    }
    continue;
   }
   if(!Name.StartsWith(TEXT("Sector"))&&Name!=TEXT("L00Stone"))continue;
   TArray<int32> Slots;
   for(int32 I=0;I<C->GetNumMaterials();++I)
    if(const auto* M=C->GetMaterial(I);M&&M->GetName().Contains(TEXT("bones")))Slots.Add(I);
   if(Slots.IsEmpty())continue;
   UStaticMesh* M=Asset(Name);if(!M)continue;
   if(AStaticMeshActor* New=Actor(W,M)){
    for(int32 I:Slots)C->SetMaterial(I,Hide);
    Added.Add(New);++Floors;
   }
  }
  LoadLoose(W,Base,Added);
  Static.Append(Added);
 }

private:
 // Single skulls and bones of the game: one actor, one component per shape.
 void LoadLoose(UWorld* W,const FString& Base,TArray<AStaticMeshActor*>& Added){
  FString Json;TSharedPtr<FJsonObject> Root;
  if(!FFileHelper::LoadFileToString(Json,*(Base/Set/TEXT("loose.json")))||
     !FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Json),Root)||!Root.IsValid())return;
  AStaticMeshActor* A=Actor(W,nullptr);
  if(!A)return;
  for(const auto& Pair:Root->Values){
   UStaticMesh* M=Asset(FString(Pair.Key));
   if(!M||!Pair.Value.IsValid()||Pair.Value->Type!=EJson::Array)continue;
   TArray<FTransform> At;
   for(const auto& Row:Pair.Value->AsArray()){
    if(!Row.IsValid()||Row->Type!=EJson::Array)continue;
    const auto& V=Row->AsArray();if(V.Num()!=13)continue;
    double N[13];bool Valid=true;
    for(int32 I=0;I<13;++I)if(!V[I].IsValid()||!V[I]->TryGetNumber(N[I])||!FMath::IsFinite(N[I])){Valid=false;break;}
    if(!Valid||N[12]<=0.)continue;
    const FMatrix R(FPlane(N[3],N[4],N[5],0),FPlane(N[6],N[7],N[8],0),FPlane(N[9],N[10],N[11],0),FPlane(0,0,0,1));
    At.Emplace(FQuat(R).GetNormalized(),FVector(N[0],N[1],N[2]),FVector(N[12]));
   }
   if(At.IsEmpty())continue;
   auto* C=NewObject<UInstancedStaticMeshComponent>(A);
   C->SetMobility(EComponentMobility::Static);
   C->SetCollisionEnabled(ECollisionEnabled::NoCollision);
   C->SetStaticMesh(M);
   // Lit by Lumen and casting shadows, but too small to feed either field.
   C->bAffectDynamicIndirectLighting=false;C->bAffectDistanceFieldLighting=false;
   C->SetupAttachment(A->GetRootComponent());
   C->AddInstances(At,false,true);
   C->RegisterComponent();
   A->AddInstanceComponent(C);
   LooseComps.Add(C);
   Loose+=At.Num();
  }
  Added.Add(A);
 }
};
} // namespace Ashen
