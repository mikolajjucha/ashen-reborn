// Player collision of the active map, from Private/Collision/<Map>.bin
// (Tools/world_collision.py: BSP brushes of MASK_PLAYERSOLID, displacements,
// static props, water, ladders, moving brush/prop entities). Off unless
// RB_UE_WORLD=1. Own object type: every response is Ignore and queries are
// object-type only, so nothing that exists today can touch or hit it.
#pragma once

#include "CoreMinimal.h"
#include "AshenMaps.h"
#include "AshenMoveWorld.h"
#include "Async/Async.h"
#include "Engine/World.h"
#include "GameFramework/Actor.h"
#include "HAL/PlatformMemory.h"
#include "HAL/PlatformMisc.h"
#include "Misc/FileHelper.h"
#include "ProceduralMeshComponent.h"
#include "Serialization/MemoryReader.h"

namespace Ashen {

class FWorldCollision {
public:
 // 15..17 belong to AshenDebris.h.
 static constexpr ECollisionChannel Channel=ECC_GameTraceChannel14;
 static int MoveMode(){
  static const FString Mode=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_UE_MOVE"));
  static const bool CanLead=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_MANUAL_L00"))==TEXT("1")&&
   FPlatformMisc::GetEnvironmentVariable(TEXT("RB_MOVE_EXACT"))!=TEXT("0")&&
   FPlatformMisc::GetEnvironmentVariable(TEXT("RB_MOVE_OBJECTS"))!=TEXT("0");
  return Mode==TEXT("1")?1:Mode==TEXT("2")?(CanLead?2:1):0;
 }
 static bool Enabled(){
  static const bool On=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_UE_WORLD"))==TEXT("1");
  return On||MoveMode()!=0;
 }
 // Source units -> UE cm, as Game() in Ashen02.cpp.
 static FVector Pos(const FVector& S){return FVector(S.X-1408.,320.-S.Y,S.Z+416.)*2.54;}
 static FVector Local(const FVector& S){return FVector(S.X,-S.Y,S.Z)*2.54;}
 // Source AngleMatrix (pitch, yaw, roll) mirrored in Y on both sides.
 static FQuat Rotation(const FVector& Angles){
  const double P=FMath::DegreesToRadians(Angles.X),Y=FMath::DegreesToRadians(Angles.Y),R=FMath::DegreesToRadians(Angles.Z);
  const double SP=FMath::Sin(P),CP=FMath::Cos(P),SY=FMath::Sin(Y),CY=FMath::Cos(Y),SR=FMath::Sin(R),CR=FMath::Cos(R);
  const FVector AX(CP*CY,-CP*SY,-SP);
  const FVector AY(-(SP*SR*CY-CR*SY),SP*SR*SY+CR*CY,-SR*CP);
  const FVector AZ(SP*CR*CY+SR*SY,-(SP*CR*SY-SR*CY),CR*CP);
  return FQuat(FMatrix(AX,AY,AZ,FVector::ZeroVector));
 }

 struct FFace {FVector N;double D=0.;uint16 Surface=0;};       // Source units
 struct FBrush {FBox Box=FBox(ForceInit);TArray<FVector> Verts;TArray<FFace> Faces;uint32 Contents=0;uint8 Kind=0;};
 struct FMesh {uint16 Surface=0;FBox Box=FBox(ForceInit);TArray<FVector> Verts;TArray<int32> Tris;};
 struct FLadder {FVector Bottom,Top;uint32 Entity=0;};           // Source units
 struct FEntity {
  uint32 Number=0,HammerId=0;FString Class,Name,Model;FVector Origin,Angles;uint16 Flags=0;
  TArray<FBrush> Brushes;TWeakObjectPtr<UProceduralMeshComponent> Body;
 };
 struct FData {
  TArray<FString> Surfaces;TArray<FBrush> Solid,Water;TArray<FMesh> Meshes;
  TArray<FLadder> Ladders;TArray<FVector> Dismounts;TArray<FEntity> Entities;
 };

