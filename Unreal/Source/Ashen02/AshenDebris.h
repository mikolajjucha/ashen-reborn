#pragma once

#include "CoreMinimal.h"
#include "Components/StaticMeshComponent.h"
#include "Engine/StaticMesh.h"
#include "Engine/StaticMeshActor.h"
#include "EngineUtils.h"
#include "Materials/MaterialInterface.h"
#include "MeshDescription.h"
#include "PhysicalMaterials/PhysicalMaterial.h"
#include "PhysicsEngine/BodySetup.h"
#include "CollisionQueryParams.h"
#include "Engine/HitResult.h"
#include "Engine/World.h"
#include "HAL/FileManager.h"
#include "Misc/FileHelper.h"
#include "Misc/Paths.h"
#include "ProceduralMeshComponent.h"
#include "Serialization/MemoryReader.h"
#include "Serialization/MemoryWriter.h"
#include "StaticMeshResources.h"
#include "UObject/StrongObjectPtr.h"

namespace Ashen {

// Rigid bodies for broken pieces (AshenEntities.h). Everything lives on private
// collision channels and ignores every other one: scene traces, the camera and
// the player never see it. Pieces collide with the scene and with standing props,
// not with each other. RB_DEBRIS=0 returns to the old flat-floor motion.
class FDebris {
 static constexpr ECollisionChannel PieceChannel=ECC_GameTraceChannel15,PropChannel=ECC_GameTraceChannel16;
 static ECollisionChannel GroundChannel(uint32 Map){return Map?ECC_GameTraceChannel18:ECC_GameTraceChannel17;}
 // Hidden=no collision. Props also move, so what rests on them must wake up.
 struct FSolid {TWeakObjectPtr<AStaticMeshActor> Actor;FVector At=FVector::ZeroVector;bool Solid=false;double Ignore=0.;};
 TArray<FSolid> Ground[2],Props;
 TStrongObjectPtr<UPhysicalMaterial> Surface;
 TMap<uint32,TStrongObjectPtr<UPhysicalMaterial>> Surfaces;
 TSet<UStaticMesh*> Cooked;
 // Bodies point straight into the setup they were made from, so a replaced one stays.
 TArray<TStrongObjectPtr<UBodySetup>> Replaced;
 // Not ready yet: 0/1 scene of that map, 2 prop. Tried again in Tick.
 struct FLate {TWeakObjectPtr<AStaticMeshActor> Actor;uint32 Kind=0;};
 TArray<FLate> Late;
 double NextGround=0.,NextLate=0.;
 int32 Rooms=0,Faces=0,CacheHits=0;
 bool On=false,CacheOn=true;
 TSet<TWeakObjectPtr<AStaticMeshActor>> SeenSolids;

 struct FRoomMesh {
  FVector3f BoxMin=FVector3f::ZeroVector,BoxMax=FVector3f::ZeroVector;
  TArray<FVector3f> Verts;
  TArray<int32> Indices;
 };
 TMap<FString,FRoomMesh> RoomCache[2];
 bool RoomCacheLoaded[2]={false,false},RoomCacheDirty[2]={false,false};

 struct FSolidsItem {TWeakObjectPtr<AStaticMeshActor> Actor;uint32 Kind=0;};
 struct FSolidsJob {
  TWeakObjectPtr<UWorld> World;
  TArray<FSolidsItem> Queue;
  int32 Cursor=0;
  double WorkMs=0.;
  uint32 MapMask=0;
  bool Active=false;
 } Job;

