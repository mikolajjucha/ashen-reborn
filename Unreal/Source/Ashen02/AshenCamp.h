#pragma once

#include "CoreMinimal.h"
#include "Components/DecalComponent.h"
#include "Components/StaticMeshComponent.h"
#include "Engine/StaticMesh.h"
#include "Engine/StaticMeshActor.h"
#include "EngineUtils.h"
#include "Engine/World.h"
#include "GameFramework/Actor.h"
#include "HAL/PlatformMisc.h"
#include "Materials/MaterialInterface.h"

// L00 campfire beds. The game model is one opaque mound plus two floating logs;
// it is hidden and replaced by two soft decals (ash spot, ember bed) that follow
// the floor, and by logs leaning on each other. RB_CAMPFIRE=0 keeps the model.
class FAshenCamp {
 static FVector At(float X,float Y,float Z){return FVector((X-1408.f)*2.54f,(320.f-Y)*2.54f,(Z+416.f)*2.54f);}
public:
 static bool Build(UWorld* W){
  if(!W||FPlatformMisc::GetEnvironmentVariable(TEXT("RB_CAMPFIRE"))==TEXT("0"))return false;
  auto Load=[](const TCHAR* Path){return LoadObject<UMaterialInterface>(nullptr,Path,nullptr,LOAD_NoWarn|LOAD_NoRedirects);};
  auto* Mesh=LoadObject<UStaticMesh>(nullptr,TEXT("/Game/L00Camp/Camp/StaticMeshes/Camp.Camp"),nullptr,LOAD_NoWarn|LOAD_NoRedirects);
  UMaterialInterface* Spot=Load(TEXT("/Game/L00Camp/M_Spot.M_Spot"));
  UMaterialInterface* Ash=Load(TEXT("/Game/L00Camp/M_Ash.M_Ash"));
  if(!Mesh||!Spot||!Ash)return false;
  // Prop height, then the floor under it and its normal (measured from the BSP).
  static const struct{float X,Y,Prop,Floor,NX,NY,NZ,Yaw;} Beds[]={
   {920.7f,-2759.f,339.f,337.6f,-.244f,.174f,.954f,359.f},
   {1578.4f,240.5f,-416.f,-415.8f,0.f,0.f,1.f,0.f},
   {1951.9f,1238.8f,-409.f,-410.f,-.097f,-.036f,.995f,70.f},
   {915.2f,666.f,-415.7f,-415.8f,0.f,0.f,1.f,140.f},
   {1777.f,669.f,-534.f,-534.1f,-.008f,.147f,.989f,240.f}};
  int32 Built=0;
  for(TActorIterator<AStaticMeshActor> It(W);It;++It){
   auto* C=It->GetStaticMeshComponent();
   if(!C||!C->GetStaticMesh()||C->GetStaticMesh()->GetName()!=TEXT("Detail001"))continue;
   for(const auto& Bed:Beds){
    if(!It->GetActorLocation().Equals(At(Bed.X,Bed.Y,Bed.Prop),10.))continue;
    // Owned by the prop actor, so switching maps hides them with the scene.
    AActor* Actor=*It;
    const FVector Normal=FVector(Bed.NX,-Bed.NY,Bed.NZ).GetSafeNormal();
    const FVector Floor=At(Bed.X,Bed.Y,Bed.Floor);
    const FQuat Turn=FQuat(Normal,FMath::DegreesToRadians(-Bed.Yaw));
    const FQuat Lie=Turn*FQuat::FindBetweenNormals(FVector::UpVector,Normal);
    auto* Logs=NewObject<UStaticMeshComponent>(Actor);
    Logs->SetMobility(EComponentMobility::Movable);
    Logs->SetStaticMesh(Mesh);
    Logs->SetCollisionEnabled(ECollisionEnabled::NoCollision);
    Logs->bReceivesDecals=false;
    Logs->RegisterComponent();
    Logs->SetWorldLocationAndRotation(Floor,Lie);
    // A decal projects along its X axis: point it into the floor.
    const FQuat Down=Turn*FRotationMatrix::MakeFromX(-Normal).ToQuat();
    auto Add=[&](UMaterialInterface* Material,float HalfY,float HalfZ,int32 Order){
     auto* Decal=NewObject<UDecalComponent>(Actor);
     Decal->SetDecalMaterial(Material);
     Decal->DecalSize=FVector(12.f*2.54f,HalfY*2.54f,HalfZ*2.54f);
     Decal->SortOrder=Order;
     Decal->FadeScreenSize=.001f;
     Decal->RegisterComponent();
     Decal->SetWorldLocationAndRotation(Floor,Down);
    };
    Add(Spot,54.f,54.f,1);
    Add(Ash,33.f,35.f,2);
    // Only the mesh: scene switching toggles the actor itself.
    C->SetVisibility(false,false);
    ++Built;
    break;
   }
  }
  UE_LOG(LogTemp,Display,TEXT("Campfire beds=%d"),Built);
  return Built>0;
 }
};
