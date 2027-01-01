#pragma once

#include "CoreMinimal.h"
#include "AshenRigMesh.h"
#include "Components/DecalComponent.h"
#include "Components/InstancedStaticMeshComponent.h"
#include "Engine/StaticMeshActor.h"
#include "EngineUtils.h"
#include "Materials/MaterialInstanceDynamic.h"
#include "ProceduralMeshComponent.h"
#include "UObject/StrongObjectPtr.h"
#include "UObject/UObjectIterator.h"
#include "CollisionQueryParams.h"
#include "Engine/StaticMesh.h"
#include "Engine/World.h"
#include "GameFramework/Actor.h"
#include "Materials/MaterialInterface.h"
#include "Misc/App.h"
#include "Misc/FileHelper.h"
#include "Serialization/JsonSerializer.h"
#include "AshenSmoke.h"
#include "AshenTracks.h"

namespace Ashen {

// Combat effects exported by Tools/l00_blood.py (Private/L00Blood). Pure
// visuals: Source decides what was hit, this only draws it.
//   Hit(Pos,Dir,Force)           blood at a confirmed enemy hit (FX01 kind 1/2
//                                with bit2): spray along the blow, droplets that
//                                stain the floor where they land, floor and wall
//                                splats.
//   Block(Pos,Dir)               sparks + flash at the block.
//   Impact(Pos,Normal,Surface)   sparks (blade on stone/metal), dust (kick),
//                                splinter dust (wood).
// One InstancedStaticMeshComponent of engine planes per texture; fixed pools
// are reused round-robin (stains: the oldest is overwritten at the limit) so
// Tick and the spawners never allocate (the blade copy is built once per sword).
// Blood itself (when Tools/l00_blood.sh has imported /Game/L00Blood/Decals):
// lit deferred decals on static surfaces only, opaque lit 3D drops that fly and
// stain what they hit, a short thrown sheet, a growing pool under the body,
// bone chips for the undead and a blood film on the drawn sword.
// RB_BLOOD=0 keeps the earlier sprite presentation. Per-instance custom data: 0 = alpha,
// 1..3 = tint. Units are UE cm, Dir/Normal are UE-space unit vectors.
enum class EBloodSurface:uint8{Stone,Metal,Wood,Dirt};

class FBlood {
 // UE 5.9 tracks instance transform/custom-data changes itself. Visibility,
 // materials and pool setup keep their normal full render-state updates.
 bool InstanceUpdates=false;
 enum EPool:int32{PBlot,PDrop,PMist,PStreak,PStain,PSpark,PFlash,PDust,PoolCount};
 enum class EShape:uint8{Billboard,Streak,Surface};
 struct FPoolDef{const TCHAR* Key;int32 Capacity;};
 static constexpr FPoolDef Defs[PoolCount]={
  {TEXT("blood_blot"),160},{TEXT("blood_drop"),64},{TEXT("blood_mist"),24},{TEXT("blood_streak"),40},
  {TEXT("blood_stain"),40},{TEXT("spark"),128},{TEXT("spark_flash"),12},{TEXT("dust"),112}};
 struct FPool {
  TWeakObjectPtr<UInstancedStaticMeshComponent> Comp;
  int32 Capacity=0,Next=0,First=0;
 };
 struct FParticle {
  bool Alive=false,Land=false,Dirty=false;
  EShape Shape=EShape::Billboard;
  FVector Pos=FVector::ZeroVector,Vel=FVector::ZeroVector,Normal=FVector::UpVector;
  float Age=0.f,Life=1.f,Size0=10.f,Size1=10.f,Aspect=1.f,Roll=0.f,RollSpeed=0.f;
  float Gravity=0.f,Drag=0.f,Alpha=1.f,FloorZ=-1e9f,GrowSec=0.f,FadeFrom=.6f;
 };
 TArray<FPool> Pools;
 TArray<FParticle> Particles;
 TWeakObjectPtr<UWorld> World;
 FRandomStream Rand{20261231};
 bool Loaded=false,MasterVisible=false;
 int32 AliveNow=0;

 // Spark / blood texture axes on the engine Plane: the streak texture's long
 // axis is its V direction, which lies on the plane's local X axis.
 static constexpr float StreakRollDeg=90.f;
 static constexpr float TorsoToFeetCm=42.f*2.54f; // FX01 hit point is torso, 42 Source units above the feet

 float R(float A,float B){return Rand.FRandRange(A,B);}
 FVector Perp(const FVector& N){
  FVector P=FVector::CrossProduct(N,FMath::Abs(N.Z)<.9f?FVector::UpVector:FVector::ForwardVector);
  P.Normalize();return P;
 }
 // Random unit vector inside a cone around Axis (half angle in degrees).
 FVector Cone(const FVector& Axis,float HalfDeg){
  const FVector P1=Perp(Axis),P2=FVector::CrossProduct(Axis,P1);
  const float Th=FMath::DegreesToRadians(HalfDeg)*FMath::Sqrt(Rand.FRand());
  const float Ph=R(0.f,2.f*PI);
  return (Axis*FMath::Cos(Th)+(P1*FMath::Cos(Ph)+P2*FMath::Sin(Ph))*FMath::Sin(Th)).GetSafeNormal();
 }
 FParticle* Take(int32 Pool,const FLinearColor& Tint){
  if(!Loaded||!MasterVisible||Pool<0||Pool>=Pools.Num())return nullptr;
  FPool& P=Pools[Pool];
  auto* C=P.Comp.Get();
  if(!C||P.Capacity<=0)return nullptr;
  const int32 Slot=P.Next;P.Next=(P.Next+1)%P.Capacity;
  FParticle& Q=Particles[P.First+Slot];
  if(!Q.Alive)++AliveNow;
  Q=FParticle();Q.Alive=true;Q.Dirty=true;
  C->SetCustomDataValue(Slot,1,Tint.R,false);
  C->SetCustomDataValue(Slot,2,Tint.G,false);
  C->SetCustomDataValue(Slot,3,Tint.B,false);
  return &Q;
 }
 bool Trace(const FVector& A,const FVector& B,FVector& OutPoint,FVector& OutNormal) const{
  UWorld* W=World.Get();
  if(!W)return false;
  FHitResult H;
  FCollisionQueryParams Params(SCENE_QUERY_STAT(AshenBlood),true);
  for(int32 Skip=0;Skip<3;++Skip){
   if(!W->LineTraceSingleByChannel(H,A,B,ECC_Visibility,Params)||!H.bBlockingHit)return false;
   const UPrimitiveComponent* C=H.GetComponent();
   if(C&&C->Mobility!=EComponentMobility::Movable&&!(H.GetActor()&&H.GetActor()->IsHidden()))break;
   if(!C||Skip==2)return false;
   Params.AddIgnoredComponent(C);
  }
  OutPoint=H.ImpactPoint;OutNormal=H.ImpactNormal.GetSafeNormal();
  if(FVector::DotProduct(OutNormal,B-A)>0.f)OutNormal=-OutNormal;
  return true;
 }
 // Nearest surface along a ray, props included (On is set for a movable one).
 bool Surface(const FVector& A,const FVector& B,FVector& OutPoint,FVector& OutNormal,UStaticMeshComponent*& On) const{
  On=nullptr;
  const bool Still=Trace(A,B,OutPoint,OutNormal);
  FVector P,N;UStaticMeshComponent* Prop=nullptr;
  if(Movers.Num()&&TraceMover(A,Still?OutPoint:B,P,N,Prop)){OutPoint=P;OutNormal=N;On=Prop;return true;}
  return Still;
 }
 // Floor under a point: scene trace when the level has query collision,
 // otherwise the plane the FX01 torso height implies.
 float FloorUnder(const FVector& P,float Fallback){
  FVector Hit,N;
  if(Trace(P,P-FVector(0.f,0.f,260.f),Hit,N)&&N.Z>.6f)return Hit.Z;
  return Fallback;
 }
 void Stain(int32 Pool,const FVector& P,const FVector& N,float Size,float Life,float Alpha,float Aspect,const FLinearColor& Tint,float Roll=-1.f){
  if(FParticle* Q=Take(Pool,Tint)){
   Q->Shape=EShape::Surface;Q->Pos=P+N*(.35f+R(0.f,.25f));Q->Normal=N;
   Q->Size0=Size*.45f;Q->Size1=Size;Q->Aspect=Aspect;Q->Life=Life;Q->Alpha=Alpha;
   Q->GrowSec=.45f;Q->FadeFrom=.7f;Q->Roll=Roll<0.f?R(0.f,360.f):Roll;
  }
 }
 void Spark(const FVector& P,const FVector& Dir,float Speed,float Len,const FLinearColor& Tint){
  if(FParticle* Q=Take(PSpark,Tint)){
   Q->Shape=EShape::Streak;Q->Pos=P;Q->Vel=Dir*Speed;Q->Gravity=620.f;Q->Drag=1.1f;
   Q->Size0=Len*.5f;Q->Size1=Len*.18f;Q->Aspect=.28f;Q->Life=R(.22f,.55f);Q->Alpha=1.f;Q->FadeFrom=.35f;
  }
 }
 void Flash(const FVector& P,float Size,const FLinearColor& Tint){
  if(FParticle* Q=Take(PFlash,Tint)){
   Q->Shape=EShape::Billboard;Q->Pos=P;Q->Size0=Size*.6f;Q->Size1=Size;Q->Life=.1f;Q->Alpha=1.f;
   Q->FadeFrom=.2f;Q->Roll=R(0.f,90.f);
  }
 }
 void Dust(const FVector& P,const FVector& Vel,float S0,float S1,float Life,float Alpha,const FLinearColor& Tint){
  if(FSmoke::Impact(P,Vel,S0,S1,Life,Alpha,Tint))return;
  if(FParticle* Q=Take(PDust,Tint*.35f)){ // unlit material in dark rooms
   Q->Shape=EShape::Billboard;Q->Pos=P;Q->Vel=Vel;Q->Drag=1.6f;Q->Gravity=-18.f;
   Q->Size0=S0;Q->Size1=S1;Q->Life=Life;Q->Alpha=Alpha*.45f;Q->FadeFrom=.3f;
   Q->Roll=R(0.f,360.f);Q->RollSpeed=R(-25.f,25.f);
  }
 }
 void Kill(FParticle& Q,UInstancedStaticMeshComponent* C,int32 Slot){
  Q.Alive=false;--AliveNow;
  C->UpdateInstanceTransform(Slot,FTransform(FQuat::Identity,FVector::ZeroVector,FVector::ZeroVector),false,false);
  C->SetCustomDataValue(Slot,0,0.f,false);
 }

