#pragma once

#include "CoreMinimal.h"
#include "AshenMover.h"
#include "Engine/StaticMesh.h"
#include "Engine/StaticMeshActor.h"
#include "Misc/FileHelper.h"
#include "Misc/PackageName.h"
#include "Serialization/JsonSerializer.h"

namespace Ashen {

// Optional AR04 L00 actors. The world owns the actors created by FReborn::Mesh.
class FEntrance {
 struct FPart {
  mutable FMover Motion;
  TWeakObjectPtr<AStaticMeshActor> Actor;
  FTransform Rest = FTransform::Identity;

  void Hide() const {
   Motion.Clear();if(auto* A=Actor.Get())A->SetActorHiddenInGame(true);
  }

  void Show(const FTransform& Pose) const {
   if(auto* A=Actor.Get()){
    // Always position a hidden actor before revealing it, including after F9.
    Motion.Set(A,Pose);
    if(A->IsHidden())A->SetActorHiddenInGame(false);
   }
  }
 };
 FPart Key,Inserted,Door;
 uint32 ActiveGeneration=0;
 bool KeyVisible=false,DoorStarted=false,DoorFinished=false,FinalDoor=false;
 uint32 PreviousSlide=64;

 static FVector ToUE(const FVector& Source){return FVector(Source.X-1408.f,320.f-Source.Y,Source.Z+416.f)*2.54f;}

 // The final door pair is the door01 layout rotated -90 degrees in Source
 // (+90 in UE, whose Y is mirrored) about each part's own Source anchor,
 // which preserves the mesh offset from its func_door body.
 static FTransform FinalRest(const FTransform& Rest,const FVector& FirstAnchor,const FVector& FinalAnchor){
  const FQuat Layout(FVector::UpVector,FMath::DegreesToRadians(90.f));
  const FVector Location=ToUE(FinalAnchor)+Layout.RotateVector(Rest.GetLocation()-ToUE(FirstAnchor));
  return FTransform(Layout*Rest.GetRotation(),Location,Rest.GetScale3D());
 }

public:
 void Tick(){Key.Motion.Tick();Inserted.Motion.Tick();Door.Motion.Tick();}
 int32 ModelCount() const {
  return int32(Key.Actor.IsValid())+int32(Inserted.Actor.IsValid())+int32(Door.Actor.IsValid());
 }

 // Called once from Init after loading L00. Missing rows never prevent play.
 template<class TMesh>
 void Load(const FString& Base,TMesh&& Mesh){
  FString Json;
  TSharedPtr<FJsonObject> Root;
  const TArray<TSharedPtr<FJsonValue>>* Rows=nullptr;
  if(!FFileHelper::LoadFileToString(Json,*(Base/TEXT("L00Entrance/entrance.json")))||
     !FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Json),Root)||!Root.IsValid()||
     !Root->TryGetArrayField(TEXT("rows"),Rows)||Rows->Num()!=3)return;

