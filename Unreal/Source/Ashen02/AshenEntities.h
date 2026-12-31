#pragma once

#include "CoreMinimal.h"
#include "Engine/Texture.h"
#include "Components/StaticMeshComponent.h"
#include "Engine/StaticMesh.h"
#include "Engine/World.h"
#include "GameFramework/PlayerController.h"
#include "Engine/StaticMeshActor.h"
#include "Materials/MaterialInterface.h"
#include "Misc/FileHelper.h"
#include "Serialization/JsonSerializer.h"

namespace Ashen {

// One drawn slot of the EN01 suffix (Bridge/entities.py).
struct FEntityState {uint16 Slot=0,State=0;float V[6]={};};

// Brush and prop entities of L00 (Tools/entities_export.py) and L01_A
// (Tools/l01_entities.py), driven by EN01 (manual game only). A packet may name
// only some slots; the others keep their state. State bit 0: visible, bit 1:
// probable break.
class FEntities {
public:
 static constexpr int32 MaxSlots=1024;
private:
 enum EKind { Wood,Metal,Stone,Barrel,CrateD,CrateA,Plank,Stave,Dust,Link,KindCount };
 static constexpr const TCHAR* Names[KindCount]={TEXT("Wood"),TEXT("Metal"),TEXT("Stone"),TEXT("Barrel"),TEXT("CrateD"),TEXT("CrateA"),TEXT("Plank"),TEXT("Stave"),TEXT("Dust"),TEXT("Link")};
 struct FPool {int32 Start=0,Count=0;} Pools[KindCount];
 struct FSlot {
  TWeakObjectPtr<AStaticMeshActor> Actor;
  FVector ShownPos=FVector::ZeroVector,TargetPos=FVector::ZeroVector;
  FQuat ShownRot=FQuat::Identity,TargetRot=FQuat::Identity;
  EKind Kind=Wood;
  FVector Velocity=FVector::ZeroVector;
  double LastSample=0.;
  bool HasPose=false,Visible=false,Gone=false,Splinter=false,Hidden=true,Bone=false;
 };
 struct FPiece {
  TWeakObjectPtr<AStaticMeshActor> Actor;
  FVector Position,Velocity;
  FRotator Rotation,Spin;
  FVector Extent;
  float Scale=1,Floor=0;
  bool Cloud=false,Still=false;
  float Age=0.f,Life=0.f;
  // Settled physics (RB_BREAK): orientation, spin in rad/s, original part.
  FQuat Quat=FQuat::Identity;
  FVector Omega=FVector::ZeroVector;
  int32 Part=0;
 };
 // Where an original break piece sits inside its parent model.
 struct FPart {FVector Offset=FVector::ZeroVector;float Yaw=0.f;bool Set=false;};
 struct FReplaced {FString Mesh;FVector Position;};
 struct FMapSet {TArray<FSlot> Slots;TArray<FReplaced> Replaced;int32 ModelTotal=0,SlotTotal=0;};
 static constexpr int32 MapCount=2;
 FMapSet Maps[MapCount];
 uint32 ActiveMap=0;
 TArray<FPiece> Pieces;
 FRandomStream Random{20261231};
 uint32 ActiveGeneration=0;
 int32 ShownCount=0,HiddenCount=0,LoggedShown=-1;
 double LastAdvance=0.,NextLog=0.;
 bool SceneShown=false;
 bool Better=false;
 FPart Parts[KindCount][6];
 uint32 ChainMap=MAX_uint32,ChainGeneration=0;bool ChainWasBroken=false;
 double FeetZ=-1.e9;

