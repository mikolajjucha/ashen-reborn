#pragma once

#include "CoreMinimal.h"
#include "AshenBlood.h"
#include "AshenLightLib.h"
#include "AshenMaps.h"
#include "AshenRig.h"
#include "AshenTracks.h"
#include "Components/InstancedStaticMeshComponent.h"
#include "Components/PointLightComponent.h"
#include "Engine/StaticMesh.h"
#include "Engine/World.h"
#include "GameFramework/Actor.h"
#include "HAL/PlatformMisc.h"
#include "Materials/MaterialInterface.h"
#include "Misc/FileHelper.h"
#include "Serialization/JsonSerializer.h"

namespace Ashen {

// VS01 reports health and fire. Keep the sequence-based effects for captures
// without it and for characters whose server fields were unavailable.
//  Blood: a death of any cause (a ragdoll or a death sequence takes over from a
//  live character), a stagger (Push_*), a pool under every body at rest, also
//  under those that lay there when the scene was shown. Hit_* sequences are
//  already reported by AshenRig.h. RB_BLOOD_WOUNDS=0 switches this off.
//  Fire: characters playing the game's OnFire sequence, their bodies, and
//  bodies lying in a burning env_fire of the map: flames, embers, smoke, a
//  warm light and later soot. RB_BURN=0 switches this off.
// Limits: 6 burning bodies (nearest), 3 lights without shadows, 30 m.
class FBodies {
 static constexpr int32 MaxBurners=6,FlamesEach=7,EmbersEach=6,MaxLights=3,BonePoints=8;
 static constexpr double BurnRangeCm=3000.;

 struct FNpc {
  uint32 Model=0;
  int32 Sequence=-1;
  FVector Feet=FVector::ZeroVector;
  double SeenAt=-1.,Touched=-100.,OnFireAt=-100.,FlameFrom=0.,FlameUntil=-100.,PushAt=-10.;
  bool Died=false,Alive=false;
  double HealthAt=-100.,DropAt=-100.,FireAt=-100.;
 };
 struct FCorpse {
  uint64 Owner=0;
  uint32 Model=0;
  double First=0.,Seen=0.,StillFrom=0.,FireFrom=-1.,FlameFrom=0.,FlameUntil=-100.,Burned=0.,NextSmoke=0.;
  FVector Start=FVector::ZeroVector,Root=FVector::ZeroVector,Last=FVector::ZeroVector,Centre=FVector::ZeroVector;
  TArray<FVector,TInlineAllocator<BonePoints>> Bones;
  bool Judged=false,Pooled=false,Old=false,Sooted=false;
 };
 struct FFireSpot {FVector At;float Radius,Height;};
 struct FBurner {
  TArray<FVector,TInlineAllocator<BonePoints>> Points;
  FVector Centre=FVector::ZeroVector;
  double Distance=0.,From=0.,Until=0.;
  float Phase=0.f;
 };
 struct FSprites {
  TWeakObjectPtr<UInstancedStaticMeshComponent> Comp;
  TArray<FVector2f> Cells;
  float Fps=0.f,Aspect=1.f;
 };

 TMap<uint64,FNpc> Npcs;
 TMap<uint64,FCorpse> Corpses;
 TMap<uint32,bool> Creature;
 TArray<FFireSpot> Fires;
 FSprites Flame,Glow;
 TWeakObjectPtr<UPointLightComponent> Lights[MaxLights];
 TWeakObjectPtr<UWorld> World;
 uint32 Map=MAX_uint32,Generation=MAX_uint32;
 double Clock=0.,WarmUntil=0.,NextSmoke[MaxBurners]={};
 int32 DrawnFlames=0;
 bool Wounds=true,Burn=true,Hidden=true;
 bool ActorHealth=true,ActorFire=true,HaveVitals=false;
 uint32 VitalsQ=0;
 int32 DamageLogs=0;

 static uint64 Key(int32 Id,int32 Serial){return uint64(uint32(Id))<<32|uint32(Serial);}
 static FVector Game(const float* P){return FVector(P[0]-1408.f,320.f-P[1],P[2]+416.f)*2.54f;}
 static FVector Game(double X,double Y,double Z){return FVector(X-1408.,320.-Y,Z+416.)*2.54;}
 static FTransform Gone(){return FTransform(FQuat::Identity,FVector::ZeroVector,FVector::ZeroVector);}
 static constexpr float TorsoCm=44.f*2.54f;

