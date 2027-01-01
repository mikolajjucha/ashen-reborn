#pragma once

#include "CoreMinimal.h"
#include "AshenSmoke.h"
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
 // The room of the 3D skybox is drawn this many times farther (FSky::Push).
 static constexpr double SkyPush=50.,SkyScale=4.; // scale of the sky_camera of L01_A
private:
 enum EKind { Wood,Metal,Stone,Barrel,CrateD,CrateA,Plank,Stave,Dust,Link,CrateM,Long,Skel,KindCount };
 static constexpr const TCHAR* Names[KindCount]={TEXT("Wood"),TEXT("Metal"),TEXT("Stone"),TEXT("Barrel"),TEXT("CrateD"),TEXT("CrateA"),TEXT("Plank"),TEXT("Stave"),TEXT("Dust"),TEXT("Link"),TEXT("CrateM"),TEXT("Long"),TEXT("Skel")};
 // break{} of the parent model and the physics of the part (Tools/l00_shards.py).
 struct FShard {float Fade=0.f,Mass=0.f,Friction=0.f,Bounce=0.f;bool Debris=false,At=false,Set=false;};
 struct FPool {int32 Start=0,Count=0;TArray<int32> Extra;} Pools[KindCount];
 // Own parts of a breakable model of a later map (Tools/l01_shards.py).
 struct FOwnPart {FShard Shard;FVector At=FVector::ZeroVector;float Yaw=0.f;int32 Kind=0;TArray<int32> Pieces;}; // Kind 1: hoop (rolls)
 struct FOwn {TArray<FOwnPart> Parts;bool Hard=false,Generic=false;int32 Count=4;EKind Material=Wood;
  int32 KitFamily=0;bool Directional=false;}; // KitFamily: 1 wood, 2 ceramic, 3 glass, 4 bone, 5 stone, 6 metal, 7 soft
 struct FSlot {
  FMover Motion;bool BrushMover=false;
  double PropUntil=0.;
  uint16 PropId=0; // EN01 bits 2..12 edict, 13..15 low serial, drawing only
  uint32 RigModel=0; // L01_A: hash of the MDL path, see RigDraws
  TWeakObjectPtr<AStaticMeshActor> Actor;
  FVector ShownPos=FVector::ZeroVector,TargetPos=FVector::ZeroVector;
  FQuat ShownRot=FQuat::Identity,TargetRot=FQuat::Identity;
  EKind Kind=Wood;
  FName ModelKey,CampaignKey;
  int32 Entity=INDEX_NONE;
  FVector Velocity=FVector::ZeroVector;
  double LastSample=0.;
  bool HasPose=false,Visible=false,Gone=false,Splinter=false,Hidden=true,Bone=false,LongPlank=false;
  FQuat Turn=FQuat::Identity; // mesh frame to the frame the game poses it in
  float Fade=0.f;  // fademaxdist in cm, 0: seen from any distance
  bool Sky=false;  // in the 3D skybox: poses are the apparent ones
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
  bool Keep=false; // main fragments are never reclaimed while in view
  uint32 OwnMap=MAX_uint32;
  // Water (RB_WATER_SINK): Floats by material family. Wet/WetZ are cached
  // at WetPos and recomputed only after moving over 20 cm from it.
  bool Floats=false,Wet=false,WetValid=false;
  double WetZ=0.;
  FVector WetPos=FVector::ZeroVector;
  float Bob=0.f; // sway phase
 };
 // Where an original break piece sits inside its parent model.
 struct FPart {FVector Offset=FVector::ZeroVector;float Yaw=0.f;bool Set=false;};
 struct FReplaced {FString Mesh;FVector Position;};
 struct FMapSet {TArray<FSlot> Slots;TArray<int32> Distant;TArray<FReplaced> Replaced;int32 ModelTotal=0,SlotTotal=0;TMap<FName,FOwn> Own,Campaign;bool Kept=true;};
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
 TSharedPtr<FJsonObject> GibCatalog;
 // Pre-cut break kits (BreakKitsWood / BreakKitsHard), shared by all maps.
 TMap<FName,FOwn> Kits;
 TSharedPtr<FJsonObject> KitRoots[2];
 bool KitsRead=false;
 FPart Parts[KindCount][6];
 FShard Shards[KindCount][6];
 bool Exact=false; // L00Shards loaded: parts and lifetimes as in the data
 uint32 ChainMap=MAX_uint32,ChainGeneration=0;bool ChainWasBroken=false;
 double FeetZ=-1.e9;
 // Rigid pieces (RB_DEBRIS): they fall on the real scene and lean on walls.
 FDebris Debris;
 FVector LastEye=FVector::ZeroVector,BurstAt=FVector::ZeroVector;
 struct FCost {double Tick=0.,TickMax=0.,Burst=0.;int32 Frames=0;} Cost;

 static bool CampaignGibsOn(){
  static const bool On=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_CAMPAIGN_GIBS"))!=TEXT("0");
  return On;
 }
 // RB_UE_BREAK=0: back to the old scatter; the exact break{} pieces stay off.
 static bool UeBreakOn(){
  static const bool On=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_UE_BREAK"))!=TEXT("0");
  return On;
 }
 // RB_WATER_SINK=0: pieces ignore water, as before.
 static bool WaterSinkOn(){
  static const bool On=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_WATER_SINK"))!=TEXT("0");
  return On;
 }
 // Buoyancy by material family: wood floats, the rest sinks.
 static bool KindFloats(EKind Kind){
  return Kind==Wood||Kind==Plank||Kind==Stave||Kind==Barrel||Kind==CrateD||Kind==CrateA||Kind==CrateM;
 }
 static bool KitFloats(int32 KitFamily){return KitFamily==1||KitFamily==7;} // wood, soft
 static bool Offscreen(const FPiece& P,const FVector& Eye,const FVector& Look){
  const FVector To=P.Position-Eye;
  return To.SizeSquared()>FMath::Square(250.)&&(To.GetSafeNormal()|Look)<.20;
 }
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
   FPiece& P=*Taken;P.Floats=KindFloats(Family);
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
 // Brush models are numbered per map: "*11" on L00 is the family "L00/*11".
 static FName KitKey(uint32 Map,const FSlot& Slot){
  const FString Model=Slot.ModelKey.ToString();
  return Model.StartsWith(TEXT("*"))?FName(*(FString(MapTag(Map))+TEXT("/")+Model)):Slot.ModelKey;
 }
 void Splinter(const FSlot& Slot){
  auto* A=Slot.Actor.Get();if(!A)return;
  const auto Box=A->GetStaticMeshComponent()->GetStaticMesh()->GetBoundingBox()
   .TransformBy(FTransform(Slot.TargetRot,Slot.TargetPos,A->GetActorScale3D()));
  FMapSet& Set=Maps[ActiveMap];
  FOwn* Own=Set.Campaign.Find(Slot.CampaignKey);
  const bool Catalogued=Own!=nullptr;
  if(!Own)Own=Set.Own.Find(Slot.ModelKey);
  if(Better&&UeBreakOn()){
   // Pre-cut kits first: the struck side sprays, the rest collapses.
   if(FOwn* Kit=Kits.Find(KitKey(ActiveMap,Slot))){
    const int32 Count=Shatter(Box.GetCenter(),Box.GetSize(),Kit->Material,Slot.Velocity,Slot.TargetPos,Slot.TargetRot,
                              true,Slot.Bone,Kit,false,A);
    UE_LOG(LogTemp,Display,TEXT("Reborn Break map=%s entity=%d model=%s pieces=%d kit=%d"),
           MapTag(ActiveMap),Slot.Entity,*Slot.ModelKey.ToString(),Count,Kit->KitFamily);
    return;
   }
   const EKind Legacy=Exact&&Slot.LongPlank?Long:Exact&&Slot.Bone?Skel:Slot.Kind;
   const EKind Kind=Catalogued?Own->Material:Own?(Own->Hard?Stone:Wood):Legacy;
   const int32 Count=Shatter(Box.GetCenter(),Box.GetSize(),Kind,Slot.Velocity,Slot.TargetPos,Slot.TargetRot,
                             true,Slot.Bone,Own,CampaignGibsOn(),CampaignGibsOn()?A:nullptr);
   UE_LOG(LogTemp,Display,TEXT("Reborn Break map=%s entity=%d model=%s pieces=%d generic=%d"),
          MapTag(ActiveMap),Slot.Entity,*Slot.ModelKey.ToString(),Count,Own?int32(Own->Generic):0);
   return;
  }
  FVector Eye=Box.GetCenter();FRotator View=FRotator::ZeroRotator;
  if(auto* PC=A->GetWorld()->GetFirstPlayerController())PC->GetPlayerViewPoint(Eye,View);
  const FVector Push=(Box.GetCenter()-Eye).GetSafeNormal2D()*125.;
  Scatter(Box.GetCenter(),Box.GetSize(),Slot.Kind,Slot.Velocity+Push,Slot.TargetRot.Rotator());
 }
 // ---- RB_BREAK: the parent falls apart from where it stood ----
 void Viewer(FVector& Eye,FRotator& View) const{
  for(const FPiece& P:Pieces)if(auto* A=P.Actor.Get()){
   if(auto* PC=A->GetWorld()->GetFirstPlayerController())PC->GetPlayerViewPoint(Eye,View);
   return;
  }
 }
 // Return a free piece first. A large chunk can be replaced only once
 // the player has had time to see it land and has turned far enough away.
 bool Reuse(int32 Index,const FVector& Eye,const FVector& Look,int32& Best,double& Score) const{
  const FPiece& P=Pieces[Index];
  if(!P.Actor.IsValid())return false;
  if(P.Life<=0.f){Best=Index;return true;}
  const bool Away=Offscreen(P,Eye,Look);
  if(P.Keep&&(P.Age<2.5f||!Away))return false;
  const double Candidate=P.Age+(Away?1.e6:0.);
  if(Candidate>Score){Best=Index;Score=Candidate;}
  return false;
 }
 int32 ClonePiece(int32 Index,const FShard* Shard){
  const FPiece& Prototype=Pieces[Index];
  auto* Sample=Prototype.Actor.Get();if(!Sample)return INDEX_NONE;
  const FVector Extent=Prototype.Extent;
  const int32 Part=Prototype.Part;
  const uint32 Owner=Prototype.OwnMap;
  auto* A=Sample->GetWorld()->SpawnActor<AStaticMeshActor>();
  if(!A)return INDEX_NONE;
  auto* C=A->GetStaticMeshComponent();
  auto* Template=Sample->GetStaticMeshComponent();
  A->SetActorHiddenInGame(true);A->SetActorEnableCollision(false);
  C->SetMobility(EComponentMobility::Movable);C->SetStaticMesh(Template->GetStaticMesh());C->SetCastShadow(false);
  for(int32 I=0;I<Template->GetNumMaterials();++I)C->SetMaterial(I,Template->GetMaterial(I));
  if(Debris.IsOn()){
   Debris.Piece(A);
   if(Shard&&Shard->Set)Debris.Tune(A,Shard->Friction,Shard->Bounce,Shard->Mass);
   Debris.Skip(A);
  }
  FPiece& Piece=Pieces.AddDefaulted_GetRef();Piece.Actor=A;Piece.Extent=Extent;
  Piece.Part=Part;Piece.OwnMap=Owner;
  return Pieces.Num()-1;
 }
 // Part<0 takes any piece of the family.
 FPiece* TakePart(EKind Family,int32 Part,const FVector& Eye,const FVector& Look,bool Keep=false){
  FPool& Pool=Pools[Family];
  int32 Best=INDEX_NONE,Prototype=INDEX_NONE;double Score=-1.;
  for(int32 I=Pool.Start;I<Pool.Start+Pool.Count;++I){
   if(Part>=0&&Pieces[I].Part!=Part)continue;
   if(Pieces[I].Actor.IsValid())Prototype=I;
   if(Reuse(I,Eye,Look,Best,Score))return &Pieces[Best];
  }
  for(int32 I:Pool.Extra)if(Part<0||Pieces[I].Part==Part)
   if(Reuse(I,Eye,Look,Best,Score))return &Pieces[Best];
  if(Best==INDEX_NONE&&Keep&&Prototype!=INDEX_NONE){
   Best=ClonePiece(Prototype,&Shards[Family][Pieces[Prototype].Part]);
   if(Best!=INDEX_NONE)Pool.Extra.Add(Best);
  }
  if(Best!=INDEX_NONE)Pieces[Best].Floats=KindFloats(Family);
  return Best==INDEX_NONE?nullptr:&Pieces[Best];
 }
 void Launch(FPiece& P,const FVector& At,const FQuat& Rot,const FVector& Velocity,float Spin,float Scale,float Floor,bool Keep=false){
  if(P.Life<=0.f)++LivePieces;
  P.Cloud=false;P.Still=false;P.Age=0.f;P.Life=1.f;P.Bob=Random.FRandRange(0.f,6.283f);P.Wet=false;P.WetValid=false;
  P.Fade=0.f;P.NoKick=false;P.Keep=Keep;
  P.Position=At;P.Quat=Rot;P.Velocity=Velocity;P.Scale=Scale;P.Floor=Floor;
  P.Omega=Random.VRand()*FMath::DegreesToRadians(Spin*Random.FRandRange(.5f,1.f));
  if(auto* A=P.Actor.Get()){
   if(Debris.IsOn()){
    // Next to a wall some pieces would start behind it.
    FVector Wall,N;P.Saved=0;
    if(FDebris::Between(A->GetWorld(),BurstAt,At,Wall,N))P.Position=Wall+N*2.;
    Debris.Start(A,P.Position,Rot,Scale,Velocity,P.Omega,ActiveMap);
   }
   else{
    A->SetActorScale3D(FVector(Scale));
    A->SetActorLocationAndRotation(At,Rot);
   }
   A->SetActorHiddenInGame(false);
  }
 }
 int32 Shatter(const FVector& Center,const FVector& Size,EKind Kind,const FVector& Momentum,
              const FVector& Origin,const FQuat& Rot,bool Model,bool Bone,FOwn* Own=nullptr,bool Keep=false,const AActor* Source=nullptr){
  const double Began=FPlatformTime::Seconds();
  ON_SCOPE_EXIT{Cost.Burst=FMath::Max(Cost.Burst,FPlatformTime::Seconds()-Began);};
  BurstAt=Center;
  if(Debris.IsOn())Debris.Drop(Center,[this](const FBox& Box){WakeIn(Box);},Source);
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
  if(Own)Large=FallOwn(*Own,Center,Size,Carry,Hit,Origin,Rot,Floor,Eye,Look,Keep);
  else if(Model&&Exact&&Shards[Kind][0].Set)Large=Fall(Center,Size,Kind,Carry,Hit,Origin,Rot,Floor,Eye,Look,Keep);
  else if(Model&&(Kind==Barrel||Kind==CrateD||Kind==CrateA||Kind==CrateM||Kind==Plank))
   // barrel01_cha1 is a nearly whole shell, so it looks like the barrel never
   // broke. The stave panels cover a third of the ring: repeat them around it.
   for(int32 J=0,N=Kind==Barrel?18:6;J<N;++J){
    const int32 I=J%6,Turn=J/6;
    const FPart& Part=Parts[Kind][I];
    if(!Part.Set||(Kind==Barrel&&(I==0||(I==5&&Turn))))continue;
    const FQuat Ring(FVector::UpVector,FMath::DegreesToRadians(120.f*Turn));
    FPiece* P=TakePart(Kind,I,Eye,Look,Keep);if(!P)continue;
    const FVector At=Origin+Rot.RotateVector(Ring.RotateVector(Part.Offset));
    const float Big=FMath::Max(float(P->Extent.GetMax()*2),1.f);
    const float Light=FMath::Clamp(75.f/Big,.6f,1.f);
    const FVector Out=(At-Center).GetSafeNormal2D();
    const FVector V=Carry+(Hit*Random.FRandRange(50.f,130.f)+Out*Random.FRandRange(90.f,170.f)+
                          FVector(0,0,Random.FRandRange(20.f,120.f)))*Light;
    Launch(*P,At,Rot*Ring*FQuat(FVector::UpVector,FMath::DegreesToRadians(Part.Yaw)),V,120.f*Light,1.f,Floor,Keep);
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
    FPiece* P=TakePart(Family,-1,Eye,Look,Keep);if(!P)continue;
    const FVector At=Center+FVector(Random.FRandRange(-.3f,.3f),Random.FRandRange(-.3f,.3f),
                                    Random.FRandRange(-.25f,.3f))*Size;
    const float Length=Span*Random.FRandRange(.22f,.42f);
    const FVector V=Carry+Hit*Random.FRandRange(50.f,150.f)+(At-Center).GetSafeNormal()*Random.FRandRange(30.f,110.f)+
                    FVector(0,0,Random.FRandRange(10.f,100.f));
    Launch(*P,At,FQuat(Random.VRand(),Random.FRandRange(0.f,.6f))*Rot,V,170.f,
           Length/FMath::Max(1.f,float(P->Extent.GetMax()*2)),Floor,Keep);
    ++Large;
   }
  }
  // Fine splinters, grit or bone shards.
  // Splinters are our own addition; with the real parts a few are enough.
  const bool Tiny=Own&&Size.GetMax()<35.; // an apple or a plate: its parts are enough
  const int32 Chips=Tiny||(Own&&Keep)?0:Exact&&Large?(Bone?3:5):Bone?8:Hard?8:14;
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
  Puff(Center,Size,Hit,Floor,FMath::Clamp(Span,45.f,110.f),Tiny?1:Bone?3:7,Eye,Look);
  return Large;
 }
 FPiece* TakeOwn(FOwnPart& Part,const FVector& Eye,const FVector& Look,bool Keep=false){
  int32 Best=INDEX_NONE;double Score=-1.;
  for(int32 I:Part.Pieces)if(Reuse(I,Eye,Look,Best,Score))return &Pieces[Best];
  if(Best==INDEX_NONE&&Keep&&!Part.Pieces.IsEmpty()){
   Best=ClonePiece(Part.Pieces[0],&Part.Shard);
   if(Best!=INDEX_NONE)Part.Pieces.Add(Best);
  }
  return Best==INDEX_NONE?nullptr:&Pieces[Best];
 }
 // Exact pieces use the parent's pose; generic pieces break out from inside it.
 int32 FallOwn(FOwn& Own,const FVector& Center,const FVector& Size,const FVector& Carry,const FVector& Hit,
               const FVector& Origin,const FQuat& Rot,double Floor,const FVector& Eye,const FVector& Look,bool Keep){
  if(Own.Parts.IsEmpty())return 0;
  int32 Count=0;
  const int32 Total=Own.Generic?Own.Count:Own.Parts.Num();
  for(int32 I=0;I<Total;++I){
   FOwnPart& Part=Own.Parts[Own.Generic?Random.RandRange(0,Own.Parts.Num()-1):I];
   FPiece* P=TakeOwn(Part,Eye,Look,Keep);if(!P)continue;
   P->Floats=KitFloats(Own.KitFamily)||Own.Material==Wood;
   const FVector At=Own.Generic?Center+Random.VRand()*Size*.26:Origin+Rot.RotateVector(Part.At);
   const FQuat Turn=Own.Generic?FQuat(Random.VRand(),Random.FRandRange(0.f,PI))*Rot:
    Rot*FQuat(FVector::UpVector,FMath::DegreesToRadians(Part.Yaw));
   const float Light=FMath::Clamp(8.f/FMath::Max(Part.Shard.Mass,1.f),.25f,1.f);
   const float Scale=Own.Generic?FMath::Clamp(float(Size.GetMax())*Random.FRandRange(.20f,.35f)/
                                             FMath::Max(1.f,float(P->Extent.GetMax()*2)),.22f,2.f):1.f;
   const FVector Out=(At-Center).GetSafeNormal2D();
   FVector V=Carry+(Hit*Random.FRandRange(85.f,160.f)+Out*Random.FRandRange(70.f,160.f)+
                         FVector(0,0,Random.FRandRange(20.f,120.f)))*Light;
   if(Own.Directional){
    // The struck side sprays along the blow; the far side loses support and
    // mostly slumps sideways. Never an even burst in all directions.
    const float Side=FVector::DotProduct(Out,Hit);
    const float Push=Side>.25f?Random.FRandRange(120.f,220.f):Side<-.25f?Random.FRandRange(10.f,40.f):
                     Random.FRandRange(40.f,100.f);
    V=Carry+(Hit*Push+Out*Random.FRandRange(15.f,55.f)+
             FVector(0,0,Random.FRandRange(0.f,45.f)))*Light;
   }
   Launch(*P,At,Turn,V,150.f*Light,Scale,Floor,Keep);
   P->Fade=Part.Shard.Fade;P->NoKick=Part.Shard.Debris;
   // A heavy piece that retains most of the parent's volume needs enough
   // turn to tip over. Otherwise a damaged shell can stay upright.
   const bool Shell=!Own.Generic&&Part.Shard.Mass>=20.f&&2.*P->Extent.GetMin()>=.65*Size.GetMax();
   const float Tilt=Random.FRandRange(1.2f,3.2f);
   const FVector Way=(Shell||Out.IsNearlyZero())?Hit:Out;
   if(Own.Directional&&Part.Kind==1){
    // A hoop falls and rolls away along the blow.
    const FVector Flat=V.GetSafeNormal2D();
    P->Omega=FVector::CrossProduct(FVector::UpVector,Flat.IsNearlyZero()?Hit:Flat)*
             FMath::Clamp(float(V.Size2D())/FMath::Max(float(P->Extent.GetMax()),5.f),1.f,6.f);
   }else P->Omega+=FVector::CrossProduct(FVector::UpVector,Way)*(Shell?4.f+.25f*Tilt:Tilt*Light);
   if(Debris.IsOn())if(auto* A=P->Actor.Get())A->GetStaticMeshComponent()->SetPhysicsAngularVelocityInRadians(P->Omega);
   ++Count;
  }
  return Count;
 }
 // Exactly the parts of the parent's break{}, assembled where it stood.
 int32 Fall(const FVector& Center,const FVector& Size,EKind Kind,const FVector& Carry,const FVector& Hit,
            const FVector& Origin,const FQuat& Rot,double Floor,const FVector& Eye,const FVector& Look,bool Keep){
  int32 Count=0;
  for(int32 I=0;I<6;++I){
   const FShard& S=Shards[Kind][I];
   if(!S.Set||(S.At&&!Parts[Kind][I].Set))continue;
   FPiece* P=TakePart(Kind,I,Eye,Look,Keep);if(!P)continue;
   // Bone chips carry no place of their own: they start along the bone.
   const FVector At=S.At?Origin+Rot.RotateVector(Parts[Kind][I].Offset)
                        :Center+FVector(Random.FRandRange(-.3f,.3f),Random.FRandRange(-.3f,.3f),Random.FRandRange(-.2f,.2f))*Size;
   // Heavy parts (the shell of the barrel, 70 kg) only rock, chips fly.
   const float Light=FMath::Clamp(8.f/FMath::Max(S.Mass,1.f),.25f,1.f);
   const FVector Out=(At-Center).GetSafeNormal2D();
   const FVector V=Carry+(Hit*Random.FRandRange(50.f,130.f)+Out*Random.FRandRange(70.f,160.f)+
                         FVector(0,0,Random.FRandRange(20.f,120.f)))*Light;
   Launch(*P,At,S.At?Rot*FQuat(FVector::UpVector,FMath::DegreesToRadians(Parts[Kind][I].Yaw))
                    :FQuat(Random.VRand(),Random.FRandRange(0.f,PI))*Rot,V,S.At?150.f*Light:400.f,1.f,Floor,Keep);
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
  if(FSmoke::BreakDust(Center,Size,Hit,Width,Count))return;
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
   P.Cloud=true;P.Keep=false;P.Still=false;P.Age=0.f;P.Life=Random.FRandRange(.8f,1.6f);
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
  if(P.Wet&&WaterSinkOn()){
   // Water: sinkers drag and settle on the bottom; floaters rise to the
   // surface and sway. Chaos still integrates; this only steers velocity.
   if(!C->RigidBodyIsAwake()){
    if(P.Floats)C->WakeRigidBody();else return true;
   }
   const FQuat Q=A->GetActorQuat();const FVector E=P.Extent*P.Scale;
   const double Half=FMath::Abs(Q.GetAxisZ().Z)*E.Z+FMath::Abs(Q.GetAxisX().Z)*E.X+FMath::Abs(Q.GetAxisY().Z)*E.Y;
   FVector V=C->GetPhysicsLinearVelocity();
   if(P.Floats){
    // True buoyancy: cancels gravity (980) and springs to the surface.
    const double Target=P.WetZ-Half*.3+FMath::Sin(P.Age*1.9f+P.Bob)*1.1;
    V.Z+=float((980.+60.*(Target-A->GetActorLocation().Z)-11.*V.Z)*Dt);
    V.X*=FMath::Exp(-2.5f*Dt);V.Y*=FMath::Exp(-2.5f*Dt);
    C->SetPhysicsLinearVelocity(V);
    C->SetPhysicsAngularVelocityInRadians(C->GetPhysicsAngularVelocityInRadians()*FMath::Exp(-2.5f*Dt));
   }else{
    C->SetPhysicsLinearVelocity(V*FMath::Exp(-2.f*Dt));
   }
  }
  if(!UeBreakOn()&&!P.Keep&&P.Age>45.f){
   const FVector To=P.Position-Eye;
   if(FVector::DotProduct(To.GetSafeNormal(),Look)<.2&&To.SizeSquared()>FMath::Square(250.))return false;
   if(P.Age>90.f){
    if(!P.Still){P.Still=true;P.Floor=P.Position.Z;FDebris::Stop(A);}
    P.Position.Z-=1.2f*Dt;
    A->SetActorLocation(P.Position);
    return P.Position.Z+P.Extent.GetMax()*P.Scale>P.Floor;
   }
  }
  if(!C->RigidBodyIsAwake()){P.Position=A->GetActorLocation();return true;}
  // The ray replaces continuous collision; every fourth frame is enough.
  if(((GFrameCounter+(&P-Pieces.GetData()))&3)!=0)return true;
  const FVector Moved=A->GetActorLocation();
  FVector At,N;
  if(!Moved.Equals(P.Position,.01)&&FDebris::Between(A->GetWorld(),P.Position,Moved,At,N)){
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
  if(P.Age>6.f&&!(P.Wet&&P.Floats)&&C->GetPhysicsLinearVelocity().SizeSquared()<100.)C->PutRigidBodyToSleep();
  return true;
 }
 void WakeIn(const FBox& Box){
  if(LivePieces<=0)return;
  const FBox Near=Box.ExpandBy(12.);
  for(FPiece& P:Pieces)if(P.Life>0.f&&!P.Cloud&&(P.Keep||P.Age<90.f))if(auto* A=P.Actor.Get())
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
   if(P.Life<=0.f||P.Cloud||P.NoKick||P.Age<.6f||(!P.Keep&&P.Age>=90.f)||P.Position.Z<FeetZ-15.||P.Position.Z>FeetZ+55.)continue;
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
  // Pieces stay where they land (user decision). Only RB_UE_BREAK=0 keeps
  // the old fadetime vanishing of the main tree.
  if(!UeBreakOn()&&!P.Keep&&Exact&&P.Fade>0.f&&P.Age>=P.Fade){
   const FVector To=P.Position-Eye;
   if(FVector::DotProduct(To.GetSafeNormal(),Look)<.5)return false;
  }
  // Water contact for both paths (RB_WATER_SINK=0: off). Cached on the
  // piece; recomputed only after moving over 20 cm. A solid hit between
  // the piece and the surface (floor under a pool) means dry.
  if(WaterSinkOn()&&WaterAt&&(!P.WetValid||FVector::DistSquared(P.Position,P.WetPos)>400.)){
   P.WetPos=P.Position;P.WetValid=true;P.Wet=false;
   double Z=0.;
   if(WaterAt(ActiveMap,P.Position,Z)&&P.Position.Z<Z){
    FVector Hit,N;
    if(!FDebris::Between(A->GetWorld(),P.Position+FVector(0,0,2.),FVector(P.Position.X,P.Position.Y,Z-1.),Hit,N))
     {P.Wet=true;P.WetZ=Z;}
   }
  }
  if(Debris.IsOn())return Rigid(P,A,Dt,Eye,Look);
  // Old debris leaves only quietly: out of view, or by sinking very slowly.
  if(!UeBreakOn()&&!P.Keep&&P.Age>45.f){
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
   if(P.Wet){
    if(P.Floats){
     // True buoyancy: cancels gravity (980, applied above) and springs
     // to the surface: a = 980 + 60*(Target-z) - 11*v.z.
     const double Target=P.WetZ-Half*.3+FMath::Sin(P.Age*1.9f+P.Bob)*1.1;
     P.Velocity.Z+=float((980.+60.*(Target-P.Position.Z)-11.*P.Velocity.Z)*Step);
     P.Velocity.X*=FMath::Exp(-2.5f*Step);P.Velocity.Y*=FMath::Exp(-2.5f*Step);
     P.Omega*=FMath::Exp(-3.f*Step);
     if(P.Position.Z-Half>P.Floor)continue;
    }else P.Velocity*=FMath::Exp(-2.2f*Step); // drag: sinks slower, then settles
   }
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
 int32 SourceNumber(uint32 Map,uint16 Slot)const{
  return Map<MapCount&&Maps[Map].Slots.IsValidIndex(Slot)?Maps[Map].Slots[Slot].Entity:INDEX_NONE;
 }
 bool IsLoaded() const{for(const FMapSet& M:Maps)if(M.SlotTotal>0)return true;return false;}

 // The same mesh and break owner throughout a throw. RPS2 reports the
 // pose actually present in Source, including accepted Chaos endpoints.
 // Never display an unacknowledged future pose, or resurrect a gone slot.
 struct FPropPose {uint16 Id;FTransform At;bool Visible;};
 void PropPoses(uint32 Map,TMap<uint32,FPropPose>& Out)const{
  Out.Reset();
  if(Map>=MapCount)return;
  for(const FSlot& S:Maps[Map].Slots)if(S.HasPose&&S.Entity>=0)
   Out.Add(S.Entity,FPropPose{S.PropId,FTransform(S.TargetRot,S.TargetPos),S.Visible&&!S.Gone});
 }
 bool PropSample(uint32 Map,uint32 Gen,uint16 Id,FName Model,const FTransform& At,const FVector& Velocity,bool Direct){
  if(Map>=MapCount||Map!=ActiveMap||Gen!=ActiveGeneration)return false;
  for(FSlot& S:Maps[Map].Slots){
   if(S.PropId!=Id||!S.Visible||S.Gone||!S.HasPose||S.ModelKey!=Model)continue;
   S.TargetPos=At.GetLocation();S.TargetRot=At.GetRotation()*S.Turn;
   S.Velocity=Velocity;
   S.PropUntil=Direct?FPlatformTime::Seconds()+.045:0.;
   if(Direct){S.ShownPos=S.TargetPos;S.ShownRot=S.TargetRot;}
   return true;
  }
  return false;
 }
 // Reuse the water module's family policy when installed. Without it
 // submerged props remain native. A surfaceprop supplies missing kit data.
 template<typename T=FEntities> bool PropWater(FName Model,FName Surface,bool& Floats)const{
  if constexpr(requires {T::WaterSinkOn();T::KitFloats(0);}){
   if(!T::WaterSinkOn())return false;
   const FOwn* Kit=Kits.Find(Model);
   Floats=T::KitFloats(Kit&&Kit->KitFamily?Kit->KitFamily:
     (Surface.ToString().StartsWith(TEXT("wood"))?1:0));
   return true;
  }
  return false;
 }

private:
 bool Items=false;
 static TSharedPtr<FJsonObject> ReadReady(const FString& Dir,const TCHAR* File,const TCHAR* Switch){
  FString Json;TSharedPtr<FJsonObject> Root;
  if(FPlatformMisc::GetEnvironmentVariable(Switch)==TEXT("0")||
     !FPaths::FileExists(Dir/TEXT("ready.json"))||
     !FFileHelper::LoadFileToString(Json,*(Dir/File))||
     !FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Json),Root))return nullptr;
  return Root;
 }
 static TSharedPtr<FJsonObject> ReadItems(const FString& Base,const FString& Folder=TEXT("L00Items")){
  return ReadReady(Base/Folder,TEXT("items.json"),TEXT("RB_ITEMS"));
 }
 // dev/dev_windowportal: the pane that fades in over a func_areaportalwindow
 // once the player is far enough for Source to stop drawing what is behind it.
 // UE always draws that, so the pane is left out. It has no picture of its own
 // and came out as a wall of the substitute sandstone.
 static bool IsPane(const FName& Slot){return Slot.ToString().Contains(TEXT("dev_windowportal"));}
 static int32 PortalPanes(const UStaticMesh* Mesh){
  int32 N=0;
  for(const FStaticMaterial& M:Mesh->GetStaticMaterials())N+=IsPane(M.MaterialInterface?M.MaterialInterface->GetFName():M.MaterialSlotName);
  return N;
 }
 static void HidePanes(UStaticMeshComponent* C){
  auto* Hide=LoadObject<UMaterialInterface>(nullptr,TEXT("/Game/L00Water/M_Hide.M_Hide"),nullptr,LOAD_NoWarn);
  if(Hide)for(int32 I=0;I<C->GetNumMaterials();++I)if(auto* M=C->GetMaterial(I);M&&IsPane(M->GetFName()))C->SetMaterial(I,Hide);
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
  }else{
   // Items and far figures (Tools/l01_items.py), then decals which wait for
   // their Activate (Tools/l01_decals.py): the order of _later() in the bridge.
   const FString Tag=FString(Folder).LeftChop(8); // "Entities"
   const TArray<TSharedPtr<FJsonValue>>* More=nullptr;
   if(auto Extra=ReadItems(Base,Tag+TEXT("Items"))){
    if(Extra->TryGetArrayField(TEXT("fill"),More)){
     TMap<int32,TSharedPtr<FJsonObject>> ByEntity;
     for(const auto& Row:All)if(Row.IsValid()&&Row->Type==EJson::Object){
      int32 Number=-1;if(Row->AsObject()->TryGetNumberField(TEXT("entity"),Number))ByEntity.Add(Number,Row->AsObject());
     }
     for(const auto& Row:*More)if(Row.IsValid()&&Row->Type==EJson::Object){
      int32 Number=-1;Row->AsObject()->TryGetNumberField(TEXT("entity"),Number);
      if(auto* Slot=ByEntity.Find(Number))for(const auto& Field:Row->AsObject()->Values)(*Slot)->SetField(FString(Field.Key),Field.Value);
     }
    }
    if(Extra->TryGetArrayField(TEXT("slots"),More))All.Append(*More);
   }
   if(auto Late=ReadReady(Base/(Tag+TEXT("Decals")),TEXT("decals.json"),TEXT("RB_L01_DECALS")))
    if(Late->TryGetArrayField(TEXT("slots"),More))All.Append(*More);
  }
  Rows=&All;
  if(Rows->Num()>MaxSlots)return;
  Set.Slots.SetNum(Rows->Num());
  TSet<UStaticMesh*> Models;
  // Models used by several maps were imported once, next to the maps' own folders.
  const bool Shared=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_SHARED_ENTITIES"))!=TEXT("0");
  for(int32 I=0;I<Rows->Num();++I){
   const auto& Row=(*Rows)[I];
   if(!Row.IsValid()||Row->Type!=EJson::Object)continue;
   const TSharedPtr<FJsonObject> Object=Row->AsObject();
   Object->TryGetNumberField(TEXT("entity"),Set.Slots[I].Entity);
   FString SlotName;
   if(&Set==&Maps[0]&&Object->TryGetStringField(TEXT("name"),SlotName)){
    if(SlotName==TEXT("Key"))KeySlot=I;
    if(SlotName==TEXT("door01.door"))DoorSlot[0]=I;
    if(SlotName==TEXT("door04.door"))DoorSlot[1]=I;
    if(SlotName==TEXT("socle_start.combine"))LockSlot[0]=I;
    if(SlotName==TEXT("socle_end.combine"))LockSlot[1]=I;
   }
   FString Path;
   const FString Near=Prefix.LeftChop(9); // "/Game/<Tag>"
   if(!Object->TryGetStringField(TEXT("asset"),Path)||
      !(Path.StartsWith(Prefix)||(Items&&(Path.StartsWith(TEXT("/Game/L00Items/"))||Path.StartsWith(TEXT("/Game/L00Extras/"))))||
        (&Set!=&Maps[0]&&((Shared&&Path.StartsWith(TEXT("/Game/SharedProps/")))||Path.StartsWith(Near+TEXT("Items/"))||Path.StartsWith(Near+TEXT("Decals/"))||Path.StartsWith(TEXT("/Game/L00Extras/"))))))continue;
   UStaticMesh* Asset=LoadObject<UStaticMesh>(nullptr,*Path,nullptr,LOAD_NoWarn|LOAD_NoRedirects);
   if(!Asset)continue;
   const int32 Panes=Set.Kept?0:PortalPanes(Asset);
   if(Panes>0&&Panes==Asset->GetStaticMaterials().Num())continue;
   FSlot& Slot=Set.Slots[I];
   FString ClassName;
   Slot.BrushMover=Object->TryGetStringField(TEXT("cls"),ClassName)&&
    (ClassName.StartsWith(TEXT("func_door"))||ClassName==TEXT("func_rot_button")||ClassName==TEXT("func_button"));
   Slot.Actor=Mesh(Asset,FVector::ZeroVector,FRotator::ZeroRotator,true);
   if(auto* A=Slot.Actor.Get())A->SetActorHiddenInGame(true);else continue;
   if(Panes>0)HidePanes(Slot.Actor->GetStaticMeshComponent());
   Object->TryGetBoolField(TEXT("splinter"),Slot.Splinter);
   bool Far=false;
   if(&Set!=&Maps[0]&&(ClassName==TEXT("infodecal")||(Object->TryGetBoolField(TEXT("far"),Far)&&Far))){
    auto* C=Slot.Actor->GetStaticMeshComponent();
    C->SetCastShadow(false);
    int32 Order=0;if(Object->TryGetNumberField(TEXT("order"),Order))C->SetTranslucentSortPriority(Order);
    double Fade=0.;Object->TryGetNumberField(TEXT("fade"),Fade);Slot.Fade=float(Fade)*2.54f;
    Object->TryGetBoolField(TEXT("sky"),Slot.Sky);
    if(Slot.Sky){C->bAffectDynamicIndirectLighting=false;C->bAffectDistanceFieldLighting=false;C->bVisibleInRayTracing=false;C->MarkRenderStateDirty();}
    if(Slot.Sky||Slot.Fade>0.f)Set.Distant.Add(I);
   }
   FString ModelPath;
   Slot.LongPlank=Object->TryGetStringField(TEXT("model"),ModelPath)&&ModelPath.Contains(TEXT("plank12"));
   // The saddle sword (ornament of npc_horse_rideable): its root bone turns
   // the raw mesh by 90 degrees, as for NPC weapons (Attach in AshenRig.h).
   // Without it the scabbard sticks forward into the rider's view.
   if(ModelPath.EndsWith(TEXT("/sword_horse.mdl")))Slot.Turn=FRotator(0.,-90.,0.).Quaternion();
   FString Group;
   if(Object->TryGetStringField(TEXT("debris"),Group))
    for(int32 K=0;K<KindCount;++K)if(Group==Names[K])Slot.Kind=EKind(K);
   // Skeleton bones are listed as wood; they must not burst into planks.
   FString Model;
   Slot.Bone=Object->TryGetStringField(TEXT("model"),Model)&&Model.Contains(TEXT("cr_skel"));
   Model.ReplaceInline(TEXT("\\"),TEXT("/"));
   while(Model.ReplaceInline(TEXT("//"),TEXT("/"))){}
   Model.RemoveFromStart(TEXT("./"));
   Slot.ModelKey=FName(*Model.ToLower());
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
  if(CampaignGibsOn()){
   FString Json;int32 Version=0;
   if(!FFileHelper::LoadFileToString(Json,*(Base/TEXT("CampaignGibs/catalog.json")))||
      !FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Json),GibCatalog)||
      !GibCatalog.IsValid()||!GibCatalog->TryGetNumberField(TEXT("version"),Version)||Version!=1)GibCatalog.Reset();
  }
  if(!GibCatalog&&!FPaths::FileExists(Base/TEXT("L00Gibs/ready.json")))return;
  constexpr int32 Counts[]={5,5,4,6,6,6,2,2,1,1,6,3,2};
  int32 Copies[]={24,5,8,12,6,6,16,8,42,14,1,4,6};
  auto* Smoke=LoadObject<UMaterialInterface>(nullptr,TEXT("/Game/L00Gibs/Dust.Dust"));
  auto* Puff=LoadObject<UMaterialInterface>(nullptr,TEXT("/Game/L00Break/M_Puff.M_Puff"),nullptr,LOAD_NoWarn);
  LoadParts(Base);
  if(FPlatformMisc::GetEnvironmentVariable(TEXT("RB_BREAK"))!=TEXT("0"))LoadShards(Base);
  // The shell of a barrel stays for good (fadetime 0): one per few barrels.
  if(Exact)Copies[Barrel]=16;
  Better=(Puff||GibCatalog)&&FPlatformMisc::GetEnvironmentVariable(TEXT("RB_BREAK"))!=TEXT("0");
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
 template<class TMesh>
 int32 LoadFamily(uint32 Map,const TSharedPtr<FJsonObject>& Family,FOwn& Own,int32 Copies,TMesh& Mesh,
                  const FString& Folder=FString(),const FJsonObject* Shared=nullptr){
  const TArray<TSharedPtr<FJsonValue>>* Rows=nullptr;
  if(!Family.IsValid()||!Family->TryGetArrayField(TEXT("parts"),Rows))return 0;
  int32 Total=0;
  for(const auto& Row:*Rows){
   const TSharedPtr<FJsonObject> O=Row->AsObject();
   const TArray<TSharedPtr<FJsonValue>>* At=nullptr;
   if(!O.IsValid()||!O->TryGetArrayField(TEXT("at"),At)||At->Num()!=3)continue;
   FString Path,Name,SharedName;
   if(!O->TryGetStringField(TEXT("asset"),Path)){
    if(Folder.IsEmpty()||!O->TryGetStringField(TEXT("mesh"),Name))continue;
    if(Shared&&Shared->TryGetStringField(Name,SharedName))
     Path=FString::Printf(TEXT("/Game/SharedProps/%s.%s"),*SharedName,*SharedName);
    else Path=FString::Printf(TEXT("/Game/%s/Break/StaticMeshes/%s.%s"),*Folder,*Name,*Name);
   }
   if(!Path.StartsWith(TEXT("/Game/")))continue;
   auto* Asset=LoadObject<UStaticMesh>(nullptr,*Path,nullptr,LOAD_NoWarn|LOAD_NoRedirects);
   if(!Asset)continue;
   FOwnPart Part;
   FShard& S=Part.Shard;
   O->TryGetNumberField(TEXT("fade"),S.Fade);O->TryGetNumberField(TEXT("mass"),S.Mass);
   O->TryGetNumberField(TEXT("friction"),S.Friction);O->TryGetNumberField(TEXT("bounce"),S.Bounce);
   O->TryGetNumberField(TEXT("yaw"),Part.Yaw);
   FString KindName;O->TryGetStringField(TEXT("kind"),KindName);Part.Kind=KindName==TEXT("hoop")?1:0;
   O->TryGetBoolField(TEXT("debris"),S.Debris);S.Set=S.At=true;
   if(SharedName.IsEmpty())Part.At=FVector((*At)[0]->AsNumber(),(*At)[1]->AsNumber(),(*At)[2]->AsNumber());
   for(const auto& Slot:Asset->GetStaticMaterials())if(Slot.MaterialInterface){
    TArray<UTexture*> Textures;Slot.MaterialInterface->GetUsedTextures(Textures);
    for(UTexture* Texture:Textures)if(Texture)Texture->SetForceMipLevelsToBeResident(1.e9f);
   }
   for(int32 I=0;I<Copies;++I){
    auto* A=Mesh(Asset,FVector::ZeroVector,FRotator::ZeroRotator,true);if(!A)continue;
    A->SetActorHiddenInGame(true);A->GetStaticMeshComponent()->SetCastShadow(false);
    Part.Pieces.Add(Pieces.Num());++Total;
    FPiece& Piece=Pieces.AddDefaulted_GetRef();Piece.Actor=A;Piece.OwnMap=Map;Piece.Extent=Asset->GetBoundingBox().GetExtent();
    if(Debris.IsOn()){Debris.Piece(A);Debris.Tune(A,S.Friction,S.Bounce,S.Mass);
     if(Part.Kind==1)A->GetStaticMeshComponent()->BodyInstance.AngularDamping=.25f;}
   }
   if(!Part.Pieces.IsEmpty())Own.Parts.Add(MoveTemp(Part));
  }
  return Total;
 }
 // Break kits shared by all maps (FORMAT.md in Runs/rozpad-reszta): only the
 // families whose models stand on this map. Pieces belong to no map: they
 // survive map changes like the shared pools.
 template<class TMesh>
 void LoadKits(uint32 Map,const FString& Base,TMesh& Mesh){
  if(!Better||!UeBreakOn())return;
  static const TCHAR* Folders[]={TEXT("BreakKitsWood"),TEXT("BreakKitsHard")};
  if(!KitsRead){KitsRead=true;for(int32 F=0;F<2;++F)KitRoots[F]=ReadReady(Base/Folders[F],TEXT("break.json"),TEXT("RB_UE_BREAK"));}
  TSet<FName> Wanted;
  for(const FSlot& Slot:Maps[Map].Slots)if(!Slot.ModelKey.IsNone())Wanted.Add(KitKey(Map,Slot));
  for(int32 F=0;F<2;++F){
   const TCHAR* Folder=Folders[F];const auto& Root=KitRoots[F];
   const TSharedPtr<FJsonObject>* Families=nullptr;
   if(!Root||!Root->TryGetObjectField(TEXT("families"),Families))continue;
   const TSharedPtr<FJsonObject>* Shared=nullptr;
   Root->TryGetObjectField(TEXT("shared"),Shared);
   int32 Total=0,Fams=0;
   for(const auto& Pair:(*Families)->Values){
    const auto Family=Pair.Value->AsObject();if(!Family.IsValid())continue;
    if(!Wanted.Contains(FName(*Pair.Key))||Kits.Contains(FName(*Pair.Key)))continue;
    FOwn Own;int32 Copies=2;
    FString Mat;Family->TryGetStringField(TEXT("family"),Mat);
    Own.KitFamily=Mat==TEXT("wood")?1:Mat==TEXT("ceramic")?2:Mat==TEXT("glass")?3:Mat==TEXT("bone")?4:
                  Mat==TEXT("stone")?5:Mat==TEXT("metal")?6:Mat==TEXT("soft")?7:0;
    Own.Material=Own.KitFamily==6?Metal:Own.KitFamily==1||Own.KitFamily==7?Wood:Stone;
    Family->TryGetBoolField(TEXT("hard"),Own.Hard);
    Family->TryGetBoolField(TEXT("generic"),Own.Generic);
    Family->TryGetBoolField(TEXT("directional"),Own.Directional);
    Family->TryGetNumberField(TEXT("count"),Own.Count);Own.Count=FMath::Clamp(Own.Count,1,24);
    Family->TryGetNumberField(TEXT("copies"),Copies);
    Total+=LoadFamily(0,Family,Own,FMath::Clamp(Copies,1,4),Mesh,FString(Folder),Shared?Shared->Get():nullptr);
    if(!Own.Parts.IsEmpty()){
     for(FOwnPart& Part:Own.Parts)for(int32 I:Part.Pieces)Pieces[I].OwnMap=MAX_uint32;
     Kits.Add(FName(*Pair.Key),MoveTemp(Own));++Fams;
    }
   }
   UE_LOG(LogTemp,Display,TEXT("BreakKits map=%s %s families=%d pieces=%d"),MapTag(Map),Folder,Fams,Total);
  }
 }
 // Legacy per-map recipes also list env_shooter pieces.
 template<class TMesh>
 void LoadOwn(uint32 Map,const FString& Base,TMesh&& Mesh){
  const FString Folder=FString(MapTag(Map))+TEXT("Break");
  auto Root=ReadReady(Base/Folder,TEXT("break.json"),TEXT("RB_SHARDS"));
  const TSharedPtr<FJsonObject>* Families=nullptr;
  if(!Map||!Better||!Root||!Root->TryGetObjectField(TEXT("families"),Families))return;
  const TSharedPtr<FJsonObject>* Shared=nullptr;
  Root->TryGetObjectField(TEXT("shared"),Shared);
  int32 Total=0;
  for(const auto& Pair:(*Families)->Values){
   const auto Family=Pair.Value->AsObject();if(!Family.IsValid())continue;
   if(const auto* Drawn=Maps[Map].Campaign.Find(FName(*Pair.Key));Drawn&&!Drawn->Parts.IsEmpty())continue;
   FOwn Own;int32 Copies=1;
   Family->TryGetBoolField(TEXT("hard"),Own.Hard);Family->TryGetNumberField(TEXT("copies"),Copies);
   Total+=LoadFamily(Map,Family,Own,FMath::Clamp(Copies,1,4),Mesh,Folder,Shared?Shared->Get():nullptr);
   if(!Own.Parts.IsEmpty())Maps[Map].Own.Add(FName(*Pair.Key),MoveTemp(Own));
  }
  UE_LOG(LogTemp,Display,TEXT("Break map=%s families=%d pieces=%d"),MapTag(Map),Maps[Map].Own.Num(),Total);
 }
 template<class TMesh>
 void LoadCampaign(uint32 Map,TMesh&& Mesh){
  const TSharedPtr<FJsonObject> *Tags=nullptr,*Mapping=nullptr,*Models=nullptr;
  if(!Better||!GibCatalog||FPlatformMisc::GetEnvironmentVariable(TEXT("RB_SHARDS"))==TEXT("0")||
     !GibCatalog->TryGetObjectField(TEXT("maps"),Tags)||!(*Tags)->TryGetObjectField(MapTag(Map),Mapping)||
     !GibCatalog->TryGetObjectField(TEXT("models"),Models))return;
  struct FWanted {TSharedPtr<FJsonObject> Family;int32 Copies=0;};
  FMapSet& Set=Maps[Map];TMap<FName,FWanted> Wanted;
  for(FSlot& Slot:Set.Slots){
   FString Key;
   const TSharedPtr<FJsonObject>* Family=nullptr;
   if(!Slot.Actor.IsValid()||Slot.Entity==INDEX_NONE||
      !(*Mapping)->TryGetStringField(FString::FromInt(Slot.Entity),Key)||
      !(*Models)->TryGetObjectField(Key,Family))continue;
   const FString Model=Slot.ModelKey.ToString();
   if(Slot.ModelKey.IsNone()||(!Key.Equals(Model,ESearchCase::IgnoreCase)&&!Key.EndsWith(TEXT("/")+Model)))continue;
   FString Pool;
   (*Family)->TryGetStringField(TEXT("pool"),Pool);
   Slot.Splinter=true;Slot.CampaignKey=FName(Pool.IsEmpty()?*Key:*Pool);
   FWanted& Found=Wanted.FindOrAdd(Slot.CampaignKey);
   Found.Family=*Family;++Found.Copies;
  }
  int32 Total=0;
  for(const auto& Pair:Wanted){
   const auto& Family=Pair.Value.Family;
   FOwn Own;FString Material;
   Family->TryGetBoolField(TEXT("generic"),Own.Generic);
   Family->TryGetNumberField(TEXT("count"),Own.Count);Own.Count=FMath::Clamp(Own.Count,1,16);
   Family->TryGetStringField(TEXT("material"),Material);
   Own.Material=Material==TEXT("Metal")?Metal:Material==TEXT("Wood")?Wood:Stone;
   Total+=LoadFamily(Map,Family,Own,FMath::Min(Pair.Value.Copies,2),Mesh);
   Set.Campaign.Add(Pair.Key,MoveTemp(Own));
  }
  UE_LOG(LogTemp,Display,TEXT("Reborn Debris catalog map=%s families=%d pool=%d"),MapTag(Map),Wanted.Num(),Total);
 }
 // Missing cache or assets leave the game as before.
 template<class TMesh>
 void LoadL00(const FString& Base,TMesh&& Mesh){
  LoadMap(Maps[0],Base,TEXT("L00Entities"),Mesh);
  LoadGibs(Base,Mesh);
  LoadKits(0,Base,Mesh);
  LoadCampaign(0,Mesh);
 }
 template<class TMesh>
 void LoadChapter(uint32 Map,const FString& Base,TMesh&& Mesh){
  if(Map>=uint32(MapCount)||Maps[Map].SlotTotal>0)return;
  Maps[Map].Kept=Map<=3;   // L00-L02_B1 stay as accepted, panes included
  LoadMap(Maps[Map],Base,*(FString(MapTag(Map))+TEXT("Entities")),Mesh);
  LoadGibs(Base,Mesh);
  LoadKits(Map,Base,Mesh);
  LoadCampaign(Map,Mesh);
  LoadOwn(Map,Base,Mesh);
 }
 // Pieces shared by all maps: they stay when a map goes.
 bool Shares(const AActor* A) const{
  for(const FPiece& P:Pieces)if(P.OwnMap==MAX_uint32&&P.Actor.Get()==A)return true;
  return false;
 }
 // Map-owned overflow pieces may lie after the pools of a resident map.
 void Unload(uint32 Map){
  if(!Map||Map>=uint32(MapCount))return;
  if(ActiveMap==Map)Reset();
  Maps[Map]=FMapSet();
  TArray<int32> Remap;
  Remap.SetNumUninitialized(Pieces.Num());
  int32 Kept=0;
  for(int32 I=0;I<Pieces.Num();++I){
   if(Pieces[I].OwnMap==Map){
    if(Pieces[I].Life>0.f)--LivePieces;
    if(auto* A=Pieces[I].Actor.Get();A&&!A->IsActorBeingDestroyed())A->Destroy();
    continue;
   }
   Remap[I]=Kept;
   if(Kept!=I)Pieces[Kept]=MoveTemp(Pieces[I]);
   ++Kept;
  }
  Pieces.SetNum(Kept,EAllowShrinking::No);
  for(FMapSet& Set:Maps)for(auto* MapParts:{&Set.Own,&Set.Campaign})
   for(auto& Pair:*MapParts)for(FOwnPart& Part:Pair.Value.Parts)
    for(int32& I:Part.Pieces)I=Remap[I];
  for(auto& Pair:Kits)for(FOwnPart& Part:Pair.Value.Parts)for(int32& I:Part.Pieces)I=Remap[I];
  for(FPool& Pool:Pools)for(int32& I:Pool.Extra)I=Remap[I];
  Debris.Unload(Map);
 }
 template<class TMesh>
 void Load(const FString& Base,TMesh&& Mesh){
  LoadMap(Maps[0],Base,TEXT("L00Entities"),Mesh);
  LoadMap(Maps[1],Base,TEXT("L01Entities"),Mesh);
  LoadGibs(Base,Mesh);
  LoadKits(0,Base,Mesh);LoadKits(1,Base,Mesh);
  LoadCampaign(0,Mesh);
  LoadCampaign(1,Mesh);
 }

 // Incremental per-map solids setup (RB_DEFER_INIT / RB_DEFER_L01).
 void BeginSolidsMap(UWorld* W,uint32 Map,const TArray<AStaticMeshActor*>& SceneActors,bool IncludeProps){
  TSet<AStaticMeshActor*> Own;
  for(const FPiece& P:Pieces)if(auto* A=P.Actor.Get())Own.Add(A);
  Debris.BeginSolids(W,Map,SceneActors,Own,IncludeProps);
 }
 bool StepSolids(double BudgetMs,FString* OutSummary=nullptr){return Debris.StepSolids(BudgetMs,OutSummary);}
 void ActivateSolids(uint32 Map){Debris.Activate(Map);}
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
  if(Better){
   const EKind Kind=Material==TEXT("Plank")?Plank:Wood;
   Shatter(Box.GetCenter(),Box.GetSize(),Kind,FVector::ZeroVector,A->GetActorLocation(),A->GetActorQuat(),
           Exact&&Kind==Plank,false,nullptr,CampaignGibsOn(),CampaignGibsOn()?A:nullptr);
  }else Burst(Box.GetCenter(),Box.GetSize(),Material,FVector::ZeroVector);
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
 // One piece of an env_shooter (AshenBursts.h): its own model when imported.
 // Length in cm, Life in seconds.
 void Throw(const FVector& At,const FVector& Velocity,const FQuat& Turn,FName Material,float Length,float Life,FName Model){
  if(!Better)return;
  FVector Eye=At;FRotator View=FRotator::ZeroRotator;
  Viewer(Eye,View);
  FOwn* Own=Maps[ActiveMap].Own.Find(Model);
  FPiece* P=Own?TakeOwn(Own->Parts[0],Eye,View.Vector()):TakePart(Material==TEXT("Stone")?Stone:Wood,-1,Eye,View.Vector());
  if(!P)return;
  BurstAt=At;
  Launch(*P,At,Turn,Velocity,200.f,Own?1.f:Length/FMath::Max(1.f,float(P->Extent.GetMax()*2)),FeetZ);
  P->Fade=Life;P->NoKick=true;
 }
 // Where a visible slot is drawn now.
 bool Shown(uint32 Map,int32 Slot,FVector& At) const{
  if(Map!=ActiveMap||Map>=MapCount||!Maps[Map].Slots.IsValidIndex(Slot))return false;
  const FSlot& S=Maps[Map].Slots[Slot];
  if(!S.Visible||!S.HasPose)return false;
  At=S.ShownPos;return true;
 }
 // Slots of the 3D skybox are placed where they seem to be.
 bool InSky(uint32 Map,int32 Slot) const{
  return Map<MapCount&&Maps[Map].Slots.IsValidIndex(Slot)&&Maps[Map].Slots[Slot].Sky;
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
    if(FDebris::Between(A->GetWorld(),At+FVector(0,0,12.),At-FVector(0,0,900.),Hit,N))Gap=FMath::Min(Gap,At.Z-Hit.Z);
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
  for(FMapSet& Set:Maps)for(FSlot& Slot:Set.Slots){Slot.PropUntil=0.;Slot.HasPose=Slot.Visible=Slot.Gone=false;SetHidden(Slot,true);}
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
   const double Now=FPlatformTime::Seconds();
   // An older AR04 frame can arrive after the direct hand pose. Still
   // consume a removal immediately, once, at the last confirmed transform.
   if(Slot.PropUntil>Now&&Slot.PropId==(S.State>>2)&&(S.State&3u)==1u)continue;
   Slot.PropId=S.State>>2;Slot.PropUntil=0.;
   const FVector Previous=Slot.TargetPos;
   Slot.TargetPos=Game(S.V[0],S.V[1],S.V[2]);
   Slot.TargetRot=FRotator(-S.V[3],-S.V[4],S.V[5]).Quaternion()*Slot.Turn;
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
 TFunction<bool(uint32,const FVector&,double&)> WaterAt; // water level by map (AshenWater.h, set by Ashen02.cpp)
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
  FVector From=FVector::ZeroVector;
  if(Map<MapCount&&Scene)for(int32 I:Maps[Map].Distant)if(auto* A=Maps[Map].Slots[I].Actor.Get()){
   FRotator Way;if(auto* PC=A->GetWorld()->GetFirstPlayerController())PC->GetPlayerViewPoint(From,Way);
   break;
  }
  if(Map<MapCount)for(FSlot& Slot:Maps[Map].Slots){
   auto* A=Slot.Actor.Get();
   if(!A)continue;
   if(Map!=ActiveMap){SetHidden(Slot,true);continue;}
   const bool Show=!(Slot.Fade>0.f&&FVector::DistSquared(From,Slot.TargetPos)>FMath::Square(double(Slot.Fade)))&&Scene&&Slot.Visible&&Slot.HasPose&&!(Slot.RigModel&&RigDraws&&RigDraws(Slot.RigModel));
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
    if(Slot.Sky){
     A->SetActorScale3D(FVector(SkyPush*SkyScale));
     Slide(A,From+(Slot.ShownPos-From)*SkyPush,Slot.ShownRot);
    }else if(!A->GetActorLocation().Equals(Slot.ShownPos,.05f)||!A->GetActorQuat().Equals(Slot.ShownRot,1.e-4f))
     Slide(A,Slot.ShownPos,Slot.ShownRot);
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
   if(Awake)UE_LOG(LogTemp,Display,TEXT("Debris live=%d awake=%d tick_ms=%.3f max=%.3f burst_ms=%.2f wake_k=%d"),Live,Awake,Cost.Tick/Cost.Frames,Cost.TickMax,1000.*Cost.Burst,Debris.WakeCount());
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
   Note(FString::Printf(TEXT("%sEntities models=%d shown=%d hidden=%d"),MapTag(ActiveMap),
     Maps[ActiveMap].ModelTotal,ShownCount,HiddenCount));
  }
 }
};

} // namespace Ashen
