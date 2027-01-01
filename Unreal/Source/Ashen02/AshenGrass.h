#pragma once

#include "CoreMinimal.h"
#include "AshenMaps.h"
#include "Components/InstancedStaticMeshComponent.h"
#include "Dom/JsonObject.h"
#include "Engine/StaticMesh.h"
#include "Engine/World.h"
#include "EngineUtils.h"
#include "GameFramework/Actor.h"
#include "HAL/PlatformMisc.h"
#include "Materials/MaterialInstanceDynamic.h"
#include "Misc/FileHelper.h"
#include "Misc/Paths.h"
#include "Serialization/JsonSerializer.h"

namespace Ashen {

// Grass touch (pilot C, Docs/PLAN-PODMIANA.md): tufts, weeds and undergrowth
// bend away from feet, lie flat under bodies, spring back in 3-6 s and can be
// cut by a sharp sword strike (moment/arc reported by FImpacts). Cut tufts
// stay short and throw a few blades that fall and fade. Bushes, saplings,
// herbs and trees are never touched: they may hide enemies or collide in
// Source. Pure decoration, no collision. RB_GRASS_TOUCH=0 switches it off.
// Per-instance data of M_Veg: 10-11 bend XY, 12 flat, 13 cut (veg_import.py).
class FGrassTouch {
public:
 struct FToucher { FVector Feet=FVector::ZeroVector; float Radius=55.f; bool Body=false; };
private:
 static constexpr int32 MaxParticles=96;
 static constexpr float CutReach=210.f; // arm and blade
 struct FComp { TWeakObjectPtr<UInstancedStaticMeshComponent> ISM; TArray<FVector> Pos; };
 struct FState { float BendX=0.f,BendY=0.f,Flat=0.f,Cut=0.f,LastTouch=-10.f,Recover=0.f,Hold=12.f; bool BodyHold=false;  float ShownX=0.f,ShownY=0.f,ShownFlat=0.f;
  bool Moved() const{return FMath::Abs(BendX-ShownX)+FMath::Abs(BendY-ShownY)+FMath::Abs(Flat-ShownFlat)>.01f;}
 };
 struct FParticle { bool Live=false; FVector At=FVector::ZeroVector,Vel=FVector::ZeroVector; float Life=0.f,Spin=0.f,Yaw=0.f; };
 TArray<FComp> Comps;
 TMap<FIntPoint,TArray<uint64>> Grid; // 150 cm cells -> (comp<<32)|instance
 TMap<uint64,FState> States;
 TArray<FParticle> Particles;
 UInstancedStaticMeshComponent* BladeISM=nullptr;
 UMaterialInstanceDynamic* BladeMID=nullptr;
 TWeakObjectPtr<AActor> BladeActor;
 float Time=0.f,DemoCutAt=-1.f,DemoPeriod=0.f;
 int32 MapNow=-1;
 bool On=false,Logged=false;
 FRandomStream Random{4213};

 static bool IsEnv(const TCHAR* N,const TCHAR* V){return FPlatformMisc::GetEnvironmentVariable(N)==V;}
 static uint64 Key(int32 C,int32 I){return (uint64(uint32(C))<<32)|uint32(I);}
 float Hash01(uint64 K) const { return float(((K*2654435761ull)>>32)&1023)/1023.f; }