 // ---- decal blood -----------------------------------------------------------
 static constexpr int32 DecalCap=144,PoolDecalCap=160,DropCap=400,ChipCap=40,SheetCap=32;
 enum ECell:int32{CSplat0,CSplat1,CSpray0,CSpray1,CDots,CDrip,CPool0,CPool1};
 struct FStain {
  TWeakObjectPtr<UDecalComponent> Comp;TWeakObjectPtr<UMaterialInstanceDynamic> Mid;
  bool Alive=false,Stuck=false,Pool=false;
  TWeakObjectPtr<UStaticMeshComponent> On; // movable prop the stain rides on
  float Age=0.f,Delay=0.f,Grow=0.f,Life=1.f,Alpha=1.f,NextWrite=0.f,HalfU=1.f,HalfV=1.f,Start=.6f;
 };
 struct FDrop {bool Alive=false,Dark=false;FVector Pos,Vel;float Size=1.f,Age=0.f,Floor=-1e9f;};
 struct FChip {bool Alive=false,Rest=false;FVector Pos,Vel,Scale;FRotator Rot,Spin;float Age=0.f,Floor=-1e9f;};
 struct FSheet {bool Alive=false;FVector Pos,Vel;float Age=0.f,Life=.4f,S0=10.f,S1=40.f,Alpha=1.f,Dark=1.f;int32 Cell=CSpray0;bool Flip=false;};
 struct FSpurt {float Until=0.f,Next=0.f;FVector Pos,Dir;float Floor=0.f;bool Dark=false;};
 struct FPending {float At=0.f;FVector Pos;float Floor=0.f;bool Dark=false,Alive=false;};
 struct FGore {
  uint32 Key=0;bool Alive=false,Dark=false,Moved=false,Landed=false,Pooled=false,HasPart=false;
  float Start=0.f,Next=0.f,NextSheet=0.f,Floor=0.f,Seen=0.f;
  FVector Part=FVector::ZeroVector;
 };
 FGore Gores[4];int32 GoreNext=0;bool Gore=true;
 // RB_BLOOD_LOOK=0: the brighter red and the two-circle pools of before.
 bool Muted=true;
 static constexpr float GoreSeconds=2.8f;
 TArray<FStain> Stains,Pools2;
 TArray<TWeakObjectPtr<UStaticMeshComponent>> Movers;
 // Charred bodies keep receiving their soot decal.
 TArray<TWeakObjectPtr<UPrimitiveComponent>> Scorched;
 // Battle limits: recent hits and pools (place and time), and a token bucket.
 struct FMark {FVector At;float Time;bool Death;};
 TArray<FMark> HitMarks,PoolMarks;
 float Tokens=10.f,TokensAt=0.f,ReceiversAt=-10.f;
 static constexpr float HitRangeCm=4000.f;
 TWeakObjectPtr<USceneComponent> DecalRoot;
 float WarmLeft=1.5f;bool Warmed=false;
 mutable int32 MoverBudget=40000; // triangle tests left this frame
 int32 StainNext=0,PoolNext=0,SortNext=0;
 TArray<FDrop> Drops;int32 DropNext=0;
 TArray<FChip> Chips;int32 ChipNext=0;
 TArray<FSheet> Sheets;int32 SheetNext=0;
 FSpurt Spurts[6];int32 SpurtNext=0;
 FPending Pending[8];int32 PendingNext=0;
 TWeakObjectPtr<UInstancedStaticMeshComponent> DropComp,ChipComp,SheetComp;
 TArray<TWeakObjectPtr<AStaticMeshActor>> Solid;int32 SolidNext=0;bool SolidListed=false;double SolidWorst=0.;
 bool Decals=false;
 float Clock=0.f,NextReceivers=0.f;
 FVector CamAt=FVector::ZeroVector;
 // Blade film.
 TStrongObjectPtr<UMaterialInterface> BladeBase;
 TWeakObjectPtr<UMaterialInstanceDynamic> BladeMid;
 TWeakObjectPtr<UMeshComponent> Blade;
 TWeakObjectPtr<UProceduralMeshComponent> Film;
 float BladeBlood=0.f;
 bool FilmOn=true;
 int32 ActiveDrops=0,ActiveChips=0,ActiveSheets=0,ActiveStains=0,ActivePools=0;

