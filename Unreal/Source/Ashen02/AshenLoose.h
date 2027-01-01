#pragma once

#include "CoreMinimal.h"
#include "Components/InstancedStaticMeshComponent.h"
#include "Components/StaticMeshComponent.h"
#include "Engine/StaticMesh.h"
#include "Engine/StaticMeshActor.h"
#include "Engine/World.h"
#include "HAL/PlatformMisc.h"
#include "Misc/FileHelper.h"
#include "PhysicsEngine/BodySetup.h"
#include "PhysicalMaterials/PhysicalMaterial.h"
#include "Serialization/JsonSerializer.h"
#include "UObject/StrongObjectPtr.h"

// Luźne drobiazgi na podłodze (kości L00; ten sam format loose.json obsłuży
// kamyki, gałązki i liście innych map): egzemplarz ISM w pobliżu stopy,
// ciała albo wybuchu na chwilę staje się bryłą Chaos z puli 60 ciał, a po
// zaśnięciu wraca do ISM w nowym miejscu. Duże stosy to osobne siatki sceny,
// nie loose.json, więc zostają nieruchome. RB_UE_LOOSE=0 wyłącza całość.
namespace Ashen {
class FLoose {
 static constexpr ECollisionChannel PieceChannel=ECC_GameTraceChannel15,PropChannel=ECC_GameTraceChannel16,GroundChannel=ECC_GameTraceChannel17;
 static constexpr int32 MaxBodies=60;
 static constexpr float Radius=150.f; // cm, ok. 1,5 m
 struct FShape {
  UStaticMesh* Mesh=nullptr;
  UInstancedStaticMeshComponent* Comp=nullptr;
  TArray<FTransform> Home;
  TArray<uint8> Out;
 };
 struct FBody {
  AStaticMeshActor* Actor=nullptr;
  int32 Shape=-1,Index=-1;
  double Born=0,StillSince=0;
  bool Active=false;
 };
 TArray<FShape> Shapes;
 TArray<FBody> Bodies;
 TMap<UStaticMesh*,TStrongObjectPtr<UBodySetup>> Cooked;
 TStrongObjectPtr<UPhysicalMaterial> Surface;
 TArray<FVector> LastKick;
 bool On=false,KickInit=false;
 int32 Kicked=0,Baked=0,FellBack=0;
 double TickMs=0.;
 int32 TickFrames=0;
 double NextLog=0.;

