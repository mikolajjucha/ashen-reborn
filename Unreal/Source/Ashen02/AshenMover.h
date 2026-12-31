#pragma once
#include "CoreMinimal.h"
#include "Engine/StaticMeshActor.h"

namespace Ashen {
inline bool MoversOn(){
 static const bool On=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_MOVERS"))!=TEXT("0");
 return On;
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
  A->SetActorTransform(Pose,false,nullptr,ETeleportType::TeleportPhysics);
  if(Alpha>=1.)Span=0.;
 }
};
}
