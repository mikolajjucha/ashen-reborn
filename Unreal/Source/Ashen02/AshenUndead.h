#pragma once

#include "CoreMinimal.h"
#include "Engine/StaticMesh.h"
#include "Engine/StaticMeshActor.h"

namespace Ashen {

// Optional L00 undead calibration pose driven by UN01 observations.
class FUndead {
 TWeakObjectPtr<AStaticMeshActor> Actor;
 // While a clip is shown nothing else holds the standing mesh.
 TStrongObjectPtr<UStaticMesh> BaseMesh;
 uint32 ActiveGeneration=0;
 int32 ActiveId=-1;
 int32 ActiveSerial=-1;

 static FVector Game(float X,float Y,float Z){return FVector(X-1408.f,320.f-Y,Z+416.f)*2.54f;}
 void Hide(){if(auto* A=Actor.Get())A->SetActorHiddenInGame(true);}

public:
 template<class TMesh>
 void Load(TMesh&& Mesh){
  if(UStaticMesh* Asset=LoadObject<UStaticMesh>(nullptr,TEXT("/Game/L00Undead/UndeadIdle/StaticMeshes/UndeadIdle.UndeadIdle"),{},LOAD_NoWarn|LOAD_NoRedirects)){
   BaseMesh.Reset(Asset);
   Actor=Mesh(Asset,FVector::ZeroVector,FRotator::ZeroRotator,true);
   if(auto* A=Actor.Get()){
    A->SetActorEnableCollision(false);
    A->SetActorHiddenInGame(true);
   }
  }
 }
 AStaticMeshActor* GetActor() const{return Actor.Get();}
 void HideActor(){Hide();}
 void Release(){BaseMesh.Reset();}
 void SetMesh(UStaticMesh* Mesh){
  if(auto* A=Actor.Get()){
   if(Mesh&&A->GetStaticMeshComponent()->GetStaticMesh()!=Mesh)
    A->GetStaticMeshComponent()->SetStaticMesh(Mesh);
  }
 }
 void RestoreBase(){SetMesh(BaseMesh.Get());}
 // Clip meshes already carry their local layout, so they stand or lie on
 // the converted Source position exactly as authored.
 void PlaceClip(const FVector& Source,float Yaw){
  if(auto* A=Actor.Get()){
   A->SetActorLocationAndRotation(Game(Source.X,Source.Y,Source.Z),FRotator(0.f,-Yaw,0.f),
    false,nullptr,ETeleportType::TeleportPhysics);
   A->SetActorHiddenInGame(false);
  }
 }
 // Without a clip, lay the standing base mesh flat: its rotated centre is
 // put on the real target (aim height +8) and its low side rests on the
 // ground at the target, never left as a vertical corpse.
 void PlaceFallback(const FVector& Source,float Yaw){
  auto* A=Actor.Get();UStaticMesh* Mesh=BaseMesh.Get();
  if(!A||!Mesh)return;
  RestoreBase();
  const FBoxSphereBounds Bounds=Mesh->GetBounds();
  const FVector Center=Bounds.Origin,Extent=Bounds.BoxExtent;
  const FQuat Q=FRotator(90.f,-Yaw,0.f).Quaternion();
  FVector RotMin=Q.RotateVector(Center-Extent),RotMax=RotMin;
  for(int32 I=0;I<8;++I){
   const FVector Corner=Center+FVector((I&1)?Extent.X:-Extent.X,(I&2)?Extent.Y:-Extent.Y,(I&4)?Extent.Z:-Extent.Z);
   const FVector Rotated=Q.RotateVector(Corner);
   RotMin=FVector::Min(RotMin,Rotated);RotMax=FVector::Max(RotMax,Rotated);
  }
  const FVector RotCenter=(RotMin+RotMax)*.5f;
  const FVector Ground=Game(Source.X,Source.Y,Source.Z);
  const FVector Aim=Ground+FVector(0.f,0.f,8.f*2.54f);
  const FVector Loc(Aim.X-RotCenter.X,Aim.Y-RotCenter.Y,Ground.Z-RotMin.Z);
  A->SetActorLocationAndRotation(Loc,Q,false,nullptr,ETeleportType::TeleportPhysics);
  A->SetActorHiddenInGame(false);
 }
 void Reset(bool Verify,TFunctionRef<void(const FString&)> Note){
  if(Verify&&ActiveId>=0)Note(FString::Printf(TEXT("L00Undead id=%d serial=%d removed"),ActiveId,ActiveSerial));
  Hide();ActiveGeneration=0;ActiveId=-1;ActiveSerial=-1;
 }
 void Reset(){Hide();ActiveGeneration=0;ActiveId=-1;ActiveSerial=-1;}
 void Apply(uint32 MapId,uint32 Generation,bool Present,int32 Id,int32 Serial,
            float X,float Y,float Z,float Yaw,bool Verify,TFunctionRef<void(const FString&)> Note){
  if(MapId!=0||!Generation||!Present){Reset(Verify,Note);return;}
  if(ActiveGeneration!=Generation){Reset(Verify,Note);ActiveGeneration=Generation;}
  if(auto* A=Actor.Get()){
   RestoreBase();
   const FVector P=Game(X,Y,Z);
   const FRotator R(0.f,-Yaw,0.f);
   A->SetActorLocationAndRotation(P,R,false,nullptr,ETeleportType::TeleportPhysics);
   A->SetActorHiddenInGame(false);
  }
  if(ActiveId!=Id||ActiveSerial!=Serial){
   if(Verify&&ActiveId>=0)Note(FString::Printf(TEXT("L00Undead id=%d serial=%d removed"),ActiveId,ActiveSerial));
   if(Verify)Note(FString::Printf(TEXT("L00Undead id=%d serial=%d"),Id,Serial));
   ActiveId=Id;ActiveSerial=Serial;
  }
 }
};

} // namespace Ashen