 static FVector Game(float X,float Y,float Z){return FVector(X-1408.f,320.f-Y,Z+416.f)*2.54f;}
 static void SetHidden(FSlot& Slot,bool Hidden){
  if(Slot.Hidden==Hidden)return;
  Slot.Hidden=Hidden;
  if(auto* A=Slot.Actor.Get())A->SetActorHiddenInGame(Hidden);
 }
 // Mesh and material assignments stay fixed for the lifetime of the pool.
 // Debris stays where it lands. Reuse free pieces first, then old ones that
 // are out of view, and only then the oldest one.
 FPiece* TakePiece(const FPool& Pool,const FVector& Eye,const FVector& Look){
  FPiece* Best=nullptr;double Score=-1.;
  for(int32 I=0;I<Pool.Count;++I){
   FPiece& P=Pieces[Pool.Start+I];
   if(P.Life<=0.f)return &P;
   const FVector To=P.Position-Eye;
   const bool Unseen=FVector::DotProduct(To.GetSafeNormal(),Look)<.3||To.SizeSquared()>FMath::Square(4000.);
   const double S=P.Age+(Unseen?1.e6:0.);
   if(S>Score){Score=S;Best=&P;}
  }
  return Best;
 }
 void Scatter(FVector Center,FVector Size,EKind Kind,FVector Momentum,FRotator Orientation){
  FVector Eye=Center;FRotator EyeRot=FRotator::ZeroRotator;
  for(const FPiece& P:Pieces)if(auto* A=P.Actor.Get()){
   if(auto* PC=A->GetWorld()->GetFirstPlayerController())PC->GetPlayerViewPoint(Eye,EyeRot);
   break;
  }
  const FVector Look=EyeRot.Vector();
  // Something smashed in flight drops its pieces to the player's floor.
  double Floor=Center.Z-Size.Z*.5;
  if(Momentum.SizeSquared()>FMath::Square(160.)&&Floor>FeetZ&&Floor<FeetZ+460.)Floor=FeetZ;
  const float Span=FMath::Clamp(float(Size.GetMax()),35.f,200.f);
  const bool Hard=Kind==Metal||Kind==Stone;
  const int32 Large=Kind==Plank?2:6;
  for(int32 I=0;I<Large+14;++I){
   const bool Cloud=I>=Large+7,Chip=I>=Large&&!Cloud;
   EKind Family=Cloud?Dust:!Chip?Kind:Hard?Kind:Kind==Barrel&&I<Large+2?Stave:Wood;
   FPool& Pool=Pools[Family];
   if(!Pool.Count)continue;
   // Several boards of one barrier break together: do not stack their dust.
   if(Cloud){
    int32 Near=0;
    for(int32 J=0;J<Pool.Count;++J){const FPiece& Q=Pieces[Pool.Start+J];if(Q.Life>0.f&&Q.Age<.5f&&FVector::Dist(Q.Position,Center)<80.f)++Near;}
    if(Near>=3)continue;
   }
   FPiece* Taken=TakePiece(Pool,Eye,Look);if(!Taken)continue;
   FPiece& P=*Taken;
   auto* A=P.Actor.Get();if(!A)continue;
   const FVector Dir=Random.VRand();
   P.Cloud=Cloud;P.Still=false;P.Age=0;
   P.Life=Cloud?Random.FRandRange(.48f,.94f):1.f;
   P.Floor=Floor;
   P.Position=Center+Dir*Size*.31;
   P.Velocity=Momentum.GetClampedToMaxSize(750.)*(Cloud?.16:.68)+
    Dir*Random.FRandRange(80.f,Chip?380.f:205.f)+FVector(0,0,Random.FRandRange(90.f,235.f));
   if(Cloud)P.Velocity*=.29;
   P.Rotation=Orientation;
   P.Spin=FRotator(Random.FRandRange(-360,360),Random.FRandRange(-360,360),Random.FRandRange(-360,360));
   const float Length=Cloud?Span*.65f:Chip?Random.FRandRange(6,23):Span*Random.FRandRange(.21f,.45f);
   P.Scale=(!Chip&&!Cloud&&Kind>=Barrel)?1.f:Length/FMath::Max(1.f,float(P.Extent.GetMax()*2));
   A->SetActorScale3D(FVector(P.Scale));
   A->SetActorLocationAndRotation(P.Position,P.Rotation);
   A->SetActorHiddenInGame(false);
  }
 }
 void Splinter(const FSlot& Slot){
  auto* A=Slot.Actor.Get();if(!A)return;
  const auto Box=A->GetStaticMeshComponent()->GetStaticMesh()->GetBoundingBox()
   .TransformBy(FTransform(Slot.TargetRot,Slot.TargetPos));
  FVector Player=Box.GetCenter();FRotator View;
  if(auto* PC=A->GetWorld()->GetFirstPlayerController())PC->GetPlayerViewPoint(Player,View);
  if(Better){
   Shatter(Box.GetCenter(),Box.GetSize(),Slot.Kind,Slot.Velocity,Slot.TargetPos,Slot.TargetRot,true,Slot.Bone);
   return;
  }
  const FVector Push=(Box.GetCenter()-Player).GetSafeNormal2D()*125.;
  Scatter(Box.GetCenter(),Box.GetSize(),Slot.Kind,Slot.Velocity+Push,Slot.TargetRot.Rotator());
 }
 // ---- RB_BREAK: the parent falls apart from where it stood ----
 void Viewer(FVector& Eye,FRotator& View) const{
  for(const FPiece& P:Pieces)if(auto* A=P.Actor.Get()){
   if(auto* PC=A->GetWorld()->GetFirstPlayerController())PC->GetPlayerViewPoint(Eye,View);
   return;
  }
 }
 // Part<0 takes any piece of the family.
 FPiece* TakePart(EKind Family,int32 Part,const FVector& Eye,const FVector& Look){
  const FPool& Pool=Pools[Family];
  FPiece* Best=nullptr;double Score=-1.;
  for(int32 I=0;I<Pool.Count;++I){
   FPiece& P=Pieces[Pool.Start+I];
   if(Part>=0&&P.Part!=Part)continue;
   if(P.Life<=0.f)return &P;
   const FVector To=P.Position-Eye;
   const bool Unseen=FVector::DotProduct(To.GetSafeNormal(),Look)<.3||To.SizeSquared()>FMath::Square(4000.);
   const double S=P.Age+(Unseen?1.e6:0.);
   if(S>Score){Score=S;Best=&P;}
  }
  return Best;
 }
 void Launch(FPiece& P,const FVector& At,const FQuat& Rot,const FVector& Velocity,float Spin,float Scale,float Floor){
  P.Cloud=false;P.Still=false;P.Age=0.f;P.Life=1.f;
  P.Position=At;P.Quat=Rot;P.Velocity=Velocity;P.Scale=Scale;P.Floor=Floor;
  P.Omega=Random.VRand()*FMath::DegreesToRadians(Spin*Random.FRandRange(.5f,1.f));
  if(auto* A=P.Actor.Get()){
   A->SetActorScale3D(FVector(Scale));
   A->SetActorLocationAndRotation(At,Rot);
   A->SetActorHiddenInGame(false);
  }
 }
 void Shatter(const FVector& Center,const FVector& Size,EKind Kind,const FVector& Momentum,
              const FVector& Origin,const FQuat& Rot,bool Model,bool Bone){
  FVector Eye=Center;FRotator View=FRotator::ZeroRotator;
  Viewer(Eye,View);
  const FVector Look=View.Vector();
  double Floor=Center.Z-Size.Z*.5;
  if(Momentum.SizeSquared()>FMath::Square(160.)&&Floor>FeetZ&&Floor<FeetZ+460.)Floor=FeetZ;
  // The blow comes from the player; a flying object keeps part of its speed.
  FVector Hit=(Center-Eye).GetSafeNormal2D();
  if(Hit.IsNearlyZero())Hit=FVector::ForwardVector;
  const FVector Carry=Momentum.GetClampedToMaxSize(600.)*.5;
  const float Span=FMath::Clamp(float(Size.GetMax()),35.f,200.f);
  const bool Hard=Kind==Metal||Kind==Stone;
  // Original pieces, assembled exactly where the model stood.
  int32 Large=0;
  if(Model&&(Kind==Barrel||Kind==CrateD||Kind==CrateA||Kind==Plank))
   // barrel01_cha1 is a nearly whole shell, so it looks like the barrel never
   // broke. The stave panels cover a third of the ring: repeat them around it.
   for(int32 J=0,N=Kind==Barrel?18:6;J<N;++J){
    const int32 I=J%6,Turn=J/6;
    const FPart& Part=Parts[Kind][I];
    if(!Part.Set||(Kind==Barrel&&(I==0||(I==5&&Turn))))continue;
    const FQuat Ring(FVector::UpVector,FMath::DegreesToRadians(120.f*Turn));
    FPiece* P=TakePart(Kind,I,Eye,Look);if(!P)continue;
    const FVector At=Origin+Rot.RotateVector(Ring.RotateVector(Part.Offset));
    const float Big=FMath::Max(float(P->Extent.GetMax()*2),1.f);
    const float Light=FMath::Clamp(75.f/Big,.6f,1.f);
    const FVector Out=(At-Center).GetSafeNormal2D();
    const FVector V=Carry+(Hit*Random.FRandRange(50.f,130.f)+Out*Random.FRandRange(90.f,170.f)+
                          FVector(0,0,Random.FRandRange(20.f,120.f)))*Light;
    Launch(*P,At,Rot*Ring*FQuat(FVector::UpVector,FMath::DegreesToRadians(Part.Yaw)),V,120.f*Light,1.f,Floor);
    // The walls of the model tip outwards, so the shell cannot stay standing.
    P->Omega+=FVector::CrossProduct(FVector::UpVector,Out.IsNearlyZero()?Hit:Out)*Random.FRandRange(1.8f,3.6f)*Light;
    ++Large;
   }
  // Boards, barriers and brushes have no model of their own: a few chunks.
  if(!Large&&!Bone){
   const int32 Count=Kind==Plank?2:Hard?6:4;
   for(int32 I=0;I<Count;++I){
    const EKind Family=Hard?Kind:Wood;
    FPiece* P=TakePart(Family,-1,Eye,Look);if(!P)continue;
    const FVector At=Center+FVector(Random.FRandRange(-.3f,.3f),Random.FRandRange(-.3f,.3f),
                                    Random.FRandRange(-.25f,.3f))*Size;
    const float Length=Span*Random.FRandRange(.22f,.42f);
    const FVector V=Carry+Hit*Random.FRandRange(50.f,150.f)+(At-Center).GetSafeNormal()*Random.FRandRange(30.f,110.f)+
                    FVector(0,0,Random.FRandRange(10.f,100.f));
    Launch(*P,At,FQuat(Random.VRand(),Random.FRandRange(0.f,.6f))*Rot,V,170.f,
           Length/FMath::Max(1.f,float(P->Extent.GetMax()*2)),Floor);
   }
  }
  // Fine splinters, grit or bone shards.
  const int32 Chips=Bone?8:Hard?8:14;
  for(int32 I=0;I<Chips;++I){
   const EKind Family=Bone?Stone:Hard?Kind:Kind==Barrel&&I<3?Stave:Wood;
   FPiece* P=TakePart(Family,-1,Eye,Look);if(!P)continue;
   const FVector At=Center+FVector(Random.FRandRange(-.3f,.3f),Random.FRandRange(-.3f,.3f),
                                   Random.FRandRange(-.3f,.3f))*Size;
   const float Length=Family==Stave?Random.FRandRange(14.f,26.f):Bone?Random.FRandRange(2.f,7.f):
                      Random.FRandRange(4.f,19.f);
   const FVector V=Carry+Hit*Random.FRandRange(70.f,230.f)+(At-Center).GetSafeNormal()*Random.FRandRange(50.f,170.f)+
                   FVector(0,0,Random.FRandRange(30.f,190.f));
   Launch(*P,At,FQuat(Random.VRand(),Random.FRandRange(0.f,PI)),V,620.f,
          Length/FMath::Max(1.f,float(P->Extent.GetMax()*2)),Floor);
  }
  // A short, soft puff that stays low.
  Puff(Center,Size,Hit,Floor,FMath::Clamp(Span,45.f,110.f),Bone?3:7,Eye,Look);
 }
 void Puff(const FVector& Center,const FVector& Size,const FVector& Hit,float Floor,float Width,int32 Count,
           const FVector& Eye,const FVector& Look){
  for(int32 I=0;I<Count;++I){
   // Several boards of one barrier break together: do not stack their dust.
   const FPool& Pool=Pools[Dust];
   int32 Near=0;
   for(int32 J=0;J<Pool.Count;++J){const FPiece& Q=Pieces[Pool.Start+J];if(Q.Life>0.f&&Q.Age<.5f&&FVector::Dist(Q.Position,Center)<90.f)++Near;}
   if(Near>=9)break;
   FPiece* Taken=TakePart(Dust,-1,Eye,Look);if(!Taken)continue;
   FPiece& P=*Taken;
   auto* A=P.Actor.Get();if(!A)continue;
   const FVector Spread=Random.VRand();
   P.Cloud=true;P.Still=false;P.Age=0.f;P.Life=Random.FRandRange(.8f,1.6f);
   P.Floor=Floor;P.Scale=Width*Random.FRandRange(.55f,.9f);
   P.Position=Center+Spread*Size*.3;
   P.Velocity=Hit*Random.FRandRange(10.f,60.f)+FVector(Spread.X,Spread.Y,0)*Random.FRandRange(30.f,90.f)+
              FVector(0,0,Random.FRandRange(4.f,30.f));
   auto* C=A->GetStaticMeshComponent();
   C->SetCustomPrimitiveDataFloat(0,0.f);C->SetCustomPrimitiveDataFloat(1,Random.FRand());
   A->SetActorHiddenInGame(true);
  }
 }
 // Returns false when the piece is finished.
 bool Simulate(FPiece& P,AStaticMeshActor* A,float Dt,const FVector& Eye,const FVector& Look){
  if(P.Cloud){
   if(P.Age>=P.Life)return false;
   const float T=P.Age/P.Life;
   P.Velocity*=FMath::Exp(-2.6f*Dt);
   P.Position+=P.Velocity*Dt;
   const float Width=P.Scale*(.45f+.85f*FMath::Sqrt(T));
   const FVector To=(Eye-P.Position).GetSafeNormal();
   const FVector Side=FVector::CrossProduct(FVector::UpVector,To).GetSafeNormal();
   A->SetActorScale3D(FVector(Width/100.f,Width/100.f,1.f));
   A->SetActorLocationAndRotation(P.Position,FRotationMatrix::MakeFromXZ(
     Side.IsNearlyZero()?FVector::ForwardVector:Side,To).ToQuat());
   A->GetStaticMeshComponent()->SetCustomPrimitiveDataFloat(0,
     .5f*FMath::Min(1.f,P.Age/.07f)*FMath::Square(1.f-T));
   A->SetActorHiddenInGame(false);
   return true;
  }
  // Old debris leaves only quietly: out of view, or by sinking very slowly.
  if(P.Age>45.f){
   const FVector To=P.Position-Eye;
   if(FVector::DotProduct(To.GetSafeNormal(),Look)<.2&&To.SizeSquared()>FMath::Square(250.))return false;
   if(P.Age>90.f){
    P.Position.Z-=1.2f*Dt;
    A->SetActorLocation(P.Position);
    return P.Position.Z+P.Extent.GetMax()*P.Scale>P.Floor;
   }
  }
  if(P.Still)return true;
  const int32 Steps=FMath::Clamp(FMath::CeilToInt(Dt*90.f),1,6);
  const float Step=Dt/Steps;
  const FVector Extent=P.Extent*P.Scale;
  for(int32 S=0;S<Steps&&!P.Still;++S){
   P.Velocity.Z-=980.f*Step;
   P.Velocity*=FMath::Exp(-.35f*Step);
   P.Position+=P.Velocity*Step;
   const float Turn=float(P.Omega.Size());
   if(Turn>1.e-3f)P.Quat=(FQuat(P.Omega/Turn,Turn*Step)*P.Quat).GetNormalized();
   const FVector Axis[3]={P.Quat.GetAxisX(),P.Quat.GetAxisY(),P.Quat.GetAxisZ()};
   const double Half=FMath::Abs(Axis[0].Z)*Extent.X+FMath::Abs(Axis[1].Z)*Extent.Y+FMath::Abs(Axis[2].Z)*Extent.Z;
   if(P.Position.Z-Half>P.Floor)continue;
   P.Position.Z=P.Floor+Half;
   if(P.Velocity.Z<-70.f){
    // A real impact: a small hop, and friction takes speed and spin.
    P.Velocity.Z*=-.22f;P.Velocity.X*=.62f;P.Velocity.Y*=.62f;
    P.Omega=P.Omega*.5f+Random.VRand()*.6f;
   }else{
    P.Velocity.Z=0.f;
    const float Grip=FMath::Exp(-7.f*Step);
    P.Velocity.X*=Grip;P.Velocity.Y*=Grip;
    P.Omega*=FMath::Exp(-10.f*Step);
   }
   // Fall onto a broad face: turn the thinnest usable axis upright.
   const double Thin=Extent.GetMin();
   int32 Flat=-1;
   for(int32 K=0;K<3;++K)if(Extent[K]<=Thin*1.3&&(Flat<0||FMath::Abs(Axis[K].Z)>FMath::Abs(Axis[Flat].Z)))Flat=K;
   const FVector Goal(0,0,Axis[Flat].Z<0?-1.:1.);
   const FQuat Lay=FQuat::FindBetweenNormals(Axis[Flat],Goal);
   P.Quat=(FQuat::Slerp(FQuat::Identity,Lay,1.f-FMath::Exp(-9.f*Step))*P.Quat).GetNormalized();
   if(P.Velocity.SizeSquared()<36.&&P.Omega.SizeSquared()<.1&&FMath::Abs(Axis[Flat].Z)>.999)P.Still=true;
  }
  A->SetActorLocationAndRotation(P.Position,P.Quat);
  return true;
 }
 void HidePieces(){
  for(FPiece& P:Pieces){P.Life=0.f;if(auto* A=P.Actor.Get())A->SetActorHiddenInGame(true);}
 }

public:
 int32 ModelCount(uint32 Map=0) const{return Map<MapCount?Maps[Map].ModelTotal:0;}
 int32 SlotCount(uint32 Map=0) const{return Map<MapCount?Maps[Map].SlotTotal:0;}
 bool IsLoaded() const{return Maps[0].SlotTotal>0||Maps[1].SlotTotal>0;}

private:
 template<class TMesh>
 void LoadMap(FMapSet& Set,const FString& Base,const TCHAR* Folder,TMesh& Mesh){
  FString Json;TSharedPtr<FJsonObject> Root;const TArray<TSharedPtr<FJsonValue>>* Rows=nullptr;
  const FString Dir=Base/Folder;
  const FString Prefix=FString::Printf(TEXT("/Game/%s/"),Folder);
  if(!FPaths::FileExists(Dir/TEXT("ready.json"))||
     !FFileHelper::LoadFileToString(Json,*(Dir/TEXT("entities.json")))||
     !FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Json),Root)||!Root.IsValid()||
     !Root->TryGetArrayField(TEXT("slots"),Rows)||Rows->Num()>MaxSlots)return;
  Set.Slots.SetNum(Rows->Num());
  TSet<UStaticMesh*> Models;
  for(int32 I=0;I<Rows->Num();++I){
   const auto& Row=(*Rows)[I];
   if(!Row.IsValid()||Row->Type!=EJson::Object)continue;
   const TSharedPtr<FJsonObject> Object=Row->AsObject();
   FString Path;
   if(!Object->TryGetStringField(TEXT("asset"),Path)||!Path.StartsWith(Prefix))continue;
   UStaticMesh* Asset=LoadObject<UStaticMesh>(nullptr,*Path,nullptr,LOAD_NoWarn|LOAD_NoRedirects);
   if(!Asset)continue;
   FSlot& Slot=Set.Slots[I];
   Slot.Actor=Mesh(Asset,FVector::ZeroVector,FRotator::ZeroRotator,true);
   if(auto* A=Slot.Actor.Get())A->SetActorHiddenInGame(true);else continue;
   Object->TryGetBoolField(TEXT("splinter"),Slot.Splinter);
   FString Group;
   if(Object->TryGetStringField(TEXT("debris"),Group))
    for(int32 K=0;K<KindCount;++K)if(Group==Names[K])Slot.Kind=EKind(K);
   // Skeleton bones are listed as wood; they must not burst into planks.
   FString Model;
   Slot.Bone=Object->TryGetStringField(TEXT("model"),Model)&&Model.Contains(TEXT("cr_skel"));
   Models.Add(Asset);++Set.SlotTotal;
   const TArray<TSharedPtr<FJsonValue>>* Replaces=nullptr;
   if(Object->TryGetArrayField(TEXT("replaces"),Replaces))for(const auto& Item:*Replaces){
    const TArray<TSharedPtr<FJsonValue>>* Pair=nullptr;const TArray<TSharedPtr<FJsonValue>>* P=nullptr;
    if(Item.IsValid()&&Item->TryGetArray(Pair)&&Pair->Num()==2&&(*Pair)[1]->TryGetArray(P)&&P->Num()==3)
     Set.Replaced.Add({(*Pair)[0]->AsString(),FVector((*P)[0]->AsNumber(),(*P)[1]->AsNumber(),(*P)[2]->AsNumber())});
   }
  }
  Set.ModelTotal=Models.Num();
 }