 static FString RoomCachePath(uint32 Map){
  return FPaths::ProjectSavedDir()/TEXT("AshenCache")/FString::Printf(TEXT("debris_rooms_m%u.bin"),Map);
 }
 void LoadRoomCache(uint32 Map){
  if(!CacheOn||Map>1||RoomCacheLoaded[Map])return;
  RoomCacheLoaded[Map]=true;
  TArray<uint8> Bytes;
  if(!FFileHelper::LoadFileToArray(Bytes,*RoomCachePath(Map)))return;
  FMemoryReader Ar(Bytes,true);
  uint32 Magic=0,Ver=0;int32 Count=0;
  Ar<<Magic<<Ver<<Count;
  if(Ar.IsError()||Magic!=0x31524244u||Ver!=1u||Count<0||Count>4096)return;
  for(int32 I=0;I<Count;++I){
   FString Key;FRoomMesh Entry;
   Ar<<Key<<Entry.BoxMin<<Entry.BoxMax<<Entry.Verts<<Entry.Indices;
   if(Ar.IsError())break;
   RoomCache[Map].Add(MoveTemp(Key),MoveTemp(Entry));
  }
 }
 void SaveRoomCache(uint32 Map){
  if(!CacheOn||Map>1||!RoomCacheDirty[Map])return;
  RoomCacheDirty[Map]=false;
  const FString Path=RoomCachePath(Map);
  IFileManager::Get().MakeDirectory(*FPaths::GetPath(Path),true);
  TArray<uint8> Bytes;
  FMemoryWriter Ar(Bytes,true);
  uint32 Magic=0x31524244u,Ver=1u;int32 Count=RoomCache[Map].Num();
  Ar<<Magic<<Ver<<Count;
  for(auto& Pair:RoomCache[Map]){
   Ar<<Pair.Key<<Pair.Value.BoxMin<<Pair.Value.BoxMax<<Pair.Value.Verts<<Pair.Value.Indices;
  }
  const FString Tmp=Path+TEXT(".tmp");
  if(FFileHelper::SaveArrayToFile(Bytes,*Tmp))IFileManager::Get().Move(*Path,*Tmp,true,true);
 }
 static int32 SpawnRoomSection(UWorld* W,const AStaticMeshActor* A,const TArray<FVector>& P,const TArray<int32>& Index,uint32 Map){
  if(P.IsEmpty()||Index.IsEmpty())return 0;
  auto* Body=W->SpawnActor<AActor>();
  if(!Body)return 0;
  auto* C=NewObject<UProceduralMeshComponent>(Body);
  Body->SetRootComponent(C);
  C->SetVisibility(false);C->SetCastShadow(false);C->bUseComplexAsSimpleCollision=true;
  Channel(C,GroundChannel(Map));C->SetCollisionEnabled(ECollisionEnabled::QueryAndPhysics);
  C->SetWorldTransform(A->GetActorTransform());
  C->CreateMeshSection(0,P,Index,{},{},TArray<FColor>(),{},true);
  C->RegisterComponent();
  return Index.Num()/3;
 }

