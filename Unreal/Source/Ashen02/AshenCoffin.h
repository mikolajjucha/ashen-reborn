#pragma once

#include "CoreMinimal.h"
#include "Components/InstancedStaticMeshComponent.h"
#include "Engine/StaticMesh.h"
#include "Engine/StaticMeshActor.h"
#include "AshenMover.h"
#include "AshenRope.h"

namespace Ashen {

// Optional L00 coffin and two-segment rope driven by CF01 observations.
class FCoffin {
 TWeakObjectPtr<AStaticMeshActor> Actor;
 TWeakObjectPtr<AStaticMeshActor> Rope[2];
 TWeakObjectPtr<UInstancedStaticMeshComponent> Links,Braid[2];
 FVector RopeEnds[2][2]={};
 uint32 ActiveGeneration=0;
 int32 PreviousMask=-1;
 FVector ShownPos=FVector::ZeroVector,TargetPos=FVector::ZeroVector;
 FQuat ShownRot=FQuat::Identity,TargetRot=FQuat::Identity;
 bool HasPose=false,LinksSynced=false,LinksAtRest=true;
 double LastAdvance=0.;
 TArray<FTransform> LinkOut,LinkPrev;

 static FVector Game(float X,float Y,float Z){return FVector(X-1408.f,320.f-Y,Z+416.f)*2.54f;}
 // Map anchors: two chains from the ceiling to the rings above the coffin and
 // four short ones from its corners. The coffin ends move with the coffin.
 void UpdateLinks(){
  auto* Mesh=Links.Get();if(!Mesh)return;
  static const float Ends[6][6]={
   {1408,-1478,428,1409,-1750,398},{1408,-1674,428,1410,-1879,401},
   {1390,-1873,372,1410,-1879,401},{1429,-1873,373,1410,-1879,401},
   {1390,-1757,373,1409,-1750,398},{1427,-1757,373,1409,-1750,398}};
  const FTransform Rest(FRotator(0,-90,0),Game(1410,-1745,372)),Now(ShownRot,ShownPos);
  auto Moved=[&](const float* P){return Now.TransformPosition(Rest.InverseTransformPosition(Game(P[0],P[1],P[2])));};
  // A coffin reloaded on the floor no longer hangs from these anchors.
  const bool Hanging=HasPose&&FVector::Dist(Game(1408,-1478,428),Moved(Ends[0]+3))<330.*2.54;
  if(Mesh->IsVisible()!=Hanging)Mesh->SetVisibility(Hanging);
  LinksSynced=true;
  if(!Hanging){LinkPrev.Reset();return;}
  const double Scale=5./7.,Half=6.*Scale*2.54,Pitch=9.25*Scale*2.54;
  LinkOut.Reset();
  for(int32 C=0;C<6;++C){
   const FVector A=C<2?Game(Ends[C][0],Ends[C][1],Ends[C][2]):Moved(Ends[C]),B=Moved(Ends[C]+3);
   const double Length=FVector::Dist(A,B);if(Length<1.)continue;
   const FVector Dir=(B-A)/Length;
   const FQuat Along=FQuat::FindBetweenNormals(FVector::UpVector,Dir);
   // Fixed per chain: the coffin is rigid and its length constraints hold.
   const int32 Count=C==0?41:C==1?31:4;
   const double Inset=FMath::Min(Half,Length*.5),Step=(Length-2*Inset)/(Count-1);
   for(int32 I=0;I<Count;++I)
    LinkOut.Emplace(Along*FQuat(FVector::UpVector,(I&1)?HALF_PI:0.),A+Dir*(Inset+Step*I),
                    FVector(Scale,Scale,Scale*FMath::Clamp(Step/Pitch,.7,1.4)));
  }
  // The previous place of every link gives the swinging chain its motion vectors.
  const bool Keeps=SlidesOn();
  if(Mesh->GetInstanceCount()!=LinkOut.Num()){
   Mesh->ClearInstances();Mesh->SetHasPerInstancePrevTransforms(false);
   Mesh->AddInstances(LinkOut,false,true);Mesh->SetHasPerInstancePrevTransforms(Keeps);
  }else if(!Keeps)Mesh->BatchUpdateInstancesTransforms(0,LinkOut,true,true,true);
  else{
   if(LinkPrev.Num()!=LinkOut.Num()||FVector::Dist(LinkPrev.Last().GetLocation(),LinkOut.Last().GetLocation())>240.)LinkPrev=LinkOut;
   Mesh->BatchUpdateInstancesTransforms(0,LinkOut,LinkPrev,true,true,true);
  }
  LinkPrev=LinkOut;
 }
 void Hide(){
  LinksSynced=false;LinkPrev.Reset();
  if(auto* Mesh=Links.Get())Mesh->SetVisibility(false);
  if(auto* A=Actor.Get())A->SetActorHiddenInGame(true);
  HideRope();
 }
 void HideRope(){
  for(auto& Part:Rope)if(auto* A=Part.Get())A->SetActorHiddenInGame(true);
  for(auto& Part:Braid)if(auto* C=Part.Get())C->SetVisibility(false);
 }
 void ClearPose(){HasPose=false;LinksSynced=false;LastAdvance=0.;}
 void Advance(){
  auto* A=Actor.Get();
  if(!A||!HasPose)return;
  const double Now=FPlatformTime::Seconds();
  const float Dt=LastAdvance>0.?FMath::Clamp(float(Now-LastAdvance),0.f,.1f):0.f;
  LastAdvance=Now;
  if(Dt>0.f){
   const float Dist=FVector::Dist(ShownPos,TargetPos);
   if(Dist>240.f){ShownPos=TargetPos;ShownRot=TargetRot;}
   else if(Dist>KINDA_SMALL_NUMBER||!ShownRot.Equals(TargetRot,1.e-5)){
    // Exponential approach with the trailing distance capped, so the
    // displayed coffin never lags a credible sample by more than ~90 units.
    float Alpha=1.f-FMath::Exp(-Dt/.07f);
    if(Dist>90.f)Alpha=FMath::Max(Alpha,1.f-90.f/Dist);
    ShownPos=FMath::Lerp(ShownPos,TargetPos,Alpha);
    ShownRot=FQuat::Slerp(ShownRot,TargetRot,Alpha);
   }
  }
  const bool Same=A->GetActorLocation().Equals(ShownPos,.02)&&A->GetActorQuat().Equals(ShownRot,1.e-5)&&LinksSynced;
  if(!Same){
   Slide(A,ShownPos,ShownRot);
   UpdateLinks();LinksAtRest=false;
  }else if(!LinksAtRest){UpdateLinks();LinksAtRest=true;} // stopped: no motion left in the links
 }
 void SetRope(int32 Index,const FVector& A,const FVector& B,float Thickness){
  if(auto* C=Braid[Index].Get()){
   if(!RopeEnds[Index][0].Equals(A,.1)||!RopeEnds[Index][1].Equals(B,.1)){
    RopeEnds[Index][0]=A;RopeEnds[Index][1]=B;
    // Thinner than the old smooth tube: .11 and .09 become 3 and 2.5 units.
    TArray<FTransform> Out;RopeSpan(A,B,Thickness*27.6f,Out);
    C->ClearInstances();C->AddInstances(Out,false,true);
   }
   C->SetVisibility(true);return;
  }
  if(auto* Part=Rope[Index].Get()){
   const FVector Delta=B-A;const float Length=Delta.Size();
   if(Length<=KINDA_SMALL_NUMBER){Part->SetActorHiddenInGame(true);return;}
   Part->SetActorLocation((A+B)*.5f);
   // The engine cylinder's long axis is local Z, not the X axis that
   // FVector::Rotation() aligns to the direction.
   Part->SetActorRotation(FQuat::FindBetweenNormals(FVector::UpVector,Delta/Length));
   // Visual thickness only: these actors have collision disabled.
   Part->SetActorScale3D(FVector(Thickness,Thickness,Length/100.f));
   Part->SetActorHiddenInGame(false);
  }
 }

public:
 template<class TMesh>
 void Load(TMesh&& Mesh){
  // The game's own stone textures; the Lab placeholder only without them.
  UStaticMesh* Asset=nullptr;
  if(FPlatformMisc::GetEnvironmentVariable(TEXT("RB_L00_MATERIALS_READY"))==TEXT("1"))
   Asset=LoadObject<UStaticMesh>(nullptr,TEXT("/Game/L00Materials/Details/Details/StaticMeshes/Detail018.Detail018"),{},LOAD_NoWarn|LOAD_NoRedirects);
  if(!Asset)Asset=LoadObject<UStaticMesh>(nullptr,TEXT("/Game/Lab/Details/Details/StaticMeshes/Detail018.Detail018"),{},LOAD_NoWarn|LOAD_NoRedirects);
  if(Asset){
   Actor=Mesh(Asset,FVector::ZeroVector,FRotator::ZeroRotator,true);
   if(auto* A=Actor.Get())A->SetActorHiddenInGame(true);
  }
  if(auto* A=Actor.Get())
   if(auto* Link=LoadObject<UStaticMesh>(nullptr,TEXT("/Game/L00Ropes/ChainLink/StaticMeshes/ChainLink.ChainLink"),{},LOAD_NoWarn)){
    if(auto* Holder=A->GetWorld()->SpawnActor<AActor>()){
     auto* M=NewObject<UInstancedStaticMeshComponent>(Holder);
     Holder->SetRootComponent(M);M->SetStaticMesh(Link);
     M->SetMobility(EComponentMobility::Movable);M->SetCollisionEnabled(ECollisionEnabled::NoCollision);
     M->SetVisibility(false);M->RegisterComponent();Links=M;
    }
   }
  UStaticMesh* Cylinder=LoadObject<UStaticMesh>(nullptr,TEXT("/Engine/BasicShapes/Cylinder.Cylinder"),{},LOAD_NoWarn|LOAD_NoRedirects);
  if(auto* Strands=RopeAsset())if(auto* A=Actor.Get())for(int32 I=0;I<2;++I){
   if(auto* Holder=A->GetWorld()->SpawnActor<AActor>()){
    auto* M=NewObject<UInstancedStaticMeshComponent>(Holder);
    Holder->SetRootComponent(M);M->SetStaticMesh(Strands);
    M->SetMobility(EComponentMobility::Movable);M->SetCollisionEnabled(ECollisionEnabled::NoCollision);
    M->SetVisibility(false);M->RegisterComponent();Braid[I]=M;
   }
  }
  if(Cylinder)for(int32 I=0;I<2;++I){
   Rope[I]=Mesh(Cylinder,FVector::ZeroVector,FRotator::ZeroRotator,true);
   if(auto* A=Rope[I].Get()){
    A->SetActorHiddenInGame(true);
    // The game's own rope texture; the plain engine material only when the
    // entity import is missing.
    UMaterialInterface* Skin=LoadObject<UMaterialInterface>(nullptr,TEXT("/Game/L00Entities/Entities/Materials/M_Brush_generic_l01_l01_rope_0.M_Brush_generic_l01_l01_rope_0"),{},LOAD_NoWarn|LOAD_NoRedirects);
    if(Skin)A->GetStaticMeshComponent()->SetMaterial(0,Skin);
    else{
     A->GetStaticMeshComponent()->SetMaterial(0,LoadObject<UMaterialInterface>(nullptr,TEXT("/Engine/BasicShapes/BasicShapeMaterial.BasicShapeMaterial"),{},LOAD_NoWarn|LOAD_NoRedirects));
     A->GetStaticMeshComponent()->SetVectorParameterValueOnMaterials(TEXT("Color"),FVector(.16f,.11f,.06f));
    }
   }
  }
 }
 void Reset(bool Verify,TFunctionRef<void(const FString&)> Note){
  if(Verify&&PreviousMask>0)Note(TEXT("L00Coffin mask=0"));
  Hide();ActiveGeneration=0;PreviousMask=-1;ClearPose();
 }
 bool HasChains() const{return Links.IsValid();}
 void Reset(){Hide();ActiveGeneration=0;PreviousMask=-1;ClearPose();}
 void Tick(){Advance();}
 void Apply(uint32 MapId,uint32 Generation,bool Present,uint32 Mask,const float* Source,
            bool Verify,TFunctionRef<void(const FString&)> Note){
  if(MapId!=0||!Generation||!Present||!Source){Reset(Verify,Note);return;}
  for(int32 I=0;I<6;++I)if(!FMath::IsFinite(Source[I])||FMath::Abs(Source[I])>1000000.f)return;
  if(ActiveGeneration!=Generation){Reset(Verify,Note);ActiveGeneration=Generation;}
  if(auto* A=Actor.Get()){
   TargetPos=Game(Source[0],Source[1],Source[2]);
   TargetRot=FRotator(-Source[3],-Source[4],Source[5]).Quaternion();
   if(!HasPose){ShownPos=TargetPos;ShownRot=TargetRot;HasPose=true;}
   Advance();
   A->SetActorHiddenInGame((Mask&1u)==0);
  }
  const FVector Start=Game(1280.f,-1998.f,162.f);
  const FVector Bend=Game(1408.f,-1994.f,428.f);
  const FVector End=Game(1410.f,-1879.f,400.f);
  if(Mask&2u){SetRope(0,Start,Bend,.11f);SetRope(1,Bend,End,.09f);}
  else HideRope();
  if(Verify&&PreviousMask!=int32(Mask))Note(FString::Printf(TEXT("L00Coffin mask=%u"),Mask));
  PreviousMask=int32(Mask);
 }
};

} // namespace Ashen