 // A creature has combat sequences; swords, boards and machines do not.
 bool IsCreature(const FAshenRig& Rig,uint32 Model){
  if(const bool* Known=Creature.Find(Model))return *Known;
  bool Yes=false;
  for(int32 I=0;I<2000&&!Yes;++I){
   const FString L=Rig.LabelOf(Model,I);
   if(L.IsEmpty())break;
   Yes=L.Equals(TEXT("ragdoll"),ESearchCase::IgnoreCase)||L.StartsWith(TEXT("Hit_"))||L.StartsWith(TEXT("Die_"));
  }
  return Creature.Add(Model,Yes);
 }
 // From the nearest other creature towards the victim: the way the blow went.
 FVector BlowDir(const FVector& Victim,uint64 Self,const FVector& Camera) const{
  double Best=FMath::Square(450.);
  FVector Dir=(Victim-Camera).GetSafeNormal();
  for(const auto& P:Npcs){
   if(P.Key==Self||!P.Value.Alive||Clock-P.Value.Touched>.5)continue;
   const double D=FVector::DistSquared2D(P.Value.Feet,Victim);
   if(D<Best&&D>1.){Best=D;Dir=FVector(Victim.X-P.Value.Feet.X,Victim.Y-P.Value.Feet.Y,0.).GetSafeNormal();}
  }
  return Dir;
 }
 void Wound(FBlood& Blood,uint64 Self,const FVector& Feet,const FVector& Camera,float Force){
  const FVector At=Feet+FVector(0.,0.,TorsoCm);
  Blood.Hit(At,BlowDir(Feet,Self,Camera),Force,float(Feet.Z));
 }

 void ReadVitals(const FAshenRig& Rig,FBlood& Blood,const FVector& Camera){
  const auto& V=Rig.Table().Vitals;
  if(!V.Recent(Rig.Table().LastQ)||(HaveVitals&&VitalsQ==V.Q))return;
  if(!HaveVitals){
   int32 Health=0,Times=0,Fire=0;
   for(const auto& A:V.Rows){
    Health+=(A.Flags&AshenVitals::Health)!=0;Times+=(A.Flags&AshenVitals::DamageTimes)!=0;Fire+=(A.Flags&AshenVitals::FireKnown)!=0;
   }
   UE_LOG(LogTemp,Display,TEXT("Reborn VS01 q=%u actors=%d health=%d times=%d fire=%d"),V.Q,int32(V.Rows.size()),Health,Times,Fire);
  }
  HaveVitals=true;VitalsQ=V.Q;
  // A single UE tick can receive several Source ticks. Process the drops
  // even when a victim disappeared in the final datagram.
  if(Wounds&&ActorHealth)for(const auto& A:V.Drops){
   const uint64 K=Key(A.Id,A.Serial);
   FNpc& N=Npcs.FindOrAdd(K);
   N.Feet=Game(A.Pos);N.HealthAt=N.DropAt=N.Touched=Clock;
   N.Died=A.Hp<=0.f;
   Wound(Blood,K,N.Feet,Camera,N.Died?1.5f:1.f);
   if(DamageLogs<16){
    ++DamageLogs;
    UE_LOG(LogTemp,Display,TEXT("Reborn VS01 wound id=%d/%d hp=%.2f times=%d damage=%.3f player=%.3f"),A.Id,A.Serial,A.Hp,
     int32((A.Flags&AshenVitals::DamageTimes)!=0),A.Damage,A.PlayerDamage);
   }
  }
  for(const auto& A:V.Rows){
   const bool Hp=ActorHealth&&(A.Flags&AshenVitals::Health);
   const bool Fire=ActorFire&&(A.Flags&AshenVitals::FireKnown);
   if(!Hp&&!Fire)continue;
   FNpc& N=Npcs.FindOrAdd(Key(A.Id,A.Serial));
   N.Feet=Game(A.Pos);N.Touched=Clock;
   if(Hp){
    N.HealthAt=Clock;
    if(A.Hp>0.f)N.Died=false;
   }
   if(Fire){
    N.FireAt=Clock;
    if(A.Flags&AshenVitals::OnFire){
     if(N.FlameUntil<Clock){
      N.FlameFrom=Clock;
      UE_LOG(LogTemp,Display,TEXT("Reborn VS01 fire id=%d/%d q=%u"),A.Id,A.Serial,V.Q);
     }
     N.OnFireAt=Clock;N.FlameUntil=Clock+3.; // full intensity until the bit clears
    }else if(N.FlameUntil>Clock)N.FlameUntil=Clock;
   }
  }
 }