  FPart* Parts[]={&Key,&Inserted,&Door};
  for(int32 I=0;I<3;++I){
   FPart& Part=*Parts[I];
   const auto& Row=(*Rows)[I];
   if(Part.Actor.IsValid()||!Row.IsValid()||Row->Type!=EJson::Array)continue;
   const auto& V=Row->AsArray();
   if(V.Num()!=7||!V[0].IsValid()||V[0]->Type!=EJson::String)continue;
   const FString Path=V[0]->AsString();
   if(!Path.StartsWith(TEXT("/Game/L00Entrance/"),ESearchCase::CaseSensitive)||
      !FPackageName::IsValidObjectPath(Path))continue;
   bool Valid=true;
   for(int32 J=1;J<7;++J){
    if(!V[J].IsValid()||V[J]->Type!=EJson::Number||!FMath::IsFinite(V[J]->AsNumber())){
     Valid=false;break;
    }
   }
   if(!Valid)continue;
   UStaticMesh* Asset=LoadObject<UStaticMesh>(nullptr,Path,{},LOAD_NoWarn|LOAD_NoRedirects);
   if(!Asset)continue;
   const FVector Position(V[1]->AsNumber(),V[2]->AsNumber(),V[3]->AsNumber());
   const FRotator Rotation(V[5]->AsNumber(),V[6]->AsNumber(),V[4]->AsNumber());
   Part.Rest=FTransform(Rotation,Position);
   Part.Actor=Mesh(Asset,Position,Rotation,true);
   Part.Hide();
  }
 }

 void Hide() const {
  Key.Hide();Inserted.Hide();Door.Hide();
 }

 void Reset(){
  Hide();
  ActiveGeneration=0;
  KeyVisible=DoorStarted=DoorFinished=FinalDoor=false;
  PreviousSlide=64;
 }

 template<class TEntities>
 void Apply(uint32 MapId,uint32 Generation,uint32 Flags,const TEntities& Data,bool Verify,TFunctionRef<void(const FString&)> Note){
  if(Generation==0||MapId!=0){
   if(ActiveGeneration)Reset();
   return;
  }
  if(Generation!=ActiveGeneration){
   Reset();
   ActiveGeneration=Generation;
  }
  const bool ShowKey=(Flags&(1u<<16))!=0&&Key.Actor.IsValid();
  if(ShowKey)Key.Show(Data.KeyPose.IsSet()?Data.KeyPose.GetValue():Key.Rest);
  else Key.Hide();
  if(Verify&&ShowKey!=KeyVisible)Note(ShowKey?TEXT("L00Entrance key=visible"):TEXT("L00Entrance key=hidden"));
  KeyVisible=ShowKey;

  // Bit 6: bits 17..30 describe door04/socle_end instead of door01. The
  // pairs are never observed together, so Door and Inserted serve both.
  const bool Final=(Flags&(1u<<6))!=0;
  if(Final!=FinalDoor){FinalDoor=Final;DoorStarted=DoorFinished=false;PreviousSlide=64;}
  const bool HasDoor=(Flags&(1u<<17))!=0;
  const uint32 Slide=FMath::Min((Flags>>18)&127u,64u);
  if(HasDoor){
   const FTransform DoorBase=Final?FinalRest(Door.Rest,FVector(-638.86f,-3790.98f,352.f),FVector(1577.02f,2758.86f,192.f)):Door.Rest;
   FTransform Pose=DoorBase;
   // door01 travels +X in Source (+X in UE); door04 travels -Y (+Y in UE).
   const float Raw=Data.Travel[int(Final)];
   const float Distance=Raw>=0&&FMath::Abs(Raw-float(Slide))<=.51f?FMath::Min(Raw,64.f):float(Slide);
   Pose.AddToTranslation(Final?FVector(0.f,2.54f*Distance,0.f):FVector(2.54*Distance,0,0));
   Door.Show(Pose);
   // door01 opens once per generation. A missing sample is not a stop.
   if(Verify&&Door.Actor.IsValid()){
    if(!DoorStarted&&Slide>PreviousSlide){
     DoorStarted=true;
     Note(FString::Printf(TEXT("L00Entrance door=start slide=%u"),Slide));
    }
    if(DoorStarted&&!DoorFinished&&Slide==64){
     DoorFinished=true;
     Note(TEXT("L00Entrance door=end slide=64"));
    }
    PreviousSlide=Slide;
   }
  }else Door.Hide();

  // Only an intermediate lock reading proves a turn, not the resting
  // endpoints or time elapsed since pickup. Never slide the key with the door.
  const uint32 Step=(Flags>>26)&31u;
  if(((MoversOn()&&(Flags&128u))||((Flags&(1u<<25))&&Step>0&&Step<31))&&(!HasDoor||Slide==0)){
   const FTransform InsertedBase=Final?FinalRest(Inserted.Rest,FVector(-647.5f,-3800.f,240.5f),FVector(1568.f,2767.5f,80.5f)):Inserted.Rest;
   // The final lock turns about the layout-rotated axis (+90 degrees in UE).
   const float Raw=Data.LockTurn[int(Final)],Quantized=90.f*Step/31.f;
   const float Angle=(Flags&(1u<<25))&&Raw>=0&&FMath::Abs(Raw-Quantized)<1.5f?FMath::Min(Raw,90.f):Quantized;
   const FQuat Turn(Final?FVector(-1.f,0.f,0.f):FVector::RightVector,FMath::DegreesToRadians(Angle));
   FTransform Pose=InsertedBase;
   Pose.SetRotation(Turn*InsertedBase.GetRotation());
   Inserted.Show(Pose);
  }else Inserted.Hide();
 }
};

} // namespace Ashen