 void WriteState(int32 C,int32 I,FState& S){
  S.ShownX=S.BendX;S.ShownY=S.BendY;S.ShownFlat=S.Flat;
  auto* ISM=Comps[C].ISM.Get(); if(!ISM)return;
  ISM->SetCustomDataValue(I,10,S.BendX,false);
  ISM->SetCustomDataValue(I,11,S.BendY,false);
  ISM->SetCustomDataValue(I,12,S.Flat,false);
  ISM->SetCustomDataValue(I,13,S.Cut,false);
 }
 void SpawnBlade(const FVector& At,const FVector& Forward){
  for(int32 I=0;I<Particles.Num();++I){
   FParticle& P=Particles[I]; if(P.Live)continue;
   P.Live=true; P.At=At; P.Life=.9f; P.Yaw=Random.FRandRange(0.f,6.283f); P.Spin=Random.FRandRange(-9.f,9.f);
   const FVector Side(-Forward.Y,Forward.X,0.f);
   P.Vel=Forward*Random.FRandRange(120.f,300.f)+Side*Random.FRandRange(-90.f,90.f)+FVector(0,0,Random.FRandRange(170.f,320.f));
   return;
  }
 }
 void TickParticles(float Dt){
  if(!BladeISM)return;
  for(int32 I=0;I<Particles.Num();++I){
   FParticle& P=Particles[I];
   if(!P.Live)continue;
   P.Life-=Dt; P.Vel.Z-=980.f*Dt; P.At+=P.Vel*Dt; P.Yaw+=P.Spin*Dt;
   if(P.Life<=0.f)P.Live=false;
   const float S=P.Live?FMath::Min(.32f,.32f*P.Life/.25f):0.f;
   BladeISM->SetCustomDataValue(I,3,P.At.X,false); BladeISM->SetCustomDataValue(I,4,P.At.Y,false); BladeISM->SetCustomDataValue(I,5,P.At.Z,false);
   BladeISM->UpdateInstanceTransform(I,FTransform(FQuat(FVector::UpVector,P.Yaw),P.At,FVector(S)),true,false,true);
  }
 }

public:
 bool Enabled() const { return On; }
 // After FVeg::Load of the same map: adopt its instanced components by mesh name.
 void Load(UWorld* W,const FString& Base,int32 Map){
  On=!IsEnv(TEXT("RB_GRASS_TOUCH"),TEXT("0"));
  if(!On||!W||Map<0||Map>=MapCount||MapNow==Map)return;
  Unload(MapNow);
  const FString Folder=Base/(FString(MapTag(Map))+TEXT("Veg"));
  FString Text; TSharedPtr<FJsonObject> Meta;
  TArray<uint8> Raw;
  if(!FFileHelper::LoadFileToString(Text,*(Folder/TEXT("meta.json")))||
     !FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Text),Meta)||!Meta.IsValid()||
     !FFileHelper::LoadFileToArray(Raw,*(Folder/TEXT("veg.bin")))||Raw.Num()<12||FMemory::Memcmp(Raw.GetData(),"VG01",4)!=0)return;
  const TArray<TSharedPtr<FJsonValue>>* Kinds=nullptr;
  uint32 Count=0,Total=0; FMemory::Memcpy(&Count,Raw.GetData()+4,4); FMemory::Memcpy(&Total,Raw.GetData()+8,4);
  if(!Meta->TryGetArrayField(TEXT("kinds"),Kinds)||Count==0||Count>64||Kinds->Num()!=int32(Count))return;
  const int64 Head=12+int64(Count)*8;
  struct FRow{float X,Y,Z,Yaw,Scale,Nx,Ny,R,G,B,Rank,Dense;};
  if(Raw.Num()!=Head+int64(Total)*sizeof(FRow))return;
  const FRow* Rows=reinterpret_cast<const FRow*>(Raw.GetData()+Head);
  // Instanced components of FVeg, by static mesh name SM_<kind>.
  TMap<FString,UInstancedStaticMeshComponent*> ByMesh;
  for(TActorIterator<AActor> It(W);It;++It){
   TArray<UInstancedStaticMeshComponent*> Found; It->GetComponents<UInstancedStaticMeshComponent>(Found);
   for(auto* C:Found)if(C->GetStaticMesh())ByMesh.Add(C->GetStaticMesh()->GetName(),C);
  }
  int32 Kept=0;
  for(uint32 K=0;K<Count;++K){
   uint32 Range[2]; FMemory::Memcpy(Range,Raw.GetData()+12+K*8,8);
   const FString Kind=(*Kinds)[K]->AsString();
   FString Layer=Kind; int32 CutAt=0; if(Kind.FindChar(TEXT('_'),CutAt))Layer=Kind.Left(CutAt);
   if(Layer!=TEXT("green")&&Layer!=TEXT("dry")&&Layer!=TEXT("weed")&&Layer!=TEXT("under"))continue; // no bushes/herbs/trees
   auto* ISM=ByMesh.FindRef(TEXT("SM_")+Kind);
   if(!ISM||ISM->GetInstanceCount()!=int32(Range[1]))continue;
   const int32 Ci=Comps.AddDefaulted();
   FComp& C=Comps[Ci]; C.ISM=ISM; C.Pos.Reserve(Range[1]);
   for(uint32 I=Range[0];I<Range[0]+Range[1];++I){
    const FVector P(Rows[I].X,Rows[I].Y,Rows[I].Z);
    const int32 Ii=C.Pos.Add(P);
    Grid.FindOrAdd(FIntPoint(FMath::FloorToInt32(P.X/150.f),FMath::FloorToInt32(P.Y/150.f))).Add(Key(Ci,Ii));
    ++Kept;
   }
  }
  if(Comps.IsEmpty())return;
  MapNow=Map;
  // Flying blades: one small instanced tuft, own MID so SwayTime is ours.
  if(auto* Parent=LoadObject<UMaterialInterface>(nullptr,TEXT("/Game/Veg/M_Veg.M_Veg"),nullptr,LOAD_NoWarn|LOAD_Quiet)){
   if(auto* Mesh=LoadObject<UStaticMesh>(nullptr,TEXT("/Game/Veg/SM_green_a.SM_green_a"),nullptr,LOAD_NoWarn|LOAD_Quiet)){
    AActor* A=W->SpawnActor<AActor>(); BladeActor=A;
    BladeMID=UMaterialInstanceDynamic::Create(Parent,W);
    BladeMID->SetScalarParameterValue(TEXT("FadeStart"),9000.f); BladeMID->SetScalarParameterValue(TEXT("FadeEnd"),12000.f);
    BladeMID->SetVectorParameterValue(TEXT("Wind"),FLinearColor(1,0,0,0));
    auto* C=NewObject<UInstancedStaticMeshComponent>(A); A->SetRootComponent(C);
    C->SetStaticMesh(Mesh); C->SetMaterial(0,BladeMID); C->SetMobility(EComponentMobility::Movable);
    C->SetCollisionEnabled(ECollisionEnabled::NoCollision); C->SetCastShadow(false);
    C->bAffectDistanceFieldLighting=false; C->bAffectDynamicIndirectLighting=false; C->bVisibleInRayTracing=false;
    C->SetNumCustomDataFloats(14);
    TArray<FTransform> Where; TArray<float> Data;
    for(int32 I=0;I<MaxParticles;++I){ Where.Add(FTransform(FQuat::Identity,FVector(0,0,-100000.f),FVector::ZeroVector)); Data.Append({.08f,.1f,.026f,0.f,0.f,-100000.f,0.f,.5f,0.f,0.f,0.f,0.f,0.f,0.f}); }
    C->AddInstances(Where,false,true,false); C->SetCustomData(0,MaxParticles-1,Data,false);
    C->RegisterComponent(); BladeISM=C; Particles.SetNum(MaxParticles);
   }
  }
  const FString Demo=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_GRASS_DEMO_CUT"));
  DemoCutAt=Demo.IsEmpty()?-1.f:FCString::Atof(*Demo); DemoPeriod=Demo.IsEmpty()?0.f:7.f;
  UE_LOG(LogTemp,Display,TEXT("GrassTouch map=%s comps=%d plants=%d blades=%d"),MapTag(Map),Comps.Num(),Kept,BladeISM?MaxParticles:0);
 }
 void Unload(int32 Map){
  if(MapNow<0||(Map>=0&&Map!=MapNow))return;
  // Restore touched instances before the components die with the map.
  for(auto& Pair:States){ const int32 C=int32(Pair.Key>>32),I=int32(Pair.Key&0xffffffff); if(Comps.IsValidIndex(C)){FState Plain;WriteState(C,I,Plain);} }
  States.Reset(); Grid.Reset(); Comps.Reset(); Particles.Reset();
  if(auto* A=BladeActor.Get())A->Destroy();
  BladeISM=nullptr; BladeMID=nullptr; BladeActor.Reset(); MapNow=-1; Logged=false;
 }
 // A sharp strike from FImpacts: cut every tuft/weed in the blade arc.
 void Cut(const FVector& Origin,const FVector& ForwardIn){
  if(!On||MapNow<0)return;
  FVector Fwd=ForwardIn; Fwd.Z=0.f; Fwd=Fwd.GetSafeNormal(); if(Fwd.IsNearlyZero())return;
  int32 CutN=0,Blades=0;
  const FIntPoint C0(FMath::FloorToInt32((Origin.X-CutReach)/150.f),FMath::FloorToInt32((Origin.Y-CutReach)/150.f));
  const FIntPoint C1(FMath::FloorToInt32((Origin.X+CutReach)/150.f),FMath::FloorToInt32((Origin.Y+CutReach)/150.f));
  for(int32 Cx=C0.X;Cx<=C1.X;++Cx)for(int32 Cy=C0.Y;Cy<=C1.Y;++Cy){
   const auto* Cell=Grid.Find(FIntPoint(Cx,Cy)); if(!Cell)continue;
   for(uint64 K:*Cell){
    const int32 C=int32(K>>32),I=int32(K&0xffffffff);
    const FVector& P=Comps[C].Pos[I];
    const FVector D=P-Origin; const float Dist=FVector(D.X,D.Y,0.f).Size();
    if(Dist<25.f||Dist>CutReach||FMath::Abs(D.Z)>160.f)continue;
    if(FVector::DotProduct(FVector(D.X,D.Y,0.f)/Dist,Fwd)<.45f)continue; // ~63 deg half-arc
    FState& S=States.FindOrAdd(K); if(S.Recover<=0.f)S.Recover=3.f+3.f*Hash01(K);
    if(S.Cut>.05f)continue;
    S.Cut=.85f+.15f*Hash01(K^0x9e3779b9ull); WriteState(C,I,S); ++CutN;
    if(Blades<28){ SpawnBlade(P+FVector(0,0,Random.FRandRange(18.f,34.f)),Fwd); ++Blades; }
   }
  }
  UE_LOG(LogTemp,Display,TEXT("GrassTouch cut at=%.0f,%.0f cut=%d blades=%d"),Origin.X,Origin.Y,CutN,Blades);
 }
 void Tick(float Dt,const FVector& Camera,const FVector& Forward,const TArray<FToucher>& Touchers,float* OutCostMs=nullptr){
  if(OutCostMs)*OutCostMs=0.f;
  if(!On||MapNow<0||Comps.IsEmpty())return;
  const double T0=FPlatformTime::Seconds();
  Time+=FMath::Clamp(Dt,0.f,.1f);
  if(BladeMID)BladeMID->SetScalarParameterValue(TEXT("SwayTime"),Time);
  // Capture-only demo strike (RB_GRASS_DEMO_CUT=<s>), the real one comes from FImpacts.
  if(DemoCutAt>=0.f&&Time>=DemoCutAt){ Cut(Camera-FVector(0,0,150.f),Forward); DemoCutAt=DemoPeriod>0.f?Time+DemoPeriod:-1.f; }
  // Touch: bend away, flatten; bodies hold the grass down while present.
  for(const FToucher& T:Touchers){
   const float R=T.Radius;
   const FIntPoint C0(FMath::FloorToInt32((T.Feet.X-R)/150.f),FMath::FloorToInt32((T.Feet.Y-R)/150.f));
   const FIntPoint C1(FMath::FloorToInt32((T.Feet.X+R)/150.f),FMath::FloorToInt32((T.Feet.Y+R)/150.f));
   for(int32 Cx=C0.X;Cx<=C1.X;++Cx)for(int32 Cy=C0.Y;Cy<=C1.Y;++Cy){
    const auto* Cell=Grid.Find(FIntPoint(Cx,Cy)); if(!Cell)continue;
    for(uint64 K:*Cell){
     const int32 C=int32(K>>32),I=int32(K&0xffffffff);
     const FVector& P=Comps[C].Pos[I];
     const FVector D=FVector(P.X-T.Feet.X,P.Y-T.Feet.Y,0.f); const float Dist=D.Size();
     if(Dist>R||FMath::Abs(P.Z-T.Feet.Z)>140.f)continue;
     const float W=1.f-Dist/R; const FVector Dir=Dist>1.f?D/Dist:FVector(1,0,0);
     FState& S=States.FindOrAdd(K); if(S.Recover<=0.f){S.Recover=3.f+3.f*Hash01(K);S.Hold=10.f+5.f*Hash01(K^0x85ebca6bull);}
     const bool Core=Dist<=(T.Body?70.f:45.f);
     S.BendX=Dir.X*(Core?.35f:W)*(T.Body?.55f:1.f); S.BendY=Dir.Y*(Core?.35f:W)*(T.Body?.55f:1.f);
     S.Flat=FMath::Max(S.Flat,Core?.95f:(T.Body?.8f:W*.35f)); S.LastTouch=Time; S.BodyHold=T.Body;
     if(S.Moved())WriteState(C,I,S);
    }
   }
  }
  // Recovery in 3-6 s per tuft (stored in State.Recover); cut stays.
  if(Dt>0.f){
   TArray<uint64> Dead;
   for(auto& Pair:States){
    FState& S=Pair.Value; if(Time-S.LastTouch<S.Hold)continue; // lies 10-15 s, then rises in Recover s
    const float K2=FMath::Exp(-Dt*3.f/S.Recover);
    S.BendX*=K2; S.BendY*=K2; S.Flat*=K2; S.BodyHold=false;
    const bool Up=FMath::Abs(S.BendX)<.01f&&FMath::Abs(S.BendY)<.01f&&S.Flat<.01f;
    if(Up)S.BendX=S.BendY=S.Flat=0.f; // stands exactly as before
    if(S.Moved()||(Up&&(S.ShownX!=0.f||S.ShownY!=0.f||S.ShownFlat!=0.f)))WriteState(int32(Pair.Key>>32),int32(Pair.Key&0xffffffff),S);
    if(Up&&S.Cut<=0.f)Dead.Add(Pair.Key);
   }
   for(uint64 K:Dead)States.Remove(K);
  }
  // SetCustomDataValue already queues a delta update of the changed instances;
  // MarkRenderStateDirty would rebuild all (up to 60000) of them every frame.
  TickParticles(Dt);
  (void)Logged;
  if(OutCostMs)*OutCostMs=float(1000.*(FPlatformTime::Seconds()-T0));
 }
};

} // namespace Ashen
