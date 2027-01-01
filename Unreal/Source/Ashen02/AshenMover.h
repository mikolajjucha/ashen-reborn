#pragma once
#include "CoreMinimal.h"
#include "Components/StaticMeshComponent.h"
#include "Engine/StaticMeshActor.h"

namespace Ashen {
inline bool MoversOn(){
 static const bool On=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_MOVERS"))!=TEXT("0");
 return On;
}
// Moves a drawn part. The engine drops the motion vectors of anything moved with
// TeleportPhysics and the temporal filter then smears it, so continuous motion
// moves the picture normally. Only the kinematic body is teleported, as before:
// a plain move would give it a speed and push the loose debris around.
// RB_OBJECT_VELOCITY=0 keeps the old teleport.
inline bool SlidesOn(){
 static const bool On=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_OBJECT_VELOCITY"))!=TEXT("0");
 return On;
}
inline void Slide(AStaticMeshActor* A,const FVector& At,const FQuat& Turn,double Reach=240.){
 auto* C=A->GetStaticMeshComponent();
 if(!SlidesOn()||!C||C!=A->GetRootComponent()||A->IsHidden()||C->IsSimulatingPhysics()||
    FVector::DistSquared(A->GetActorLocation(),At)>FMath::Square(Reach)){
  A->SetActorLocationAndRotation(At,Turn,false,nullptr,ETeleportType::TeleportPhysics);
  return;
 }
 C->MoveComponent(At-C->GetComponentLocation(),Turn,false,nullptr,MOVECOMP_SkipPhysicsMove,ETeleportType::None);
 if(C->BodyInstance.IsValidBodyInstance())
  C->BodyInstance.SetBodyTransform(C->GetComponentTransform(),ETeleportType::TeleportPhysics);
}
// Interpolate on render ticks even when the most recent sample repeats.
// A new target starts at the displayed pose. Never blend across a hide or teleport.
struct FMover {
 FTransform Start=FTransform::Identity,Goal=FTransform::Identity;
 TWeakObjectPtr<AStaticMeshActor> Part;
 double At=0.,Span=0.;
 void Clear(){Part.Reset();At=Span=0.;}
 void Set(AStaticMeshActor* A,const FTransform& Pose){
  if(Part.Get()==A&&Goal.Equals(Pose))return;
  const double Now=FPlatformTime::Seconds();
  const bool Snap=!MoversOn()||Part.Get()!=A||A->IsHidden()||
   FVector::DistSquared(A->GetActorLocation(),Pose.GetLocation())>FMath::Square(300.);
  Start=A->GetActorTransform();Goal=Pose;Part=A;
  const double Gap=Now-At;
  Span=Snap?0.:(Gap>.19?.10:FMath::Clamp(Gap*1.35,.02,.155));
  At=Now;
  if(Snap)A->SetActorTransform(Goal,false,nullptr,ETeleportType::TeleportPhysics);
  else Tick();
 }
 void Tick(){
  auto* A=Part.Get();
  if(!A||!Span||A->IsHidden())return;
  const double Alpha=FMath::Clamp((FPlatformTime::Seconds()-At+.003)/Span,0.,1.);
  FTransform Pose;Pose.Blend(Start,Goal,Alpha);
  if(!A->GetActorScale3D().Equals(Pose.GetScale3D()))A->SetActorScale3D(Pose.GetScale3D());
  Slide(A,Pose.GetLocation(),Pose.GetRotation(),300.);
  if(Alpha>=1.)Span=0.;
 }
};
}