 // Every frame: the collision of the shown map exists, of no other.
 void Tick(UWorld* W,const FString& Base,uint32 Map,bool Active){
  if(!Enabled()||!Active||!W)return;
  if(MoveMode()){TickMovement(Base,Map);return;}
  if(Map==Loaded&&!Root.IsStale())return;   // a load of a save keeps the bodies
  Release();
  Loaded=Map;            // also on failure: do not retry every frame
  Load(W,Base,MapName(Map));
 }
 // In F11 only the player asks about this data. Build its static index
 // instead of cooking thousands of Chaos bodies on the game thread. Standalone
 // F10 and its explicit Load/Release API still use the channel-14 scene.
 bool MovementReady(uint32 Map)const{return Loaded==Map&&Movement.IsValid();}
 AshenMotion::Hit SweepPlayer(AshenMotion::Vec A,AshenMotion::Vec B,AshenMotion::Hull Hull)const{
  check(Movement.IsValid());
  return Movement->SweepPlayer(A,B,Hull);
 }
 // EN01 visibility alone does not mean collision. A probable break can
 // disable the legacy shape, but only the direct RB01 sample knows solidity.
 void MoveEntity(int32 Number,const float* V,uint16 State){
  if(Number<=0||!(State&3u)||!Movement)return;
  Movement->MoveEntity(uint32(Number),0,{V[0],V[1],V[2]},{V[3],V[4],V[5]},(State&2u)!=0);
 }
 AshenMotion::World::Motion UpdateObjects(const AshenMove::Step& P,const AshenMove::Objects* Objects){
  return Movement->update(P,Objects);
 }
 void ShutdownMovement(){if(Job.IsValid())Job.Wait();}
 void Release(){
  Movement.Reset();
  if(AActor* A=Root.Get())A->Destroy();
  Root.Reset();Data=FData();Loaded=MAX_uint32;
 }
 const FData& Get() const{return Data;}
 bool Ready() const{return Root.IsValid();}

 // Reads and builds the bodies; Release() first when something was loaded.
 bool Load(UWorld* W,const FString& Base,const TCHAR* Map){
  const double T0=FPlatformTime::Seconds();
  const uint64 M0=FPlatformMemory::GetStats().UsedPhysical;
  TArray<uint8> Bytes;
  if(!FFileHelper::LoadFileToArray(Bytes,*(Base/TEXT("Collision")/Map+TEXT(".bin"))))return false;
  if(!Read(Bytes,Data)){UE_LOG(LogTemp,Warning,TEXT("AshenWorldCollision %s: zepsuty plik"),Map);Data=FData();return false;}
  AActor* A=W->SpawnActor<AActor>();
  if(!A)return false;
  auto* Scene=NewObject<USceneComponent>(A);A->SetRootComponent(Scene);Scene->RegisterComponent();
  Root=A;
  // One body per 1024 u square: the broad phase skips what is far away.
  TMap<FIntPoint,TArray<TArray<FVector>>> Cells;
  auto Cell=[](const FBox& B){const FVector C=B.GetCenter();return FIntPoint(FMath::FloorToInt(C.X/1024.),FMath::FloorToInt(C.Y/1024.));};
  for(const FBrush& B:Data.Solid){
   TArray<FVector>& P=Cells.FindOrAdd(Cell(B.Box)).AddDefaulted_GetRef();
   P.Reserve(B.Verts.Num());
   for(const FVector& V:B.Verts)P.Add(Pos(V));
  }
  for(auto& Pair:Cells)Convexes(A,Pair.Value,FTransform::Identity);
  // One mesh per displacement: a mesh merged per square reported overlaps in empty air.
  for(const FMesh& M:Data.Meshes){
   TArray<FVector> P;TArray<int32> I;
   P.Reserve(M.Verts.Num());
   for(const FVector& V:M.Verts)P.Add(Pos(V));
   // The mirrored axis turns the triangles inside out.
   for(int32 K=0;K+2<M.Tris.Num();K+=3){I.Add(M.Tris[K]);I.Add(M.Tris[K+2]);I.Add(M.Tris[K+1]);}
   if(I.IsEmpty())continue;
   auto* C=Component(A,true,FTransform::Identity);
   C->CreateMeshSection(0,P,I,{},{},TArray<FColor>(),{},true);
  }
  for(FEntity& E:Data.Entities){
   if(E.Brushes.IsEmpty()||E.Class==TEXT("func_water_analog"))continue;
   TArray<TArray<FVector>> P;
   for(const FBrush& B:E.Brushes){
    TArray<FVector>& Q=P.AddDefaulted_GetRef();
    for(const FVector& V:B.Verts)Q.Add(Local(V));
   }
   UProceduralMeshComponent* C=Convexes(A,P,FTransform(Rotation(E.Angles),Pos(E.Origin)));
   E.Body=C;
   if(E.Flags&1)C->SetCollisionEnabled(ECollisionEnabled::NoCollision);
  }
  BuildMs=(FPlatformTime::Seconds()-T0)*1000.;
  BuildBytes=int64(FPlatformMemory::GetStats().UsedPhysical)-int64(M0);
  UE_LOG(LogTemp,Display,TEXT("AshenWorldCollision %s: brył %d, disp %d, encji %d, plik %.0f KiB, %.0f ms, pamięć %.1f MiB"),
   Map,Data.Solid.Num(),Data.Meshes.Num(),Data.Entities.Num(),Bytes.Num()/1024.,BuildMs,BuildBytes/1048576.);
  return true;
 }
 double BuildMs=0.;int64 BuildBytes=0;

