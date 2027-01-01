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
 TArray<FVector> Verts; // water surface points; every 3 form a triangle
 FBox Bounds=FBox(ForceInit);
public:
 void Reset(){ Show(false); }
 // Lowest water surface above At whose triangle contains At in XY projection.
 // False outside the bounding box or every triangle: no water here.
 bool LevelAt(const FVector& At,double& OutZ) const{
  if(Verts.Num()<3||!Bounds.IsInsideOrOn(FVector(At.X,At.Y,Bounds.GetCenter().Z)))return false;
  bool Found=false;double Best=TNumericLimits<double>::Max();
  for(int32 I=0;I+2<Verts.Num();I+=3){
   const FVector& A=Verts[I];const FVector& B=Verts[I+1];const FVector& C=Verts[I+2];
   const double D=(B.Y-C.Y)*(A.X-C.X)+(C.X-B.X)*(A.Y-C.Y);
   if(FMath::Abs(D)<1.e-9)continue;
   const double U=((B.Y-C.Y)*(At.X-C.X)+(C.X-B.X)*(At.Y-C.Y))/D;
   const double V=((C.Y-A.Y)*(At.X-C.X)+(A.X-C.X)*(At.Y-C.Y))/D;
   const double W=1.-U-V;
   if(U<-1.e-6||V<-1.e-6||W<-1.e-6)continue;
   const double Z=U*A.Z+V*B.Z+W*C.Z;
   if(Z>=At.Z&&Z<Best){Best=Z;Found=true;}
  }
  if(Found)OutZ=Best;
  return Found;
 }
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
   Verts.Add(P.Last());Bounds+=P.Last();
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
