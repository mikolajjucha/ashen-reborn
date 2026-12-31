#pragma once

#include "CoreMinimal.h"
#include "Components/InstancedStaticMeshComponent.h"
#include "CollisionQueryParams.h"
#include "Engine/StaticMesh.h"
#include "Engine/World.h"
#include "GameFramework/Actor.h"
#include "Materials/MaterialInterface.h"
#include "Misc/FileHelper.h"
#include "Serialization/JsonSerializer.h"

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
// Tick and the spawners never allocate. Per-instance custom data: 0 = alpha,
// 1..3 = tint. Units are UE cm, Dir/Normal are UE-space unit vectors.
enum class EBloodSurface:uint8{Stone,Metal,Wood,Dirt};

class FBlood {
 enum EPool:int32{PBlot,PDrop,PMist,PStreak,PStain,PSpark,PFlash,PDust,PoolCount};
 enum class EShape:uint8{Billboard,Streak,Surface};
 struct FPoolDef{const TCHAR* Key;int32 Capacity;};
 static constexpr FPoolDef Defs[PoolCount]={
  {TEXT("blood_blot"),160},{TEXT("blood_drop"),64},{TEXT("blood_mist"),24},{TEXT("blood_streak"),40},
  {TEXT("blood_stain"),40},{TEXT("spark"),128},{TEXT("spark_flash"),12},{TEXT("dust"),48}};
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
  if(!W->LineTraceSingleByChannel(H,A,B,ECC_Visibility,Params)||!H.bBlockingHit)return false;
  OutPoint=H.ImpactPoint;OutNormal=H.ImpactNormal.GetSafeNormal();
  return true;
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

public:
 bool IsLoaded() const{return Loaded;}
 int32 AliveCount() const{return AliveNow;}
 int32 PoolCapacity() const{int32 N=0;for(const FPool& P:Pools)N+=P.Capacity;return N;}
 int32 PoolCountLoaded() const{int32 N=0;for(const FPool& P:Pools)N+=P.Capacity>0?1:0;return N;}

 void Load(UWorld* W,const FString& Base){
  if(Loaded||!W)return;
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
 }

 void Show(bool Visible){
  if(MasterVisible&&!Visible)Reset();
  MasterVisible=Visible;
  for(FPool& P:Pools)if(auto* C=P.Comp.Get())C->SetVisibility(Visible);
 }
 void Reset(){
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
  const int32 Drops=FMath::Min(10+int32(12.f*F),28);
  for(int32 I=0;I<Drops;++I){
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

 // Source surfaceprop / material name (rock_surface, rusty_metal_02, wood_*) to a class.
 static EBloodSurface SurfaceFromName(const FString& Name){
  if(Name.Contains(TEXT("metal"))||Name.Contains(TEXT("iron"))||Name.Contains(TEXT("chain"))||Name.Contains(TEXT("grill")))return EBloodSurface::Metal;
  if(Name.Contains(TEXT("wood"))||Name.Contains(TEXT("plank"))||Name.Contains(TEXT("barrel"))||Name.Contains(TEXT("door"))||Name.Contains(TEXT("crate")))return EBloodSurface::Wood;
  if(Name.Contains(TEXT("dirt"))||Name.Contains(TEXT("mud"))||Name.Contains(TEXT("sand"))||Name.Contains(TEXT("soil")))return EBloodSurface::Dirt;
  return EBloodSurface::Stone;
 }

 void Tick(float Dt,const FVector& CameraPos){
  if(!Loaded||!MasterVisible||AliveNow<=0)return;
  Dt=FMath::Clamp(Dt,0.f,.1f);
  if(Dt<=0.f)return;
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
   if(Dirty)C->MarkRenderStateDirty();
  }
 }
};

} // namespace Ashen
