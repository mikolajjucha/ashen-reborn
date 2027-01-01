#pragma once

#include "CoreMinimal.h"
#include "HAL/PlatformMisc.h"
#include "AshenLightLib.h"
#include "Components/InstancedStaticMeshComponent.h"
#include "Components/SpotLightComponent.h"
#include "Engine/StaticMesh.h"
#include "Engine/World.h"
#include "GameFramework/Actor.h"
#include "Materials/MaterialInterface.h"
#include "Misc/FileHelper.h"
#include "Serialization/JsonSerializer.h"

namespace Ashen {

// M_Plume: opacity, tint, atlas seed, depth fade, indirect light and age.
// Same render path for scripted smoke, XP01 bursts, impacts and breakables.
struct FPlume {
 static bool Dense(){
  static const bool On=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_PLUME_DENSITY"))!=TEXT("0");
  return On;
 }
 // Bound large translucent quads per view, even when explosions overlap.
 // Area is the approximate solid angle, independent of resolution.
 struct FBudget {
  int32 Near=0;
  float Area=0.f;
  bool Take(float Ratio){
   const bool Close=Ratio>.32f;
   const float Cost=Ratio*Ratio;
   if((Close&&Near>=12)||Area+Cost>4.8f)return false;
   Area+=Cost;Near+=Close;return true;
  }
 };
 static UMaterialInterface* Material(){
  if(FPlatformMisc::GetEnvironmentVariable(TEXT("RB_PLUMES"))==TEXT("0"))return nullptr;
  return LoadObject<UMaterialInterface>(nullptr,TEXT("/Game/SharedMats/M_Plume.M_Plume"),nullptr,LOAD_NoWarn|LOAD_NoRedirects);
 }
 static void Draw(UInstancedStaticMeshComponent* C,int32 I,const FVector& Eye,const FVector& Pos,
                  float Size,float Aspect,float Roll,float Age,float Alpha,FBudget* Budget=nullptr){
  FVector Axis=Eye-Pos;
  const double D=Axis.Size();
  if(D<1.||Size<=.1f){C->SetCustomDataValue(I,0,0.f,false);return;}
  if(Budget){
   Alpha*=FMath::SmoothStep(.3f,1.3f,float(D)/Size);
   Size=FMath::Min(Size,float(D)*.75f);
   if(Alpha<.012f||!Budget->Take(Size/float(D))){
    // Zero scale avoids shading the entire quad even at zero opacity.
    C->UpdateInstanceTransform(I,FTransform(FQuat::Identity,Pos,FVector::ZeroVector),false,false);
    return;
   }
  }
  Axis/=D;
  const FQuat Face=FQuat(Axis,FMath::DegreesToRadians(Roll))*FQuat::FindBetweenNormals(FVector::UpVector,Axis);
  C->UpdateInstanceTransform(I,FTransform(Face,Pos,FVector(Size*Aspect*.01f,Size*.01f/FMath::Abs(Aspect),1.f)),false,false);
  C->SetCustomDataValue(I,0,Alpha*FMath::SmoothStep(.13f,.64f,float(D)/Size),false);
  C->SetCustomDataValue(I,5,FMath::Max(4.f,Size*(Budget?1.12f:.32f)),false);
  C->SetCustomDataValue(I,9,Age,false);
 }
};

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
  bool Soft=false;
 };
 struct FEmitter {
  FString Name;
  FVector Origin=FVector::ZeroVector,Dir=FVector::UpVector,Wind=FVector::ZeroVector;
  FLinearColor Tint=FLinearColor::White;
  float Bounce=0.f;
  float Alpha=.25f,Rate=0.f,Life=4.f,SpeedCm=0.f,SpreadCm=0.f,SpreadSpeedCm=0.f;
  float StartCm=10.f,EndCm=10.f,MaxDistCm=5000.f,MaxDistSq=25000000.f,Twist=0.f,Roll=0.f;
  int32 Pool=-1;
  bool Enabled=false,Event=false,InRange=false,Mote=false,Lit=false;
  float Accum=0.f,BurstLeft=0.f;
  bool Heavy=false;
  FRandomStream Rand{1};
 };
 struct FParticle {
  bool Alive=false;
  int32 Emitter=-1;
  FVector Pos=FVector::ZeroVector,Vel=FVector::ZeroVector;
  float Age=0.f,Life=1.f,Roll=0.f,RollSpeed=0.f;
  float Aspect=1.f,Scale=1.f,Start=0.f,End=0.f,Opacity=0.f;
 };
 // Game thread only. Show selects the currently visible map. Neither a
 // damage event nor breaking a board needs to allocate a component.
 inline static FSmoke* Active=nullptr;
 int32 ImpactPool=-1;
 float LogTime=0.f;
 FRandomStream DustRand{8997};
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
  if(Pool.Soft){
   P.Roll=E.Rand.FRandRange(0.f,360.f);
   P.RollSpeed+=E.Rand.FRandRange(-24.f,24.f);
   P.Aspect=E.Rand.FRandRange(.76f,1.32f);
   P.Scale=E.Rand.FRandRange(.95f,1.48f);
   P.Life*=E.Rand.FRandRange(.76f,1.f);
   if(E.Heavy){
    P.Life=FMath::Min(P.Life,E.Rand.FRandRange(2.35f,3.55f));
    P.Vel.Z+=E.Rand.FRandRange(18.f,68.f);
   }
   const FLinearColor Tint=E.Tint*E.Rand.FRandRange(.76f,1.08f);
   const float Bounce=E.Heavy?FMath::Max(E.Bounce,.09f):E.Bounce;
   const float Data[10]={0.f,Tint.R,Tint.G,Tint.B,E.Rand.FRand(),1.f,Bounce,Bounce*(E.Heavy?.72f:.86f),Bounce*(E.Heavy?.5f:.7f),0.f};
   C->SetCustomData(Slot,MakeArrayView(Data),false);
   return;
  }
  C->SetCustomDataValue(Slot,1,E.Tint.R,false);
  C->SetCustomDataValue(Slot,2,E.Tint.G,false);
  C->SetCustomDataValue(Slot,3,E.Tint.B,false);
 }