public:
 private:
 void LoadParts(const FString& Base){
  FString Json;TSharedPtr<FJsonObject> Root;const TSharedPtr<FJsonObject>* Rows=nullptr;
  if(!FFileHelper::LoadFileToString(Json,*(Base/TEXT("L00Break/break.json")))||
     !FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Json),Root)||!Root.IsValid()||
     !Root->TryGetObjectField(TEXT("pieces"),Rows))return;
  for(int32 K=0;K<KindCount;++K)for(int32 I=0;I<6;++I){
   const TArray<TSharedPtr<FJsonValue>>* V=nullptr;
   if(!(*Rows)->TryGetArrayField(FString::Printf(TEXT("%s%d"),Names[K],I),V)||V->Num()!=4)continue;
   Parts[K][I]={FVector((*V)[0]->AsNumber(),(*V)[1]->AsNumber(),(*V)[2]->AsNumber()),float((*V)[3]->AsNumber()),true};
  }
 }
public:
 // Missing cache or assets leave the game as before.
 template<class TMesh>
 void Load(const FString& Base,TMesh&& Mesh){
  LoadMap(Maps[0],Base,TEXT("L00Entities"),Mesh);
  LoadMap(Maps[1],Base,TEXT("L01Entities"),Mesh);
  if(!IsLoaded())return;
  if(!FPaths::FileExists(Base/TEXT("L00Gibs/ready.json")))return;
  constexpr int32 Counts[]={5,5,4,6,6,6,2,2,1,1};
  constexpr int32 Copies[]={24,5,8,12,6,6,16,8,42,14};
  auto* Smoke=LoadObject<UMaterialInterface>(nullptr,TEXT("/Game/L00Gibs/Dust.Dust"));
  auto* Puff=LoadObject<UMaterialInterface>(nullptr,TEXT("/Game/L00Break/M_Puff.M_Puff"),nullptr,LOAD_NoWarn);
  LoadParts(Base);
  Better=Puff&&FPlatformMisc::GetEnvironmentVariable(TEXT("RB_BREAK"))!=TEXT("0");
  if(Better)Smoke=Puff;
  for(int32 K=0;K<KindCount;++K){
   FPool& Pool=Pools[K];Pool.Start=Pieces.Num();
   for(int32 I=0;I<Copies[K]*Counts[K];++I){
    FString Name=FString::Printf(TEXT("%s%d"),Names[K],I%Counts[K]);
    FString Path=K==Dust?(Better?TEXT("/Engine/BasicShapes/Plane.Plane"):TEXT("/Engine/BasicShapes/Sphere.Sphere")):
     K==Link?TEXT("/Game/L00Ropes/ChainLink/StaticMeshes/ChainLink.ChainLink"):
     FString::Printf(TEXT("/Game/L00Gibs/Gibs/StaticMeshes/%s.%s"),*Name,*Name);
    auto* Asset=LoadObject<UStaticMesh>(nullptr,*Path);
    if(!Asset||(K==Dust&&!Smoke))continue;
    auto* A=Mesh(Asset,FVector::ZeroVector,FRotator::ZeroRotator,true);
    if(!A)continue;
    A->SetActorHiddenInGame(true);A->GetStaticMeshComponent()->SetCastShadow(false);
    if(K==Dust)A->GetStaticMeshComponent()->SetMaterial(0,Smoke);
    // Debris appears suddenly: keep its textures from popping in blurred.
    if(Better&&K!=Dust)for(const auto& Material:Asset->GetStaticMaterials())if(Material.MaterialInterface){
     TArray<UTexture*> Textures;Material.MaterialInterface->GetUsedTextures(Textures);
     for(UTexture* Texture:Textures)if(Texture)Texture->SetForceMipLevelsToBeResident(1.e9f);
    }
    FPiece& Piece=Pieces.AddDefaulted_GetRef();Piece.Actor=A;Piece.Extent=Asset->GetBoundingBox().GetExtent();
    Piece.Part=I%Counts[K];
    ++Pool.Count;
   }
  }
 }

 // The arena chain snaps: its lower links drop. Only on a live break,
 // never when a save with a broken chain is loaded.
 void ChainState(uint32 Map,uint32 Generation,bool Broken,const FVector& At){
  const bool Same=Map==ChainMap&&Generation==ChainGeneration;
  const bool Snap=Same&&Broken&&!ChainWasBroken;
  ChainMap=Map;ChainGeneration=Generation;ChainWasBroken=Broken;
  if(!Snap||!Better||Map!=0)return;
  FVector Eye=At;FRotator View=FRotator::ZeroRotator;
  Viewer(Eye,View);
  const FVector Look=View.Vector();
  const double Floor=FeetZ<At.Z?FeetZ:At.Z-400.;
  for(int32 I=0;I<12;++I){
   FPiece* P=TakePart(Link,-1,Eye,Look);if(!P)continue;
   const FVector V(Random.FRandRange(-90.f,90.f),Random.FRandRange(-90.f,90.f),Random.FRandRange(-30.f,120.f));
   Launch(*P,At-FVector(0,0,19.*I),FQuat(FVector::UpVector,(I&1)?HALF_PI:0.f),V,260.f,1.f,Floor);
  }
  Puff(At,FVector(30.f),FVector::ZeroVector,Floor,45.f,4,Eye,Look);
 }
 void SetFeet(float SourceZ){FeetZ=(double(SourceZ)+416.)*2.54;}
 // UE world centre, full dimensions in cm, velocity in cm/s.
 void Burst(FVector Center,FVector Size,FName Material,FVector Momentum){
  const EKind Kind=Material==TEXT("Metal")?Metal:Material==TEXT("Stone")?Stone:Material==TEXT("Plank")?Plank:Wood;
  if(Better)Shatter(Center,Size,Kind,Momentum,Center,FQuat::Identity,false,false);
  else Scatter(Center,Size,Kind,Momentum,FRotator::ZeroRotator);
 }

 // True for a base-scene actor whose object is now driven by a slot.
 bool Replaces(const AStaticMeshActor* Actor,uint32 Map=0) const{
  if(Map>=MapCount||!Actor||!Actor->GetStaticMeshComponent()->GetStaticMesh())return false;
  const FString Name=Actor->GetStaticMeshComponent()->GetStaticMesh()->GetName();
  for(const FReplaced& R:Maps[Map].Replaced)
   if(R.Mesh==Name&&FVector::Dist(Actor->GetActorLocation(),R.Position)<15.f)return true;
  return false;
 }

 void Reset(){
  for(FMapSet& Set:Maps)for(FSlot& Slot:Set.Slots){Slot.HasPose=Slot.Visible=Slot.Gone=false;SetHidden(Slot,true);}
  HidePieces();
  ActiveGeneration=0;LoggedShown=-1;
 }

 // One EN01 suffix; a new generation starts from hidden without debris.
 void Ingest(uint32 Generation,const TArray<FEntityState>& States,uint32 Map=0){
  if(Map>=MapCount||!IsLoaded()||!Generation||States.IsEmpty())return;
  if(Generation!=ActiveGeneration||Map!=ActiveMap){Reset();ActiveGeneration=Generation;ActiveMap=Map;}
  TArray<FSlot>& Slots=Maps[Map].Slots;
  for(const FEntityState& S:States){
   if(!Slots.IsValidIndex(S.Slot))continue;
   FSlot& Slot=Slots[S.Slot];
   if(!Slot.Actor.IsValid())continue;
   const FVector Previous=Slot.TargetPos;
   const double Now=FPlatformTime::Seconds();
   Slot.TargetPos=Game(S.V[0],S.V[1],S.V[2]);
   Slot.TargetRot=FRotator(-S.V[3],-S.V[4],S.V[5]).Quaternion();
   const bool Visible=(S.State&1u)!=0,Gone=(S.State&2u)!=0;
   if(Visible){
    const double Dt=Now-Slot.LastSample;
    if(!Slot.Visible||Dt>.15)Slot.Velocity=FVector::ZeroVector;
    else if(Dt>.002)Slot.Velocity=FMath::Lerp(Slot.Velocity,(Slot.TargetPos-Previous)/Dt,.55);
    Slot.LastSample=Now;
   }
   if(Gone&&!Slot.Gone&&Slot.Visible&&Slot.HasPose&&Slot.Splinter&&SceneShown)Splinter(Slot);
   if(!Slot.HasPose||!Slot.Visible){Slot.ShownPos=Slot.TargetPos;Slot.ShownRot=Slot.TargetRot;}
   Slot.HasPose=true;Slot.Visible=Visible;Slot.Gone=Gone;
  }
 }

 // Every live frame: smoothing, scene visibility and flying chips.
 void Tick(bool Scene,TFunctionRef<void(const FString&)> Note,uint32 Map=0){
  if(!IsLoaded())return;
  SceneShown=Scene;
  const double Now=FPlatformTime::Seconds();
  const float Dt=LastAdvance>0.?FMath::Clamp(float(Now-LastAdvance),0.f,.1f):0.f;
  LastAdvance=Now;
  ShownCount=HiddenCount=0;
  for(int32 M=0;M<MapCount;++M)for(FSlot& Slot:Maps[M].Slots){
   auto* A=Slot.Actor.Get();
   if(!A)continue;
   if(uint32(M)!=Map||Map!=ActiveMap){SetHidden(Slot,true);continue;}
   const bool Show=Scene&&Slot.Visible&&Slot.HasPose;
   if(Show){
    const float Dist=FVector::Dist(Slot.ShownPos,Slot.TargetPos);
    if(Dist>240.f){Slot.ShownPos=Slot.TargetPos;Slot.ShownRot=Slot.TargetRot;}
    else if(Dt>0.f){
     float Alpha=1.f-FMath::Exp(-Dt/.07f);
     if(Dist>90.f)Alpha=FMath::Max(Alpha,1.f-90.f/Dist);
     Slot.ShownPos=FMath::Lerp(Slot.ShownPos,Slot.TargetPos,Alpha);
     Slot.ShownRot=FQuat::Slerp(Slot.ShownRot,Slot.TargetRot,Alpha);
    }
    if(!A->GetActorLocation().Equals(Slot.ShownPos,.05f)||!A->GetActorQuat().Equals(Slot.ShownRot,1.e-4f))
     A->SetActorLocationAndRotation(Slot.ShownPos,Slot.ShownRot,false,nullptr,ETeleportType::TeleportPhysics);
   }
   SetHidden(Slot,!Show);
   Show?++ShownCount:++HiddenCount;
  }
  FVector Eye=FVector::ZeroVector;FRotator View=FRotator::ZeroRotator;
  if(Better)Viewer(Eye,View);
  const FVector Look=View.Vector();
  for(FPiece& P:Pieces){
   if(P.Life<=0.f)continue;
   auto* A=P.Actor.Get();
   P.Age+=Dt;
   if(Better){
    if(!A||!Scene||!Simulate(P,A,Dt,Eye,Look)){P.Life=0.f;if(A)A->SetActorHiddenInGame(true);}
    continue;
   }
   if(!A||!Scene||(P.Cloud&&P.Age>=P.Life)){P.Life=0.f;if(A)A->SetActorHiddenInGame(true);continue;}
   if(P.Still)continue;
   const float T=P.Cloud?P.Age/P.Life:0.f;
   const float Scale=P.Scale*(P.Cloud?(.4f+1.6f*T)*(1.f-T*T):1.f);
   if(P.Cloud)A->SetActorScale3D(FVector(Scale));
   if(!P.Still){
    if(!P.Cloud)P.Velocity.Z-=980.f*Dt;
    P.Position+=P.Velocity*Dt;
    P.Rotation+=P.Spin*Dt;
   }
   // Scene actors have collision disabled. Use the last world box base.
   if(!P.Cloud){
    const FVector Up=P.Rotation.UnrotateVector(FVector::UpVector).GetAbs();
    const double Ground=P.Floor+FVector::DotProduct(Up,P.Extent)*Scale;
    if(P.Still||(P.Position.Z<=Ground&&P.Velocity.Z<0)){
     P.Position.Z=Ground;
     P.Velocity*=.53;P.Velocity.Z*=-.58;P.Spin*=.45f;
     P.Still=P.Velocity.Z<36.;
    }
   }
   A->SetActorLocationAndRotation(P.Position,P.Rotation);
  }
  if(Scene&&ActiveGeneration&&ShownCount!=LoggedShown&&Now>=NextLog){
   LoggedShown=ShownCount;NextLog=Now+5.;
   Note(FString::Printf(TEXT("%s models=%d shown=%d hidden=%d"),ActiveMap?TEXT("L01Entities"):TEXT("L00Entities"),
     Maps[ActiveMap].ModelTotal,ShownCount,HiddenCount));
  }
 }
};

} // namespace Ashen