 // While the actor's own switch is off, the component ignores NoCollision and
 // would come back solid. So the actor goes first.
 static void Channel(UPrimitiveComponent* C,ECollisionChannel Type){
  C->GetOwner()->SetActorEnableCollision(true);
  C->SetCollisionEnabled(ECollisionEnabled::NoCollision);
  C->SetGenerateOverlapEvents(false);C->SetCanEverAffectNavigation(false);
  C->SetCollisionObjectType(Type);C->SetCollisionResponseToAllChannels(ECR_Ignore);
  C->SetCollisionResponseToChannel(PieceChannel,ECR_Block);
 }
 // The triangles of the mesh itself; nothing is saved to the asset. Imported
 // sectors also carry one convex hull around whole rooms, which must go. Other
 // actors share the mesh, so its setup is replaced, never emptied in place.
 bool Triangles(UStaticMesh* M){
  bool Done=false;Cooked.Add(M,&Done);
  UBodySetup* B=M->GetBodySetup();
  if(!Done){
   if(B){Replaced.Emplace(B);M->SetBodySetup(nullptr);}
   M->CreateBodySetup();B=M->GetBodySetup();
   B->CollisionTraceFlag=CTF_UseComplexAsSimple;B->bNeverNeedsCookedCollisionData=false;
  }else if(!B||!B->TriMeshGeometries.IsEmpty())return B!=nullptr;
  else B->InvalidatePhysicsData();
  // Emptied geometry has its own fixed cache key, so it is cooked only once.
  B->BodySetupGuid=FGuid::NewDeterministicGuid(M->GetPathName(),2);
  B->CreatePhysicsMeshes();
  return !B->TriMeshGeometries.IsEmpty();
 }
 // Rooms: the collision of a Nanite mesh comes from its simplified fallback,
 // which loses whole walls. Rebuild it from the source triangles, unseen.
 int32 Room(UWorld* W,const AStaticMeshActor* A,UStaticMesh* KeyMesh,UStaticMesh* SourceMesh,uint32 Map,bool& OutHit){
  OutHit=false;
  const FString Key=KeyMesh->GetPathName();
  const FBox Bounds=KeyMesh->GetBoundingBox();
  if(CacheOn&&Map<2){
   LoadRoomCache(Map);
   if(const FRoomMesh* Cached=RoomCache[Map].Find(Key)){
    if(FVector(Cached->BoxMin).Equals(Bounds.Min,1.)&&FVector(Cached->BoxMax).Equals(Bounds.Max,1.)){
     TArray<FVector> P;P.Reserve(Cached->Verts.Num());
     for(const FVector3f& V:Cached->Verts)P.Add(FVector(V));
     OutHit=true;
     return SpawnRoomSection(W,A,P,Cached->Indices,Map);
    }
   }
  }
#if WITH_EDITOR
  if(!SourceMesh)return 0;
  const FMeshDescription* D=SourceMesh->GetMeshDescription(0);
  if(!D||D->Triangles().Num()==0)return 0;
  const auto At=D->GetVertexPositions();
  TArray<FVector> P;TArray<int32> Index,Slot;Slot.Init(INDEX_NONE,D->Vertices().GetArraySize());
  for(const FTriangleID T:D->Triangles().GetElementIDs())for(const FVertexID V:D->GetTriangleVertices(T)){
   int32& I=Slot[V.GetValue()];
   if(I==INDEX_NONE)I=P.Add(FVector(At[V]));
   Index.Add(I);
  }
  // A scaled import would put the walls elsewhere.
  if(!FBox(P).ExpandBy(5.).IsInside(SourceMesh->GetBoundingBox()))return 0;
  if(CacheOn&&Map<2){
   FRoomMesh Entry;
   Entry.BoxMin=FVector3f(Bounds.Min);Entry.BoxMax=FVector3f(Bounds.Max);
   Entry.Verts.Reserve(P.Num());
   for(const FVector& V:P)Entry.Verts.Add(FVector3f(V));
   Entry.Indices=Index;
   RoomCache[Map].Add(Key,MoveTemp(Entry));
   RoomCacheDirty[Map]=true;
  }
  return SpawnRoomSection(W,A,P,Index,Map);
#else
  return 0;
#endif
 }
 // Decals, webs and glass hold nothing.
 static bool Holds(const UStaticMeshComponent* C){
  for(int32 I=0;I<C->GetNumMaterials();++I)
   if(const UMaterialInterface* M=C->GetMaterial(I))if(!IsTranslucentBlendMode(M->GetBlendMode())&&!M->IsDeferredDecal())return true;
  return false;
 }
 static void Set(FSolid& S,bool Solid){
  S.Solid=Solid;
  if(auto* A=S.Actor.Get())A->GetStaticMeshComponent()->SetCollisionEnabled(Solid?ECollisionEnabled::QueryAndPhysics:ECollisionEnabled::NoCollision);
 }
 // False: the mesh has no triangles yet, the actor is left as it was.
 bool Attach(UWorld* W,AStaticMeshActor* A,uint32 Kind){
  auto* C=A->GetStaticMeshComponent();UStaticMesh* M=C->GetStaticMesh();
  if(!M)return false;
  if(!Holds(C))return true;
  // Refined sectors have hundreds of thousands of triangles. The original
  // sector is within half a Source unit and is what Source walks on.
  const FString Path=M->GetPathName();
  const bool Refined=Path.StartsWith(TEXT("/Game/L00Refine/"))||Path.StartsWith(TEXT("/Game/L00Walls/"));
  if(Kind<2&&(Refined||Path.Contains(TEXT("Stone/StaticMeshes/")))){
   bool Hit=false;
   int32 Count=0;
   if(CacheOn){
    LoadRoomCache(Kind);
    if(RoomCache[Kind].Contains(Path))Count=Room(W,A,M,nullptr,Kind,Hit);
   }
   if(!Hit){
    UStaticMesh* Plain=M;
    if(Refined){
     const FString Old=FString::Printf(TEXT("/Game/L00Materials/L00Stone/L00Stone/StaticMeshes/%s.%s"),*M->GetName(),*M->GetName());
     Plain=LoadObject<UStaticMesh>(nullptr,*Old,nullptr,LOAD_NoWarn|LOAD_NoRedirects);
     if(!Plain)Plain=LoadObject<UStaticMesh>(nullptr,*Old.Replace(TEXT("/Game/L00Materials/"),TEXT("/Game/Lab/")),nullptr,LOAD_NoWarn|LOAD_NoRedirects);
    }
    if(Plain)Count=Room(W,A,M,Plain,Kind,Hit);
   }
   if(Count>0){Faces+=Count;++Rooms;if(Hit)++CacheHits;return true;}
  }
  if(!Triangles(M))return false;
  Channel(C,Kind<2?GroundChannel(Kind):PropChannel);
  FSolid& S=(Kind<2?Ground[Kind]:Props).AddDefaulted_GetRef();S.Actor=A;
  if(Kind<2)Set(S,true);
  // Bodies made while spawning still hold the imported hull.
  C->RecreatePhysicsState();
  return true;
 }
public:
 bool IsOn() const{return On;}
 void Load(){
  On=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_DEBRIS"))!=TEXT("0");
  CacheOn=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_DEBRIS_CACHE"))!=TEXT("0");
  if(!On)return;
  Surface.Reset(NewObject<UPhysicalMaterial>(GetTransientPackage()));
  Surface->Friction=.85f;Surface->bOverrideFrictionCombineMode=true;Surface->FrictionCombineMode=EFrictionCombineMode::Max;Surface->Restitution=.18f;
  Surface->SleepLinearVelocityThreshold=4.f;Surface->SleepAngularVelocityThreshold=.25f;Surface->SleepCounterThreshold=6;
 }
 // Convex hull of the piece, cooked once per mesh while loading.
 void Piece(AStaticMeshActor* A){
  auto* C=A->GetStaticMeshComponent();UStaticMesh* M=C->GetStaticMesh();
  bool Done=false;Cooked.Add(M,&Done);
  if(!Done){
   const auto& V=M->GetRenderData()->LODResources[0].VertexBuffers.PositionVertexBuffer;
   FKConvexElem Hull;
   for(uint32 I=0;I<V.GetNumVertices();++I)Hull.VertexData.AddUnique(FVector(V.VertexPosition(I)));
   Hull.UpdateElemBox();
   UBodySetup* B=NewObject<UBodySetup>(M);
   B->BodySetupGuid=FGuid::NewDeterministicGuid(M->GetPathName(),1);
   B->CollisionTraceFlag=CTF_UseSimpleAsComplex;B->bNeverNeedsCookedCollisionData=false;
   B->AggGeom.ConvexElems.Add(Hull);
   M->SetBodySetup(B);B->CreatePhysicsMeshes();
  }
  Channel(C,PieceChannel);
  C->SetCollisionResponseToAllChannels(ECR_Ignore);C->SetCollisionResponseToChannel(PropChannel,ECR_Block);
  C->SetPhysMaterialOverride(Surface.Get());
  FBodyInstance& B=C->BodyInstance;
  B.LinearDamping=.15f;B.AngularDamping=.9f;
  B.SetMaxDepenetrationVelocity(120.f);
  C->RecreatePhysicsState();
 }
 // Enqueue one map's static actors (and optionally remaining props) for incremental StepSolids().
 void BeginSolids(UWorld* W,uint32 Map,const TArray<AStaticMeshActor*>& Actors,const TSet<AStaticMeshActor*>& Pieces,bool IncludeProps){
  if(!On||!W||Map>1)return;
  if(!Job.Active){
   Job.World=W;Job.Queue.Reset();Job.Cursor=0;Job.WorkMs=0.;Job.MapMask=0;Job.Active=true;
  }
  Job.MapMask|=1u<<Map;
  for(AStaticMeshActor* P:Pieces)if(IsValid(P))SeenSolids.Add(P);
  for(AStaticMeshActor* A:Actors)if(IsValid(A)){
   bool Already=false;SeenSolids.Add(A,&Already);
   if(!Already)Job.Queue.Add({A,Map});
  }
  if(IncludeProps){
   for(TActorIterator<AStaticMeshActor> It(W);It;++It)if(IsValid(*It)&&!SeenSolids.Contains(*It)){
    SeenSolids.Add(*It);
    Job.Queue.Add({*It,2});
   }
  }
 }
 bool IsSolidsPending() const{return Job.Active&&Job.Cursor<Job.Queue.Num();}
 void Skip(AStaticMeshActor* A){if(IsValid(A))SeenSolids.Add(A);}
 bool StepSolids(double BudgetMs,FString* OutSummary=nullptr){
  if(!On){
   if(OutSummary)*OutSummary=TEXT("Debris off");
   return true;
  }
  if(!Job.Active)return true;
  UWorld* W=Job.World.Get();
  if(!W){Job.Active=false;return true;}
  const double StepStart=FPlatformTime::Seconds();
  while(Job.Cursor<Job.Queue.Num()){
   const FSolidsItem Item=Job.Queue[Job.Cursor++];
   AStaticMeshActor* A=Item.Actor.Get();
   if(!IsValid(A))continue;
   if(!Attach(W,A,Item.Kind))Late.Add({A,Item.Kind});
   if(BudgetMs>0.&&(FPlatformTime::Seconds()-StepStart)*1000.>=BudgetMs)break;
  }
  Job.WorkMs+=(FPlatformTime::Seconds()-StepStart)*1000.;
  if(Job.Cursor<Job.Queue.Num())return false;
  for(uint32 I=0;I<2;++I)if(Job.MapMask&(1u<<I))SaveRoomCache(I);
  Job.Active=false;
  if(OutSummary){
   *OutSummary=FString::Printf(TEXT("Debris ground=%d/%d rooms=%d faces=%d props=%d late=%d cache_hit=%d ms=%.0f"),
    Ground[0].Num(),Ground[1].Num(),Rooms,Faces,Props.Num(),Late.Num(),CacheHits,Job.WorkMs);
  }
  return true;
 }
 // After every loader: both static scenes, then all movable props left.
 FString Solids(UWorld* W,const TArray<AStaticMeshActor*>& L00,const TArray<AStaticMeshActor*>& L01,const TSet<AStaticMeshActor*>& Pieces){
  if(!On)return TEXT("Debris off");
  BeginSolids(W,0,L00,Pieces,false);
  BeginSolids(W,1,L01,Pieces,true);
  FString Summary;
  StepSolids(0.,&Summary);
  return Summary;
 }
 // Friction, bounce (surfaceproperties) and mass (.phy) of one part.
 void Tune(AStaticMeshActor* A,float Friction,float Bounce,float Mass){
  auto* C=A->GetStaticMeshComponent();
  const uint32 Key=uint32(FMath::RoundToInt(Friction*100.f))*1000u+uint32(FMath::RoundToInt(Bounce*100.f));
  TStrongObjectPtr<UPhysicalMaterial>& M=Surfaces.FindOrAdd(Key);
  if(!M.IsValid()){
   M.Reset(DuplicateObject<UPhysicalMaterial>(Surface.Get(),GetTransientPackage()));
   M->Friction=Friction;M->Restitution=Bounce;
  }
  C->SetPhysMaterialOverride(M.Get());
  if(Mass>0.f)C->SetMassOverrideInKg(NAME_None,Mass,true);
 }
 void Start(AStaticMeshActor* A,const FVector& At,const FQuat& Rot,float Scale,const FVector& Velocity,const FVector& Omega,uint32 Map){
  auto* C=A->GetStaticMeshComponent();
  // A reused piece may still simulate; switching collision off then only warns.
  if(C->IsSimulatingPhysics())C->SetSimulatePhysics(false);
  C->SetCollisionEnabled(ECollisionEnabled::NoCollision);
  C->SetCollisionResponseToChannel(GroundChannel(Map),ECR_Block);
  C->SetCollisionResponseToChannel(GroundChannel(!Map),ECR_Ignore);
  A->SetActorScale3D(FVector(Scale));
  A->SetActorLocationAndRotation(At,Rot,false,nullptr,ETeleportType::ResetPhysics);
  C->SetCollisionEnabled(ECollisionEnabled::PhysicsOnly);
  C->SetSimulatePhysics(true);
  C->SetPhysicsLinearVelocity(Velocity);C->SetPhysicsAngularVelocityInRadians(Omega);
 }
 // Triangles have one side: a piece whose centre gets behind one would fall out
 // of the world. True when something solid lies between two centres.
 static bool Between(const UWorld* W,const FVector& From,const FVector& To,uint32 Map,FVector& At,FVector& Normal){
  FCollisionObjectQueryParams Types;Types.AddObjectTypesToQuery(GroundChannel(Map));Types.AddObjectTypesToQuery(PropChannel);
  FHitResult H;
  if(!W->LineTraceSingleByObjectType(H,From,To,Types,FCollisionQueryParams(SCENE_QUERY_STAT(AshenDebris),true))||H.bStartPenetrating)return false;
  At=H.ImpactPoint;Normal=FVector::DotProduct(H.ImpactNormal,To-From)>0.?-H.ImpactNormal:H.ImpactNormal;
  return true;
 }
 static void Stop(AStaticMeshActor* A){
  auto* C=A->GetStaticMeshComponent();
  if(C->GetCollisionEnabled()==ECollisionEnabled::NoCollision)return;
  C->SetSimulatePhysics(false);C->SetCollisionEnabled(ECollisionEnabled::NoCollision);
 }
 // The object that breaks must not push its own pieces out.
 void Drop(const FVector& Center,TFunctionRef<void(const FBox&)> Wake){
  for(FSolid& S:Props)if(auto* A=S.Actor.Get())
   if(S.Solid&&FVector::DistSquared(A->GetComponentsBoundingBox(true).GetCenter(),Center)<100.){
    Set(S,false);S.Ignore=FPlatformTime::Seconds()+.5;Wake(A->GetComponentsBoundingBox(true));
   }
 }
 // Every frame. Wake gets the world box of a prop that left or moved.
 void Tick(uint32 Map,TFunctionRef<void(const FBox&)> Wake){
  if(!On||Map>1)return;
  const double Now=FPlatformTime::Seconds();
  if(!Late.IsEmpty()&&Now>=NextLate){
   NextLate=Now+1.;
   for(int32 I=Late.Num()-1;I>=0;--I){
    auto* A=Late[I].Actor.Get();
    if(!A||Attach(A->GetWorld(),A,Late[I].Kind))Late.RemoveAtSwap(I);
   }
  }
  // Scene copies replaced by driven props are hidden, once, at map start.
  if(Now>=NextGround){
   NextGround=Now+1.;
   for(FSolid& S:Ground[Map])if(auto* A=S.Actor.Get())if(S.Solid==A->IsHidden())Set(S,!S.Solid);
  }
  for(FSolid& S:Props){
   auto* A=S.Actor.Get();if(!A)continue;
   const bool Solid=!A->IsHidden();
   if(!Solid)S.Ignore=0.;
   if(Solid!=S.Solid){
    if(Solid&&Now<S.Ignore)continue;
    Set(S,Solid);S.At=A->GetActorLocation();
    if(!Solid)Wake(A->GetComponentsBoundingBox(true));
   }else if(Solid&&FVector::DistSquared(S.At,A->GetActorLocation())>.25){
    S.At=A->GetActorLocation();Wake(A->GetComponentsBoundingBox(true));
   }
  }
 }
};

} // namespace Ashen