 bool Busy() const{
  for(const FGore& G:Gores)if(G.Alive)return true;
  for(const FSpurt& S:Spurts)if(S.Until>Clock)return true;
  for(const FPending& P:Pending)if(P.Alive)return true;
  return false;
 }
 // The level is loaded without collision; blood needs it only to find surfaces.
 void MakeSolid(int32 Count){
  UWorld* W=World.Get();
  if(!W)return;
  const double Begin=FPlatformTime::Seconds();
  if(!SolidListed){
   SolidListed=true;
   for(TActorIterator<AStaticMeshActor> It(W);It;++It){
    auto* C=It->GetStaticMeshComponent();
    if(C&&C->Mobility==EComponentMobility::Static&&!It->IsHidden()&&C->GetStaticMesh())Solid.Add(*It);
   }
  }
  for(;Count>0&&SolidNext<Solid.Num();--Count,++SolidNext){
   AStaticMeshActor* A=Solid[SolidNext].Get();
   if(!A)continue;
   auto* C=A->GetStaticMeshComponent();
   // Channels 16 and 17 belong to FDebris, which only toggles the switch later: its
   // responses stay, also on a prop that is switched off at the moment.
   const ECollisionChannel Type=C->GetCollisionObjectType();
   if(Type!=ECC_GameTraceChannel16&&Type!=ECC_GameTraceChannel17)C->SetCollisionResponseToAllChannels(ECR_Ignore);
   if(C->GetCollisionEnabled()==ECollisionEnabled::NoCollision)C->SetCollisionEnabled(ECollisionEnabled::QueryOnly);
   C->SetCollisionResponseToChannel(ECC_Visibility,ECR_Block);
   A->SetActorEnableCollision(true);
   if(SolidNext+1==Solid.Num())UE_LOG(LogTemp,Display,TEXT("Reborn blood surfaces=%d worst_batch_ms=%.1f"),Solid.Num(),SolidWorst);
  }
  SolidWorst=FMath::Max(SolidWorst,1000.*(FPlatformTime::Seconds()-Begin));
 }
 // Each map has its own surfaces, and maps overlap in space: the ones of the
 // map left behind stop answering the traces before the new ones are listed.
 uint32 SolidMap=MAX_uint32;
 void ListMap(uint32 Map){
  if(Map==SolidMap)return;
  SolidMap=Map;
  for(int32 I=0;I<SolidNext;++I)if(AStaticMeshActor* A=Solid[I].Get())
   A->GetStaticMeshComponent()->SetCollisionResponseToChannel(ECC_Visibility,ECR_Ignore);
  Solid.Reset();SolidNext=0;SolidListed=false;NextReceivers=0.f;
 }
 // Decals must not slide over anything that moves (bodies, hands, doors, props).
 void GuardReceivers(){
  UWorld* W=World.Get();
  if(!W)return;
  TSet<const UPrimitiveComponent*> Stained;
  for(const TArray<FStain>* List:{&Stains,&Pools2})for(const FStain& S:*List)if(S.Alive&&S.Stuck)Stained.Add(S.On.Get());
  for(const auto& Body:Scorched)if(Body.IsValid())Stained.Add(Body.Get());
  ReceiversAt=Clock;
  for(TObjectIterator<UPrimitiveComponent> It;It;++It)
   if(It->bReceivesDecals&&It->Mobility==EComponentMobility::Movable&&It->GetWorld()==W&&!Stained.Contains(*It))It->SetReceivesDecals(false);
  // Props drops can land on: barrels, crates, lids, doors.
  Movers.Reset();
  for(TActorIterator<AStaticMeshActor> It(W);It;++It){
   auto* C=It->GetStaticMeshComponent();
   if(It->IsHidden()||!C||!C->IsVisible()||!C->GetStaticMesh()||C->Mobility!=EComponentMobility::Movable)continue;
   const FBoxSphereBounds& Box=C->Bounds;
   // Small debris is not worth a test; the near ones are the player's own.
   if(Box.SphereRadius<18.f||Box.SphereRadius>340.f||FVector::DistSquared(Box.Origin,CamAt)<FMath::Square(70.))continue;
   Movers.Add(C);
  }
  NextReceivers=Clock+2.f;
 }
 // Movable props carry no query collision, so test their visible triangles.
 bool TraceMover(const FVector& A,const FVector& B,FVector& OutPoint,FVector& OutNormal,UStaticMeshComponent*& On) const{
  double Best=1.e30;
  for(const auto& Weak:Movers){
   UStaticMeshComponent* C=Weak.Get();
   if(!C||!C->IsVisible()||C->GetOwner()->IsHidden())continue;
   // The box is far tighter than the sphere around long planks and lids.
   if(!FMath::LineBoxIntersection(C->Bounds.GetBox(),A,B,B-A))continue;
   const UStaticMesh* Mesh=C->GetStaticMesh();
   const auto* Data=Mesh?Mesh->GetRenderData():nullptr;
   if(!Data||!Data->LODResources.Num())continue;
   const auto& L=Data->LODResources[0];
   const auto& P=L.VertexBuffers.PositionVertexBuffer;
   if(!P.GetVertexData()||!L.IndexBuffer.GetAllowCPUAccess())continue;
   const auto Indices=L.IndexBuffer.GetArrayView();
   // Barrels, crates and boards are small meshes; anything heavier is skipped.
   if(Indices.Num()>9000||Indices.Num()/3>MoverBudget)continue;
   MoverBudget-=Indices.Num()/3;
   const FTransform& X=C->GetComponentTransform();
   const FVector Start=X.InverseTransformPosition(A),End=X.InverseTransformPosition(B);
   for(int32 I=0;I+2<Indices.Num();I+=3){
    const FVector U(P.VertexPosition(Indices[I])),V(P.VertexPosition(Indices[I+1])),T(P.VertexPosition(Indices[I+2]));
    FVector Hit,Normal;
    if(!FMath::SegmentTriangleIntersection(Start,End,U,V,T,Hit,Normal))continue;
    const FVector At=X.TransformPosition(Hit);
    const double D=FVector::DistSquared(A,At);
    if(D>=Best)continue;
    Best=D;OutPoint=At;OutNormal=X.TransformVectorNoScale(Normal).GetSafeNormal();On=C;
    if(FVector::DotProduct(OutNormal,B-A)>0.f)OutNormal=-OutNormal;
   }
  }
  return Best<1.e30;
 }
 // Closest skinned character body to a point. The rig draws them with its own
 // mesh component, or with procedural meshes (RB_RIG_FAST_MESH=0).
 // RB_BLOOD_BIG=0: only man-sized bodies (radius <= 220 cm) are found.
 static bool BigBodies(){
  static const bool On=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_BLOOD_BIG"))!=TEXT("0");
  return On;
 }
 UMeshComponent* FindBody(const FVector& P,float Reach) const{
  UMeshComponent* Best=nullptr;
  double BestD=double(Reach)*Reach;
  const float MaxRadius=BigBodies()?650.f:220.f;
  const auto Look=[&](UMeshComponent* C){
   if(C->GetWorld()!=World.Get()||!C->IsVisible()||!C->CastShadow)return;
   const FBoxSphereBounds& B=C->Bounds;
   if(B.SphereRadius<40.f||B.SphereRadius>MaxRadius)return;
   if(FVector::DistSquared2D(B.Origin,CamAt)<FMath::Square(45.))return; // the player's own body
   const double D=FVector::DistSquared(B.Origin,P);
   if(D<BestD){BestD=D;Best=C;}
  };
  for(TObjectIterator<UAshenRigMeshComponent> It;It;++It)Look(*It);
  for(TObjectIterator<UProceduralMeshComponent> It;It;++It)Look(*It);
  return Best;
 }
 static bool IsUndead(const UMeshComponent* C){
  if(!C)return false;
  for(int32 I=0;I<C->GetNumMaterials();++I)if(const UMaterialInterface* M=C->GetMaterial(I)){
   const FString N=M->GetName();
   if(N.Contains(TEXT("zombie"))||N.Contains(TEXT("undead")))return true;
  }
  return false;
 }
 // One decal lying on a surface. U is the in-plane direction of the texture's +U.
 void Lay(const FVector& P,const FVector& N,FVector U,float SizeU,float SizeV,int32 Cell,float Life,
          float Delay,float Grow,bool Dark,bool Pool=false,float Alpha=.97f,UStaticMeshComponent* On=nullptr){
  TArray<FStain>& List=Pool?Pools2:Stains;
  if(!List.Num())return;
  // What lies on soft ground also soaks in, and stays when the decal is gone.
  if(!On&&Alpha>.3f&&(Cell==CSplat0||Cell==CSplat1||Cell==CPool0||Cell==CPool1))FTracks::Get().Blood(P,N,(SizeU+SizeV)*(Pool?.42f:.3f));
  int32& Next=Pool?PoolNext:StainNext;
  FStain& S=List[Next];Next=(Next+1)%List.Num();
  auto* C=S.Comp.Get();auto* M=S.Mid.Get();
  if(!C||!M)return;
  U-=N*FVector::DotProduct(U,N);
  if(!U.Normalize())U=Perp(N);
  if(!S.Alive){++(Pool?ActivePools:ActiveStains);}
  S.Alive=true;S.Age=0.f;S.Delay=Delay;S.Grow=Grow;S.Life=Life;S.Alpha=Alpha;S.NextWrite=0.f;
  S.HalfU=SizeU*.5f;S.HalfV=SizeV*.5f;S.Start=Pool?.18f:.7f;
  if(Muted&&!Pool)S.Alpha*=.9f; // the joints of the floor show through
  M->SetScalarParameterValue(TEXT("CellU"),(Cell%4)*.25f);
  M->SetScalarParameterValue(TEXT("CellV"),(Cell/4)*.5f);
  M->SetScalarParameterValue(TEXT("Alpha"),0.f);
  M->SetScalarParameterValue(TEXT("Age"),0.f);
  M->SetScalarParameterValue(TEXT("Wet"),Muted?(Pool?.13f:.19f):Pool?.34f:.4f);
  // A pool stays redder than spatter so it reads on bones and dirt.
  // The material's albedo is (.22,.004,.002) at the rim and (.07,.001,.0008)
  // where thick: these give a brown dark red, about .08 in R (more reads as red paint on lit floors), lit by the scene only.
  if(Muted)M->SetVectorParameterValue(TEXT("Tint"),Dark?(Pool?FLinearColor(.22f,2.4f,2.f):FLinearColor(.2f,2.6f,2.2f))
                                                      :Pool?FLinearColor(.34f,3.8f,3.f):FLinearColor(.38f,4.f,3.f));
  else M->SetVectorParameterValue(TEXT("Tint"),Dark?(Pool?FLinearColor(.75f,.55f,.45f):FLinearColor(.42f,.55f,.5f))
                                               :Pool?FLinearColor(.66f,.55f,.55f):FLinearColor::White);
  S.Stuck=On!=nullptr;S.On=On;S.Pool=Pool;
  if(USceneComponent* Want=On?On:DecalRoot.Get();Want&&C->GetAttachParent()!=Want){
   C->AttachToComponent(Want,FAttachmentTransformRules::KeepWorldTransform);
   C->SetAbsolute(!On,!On,true);
  }
  if(On)On->SetReceivesDecals(true);
  // Projection along -N, texture U on local Z (DeferredDecal.usf swizzle).
  C->SetWorldLocationAndRotation(P,FRotationMatrix::MakeFromXZ(-N,U).ToQuat());
  // Pools lie on heaps of bones, so they reach deeper; prop stains stay thin.
  C->DecalSize=FVector(On?9.f:Pool?24.f:11.f,S.HalfV*S.Start,S.HalfU*S.Start);
  C->SortOrder=(Pool?0:1000)+(++SortNext%900);
  C->MarkRenderStateDirty();
  C->SetVisibility(true);
 }
 void Splash(const FVector& P,const FVector& N,const FVector& Vel,float Size,bool Dark,UStaticMeshComponent* On=nullptr){
  const FVector Flat=Vel-N*FVector::DotProduct(Vel,N);
  const float Life=R(80.f,110.f);
  if(On){ // small enough to stay on the prop
   Lay(P,N,Flat.IsNearlyZero()?Cone(FVector::ForwardVector,180.f):Flat,Size*1.3f,Size*1.3f,
       Rand.FRand()<.5f?CDots:CSplat0+int32(Rand.FRand()<.5f),Life,0.f,.08f,Dark,false,.97f,On);
   return;
  }
  if(N.Z<.45f){ // wall: blood runs down
   const FVector Down=FVector(0.f,0.f,-1.f);
   if(Rand.FRand()<.3f){
    const FVector U=FVector::CrossProduct(Down-N*FVector::DotProduct(Down,N),N).GetSafeNormal();
    Lay(P-FVector(0.f,0.f,Size*.6f),N,U,Size*1.7f,Size*2.2f,CDrip,Life,0.f,.12f,Dark);
   }else Lay(P,N,Flat,Size*1.6f,Size*1.6f,CDots,Life,0.f,.06f,Dark);
   return;
  }
  if(Flat.Size()>190.f)Lay(P+Flat.GetSafeNormal()*Size*.9f,N,Flat,Size*2.8f,Size*1.7f,CSpray0+int32(Rand.FRand()<.5f),Life,0.f,.08f,Dark);
  else Lay(P,N,Cone(FVector::ForwardVector,180.f),Size*1.5f,Size*1.5f,Rand.FRand()<.6f?CDots:CSplat0+int32(Rand.FRand()<.5f),Life,0.f,.08f,Dark);
 }
 void Fling(const FVector& P,const FVector& Vel,float Size,float Floor,bool Dark){
  if(!Drops.Num())return;
  FDrop& D=Drops[DropNext];DropNext=(DropNext+1)%Drops.Num();
  if(!D.Alive)++ActiveDrops;
  D.Alive=true;D.Pos=P;D.Vel=Vel;D.Size=Size;D.Age=0.f;D.Floor=Floor;D.Dark=Dark;
  if(auto* C=DropComp.Get())C->SetCustomDataValue(int32(&D-Drops.GetData()),0,Muted?(Dark?.17f:.26f):Dark?.55f:1.f,false);
 }
 void Sheet(const FVector& P,const FVector& Vel,float S0,float S1,float Life,float Alpha,int32 Cell,bool Dark){
  if(!Sheets.Num())return;
  FSheet& S=Sheets[SheetNext];SheetNext=(SheetNext+1)%Sheets.Num();
  if(!S.Alive)++ActiveSheets;
  S.Alive=true;S.Pos=P;S.Vel=Vel;S.Age=0.f;S.Life=Life;S.S0=S0;S.S1=S1;S.Alpha=Alpha;S.Cell=Cell;
  S.Dark=Muted?(Dark?.1f:.19f):Dark?.4f:1.f;S.Flip=Rand.FRand()<.5f;
 }
 void HitDecals(const FVector& Pos,const FVector& Dir,float F,float FloorZ){
  const bool Death=F>=1.4f;
  MakeSolid(MAX_int32); // normally done long before the first fight
  if(Clock-ReceiversAt>.25f)GuardReceivers(); // walks every component: not per blow of a melee
  UMeshComponent* Body=FindBody(Pos,BigBodies()?300.f:130.f);
  const bool Dark=IsUndead(Body);
  // Callers report a man-sized torso height (feet + 44 Source units) for every
  // victim. On a giant that is its knee, and man-sized spray reads as nothing:
  // lift the wound to the body's centre and scale the spray with the body.
  // A caller that already knows the true hit point (above the centre) keeps it.
  float Scale=1.f;
  FVector HitPos=Pos;
  if(Body&&BigBodies()){
   const FBoxSphereBounds& B=Body->Bounds;
   Scale=FMath::Clamp(float(B.BoxExtent.Z)/95.f,1.f,3.5f);
   if(Scale>1.05f)HitPos.Z=FMath::Max(HitPos.Z,float(B.Origin.Z));
  }
  UE_LOG(LogTemp,Display,TEXT("Reborn blood hit force=%.1f body=%d undead=%d scale=%.2f"),F,Body?1:0,Dark?1:0,Scale);
  const float Floor=FloorUnder(HitPos,FMath::IsFinite(FloorZ)?FloorZ:Pos.Z-TorsoToFeetCm);
  const FVector Flat=FVector(Dir.X,Dir.Y,0.f).GetSafeNormal();
  const FVector Right=FVector::CrossProduct(FVector::UpVector,Flat).GetSafeNormal();
  // Straight ahead hides behind the victim, so the blow throws mostly sideways.
  const float Side=Rand.FRand()<.5f?-1.f:1.f;
  const FVector Out=(Flat*.55f+Right*(Side*.8f)+FVector(0.f,0.f,.22f)).GetSafeNormal();
  const FVector Wound=HitPos-Dir*24.f*Scale;
  const float Big=(Death?1.35f:1.f)*Scale;
  // Thrown sheet and fine mist.
  Sheet(Wound,Out*150.f*Scale,30.f*Scale,115.f*Big,.4f,.97f,CSpray0+int32(Rand.FRand()<.5f),Dark);
  Sheet(Wound,Cone(Out,30.f)*90.f*Scale,18.f*Scale,70.f*Big,.42f,.8f,CSpray1,Dark);
  Sheet(Wound,-Flat*70.f*Scale+FVector(0.f,0.f,30.f*Scale),14.f*Scale,52.f*Big,.3f,.75f,CDots,Dark);
  Sheet(Wound,Out*40.f*Scale,20.f*Scale,58.f*Big,.55f,.5f,CSplat0,Dark);
  // Drops on arcs; each one stains whatever it hits.
  const int32 Count=int32((Death?110:64)*FMath::Min(Scale,2.f));
  for(int32 I=0;I<Count;++I){
   FVector V;
   if(I%5==0)V=Cone(-Flat+Right*(Side*.5f)+FVector(0.f,0.f,.5f),45.f)*R(140.f,330.f)*Scale;
   else if(I%5==1)V=Cone(FVector::UpVector+Out*.5f,40.f)*R(180.f,430.f)*Scale;
   else V=Cone(Out,26.f)*R(220.f,Death?760.f:600.f)*Scale;
   Fling(Wound+Cone(Out,180.f)*R(0.f,7.f*Scale),V,(I%9==0?R(3.8f,5.4f):R(1.7f,3.4f))*FMath::Min(Scale,2.f),Floor,Dark);
  }
  // The splat the body throws down at once, under and beside it.
  const FVector OutFlat=FVector(Out.X,Out.Y,0.f).GetSafeNormal();
  FVector WP,WN;
  const FVector Near=FVector(Pos.X,Pos.Y,Floor)+OutFlat*R(45.f,75.f);
  UStaticMeshComponent* On=nullptr;
  const bool Grounded=Surface(Near+FVector(0.f,0.f,90.f),Near-FVector(0.f,0.f,90.f),WP,WN,On)&&WN.Z>.45f;
  if(!Grounded)On=nullptr;
  const FVector Ground=Grounded?WP:Near,GroundN=Grounded?WN:FVector::UpVector;
  Lay(Ground+OutFlat*30.f,GroundN,OutFlat,195.f*Big,130.f*Big,CSpray0+int32(Rand.FRand()<.5f),100.f,.22f,.18f,Dark,false,.97f,On);
  Lay(Ground,GroundN,Cone(FVector::ForwardVector,180.f),R(72.f,95.f)*Big,R(72.f,95.f)*Big,CSplat0+int32(Rand.FRand()<.5f),100.f,.28f,.2f,Dark,false,.97f,On);
  // Walls close enough to catch the spray.
  const FVector Rays[2]={Out,(Flat+FVector(0.f,0.f,.08f)).GetSafeNormal()};
  for(int32 I=0;I<2;++I){
   if(!Trace(Wound,Wound+Rays[I]*(Death?300.f:230.f)*Scale,WP,WN)||FMath::Abs(WN.Z)>.45f)continue;
   const float S=R(75.f,105.f)*Big*(I?.8f:1.f);
   const FVector Down(0.f,0.f,-1.f);
   const FVector U=FVector::CrossProduct(Down-WN*FVector::DotProduct(Down,WN),WN).GetSafeNormal();
   Lay(WP,WN,Cone(FVector::UpVector,180.f),S,S,CSplat0+I,100.f,.16f,.1f,Dark);
   Lay(WP-FVector(0.f,0.f,S*.3f),WN,U,S*.95f,S*1.3f,CDrip,100.f,.45f,2.5f,Dark);
  }
  if(Dark){ // splinters of bone
   const int32 N0=Death?18:8;
   for(int32 I=0;I<N0&&Chips.Num();++I){
    FChip& C=Chips[ChipNext];ChipNext=(ChipNext+1)%Chips.Num();
    if(!C.Alive)++ActiveChips;
    C.Alive=true;C.Rest=false;C.Age=0.f;C.Floor=Floor;C.Pos=Wound;
    C.Vel=Cone(Out+FVector(0.f,0.f,.35f),55.f)*R(150.f,420.f);
    C.Scale=FVector(R(2.f,6.5f),R(.6f,1.8f),R(.4f,1.1f))/100.f;
    C.Rot=FRotator(R(-180.f,180.f),R(-180.f,180.f),R(-180.f,180.f));
    C.Spin=FRotator(R(-600.f,600.f),R(-600.f,600.f),R(-600.f,600.f));
   }
  }
  if(FVector::DistSquared(Pos,CamAt)<FMath::Square(300.))BladeBlood=FMath::Min(.85f,BladeBlood+(Death?.4f:.22f)); // within reach of the sword
  if(Death){
   FSpurt& S=Spurts[SpurtNext];SpurtNext=(SpurtNext+1)%6;
   S.Until=Clock+1.5f;S.Next=Clock+.12f;S.Pos=Wound;S.Dir=(Out+FVector(0.f,0.f,.6f)).GetSafeNormal();S.Floor=Floor;S.Dark=Dark;
   FPending& P=Pending[PendingNext];PendingNext=(PendingNext+1)%8;
   P.Alive=true;P.At=Clock+1.1f;P.Pos=Pos;P.Floor=Floor;P.Dark=Dark;
  }
 }
 // Where the body came to rest, a pool creeps out from under it.
 void PoolUnder(const FPending& P){
  FVector At(P.Pos.X,P.Pos.Y,P.Floor);
  if(const UMeshComponent* Body=FindBody(P.Pos-FVector(0.f,0.f,60.f),200.f))
   At=FVector(Body->Bounds.Origin.X,Body->Bounds.Origin.Y,Body->Bounds.Origin.Z);
  FVector Hit,N;
  UStaticMeshComponent* On=nullptr;
  if(!Surface(FVector(At.X,At.Y,P.Pos.Z+20.f),FVector(At.X,At.Y,P.Floor-120.f),Hit,N,On)||N.Z<.6f){
   Hit=FVector(At.X,At.Y,P.Floor);N=FVector::UpVector;On=nullptr;
  }
  BodyPool(Hit,N,R(160.f,190.f),9.f,P.Dark,On);
 }
 // One pool per place: the delayed pool of a blow and the resting body of the
 // rig report the same death.
 bool BodyPool(const FVector& Hit,const FVector& N,float S,float Grow,bool Dark,UStaticMeshComponent* On){
  if(Near(PoolMarks,Hit,95.f,60.f,false))return false;
  Mark(PoolMarks,Hit,false,48);
  if(Muted){Puddle(Hit,N,S,Grow,Dark,On);return true;}
  Lay(Hit,N,Cone(FVector::ForwardVector,180.f),S,S*.85f,CPool0,600.f,0.f,Grow,Dark,true,.96f,On);
  Lay(Hit+Cone(FVector::ForwardVector,180.f).GetSafeNormal2D()*S*.3f,N,Cone(FVector::ForwardVector,180.f),S*.62f,S*.7f,CPool1,600.f,Grow*.13f,Grow*.8f,Dark,true,.95f,On);
  return true;
 }
 // The mask has hard edges and only round pool cells, so a puddle is built of
 // layers: a faint rim under the body of it (soft soaking edge), uneven lobes
 // and a ragged splat around (irregular outline), a darker thick middle.
 void Puddle(const FVector& Hit,const FVector& N,float S,float Grow,bool Dark,UStaticMeshComponent* On){
  const FVector A=(Perp(N)*R(-1.f,1.f)+FVector::CrossProduct(N,Perp(N))*R(-1.f,1.f)).GetSafeNormal();
  const FVector Side=A.IsNearlyZero()?Perp(N):A;
  const FVector B=FVector::CrossProduct(N,Side);
  const auto Layer=[&](const FVector& Off,const FVector& U,float U0,float V0,int32 Cell,float Alpha,float Delay,bool Thick=false){
   const int32 Slot=PoolNext;
   Lay(Hit+Off*S,N,U,S*U0,S*V0,Cell,600.f,Grow*Delay,Grow*(1.f-Delay),Dark,true,Alpha,On);
   if(Thick&&Pools2.IsValidIndex(Slot))if(auto* M=Pools2[Slot].Mid.Get())
    M->SetVectorParameterValue(TEXT("Tint"),Dark?FLinearColor(.13f,1.6f,1.4f):FLinearColor(.2f,2.4f,2.f));
  };
  const FVector U=Cone(FVector::ForwardVector,180.f);
  Layer(FVector::ZeroVector,U,1.1f,.86f,CPool0,.3f,0.f);
  Layer(FVector::ZeroVector,U,.95f,.72f,CPool0,.6f,0.f);
  Layer(Side*R(.22f,.3f),B+Side*.4f,.7f,.44f,CPool1,.58f,.15f);
  Layer(B*.16f-Side*.22f,Cone(U,180.f),.82f,.66f,CSplat0+int32(Rand.FRand()<.5f),.62f,.08f);
  Layer(-B*R(.2f,.3f)+Side*.08f,Side-B,.36f,.6f,CPool1,.46f,.3f);
  Layer(Side*.05f+B*.04f,Cone(U,180.f),.58f,.4f,CPool1,.72f,.2f,true);
  Layer(Side*.38f-B*.1f,Cone(U,180.f),.62f,.5f,CDots,.6f,.35f);
  Layer(-Side*.3f-B*.26f,Cone(U,180.f),.5f,.62f,CDots,.55f,.5f);
 }
 bool Near(const TArray<FMark>& Marks,const FVector& P,float Radius,float Seconds,bool DeathOnly) const{
  for(const FMark& M:Marks)
   if((!DeathOnly||M.Death)&&Clock-M.Time<Seconds&&FVector::DistSquared(M.At,P)<FMath::Square(double(Radius)))return true;
  return false;
 }
 void Mark(TArray<FMark>& Marks,const FVector& P,bool Death,int32 Keep){
  if(Marks.Num()>=Keep)Marks.RemoveAt(0);
  Marks.Add({P,Clock,Death});
 }
 // Splat and a small pool where the severed piece came to rest.
 void PartDown(const FGore& G){
  FVector Hit,N;
  UStaticMeshComponent* On=nullptr;
  if(!Surface(G.Part+FVector(0.f,0.f,25.f),G.Part-FVector(0.f,0.f,120.f),Hit,N,On)||N.Z<.45f){
   Hit=FVector(G.Part.X,G.Part.Y,G.Floor);N=FVector::UpVector;On=nullptr;
  }
  const float S=R(48.f,62.f);
  Lay(Hit,N,Cone(FVector::ForwardVector,180.f),S,S,CSplat0+int32(Rand.FRand()<.5f),110.f,0.f,.15f,G.Dark,false,.97f,On);
  Lay(Hit,N,Cone(FVector::ForwardVector,180.f),S*.9f,S*.75f,CPool1,160.f,.2f,4.f,G.Dark,true,.95f,On);
 }
 void TickStains(TArray<FStain>& List,int32& ActiveCount,float Dt){
  if(ActiveCount<=0)return;
  for(FStain& S:List){
   if(!S.Alive)continue;
   S.Age+=Dt;
   auto* C=S.Comp.Get();auto* M=S.Mid.Get();
   if(!C||!M){S.Alive=false;--ActiveCount;continue;}
   const UStaticMeshComponent* On=S.On.Get();
   const bool Gone=S.Stuck&&(!On||!On->IsVisible()||On->GetOwner()->IsHidden()); // broken or removed
   if(Gone||S.Age>=S.Life){S.Alive=false;--ActiveCount;C->SetVisibility(false);continue;}
   const float T=S.Age-S.Delay;
   if(T<0.f||S.Age<S.NextWrite)continue;
   const float G=S.Grow>0.f?FMath::Clamp(T/S.Grow,0.f,1.f):1.f;
   if(G<1.f||C->DecalSize.Z<S.HalfU){
    const float K=FMath::Lerp(S.Start,1.f,1.f-FMath::Square(1.f-G));
    C->DecalSize=FVector(C->DecalSize.X,S.HalfV*K,S.HalfU*K);
    C->MarkRenderStateDirty();
    if(Muted&&S.Pool)S.NextWrite=S.Age+.1f;
   }else S.NextWrite=S.Age+.25f;
   // Fresh and glossy for a few seconds, then it darkens and dulls.
   // A dried pool keeps some colour, or it vanishes against bones and dirt.
   M->SetScalarParameterValue(TEXT("Age"),FMath::Clamp((T-6.f)/35.f,0.f,S.Pool?.22f:1.f));
   M->SetScalarParameterValue(TEXT("Alpha"),S.Alpha*FMath::Clamp(T/.05f,0.f,1.f)*FMath::Clamp((S.Life-S.Age)/12.f,0.f,1.f));
  }
 }
 // The first use of each material compiles its shaders; do that unseen at load
 // so the first real splash is not the one that goes missing.
 void WarmUp(float Dt){
  if(Warmed||CamAt.IsZero())return;
  const bool First=WarmLeft==1.5f;
  WarmLeft-=FMath::Max(Dt,.001f);
  Warmed=WarmLeft<=0.f;
  static const FVector Around[6]={{1,0,0},{-1,0,0},{0,1,0},{0,-1,0},{0,0,1},{0,0,-1}};
  if(First)Lay(CamAt-FVector(0.f,0.f,150.f),FVector::UpVector,FVector::ForwardVector,600.f,600.f,CSplat0,1.6f,0.f,0.f,false,false,.002f);
  for(auto* C:{DropComp.Get(),ChipComp.Get(),SheetComp.Get()}){
   if(!C)continue;
   const bool Sheeted=C==SheetComp.Get();
   for(int32 I=0;I<6;++I){
    const float Size=Warmed?0.f:Sheeted?.05f:.0015f;
    C->UpdateInstanceTransform(I,FTransform(FQuat::FindBetweenNormals(FVector::UpVector,-Around[I]),CamAt+Around[I]*70.f,FVector(Size)),true,false);
    if(Sheeted)C->SetCustomDataValue(I,0,.001f,false);
   }
   C->MarkRenderStateDirty();
  }
 }
 void TickDecals(float Dt){
  Clock+=Dt;
  WarmUp(Dt);
  MoverBudget=40000;
  if(SolidNext<Solid.Num()||!SolidListed)MakeSolid(3);
  if(ActiveDrops==0&&ActiveChips==0&&ActiveSheets==0&&ActiveStains==0&&ActivePools==0&&!Busy())return;
  bool Dirty=false;
  if(ActiveDrops>0)if(auto* C=DropComp.Get()){
   for(int32 I=0;I<Drops.Num();++I){
    FDrop& D=Drops[I];
    if(!D.Alive)continue;
    D.Age+=Dt;Dirty=true;
    D.Vel.Z-=980.f*Dt;D.Vel*=FMath::Max(1.f-.25f*Dt,0.f);
    const FVector Next=D.Pos+D.Vel*Dt;
    FVector Hit,N;
    bool Land=Trace(D.Pos,Next,Hit,N);
    UStaticMeshComponent* On=nullptr;
    FVector MoverHit,MoverN;
    if(Movers.Num()&&TraceMover(D.Pos,Land?Hit:Next,MoverHit,MoverN,On)){Land=true;Hit=MoverHit;N=MoverN;}
    if(!Land&&D.Vel.Z<0.f&&Next.Z<D.Floor-70.f){Land=true;Hit=FVector(Next.X,Next.Y,D.Floor);N=FVector::UpVector;}
    if(Land||D.Age>2.5f){
     D.Alive=false;--ActiveDrops;
     C->UpdateInstanceTransform(I,FTransform(FQuat::Identity,FVector::ZeroVector,FVector::ZeroVector),true,false);
     // Big drops always mark; fine ones often enough to read as spatter.
     if(Land&&(D.Size>3.f||Rand.FRand()<.6f))Splash(Hit,N,D.Vel,D.Size*R(4.2f,7.f),D.Dark,On);
     continue;
    }
    D.Pos=Next;
    const float Stretch=FMath::Clamp(D.Vel.Size()/110.f,1.f,4.5f);
    // A drop right in front of the eye would read as a huge dark disc.
    const float Near=FMath::Clamp((float(FVector::Dist(D.Pos,CamAt))-30.f)/90.f,0.f,1.f);
    C->UpdateInstanceTransform(I,FTransform(D.Vel.ToOrientationQuat(),D.Pos,
     FVector(D.Size*Stretch,D.Size*.8f,D.Size*.8f)*(Near/100.f)),true,false);
   }
   if(Dirty&&!InstanceUpdates)C->MarkRenderStateDirty();
  }
  if(ActiveChips>0)if(auto* C=ChipComp.Get()){
   Dirty=false;
   for(int32 I=0;I<Chips.Num();++I){
    FChip& P=Chips[I];
    if(!P.Alive)continue;
    P.Age+=Dt;
    if(P.Age>30.f){P.Alive=false;--ActiveChips;Dirty=true;
     C->UpdateInstanceTransform(I,FTransform(FQuat::Identity,FVector::ZeroVector,FVector::ZeroVector),true,false);continue;}
    if(P.Rest&&P.Age<28.f)continue;
    if(!P.Rest){
     P.Vel.Z-=980.f*Dt;
     FVector Next=P.Pos+P.Vel*Dt,Hit,N;
     bool Land=Trace(P.Pos,Next,Hit,N);
     if(!Land&&Next.Z<P.Floor){Land=true;Hit=FVector(Next.X,Next.Y,P.Floor);N=FVector::UpVector;}
     if(Land){
      Next=Hit+N*.8f;
      P.Vel=(P.Vel-N*(2.f*FVector::DotProduct(P.Vel,N)))*.28f;
      if(N.Z>.6f&&P.Vel.Size()<70.f){P.Rest=true;P.Rot.Pitch=0.f;P.Rot.Roll=0.f;}
     }
     P.Pos=Next;
     if(!P.Rest)P.Rot+=P.Spin*Dt;
    }
    const float K=FMath::Clamp((30.f-P.Age)/2.f,0.f,1.f);
    C->UpdateInstanceTransform(I,FTransform(P.Rot,P.Pos,P.Scale*K),true,false);
    Dirty=true;
   }
   if(Dirty&&!InstanceUpdates)C->MarkRenderStateDirty();
  }
  if(ActiveSheets>0)if(auto* C=SheetComp.Get()){
   Dirty=false;
   for(int32 I=0;I<Sheets.Num();++I){
    FSheet& S=Sheets[I];
    if(!S.Alive)continue;
    S.Age+=Dt;Dirty=true;
    if(S.Age>=S.Life){S.Alive=false;--ActiveSheets;
     C->UpdateInstanceTransform(I,FTransform(FQuat::Identity,FVector::ZeroVector,FVector::ZeroVector),true,false);continue;}
    const float T=S.Age/S.Life;
    S.Vel.Z-=240.f*Dt;S.Pos+=S.Vel*Dt;
    const float Size=FMath::Lerp(S.S0,S.S1,1.f-FMath::Square(1.f-T));
    const FVector ToCam=(CamAt-S.Pos).GetSafeNormal();
    FVector Along=S.Vel-ToCam*FVector::DotProduct(S.Vel,ToCam);
    if(!Along.Normalize())Along=FVector::UpVector;
    // Engine plane: texture U runs along local X.
    const FQuat Q=FRotationMatrix::MakeFromZX(ToCam,Along).ToQuat();
    // Spray cells start near their left edge: keep that end on the wound.
    const bool Thrown=S.Cell==CSpray0||S.Cell==CSpray1;
    C->UpdateInstanceTransform(I,FTransform(Q,S.Pos+(Thrown?Along*Size*.33f:FVector::ZeroVector),
     FVector(Size/100.f,Size*(S.Flip?-.85f:.85f)/100.f,1.f)),true,false);
    C->SetCustomDataValue(I,0,S.Alpha*(1.f-FMath::Square(T)),false);
    C->SetCustomDataValue(I,1,S.Dark,false);
    C->SetCustomDataValue(I,2,(S.Cell%4)*.25f,false);
    C->SetCustomDataValue(I,3,(S.Cell/4)*.5f,false);
   }
   if(Dirty&&!InstanceUpdates)C->MarkRenderStateDirty();
  }
  for(FSpurt& S:Spurts){
   if(S.Until<=Clock||Clock<S.Next)continue;
   S.Next=Clock+.055f;
   const float Left=(S.Until-Clock)/1.5f;
   const float Beat=.5f+.5f*FMath::Sin(Clock*13.f); // weakening pulses
   for(int32 I=0;I<2;++I)Fling(S.Pos,Cone(S.Dir,12.f)*(90.f+260.f*Left*Beat),R(1.2f,2.8f),S.Floor,S.Dark);
   S.Pos.Z=FMath::Max(S.Pos.Z-2.6f,S.Floor+25.f); // the body is going down
  }
  for(FPending& P:Pending)if(P.Alive&&Clock>=P.At){P.Alive=false;PoolUnder(P);}
  for(FGore& G:Gores)if(G.Alive&&Clock-G.Seen>.5f){ // the rig stopped reporting it
   if(G.Moved&&!G.Landed)PartDown(G);
   G.Alive=false;
  }
  TickStains(Stains,ActiveStains,Dt);TickStains(Pools2,ActivePools,Dt);
  if(Clock>=NextReceivers){
   if(ActiveStains>0||ActivePools>0)GuardReceivers();else NextReceivers=Clock+2.f;
  }
 }
 UInstancedStaticMeshComponent* MakeInstances(UWorld* W,const TCHAR* MeshPath,const TCHAR* MaterialPath,int32 Count,int32 Floats){
  auto* Mesh=LoadObject<UStaticMesh>(nullptr,MeshPath,nullptr,LOAD_NoWarn|LOAD_NoRedirects);
  auto* Material=LoadObject<UMaterialInterface>(nullptr,MaterialPath,nullptr,LOAD_NoWarn|LOAD_NoRedirects);
  AActor* Actor=Mesh&&Material?W->SpawnActor<AActor>():nullptr;
  if(!Actor)return nullptr;
  auto* C=NewObject<UInstancedStaticMeshComponent>(Actor);
  Actor->SetRootComponent(C);
  C->SetStaticMesh(Mesh);C->SetMaterial(0,Material);C->SetMobility(EComponentMobility::Movable);
  C->SetCollisionEnabled(ECollisionEnabled::NoCollision);C->SetCastShadow(false);
  C->SetReceivesDecals(false);C->SetNumCustomDataFloats(Floats);
  C->RegisterComponent();
  const FTransform Zero(FQuat::Identity,FVector::ZeroVector,FVector::ZeroVector);
  for(int32 I=0;I<Count;++I)C->AddInstance(Zero);
  return C;
 }
 void LoadDecals(UWorld* W){
  if(FPlatformMisc::GetEnvironmentVariable(TEXT("RB_BLOOD"))==TEXT("0"))return;
  Gore=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_GORE"))!=TEXT("0");
  Muted=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_BLOOD_LOOK"))!=TEXT("0");
  FilmOn=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_BLADE_FILM"))!=TEXT("0");
  auto* Base=LoadObject<UMaterialInterface>(nullptr,TEXT("/Game/L00Blood/Decals/M_BloodDecal.M_BloodDecal"),nullptr,LOAD_NoWarn|LOAD_NoRedirects);
  if(!Base)return;
  AActor* Owner=W->SpawnActor<AActor>();
  if(!Owner)return;
  auto* Root=NewObject<USceneComponent>(Owner);
  Owner->SetRootComponent(Root);Root->RegisterComponent();
  DecalRoot=Root;
  const auto Make=[&](TArray<FStain>& List,int32 Count){
   List.SetNum(Count);
   for(FStain& S:List){
    auto* C=NewObject<UDecalComponent>(Owner);
    auto* M=UMaterialInstanceDynamic::Create(Base,C);
    C->SetupAttachment(Root);C->SetAbsolute(true,true,true);
    C->SetDecalMaterial(M);C->FadeScreenSize=.002f;C->SetVisibility(false);
    C->RegisterComponent();
    Owner->AddInstanceComponent(C);
    S.Comp=C;S.Mid=M;
   }
  };
  Make(Stains,DecalCap);Make(Pools2,PoolDecalCap);
  DropComp=MakeInstances(W,TEXT("/Engine/BasicShapes/Sphere.Sphere"),TEXT("/Game/L00Blood/Decals/M_BloodDrop.M_BloodDrop"),DropCap,1);
  ChipComp=MakeInstances(W,TEXT("/Engine/BasicShapes/Cube.Cube"),TEXT("/Game/L00Blood/Decals/M_BoneChip.M_BoneChip"),ChipCap,1);
  SheetComp=MakeInstances(W,TEXT("/Engine/BasicShapes/Plane.Plane"),TEXT("/Game/L00Blood/Decals/M_BloodSpray.M_BloodSpray"),SheetCap,4);
  Drops.SetNum(DropCap);Chips.SetNum(ChipCap);Sheets.SetNum(SheetCap);
  if(auto* C=ChipComp.Get())for(int32 I=0;I<ChipCap;++I)C->SetCustomDataValue(I,0,1.f,false);
  BladeBase.Reset(LoadObject<UMaterialInterface>(nullptr,TEXT("/Game/L00Blood/Decals/M_BloodBlade.M_BloodBlade"),nullptr,LOAD_NoWarn|LOAD_NoRedirects));
  Decals=DropComp.IsValid()&&SheetComp.IsValid();
 }
 void ShowDecals(bool Visible){
  for(auto* C:{DropComp.Get(),ChipComp.Get(),SheetComp.Get()})if(C)C->SetVisibility(Visible);
  if(!Visible)if(auto* F=Film.Get())F->SetVisibility(false);
 }
 void ResetDecals(){
  for(TArray<FStain>* List:{&Stains,&Pools2})for(FStain& S:*List){
   S.Alive=false;if(auto* C=S.Comp.Get())C->SetVisibility(false);
  }
  const FTransform Zero(FQuat::Identity,FVector::ZeroVector,FVector::ZeroVector);
  const auto Clear=[&Zero](UInstancedStaticMeshComponent* C,int32 Count){
   if(!C)return;
   for(int32 I=0;I<Count;++I)C->UpdateInstanceTransform(I,Zero,true,false);
   C->MarkRenderStateDirty();
  };
  Clear(DropComp.Get(),Drops.Num());Clear(ChipComp.Get(),Chips.Num());Clear(SheetComp.Get(),Sheets.Num());
  for(FDrop& D:Drops)D.Alive=false;
  for(FChip& C:Chips)C.Alive=false;
  for(FSheet& S:Sheets)S.Alive=false;
  ActiveDrops=ActiveChips=ActiveSheets=ActiveStains=ActivePools=0;
  for(FSpurt& S:Spurts)S.Until=0.f;
  for(FPending& P:Pending)P.Alive=false;
  for(FGore& G:Gores)G=FGore();
  Movers.Reset();Scorched.Reset();HitMarks.Reset();PoolMarks.Reset();Tokens=10.f;ReceiversAt=-10.f;
  BladeBlood=0.f;
  if(auto* F=Film.Get())F->SetVisibility(false);
 }
 // ---- blade film: a second skin over the drawn sword --------------------------
 // The rig draws the sword with its own mesh component (or a procedural one,
 // RB_RIG_FAST_MESH=0): read the skinned vertices of either.
 static bool IsSword(const UMeshComponent* C){
  for(int32 I=0;I<C->GetNumMaterials();++I)if(const UMaterialInterface* M=C->GetMaterial(I)){
   const FString N=M->GetName();
   if(N.Contains(TEXT("sword"))||N.Contains(TEXT("blade")))return true;
  }
  return false;
 }
 static bool Skin(UMeshComponent* C,int32 S,TArray<FVector>& V,TArray<FVector>& N,TArray<int32>* Tri){
  V.Reset();N.Reset();if(Tri)Tri->Reset();
  if(const auto* Fast=Cast<UAshenRigMeshComponent>(C)){
   if(!Fast->Sections.IsValidIndex(S))return false;
   const FAshenRigSection& Q=Fast->Sections[S];
   if(!Q.bVisible||Q.Tangents.Num()!=Q.Positions.Num())return false;
   V.Reserve(Q.Positions.Num());N.Reserve(Q.Positions.Num());
   for(int32 I=0;I<Q.Positions.Num();++I){
    V.Add(FVector(Q.Positions[I]));
    N.Add(FVector(Q.Tangents[I].TangentZ.ToFVector3f()));
   }
   if(Tri)for(uint32 I:Q.Indices)Tri->Add(int32(I));
  }else if(auto* Proc=Cast<UProceduralMeshComponent>(C)){
   const FProcMeshSection* Q=Proc->GetProcMeshSection(S);
   if(!Q)return false;
   for(const FProcMeshVertex& X:Q->ProcVertexBuffer){V.Add(X.Position);N.Add(X.Normal);}
   if(Tri)for(uint32 I:Q->ProcIndexBuffer)Tri->Add(int32(I));
  }
  return V.Num()>0;
 }
 static int32 SectionCount(UMeshComponent* C){
  if(const auto* Fast=Cast<UAshenRigMeshComponent>(C))return Fast->Sections.Num();
  auto* Proc=Cast<UProceduralMeshComponent>(C);
  return Proc?Proc->GetNumSections():0;
 }
 bool BuildFilm(UMeshComponent* Sword){
  if(auto* Old=Film.Get())Old->DestroyComponent();
  Film.Reset();Blade.Reset();
  if(!BladeBase.IsValid())return false;
  auto* Owner=Sword->GetOwner();
  if(!Owner)return false;
  // Long axis: the two vertices farthest apart. The crossguard (widest part) sits
  // near the hilt end, so the blade is the longer run from it.
  TArray<FVector> Points,V,N;TArray<int32> Tri;
  for(int32 S=0;S<SectionCount(Sword);++S)if(Skin(Sword,S,V,N,nullptr))Points.Append(V);
  if(Points.Num()<3)return false;
  const auto Far=[&Points](const FVector& From){
   FVector Best=Points[0];for(const FVector& P:Points)if(FVector::DistSquared(P,From)>FVector::DistSquared(Best,From))Best=P;
   return Best;
  };
  const FVector A=Far(Points[0]),B=Far(A),Axis=(B-A).GetSafeNormal();
  const double Length=FVector::Dist(A,B);
  if(Length<10.)return false;
  double Widest=-1.,GuardAt=0.;
  for(const FVector& P:Points){
   const double T=FVector::DotProduct(P-A,Axis),W=(P-A-Axis*T).SizeSquared();
   if(W>Widest){Widest=W;GuardAt=T;}
  }
  const bool TowardB=GuardAt<Length*.5;
  auto* C=NewObject<UProceduralMeshComponent>(Owner);
  C->SetMobility(EComponentMobility::Movable);C->SetCollisionEnabled(ECollisionEnabled::NoCollision);
  C->SetCastShadow(false);C->SetReceivesDecals(false);C->SetLightingChannels(true,true,false);
  C->SetupAttachment(Sword);C->RegisterComponent();
  auto* Mid=UMaterialInstanceDynamic::Create(BladeBase.Get(),C);
  int32 Out=0;
  for(int32 S=0;S<SectionCount(Sword);++S){
   if(!Skin(Sword,S,V,N,&Tri))continue;
   TArray<FColor> Col;
   for(int32 I=0;I<V.Num();++I){
    const double T=FVector::DotProduct(V[I]-A,Axis);
    const double Span=TowardB?Length-GuardAt:GuardAt;
    const double Along=(TowardB?T-GuardAt:GuardAt-T)/FMath::Max(Span,1.);
    const FVector P=V[I];
    // Blotchy: heavy at the tip, a few streaks down to the guard.
    const float Noise=FMath::PerlinNoise3D(P*.33f)+.7f*FMath::PerlinNoise3D(P*.9f);
    const float Mask=Along<.06?0.f:FMath::Clamp(.2f+.55f*float(Along)+.95f*Noise,0.f,1.f);
    V[I]=P+N[I]*.04f;Col.Add(FColor(255,255,255,uint8(Mask*255.f)));
   }
   C->CreateMeshSection(Out,V,Tri,N,TArray<FVector2D>(),Col,TArray<FProcMeshTangent>(),false);
   C->SetMaterial(Out,Mid);++Out;
  }
  Film=C;BladeMid=Mid;Blade=Sword;
  UE_LOG(LogTemp,Display,TEXT("Reborn blood blade film sections=%d vertices=%d"),Out,Points.Num());
  return Out>0;
 }
public:
 // The map was left: loaded again, it brings new actors under the same number.
 void ForgetSurfaces(uint32 Map){if(SolidMap==Map)ListMap(MAX_uint32);}
 // A head or limb came off: called every frame while the rig tracks the cut.
 // Stump/Out follow the body's bone, Part is the cut end of the flying piece.
 void Sever(uint32 Key,const FVector& Stump,const FVector& Out,const FVector& Part,bool PartValid,bool Undead,float Age){
  if(!Gore||!Decals||!MasterVisible)return;
  FGore* G=nullptr;
  for(FGore& X:Gores)if(X.Key==Key)G=&X;
  const FVector Jet=(Out+FVector(0.f,0.f,.8f)).GetSafeNormal(); // arcs even from a hanging body
  if(!G){
   if(Age>.6f)return;
   G=&Gores[GoreNext];GoreNext=(GoreNext+1)%4;
   *G=FGore();G->Key=Key;G->Alive=true;G->Dark=Undead;G->Start=Clock;
   G->Floor=FloorUnder(Stump,Stump.Z-140.f);
   MakeSolid(MAX_int32);GuardReceivers();
   UE_LOG(LogTemp,Display,TEXT("Reborn blood sever undead=%d stump=%.0f,%.0f,%.0f"),Undead?1:0,Stump.X,Stump.Y,Stump.Z);
   // The burst at the moment of the cut.
   Sheet(Stump,Jet*170.f,24.f,Undead?80.f:125.f,.4f,.97f,CSpray0,Undead);
   Sheet(Stump,Cone(Jet,35.f)*100.f,18.f,Undead?55.f:85.f,.45f,.85f,CSpray1,Undead);
   for(int32 I=0,N=Undead?24:70;I<N;++I)
    Fling(Stump,Cone(Jet,I%3?24.f:65.f)*R(150.f,Undead?420.f:640.f),I%8==0?R(3.6f,5.f):R(1.6f,3.2f),G->Floor,Undead);
   for(int32 I=0,N=Undead?16:0;I<N&&Chips.Num();++I){
    FChip& C=Chips[ChipNext];ChipNext=(ChipNext+1)%Chips.Num();
    if(!C.Alive)++ActiveChips;
    C.Alive=true;C.Rest=false;C.Age=0.f;C.Floor=G->Floor;C.Pos=Stump;
    C.Vel=Cone(Jet,60.f)*R(120.f,380.f);
    C.Scale=FVector(R(1.5f,5.f),R(.6f,1.6f),R(.4f,1.f))/100.f;
    C.Rot=FRotator(R(-180.f,180.f),R(-180.f,180.f),R(-180.f,180.f));
    C.Spin=FRotator(R(-600.f,600.f),R(-600.f,600.f),R(-600.f,600.f));
   }
  }
  if(!G->Alive)return;
  G->Seen=Clock;
  const float T=Clock-G->Start,Dur=G->Dark?1.9f:GoreSeconds;
  // Heart beats that weaken until the stream dies.
  if(T<Dur&&Clock>=G->Next){
   G->Next=Clock+.028f;
   const float Left=1.f-T/Dur;
   const float Beat=FMath::Pow(FMath::Max(FMath::Sin(T*2.f*PI*1.7f+1.2f),0.f),.6f);
   const float Speed=(90.f+(G->Dark?260.f:470.f)*Beat)*(.4f+.6f*Left);
   const int32 N=(G->Dark?2:6)+(Beat>.5f?(G->Dark?1:4):0);
   for(int32 I=0;I<N;++I){
    // Spread along the step so the jet reads as one strand, not as beads.
    const FVector V=Cone(Jet,5.f)*Speed*R(.82f,1.08f);
    Fling(Stump+Out*2.f+V*R(0.f,.028f),V,R(2.6f,5.6f)*(.55f+.45f*Left)*(G->Dark?.8f:1.f),G->Floor,G->Dark);
   }
   if(Beat>.3f&&Clock>=G->NextSheet){
    G->NextSheet=Clock+.085f;
    Sheet(Stump,Jet*Speed*.4f,16.f,(G->Dark?38.f:105.f)*(.4f+.6f*Left),.3f,.95f,CSpray1,G->Dark);
   }
  }
  if(!G->Pooled&&T>.5f){ // creeping pool once the stump is down on something
   FVector Hit,N;
   UStaticMeshComponent* On=nullptr;
   const bool Found=Surface(Stump+FVector(0.f,0.f,20.f),Stump-FVector(0.f,0.f,T>3.f?400.f:65.f),Hit,N,On)&&N.Z>.6f;
   if(Found||T>3.f){
    G->Pooled=true;
    if(!Found){Hit=FVector(Stump.X,Stump.Y,G->Floor);N=FVector::UpVector;On=nullptr;}
    const float S=G->Dark?R(70.f,85.f):R(100.f,125.f);
    Lay(Hit,N,Cone(FVector::ForwardVector,180.f),S,S*.85f,CPool0,160.f,0.f,7.f,G->Dark,true,.96f,On);
   }
  }
  if(!PartValid){G->HasPart=false;return;}
  if(!G->HasPart){G->HasPart=true;G->Part=Part;return;}
  if(!G->Landed){
   const float Dt=FMath::Max(float(FApp::GetDeltaTime())*TimeRate,.0002f);
   const FVector Vel=(Part-G->Part)/Dt;
   const float Speed=float(Vel.Size());
   if(Speed>120.f){
    G->Moved=true;
    // Drops trailing the flying piece.
    for(int32 I=0,N=G->Dark?1:2;I<N&&T<1.6f;++I)
     Fling(FMath::Lerp(G->Part,Part,R(0.f,1.f)),Vel.GetClampedToMaxSize(500.f)*R(.15f,.45f)+Cone(FVector::UpVector,180.f)*R(20.f,90.f),R(1.4f,3.f),G->Floor,G->Dark);
   }
   G->Part=Part;
   if((T>.35f&&G->Moved&&Speed<45.f)||T>2.6f){G->Landed=true;PartDown(*G);}
  }
 }
 float TimeRate=1.f; // game seconds per second (AshenSlow.h)
 // After the rig has skinned this frame's hands and sword.
 void TickBlade(float Dt){
  if(!Decals||!MasterVisible||!FilmOn)return;
  BladeBlood=FMath::Max(0.f,BladeBlood-Dt/90.f);
  auto* F=Film.Get();
  if(BladeBlood<=0.f){if(F)F->SetVisibility(false);return;}
  UMeshComponent* Sword=Blade.Get();
  if(Sword&&!IsSword(Sword)){if(F)F->SetVisibility(false);Blade.Reset();return;}
  if(!Sword){
   const auto Take=[&](UMeshComponent* C){
    if(!Sword&&C!=F&&C->GetWorld()==World.Get()&&!C->CastShadow&&C->IsVisible()&&IsSword(C))Sword=C;
   };
   for(TObjectIterator<UAshenRigMeshComponent> It;It;++It)Take(*It);
   for(TObjectIterator<UProceduralMeshComponent> It;It;++It)Take(*It);
   if(!Sword||!BuildFilm(Sword)){if(F&&!Sword)F->SetVisibility(false);return;}
   F=Film.Get();
  }
  if(!F)return;
  const bool Drawn=Sword->IsVisible()&&!Sword->bHiddenInGame&&!(Sword->GetOwner()&&Sword->GetOwner()->IsHidden());
  F->SetVisibility(Drawn);
  if(!Drawn||Dt<=0.f)return;
  if(auto* M=BladeMid.Get())M->SetScalarParameterValue(TEXT("Amount"),BladeBlood);
  static const TArray<FVector2D> NoUv;
  static const TArray<FColor> NoCol;
  static const TArray<FProcMeshTangent> NoTan;
  int32 Out=0;
  TArray<FVector> V,N;
  for(int32 S=0;S<SectionCount(Sword);++S){
   if(!Skin(Sword,S,V,N,nullptr))continue;
   const FProcMeshSection* Mine=F->GetProcMeshSection(Out);
   if(!Mine||Mine->ProcVertexBuffer.Num()!=V.Num()){F->SetVisibility(false);Blade.Reset();return;} // another weapon
   bool Changed=false;
   for(int32 I=0;I<V.Num();++I){
    V[I]+=N[I]*.04f;
    const FProcMeshVertex& Current=Mine->ProcVertexBuffer[I];
    Changed|=!Current.Position.Equals(V[I],.001)||!Current.Normal.Equals(N[I],.01);
   }
   if(Changed)F->UpdateMeshSection(Out,V,N,NoUv,NoCol,NoTan);
   ++Out;
  }
  if(Out!=F->GetNumSections()){F->SetVisibility(false);Blade.Reset();}
 }
 void Destroy(){Reset();BladeBase.Reset();}
private:

public:
 bool IsLoaded() const{return Loaded;}
 int32 AliveCount() const{return AliveNow;}
 int32 PoolCapacity() const{int32 N=0;for(const FPool& P:Pools)N+=P.Capacity;return N;}
 int32 PoolCountLoaded() const{int32 N=0;for(const FPool& P:Pools)N+=P.Capacity>0?1:0;return N;}

