#pragma once

#include "CoreMinimal.h"
#include "Components/StaticMeshComponent.h"
#include "Engine/StaticMeshActor.h"
#include "Engine/World.h"
#include "HAL/PlatformMisc.h"
#include "Materials/MaterialInterface.h"
#include "Misc/FileHelper.h"
#include "ProceduralMeshComponent.h"

namespace Ashen {
class FWater {
 TArray<TWeakObjectPtr<AActor>> Surfaces;
public:
 void Reset(){ Show(false); }
 void Show(bool Visible){
  for(auto& S:Surfaces)if(AActor* A=S.Get()) A->SetActorHiddenInGame(!Visible);
 }

 // Called once after loading the L00 exact-material scene. Lab's fallback
 // materials are shared with dry geometry and must never be overridden.
 void Load(UWorld* W,const FString& Base,const TArray<AStaticMeshActor*>& Actors,
           const FString& DataSubdir=TEXT("L00Water"),
           const FString& AssetFolder=TEXT("/Game/L00Water"),
           const TArray<FString>& MaskNames={TEXT("M_nature_water_l8_beneath")},
           const TArray<TPair<FString,FString>>& SurfaceFiles={}) {
  if(!W||!Surfaces.IsEmpty())return;
  TArray<TPair<UStaticMeshComponent*,int32>> Slots;
  for(auto* A:Actors){
   auto* C=A->GetStaticMeshComponent();
   for(int32 I=0;I<C->GetNumMaterials();++I){
    auto* M=C->GetMaterial(I);
    if(M&&MaskNames.Contains(M->GetName()))Slots.Emplace(C,I);
   }
  }
  if(Slots.IsEmpty())return;
  const TArray<TPair<FString,FString>> Files=SurfaceFiles.IsEmpty()
   ? TArray<TPair<FString,FString>>{TPair<FString,FString>(TEXT("surface.bin"),TEXT("M_Water"))}
   : SurfaceFiles;
  for(const auto& File:Files){
  TArray<uint8> Bytes;
  if(!FFileHelper::LoadFileToArray(Bytes,*(Base/(DataSubdir+TEXT("/")+File.Key)))||
     Bytes.Num()<64||Bytes.Num()>(4<<20)||FMemory::Memcmp(Bytes.GetData(),"AW01",4)||
     (Bytes.Num()-4)%60){
   UE_LOG(LogTemp,Warning,TEXT("Water %s/%s not usable, %d bytes"),*DataSubdir,*File.Key,Bytes.Num());
   continue;
  }
  TArray<FVector> P,N;
  TArray<int32> Indices;
  TArray<FVector2D> UV;
  TArray<FProcMeshTangent> T;
  for(int32 Offset=4;Offset<Bytes.Num();Offset+=20){
   float V[5];FMemory::Memcpy(V,Bytes.GetData()+Offset,sizeof(V));
   for(float F:V)if(!FMath::IsFinite(F)||FMath::Abs(F)>32768)return;
   Indices.Add(P.Num());
   P.Add(FVector(V[0]-1408,320-V[1],V[2]+416)*2.54);
   UV.Emplace(V[3],V[4]);
   N.Add(FVector::UpVector);
   T.Emplace(FVector(V[2]<-300?-1.f:1.f,0.f,0.f),false);
  }
  auto* Water=LoadObject<UMaterialInterface>(nullptr,*(AssetFolder+TEXT("/")+File.Value+TEXT(".")+File.Value),nullptr,LOAD_NoWarn);
  // Lit twin of the L00 water (RB_WATER_LIT=0: the first one, which glows).
  if(AssetFolder==TEXT("/Game/L00Water")&&File.Value==TEXT("M_Water")&&
     FPlatformMisc::GetEnvironmentVariable(TEXT("RB_WATER_LIT"))!=TEXT("0"))
   if(auto* Lit=LoadObject<UMaterialInterface>(nullptr,TEXT("/Game/L00Water/M_WaterLit.M_WaterLit"),nullptr,LOAD_NoWarn))
    Water=Lit;
  if(Water && FPlatformMisc::GetEnvironmentVariable(TEXT("RB_WATER_LOOK"))!=TEXT("0")){
   const FString Path=TEXT("/Game/WaterLook/")+DataSubdir+TEXT("/")+File.Value+TEXT(".")+File.Value;
   if(auto* Look=LoadObject<UMaterialInterface>(nullptr,*Path,nullptr,LOAD_NoWarn)){
    Water=Look;
    UE_LOG(LogTemp,Display,TEXT("Water look %s"),*Path);
   }
  }
  auto* Mask=LoadObject<UMaterialInterface>(nullptr,*(AssetFolder+TEXT("/M_Hide.M_Hide")),nullptr,LOAD_NoWarn);
  if(!Water||!Mask)continue;
  auto* A=W->SpawnActor<AActor>();
  if(!A)return;
  auto* C=NewObject<UProceduralMeshComponent>(A);
  A->SetRootComponent(C);
  C->SetCollisionEnabled(ECollisionEnabled::NoCollision);
  C->SetCastShadow(false);
  C->SetMaterial(0,Water);
  C->CreateMeshSection(0,P,Indices,N,UV,TArray<FColor>(),T,false);
  C->RegisterComponent();
  // Mask both co-planar faces without forcing the Nanite sectors to fallback meshes.
  for(auto& S:Slots)S.Key->SetMaterial(S.Value,Mask);
  Surfaces.Add(A);
  UE_LOG(LogTemp,Display,TEXT("Water %s triangles=%d masked slots=%d"),*File.Key,Indices.Num()/3,Slots.Num());
  }
  Reset();
 }
};
}