 // Player hull from feet to feet, in Source units. Half 16x16x36, ducked 25.
 // The sides are 1/32 unit in: Source keeps that far from walls (DIST_EPSILON),
 // and an exact touch would otherwise count as being inside.
 bool SweepPlayer(const UWorld* W,const FVector& From,const FVector& To,bool Ducked,FHitResult& Hit) const{
  const double H=Ducked?25.:36.;
  FCollisionQueryParams Query(SCENE_QUERY_STAT(AshenWorldCollision),false);
  return W->SweepSingleByObjectType(Hit,Pos(From+FVector(0,0,H)),Pos(To+FVector(0,0,H)),FQuat::Identity,
   FCollisionObjectQueryParams(Channel),FCollisionShape::MakeBox(FVector(15.96875,15.96875,H)*2.54),Query);
 }
 // Surface property ($surfaceprop) under a hit: the face that contains the
 // point and looks the same way. NAME_None when nothing fits.
 FName SurfaceAt(const FVector& ImpactPoint,const FVector& Normal) const{
  const FVector S(ImpactPoint.X/2.54+1408.,320.-ImpactPoint.Y/2.54,ImpactPoint.Z/2.54-416.);
  const FVector N(Normal.X,-Normal.Y,Normal.Z);
  double Best=2.;int32 Surface=INDEX_NONE;
  auto Faces=[&](const FBrush& B,const FVector& Point,const FVector& Direction){
   if(!B.Box.ExpandBy(1.).IsInside(Point))return;
   for(const FFace& F:B.Faces){
    const double Off=FMath::Abs(FVector::DotProduct(F.N,Point)-F.D);
    if(Off<Best&&FVector::DotProduct(F.N,Direction)>0.99){Best=Off;Surface=F.Surface;}
   }
  };
  for(const FBrush& B:Data.Solid)Faces(B,S,N);
  for(const FEntity& E:Data.Entities){
   const auto* C=E.Body.Get();
   if(!C||C->GetCollisionEnabled()==ECollisionEnabled::NoCollision)continue;
   const FTransform& At=C->GetComponentTransform();
   const FVector L=At.InverseTransformPosition(ImpactPoint),LN=At.InverseTransformVectorNoScale(Normal);
   for(const FBrush& B:E.Brushes)Faces(B,FVector(L.X,-L.Y,L.Z)/2.54,FVector(LN.X,-LN.Y,LN.Z));
  }
  for(const FMesh& M:Data.Meshes){
   if(!M.Box.ExpandBy(1.).IsInside(S))continue;
   for(int32 K=0;K+2<M.Tris.Num();K+=3){
    const FVector& A=M.Verts[M.Tris[K]];
    const FVector Closest=FMath::ClosestPointOnTriangleToPoint(S,A,M.Verts[M.Tris[K+1]],M.Verts[M.Tris[K+2]]);
    const double Off=FVector::Dist(Closest,S);
    if(Off<Best){Best=Off;Surface=M.Surface;}
   }
  }
  return Data.Surfaces.IsValidIndex(Surface)?FName(*Data.Surfaces[Surface]):NAME_None;
 }
 // Zones, Source units.
 bool InWater(const FVector& S) const{
  auto Inside=[](const FBrush& B,const FVector& P){
   if(!B.Box.IsInside(P))return false;
   for(const FFace& F:B.Faces)if(FVector::DotProduct(F.N,P)>F.D)return false;
   return true;
  };
  for(const FBrush& B:Data.Water)if(Inside(B,S))return true;
  for(const FEntity& E:Data.Entities)if(E.Class==TEXT("func_water_analog")){
   const FVector P=S-E.Origin;
   for(const FBrush& B:E.Brushes)if(Inside(B,P))return true;
  }
  return false;
 }
 // Within a hull width of a func_useableladder line.
 const FLadder* LadderAt(const FVector& Feet) const{
  for(const FLadder& L:Data.Ladders){
   const FVector Q=FMath::ClosestPointOnSegment(Feet,L.Bottom,L.Top);
   if(FVector::Dist2D(Feet,Q)<24.&&FMath::Abs(Feet.Z-Q.Z)<8.)return &L;
  }
  return nullptr;
 }
 // Source knows where doors and lifts are: F11 drives them through these.
 FEntity* Entity(uint32 Number){return Data.Entities.FindByPredicate([Number](const FEntity& E){return E.Number==Number;});}
 const FEntity* EntityOf(const UPrimitiveComponent* C) const{
  return C?Data.Entities.FindByPredicate([C](const FEntity& E){return E.Body.Get()==C;}):nullptr;
 }
 static void MoveEntity(FEntity& E,const FVector& Origin,const FVector& Angles,bool Solid){
  E.Origin=Origin;E.Angles=Angles;
  if(auto* C=E.Body.Get()){
   C->SetWorldLocationAndRotation(Pos(Origin),Rotation(Angles),false,nullptr,ETeleportType::TeleportPhysics);
   C->SetCollisionEnabled(Solid?ECollisionEnabled::QueryOnly:ECollisionEnabled::NoCollision);
  }
 }