 static float Hash01(int32 A,int32 B){
  const float S=FMath::Sin(float(A)*12.9898f+float(B)*78.233f)*43758.5453f;
  return S-FMath::FloorToFloat(S);
 }
 void Cook(UStaticMesh* M){
  if(!M||Cooked.Contains(M))return;
  TStrongObjectPtr<UBodySetup> Keep;
  if(!M->GetRenderData()||M->GetRenderData()->LODResources.IsEmpty()){Cooked.Add(M,Keep);return;}
  const auto& V=M->GetRenderData()->LODResources[0].VertexBuffers.PositionVertexBuffer;
  FKConvexElem Hull;
  for(uint32 I=0;I<V.GetNumVertices();++I)Hull.VertexData.AddUnique(FVector(V.VertexPosition(I)));
  if(Hull.VertexData.IsEmpty()){Cooked.Add(M,Keep);return;}
  Hull.UpdateElemBox();
  UBodySetup* B=NewObject<UBodySetup>(M);
  B->BodySetupGuid=FGuid::NewDeterministicGuid(M->GetPathName(),7);
  B->CollisionTraceFlag=CTF_UseSimpleAsComplex;B->bNeverNeedsCookedCollisionData=false;
  B->AggGeom.ConvexElems.Add(Hull);
  M->SetBodySetup(B);B->CreatePhysicsMeshes();
  Keep.Reset(B);Cooked.Add(M,MoveTemp(Keep));
 }
 static void SetupBodyComp(UStaticMeshComponent* C){
  C->SetMobility(EComponentMobility::Movable);
  C->SetCollisionObjectType(PieceChannel);
  C->SetCollisionResponseToAllChannels(ECR_Ignore);
  C->SetCollisionResponseToChannel(GroundChannel,ECR_Block);
  C->SetCollisionResponseToChannel(PropChannel,ECR_Block);
  C->SetGenerateOverlapEvents(false);C->SetCanEverAffectNavigation(false);
 }
 void AddShape(UStaticMesh* M,UInstancedStaticMeshComponent* C){
  if(!M||!C)return;
  FShape& S=Shapes.AddDefaulted_GetRef();S.Mesh=M;S.Comp=C;
  S.Home.SetNum(C->GetInstanceCount());S.Out.Init(0,C->GetInstanceCount());
  for(int32 I=0;I<C->GetInstanceCount();++I)C->GetInstanceTransform(I,S.Home[I],true);
  Cook(M);
 }
 bool LoadExtra(UWorld* W,const FString& Base,const FString& Set,TArray<AStaticMeshActor*>& Static){
  FString Json;TSharedPtr<FJsonObject> Root;
  if(!FFileHelper::LoadFileToString(Json,*(Base/Set/TEXT("loose_extra.json")))||
     !FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Json),Root)||!Root.IsValid())return false;
  AStaticMeshActor* A=W->SpawnActor<AStaticMeshActor>(FVector::ZeroVector,FRotator::ZeroRotator);
  if(!A)return false;
  A->GetStaticMeshComponent()->SetMobility(EComponentMobility::Movable);
  A->SetActorEnableCollision(false);
  bool Any=false;
  for(const auto& Pair:Root->Values){
   UStaticMesh* M=LoadObject<UStaticMesh>(nullptr,*FString::Printf(TEXT("/Game/%s/%s.%s"),*Set,*Pair.Key,*Pair.Key),nullptr,LOAD_NoWarn|LOAD_Quiet|LOAD_NoRedirects);
   if(!M||!Pair.Value.IsValid()||Pair.Value->Type!=EJson::Array)continue;
   TArray<FTransform> At;
   for(const auto& Row:Pair.Value->AsArray()){
    if(!Row.IsValid()||Row->Type!=EJson::Array)continue;
    const auto& V=Row->AsArray();if(V.Num()!=13)continue;
    double N[13];bool Valid=true;
    for(int32 I=0;I<13;++I)if(!V[I].IsValid()||!V[I]->TryGetNumber(N[I])||!FMath::IsFinite(N[I])){Valid=false;break;}
    if(!Valid||N[12]<=0.)continue;
    const FMatrix R(FPlane(N[3],N[4],N[5],0),FPlane(N[6],N[7],N[8],0),FPlane(N[9],N[10],N[11],0),FPlane(0,0,0,1));
    At.Emplace(FQuat(R).GetNormalized(),FVector(N[0],N[1],N[2]),FVector(N[12]));
   }
   if(At.IsEmpty())continue;
   auto* C=NewObject<UInstancedStaticMeshComponent>(A);
   C->SetMobility(EComponentMobility::Static);C->SetCollisionEnabled(ECollisionEnabled::NoCollision);
   C->SetStaticMesh(M);C->bAffectDynamicIndirectLighting=false;C->bAffectDistanceFieldLighting=false;
   C->SetupAttachment(A->GetRootComponent());C->AddInstances(At,false,true);C->RegisterComponent();
   A->AddInstanceComponent(C);AddShape(M,C);Any=true;
  }
  if(Any)Static.Add(A);else A->Destroy();
  return Any;
 }
 void Bake(FBody& B,bool ForceHome){
  FShape& S=Shapes[B.Shape];
  AStaticMeshActor* A=B.Actor;
  auto* C=A->GetStaticMeshComponent();
  FTransform T=A->GetActorTransform();
  bool Ok=!ForceHome;
  if(Ok){ // nie pod podłogą: ślad w dół na kanałach Debris
   FCollisionObjectQueryParams Types;Types.AddObjectTypesToQuery(GroundChannel);Types.AddObjectTypesToQuery(PropChannel);
   FHitResult H;const FVector At=T.GetLocation();
   if(A->GetWorld()->LineTraceSingleByObjectType(H,At+FVector(0,0,80),At-FVector(0,0,300),Types,FCollisionQueryParams(SCENE_QUERY_STAT(AshenLoose),true))){
    if(At.Z<H.ImpactPoint.Z+2.)T.SetLocation(FVector(At.X,At.Y,H.ImpactPoint.Z+3.));
   }else Ok=false;
  }
  if(!Ok){T=S.Home[B.Index];++FellBack;}
  if(C->IsSimulatingPhysics())C->SetSimulatePhysics(false);
  C->SetCollisionEnabled(ECollisionEnabled::NoCollision);
  A->SetActorHiddenInGame(true);
  S.Home[B.Index]=T;S.Out[B.Index]=0;
  S.Comp->UpdateInstanceTransform(B.Index,T,true,true,true);
  B.Active=false;B.Shape=B.Index=-1;++Baked;
 }
