#pragma once

#include "CoreMinimal.h"
#include "Engine/StaticMesh.h"
#include "Engine/StaticMeshActor.h"
#include "Misc/FileHelper.h"
#include "Misc/PackageName.h"
#include "Serialization/JsonSerializer.h"

namespace Ashen {

// Optional L00 tunnel boards and tracked crates driven by the TN01 AR04 suffix.
class FTunnel {
 TArray<TWeakObjectPtr<AStaticMeshActor>> Boards;
 TArray<TWeakObjectPtr<AStaticMeshActor>> Crates;
 uint32 ActiveGeneration=0;
 int32 PreviousMask=-1;
 int32 Missing[6]={}; // consecutive samples without a shown board or crate

 // Hide after a few empty samples; the owner decides if it was a break.
 void Drop(AStaticMeshActor* A,int32 Slot,TFunctionRef<void(const AStaticMeshActor*)> Break){
  if(A->IsHidden()||++Missing[Slot]<4)return;
  Break(A);A->SetActorHiddenInGame(true);
 }

 void HideAll(){
  for(auto& A:Boards)if(auto* Actor=A.Get())Actor->SetActorHiddenInGame(true);
  for(auto& A:Crates)if(auto* Actor=A.Get())Actor->SetActorHiddenInGame(true);
 }

public:
 int32 InstanceCount() const {
  int32 Count=0;
  for(const auto& A:Boards)Count+=A.IsValid()?1:0;
  for(const auto& A:Crates)Count+=A.IsValid()?1:0;
  return Count;
 }
 int32 ModelCount() const {
  return (Boards.ContainsByPredicate([](const auto& A){return A.IsValid();})?1:0)+
         (Crates.ContainsByPredicate([](const auto& A){return A.IsValid();})?1:0);
 }

 template<class TMesh>
 void Load(const FString& Base,TMesh&& Mesh){
  Boards.SetNum(3);Crates.SetNum(3);
  FString Json;TSharedPtr<FJsonObject> Root;const TArray<TSharedPtr<FJsonValue>>* Rows=nullptr;
  const FString BoardPath=TEXT("/Game/L00Planks/Planks/StaticMeshes/Planks.Planks");
  const FString CratePath=TEXT("/Game/L00Tunnel/TunnelCrate/TunnelCrate/StaticMeshes/TunnelCrate.TunnelCrate");
  if(FFileHelper::LoadFileToString(Json,*(Base/TEXT("L00Tunnel/tunnel.json")))&&
     FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Json),Root)&&Root.IsValid()&&
     Root->TryGetArrayField(TEXT("rows"),Rows)&&Rows->Num()==3){
   for(int32 I=0;I<3;++I){
    const auto& Row=(*Rows)[I];if(!Row.IsValid()||Row->Type!=EJson::Array)continue;
    const auto& V=Row->AsArray();if(V.Num()!=7||!V[0].IsValid()||V[0]->Type!=EJson::String||V[0]->AsString()!=BoardPath)continue;
    bool Valid=true;for(int32 J=1;J<7;++J)if(!V[J].IsValid()||V[J]->Type!=EJson::Number||!FMath::IsFinite(V[J]->AsNumber())){Valid=false;break;}
    if(!Valid)continue;
    UStaticMesh* Asset=LoadObject<UStaticMesh>(nullptr,*BoardPath,{},LOAD_NoWarn|LOAD_NoRedirects);if(!Asset)continue;
    auto* Actor=Mesh(Asset,FVector(V[1]->AsNumber(),V[2]->AsNumber(),V[3]->AsNumber()),
      FRotator(V[5]->AsNumber(),V[6]->AsNumber(),V[4]->AsNumber()),true);
    Actor->SetActorHiddenInGame(true);Boards[I]=Actor;
   }
  }
  FString DeclaredCrate;
  if(Root.IsValid()&&Root->TryGetStringField(TEXT("crate_asset"),DeclaredCrate)&&DeclaredCrate==CratePath&&FPackageName::IsValidObjectPath(CratePath))
   if(UStaticMesh* Asset=LoadObject<UStaticMesh>(nullptr,*CratePath,{},LOAD_NoWarn|LOAD_NoRedirects))
   for(int32 I=0;I<3;++I){auto* Actor=Mesh(Asset,FVector::ZeroVector,FRotator::ZeroRotator,true);Actor->SetActorHiddenInGame(true);Crates[I]=Actor;}
 }

 void Reset(bool Verify,TFunctionRef<void(const FString&)> Note){
  if(Verify&&PreviousMask>=0&&PreviousMask!=0)Note(TEXT("L00Tunnel mask=0"));
  HideAll();ActiveGeneration=0;PreviousMask=-1;
 }

 void Apply(uint32 MapId,uint32 Generation,bool Present,uint32 Mask,const float* Source,
            bool Verify,TFunctionRef<void(const FString&)> Note,
            TFunctionRef<void(const AStaticMeshActor*)> Break){
  if(MapId!=0||!Generation||!Present){Reset(Verify,Note);return;}
  if(ActiveGeneration!=Generation){Reset(Verify,Note);ActiveGeneration=Generation;}
  for(int32 I=0;I<Boards.Num();++I)if(auto* A=Boards[I].Get()){
   if(Mask&(1u<<I)){Missing[I]=0;A->SetActorHiddenInGame(false);}else Drop(A,I,Break);
  }
  for(int32 I=0;I<Crates.Num();++I)if(auto* A=Crates[I].Get()){
   const int32 O=I*6;
   // A tracked crate that Source no longer reports keeps its bit with a zero pose.
   const bool Visible=(Mask&(1u<<(I+3)))!=0&&(Source[O]!=0.f||Source[O+1]!=0.f||Source[O+2]!=0.f);
   if(!Visible)Drop(A,I+3,Break);
   else{Missing[I+3]=0;A->SetActorHiddenInGame(false);A->SetActorLocationAndRotation(
    FVector(Source[O]-1408.f,320.f-Source[O+1],Source[O+2]+416.f)*2.54f,
    FRotator(-Source[O+3],-Source[O+4],Source[O+5]),false,nullptr,ETeleportType::TeleportPhysics);}
  }
  if(Verify&&PreviousMask!=int32(Mask))Note(FString::Printf(TEXT("L00Tunnel mask=%u"),Mask));
  PreviousMask=int32(Mask);
 }
};

} // namespace Ashen