 void Load(UWorld* W,const FString& Base){
  if(Loaded||!W)return;
  InstanceUpdates=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_FX_INSTANCES"))!=TEXT("0");
  FString Json;TSharedPtr<FJsonObject> Root;
  if(!FFileHelper::LoadFileToString(Json,*(Base/TEXT("L00Blood/blood.json")))||
     !FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Json),Root)||!Root.IsValid())return;
  const TArray<TSharedPtr<FJsonValue>>* Rows=nullptr;
  if(!Root->TryGetArrayField(TEXT("materials"),Rows))return;
  UStaticMesh* Plane=LoadObject<UStaticMesh>(nullptr,TEXT("/Engine/BasicShapes/Plane.Plane"),nullptr,LOAD_NoWarn|LOAD_NoRedirects);
  if(!Plane)return;
  World=W;
  Pools.SetNum(PoolCount);
  int32 Total=0;
  for(int32 I=0;I<PoolCount;++I){
   FString Asset;
   for(const auto& Row:*Rows){
    if(!Row.IsValid()||Row->Type!=EJson::Object)continue;
    FString Key;
    if(Row->AsObject()->TryGetStringField(TEXT("key"),Key)&&Key==Defs[I].Key){
     Row->AsObject()->TryGetStringField(TEXT("ue_material"),Asset);break;
    }
   }
   Pools[I].First=Total;
   auto* Material=Asset.IsEmpty()?nullptr:LoadObject<UMaterialInterface>(nullptr,*Asset,nullptr,LOAD_NoWarn|LOAD_NoRedirects);
   AActor* Actor=Material?W->SpawnActor<AActor>():nullptr;
   if(!Actor)continue;
   auto* Comp=NewObject<UInstancedStaticMeshComponent>(Actor);
   Actor->SetRootComponent(Comp);
   Comp->SetStaticMesh(Plane);Comp->SetMaterial(0,Material);
   Comp->SetMobility(EComponentMobility::Movable);
   Comp->SetCollisionEnabled(ECollisionEnabled::NoCollision);
   Comp->SetCastShadow(false);Comp->SetNumCustomDataFloats(4);
   Comp->RegisterComponent();Comp->SetVisibility(false);
   const FTransform Zero(FQuat::Identity,FVector::ZeroVector,FVector::ZeroVector);
   for(int32 S=0;S<Defs[I].Capacity;++S){Comp->AddInstance(Zero);Comp->SetCustomDataValue(S,0,0.f,false);}
   Comp->MarkRenderStateDirty();
   Pools[I].Comp=Comp;Pools[I].Capacity=Defs[I].Capacity;
   Total+=Defs[I].Capacity;
  }
  Particles.SetNum(Total);
  Loaded=PoolCountLoaded()>0;
  if(Loaded)LoadDecals(W);
 }

 void Show(bool Visible,uint32 Map=0){
  if(MasterVisible&&!Visible)Reset();
  if(Visible)ListMap(Map);
  MasterVisible=Visible;
  ShowDecals(Visible);
  for(FPool& P:Pools)if(auto* C=P.Comp.Get())C->SetVisibility(Visible);
 }
 void Reset(){
  ResetDecals();
  for(int32 I=0;I<Pools.Num();++I){
   FPool& P=Pools[I];P.Next=0;
   auto* C=P.Comp.Get();
   if(!C)continue;
   for(int32 S=0;S<P.Capacity;++S){
    FParticle& Q=Particles[P.First+S];
    if(!Q.Alive)continue;
    Q.Alive=false;
    C->UpdateInstanceTransform(S,FTransform(FQuat::Identity,FVector::ZeroVector,FVector::ZeroVector),false,false);
    C->SetCustomDataValue(S,0,0.f,false);
   }
   C->MarkRenderStateDirty();
  }
  AliveNow=0;
 }

 // Confirmed hit on an enemy. Pos = hit point (torso), Dir = unit direction
 // of the blow (attacker -> victim), Force: 1 normal slash, ~1.5 death/big
 // slash, 0.5 weak. FloorZ: floor height under the victim if known; the
 // default is the torso point minus 42 Source units, or the scene trace.
 void Hit(const FVector& Pos,const FVector& DirIn,float Force,float FloorZ=NAN){
  if(!Loaded||!MasterVisible)return;
  FVector Dir=DirIn;if(!Dir.Normalize())Dir=FVector::ForwardVector;
  const float F=FMath::Clamp(Force,.2f,2.f);
  // Limits of a battle: nothing far away, one report per blow (the rig, the
  // player's own event and AshenBurning.h may all see it), and at most 8 a second.
  const bool Death=F>=1.4f;
  if(FVector::DistSquared(Pos,CamAt)>FMath::Square(double(HitRangeCm))&&!CamAt.IsZero())return;
  if(Death?Near(HitMarks,Pos,90.f,3.f,true):Near(HitMarks,Pos,45.f,.25f,false))return;
  Tokens=FMath::Min(10.f,Tokens+(Clock-TokensAt)*8.f);TokensAt=Clock;
  if(!Death){if(Tokens<1.f)return;Tokens-=1.f;}
  Mark(HitMarks,Pos,Death,32);
  if(Decals){HitDecals(Pos,Dir,F,FloorZ);return;}
  const FLinearColor Red(.42f,.34f,.34f),Dark(.26f,.2f,.2f); // unlit: keep below the dark rooms
  const float Floor=FloorUnder(Pos,FMath::IsFinite(FloorZ)?FloorZ:Pos.Z-TorsoToFeetCm);
  // Spray cloud at the wound.
  if(FParticle* Q=Take(PMist,Red)){
   Q->Shape=EShape::Billboard;Q->Pos=Pos-Dir*34.f;Q->Vel=-Dir*45.f+FVector(0.f,0.f,25.f);Q->Drag=3.f;
   Q->Size0=20.f;Q->Size1=70.f*(.7f+.3f*F);Q->Life=.45f;Q->Alpha=.85f;Q->FadeFrom=.3f;Q->Roll=R(0.f,360.f);
  }
  if(FParticle* Q=Take(PDrop,Red)){
   Q->Shape=EShape::Billboard;Q->Pos=Pos-Dir*30.f;Q->Vel=-Dir*70.f+FVector(0.f,0.f,40.f);Q->Drag=3.f;
   Q->Size0=18.f;Q->Size1=44.f*(.7f+.3f*F);Q->Life=.3f;Q->Alpha=.95f;Q->FadeFrom=.4f;Q->Roll=R(0.f,360.f);
  }
  // Droplets: mostly along the blow, a few back out of the entry wound.
  const int32 Spray=FMath::Min(10+int32(12.f*F),28);
  for(int32 I=0;I<Spray;++I){
   const bool Back=I%2==0; // the struck side faces the player
   const FVector D=Back?Cone(-Dir,55.f):Cone(Dir+FVector(0.f,0.f,.18f),30.f);
   FParticle* Q=Take(PBlot,Red);
   if(!Q)break;
   Q->Shape=EShape::Billboard;Q->Pos=Back?Pos-Dir*R(26.f,34.f):Pos+Dir*R(20.f,30.f);
   Q->Vel=D*R(260.f,720.f)*(Back?.45f:.75f+.35f*F);
   Q->Gravity=980.f;Q->Drag=.35f;Q->Size0=R(3.f,5.5f);Q->Size1=Q->Size0*.8f;Q->Life=R(.7f,1.3f);
   Q->Alpha=.95f;Q->FadeFrom=.92f;Q->Roll=R(0.f,360.f);Q->FloorZ=Floor;Q->Land=Rand.FRand()<.75f;
  }
  // Floor: a splat under and in front of the victim, plus a streak along the blow.
  const FVector Along=FVector(Dir.X,Dir.Y,0.f).GetSafeNormal();
  const FVector GroundP=FVector(Pos.X,Pos.Y,Floor)+Along*R(25.f,70.f)*F;
  Stain(PStain,GroundP,FVector::UpVector,R(52.f,78.f)*(.7f+.3f*F),55.f,.92f,1.f,Dark);
  if(!Along.IsNearlyZero()){
   const float Yaw=FMath::RadiansToDegrees(FMath::Atan2(Along.Y,Along.X));
   Stain(PStreak,GroundP+Along*30.f,FVector::UpVector,R(70.f,105.f),45.f,.85f,1.f,Dark,Yaw+StreakRollDeg);
  }
  // Wall behind the victim, when the scene answers a trace.
  FVector WP,WN;
  const float Reach=190.f*(.7f+.3f*F);
  if(Trace(Pos,Pos+Dir*Reach,WP,WN)&&FVector::DotProduct(WN,Dir)<-.2f){
   const float Near=1.f-FMath::Clamp(FVector::Dist(Pos,WP)/Reach,0.f,1.f)*.5f;
   Stain(PStain,WP,WN,R(55.f,80.f)*Near*(.7f+.3f*F),60.f,.95f,1.f,Dark);
   Stain(PDrop,WP+WN*.1f,WN,R(28.f,40.f)*Near,60.f,.9f,1.f,Red);
   Stain(PStreak,WP+WN*.2f-FVector(0.f,0.f,22.f*Near),WN,R(55.f,80.f)*Near,50.f,.8f,1.f,Dark,R(75.f,105.f));
  }
 }

 // Pool under a body at rest. Old: it lay there before the scene was shown,
 // so the pool is already full. At = a point of the body, UE cm.
 bool Rest(const FVector& At,bool Old){
  if(!Loaded||!MasterVisible||!Decals)return false;
  if(FVector::DistSquared(At,CamAt)>FMath::Square(double(HitRangeCm)))return false;
  MakeSolid(MAX_int32);
  FVector Hit,N;
  UStaticMeshComponent* On=nullptr;
  if(!Surface(At+FVector(0.f,0.f,30.f),At-FVector(0.f,0.f,160.f),Hit,N,On)||N.Z<.6f)return true; // no floor: try no more
  const bool Dark=IsUndead(FindBody(At,BigBodies()?300.f:130.f));
  if(!BodyPool(Hit,N,R(135.f,180.f),Old?.4f:8.f,Dark,On))return true;
  if(Old)for(int32 I=0;I<3;++I){
   const FVector Side=Cone(FVector::ForwardVector,180.f).GetSafeNormal2D();
   Lay(Hit+Side*R(60.f,120.f),N,Side,R(45.f,80.f),R(45.f,80.f),I%2?CDots:CSplat0+int32(Rand.FRand()<.5f),600.f,0.f,.1f,Dark,false,.97f,On);
  }
  return true;
 }
 // Soft dark puff (smoke of a burning body). Unlit sprite, so keep it dim.
 void Puff(const FVector& Pos,const FVector& Vel,float S0,float S1,float Life,float Alpha,const FLinearColor& Tint){
  if(!Loaded||!MasterVisible)return;
  Dust(Pos,Vel,S0,S1,Life,Alpha,Tint);
 }
 // Soot on the floor under a burnt body and on the body itself.
 void Soot(const FVector& At,float Size){
  if(!Loaded||!MasterVisible||!Decals)return;
  MakeSolid(MAX_int32);
  FVector Hit,N;
  UStaticMeshComponent* On=nullptr;
  if(!Surface(At+FVector(0.f,0.f,40.f),At-FVector(0.f,0.f,160.f),Hit,N,On)||N.Z<.45f){Hit=At-FVector(0.f,0.f,10.f);N=FVector::UpVector;On=nullptr;}
  if(UMeshComponent* Body=FindBody(At,150.f)){Body->SetReceivesDecals(true);Scorched.AddUnique(Body);}
  for(int32 I=0;I<2;++I){
   const int32 Slot=StainNext;
   Lay(Hit+(I?Cone(FVector::ForwardVector,180.f).GetSafeNormal2D()*Size*.22f:FVector::ZeroVector),N,Cone(FVector::ForwardVector,180.f),
       Size*(I?.7f:1.f),Size*(I?.6f:.9f),I?CPool1:CPool0,600.f,0.f,2.5f,false,false,.88f,On);
   if(!Stains.IsValidIndex(Slot))continue;
   if(auto* C=Stains[Slot].Comp.Get()){C->DecalSize.X=55.f;C->MarkRenderStateDirty();} // reaches over the body
   if(auto* M=Stains[Slot].Mid.Get()){
    M->SetVectorParameterValue(TEXT("Tint"),FLinearColor(.014f,.011f,.009f));
    M->SetScalarParameterValue(TEXT("Wet"),.92f);
   }
  }
 }

 // Blow stopped by a weapon or shield. Dir = direction of the blow.
 void Block(const FVector& Pos,const FVector& DirIn){
  if(!Loaded||!MasterVisible)return;
  FVector Dir=DirIn;if(!Dir.Normalize())Dir=FVector::ForwardVector;
  const FLinearColor Warm(1.f,.72f,.34f),Hot(1.f,.9f,.6f);
  Flash(Pos,34.f,Hot);Flash(Pos,16.f,Warm);
  for(int32 I=0;I<20;++I)
   Spark(Pos,Cone(-Dir+FVector(0.f,0.f,.25f),62.f),R(280.f,950.f),R(8.f,17.f),I%4==0?Hot:Warm);
 }

 // Weapon or foot against a surface. Normal = surface normal (towards the
 // viewer), Kick selects dust instead of weapon sparks.
 void Impact(const FVector& Pos,const FVector& NormalIn,EBloodSurface Surface,bool Kick=false,float Strength=1.f){
  if(!Loaded||!MasterVisible)return;
  FVector N=NormalIn;if(!N.Normalize())N=FVector::UpVector;
  const float S=FMath::Clamp(Strength,.3f,2.f);
  const FVector At=Pos+N*1.5f;
  if(Kick){
   const FLinearColor Tint=Surface==EBloodSurface::Wood?FLinearColor(.55f,.4f,.27f)
    :Surface==EBloodSurface::Dirt?FLinearColor(.48f,.4f,.31f):FLinearColor(.62f,.58f,.52f);
   const int32 N0=FMath::Min(6+int32(4.f*S),12);
   for(int32 I=0;I<N0;++I)
    Dust(At+Cone(N,70.f)*R(2.f,14.f),Cone(N+FVector(0.f,0.f,.2f),65.f)*R(30.f,130.f)*S,R(14.f,24.f),R(60.f,110.f)*(.8f+.2f*S),R(1.1f,1.9f),R(.3f,.45f),Tint);
   return;
  }
  const bool Metal=Surface==EBloodSurface::Metal,Stone=Surface==EBloodSurface::Stone;
  if(Metal||Stone){
   const FLinearColor Warm=Metal?FLinearColor(1.f,.68f,.3f):FLinearColor(1.f,.84f,.58f);
   Flash(At,Metal?30.f:20.f,Warm);
   const int32 Sparks=Metal?int32(18.f*S):int32(9.f*S);
   for(int32 I=0;I<FMath::Min(Sparks,30);++I)
    Spark(At,Cone(N+FVector(0.f,0.f,.15f),58.f),R(240.f,Metal?900.f:620.f),R(7.f,Metal?16.f:11.f),Warm);
   if(Stone){
    const FLinearColor Grey(.6f,.57f,.52f);
    for(int32 I=0;I<3;++I)Dust(At+Cone(N,50.f)*R(1.f,8.f),Cone(N,60.f)*R(20.f,70.f),R(8.f,14.f),R(26.f,46.f),R(.5f,.9f),R(.18f,.3f),Grey);
   }
  }else{
   const FLinearColor Wood(.58f,.43f,.3f);
   for(int32 I=0;I<3;++I)Dust(At+Cone(N,50.f)*R(1.f,6.f),Cone(N,60.f)*R(20.f,60.f),R(8.f,12.f),R(22.f,38.f),R(.45f,.8f),R(.18f,.28f),Wood);
  }
 }

 // Fireball of an env_explosion: a short flash and sparks. The smoke is AshenBursts.h.
 void Blast(const FVector& Pos,float Size,bool Fire){
  if(!Loaded||!MasterVisible)return;
  const FLinearColor Warm(1.f,.6f,.24f),Hot(1.f,.88f,.6f);
  if(Fire)for(int32 I=0;I<3;++I)if(FParticle* Q=Take(PFlash,I?Warm:Hot)){
   Q->Shape=EShape::Billboard;Q->Pos=Pos+Cone(FVector::UpVector,180.f)*Size*.12f*float(I);
   Q->Size0=Size*(.5f+.2f*I);Q->Size1=Size*(.9f+.3f*I);Q->Life=.14f+.09f*I;Q->Alpha=1.f;Q->FadeFrom=.15f;Q->Roll=R(0.f,360.f);
  }
  for(int32 I=0;I<26;++I)Spark(Pos,Cone(FVector::UpVector,100.f),R(300.f,1100.f),R(9.f,20.f),I%3?Warm:Hot);
 }

 // Source surfaceprop / material name (rock_surface, rusty_metal_02, wood_*) to a class.
 static EBloodSurface SurfaceFromName(const FString& Name){
  if(Name.Contains(TEXT("metal"))||Name.Contains(TEXT("iron"))||Name.Contains(TEXT("chain"))||Name.Contains(TEXT("grill")))return EBloodSurface::Metal;
  if(Name.Contains(TEXT("wood"))||Name.Contains(TEXT("plank"))||Name.Contains(TEXT("barrel"))||Name.Contains(TEXT("door"))||Name.Contains(TEXT("crate")))return EBloodSurface::Wood;
  if(Name.Contains(TEXT("dirt"))||Name.Contains(TEXT("mud"))||Name.Contains(TEXT("sand"))||Name.Contains(TEXT("soil")))return EBloodSurface::Dirt;
  return EBloodSurface::Stone;
 }

 void Tick(float Dt,const FVector& CameraPos){
  if(!Loaded||!MasterVisible)return;
  Dt=FMath::Clamp(Dt,0.f,.1f);
  if(Dt<=0.f)return;
  CamAt=CameraPos;
  if(Decals)TickDecals(Dt);
  if(AliveNow<=0)return;
  for(int32 I=0;I<Pools.Num();++I){
   FPool& Pool=Pools[I];
   auto* C=Pool.Comp.Get();
   if(!C)continue;
   bool Dirty=false;
   for(int32 S=0;S<Pool.Capacity;++S){
    FParticle& P=Particles[Pool.First+S];
    if(!P.Alive)continue;
    P.Age+=Dt;
    if(P.Age>=P.Life){Kill(P,C,S);Dirty=true;continue;}
    const float T=P.Age/P.Life;
    if(P.Shape!=EShape::Surface){
     P.Vel.Z-=P.Gravity*Dt;
     P.Vel*=FMath::Max(1.f-P.Drag*Dt,0.f);
     P.Pos+=P.Vel*Dt;
     P.Roll+=P.RollSpeed*Dt;
     // A droplet reaching the floor leaves a spatter there.
     if(P.Land&&P.Vel.Z<0.f&&P.Pos.Z<=P.FloorZ){
      const FVector At(P.Pos.X,P.Pos.Y,P.FloorZ);
      Kill(P,C,S);Dirty=true;
      Stain(PDrop,At,FVector::UpVector,R(8.f,15.f),40.f,.9f,1.f,FLinearColor(.28f,.22f,.22f));
      continue;
     }
    }
    float Alpha=P.Alpha*FMath::Clamp(P.Age/.04f,0.f,1.f)*(1.f-FMath::Clamp((T-P.FadeFrom)/FMath::Max(1.f-P.FadeFrom,.05f),0.f,1.f));
    float Size;
    if(P.Shape==EShape::Surface){
     const float G=P.GrowSec>0.f?FMath::Clamp(P.Age/P.GrowSec,0.f,1.f):1.f;
     Size=FMath::Lerp(P.Size0,P.Size1,1.f-(1.f-G)*(1.f-G));
     if(G>=1.f&&T<P.FadeFrom){ // settled: one final write, then nothing until the fade
      if(!P.Dirty)continue;
      P.Dirty=false;
     }else P.Dirty=true;
    }else Size=FMath::Lerp(P.Size0,P.Size1,T);
    FQuat Q;FVector Scale;
    if(P.Shape==EShape::Surface){
     const FQuat Base=FQuat::FindBetweenNormals(FVector::UpVector,P.Normal);
     Q=FQuat(P.Normal,FMath::DegreesToRadians(P.Roll))*Base;
     Scale=FVector(Size/100.f,Size/100.f*P.Aspect,1.f);
    }else{
     FVector ToCam=CameraPos-P.Pos;
     if(ToCam.SizeSquared()<1.f)continue;
     ToCam.Normalize();
     if(P.Shape==EShape::Streak){
      FVector Along=P.Vel-ToCam*FVector::DotProduct(P.Vel,ToCam);
      if(!Along.Normalize())Along=FVector::UpVector;
      const FQuat Face=FRotationMatrix::MakeFromYZ(Along,ToCam).ToQuat();
      Q=Face*FQuat(FVector::UpVector,FMath::DegreesToRadians(StreakRollDeg));
      Scale=FVector(Size*P.Aspect/100.f,Size/100.f,1.f);
     }else{
      const FQuat Face=FQuat::FindBetweenNormals(FVector::UpVector,ToCam);
      Q=FQuat(ToCam,FMath::DegreesToRadians(P.Roll))*Face;
      Scale=FVector(Size/100.f,Size/100.f*P.Aspect,1.f);
     }
    }
    C->UpdateInstanceTransform(S,FTransform(Q,P.Pos,Scale),false,false);
    C->SetCustomDataValue(S,0,Alpha,false);
    Dirty=true;
   }
   if(Dirty&&!InstanceUpdates)C->MarkRenderStateDirty();
  }
 }
};

} // namespace Ashen
