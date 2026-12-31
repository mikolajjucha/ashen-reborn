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
#include "AshenAnimStream.h"
#include "AshenDebris.h"
#include "AshenMover.h"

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
 enum EKind { Wood,Metal,Stone,Barrel,CrateD,CrateA,Plank,Stave,Dust,Link,CrateM,Long,Skel,KindCount };
 static constexpr const TCHAR* Names[KindCount]={TEXT("Wood"),TEXT("Metal"),TEXT("Stone"),TEXT("Barrel"),TEXT("CrateD"),TEXT("CrateA"),TEXT("Plank"),TEXT("Stave"),TEXT("Dust"),TEXT("Link"),TEXT("CrateM"),TEXT("Long"),TEXT("Skel")};
 // break{} of the parent model and the physics of the part (Tools/l00_shards.py).
 struct FShard {float Fade=0.f,Mass=0.f,Friction=0.f,Bounce=0.f;bool Debris=false,At=false,Set=false;};
 struct FPool {int32 Start=0,Count=0;} Pools[KindCount];
 struct FSlot {
  FMover Motion;bool BrushMover=false;
  uint32 RigModel=0; // L01_A: hash of the MDL path, see RigDraws
  TWeakObjectPtr<AStaticMeshActor> Actor;
  FVector ShownPos=FVector::ZeroVector,TargetPos=FVector::ZeroVector;
  FQuat ShownRot=FQuat::Identity,TargetRot=FQuat::Identity;
  EKind Kind=Wood;
  FVector Velocity=FVector::ZeroVector;
  double LastSample=0.;
  bool HasPose=false,Visible=false,Gone=false,Splinter=false,Hidden=true,Bone=false,LongPlank=false;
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
  int32 Part=0,Saved=0;
  // fadetime of the part (0: it stays), debris 1: the player walks through.
  float Fade=0.f;
  bool NoKick=false;
 };
 // Where an original break piece sits inside its parent model.
 struct FPart {FVector Offset=FVector::ZeroVector;float Yaw=0.f;bool Set=false;};
 struct FReplaced {FString Mesh;FVector Position;};
 struct FMapSet {TArray<FSlot> Slots;TArray<FReplaced> Replaced;int32 ModelTotal=0,SlotTotal=0;};
 static constexpr int32 MapCount=2;
 FMapSet Maps[MapCount];
 uint32 ActiveMap=0,LastTickMap=MAX_uint32;
 TArray<FPiece> Pieces;
 int32 LivePieces=0;
 FRandomStream Random{20261231};
 uint32 ActiveGeneration=0;
 int32 ShownCount=0,HiddenCount=0,LoggedShown=-1;
 double LastAdvance=0.,NextLog=0.;
 bool SceneShown=false;
 bool Better=false;
 FPart Parts[KindCount][6];
 FShard Shards[KindCount][6];
 bool Exact=false; // L00Shards loaded: parts and lifetimes as in the data
 uint32 ChainMap=MAX_uint32,ChainGeneration=0;bool ChainWasBroken=false;
 double FeetZ=-1.e9;
 // Rigid pieces (RB_DEBRIS): they fall on the real scene and lean on walls.
 FDebris Debris;
 FVector LastEye=FVector::ZeroVector,BurstAt=FVector::ZeroVector;
 struct FCost {double Tick=0.,TickMax=0.,Burst=0.;int32 Frames=0;} Cost;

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
   if(P.Life<=0.f)++LivePieces;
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
   const EKind Kind=Exact&&Slot.LongPlank?Long:Exact&&Slot.Bone?Skel:Slot.Kind;
   Shatter(Box.GetCenter(),Box.GetSize(),Kind,Slot.Velocity,Slot.TargetPos,Slot.TargetRot,true,Slot.Bone);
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
  if(P.Life<=0.f)++LivePieces;
  P.Cloud=false;P.Still=false;P.Age=0.f;P.Life=1.f;
  P.Fade=0.f;P.NoKick=false;
  P.Position=At;P.Quat=Rot;P.Velocity=Velocity;P.Scale=Scale;P.Floor=Floor;
  P.Omega=Random.VRand()*FMath::DegreesToRadians(Spin*Random.FRandRange(.5f,1.f));
  if(auto* A=P.Actor.Get()){
   if(Debris.IsOn()){
    // Next to a wall some pieces would start behind it.
    FVector Wall,N;P.Saved=0;
    if(FDebris::Between(A->GetWorld(),BurstAt,At,ActiveMap,Wall,N))P.Position=Wall+N*2.;
    Debris.Start(A,P.Position,Rot,Scale,Velocity,P.Omega,ActiveMap);
   }
   else{
    A->SetActorScale3D(FVector(Scale));
    A->SetActorLocationAndRotation(At,Rot);
   }
   A->SetActorHiddenInGame(false);
  }
 }
 void Shatter(const FVector& Center,const FVector& Size,EKind Kind,const FVector& Momentum,
              const FVector& Origin,const FQuat& Rot,bool Model,bool Bone){
  const double Began=FPlatformTime::Seconds();
  ON_SCOPE_EXIT{Cost.Burst=FMath::Max(Cost.Burst,FPlatformTime::Seconds()-Began);};
  BurstAt=Center;
  if(Debris.IsOn())Debris.Drop(Center,[this](const FBox& Box){WakeIn(Box);});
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
  if(Model&&Exact&&Shards[Kind][0].Set)Large=Fall(Center,Size,Kind,Carry,Hit,Origin,Rot,Floor,Eye,Look);
  else if(Model&&(Kind==Barrel||Kind==CrateD||Kind==CrateA||Kind==CrateM||Kind==Plank))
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
    if(Debris.IsOn())if(auto* A=P->Actor.Get())A->GetStaticMeshComponent()->SetPhysicsAngularVelocityInRadians(P->Omega);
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
  // Splinters are our own addition; with the real parts a few are enough.
  const int32 Chips=Exact&&Large?(Bone?3:5):Bone?8:Hard?8:14;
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
   if(Exact){P->Fade=2.f;P->NoKick=true;}
  }
  // A short, soft puff that stays low.
  Puff(Center,Size,Hit,Floor,FMath::Clamp(Span,45.f,110.f),Bone?3:7,Eye,Look);
 }
 // Exactly the parts of the parent's break{}, assembled where it stood.
 int32 Fall(const FVector& Center,const FVector& Size,EKind Kind,const FVector& Carry,const FVector& Hit,
            const FVector& Origin,const FQuat& Rot,double Floor,const FVector& Eye,const FVector& Look){
  int32 Count=0;
  for(int32 I=0;I<6;++I){
   const FShard& S=Shards[Kind][I];
   if(!S.Set||(S.At&&!Parts[Kind][I].Set))continue;
   FPiece* P=TakePart(Kind,I,Eye,Look);if(!P)continue;
   // Bone chips carry no place of their own: they start along the bone.
   const FVector At=S.At?Origin+Rot.RotateVector(Parts[Kind][I].Offset)
                        :Center+FVector(Random.FRandRange(-.3f,.3f),Random.FRandRange(-.3f,.3f),Random.FRandRange(-.2f,.2f))*Size;
   // Heavy parts (the shell of the barrel, 70 kg) only rock, chips fly.
   const float Light=FMath::Clamp(8.f/FMath::Max(S.Mass,1.f),.25f,1.f);
   const FVector Out=(At-Center).GetSafeNormal2D();
   const FVector V=Carry+(Hit*Random.FRandRange(50.f,130.f)+Out*Random.FRandRange(70.f,160.f)+
                         FVector(0,0,Random.FRandRange(20.f,120.f)))*Light;
   Launch(*P,At,S.At?Rot*FQuat(FVector::UpVector,FMath::DegreesToRadians(Parts[Kind][I].Yaw))
                    :FQuat(Random.VRand(),Random.FRandRange(0.f,PI))*Rot,V,S.At?150.f*Light:400.f,1.f,Floor);
   P->Fade=S.Fade;P->NoKick=S.Debris;
   // The walls of a model tip outwards, so nothing stays hanging in place.
   P->Omega+=FVector::CrossProduct(FVector::UpVector,Out.IsNearlyZero()?Hit:Out)*Random.FRandRange(1.2f,3.2f)*Light;
   if(Debris.IsOn())if(auto* A=P->Actor.Get())A->GetStaticMeshComponent()->SetPhysicsAngularVelocityInRadians(P->Omega);
   ++Count;
  }
  return Count;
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
   if(P.Life<=0.f)++LivePieces;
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
 // The engine moves the body; this only ages, sinks and settles it.
 bool Rigid(FPiece& P,AStaticMeshActor* A,float Dt,const FVector& Eye,const FVector& Look){
  auto* C=A->GetStaticMeshComponent();
  if(P.Age>45.f){
   const FVector To=P.Position-Eye;
   if(FVector::DotProduct(To.GetSafeNormal(),Look)<.2&&To.SizeSquared()>FMath::Square(250.))return false;
   if(P.Age>90.f){
    if(!P.Still){P.Still=true;P.Floor=P.Position.Z;FDebris::Stop(A);}
    P.Position.Z-=1.2f*Dt;
    A->SetActorLocation(P.Position);
    return P.Position.Z+P.Extent.GetMax()*P.Scale>P.Floor;
   }
  }
  if(!C->RigidBodyIsAwake())return true;
  // The ray replaces continuous collision; every other frame is enough.
  if(((GFrameCounter+(&P-Pieces.GetData()))&1)!=0)return true;
  const FVector Moved=A->GetActorLocation();
  FVector At,N;
  if(!Moved.Equals(P.Position,.01)&&FDebris::Between(A->GetWorld(),P.Position,Moved,ActiveMap,At,N)){
   const FQuat Q=A->GetActorQuat();const FVector E=P.Extent*P.Scale;
   const double Half=FMath::Abs(Q.GetAxisX()|N)*E.X+FMath::Abs(Q.GetAxisY()|N)*E.Y+FMath::Abs(Q.GetAxisZ()|N)*E.Z;
   FVector V=C->GetPhysicsLinearVelocity();V-=N*(1.2*FMath::Min(0.,V|N));
   P.Position=At+N*FMath::Clamp(Half,.3,6.);
   A->SetActorLocation(P.Position,false,nullptr,ETeleportType::TeleportPhysics);
   C->SetPhysicsLinearVelocity(V*.7);
   // A splinter pressed into the floor again and again just lies there.
   if(++P.Saved>4&&V.SizeSquared()<2500.){P.Saved=0;C->PutRigidBodyToSleep();}
  }else P.Position=Moved;
  if(P.Position.Z<Eye.Z-6000.)return false;
  // Something that keeps rocking on an edge is put to rest.
  if(P.Age>6.f&&C->GetPhysicsLinearVelocity().SizeSquared()<100.)C->PutRigidBodyToSleep();
  return true;
 }
 void WakeIn(const FBox& Box){
  if(LivePieces<=0)return;
  const FBox Near=Box.ExpandBy(12.);
  for(FPiece& P:Pieces)if(P.Life>0.f&&!P.Cloud&&P.Age<90.f)if(auto* A=P.Actor.Get())
   if(Near.Intersect(A->GetComponentsBoundingBox(true))){P.Age=FMath::Min(P.Age,3.f);A->GetStaticMeshComponent()->WakeRigidBody();}
 }
 // Feet shove loose pieces aside. Nothing pushes back: Source moves the player.
 void Kick(const FVector& Eye,float Dt){
  const FVector Step=(Eye-LastEye)*FVector(1,1,0);LastEye=Eye;
  if(LivePieces<=0||Dt<=0.f)return;
  const double Speed=Step.Size()/Dt;
  if(Speed<40.||Speed>1200.)return;
  const FVector Way=Step.GetSafeNormal();
  for(FPiece& P:Pieces){
   if(P.Life<=0.f||P.Cloud||P.NoKick||P.Age<.6f||P.Age>=90.f||P.Position.Z<FeetZ-15.||P.Position.Z>FeetZ+55.)continue;
   const FVector To=(P.Position-Eye)*FVector(1,1,0);
   if(To.SizeSquared()>FMath::Square(34.+.4*P.Extent.GetMax()*P.Scale)||FVector::DotProduct(To,Way)<0.)continue;
   auto* A=P.Actor.Get();if(!A)continue;
   auto* C=A->GetStaticMeshComponent();
   const FVector V=C->GetPhysicsLinearVelocity(),Dir=(Way+To.GetSafeNormal()*.7).GetSafeNormal();
   const double Want=FMath::Min(Speed*.55,190.),Have=FVector::DotProduct(V,Dir);
   if(Have>Want*.5)continue;
   C->SetPhysicsLinearVelocity(V+Dir*(Want-Have)+FVector(0,0,18.));
   C->SetPhysicsAngularVelocityInRadians(C->GetPhysicsAngularVelocityInRadians()+Random.VRand()*1.5f);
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
  // fadetime: after it a part leaves, but never while the player looks at it
  // (Source SUB_AllowedToFade, single player).
  if(Exact&&P.Fade>0.f&&P.Age>=P.Fade){
   const FVector To=P.Position-Eye;
   if(FVector::DotProduct(To.GetSafeNormal(),Look)<.5)return false;
  }
  if(Debris.IsOn())return Rigid(P,A,Dt,Eye,Look);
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
  LivePieces=0;
  for(FPiece& P:Pieces){P.Life=0.f;if(auto* A=P.Actor.Get()){A->SetActorHiddenInGame(true);if(Debris.IsOn()&&!P.Cloud)FDebris::Stop(A);}}
 }

public:
 int32 ModelCount(uint32 Map=0) const{return Map<MapCount?Maps[Map].ModelTotal:0;}
 int32 SlotCount(uint32 Map=0) const{return Map<MapCount?Maps[Map].SlotTotal:0;}
 bool IsLoaded() const{return Maps[0].SlotTotal>0||Maps[1].SlotTotal>0;}

private:
 bool Items=false;
 static TSharedPtr<FJsonObject> ReadItems(const FString& Base){
  FString Json;TSharedPtr<FJsonObject> Root;
  if(FPlatformMisc::GetEnvironmentVariable(TEXT("RB_ITEMS"))==TEXT("0")||
     !FPaths::FileExists(Base/TEXT("L00Items/ready.json"))||
     !FFileHelper::LoadFileToString(Json,*(Base/TEXT("L00Items/items.json")))||
     !FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Json),Root))return nullptr;
  return Root;
 }
 template<class TMesh>
 void LoadMap(FMapSet& Set,const FString& Base,const TCHAR* Folder,TMesh& Mesh){
  FString Json;TSharedPtr<FJsonObject> Root;const TArray<TSharedPtr<FJsonValue>>* Rows=nullptr;
  const FString Dir=Base/Folder;
  const FString Prefix=FString::Printf(TEXT("/Game/%s/"),Folder);
  if(!FPaths::FileExists(Dir/TEXT("ready.json"))||
     !FFileHelper::LoadFileToString(Json,*(Dir/TEXT("entities.json")))||
     !FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Json),Root)||!Root.IsValid()||
     !Root->TryGetArrayField(TEXT("slots"),Rows))return;
  // item_crate and its contents (Tools/l00_items.py), numbered after the rest
  // as in Bridge/entities.py. RB_ITEMS=0 leaves the crate to AshenExtras.h.
  TArray<TSharedPtr<FJsonValue>> All=*Rows;
  if(&Set==&Maps[0]){
   if(auto Extra=ReadItems(Base)){
    const TArray<TSharedPtr<FJsonValue>>* More=nullptr;
    if(Extra->TryGetArrayField(TEXT("slots"),More)){All.Append(*More);Items=true;}
   }
  }
  Rows=&All;
  if(Rows->Num()>MaxSlots)return;
  Set.Slots.SetNum(Rows->Num());
  TSet<UStaticMesh*> Models;
  for(int32 I=0;I<Rows->Num();++I){
   const auto& Row=(*Rows)[I];
   if(!Row.IsValid()||Row->Type!=EJson::Object)continue;
   const TSharedPtr<FJsonObject> Object=Row->AsObject();
   FString SlotName;
   if(&Set==&Maps[0]&&Object->TryGetStringField(TEXT("name"),SlotName)){
    if(SlotName==TEXT("Key"))KeySlot=I;
    if(SlotName==TEXT("door01.door"))DoorSlot[0]=I;
    if(SlotName==TEXT("door04.door"))DoorSlot[1]=I;
    if(SlotName==TEXT("socle_start.combine"))LockSlot[0]=I;
    if(SlotName==TEXT("socle_end.combine"))LockSlot[1]=I;
   }
   FString Path;
   if(!Object->TryGetStringField(TEXT("asset"),Path)||
      !(Path.StartsWith(Prefix)||(Items&&(Path.StartsWith(TEXT("/Game/L00Items/"))||Path.StartsWith(TEXT("/Game/L00Extras/"))))))continue;
   UStaticMesh* Asset=LoadObject<UStaticMesh>(nullptr,*Path,nullptr,LOAD_NoWarn|LOAD_NoRedirects);
   if(!Asset)continue;
   FSlot& Slot=Set.Slots[I];
   FString ClassName;
   Slot.BrushMover=Object->TryGetStringField(TEXT("cls"),ClassName)&&
    (ClassName.StartsWith(TEXT("func_door"))||ClassName==TEXT("func_rot_button")||ClassName==TEXT("func_button"));
   Slot.Actor=Mesh(Asset,FVector::ZeroVector,FRotator::ZeroRotator,true);
   if(auto* A=Slot.Actor.Get())A->SetActorHiddenInGame(true);else continue;
   Object->TryGetBoolField(TEXT("splinter"),Slot.Splinter);
   FString ModelPath;
   Slot.LongPlank=Object->TryGetStringField(TEXT("model"),ModelPath)&&ModelPath.Contains(TEXT("plank12"));
   FString Group;
   if(Object->TryGetStringField(TEXT("debris"),Group))
    for(int32 K=0;K<KindCount;++K)if(Group==Names[K])Slot.Kind=EKind(K);
   // Skeleton bones are listed as wood; they must not burst into planks.
   FString Model;
   Slot.Bone=Object->TryGetStringField(TEXT("model"),Model)&&Model.Contains(TEXT("cr_skel"));
   if(&Set==&Maps[1]&&!Model.StartsWith(TEXT("*")))Slot.RigModel=AshenAnim::HashPath(TCHAR_TO_UTF8(*Model));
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
  FString Json;TSharedPtr<FJsonObject> Root;
  if(FFileHelper::LoadFileToString(Json,*(Base/TEXT("L00Break/break.json")))&&
     FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Json),Root))ReadParts(Root);
  if(Items)ReadParts(ReadItems(Base));
 }
 // RB_SHARDS=0 or no import: the previous parts and lifetimes.
 void LoadShards(const FString& Base){
  FString Json;TSharedPtr<FJsonObject> Root;const TSharedPtr<FJsonObject>* Families=nullptr;
  const FString Dir=Base/TEXT("L00Shards");
  if(FPlatformMisc::GetEnvironmentVariable(TEXT("RB_SHARDS"))==TEXT("0")||!FPaths::FileExists(Dir/TEXT("ready.json"))||
     !FFileHelper::LoadFileToString(Json,*(Dir/TEXT("shards.json")))||
     !FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Json),Root)||!Root.IsValid()||
     !Root->TryGetObjectField(TEXT("families"),Families))return;
  for(int32 K=0;K<KindCount;++K){
   const TArray<TSharedPtr<FJsonValue>>* Rows=nullptr;
   if(!(*Families)->TryGetArrayField(Names[K],Rows))continue;
   for(int32 I=0;I<Rows->Num()&&I<6;++I){
    const auto O=(*Rows)[I]->AsObject();if(!O.IsValid())continue;
    FShard& S=Shards[K][I];
    double Fade=0,Mass=0,Friction=0,Bounce=0;
    O->TryGetNumberField(TEXT("fade"),Fade);O->TryGetNumberField(TEXT("mass"),Mass);
    O->TryGetNumberField(TEXT("friction"),Friction);O->TryGetNumberField(TEXT("bounce"),Bounce);
    O->TryGetBoolField(TEXT("debris"),S.Debris);
    S.Fade=float(Fade);S.Mass=float(Mass);S.Friction=float(Friction);S.Bounce=float(Bounce);S.Set=true;
    const TArray<TSharedPtr<FJsonValue>>* At=nullptr;
    if(O->TryGetArrayField(TEXT("at"),At)&&At->Num()==4){
     Parts[K][I]={FVector((*At)[0]->AsNumber(),(*At)[1]->AsNumber(),(*At)[2]->AsNumber()),float((*At)[3]->AsNumber()),true};
     S.At=true;
    }
   }
  }
  Exact=true;
 }
 void ReadParts(const TSharedPtr<FJsonObject>& Root){
  const TSharedPtr<FJsonObject>* Rows=nullptr;
  if(!Root.IsValid()||!Root->TryGetObjectField(TEXT("pieces"),Rows))return;
  for(int32 K=0;K<KindCount;++K)for(int32 I=0;I<6;++I){
   const TArray<TSharedPtr<FJsonValue>>* V=nullptr;
   if(!(*Rows)->TryGetArrayField(FString::Printf(TEXT("%s%d"),Names[K],I),V)||V->Num()!=4)continue;
   Parts[K][I]={FVector((*V)[0]->AsNumber(),(*V)[1]->AsNumber(),(*V)[2]->AsNumber()),float((*V)[3]->AsNumber()),true};
  }
 }