public:
 int32 ActiveCount() const{int32 N=0;for(const FBody& B:Bodies)N+=B.Active?1:0;return N;}
 int32 TotalKicked() const{return Kicked;}
 // Po FBones::Load: przejmij jego komponenty ISM i dosyp loose_extra.json.
 void Load(UWorld* W,const FString& Base,const FString& Set,const TArray<UInstancedStaticMeshComponent*>& Comps,TArray<AStaticMeshActor*>& Static){
  if(!W||FPlatformMisc::GetEnvironmentVariable(TEXT("RB_UE_LOOSE"))==TEXT("0"))return;
  for(UInstancedStaticMeshComponent* C:Comps)if(C)AddShape(C->GetStaticMesh(),C);
  if(Shapes.IsEmpty())return;
  LoadExtra(W,Base,Set,Static);
  Surface.Reset(NewObject<UPhysicalMaterial>(GetTransientPackage()));
  Surface->Friction=.9f;Surface->bOverrideFrictionCombineMode=true;Surface->FrictionCombineMode=EFrictionCombineMode::Max;
  Surface->Restitution=.22f;Surface->SleepLinearVelocityThreshold=4.f;Surface->SleepAngularVelocityThreshold=.25f;Surface->SleepCounterThreshold=6;
  for(int32 I=0;I<MaxBodies;++I){
   AStaticMeshActor* A=W->SpawnActor<AStaticMeshActor>(FVector(0,0,-10000),FRotator::ZeroRotator);
   if(!A)continue;
   auto* C=A->GetStaticMeshComponent();SetupBodyComp(C);
   C->SetCollisionEnabled(ECollisionEnabled::NoCollision);C->SetPhysMaterialOverride(Surface.Get());
   A->SetActorHiddenInGame(true);
   FBody& B=Bodies.AddDefaulted_GetRef();B.Actor=A;
  }
  On=!Bodies.IsEmpty();
  if(On)UE_LOG(LogTemp,Display,TEXT("Loose on shapes=%d bodies=%d"),Shapes.Num(),Bodies.Num());
 }
 // Jedno zdarzenie: stopa, upadek ciała, rozbicie, wybuch (Power skaluje rzut).
 void Kick(const FVector& Center,float Power=1.f){
  if(!On)return;
  struct FCand{int32 Shape,Index;float D2;};
  TArray<FCand> Cand;
  for(int32 Si=0;Si<Shapes.Num();++Si){
   FShape& S=Shapes[Si];
   for(int32 I=0;I<S.Home.Num();++I){
    if(S.Out[I])continue;
    const FVector P=S.Home[I].GetLocation();
    const float Dz=P.Z-Center.Z;if(Dz<-60.f||Dz>170.f)continue;
    const float D2=FVector::DistSquared2D(P,Center);
    if(D2<Radius*Radius)Cand.Add({Si,I,D2});
   }
  }
  Cand.Sort([](const FCand& A,const FCand& B){return A.D2<B.D2;});
  int32 Budget=10; // krok rusza kilka kości, nie całą okolicę
  for(const FCand& Cd:Cand){
   if(Budget--<=0)break;
   FBody* Free=nullptr;
   for(FBody& B:Bodies)if(!B.Active){Free=&B;break;}
   if(!Free)return;
   FShape& S=Shapes[Cd.Shape];
   const FTransform Home=S.Home[Cd.Index];
   S.Out[Cd.Index]=1;
   S.Comp->UpdateInstanceTransform(Cd.Index,FTransform(Home.GetRotation(),Home.GetLocation(),FVector::ZeroVector),true,true,true);
   AStaticMeshActor* A=Free->Actor;auto* C=A->GetStaticMeshComponent();
   if(C->IsSimulatingPhysics())C->SetSimulatePhysics(false);
   C->SetCollisionEnabled(ECollisionEnabled::NoCollision);
   C->SetStaticMesh(S.Mesh);SetupBodyComp(C);C->SetPhysMaterialOverride(Surface.Get());
   C->BodyInstance.LinearDamping=.15f;C->BodyInstance.AngularDamping=.9f;C->BodyInstance.SetMaxDepenetrationVelocity(120.f);
   A->SetActorHiddenInGame(false);
   A->SetActorScale3D(Home.GetScale3D());
   A->SetActorLocationAndRotation(Home.GetLocation()+FVector(0,0,4),Home.GetRotation(),false,nullptr,ETeleportType::ResetPhysics);
   C->SetCollisionEnabled(ECollisionEnabled::PhysicsOnly);
   C->RecreatePhysicsState();C->SetSimulatePhysics(true);
   FVector Dir=Home.GetLocation()-Center;Dir.Z=0.;
   Dir=Dir.IsNearlyZero()?FVector(Hash01(Cd.Index,3)-.5f,Hash01(Cd.Index,5)-.5f,0):Dir.GetSafeNormal();
   const float Speed=(70.f+Hash01(Cd.Index,1)*130.f)*Power;
   C->SetPhysicsLinearVelocity(Dir*Speed+FVector(0,0,(90.f+Hash01(Cd.Index,2)*110.f)*Power));
   C->SetPhysicsAngularVelocityInRadians(FVector(Hash01(Cd.Index,4)-.5f,Hash01(Cd.Index,6)-.5f,Hash01(Cd.Index,7)-.5f)*10.f);
   Free->Shape=Cd.Shape;Free->Index=Cd.Index;Free->Born=FPlatformTime::Seconds();Free->StillSince=0.;Free->Active=true;
   ++Kicked;
  }
 }
 // Źródła: pozycje stóp gracza i NPC oraz upadających ciał (UE, cm).
 void Tick(const TArray<FVector>& Sources){
  if(!On)return;
  const double Start=FPlatformTime::Seconds();
  if(!KickInit){LastKick=Sources;KickInit=true;}
  if(LastKick.Num()!=Sources.Num())LastKick.SetNum(Sources.Num());
  for(int32 I=0;I<Sources.Num();++I){
   if(Sources[I].Z<-9000.)continue;
   const float Jump2=FVector::DistSquared2D(Sources[I],LastKick[I]);
   if(Jump2>600.f*600.f){LastKick[I]=Sources[I];continue;} // teleport źródła, nie kopnięcie
   if(Jump2>40.f*40.f){Kick(Sources[I]);LastKick[I]=Sources[I];}
  }
  const double Now=FPlatformTime::Seconds();
  for(FBody& B:Bodies){
   if(!B.Active)continue;
   auto* C=B.Actor->GetStaticMeshComponent();
   const bool Still=!C->RigidBodyIsAwake()||C->GetPhysicsLinearVelocity().SizeSquared()<25.f;
   if(Still){if(B.StillSince<=0.)B.StillSince=Now;}
   else B.StillSince=0.;
   const double Age=Now-B.Born;
   if((B.StillSince>0.&&Now-B.StillSince>.6&&Age>.8)||Age>6.)Bake(B,Age>6.&&Still==false);
  }
  TickMs+=(FPlatformTime::Seconds()-Start)*1000.;++TickFrames;
  if(Now>=NextLog){
   NextLog=Now+5.;
   UE_LOG(LogTemp,Display,TEXT("Loose active=%d kicked=%d baked=%d fellback=%d tick_ms=%.3f"),ActiveCount(),Kicked,Baked,FellBack,TickFrames?TickMs/TickFrames:0.);
   TickMs=0.;TickFrames=0;
  }
 }
};
} // namespace Ashen