 void ReadTracks(const FAshenRig& Rig,FBlood& Blood,const FVector& Camera){
  for(const AshenAnim::FTrack& T:Rig.Table().Tracks){
   if(!T.Used||(T.R.Flags&(AshenAnim::kViewModel|AshenAnim::kBody|AshenAnim::kHidden))||!IsCreature(Rig,T.R.Model))continue;
   const uint64 K=Key(T.R.Id,T.R.Serial);
   FNpc& N=Npcs.FindOrAdd(K);
   if(N.SeenAt==T.SeenAt)continue;
   const bool Known=N.SeenAt>=0.;
   N.SeenAt=T.SeenAt;N.Touched=Clock;N.Model=T.R.Model;N.Feet=Game(T.R.Pos);
   const bool Dead=(T.R.Flags&AshenAnim::kDead)!=0;
   if(N.Sequence!=T.R.Sequence){
    N.Sequence=T.R.Sequence;
    const FString L=Rig.LabelOf(T.R.Model,T.R.Sequence);
    if(Wounds&&Known&&Warm()&&Clock-N.HealthAt>.5&&L.StartsWith(TEXT("Push_"))&&Clock-N.PushAt>.8){N.PushAt=Clock;Wound(Blood,K,N.Feet,Camera,.6f);}
    if(Wounds&&Known&&Warm()&&Clock-N.HealthAt>.5&&!N.Died&&(L.StartsWith(TEXT("Die_"))||L.Contains(TEXT("_die_")))){
     N.Died=true;Wound(Blood,K,N.Feet,Camera,1.5f);
     UE_LOG(LogTemp,Display,TEXT("Reborn bodies death sequence=%s id=%d"),*L,T.R.Id);
    }
   }
   bool OnFire=false;
   if(Clock-N.FireAt>.5){
    OnFire=Rig.LabelOf(T.R.Model,T.R.Sequence).Contains(TEXT("onfire"));
    for(const auto& Layer:T.Layers)
     if(!OnFire&&Layer.Weight>.05f)OnFire=Rig.LabelOf(T.R.Model,Layer.Sequence).Contains(TEXT("onfire"));
   }
   if(OnFire){
    if(N.FlameUntil<Clock){N.FlameFrom=Clock;UE_LOG(LogTemp,Display,TEXT("Reborn bodies burning character id=%d"),T.R.Id);}
    N.OnFireAt=Clock;N.FlameUntil=Clock+6.;
   }
   if(Wounds&&Dead&&N.Alive&&!N.Died&&Clock-N.HealthAt>.5){N.Died=true;Wound(Blood,K,N.Feet,Camera,1.5f);}
   N.Alive=!Dead;
  }
 }
 bool Warm() const{return Clock>WarmUntil;}

