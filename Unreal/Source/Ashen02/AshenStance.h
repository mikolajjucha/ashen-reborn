#pragma once

// How a live character stands in the picture: on the ground that UE draws, in step
// with the camera in a scene, and never inside the lens. The maths is plain C++
// (Runs/gra-sceny/cpu/host.cpp runs it on a recorded game), lengths in Source units.
// RB_NPC_FEET=0: height as sent by Source. RB_SCENE_LEAD=0: scenes a server step late.
// RB_NPC_NEAR=0: nothing is cut near the eye.
#include <algorithm>
#include <cctype>
#include <cmath>
#include <cstring>

namespace AshenStance {

// Clips made for one place of one map carry its number: "L01_help_player".
inline bool SceneClip(const char* L){
 return L&&(L[0]=='L'||L[0]=='l')&&std::isdigit((unsigned char)L[1])&&std::isdigit((unsigned char)L[2])&&L[3]=='_';
}
// Clips whose body leaves the ground, or hangs on something that is not the ground.
inline bool Airborne(const char* L){
 static const char* const Words[]={"jump","glide","fall","climb","wallwalk","rope","plank","fly","swim",
                                   "ride","impal","combo_sword","hang","ladder","levit","thrown"};
 if(!L)return true;
 char Low[64];size_t N=0;
 for(;L[N]&&N+1<sizeof Low;++N)Low[N]=char(std::tolower((unsigned char)L[N]));
 Low[N]=0;
 for(const char* W:Words)if(std::strstr(Low,W))return true;
 return false;
}

// The server moves a character about 8 times a second and the picture walks to the
// newest place for one such step, so it is 0.1-0.25 s behind the camera, which is
// not delayed. A guard who drags the player through a gate then falls back into the
// lens. Carry him on along the last measured step instead.
struct FLead {
 bool Has=false;
 float To[3]={},V[3]={},Off[3]={},Shown[3]={};
 void Reset(){*this=FLead{};}
 // A new place, one server step (seconds) after the last one.
 void Sample(const float* P,float Step,bool Cut){
  const bool Jump=Cut||!Has;
  for(int K=0;K<3;++K){
   V[K]=Jump?0.f:(P[K]-To[K])/std::max(Step,.03f);
   To[K]=P[K];
   Off[K]=Jump?0.f:Shown[K]-P[K];
   if(Jump)Shown[K]=P[K];
  }
  Has=true;
 }
 // Age: seconds since that place came.
 void Show(float Age,float Step,float Dt,float* Out){
  const float Ahead=std::clamp(Age,0.f,1.5f*Step),Left=std::exp(-Dt/.02f);
  for(int K=0;K<3;++K){Off[K]*=Left;Shown[K]=To[K]+V[K]*Ahead+Off[K];Out[K]=Shown[K];}
 }
};
// 1 for somebody handling the player, 0 from 96 units on: a wrong guess at the end
// of a movement is a small step, hidden here by the nearness, but not at a distance.
inline float LeadShare(float Distance){return std::clamp((96.f-Distance)/40.f,0.f,1.f);}

// Source stands its characters on collision hulls: on a slope, a kerb or a
// displacement the origin is up to a few units off the surface that is drawn.
struct FFeet {
 bool Has=false;
 float Lift=0.f;
 // Gap: ground minus origin. Further off than 9 units it is not a stance.
 static float Want(float Gap){return Gap*std::clamp((9.f-std::fabs(Gap))/4.f,0.f,1.f);}
 float Tick(float Want,float Dt){
  if(!Has){Has=true;Lift=Want;}
  else Lift+=(Want-Lift)*(1.f-std::exp(-Dt/.1f));
  return Lift;
 }
};

} // namespace AshenStance

#ifndef ASHEN_RIG_HOST
#include "CoreMinimal.h"
#include "CollisionQueryParams.h"
#include "Engine/EngineTypes.h"
#include "Engine/HitResult.h"
#include "Engine/World.h"
#include "HAL/PlatformMisc.h"
#include "AshenRigMesh.h"

namespace AshenStance {

inline bool Enabled(const TCHAR* Name){return FPlatformMisc::GetEnvironmentVariable(Name)!=TEXT("0");}

// The drawn ground of the active map, solid on a channel of its own, and the
// standing props on another (AshenDebris.h).
inline bool Ground(const UWorld* W,const FVector& At,double Up,double Down,FVector& Point,FVector& Normal,
                   ECollisionChannel Channel=ECC_GameTraceChannel17){
 if(!W)return false;
 FCollisionObjectQueryParams Types;Types.AddObjectTypesToQuery(Channel);
 FHitResult H;
 if(!W->LineTraceSingleByObjectType(H,At+FVector(0,0,Up),At-FVector(0,0,Down),Types,
    FCollisionQueryParams(SCENE_QUERY_STAT(AshenStance),true))||H.bStartPenetrating||H.ImpactNormal.Z<.5)return false;
 Point=H.ImpactPoint;Normal=H.ImpactNormal;
 return true;
}

// Height of what somebody at Origin stands on, above it in cm: ground or a prop,
// whichever surface is nearer to where Source put the feet.
inline bool Support(const UWorld* W,const FVector& Origin,double Reach,double& Gap){
 bool Any=false;
 for(const ECollisionChannel Channel:{ECC_GameTraceChannel17,ECC_GameTraceChannel16}){
  FVector P,N;
  if(!Ground(W,Origin,Reach,Reach,P,N,Channel)||(Any&&FMath::Abs(P.Z-Origin.Z)>=FMath::Abs(Gap)))continue;
  Gap=P.Z-Origin.Z;Any=true;
 }
 return Any;
}

// Takes the triangles nearer to the eye than Radius (cm) out of a skinned mesh.
// True while something is cut.
inline bool CutNear(UAshenRigMeshComponent& C,const FVector& Eye,double Radius){
 const FTransform& X=C.GetComponentTransform();
 const FVector3f E(X.InverseTransformPosition(Eye));
 const float R2=float(Radius*Radius);
 bool Any=false;
 TArray<uint32> Left;
 for(int32 S=0;S<C.Sections.Num();++S){
  const FAshenRigSection& Sec=C.Sections[S];
  Left.Reset();
  if(Sec.bVisible&&Sec.LocalBox.IsValid&&Sec.LocalBox.ComputeSquaredDistanceToPoint(FVector(E))<R2){
   for(int32 I=0;I+2<Sec.Indices.Num();I+=3){
    const FVector3f &P=Sec.Positions[Sec.Indices[I]],&Q=Sec.Positions[Sec.Indices[I+1]],&T=Sec.Positions[Sec.Indices[I+2]];
    const FVector3f Lo=FVector3f::Min(P,FVector3f::Min(Q,T)),Hi=FVector3f::Max(P,FVector3f::Max(Q,T));
    const FVector3f D=FVector3f::Max(FVector3f::Max(Lo-E,E-Hi),FVector3f::ZeroVector);
    if(D.SizeSquared()>=R2)continue;
    if(FVector::DistSquared(FMath::ClosestPointOnTriangleToPoint(FVector(E),FVector(P),FVector(Q),FVector(T)),FVector(E))>=R2)continue;
    if(Left.IsEmpty())Left=Sec.Indices;
    Left[I]=Left[I+1]=Left[I+2]=Sec.Indices[0];
   }
  }
  Any|=!Left.IsEmpty();
  C.SetNearCut(S,Left);
 }
 return Any;
}

} // namespace AshenStance
#endif