 static bool Read(const TArray<uint8>& Bytes,FData& D){
  FMemoryReader Ar(Bytes);
  if(Value<uint32>(Ar)!=0x31435741u||Value<uint32>(Ar)!=1u)return false;      // AWC1
  for(uint16 I=0,N=Value<uint16>(Ar);I<N&&!Ar.IsError();++I)D.Surfaces.Add(String(Ar));
  if(!Brushes(Ar,D.Solid,Value<uint32>(Ar))||!Brushes(Ar,D.Water,Value<uint32>(Ar)))return false;
  for(uint32 I=0,N=Value<uint32>(Ar);I<N&&!Ar.IsError();++I){
   FMesh& M=D.Meshes.AddDefaulted_GetRef();
   M.Surface=Value<uint16>(Ar);
   const uint32 NV=Value<uint32>(Ar);
   if(NV>65536u)return false;
   for(uint32 K=0;K<NV;++K){M.Verts.Add(Vector(Ar));M.Box+=M.Verts.Last();}
   const uint32 NT=Value<uint32>(Ar);
   if(NT>262144u)return false;
   for(uint32 K=0;K<NT*3u;++K){
    const uint16 Index=Value<uint16>(Ar);
    if(Index>=NV)return false;
    M.Tris.Add(Index);
   }
  }
  for(uint32 I=0,N=Value<uint32>(Ar);I<N&&!Ar.IsError();++I){
   FLadder L;L.Bottom=Vector(Ar);L.Top=Vector(Ar);L.Entity=Value<uint32>(Ar);
   if(L.Bottom.Z>L.Top.Z)Swap(L.Bottom,L.Top);
   D.Ladders.Add(L);
  }
  for(uint32 I=0,N=Value<uint32>(Ar);I<N&&!Ar.IsError();++I)D.Dismounts.Add(Vector(Ar));
  for(uint32 I=0,N=Value<uint32>(Ar);I<N&&!Ar.IsError();++I){
   FEntity& E=D.Entities.AddDefaulted_GetRef();
   E.Number=Value<uint32>(Ar);E.HammerId=Value<uint32>(Ar);
   E.Class=String(Ar);E.Name=String(Ar);E.Model=String(Ar);
   E.Origin=Vector(Ar);E.Angles=Vector(Ar);E.Flags=Value<uint16>(Ar);
   if(!Brushes(Ar,E.Brushes,Value<uint16>(Ar)))return false;
  }
  return !Ar.IsError()&&Ar.AtEnd();
 }

private:
 using FIndex=TUniquePtr<AshenMotion::World>;
 TFuture<FIndex> Job;
 FIndex Movement;
 uint32 Building=MAX_uint32;
 void TickMovement(const FString& Base,uint32 Map){
  if(Job.IsValid()){
   if(!Job.IsReady())return;
   Movement=Job.Consume();
   Loaded=Building;
  }
  if(Map==Loaded)return;
  Building=Map;
  const FString Name=MapName(Map),Path=Base/TEXT("Collision")/Name+TEXT(".bin");
  Job=Async(EAsyncExecution::ThreadPool,[Name,Path,Previous=MoveTemp(Movement)]()mutable->FIndex{
   Previous.Reset();
   const double Start=FPlatformTime::Seconds();
   TArray<uint8> Bytes;
   auto Index=MakeUnique<AshenMotion::World>();
   if(!FFileHelper::LoadFileToArray(Bytes,*Path)||!Index->read(Bytes.GetData(),Bytes.Num())){
    UE_LOG(LogTemp,Warning,TEXT("AshenWorldCollision %s F11: brak lub błąd danych, prowadzi Source"),*Name);
    return {};
   }
   UE_LOG(LogTemp,Display,TEXT("AshenWorldCollision %s F11 async %.2f ms"),*Name,(FPlatformTime::Seconds()-Start)*1000.);
   return Index;
  });
 }
 FData Data;
 TWeakObjectPtr<AActor> Root;
 uint32 Loaded=MAX_uint32;

