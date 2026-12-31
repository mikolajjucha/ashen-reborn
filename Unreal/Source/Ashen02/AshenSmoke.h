#pragma once

#include "CoreMinimal.h"
#include "Components/InstancedStaticMeshComponent.h"
#include "Engine/StaticMesh.h"
#include "Engine/World.h"
#include "GameFramework/Actor.h"
#include "Materials/MaterialInterface.h"
#include "Misc/FileHelper.h"
#include "Serialization/JsonSerializer.h"

namespace Ashen {

// L00 env_smokestack emitters exported by Tools/l00_smoke.py. One
// InstancedStaticMeshComponent of engine planes per SmokeMaterial; a
// fixed particle pool per material is reused round-robin, so Tick never
// allocates. Per-instance custom data: 0 = alpha, 1..3 = rendercolor.
// Event-driven emitters (door dust, cut rope, shaft rays) stay off
// until Burst(name); names may repeat, all matches start.
class FSmoke {
 struct FPool {
  TWeakObjectPtr<UInstancedStaticMeshComponent> Comp;
  int32 Capacity=0,Next=0,Alive=0;
 };
 struct FEmitter {
  FString Name;
  FVector Origin=FVector::ZeroVector,Dir=FVector::UpVector,Wind=FVector::ZeroVector;
  FLinearColor Tint=FLinearColor::White;
  float Alpha=.25f,Rate=0.f,Life=4.f,SpeedCm=0.f,SpreadCm=0.f,SpreadSpeedCm=0.f;
  float StartCm=10.f,EndCm=10.f,MaxDistCm=5000.f,MaxDistSq=25000000.f,Twist=0.f,Roll=0.f;
  int32 Pool=-1;
  bool Enabled=false,Event=false,InRange=false;
  float Accum=0.f,BurstLeft=0.f;
  FRandomStream Rand{1};
 };
 struct FParticle {
  bool Alive=false;
  int32 Emitter=-1;
  FVector Pos=FVector::ZeroVector,Vel=FVector::ZeroVector;
  float Age=0.f,Life=1.f,Roll=0.f,RollSpeed=0.f;
 };
 TArray<FPool> Pools;
 TArray<FEmitter> Emitters;
 TArray<FParticle> Particles; // one slot per instance, pool-major order
 TArray<int32> PoolFirst;     // first particle slot of each pool
 bool Loaded=false,MasterVisible=false;
 uint32 MapId=MAX_uint32;

 static FVector Game(float X,float Y,float Z){return FVector(X-1408.f,320.f-Y,Z+416.f)*2.54f;}
 static float GetNum(const TSharedPtr<FJsonObject>& O,const TCHAR* Key,float Fallback=0.f){
  double V=0.;return O->TryGetNumberField(Key,V)?float(V):Fallback;
 }
 static FVector GetVec(const TSharedPtr<FJsonObject>& O,const TCHAR* Key){
  const TArray<TSharedPtr<FJsonValue>>* A=nullptr;
  if(!O->TryGetArrayField(Key,A)||A->Num()!=3)return FVector::ZeroVector;
  return FVector((*A)[0]->AsNumber(),(*A)[1]->AsNumber(),(*A)[2]->AsNumber());
 }
 void Spawn(FEmitter& E,int32 EmitterIndex){
  if(E.Pool<0)return;
  FPool& Pool=Pools[E.Pool];
  auto* C=Pool.Comp.Get();
  if(!C||!Pool.Capacity)return;
  const int32 Slot=Pool.Next;Pool.Next=(Pool.Next+1)%Pool.Capacity;
  FParticle& P=Particles[PoolFirst[E.Pool]+Slot];
  FVector Perp1=FVector::CrossProduct(E.Dir,FVector::UpVector);
  if(Perp1.SizeSquared()<.01f)Perp1=FVector::CrossProduct(E.Dir,FVector::ForwardVector);
  Perp1.Normalize();
  const FVector Perp2=FVector::CrossProduct(E.Dir,Perp1);
  const float Angle=E.Rand.FRandRange(0.f,2.f*PI);
  const float Radius=E.SpreadCm*FMath::Sqrt(E.Rand.FRand());
  P.Pos=E.Origin+(Perp1*FMath::Cos(Angle)+Perp2*FMath::Sin(Angle))*Radius;
  P.Vel=E.Dir*E.SpeedCm+(Perp1*E.Rand.FRandRange(-1.f,1.f)+Perp2*E.Rand.FRandRange(-1.f,1.f))*E.SpreadSpeedCm;
  P.Age=0.f;P.Life=E.Life;P.Emitter=EmitterIndex;
  P.Roll=E.Roll>0.f?E.Rand.FRandRange(0.f,360.f):0.f;
  P.RollSpeed=FMath::Clamp(E.Twist*15.f,-360.f,360.f);
  if(!P.Alive){P.Alive=true;++Pool.Alive;}
  C->SetCustomDataValue(Slot,1,E.Tint.R,false);
  C->SetCustomDataValue(Slot,2,E.Tint.G,false);
  C->SetCustomDataValue(Slot,3,E.Tint.B,false);
 }

public:
 int32 EmitterCount() const{return Emitters.Num();}
 int32 EnabledCount() const{int32 N=0;for(const FEmitter& E:Emitters)N+=E.Enabled?1:0;return N;}
 int32 DisabledCount() const{return EmitterCount()-EnabledCount();}
 bool IsLoaded() const{return Loaded;}

