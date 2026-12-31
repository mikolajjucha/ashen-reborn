#pragma once

#include "CoreMinimal.h"
#include "AshenMover.h"
#include "Engine/StaticMesh.h"
#include "Engine/StaticMeshActor.h"
#include "Misc/FileHelper.h"
#include "Misc/PackageName.h"
#include "Serialization/JsonSerializer.h"

namespace Ashen {

// Optional L00 gate driven only by the newest validated AR04 gate sample.
class FGate {
 struct FPart {
  mutable FMover Motion;
  TWeakObjectPtr<AStaticMeshActor> Actor;
  FTransform Rest=FTransform::Identity;
  bool Visible=false;

  void Hide() {
   Motion.Clear();if(auto* A=Actor.Get())A->SetActorHiddenInGame(true);
   Visible=false;
  }
  void Show(const FTransform& Pose) {
   if(auto* A=Actor.Get()){
    Motion.Set(A,Pose);
    if(A->IsHidden())A->SetActorHiddenInGame(false);
    Visible=true;
   }
  }
 };
 FPart Grid,Lever;
 uint32 ActiveGeneration=0,PreviousLift=0;
 bool LiftStarted=false,LiftFinished=false;

public:
 void Tick(){Grid.Motion.Tick();Lever.Motion.Tick();}
 int32 ModelCount() const { return int32(Grid.Actor.IsValid())+int32(Lever.Actor.IsValid()); }

 template<class TMesh>
 void Load(const FString& Base,TMesh&& Mesh){
  FString Json;TSharedPtr<FJsonObject> Root;const TArray<TSharedPtr<FJsonValue>>* Rows=nullptr;
  if(!FFileHelper::LoadFileToString(Json,*(Base/TEXT("L00Gate/gate.json")))||
     !FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Json),Root)||!Root.IsValid()||
     !Root->TryGetArrayField(TEXT("rows"),Rows)||Rows->Num()!=2)return;
  FPart* Parts[]={&Grid,&Lever};
  const TCHAR* Expected[]={TEXT("/Game/L00Gate/Gate/StaticMeshes/GateGrid.GateGrid"),TEXT("/Game/L00Gate/Gate/StaticMeshes/GateLever.GateLever")};
  for(int32 I=0;I<2;I++){
   FPart& Part=*Parts[I];const auto& Row=(*Rows)[I];
   if(!Row.IsValid()||Row->Type!=EJson::Array)continue;
   const auto& V=Row->AsArray();if(V.Num()!=7||!V[0].IsValid()||V[0]->Type!=EJson::String)continue;
   const FString Path=V[0]->AsString();
   if(Path!=Expected[I]||
      !FPackageName::IsValidObjectPath(Path))continue;
   bool Valid=true;
   for(int32 J=1;J<7;J++)if(!V[J].IsValid()||V[J]->Type!=EJson::Number||!FMath::IsFinite(V[J]->AsNumber())){Valid=false;break;}
   if(!Valid)continue;
   UStaticMesh* Asset=LoadObject<UStaticMesh>(nullptr,*Path,{},LOAD_NoWarn|LOAD_NoRedirects);if(!Asset)continue;
   const FVector Position(V[1]->AsNumber(),V[2]->AsNumber(),V[3]->AsNumber());
   // Manifest angles are [roll, -pitch, -yaw], as in AshenEntrance rows.
   const FRotator Rotation(V[5]->AsNumber(),V[6]->AsNumber(),V[4]->AsNumber());
   Part.Rest=FTransform(Rotation,Position);Part.Actor=Mesh(Asset,Position,Rotation,true);Part.Hide();
  }
 }

 void Reset(bool Verify,TFunctionRef<void(const FString&)> Note){
  if(Verify&&Grid.Visible)Note(TEXT("L00Gate grid=hidden"));
  if(Verify&&Lever.Visible)Note(TEXT("L00Gate lever=hidden"));
  Grid.Hide();Lever.Hide();ActiveGeneration=0;PreviousLift=0;LiftStarted=LiftFinished=false;
 }
 void Reset(){
  Grid.Hide();Lever.Hide();ActiveGeneration=0;PreviousLift=0;LiftStarted=LiftFinished=false;
 }

 void Apply(uint32 MapId,uint32 Generation,bool HasLift,uint16 Lift,bool HasPitch,uint16 Pitch,
            bool Verify,TFunctionRef<void(const FString&)> Note){
  if(!HasLift&&!HasPitch){Reset(Verify,Note);return;}
  if(MapId!=0||!Generation){Reset(Verify,Note);return;}
  if(ActiveGeneration!=Generation){Reset(Verify,Note);ActiveGeneration=Generation;}
  const bool WasGridVisible=Grid.Visible,WasLeverVisible=Lever.Visible;
  const bool ShowGrid=HasLift&&Grid.Actor.IsValid();
  const bool ShowLever=HasPitch&&Lever.Actor.IsValid();
  FTransform GridPose=Grid.Rest;if(ShowGrid)GridPose.AddToTranslation(FVector(0,0,double(Lift)*0.254));
  FTransform LeverPose=Lever.Rest;
  if(ShowLever){FRotator R=Lever.Rest.Rotator();R.Pitch=180.f-float(Pitch)*0.1f;LeverPose.SetRotation(R.Quaternion());}
  if(ShowGrid)Grid.Show(GridPose);else Grid.Hide();
  if(ShowLever)Lever.Show(LeverPose);else Lever.Hide();
  if(Verify){
   if(WasGridVisible!=ShowGrid)Note(ShowGrid?TEXT("L00Gate grid=visible"):TEXT("L00Gate grid=hidden"));
   if(WasLeverVisible!=ShowLever)Note(ShowLever?TEXT("L00Gate lever=visible"):TEXT("L00Gate lever=hidden"));
   if(ShowGrid){
    if(!LiftStarted&&Lift>PreviousLift){LiftStarted=true;Note(FString::Printf(TEXT("L00Gate lift=start value=%u"),uint32(Lift)));}
    if(LiftStarted&&!LiftFinished&&Lift==3200){LiftFinished=true;Note(TEXT("L00Gate lift=end value=3200"));}
    PreviousLift=Lift;
   }
  }
 }
};

} // namespace Ashen