 template<class T> static T Value(FMemoryReader& Ar){T V{};Ar.Serialize(&V,sizeof(T));return V;}
 static FVector Vector(FMemoryReader& Ar){
  const float X=Value<float>(Ar),Y=Value<float>(Ar),Z=Value<float>(Ar);
  return FVector(X,Y,Z);
 }
 static FString String(FMemoryReader& Ar){
  const uint16 N=Value<uint16>(Ar);
  TArray<ANSICHAR> B;B.SetNumZeroed(N+1);
  Ar.Serialize(B.GetData(),N);
  return FString(UTF8_TO_TCHAR(B.GetData()));
 }
 static bool Brushes(FMemoryReader& Ar,TArray<FBrush>& Out,uint32 Count){
  if(Count>200000u)return false;
  Out.Reserve(Count);
  for(uint32 I=0;I<Count&&!Ar.IsError();++I){
   FBrush& B=Out.AddDefaulted_GetRef();
   B.Kind=Value<uint8>(Ar);B.Contents=Value<uint32>(Ar);
   const uint16 NV=Value<uint16>(Ar);
   for(uint16 K=0;K<NV;++K){B.Verts.Add(Vector(Ar));B.Box+=B.Verts.Last();}
   const uint16 NF=Value<uint16>(Ar);
   for(uint16 K=0;K<NF&&!Ar.IsError();++K){
    FFace F;F.N=Vector(Ar);F.D=Value<float>(Ar);F.Surface=Value<uint16>(Ar);
    for(uint8 J=0,M=Value<uint8>(Ar);J<M;++J)Value<uint16>(Ar);     // polygon: the vertices are enough here
    B.Faces.Add(F);
   }
  }
  return !Ar.IsError();
 }
 static UProceduralMeshComponent* Component(AActor* A,bool Complex,const FTransform& At){
  auto* C=NewObject<UProceduralMeshComponent>(A);
  C->SetVisibility(false);C->SetCastShadow(false);
  C->bUseComplexAsSimpleCollision=Complex;
  C->SetCollisionEnabled(ECollisionEnabled::QueryOnly);
  C->SetCollisionObjectType(Channel);C->SetCollisionResponseToAllChannels(ECR_Ignore);
  C->SetGenerateOverlapEvents(false);C->SetCanEverAffectNavigation(false);
  C->SetupAttachment(A->GetRootComponent());
  C->SetWorldTransform(At);
  C->RegisterComponent();
  return C;
 }
 static UProceduralMeshComponent* Convexes(AActor* A,const TArray<TArray<FVector>>& Meshes,const FTransform& At){
  auto* C=Component(A,false,At);
  C->SetCollisionConvexMeshes(Meshes);
  return C;
 }
};

} // namespace Ashen