public:
 int32 KeySlot=INDEX_NONE,DoorSlot[2]={-1,-1},LockSlot[2]={-1,-1};
 float Travel[2]={-1,-1},LockTurn[2]={-1,-1};
 TOptional<FTransform> KeyPose;
 bool GibsLoaded=false;
 template<class TMesh>
 void LoadGibs(const FString& Base,TMesh&& Mesh){
  if(GibsLoaded||!IsLoaded())return;
  GibsLoaded=true;
  if(!FPaths::FileExists(Base/TEXT("L00Gibs/ready.json")))return;
  constexpr int32 Counts[]={5,5,4,6,6,6,2,2,1,1,6,3,2};
  int32 Copies[]={24,5,8,12,6,6,16,8,42,14,1,4,6};
  auto* Smoke=LoadObject<UMaterialInterface>(nullptr,TEXT("/Game/L00Gibs/Dust.Dust"));
  auto* Puff=LoadObject<UMaterialInterface>(nullptr,TEXT("/Game/L00Break/M_Puff.M_Puff"),nullptr,LOAD_NoWarn);
  LoadParts(Base);
  if(FPlatformMisc::GetEnvironmentVariable(TEXT("RB_BREAK"))!=TEXT("0"))LoadShards(Base);
  // The shell of a barrel stays for good (fadetime 0): one per few barrels.
  if(Exact)Copies[Barrel]=16;
  Better=Puff&&FPlatformMisc::GetEnvironmentVariable(TEXT("RB_BREAK"))!=TEXT("0");
  if(Better)Smoke=Puff;
  if(Better)Debris.Load();
  for(int32 K=0;K<KindCount;++K){
   FPool& Pool=Pools[K];Pool.Start=Pieces.Num();
   for(int32 I=0;I<Copies[K]*Counts[K];++I){
    FString Name=FString::Printf(TEXT("%s%d"),Names[K],I%Counts[K]);
    FString Path=K==Dust?(Better?TEXT("/Engine/BasicShapes/Plane.Plane"):TEXT("/Engine/BasicShapes/Sphere.Sphere")):
     K==Link?TEXT("/Game/L00Ropes/ChainLink/StaticMeshes/ChainLink.ChainLink"):
     K==CrateM?FString::Printf(TEXT("/Game/L00Items/Items/StaticMeshes/%s.%s"),*Name,*Name):
     K==Long||K==Skel?FString::Printf(TEXT("/Game/L00Shards/Shards/StaticMeshes/%s.%s"),*Name,*Name):
     FString::Printf(TEXT("/Game/L00Gibs/Gibs/StaticMeshes/%s.%s"),*Name,*Name);
    if((K==CrateM&&!Items)||((K==Long||K==Skel)&&!Exact))break;
    auto* Asset=LoadObject<UStaticMesh>(nullptr,*Path);
    if(!Asset&&K==CrateM)break;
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
    if(Debris.IsOn()&&K!=Dust){
     Debris.Piece(A);
     if(Exact){const FShard& S=Shards[K][Piece.Part];if(S.Set)Debris.Tune(A,S.Friction,S.Bounce,S.Mass);}
    }
    ++Pool.Count;
   }
  }
 }
 // Missing cache or assets leave the game as before.
 template<class TMesh>
 void LoadL00(const FString& Base,TMesh&& Mesh){
  LoadMap(Maps[0],Base,TEXT("L00Entities"),Mesh);
  LoadGibs(Base,Mesh);
 }
 template<class TMesh>
 void LoadL01(const FString& Base,TMesh&& Mesh){
  if(Maps[1].SlotTotal>0)return;
  LoadMap(Maps[1],Base,TEXT("L01Entities"),Mesh);
  LoadGibs(Base,Mesh);
 }
 template<class TMesh>
 void Load(const FString& Base,TMesh&& Mesh){
  LoadMap(Maps[0],Base,TEXT("L00Entities"),Mesh);
  LoadMap(Maps[1],Base,TEXT("L01Entities"),Mesh);
  LoadGibs(Base,Mesh);
 }

 // Incremental per-map solids setup (RB_DEFER_INIT / RB_DEFER_L01).
 void BeginSolidsMap(UWorld* W,uint32 Map,const TArray<AStaticMeshActor*>& SceneActors,bool IncludeProps){
  TSet<AStaticMeshActor*> Own;
  for(const FPiece& P:Pieces)if(auto* A=P.Actor.Get())Own.Add(A);
  Debris.BeginSolids(W,Map,SceneActors,Own,IncludeProps);
 }
 bool StepSolids(double BudgetMs,FString* OutSummary=nullptr){return Debris.StepSolids(BudgetMs,OutSummary);}
 bool IsSolidsPending() const{return Debris.IsSolidsPending();}
 // Hands, characters and effects are no obstacles for debris.
 void SkipSolids(AStaticMeshActor* A){Debris.Skip(A);}

 // Once, after all other loaders have spawned their actors.
 FString Solids(UWorld* W,const TArray<AStaticMeshActor*>& L00,const TArray<AStaticMeshActor*>& L01){
  TSet<AStaticMeshActor*> Own;
  for(const FPiece& P:Pieces)if(auto* A=P.Actor.Get())Own.Add(A);
  return Debris.Solids(W,L00,L01,Own);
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
  BurstAt=At;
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

 // A board that AshenPlanks or AshenTunnel drops: it is plank01 where it stood.
 void Drop(const AStaticMeshActor* A,FName Material){
  const FBox Box=A->GetComponentsBoundingBox(true);
  if(Better&&Exact&&Material==TEXT("Plank"))
   Shatter(Box.GetCenter(),Box.GetSize(),Plank,FVector::ZeroVector,A->GetActorLocation(),A->GetActorQuat(),true,false);
  else Burst(Box.GetCenter(),Box.GetSize(),Material,FVector::ZeroVector);
 }
 // A few flecks where the blade bites wood or stone (AshenImpacts.h).
 void Flecks(const FVector& At,const FVector& Normal,bool Hard,int32 Count){
  if(!Better||!Exact)return;
  FVector Eye=At;FRotator View=FRotator::ZeroRotator;
  Viewer(Eye,View);
  const FVector Look=View.Vector();
  BurstAt=At+Normal*4.;
  for(int32 I=0;I<Count;++I){
   FPiece* P=TakePart(Hard?Stone:Wood,-1,Eye,Look);if(!P)continue;
   const FVector V=Normal*Random.FRandRange(60.f,170.f)+Random.VRand()*70.f+FVector(0,0,Random.FRandRange(20.f,90.f));
   Launch(*P,At+Normal*3.,FQuat(Random.VRand(),Random.FRandRange(0.f,PI)),V,620.f,
          Random.FRandRange(1.5f,4.5f)/FMath::Max(1.f,float(P->Extent.GetMax()*2)),FeetZ);
   P->Fade=1.5f;P->NoKick=true;
  }
 }
 // RB_DEBRIS_REPORT=1: how far the lowest point of each resting part is from
 // what lies under it (negative: inside it).
 void Report(uint32 Map) const{
  int32 Total=0,Floating=0,Sunk=0;double Worst=0.,Deep=0.;
  for(const FPiece& P:Pieces){
   auto* A=P.Actor.Get();
   if(!A||P.Life<=0.f||P.Cloud)continue;
   const auto& V=A->GetStaticMeshComponent()->GetStaticMesh()->GetRenderData()->LODResources[0].VertexBuffers.PositionVertexBuffer;
   const FTransform X=A->GetActorTransform();
   double Gap=1.e9;
   for(uint32 I=0;I<V.GetNumVertices();I+=FMath::Max(1u,V.GetNumVertices()/48)){
    const FVector At=X.TransformPosition(FVector(V.VertexPosition(I)));
    FVector Hit,N;
    if(FDebris::Between(A->GetWorld(),At+FVector(0,0,12.),At-FVector(0,0,900.),Map,Hit,N))Gap=FMath::Min(Gap,At.Z-Hit.Z);
   }
   if(Gap>1.e8)continue;
   ++Total;
   if(Gap>5.){++Floating;Worst=FMath::Max(Worst,Gap);}
   if(Gap<-2.5){++Sunk;Deep=FMath::Min(Deep,Gap);}
   FString Touches;
   if(Gap>5.||Gap<-2.5){
    const FBox Mine=A->GetStaticMeshComponent()->Bounds.GetBox().ExpandBy(3.);
    for(TActorIterator<AStaticMeshActor> It(A->GetWorld());It;++It)
     if(*It!=A&&!It->IsHidden()&&It->GetStaticMeshComponent()->GetStaticMesh()&&
        It->GetStaticMeshComponent()->Bounds.SphereRadius<600.f&&Mine.Intersect(It->GetStaticMeshComponent()->Bounds.GetBox()))
      Touches+=It->GetStaticMeshComponent()->GetStaticMesh()->GetName()+TEXT(" ");
   }
   UE_LOG(LogTemp,Display,TEXT("Rest %s age=%.1f gap_cm=%.1f z=%.1f at=%s size=%s touches=%s"),*A->GetStaticMeshComponent()->GetStaticMesh()->GetName(),P.Age,Gap,A->GetActorLocation().Z,
    *A->GetActorLocation().ToCompactString(),*A->GetStaticMeshComponent()->Bounds.BoxExtent.ToCompactString(),*Touches.Left(300));
  }
  UE_LOG(LogTemp,Display,TEXT("Rest total=%d floating_over5cm=%d worst=%.1f sunk_over2.5cm=%d deepest=%.1f"),Total,Floating,Worst,Sunk,Deep);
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
  KeyPose.Reset();Travel[0]=Travel[1]=LockTurn[0]=LockTurn[1]=-1;
  for(FMapSet& Set:Maps)for(FSlot& Slot:Set.Slots){Slot.HasPose=Slot.Visible=Slot.Gone=false;SetHidden(Slot,true);}
  HidePieces();
  ActiveGeneration=0;LoggedShown=-1;
 }

 // One EN01 suffix; a new generation starts from hidden without debris.
 void Ingest(uint32 Generation,const TArray<FEntityState>& States,uint32 Map=0){
  if(Map>=MapCount||!IsLoaded()||!Generation||States.IsEmpty())return;
  if(Generation!=ActiveGeneration||Map!=ActiveMap){Reset();ActiveGeneration=Generation;ActiveMap=Map;}
  TArray<FSlot>& Slots=Maps[Map].Slots;
  KeyPose.Reset();Travel[0]=Travel[1]=LockTurn[0]=LockTurn[1]=-1;
  for(const FEntityState& S:States){
   if(Map==0&&MoversOn()&&(S.State&1u)){
    if(S.Slot==DoorSlot[0])Travel[0]=S.V[0]+638.86f;
    if(S.Slot==DoorSlot[1])Travel[1]=2758.86f-S.V[1];
    for(int32 I=0;I<2;++I)if(S.Slot==LockSlot[I])
     LockTurn[I]=FMath::Max3(FMath::Abs(FMath::UnwindDegrees(S.V[3])),FMath::Abs(FMath::UnwindDegrees(S.V[4])),FMath::Abs(FMath::UnwindDegrees(S.V[5])));
   }
   if(Map==0&&S.Slot==KeySlot&&(S.State&1u)&&MoversOn()){
    const FVector P=Game(S.V[0],S.V[1],S.V[2]);
    if(FVector::Dist(P,Game(-647.f,-4100.87f,232.f))<80.)
     KeyPose=FTransform(FRotator(-S.V[3],-S.V[4],S.V[5]),P);
   }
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
   if(!Slot.HasPose)Slot.Motion.Clear();
   Slot.HasPose=true;Slot.Visible=Visible;Slot.Gone=Gone;
  }
 }

 // Every live frame: smoothing, scene visibility and flying chips.
 TFunction<bool(uint32)> RigDraws; // the animated skeleton replaces this model (AshenRig.h)
 float TimeRate=1.f; // game seconds per second (AshenSlow.h)
 void Tick(bool Scene,TFunctionRef<void(const FString&)> Note,uint32 Map=0){
  if(!IsLoaded())return;
  SceneShown=Scene;
  const double Now=FPlatformTime::Seconds();
  const float Dt=LastAdvance>0.?FMath::Clamp(float(Now-LastAdvance),0.f,.1f)*TimeRate:0.f;
  LastAdvance=Now;
  ShownCount=HiddenCount=0;
  if(Map!=LastTickMap){
   LastTickMap=Map;
   for(int32 M=0;M<MapCount;++M)if(uint32(M)!=Map)for(FSlot& Slot:Maps[M].Slots)SetHidden(Slot,true);
  }
  if(Map<MapCount)for(FSlot& Slot:Maps[Map].Slots){
   auto* A=Slot.Actor.Get();
   if(!A)continue;
   if(Map!=ActiveMap){SetHidden(Slot,true);continue;}
   const bool Show=Scene&&Slot.Visible&&Slot.HasPose&&!(Slot.RigModel&&RigDraws&&RigDraws(Slot.RigModel));
   if(!Show)Slot.Motion.Clear();
   if(Show&&MoversOn()&&Slot.BrushMover){
    Slot.Motion.Set(A,FTransform(Slot.TargetRot,Slot.TargetPos,A->GetActorScale3D()));
    Slot.Motion.Tick();
    Slot.ShownPos=A->GetActorLocation();Slot.ShownRot=A->GetActorQuat();
   }else if(Show){
    const bool AtTarget=Slot.ShownPos.Equals(Slot.TargetPos,.05f)&&Slot.ShownRot.Equals(Slot.TargetRot,1.e-4f);
    if(!AtTarget){
     const float Dist=FVector::Dist(Slot.ShownPos,Slot.TargetPos);
     if(Dist>240.f){Slot.ShownPos=Slot.TargetPos;Slot.ShownRot=Slot.TargetRot;}
     else if(Dt>0.f){
      float Alpha=1.f-FMath::Exp(-Dt/.07f);
      if(Dist>90.f)Alpha=FMath::Max(Alpha,1.f-90.f/Dist);
      Slot.ShownPos=FMath::Lerp(Slot.ShownPos,Slot.TargetPos,Alpha);
      Slot.ShownRot=FQuat::Slerp(Slot.ShownRot,Slot.TargetRot,Alpha);
     }
    }
    if(!A->GetActorLocation().Equals(Slot.ShownPos,.05f)||!A->GetActorQuat().Equals(Slot.ShownRot,1.e-4f))
     A->SetActorLocationAndRotation(Slot.ShownPos,Slot.ShownRot,false,nullptr,ETeleportType::TeleportPhysics);
   }
   SetHidden(Slot,!Show);
   Show?++ShownCount:++HiddenCount;
  }
  FVector Eye=FVector::ZeroVector;FRotator View=FRotator::ZeroRotator;
  if(Better&&LivePieces>0)Viewer(Eye,View);
  const FVector Look=View.Vector();
  const double Began=FPlatformTime::Seconds();
  int32 Live=0,Awake=0;
  if(Debris.IsOn()&&Scene){Debris.Tick(Map,[this](const FBox& Box){WakeIn(Box);});Kick(Eye,Dt);}
  ON_SCOPE_EXIT{
   if(!Debris.IsOn()||!Scene)return;
   const double Ms=1000.*(FPlatformTime::Seconds()-Began);
   Cost.Tick+=Ms;Cost.TickMax=FMath::Max(Cost.TickMax,Ms);++Cost.Frames;
   if(Cost.Frames<120)return;
   static const bool Rests=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_DEBRIS_REPORT"))==TEXT("1");
   if(Rests&&Live)Report(Map);
   if(Awake)UE_LOG(LogTemp,Display,TEXT("Debris live=%d awake=%d tick_ms=%.3f max=%.3f burst_ms=%.2f"),Live,Awake,Cost.Tick/Cost.Frames,Cost.TickMax,1000.*Cost.Burst);
   Cost=FCost();
  };
  if(LivePieces>0)for(FPiece& P:Pieces){
   if(P.Life<=0.f)continue;
   auto* A=P.Actor.Get();
   P.Age+=Dt;
   if(Better){
    if(!A||!Scene||!Simulate(P,A,Dt,Eye,Look)){P.Life=0.f;LivePieces=FMath::Max(0,LivePieces-1);if(A){A->SetActorHiddenInGame(true);if(Debris.IsOn()&&!P.Cloud)FDebris::Stop(A);}}
    else if(!P.Cloud&&Debris.IsOn()){++Live;Awake+=A->GetStaticMeshComponent()->RigidBodyIsAwake();}
    continue;
   }
   if(!A||!Scene||(P.Cloud&&P.Age>=P.Life)){P.Life=0.f;LivePieces=FMath::Max(0,LivePieces-1);if(A)A->SetActorHiddenInGame(true);continue;}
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