 void ReadRagdolls(const FAshenRig& Rig){
  for(const AshenAnim::FRagdoll& R:Rig.Bodies()){
   const int32 Count=FMath::Min(int32(R.H.Count),AshenAnim::kMaxRagBones);
   if(Count<8)continue; // a severed head or arm
   const uint64 K=Key(R.H.Id,R.H.Serial);
   const bool New=!Corpses.Contains(K);
   if(New&&Corpses.Num()>=96)continue;
   FCorpse& C=Corpses.FindOrAdd(K);
   C.Owner=R.H.NpcId?Key(R.H.NpcId,R.H.NpcSerial):0;C.Model=R.H.Model;C.Seen=Clock;
   C.Bones.Reset();
   FVector Sum=FVector::ZeroVector;
   int32 Root=0;
   for(int32 I=0;I<Count;++I){Sum+=Game(R.Bones[I].Pos);if(!R.Bones[I].Bone)Root=I;}
   for(int32 I=0;I<BonePoints;++I)C.Bones.Add(Game(R.Bones[I*Count/BonePoints].Pos));
   C.Centre=Sum/double(Count);C.Root=Game(R.Bones[Root].Pos);
   if(New){C.First=Clock;C.Start=C.Root;C.Last=C.Centre;C.StillFrom=Clock;}
   else if(FVector::DistSquared(C.Centre,C.Last)>9.){C.Last=C.Centre;C.StillFrom=Clock;}
  }
 }
 // Did a live character just turn into this body? Then it was hit now;
 // otherwise it was already lying there.
 void Judge(FCorpse& C,FBlood& Blood,const FVector& Camera){
  if(C.First<=WarmUntil){C.Judged=C.Old=true;return;}
  if(Clock-C.First<.5)return;
  C.Judged=true;
  uint64 Found=0;
  if(C.Owner&&Npcs.Contains(C.Owner))Found=C.Owner;
  else{
   double Best=FMath::Square(120.*2.54);
   for(const auto& P:Npcs){
    const FNpc& N=P.Value;
    if(int32(P.Key>>32)==1||(N.Died&&C.First-N.DropAt>.5)||N.Touched>C.First+.15||N.Touched<C.First-1.8||FMath::Abs(N.Feet.Z-C.Start.Z)>250.)continue;
    double D=FVector::DistSquared2D(N.Feet,C.Start);
    if(N.Model!=C.Model)D*=4.;
    if(D<Best){Best=D;Found=P.Key;}
   }
  }
  FNpc* N=Found?Npcs.Find(Found):nullptr;
  if(!N){C.Old=true;return;}
  if(N->OnFireAt>C.First-6.){C.FlameFrom=N->FlameFrom;C.FlameUntil=Clock+14.;N->FlameUntil=-100.;}
  // A knocked down character with its own ragdoll only took a blow.
  const bool Killed=!C.Owner;
  if(Wounds&&!N->Died&&C.First-N->DropAt>.35)Wound(Blood,Found,N->Feet,Camera,Killed?1.5f:1.f);
  if(Killed)N->Died=true;
  UE_LOG(LogTemp,Display,TEXT("Reborn bodies %s id=%d pos=%.0f,%.0f,%.0f"),Killed?TEXT("death"):TEXT("knockdown"),
   int32(Found>>32),N->Feet.X,N->Feet.Y,N->Feet.Z);
 }

 bool InFire(const FCorpse& C) const{
  for(const FFireSpot& F:Fires){
   if(FVector::DistSquared2D(F.At,C.Centre)>FMath::Square(double(F.Radius)+200.))continue;
   for(const FVector& B:C.Bones)
    if(FVector::DistSquared2D(F.At,B)<FMath::Square(double(F.Radius))&&B.Z-F.At.Z>-70.&&B.Z-F.At.Z<F.Height)return true;
  }
  return false;
 }

