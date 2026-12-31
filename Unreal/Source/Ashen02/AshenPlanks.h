#pragma once

#include "CoreMinimal.h"
#include "Engine/StaticMesh.h"
#include "Engine/StaticMeshActor.h"
#include "Misc/FileHelper.h"
#include "Misc/PackageName.h"
#include "Serialization/JsonSerializer.h"

namespace Ashen {

// Optional L00 plank props driven by the PL01 AR04 suffix.
class FPlanks {
 TArray<TWeakObjectPtr<AStaticMeshActor>> Boards;
 TWeakObjectPtr<AStaticMeshActor> Beam;
 uint32 ActiveGeneration=0;
 int32 PreviousMask=-1;

 void HideAll(){
  for(auto& Board:Boards)if(auto* A=Board.Get())A->SetActorHiddenInGame(true);
  if(auto* A=Beam.Get())A->SetActorHiddenInGame(true);
 }

public:
 int32 InstanceCount() const {
  int32 Count=Beam.IsValid()?1:0;
  for(const auto& Board:Boards)Count+=Board.IsValid()?1:0;
  return Count;
 }
 int32 ModelCount() const {
  // Distinct loaded meshes, not actors: the four boards share one model.
  TSet<UStaticMesh*> Models;
  for(const auto& Board:Boards)if(auto* A=Board.Get())if(UStaticMesh* M=A->GetStaticMeshComponent()->GetStaticMesh())Models.Add(M);
  if(auto* A=Beam.Get())if(UStaticMesh* M=A->GetStaticMeshComponent()->GetStaticMesh())Models.Add(M);
  return Models.Num();
 }

 template<class TMesh>
 void Load(const FString& Base,TMesh&& Mesh,bool PreferMaterials=false){
  FString Json;TSharedPtr<FJsonObject> Root;const TArray<TSharedPtr<FJsonValue>>* Rows=nullptr;
  Boards.SetNum(4);
  if(FFileHelper::LoadFileToString(Json,*(Base/TEXT("L00Planks/planks.json")))&&
     FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Json),Root)&&Root.IsValid()&&
     Root->TryGetArrayField(TEXT("rows"),Rows)&&Rows->Num()==4){
   const FString Expected=TEXT("/Game/L00Planks/Planks/StaticMeshes/Planks.Planks");
   for(int32 RowIndex=0;RowIndex<4;++RowIndex){
    const auto& Row=(*Rows)[RowIndex];
    if(!Row.IsValid()||Row->Type!=EJson::Array)continue;
    const auto& V=Row->AsArray();if(V.Num()!=7||!V[0].IsValid()||V[0]->Type!=EJson::String||V[0]->AsString()!=Expected)continue;
    bool Valid=true;
    for(int32 I=1;I<7;++I)if(!V[I].IsValid()||V[I]->Type!=EJson::Number||!FMath::IsFinite(V[I]->AsNumber())){Valid=false;break;}
    if(!Valid||!FPackageName::IsValidObjectPath(Expected))continue;
    UStaticMesh* Asset=LoadObject<UStaticMesh>(nullptr,*Expected,{},LOAD_NoWarn|LOAD_NoRedirects);if(!Asset)continue;
    const FVector Position(V[1]->AsNumber(),V[2]->AsNumber(),V[3]->AsNumber());
    const FRotator Rotation(V[5]->AsNumber(),V[6]->AsNumber(),V[4]->AsNumber());
    auto* Actor=Mesh(Asset,Position,Rotation,true);Actor->SetActorHiddenInGame(true);Boards[RowIndex]=Actor;
   }
  }
  FString BeamPath=TEXT("/Game/Lab/Details/Details/StaticMeshes/Detail016.Detail016");
  if(PreferMaterials){
   const FString MaterialsPath=TEXT("/Game/L00Materials/Details/Details/StaticMeshes/Detail016.Detail016");
   if(FPackageName::IsValidObjectPath(MaterialsPath)&&
      LoadObject<UStaticMesh>(nullptr,*MaterialsPath,{},LOAD_NoWarn|LOAD_NoRedirects))BeamPath=MaterialsPath;
  }
  if(FPackageName::IsValidObjectPath(BeamPath))if(UStaticMesh* Asset=LoadObject<UStaticMesh>(nullptr,*BeamPath,{},LOAD_NoWarn|LOAD_NoRedirects)){
   auto* Actor=Mesh(Asset,FVector::ZeroVector,FRotator::ZeroRotator,true);Actor->SetActorHiddenInGame(true);Beam=Actor;
  }
 }

 void Reset(bool Verify,TFunctionRef<void(const FString&)> Note){
  if(Verify&&PreviousMask>=0&&PreviousMask!=0)Note(TEXT("L00Planks mask=0"));
  HideAll();ActiveGeneration=0;PreviousMask=-1;
 }

 void Apply(uint32 MapId,uint32 Generation,bool Present,uint32 Mask,const float* Source,
            bool Verify,TFunctionRef<void(const FString&)> Note,
            TFunctionRef<void(const AStaticMeshActor*)> Break){
  if(MapId!=0||!Generation){Reset(Verify,Note);return;}
  if(ActiveGeneration!=Generation){Reset(Verify,Note);ActiveGeneration=Generation;}
  // No PL01 in this sample: keep the last visibility through short
  // dropouts.  With PL01 present the mask is the bridge's event state
  // (positively matched boards, latched destruction after clip.Kill),
  // so visibility simply follows it; no counting happens here, which
  // also means a beam-only sample can never latch later boards away.
  if(!Present)return;
  for(int32 I=0;I<Boards.Num()&&I<4;++I)
   if(auto* A=Boards[I].Get()){
    // The board bits are latched, so losing one is always destruction.
    if(PreviousMask>=0&&(PreviousMask&(1<<I))&&!(Mask&(1u<<I)))Break(A);
    A->SetActorHiddenInGame((Mask&(1u<<I))==0);
   }
  if(auto* A=Beam.Get()){
   A->SetActorHiddenInGame((Mask&(1u<<4))==0);
   if(Mask&(1u<<4))A->SetActorLocationAndRotation(FVector(Source[0]-1408.f,320.f-Source[1],Source[2]+416.f)*2.54f,
      FRotator(-Source[3],-Source[4],Source[5]),false,nullptr,ETeleportType::TeleportPhysics);
  }
  if(PreviousMask!=int32(Mask)){
   // Short mask-change log, also for manual play (no Verify needed).
   UE_LOG(LogTemp,Display,TEXT("L00Planks mask=%u"),Mask);
   if(Verify)Note(FString::Printf(TEXT("L00Planks mask=%u"),Mask));
  }
  PreviousMask=int32(Mask);
 }
};

} // namespace Ashen