 uint32 SceneIndex=0;
 void Load(UWorld* W,const FString& Base,const FString& Subdir=TEXT("L00Smoke"),uint32 SceneIdx=0){
  if(Loaded||!W)return;
  SceneIndex=SceneIdx;
  FString Json;TSharedPtr<FJsonObject> Root;
  const FString Path=Base/(Subdir/TEXT("smoke.json"));
  if(!FFileHelper::LoadFileToString(Json,*Path)||
     !FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Json),Root)||!Root.IsValid())return;
  const TArray<TSharedPtr<FJsonValue>>* MatRows=nullptr;
  const TArray<TSharedPtr<FJsonValue>>* Rows=nullptr;
  if(!Root->TryGetArrayField(TEXT("materials"),MatRows)||
     !Root->TryGetArrayField(TEXT("emitters"),Rows))return;
  UStaticMesh* Plane=LoadObject<UStaticMesh>(nullptr,TEXT("/Engine/BasicShapes/Plane.Plane"),nullptr,LOAD_NoWarn|LOAD_NoRedirects);
  if(!Plane)return;
  // Material key -> pool, only for materials imported under /Game/L00Smoke.
  TMap<FString,int32> PoolByKey;
  TArray<int32> Need;
  for(const auto& Row:*MatRows){
   if(!Row.IsValid()||Row->Type!=EJson::Object)continue;
   const auto O=Row->AsObject();FString Key,Asset;
   if(!O->TryGetStringField(TEXT("key"),Key)||!O->TryGetStringField(TEXT("ue_material"),Asset))continue;
   auto* Material=LoadObject<UMaterialInterface>(nullptr,*Asset,nullptr,LOAD_NoWarn|LOAD_NoRedirects);
   if(!Material)continue;
   AActor* Actor=W->SpawnActor<AActor>();
   if(!Actor)continue;
   auto* Comp=NewObject<UInstancedStaticMeshComponent>(Actor);
   Actor->SetRootComponent(Comp);
   Comp->SetStaticMesh(Plane);Comp->SetMaterial(0,Material);
   Comp->SetMobility(EComponentMobility::Movable);
   Comp->SetCollisionEnabled(ECollisionEnabled::NoCollision);
   Comp->SetCastShadow(false);Comp->SetNumCustomDataFloats(4);
   Comp->RegisterComponent();Comp->SetVisibility(false);
   PoolByKey.Add(Key,Pools.Num());
   Pools.Add({Comp,0,0});Need.Add(0);
  }
  if(Pools.IsEmpty())return;
  Emitters.Reserve(Rows->Num());
  for(const auto& Row:*Rows){
   if(!Row.IsValid()||Row->Type!=EJson::Object)continue;
   const auto O=Row->AsObject();FString MatKey;
   O->TryGetStringField(TEXT("material"),MatKey);
   const int32* PoolIndex=PoolByKey.Find(MatKey);
   FEmitter E;
   O->TryGetStringField(TEXT("name"),E.Name);
   const FVector Origin=GetVec(O,TEXT("origin")),Angles=GetVec(O,TEXT("angles"));
   E.Origin=Game(float(Origin.X),float(Origin.Y),float(Origin.Z));
   const float Pitch=FMath::DegreesToRadians(float(Angles.X));
   const float Yaw=FMath::DegreesToRadians(float(Angles.Y));
   const FVector SrcDir(FMath::Cos(Pitch)*FMath::Cos(Yaw),FMath::Cos(Pitch)*FMath::Sin(Yaw),-FMath::Sin(Pitch));
   E.Dir=FVector(SrcDir.X,-SrcDir.Y,SrcDir.Z);
   if(E.Dir.SizeSquared()<.01f)E.Dir=FVector::UpVector;else E.Dir.Normalize();
   const float WindYaw=FMath::DegreesToRadians(GetNum(O,TEXT("wind_angle")));
   E.Wind=FVector(FMath::Cos(WindYaw),-FMath::Sin(WindYaw),0.f)*GetNum(O,TEXT("wind_speed"))*2.54f;
   const FVector Colour=GetVec(O,TEXT("rendercolor"));
   E.Tint=FLinearColor(float(Colour.X)/255.f,float(Colour.Y)/255.f,float(Colour.Z)/255.f);
   E.Alpha=FMath::Clamp(GetNum(O,TEXT("renderamt"),255.f)/255.f,0.f,1.f);
   E.Rate=FMath::Max(GetNum(O,TEXT("rate")),0.f);
   E.SpeedCm=GetNum(O,TEXT("speed"))*2.54f;
   const float Jet=GetNum(O,TEXT("jet_length"));
   E.Life=FMath::Clamp(E.SpeedCm>2.54f?Jet*2.54f/E.SpeedCm:4.f,.4f,20.f);
   E.SpreadCm=GetNum(O,TEXT("base_spread"))*2.54f;
   E.SpreadSpeedCm=GetNum(O,TEXT("spread_speed"))*2.54f;
   E.StartCm=GetNum(O,TEXT("start_size"))*2.54f;
   E.EndCm=GetNum(O,TEXT("end_size"))*2.54f;
   E.MaxDistCm=FMath::Max(GetNum(O,TEXT("max_dist"),2000.f),1.f)*2.54f;
   E.MaxDistSq=E.MaxDistCm*E.MaxDistCm;
   E.Twist=GetNum(O,TEXT("twist"));E.Roll=GetNum(O,TEXT("roll"));
   E.Pool=PoolIndex?*PoolIndex:-1;
   O->TryGetBoolField(TEXT("enabled"),E.Enabled);
   O->TryGetBoolField(TEXT("event_driven"),E.Event);
   E.Rand.Initialize(1237+Emitters.Num()*7919);
   if(E.Pool>=0)Need[E.Pool]+=int32(FMath::CeilToFloat(E.Rate*E.Life));
   Emitters.Add(MoveTemp(E));
  }
  // Fixed pools: steady need plus burst headroom, capped per material.
  PoolFirst.SetNum(Pools.Num());
  int32 Total=0;
  for(int32 I=0;I<Pools.Num();++I){
   Pools[I].Capacity=FMath::Clamp(Need[I]+48,32,384);
   PoolFirst[I]=Total;Total+=Pools[I].Capacity;
   auto* Comp=Pools[I].Comp.Get();
   const FTransform Zero(FQuat::Identity,FVector::ZeroVector,FVector::ZeroVector);
   for(int32 S=0;S<Pools[I].Capacity;++S){Comp->AddInstance(Zero);Comp->SetCustomDataValue(S,0,0.f,false);}
   Comp->MarkRenderStateDirty();
  }
  Particles.SetNum(Total);
  Loaded=Emitters.Num()>0;
 }

 // Master visibility (L00 only); call SetMap on map changes instead.
 void Show(bool Visible){
  if(MasterVisible==Visible)return;
  MasterVisible=Visible;
  for(FPool& Pool:Pools)if(auto* C=Pool.Comp.Get())C->SetVisibility(Visible);
 }
 void SetMap(uint32 NewMapId){
  if(NewMapId!=MapId){MapId=NewMapId;Reset();}
  Show(NewMapId==SceneIndex);
 }
 void Reset(){
  for(FParticle& P:Particles)P.Alive=false;
  for(int32 I=0;I<Pools.Num();++I){
   FPool& Pool=Pools[I];Pool.Next=0;Pool.Alive=0;
   if(auto* C=Pool.Comp.Get()){
    const FTransform Zero(FQuat::Identity,FVector::ZeroVector,FVector::ZeroVector);
    for(int32 S=0;S<Pool.Capacity;++S){C->UpdateInstanceTransform(S,Zero,false,false);C->SetCustomDataValue(S,0,0.f,false);}
    C->MarkRenderStateDirty();
   }
  }
  for(FEmitter& E:Emitters){E.Accum=0.f;E.BurstLeft=0.f;}
 }

 // Absolute enabled state from the Bridge SM01 mask (bit i = emitter i,
 // LSB first). Only event-driven emitters follow the mask; constant
 // emitters keep their smoke.json state, so their behaviour never changes.
 void SetEnabled(const uint8* Mask,int32 Count){
  if(!Mask)return;
  const int32 N=FMath::Min(Count,Emitters.Num());
  for(int32 I=0;I<N;++I){
   if(Emitters[I].Event)Emitters[I].Enabled=((Mask[I/8]>>(I%8))&1)!=0;
  }
 }

 // Start every disabled emitter with this targetname (names repeat).
 void Burst(const FString& Name,float Duration=4.f){
  if(Name.IsEmpty())return;
  for(FEmitter& E:Emitters)
   if(E.Name.Equals(Name,ESearchCase::IgnoreCase))E.BurstLeft=FMath::Max(E.BurstLeft,Duration);
 }

 void Tick(float Dt,const FVector& CameraPos){
  if(!Loaded)return;
  Dt=FMath::Clamp(Dt,0.f,.1f);
  if(Dt<=0.f||!MasterVisible)return;
  for(int32 I=0;I<Emitters.Num();++I){
   FEmitter& E=Emitters[I];
   if(E.BurstLeft>0.f)E.BurstLeft-=Dt;
   E.InRange=FVector::DistSquared(E.Origin,CameraPos)<=double(E.MaxDistSq);
   const bool On=E.Enabled||E.BurstLeft>0.f;
   if(!On||E.Pool<0)continue;
   if(!E.InRange){E.Accum=0.f;continue;}
   E.Accum+=E.Rate*Dt;
   int32 Count=int32(E.Accum);E.Accum-=float(Count);
   Count=FMath::Min(Count,16);
   for(int32 S=0;S<Count;++S)Spawn(E,I);
  }
  for(int32 I=0;I<Pools.Num();++I){
   FPool& Pool=Pools[I];
   if(Pool.Alive<=0)continue;
   auto* C=Pool.Comp.Get();
   if(!C)continue;
   bool Dirty=false;
   for(int32 S=0;S<Pool.Capacity;++S){
    FParticle& P=Particles[PoolFirst[I]+S];
    if(!P.Alive)continue;
    P.Age+=Dt;
    const FEmitter& E=Emitters[P.Emitter];
    if(P.Age>=P.Life||!E.InRange){
     P.Alive=false;--Pool.Alive;Dirty=true;
     C->UpdateInstanceTransform(S,FTransform(FQuat::Identity,FVector::ZeroVector,FVector::ZeroVector),false,false);
     C->SetCustomDataValue(S,0,0.f,false);
     continue;
    }
    P.Pos+=(P.Vel+E.Wind)*Dt;
    P.Roll+=P.RollSpeed*Dt;
    const float T=P.Age/P.Life;
    const float Size=FMath::Lerp(E.StartCm,E.EndCm,T);
    if(Size<=.1f){C->SetCustomDataValue(S,0,0.f,false);continue;}
    const float FadeIn=FMath::Clamp(T/.15f,0.f,1.f);
    const float FadeOut=1.f-FMath::Clamp((T-.7f)/.3f,0.f,1.f);
    FVector ToCam=CameraPos-P.Pos;
    if(ToCam.SizeSquared()<1.f)continue;
    ToCam.Normalize();
    const FQuat Face=FQuat::FindBetweenNormals(FVector::UpVector,ToCam);
    const FQuat RollQ(ToCam,FMath::DegreesToRadians(P.Roll));
    const float Scale=Size/100.f;
    C->UpdateInstanceTransform(S,FTransform(RollQ*Face,P.Pos,FVector(Scale,Scale,1.f)),false,false);
    C->SetCustomDataValue(S,0,E.Alpha*FadeIn*FadeOut,false);
    Dirty=true;
   }
   if(Dirty)C->MarkRenderStateDirty();
  }
 }
};

} // namespace Ashen