 // The same sheets as the campfires (AshenFire.h): custom data 0 = brightness,
 // 1..2 = flipbook cell, 3..5 = tint, 6 = soft edge in cm.
 bool MakeSprites(FSprites& S,const TArray<TSharedPtr<FJsonValue>>& Rows,const TCHAR* Name,int32 Count){
  UStaticMesh* Plane=LoadObject<UStaticMesh>(nullptr,TEXT("/Engine/BasicShapes/Plane.Plane"),nullptr,LOAD_NoWarn|LOAD_NoRedirects);
  UWorld* W=World.Get();
  if(!Plane||!W)return false;
  for(const auto& Row:Rows){
   if(!Row.IsValid()||Row->Type!=EJson::Object)continue;
   const auto O=Row->AsObject();FString Id,Asset;
   if(!O->TryGetStringField(TEXT("key"),Id)||Id!=Name||!O->TryGetStringField(TEXT("ue_material"),Asset))continue;
   auto* Material=LoadObject<UMaterialInterface>(nullptr,*Asset,nullptr,LOAD_NoWarn|LOAD_NoRedirects);
   const TArray<TSharedPtr<FJsonValue>>* Cells=nullptr;
   if(!Material||!O->TryGetArrayField(TEXT("cells"),Cells))continue;
   S.Cells.Reset();
   for(const auto& Cell:*Cells){
    const auto& V=Cell->AsArray();
    if(V.Num()==2)S.Cells.Add(FVector2f(float(V[0]->AsNumber()),float(V[1]->AsNumber())));
   }
   if(S.Cells.IsEmpty())continue;
   double Fps=0.,Aspect=1.;O->TryGetNumberField(TEXT("fps"),Fps);O->TryGetNumberField(TEXT("aspect"),Aspect);
   S.Fps=float(Fps);S.Aspect=FMath::Max(float(Aspect),.05f);
   AActor* Actor=W->SpawnActor<AActor>();
   if(!Actor)return false;
   auto* C=NewObject<UInstancedStaticMeshComponent>(Actor);
   Actor->SetRootComponent(C);
   C->SetStaticMesh(Plane);C->SetMaterial(0,Material);C->SetMobility(EComponentMobility::Movable);
   C->SetCollisionEnabled(ECollisionEnabled::NoCollision);C->SetCastShadow(false);
   C->SetReceivesDecals(false);C->SetNumCustomDataFloats(7);
   C->RegisterComponent();
   for(int32 I=0;I<Count;++I)C->AddInstance(Gone());
   S.Comp=C;
   return true;
  }
  return false;
 }
 void Load(UWorld* W,const FString& Base){
  Fires.Reset();
  FString Json;TSharedPtr<FJsonObject> Raw,Root;
  if(!FFileHelper::LoadFileToString(Json,*(Base/TEXT("Fire/fire.json")))||
     !FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Json),Raw)||!Raw.IsValid()||
     !FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Json),Root)||!Root.IsValid())return;
  FLightLib::Get().Fire(Map,Root); // the rows of this map, as the flames use them
  const TArray<TSharedPtr<FJsonValue>>* Maps=nullptr;
  if(Root->TryGetArrayField(TEXT("maps"),Maps))for(const auto& M:*Maps){
   double Index=-1.;
   const TArray<TSharedPtr<FJsonValue>>* Rows=nullptr;
   if(!M.IsValid()||M->Type!=EJson::Object||!M->AsObject()->TryGetNumberField(TEXT("index"),Index)||
      uint32(Index)!=Map||!M->AsObject()->TryGetArrayField(TEXT("rows"),Rows))continue;
   for(const auto& Row:*Rows){
    if(!Row.IsValid()||Row->Type!=EJson::Object)continue;
    const auto O=Row->AsObject();FString Kind;bool On=false;double Size=0.;
    const TArray<TSharedPtr<FJsonValue>>* At=nullptr;
    if(!O->TryGetStringField(TEXT("kind"),Kind)||Kind!=TEXT("fire")||!O->TryGetBoolField(TEXT("enabled"),On)||!On||
       !O->TryGetNumberField(TEXT("size"),Size)||!O->TryGetArrayField(TEXT("origin"),At)||At->Num()!=3)continue;
    // firesize is in Source units; logs and hearths spread past the flame.
    Fires.Add({Game((*At)[0]->AsNumber(),(*At)[1]->AsNumber(),(*At)[2]->AsNumber()),
     float(FMath::Max(Size*.75,22.)*2.54),float(FMath::Max(Size,40.)*2.54)});
    FTracks::Get().Scorch(Fires.Last().At,Fires.Last().Radius*.8f,Map);
   }
  }
  if(!Flame.Comp.IsValid()){
   const TArray<TSharedPtr<FJsonValue>>* Materials=nullptr;
   if(Raw->TryGetArrayField(TEXT("materials"),Materials)){
    if(!MakeSprites(Flame,*Materials,TEXT("fire"),MaxBurners*FlamesEach))
     MakeSprites(Flame,*Materials,TEXT("torch_yellow"),MaxBurners*FlamesEach);
    MakeSprites(Glow,*Materials,TEXT("glow_torch"),MaxBurners*(EmbersEach+1));
   }
   if(AActor* Owner=Flame.Comp.IsValid()?W->SpawnActor<AActor>():nullptr){
    auto* Root0=NewObject<USceneComponent>(Owner);
    Owner->SetRootComponent(Root0);Root0->RegisterComponent();
    for(auto& Slot:Lights){
     auto* L=NewObject<UPointLightComponent>(Owner);
     L->SetupAttachment(Root0);L->SetMobility(EComponentMobility::Movable);L->SetCastShadows(false);
     L->IntensityUnits=ELightUnits::Candelas;L->SetIntensity(0.f);L->SetAttenuationRadius(520.f);
     L->SetLightColor(FLinearColor(1.f,.42f,.12f));L->SetSourceRadius(25.f);L->SetVisibility(false);
     L->RegisterComponent();Owner->AddInstanceComponent(L);
     Slot=L;
    }
   }
  }
  UE_LOG(LogTemp,Display,TEXT("Reborn bodies map=%u fires=%d flames=%d"),Map,Fires.Num(),Flame.Comp.IsValid()?1:0);
 }

 void Put(const FSprites& S,int32 Slot,const FQuat& Q,const FVector& At,float Width,float Height,float Bright,const FLinearColor& Tint,float Time){
  auto* C=S.Comp.Get();
  if(!C)return;
  C->UpdateInstanceTransform(Slot,FTransform(Q,At,FVector(Width/100.f,Height/100.f,1.f)),true,false);
  const int32 Frame=int32(Time*S.Fps)%S.Cells.Num();
  const float Data[7]={Bright,S.Cells[Frame].X,S.Cells[Frame].Y,Tint.R,Tint.G,Tint.B,FMath::Max(12.f,Width*.25f)};
  C->SetCustomData(Slot,MakeArrayView(Data,7),false);
 }
 void Clear(const FSprites& S){
  auto* C=S.Comp.Get();
  if(!C)return;
  for(int32 I=0;I<C->GetInstanceCount();++I){C->UpdateInstanceTransform(I,Gone(),true,false);C->SetCustomDataValue(I,0,0.f,false);}
  C->MarkRenderStateDirty();
 }
 void HideFlames(){
  if(!DrawnFlames)return;
  DrawnFlames=0;
  Clear(Flame);Clear(Glow);
  for(auto& L:Lights)if(auto* C=L.Get()){C->SetIntensity(0.f);C->SetVisibility(false);}
 }

 void Draw(FBlood& Blood,const TArray<FBurner>& Burners,const FVector& Camera,float Dt){
  if(Burners.IsEmpty()){HideFlames();return;}
  const FLinearColor White(1.f,1.f,1.f),Orange(1.f,.5f,.18f);
  for(int32 B=0;B<MaxBurners;++B){
   const FBurner* X=Burners.IsValidIndex(B)?&Burners[B]:nullptr;
   // 0 = flames out, only smoke.
   const float Power=!X?0.f:FMath::Clamp(float(Clock-X->From),0.f,1.f)*FMath::Clamp(float(X->Until-Clock)/3.f,0.f,1.f);
   const int32 Used=!X||Power<=0.f?0:FMath::Min(X->Distance<1500.?FlamesEach:4,X->Points.Num());
   for(int32 I=0;I<FlamesEach;++I){
    const int32 Slot=B*FlamesEach+I;
    if(I>=Used){Put(Flame,Slot,FQuat::Identity,FVector::ZeroVector,0.f,0.f,0.f,White,0.f);continue;}
    const float Phase=X->Phase+I*1.9f;
    const float Beat=.8f+.2f*FMath::Sin(float(Clock)*7.f+Phase*3.f);
    const float Height=(62.f+44.f*FMath::Frac(Phase*.37f))*Beat*(.45f+.55f*Power);
    const float Width=Height*Flame.Aspect*1.25f;
    const FVector Root=X->Points[I*X->Points.Num()/Used]-FVector(0.,0.,9.);
    FVector Forward=Root-Camera;Forward.Z=0.;
    if(!Forward.Normalize())Forward=FVector::ForwardVector;
    const FVector Right=FVector::CrossProduct(FVector::UpVector,Forward);
    const FQuat Q=FRotationMatrix::MakeFromXY(Right,-FVector::UpVector).ToQuat();
    Put(Flame,Slot,Q,Root+FVector(0.,0.,Height*.5f)-Forward*18.,Width,Height,1.7f*Power,White,float(Clock)+Phase);
   }
   const int32 First=B*(EmbersEach+1);
   for(int32 I=0;I<=EmbersEach;++I){
    FVector At=FVector::ZeroVector;float Size=0.f,Bright=0.f;
    if(Used){
     if(I==0){At=X->Centre+FVector(0.,0.,25.);Size=190.f;Bright=.16f*Power;}
     else{
      const float Seed=X->Phase+I*2.3f,Rise=FMath::Frac(float(Clock)*(.5f+.06f*I)+Seed);
      At=X->Points[I%X->Points.Num()]+FVector(FMath::Sin(Seed*5.f+Rise*7.f)*16.f,FMath::Cos(Seed*3.f+Rise*6.f)*16.f,15.f+Rise*120.f);
      Size=5.5f*(1.f-Rise);Bright=2.2f*Power*(1.f-Rise);
     }
    }
    const FVector ToEye=(Camera-At).GetSafeNormal();
    FVector Right=FVector::CrossProduct(FVector::UpVector,-ToEye);
    if(!Right.Normalize())Right=FVector::RightVector;
    const FQuat Q=FRotationMatrix::MakeFromXY(Right,FVector::CrossProduct(Right,-ToEye)).ToQuat();
    if(Glow.Comp.IsValid())Put(Glow,First+I,Q,At,Size,Size,Bright,Orange,float(Clock));
   }
   if(X&&Dt>0.f&&Clock>=NextSmoke[B]){
    NextSmoke[B]=Clock+(Power>0.f?.2:.45);
    const FVector From=X->Points[int32(Clock*7.)%X->Points.Num()]+FVector(0.,0.,Power>0.f?45.:10.);
    Blood.Puff(From,FVector(FMath::Sin(float(Clock)*3.f+B)*12.f,FMath::Cos(float(Clock)*2.3f)*12.f,55.f),
     22.f,110.f,2.4f,Power>0.f?.75f:.45f,FLinearColor(.16f,.14f,.13f));
   }
  }
  if(auto* C=Flame.Comp.Get())C->MarkRenderInstancesDirty();
  if(auto* C=Glow.Comp.Get())C->MarkRenderInstancesDirty();
  for(int32 I=0;I<MaxLights;++I)if(auto* L=Lights[I].Get()){
   const FBurner* X=Burners.IsValidIndex(I)?&Burners[I]:nullptr;
   const float Power=!X?0.f:FMath::Clamp(float(Clock-X->From),0.f,1.f)*FMath::Clamp(float(X->Until-Clock)/3.f,0.f,1.f);
   if(Power<=0.f){if(L->IsVisible()){L->SetIntensity(0.f);L->SetVisibility(false);}continue;}
   const float T=float(Clock)+X->Phase;
   L->SetWorldLocation(X->Centre+FVector(0.,0.,55.));
   L->SetIntensity(24.f*Power*(1.f+.16f*FMath::Sin(T*11.3f)+.1f*FMath::Sin(T*23.9f)));
   L->SetVisibility(true);
  }
  DrawnFlames=Burners.Num();
 }