public:
 FSmoke()=default;
 FSmoke(FSmoke&&)=default;
 FSmoke& operator=(FSmoke&&)=default;
 ~FSmoke(){if(Active==this)Active=nullptr;}
 static bool Impact(const FVector& At,const FVector& Vel,float Start,float End,float Life,float Alpha,const FLinearColor& Tint){
  if(!Active||Active->ImpactPool<0)return false;
  FSmoke& M=*Active;
  FPool& Pool=M.Pools[M.ImpactPool];
  auto* C=Pool.Comp.Get();if(!C)return false;
  const int32 Slot=Pool.Next;Pool.Next=(Slot+1)%Pool.Capacity;
  FParticle& P=M.Particles[M.PoolFirst[M.ImpactPool]+Slot];
  if(!P.Alive)++Pool.Alive;
  P=FParticle();P.Alive=true;P.Pos=At;P.Vel=Vel;P.Life=Life;
  P.Start=Start;P.End=End;P.Opacity=Alpha;
  P.Roll=M.DustRand.FRandRange(0.f,360.f);P.RollSpeed=M.DustRand.FRandRange(-37.f,37.f);
  P.Aspect=M.DustRand.FRandRange(.74f,1.32f);
  const float Bounce=FPlume::Dense()?.095f:0.f;
  const float Data[10]={0.f,Tint.R,Tint.G,Tint.B,M.DustRand.FRand(),1.f,Bounce,Bounce*.72f,Bounce*.5f,0.f};
  C->SetCustomData(Slot,MakeArrayView(Data),false);
  return true;
 }
 static bool BreakDust(const FVector& At,const FVector& Size,const FVector& Dir,float Width,int32 Count){
  if(!Active||Active->ImpactPool<0)return false;
  FSmoke& M=*Active;
  const FPool& Pool=M.Pools[M.ImpactPool];
  int32 Left=9;
  for(int32 I=0;I<Pool.Capacity;++I){
   const FParticle& P=M.Particles[M.PoolFirst[M.ImpactPool]+I];
   if(P.Alive&&P.Age<.5f&&FVector::DistSquared(P.Pos,At)<8100.)--Left;
  }
  const bool Dense=FPlume::Dense();
  for(int32 I=0;I<FMath::Min(Count,Left);++I){
   const FVector Out=M.DustRand.VRand();
   const FVector V=Dir*M.DustRand.FRandRange(10.f,60.f)+Out*65.+FVector(0,0,35);
   const float Scale=Width*M.DustRand.FRandRange(.55f,.9f);
   if(!Impact(At+Out*Size*.3,V,Scale*.45f,Scale*(Dense?2.3f:1.6f),M.DustRand.FRandRange(.8f,1.6f),Dense?.94f:.56f,FLinearColor(.61f,.52f,.42f)))return false;
  }
  return true;
 }
 int32 EmitterCount() const{return Emitters.Num();}
 int32 EnabledCount() const{int32 N=0;for(const FEmitter& E:Emitters)N+=E.Enabled?1:0;return N;}
 int32 DisabledCount() const{return EmitterCount()-EnabledCount();}
 bool IsLoaded() const{return Loaded;}

 uint32 SceneIndex=0;
 void Load(UWorld* W,const FString& Base,const FString& Subdir=TEXT("L00Smoke"),uint32 SceneIdx=0){
  if(Loaded||!W)return;
  // SetMap runs for unloaded chapters too. Before Load every SceneIndex
  // is zero, so Show(true) on the first map can leave a stale true here.
  // Newly registered pools are hidden. The first Show must synchronize them.
  if(FPlatformMisc::GetEnvironmentVariable(TEXT("RB_SMOKE_SHOW"))!=TEXT("0"))MasterVisible=false;
  SceneIndex=SceneIdx;
  FString Json;TSharedPtr<FJsonObject> Root;
  const FString Path=Base/(Subdir/TEXT("smoke.json"));
  const bool Read=FFileHelper::LoadFileToString(Json,*Path)&&
   FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Json),Root)&&Root.IsValid();
  if(!FLightLib::Get().Smoke(int32(SceneIdx),Read,Root))return;
  const TArray<TSharedPtr<FJsonValue>>* MatRows=nullptr;
  const TArray<TSharedPtr<FJsonValue>>* Rows=nullptr;
  if(!Root->TryGetArrayField(TEXT("materials"),MatRows)||
     !Root->TryGetArrayField(TEXT("emitters"),Rows))return;
  UStaticMesh* Plane=LoadObject<UStaticMesh>(nullptr,TEXT("/Engine/BasicShapes/Plane.Plane"),nullptr,LOAD_NoWarn|LOAD_NoRedirects);
  if(!Plane)return;
  // Material key -> pool, only for materials imported under /Game/L00Smoke.
  TMap<FString,int32> PoolByKey;
  TArray<int32> Need;
  UMaterialInterface* Soft=FPlume::Material();
  auto AddPool=[&](UMaterialInterface* Material){
   AActor* Actor=W->SpawnActor<AActor>();
   if(!Actor)return int32(-1);
   auto* Comp=NewObject<UInstancedStaticMeshComponent>(Actor);
   Actor->SetRootComponent(Comp);
   Comp->SetStaticMesh(Plane);Comp->SetMaterial(0,Material);
   Comp->SetMobility(EComponentMobility::Movable);
   Comp->SetCollisionEnabled(ECollisionEnabled::NoCollision);
   Comp->SetCastShadow(false);Comp->SetNumCustomDataFloats(Material==Soft?10:4);
   Comp->RegisterComponent();Comp->SetVisibility(false);
   Need.Add(0);
   return Pools.Add({Comp,0,0,0,Material==Soft});
  };
  if(Soft)ImpactPool=AddPool(Soft);
  for(const auto& Row:*MatRows){
   if(!Row.IsValid()||Row->Type!=EJson::Object)continue;
   const auto O=Row->AsObject();FString Key,Asset;
   if(!O->TryGetStringField(TEXT("key"),Key)||!O->TryGetStringField(TEXT("ue_material"),Asset))continue;
   const bool UseSoft=Soft&&(Key.Contains(TEXT("smoke"))||Asset.Contains(TEXT("M_smoke")));
   auto* Material=UseSoft?Soft:LoadObject<UMaterialInterface>(nullptr,*Asset,nullptr,LOAD_NoWarn|LOAD_NoRedirects);
   if(Material)PoolByKey.Add(Key,AddPool(Material));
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
   O->TryGetBoolField(TEXT("lit"),E.Lit);
   E.Heavy=FPlume::Dense()&&E.Pool>=0&&Pools[E.Pool].Soft&&E.Event&&E.SpreadSpeedCm>120.f;
   // Fewer, denser sheets instead of dozens of faint overlapping discs.
   if(E.Heavy)E.Rate=FMath::Min(E.Rate,21.f);
   E.Mote=(MatKey==TEXT("dust")||MatKey==TEXT("ash"))&&E.EndCm<=12.f;
   E.Rand.Initialize(1237+Emitters.Num()*7919);
   if(E.Pool>=0)Need[E.Pool]+=int32(FMath::CeilToFloat(E.Rate*E.Life));
   Emitters.Add(MoveTemp(E));
  }
  // Append after the map emitters so the indices of the SM01 mask stay unchanged.
  const TArray<FVector> Hearths=FLightLib::Get().Hearths(int32(SceneIdx));
  if(!Hearths.IsEmpty()){
   auto* Spark=LoadObject<UMaterialInterface>(nullptr,TEXT("/Game/L00Smoke/Materials/M_spark.M_spark"),nullptr,LOAD_NoWarn);
   const int32 Sparks=Spark?AddPool(Spark):-1,Smoke=Soft?AddPool(Soft):-1;
   for(const FVector& P:Hearths)for(int32 Pool:{Sparks,Smoke}){
    if(Pool<0)continue;
    const bool Hot=Pool==Sparks;
    FEmitter E;
    E.Pool=Pool;E.Enabled=true;E.Origin=Game(P.X,P.Y,P.Z)+FVector(0,0,Hot?25:86);
    E.Rate=Hot?7.f:3.f;E.SpeedCm=Hot?135.f:70.f;E.Life=Hot?.95f:1.55f;
    E.SpreadCm=22.f;E.SpreadSpeedCm=Hot?32.f:13.f;
    E.StartCm=Hot?3.5f:38.f;E.EndCm=Hot?.5f:115.f;
    E.Tint=Hot?FLinearColor(1.f,.48f,.12f):FLinearColor(.35f,.31f,.29f);
    E.Alpha=Hot?.92f:.21f;E.MaxDistSq=2500.f*2500.f;
    E.Rand.Initialize(1237+Emitters.Num()*7919);
    Need[Pool]+=FMath::CeilToInt(E.Rate*E.Life);Emitters.Add(MoveTemp(E));
   }
   UE_LOG(LogTemp,Display,TEXT("Hearths map=%u count=%d sparks=%d smoke=%d"),SceneIdx,Hearths.Num(),Sparks,Smoke);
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
  Loaded=Emitters.Num()>0||ImpactPool>=0;
 }

 static float Brightness(const TArray<UPointLightComponent*>& Lamps,const FVector& At){
  float Lux=0.f;
  for(const UPointLightComponent* L:Lamps){
   if(!L||L->Intensity<=0.f)continue;
   const FVector To=At-L->GetComponentLocation();
   const float D=float(To.Size()),Reach=FMath::Min(L->AttenuationRadius*.6f,650.f);
   if(D>=Reach)continue;
   float One=L->Intensity/FMath::Max(D*D*1e-4f,.25f)*FMath::Square(1.f-D/Reach);
   if(const auto* S=Cast<USpotLightComponent>(L)){
    const float Out=FMath::Cos(FMath::DegreesToRadians(S->OuterConeAngle));
    const float In=FMath::Max(FMath::Cos(FMath::DegreesToRadians(S->InnerConeAngle)),Out+.01f);
    One*=FMath::SmoothStep(Out,In,float(FVector::DotProduct(To/FMath::Max(D,1.f),S->GetForwardVector())));
   }
   Lux+=One;
  }
  return Lux;
 }

 // Dust and ash specks are unlit sprites: take their brightness from the lamps
 // at the emitter (candela over distance, spot cones), so a dark room has no
 // white dots. Call once, after Load. A smoke volume ("lit" in patterns.json) is
 // as wide as a room: its colour follows the mean light of nine points in it.
 void Shade(const TArray<UPointLightComponent*>& Lamps){
  for(FEmitter& E:Emitters){
   if(E.Pool>=0&&Pools[E.Pool].Soft){
    // Local translucent lighting plus a small warm bounce from the lamps.
    E.Bounce=FMath::Clamp(Brightness(Lamps,E.Origin)/680.f,0.f,.09f);
    continue;
   }
   if(E.Lit){
    float Sum=Brightness(Lamps,E.Origin);
    for(int32 I=0;I<8;++I)Sum+=Brightness(Lamps,E.Origin+FVector(FMath::Cos(I*PI/4),FMath::Sin(I*PI/4),0.)*E.SpreadCm*(I&1?.45f:.85f));
    E.Tint*=FMath::Clamp(Sum/90.f,.02f,1.f);
    continue;
   }
   if(!E.Mote)continue;
   const float Lit=FMath::Min(Brightness(Lamps,E.Origin)/10.f,1.f);
   E.Alpha*=FMath::Max(Lit*FMath::Sqrt(Lit),.03f);
  }
 }

 // Master visibility (L00 only); call SetMap on map changes instead.
 void Show(bool Visible){
  if(Visible&&Loaded)Active=this;else if(Active==this)Active=nullptr;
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
   FEmitter& E=Emitters[I];
   if(!E.Event)continue;
   const bool On=((Mask[I/8]>>(I%8))&1)!=0;
   if(On!=E.Enabled){
    static const bool Trace=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_PLUME_TRACE"))==TEXT("1");
    if(Trace)UE_LOG(LogTemp,Display,TEXT("Plume emitter=%s on=%d pool=%d soft=%d"),*E.Name,int32(On),E.Pool,int32(E.Pool>=0&&Pools[E.Pool].Soft));
    E.Enabled=On;
   }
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
  static const bool Trace=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_PLUME_TRACE"))==TEXT("1");
  FPlume::FBudget Budget;
  if(Trace)LogTime+=Dt;
  const bool Report=LogTime>.4f;
  if(Report)LogTime=0.f;
  static const bool Recreate=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_FX_ISM"))==TEXT("0");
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
   if(Report&&Pool.Alive>10)UE_LOG(LogTemp,Display,TEXT("Plume map=%u pool=%d active=%d visible=%d hidden=%d soft=%d"),SceneIndex,I,Pool.Alive,int32(C->IsVisible()),int32(C->GetOwner()->IsHidden()),int32(Pool.Soft));
   bool Dirty=false;
   for(int32 S=0;S<Pool.Capacity;++S){
    FParticle& P=Particles[PoolFirst[I]+S];
    if(!P.Alive)continue;
    P.Age+=Dt;
    if(P.Age>=P.Life||(P.Emitter>=0&&!Emitters[P.Emitter].InRange)){
     P.Alive=false;--Pool.Alive;Dirty=true;
     C->UpdateInstanceTransform(S,FTransform(FQuat::Identity,FVector::ZeroVector,FVector::ZeroVector),false,false);
     C->SetCustomDataValue(S,0,0.f,false);
     continue;
    }
    if(Pool.Soft){
     const float T=P.Age/P.Life;
     const FEmitter* Source=P.Emitter>=0?&Emitters[P.Emitter]:nullptr;
     const bool Burst=Source&&Source->Event&&Source->SpreadSpeedCm>120.f;
     const float Start=Source?Source->StartCm:P.Start,End=Source?Source->EndCm:P.End;
     // Keep the map's jet and wind. Only the violent wall blasts brake
     // after their initial impulse. Heavy dust settles as it expands.
     if(Burst||!Source){
      P.Vel*=FMath::Exp(-(Burst?1.48f:1.9f)*Dt);
      P.Vel.Z+=Dt*(Burst?(Source->Heavy?-42.f:53.f):25.f);
     }
     P.Pos+=(P.Vel+(Source?Source->Wind:FVector::ZeroVector))*Dt;
     P.Roll+=P.RollSpeed*Dt;
     const bool Heavy=Source&&Source->Heavy;
     const float Size=FMath::Lerp(Start,End,FMath::Sqrt(T))*P.Scale*(Heavy?1.58f:Burst?1.28f:1.f);
     const float Opacity=Source?Source->Alpha:P.Opacity;
     const float Fade=FMath::SmoothStep(0.f,.12f,P.Age)*(1.f-FMath::SmoothStep(.08f,1.f,T));
     const float Strength=Heavy?FMath::Min(.88f,Opacity*3.1f):Opacity*(Burst?.73f:1.f);
     FPlume::Draw(C,S,CameraPos,P.Pos,Size,P.Aspect,P.Roll,T,Strength*Fade,
                  Heavy||(!Source&&FPlume::Dense())?&Budget:nullptr);
     Dirty=true;continue;
    }
    const FEmitter& E=Emitters[P.Emitter];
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
   if(Dirty&&Recreate)C->MarkRenderStateDirty();
  }
  if(Report&&Budget.Area>0.f)UE_LOG(LogTemp,Display,TEXT("Plume dust near=%d area=%.2f"),Budget.Near,Budget.Area);
 }
};

} // namespace Ashen