public:
 // FX01 and rig Hit_* events may arrive on either side of the HP sample.
 bool Covered(int32 Id)const{
  if(Wounds&&ActorHealth&&!Hidden)for(const auto& P:Npcs)
   if(int32(P.Key>>32)==Id&&Clock-P.Value.HealthAt<=.5)return true;
  return false;
 }
 void Tick(const FAshenRig& Rig,FBlood& Blood,UWorld* W,const FString& Base,uint32 MapId,uint32 Gen,
           const FVector& Camera,float Dt,bool Show){
  if(!W)return;
  if(MapId!=Map||Gen!=Generation||World.Get()!=W){
   const bool NewMap=MapId!=Map||World.Get()!=W;
   HideFlames();
   if(World.Get()!=W){Flame=FSprites();Glow=FSprites();for(auto& L:Lights)L.Reset();}
   World=W;Map=MapId;Generation=Gen;
   Npcs.Reset();Corpses.Reset();Clock=0.;WarmUntil=2.5;
   HaveVitals=false;DamageLogs=0;
   ActorHealth=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_ACTOR_HEALTH"))!=TEXT("0");
   ActorFire=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_ACTOR_FIRE"))!=TEXT("0");
   for(double& N:NextSmoke)N=0.;
   Wounds=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_BLOOD_WOUNDS"))!=TEXT("0");
   Burn=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_BURN"))!=TEXT("0");
   if(NewMap&&Burn)Load(W,Base);
  }
  if(!Show){
   if(!Hidden){Hidden=true;HideFlames();}
   return;
  }
  Hidden=false;
  Dt=FMath::Clamp(Dt,0.f,.1f);
  Clock+=Dt;
  ReadVitals(Rig,Blood,Camera);
  ReadTracks(Rig,Blood,Camera);
  ReadRagdolls(Rig);
  TArray<FBurner> Burners;
  const auto Add=[&](const FVector& Centre,double From,double Until,uint64 K)->FBurner*{
   const double D=FVector::Dist(Centre,Camera);
   if(D>BurnRangeCm||!Flame.Comp.IsValid())return nullptr;
   FBurner& X=Burners.AddDefaulted_GetRef();
   X.Centre=Centre;X.Distance=D;X.From=From;X.Until=Until;X.Phase=float(K%97)*.61f;
   return &X;
  };
  for(auto& P:Corpses){
   FCorpse& C=P.Value;
   if(!C.Judged)Judge(C,Blood,Camera);
   const bool Here=Clock-C.Seen<.5;
   if(Wounds&&C.Judged&&!C.Pooled&&Here&&(Clock-C.StillFrom>.4||Clock-C.First>3.5)){
    const FNpc* Owner=C.Owner?Npcs.Find(C.Owner):nullptr;
    if(!Owner||Clock-Owner->Touched>4.)C.Pooled=Blood.Rest(C.Root,C.Old);
   }
   if(!Burn)continue;
   if(Here&&InFire(C)){
    if(C.FireFrom<0.)C.FireFrom=Clock;
    if(Clock-C.FireFrom>.4){
     if(C.FlameUntil<Clock){C.FlameFrom=Clock;UE_LOG(LogTemp,Display,TEXT("Reborn bodies burning corpse in fire pos=%.0f,%.0f,%.0f"),C.Centre.X,C.Centre.Y,C.Centre.Z);}
     C.FlameUntil=FMath::Max(C.FlameUntil,Clock+3.);
     if(C.Old&&C.Burned<5.)C.Burned=5.; // it has been burning since before we looked
    }
   }else C.FireFrom=-1.;
   if(C.FlameUntil>Clock)C.Burned+=Dt;
   if(C.Burned>3.&&!C.Sooted&&Clock-C.StillFrom>.3){C.Sooted=true;Blood.Soot(C.Centre,170.f);FTracks::Get().Scorch(C.Centre,75.f);}
   if(C.FlameUntil+10.>Clock)
    if(FBurner* X=Add(C.Centre,C.FlameFrom,C.FlameUntil,P.Key))X->Points=C.Bones;
  }
  if(Burn)for(const auto& P:Npcs){
   const FNpc& N=P.Value;
   if(N.FlameUntil<=Clock||Clock-N.Touched>.5)continue;
   if(FBurner* X=Add(N.Feet+FVector(0.,0.,100.),N.FlameFrom,N.FlameUntil,P.Key))
    for(int32 I=0;I<FlamesEach;++I)
     X->Points.Add(N.Feet+FVector(FMath::Sin(I*2.4f)*22.f,FMath::Cos(I*2.4f)*22.f,25.f+I*21.f));
  }
  Burners.Sort([](const FBurner& A,const FBurner& B){return A.Distance<B.Distance;});
  if(Burners.Num()>MaxBurners)Burners.SetNum(MaxBurners);
  Draw(Blood,Burners,Camera,Dt);
 }
};

} // namespace Ashen
