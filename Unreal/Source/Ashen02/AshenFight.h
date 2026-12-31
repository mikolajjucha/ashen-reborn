#pragma once

#include "CoreMinimal.h"
#include "Engine/StaticMesh.h"
#include "Engine/StaticMeshActor.h"
#include "Materials/MaterialInstanceDynamic.h"
#include "Serialization/JsonSerializer.h"
#include "AshenUndead.h"
#include "AshenNpcAnimation.h"

namespace Ashen {

// FX01 carried after EX01 (manual L00 only), 44 bytes little endian:
// magic, event counter, last kind, victim id, flags, hit xyz, feet xyz.
struct FFightEventData {
 bool Present=false;
 uint32 Counter=0,Kind=0,Flags=0;
 int32 Victim=0;
 float Hit[3]={0.f,0.f,0.f};
 float Feet[3]={0.f,0.f,0.f};
};

// Manual L00 fight presentation: guard/undead reactions, smooth NPC clip
// playback, charge and slash hand clips, a look-down body, and confirmed-hit
// blood. Everything is driven only by validated FX01 events and local input;
// no hit is ever invented here and the camera is never moved.
class FFight {
 struct FClip {
  float Fps=12.f;
  TArray<TStrongObjectPtr<UStaticMesh>> Frames;
  bool Empty() const{return Frames.IsEmpty();}
 };
 TMap<FString,FClip> Clips;
 bool Loaded=false;

 bool HasEvent=false;
 uint32 EventCounter=0,EventKind=0,EventGeneration=0;
 bool ChestOpen=false,Detached=false;
 FVector EventFeet=FVector::ZeroVector;
 bool FeetSet=false,DrawnKnown=false,LastDrawn=true,HeldBlocked=false;
 double BodyMoveUntil=0.;
 int32 LastHit=-1;
 double HandKnockStart=0.,HandKnockUntil=0.;

 TWeakObjectPtr<AStaticMeshActor> HandsActor,BodyActor;
 FString Mode;
 double Elapsed=0.,LastTick=0.;
 int32 ShownFrame=-1;
 FVector PlayerSource=FVector::ZeroVector,PrevFeet=FVector::ZeroVector;
 float PlayerYaw=0.f,PlayerPitch=0.f;
 bool PlayerSet=false,BodyMoving=false;
 FString BodyMode;
 int32 BodyFrame=-1;
 double BodyElapsed=0.;
 // Last sample context for the once-per-frame input path, and the LPM
 // press bookkeeping that chooses quick against slash on release.
 bool InputHeld=false,SampleAllow=false,SampleDrawn=false,SampleDetached=false,SampleImpaling=false;
 double PressAt=0.;
 // Pose prefix whose one-shot clip already finished; the same arriving
 // pose must not restart it until the pose actually changes.
 FString DonePosePrefix;

 struct FGuardState {
  int32 Id=-1,Serial=-1;
  FVector Pos=FVector::ZeroVector,PrevPos=FVector::ZeroVector;
  FVector SmoothWorld=FVector::ZeroVector;
  bool Has=false,Visible=false,SmoothPosSet=false;
  double WalkUntil=0.,LastSample=0.,NextAttack=0.,StateStart=0.;
  float Speed=0.f,FacingYaw=0.f;
  double TargetWalkPhase=0.,DisplayWalkPhase=0.;
  bool FacingSet=false,AttackAlt=false;
  int32 AttackState=0; // 0 chase/idle, 1 windup, 2 recover
  TStrongObjectPtr<UStaticMesh> BaseMesh;
  FString Pose,Mode;
  double Elapsed=0.;
  int32 Frame=-1;
  // Confirmed FX01 hit/death reaction state (death always outranks hit).
  bool HitActive=false,Dying=false,HitLogged=false,DeathLogged=false;
  bool HitBlood=false,DeathBlood=false;
  uint32 HitEventCounter=0,DeathEventCounter=0;
  double HitStart=0.,HitUntil=0.,DeathStart=0.;
  FVector PushDir=FVector::ForwardVector;
  float HitSide=1.f;
 };
 FGuardState Guards[8];

 struct FUndeadContext {
  bool HasTarget=false;
  int32 Id=-1,Serial=-1,Phase=0;
  int32 LastKnownId=-1;
  double LastKnownAt=0.;
  FVector Source=FVector::ZeroVector;
  float Yaw=0.f;
  TWeakObjectPtr<UStaticMesh> CombatMeshA,CombatMeshB;
  float CombatAlpha=0.f;
  bool CombatFallback=false;
  bool HitActive=false,Dying=false,HitLogged=false,DeathLogged=false;
  bool HitBlood=false,DeathBlood=false;
  uint32 HitEventCounter=0,DeathEventCounter=0;
  double HitStart=0.,HitUntil=0.,DeathStart=0.;
  FVector PushDir=FVector::ForwardVector;
  float HitSide=1.f;
 };
 FUndeadContext UndeadCtx;

 FNpcMorphCache MorphCache;
 FNpcMorphSlot GuardMorphs[8];
 FNpcMorphSlot UndeadMorph;

 struct FBlood {
  TWeakObjectPtr<AStaticMeshActor> Actor;
  TStrongObjectPtr<UMaterialInstanceDynamic> Mid;
  FVector Vel=FVector::ZeroVector;
  FVector BaseScale=FVector(.18f,.06f,.06f);
  double Start=0.,Until=0.,Duration=.55;
 };
 TArray<FBlood> Blood;
 int32 BloodNext=0;

 static double NowSec(){return FPlatformTime::Seconds();}
 static FVector Game(float X,float Y,float Z){return FVector(X-1408.f,320.f-Y,Z+416.f)*2.54f;}
 const FClip* Clip(const TCHAR* Name) const{
  const FClip* Found=Clips.Find(Name);
  return Found&&!Found->Empty()?Found:nullptr;
 }
 const FClip* ClipMulti(const TCHAR* Name) const{
  const FClip* Found=Clip(Name);
  return Found&&Found->Frames.Num()>1?Found:nullptr;
 }
 double ClipDuration(const TCHAR* Name,double Fallback,double MinSec,double MaxSec) const{
  if(const FClip* C=ClipMulti(Name)){
   const double Raw=double(C->Frames.Num())/double(FMath::Max(C->Fps,1.f));
   return FMath::Clamp(Raw,MinSec,MaxSec);
  }
  return Fallback;
 }
 int32 FrameAt(const FClip& C,double At,bool Loop) const{
  const int32 Index=int32(At*double(C.Fps));
  if(Loop)return ((Index%C.Frames.Num())+C.Frames.Num())%C.Frames.Num();
  return FMath::Clamp(Index,0,C.Frames.Num()-1);
 }
 static bool IsFallOrGroundPose(const FString& Pose){
  return Pose.Contains(TEXT("Fall"))||Pose.Contains(TEXT("Ground"));
 }
 static float FlinchCurve(double ElapsedSec,double DurationSec){
  const double Dur=FMath::Max(DurationSec,.18);
  if(ElapsedSec<=0.||ElapsedSec>=Dur)return 0.f;
  constexpr double Peak=.065;
  if(ElapsedSec<Peak){
   const float T=float(ElapsedSec/Peak);
   return 1.f-(1.f-T)*(1.f-T);
  }
  const float U=float(FMath::Clamp((ElapsedSec-Peak)/FMath::Max(Dur-Peak,.08),0.,1.));
  return (1.f-U)*(1.f-U);
 }
 static float DeathCurve(double ElapsedSec){
  const float T=float(FMath::Clamp(ElapsedSec/.32,0.,1.));
  return 1.f-(1.f-T)*(1.f-T)*(1.f-T);
 }
 FVector ComputePushDir(const FVector& TargetWorld) const{
  if(PlayerSet){
   FVector Dir=TargetWorld-Game(PlayerSource.X,PlayerSource.Y,PlayerSource.Z);
   Dir.Z=0.f;
   if(Dir.Normalize())return Dir;
   const float Rad=FMath::DegreesToRadians(-PlayerYaw);
   return FVector(FMath::Cos(Rad),FMath::Sin(Rad),0.f);
  }
  return FVector::ForwardVector;
 }
 static float ComputeHitSide(const FVector& PushDir,float TargetYawDeg,uint32 Counter){
  const float Rad=FMath::DegreesToRadians(-TargetYawDeg);
  const FVector Right(-FMath::Sin(Rad),FMath::Cos(Rad),0.f);
  const float Dot=FVector::DotProduct(PushDir,Right);
  if(FMath::Abs(Dot)>.2f)return Dot>0.f?1.f:-1.f;
  return (Counter&1u)?1.f:-1.f;
 }
 static void ApplyBodyReactionTransform(AStaticMeshActor* A,const FVector& BaseLoc,const FQuat& BaseQuat,
                                        const FVector& PushDir,float HitSide,float Curve,bool Dying){
  if(!A)return;
  if(Curve<=.001f){
   A->SetActorLocationAndRotation(BaseLoc,BaseQuat,false,nullptr,ETeleportType::TeleportPhysics);
   return;
  }
  FVector Dir(PushDir.X,PushDir.Y,0.f);
  if(!Dir.Normalize()){
   Dir=-BaseQuat.GetAxisX();
   Dir.Z=0.f;
   if(!Dir.Normalize())Dir=FVector::ForwardVector;
  }
  const float BackCm=(Dying?24.f:18.f)*Curve;
  const float DropCm=(Dying?18.f:7.5f)*Curve;
  const float TiltDeg=(Dying?42.f:20.f)*Curve;
  const float TwistDeg=(Dying?18.f:12.f)*HitSide*Curve;
  FVector TiltAxis=FVector::CrossProduct(FVector::UpVector,Dir);
  if(!TiltAxis.Normalize())TiltAxis=FVector::RightVector;
  const FQuat TiltQuat(TiltAxis,FMath::DegreesToRadians(TiltDeg));
  const FQuat TwistQuat(FVector::UpVector,FMath::DegreesToRadians(TwistDeg));
  const FQuat FinalQuat=TiltQuat*TwistQuat*BaseQuat;
  const FVector FinalLoc=BaseLoc+Dir*BackCm-FVector(0.f,0.f,DropCm);
  A->SetActorLocationAndRotation(FinalLoc,FinalQuat,false,nullptr,ETeleportType::TeleportPhysics);
 }
 bool SpawnBlood(const FVector& World,bool Death,const FVector& PushDir){
  if(ExternalBlood)return true; // AshenBlood.h draws it
  if(Blood.IsEmpty())return false;
  const double Now=NowSec();
  FVector ToPlayer=PlayerSet?(Game(PlayerSource.X,PlayerSource.Y,PlayerSource.Z)-World):-PushDir;
  ToPlayer.Z=0.f;
  if(!ToPlayer.Normalize())ToPlayer=FVector(-PushDir.X,-PushDir.Y,0.f).GetSafeNormal();
  if(ToPlayer.IsNearlyZero())ToPlayer=FVector::ForwardVector;
  const FVector Right=FVector::CrossProduct(FVector::UpVector,ToPlayer).GetSafeNormal();
  // Shift the burst out of the torso centre onto the struck surface facing the player.
  const FVector Contact=World+ToPlayer*28.f+FVector(0.f,0.f,4.f);
  const int32 Count=Death?16:11;
  bool Spawned=false;
  for(int32 I=0;I<Count;++I){
   FBlood& Drop=Blood[BloodNext%Blood.Num()];
   const int32 Seed=BloodNext++;
   auto* A=Drop.Actor.Get();
   if(!A)continue;
   const float Frac=(Count>1)?float(I)/float(Count-1):.5f;
   const float Az=(Frac-.5f)*2.5f+float((Seed*37)%13-6)*.06f;
   const float FwdFactor=(I%3==0)?-.35f:(.55f+.35f*FMath::Cos(Az));
   const float SideFactor=FMath::Sin(Az)*(Death?1.15f:.95f);
   const float Speed=(Death?150.f:120.f)+float((I*29+Seed*17)%95);
   const float UpSpeed=(Death?95.f:75.f)+float((I*41+Seed*13)%115);
   FVector Horiz=ToPlayer*FwdFactor+Right*SideFactor;
   if(!Horiz.Normalize())Horiz=ToPlayer;
   Drop.Vel=Horiz*Speed+FVector(0.f,0.f,UpSpeed);
   Drop.Duration=(Death?.58:.48)+double((I*19)%15)*.012;
   Drop.Start=Now;
   Drop.Until=Now+Drop.Duration;
   const float SizeMul=(Death?1.18f:1.f)*(.85f+.35f*float((I*11)%5)/4.f);
   Drop.BaseScale=FVector(.18f*SizeMul,.062f*SizeMul,.062f*SizeMul);
   const FVector Offset=ToPlayer*float(I%3)*2.5f+Right*(SideFactor*6.f)+FVector(0.f,0.f,float((I%5)-2)*3.5f);
   A->SetActorLocation(Contact+Offset);
   A->SetActorRotation(Drop.Vel.Rotation());
   A->SetActorScale3D(Drop.BaseScale);
   if(Drop.Mid)Drop.Mid->SetVectorParameterValue(TEXT("Color"),FLinearColor(.68f,.022f,.018f));
   A->SetActorHiddenInGame(false);
   Spawned=true;
  }
  return Spawned;
 }
 void TickBlood(double Dt){
  const double Now=NowSec();
  for(FBlood& Drop:Blood){
   auto* A=Drop.Actor.Get();
   if(!A||Now>=Drop.Until){if(A)A->SetActorHiddenInGame(true);continue;}
   Drop.Vel.Z-=540.f*float(Dt);
   A->SetActorLocation(A->GetActorLocation()+Drop.Vel*float(Dt));
   if(!Drop.Vel.IsNearlyZero())A->SetActorRotation(Drop.Vel.Rotation());
   const float Left=float(FMath::Clamp((Drop.Until-Now)/FMath::Max(Drop.Duration,.05),0.,1.));
   const float Scale=.25f+.75f*FMath::Sqrt(Left);
   A->SetActorScale3D(Drop.BaseScale*Scale);
   if(Drop.Mid){
    const float Shade=.45f+.55f*Left;
    Drop.Mid->SetVectorParameterValue(TEXT("Color"),FLinearColor(.68f*Shade,.022f*Shade,.018f*Shade));
   }
  }
 }

public:
 template<class TMesh>
 void Load(const FString& Base,TMesh&& Mesh){
  if(Loaded)return;
  Loaded=true;
  FString Text;
  if(FFileHelper::LoadFileToString(Text,*(Base/TEXT("L00Fight/clips.json")))){
   TSharedPtr<FJsonObject> Root;
   if(FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Text),Root)&&Root.IsValid()){
    for(const TCHAR* Name:{TEXT("guard_walk"),TEXT("guard_hit"),TEXT("guard_attack"),TEXT("guard_idle"),
                           TEXT("guard_attack_alt"),TEXT("guard_recover"),TEXT("undead_hit"),
                           TEXT("charge"),TEXT("quick"),TEXT("slash"),TEXT("unarmed"),TEXT("kick"),TEXT("block"),
                           TEXT("body_idle"),TEXT("body_walk")}){
     const TSharedPtr<FJsonObject>* Object=nullptr;
     if(!Root->TryGetObjectField(Name,Object)||!Object||!Object->IsValid())continue;
     const TArray<TSharedPtr<FJsonValue>>* Frames=nullptr;
     if(!(*Object)->TryGetArrayField(TEXT("frames"),Frames)||!Frames)continue;
     FClip ClipData;double Fps=12.;
     if((*Object)->TryGetNumberField(TEXT("fps"),Fps))ClipData.Fps=float(FMath::Clamp(Fps,1.,60.));
     for(const auto& Item:*Frames){
      if(Item->Type!=EJson::String)continue;
      const FString Path=Item->AsString();
      if(!Path.StartsWith(TEXT("/Game/L00Fight/")))continue;
      if(UStaticMesh* Asset=LoadObject<UStaticMesh>(nullptr,*Path,nullptr,LOAD_NoWarn|LOAD_NoRedirects))
       ClipData.Frames.Emplace(Asset);
     }
     if(!ClipData.Frames.IsEmpty())Clips.Add(Name,MoveTemp(ClipData));
    }
   }
  }
  UE_LOG(LogTemp,Display,TEXT("Reborn fight clips=%d"),Clips.Num());
  const FClip* BodyClip=Clip(TEXT("body_idle"));
  if(!BodyClip)BodyClip=Clip(TEXT("body_walk"));
  // The baked body covered the camera in play; RB_BODY=1 brings it back.
  if(BodyClip&&FPlatformMisc::GetEnvironmentVariable(TEXT("RB_BODY"))==TEXT("1")){
   BodyActor=Mesh(BodyClip->Frames[0].Get(),FVector::ZeroVector,FRotator::ZeroRotator,true);
   if(auto* A=BodyActor.Get()){A->SetActorEnableCollision(false);A->SetActorHiddenInGame(true);}
  }
  if(UStaticMesh* Sphere=LoadObject<UStaticMesh>(nullptr,TEXT("/Engine/BasicShapes/Sphere.Sphere"),{},LOAD_NoWarn|LOAD_NoRedirects)){
   for(int32 I=0;I<48;++I){
    auto* A=Mesh(Sphere,FVector::ZeroVector,FRotator::ZeroRotator,true);
    if(!A)continue;
    A->SetActorEnableCollision(false);
    A->GetStaticMeshComponent()->SetCastShadow(false);
    A->SetActorHiddenInGame(true);
    FBlood Drop;Drop.Actor=A;
    Drop.Mid.Reset(A->GetStaticMeshComponent()->CreateDynamicMaterialInstance(0));
    if(Drop.Mid)Drop.Mid->SetVectorParameterValue(TEXT("Color"),FLinearColor(.68f,.022f,.018f));
    Blood.Add(Drop);
   }
  }
 }
 uint32 SuppressGuardMask=0;
 bool SuppressUndead=false;
 void SetSuppressed(uint32 GuardMask,bool Undead){SuppressGuardMask=GuardMask;SuppressUndead=Undead;}
 void Destroy(){
  Reset();
  Clips.Reset();
  Blood.Reset();
 }
 void Reset(){
  SuppressGuardMask=0;SuppressUndead=false;
  Mode.Empty();ShownFrame=-1;Elapsed=0.;
  HasEvent=false;EventCounter=0;EventKind=0;EventGeneration=0;ChestOpen=false;Detached=false;
  FeetSet=false;HeldBlocked=false;LastHit=-1;BodyMoving=false;BodyMode.Empty();
  InputHeld=false;SampleAllow=false;SampleDrawn=false;SampleImpaling=false;PressAt=0.;
  DonePosePrefix.Empty();
  HandKnockStart=0.;HandKnockUntil=0.;
  UndeadCtx=FUndeadContext();
  for(int32 I=0;I<8;++I){Guards[I]=FGuardState();GuardMorphs[I].Reset();}
  UndeadMorph.Reset();
  MorphCache.Reset();
  for(FBlood& Drop:Blood)if(auto* A=Drop.Actor.Get())A->SetActorHiddenInGame(true);
  if(auto* A=BodyActor.Get())A->SetActorHiddenInGame(true);
 }
 void SetPlayer(const FVector& Source,float Yaw,float Pitch){
  PlayerSource=Source;PlayerYaw=Yaw;PlayerPitch=Pitch;PlayerSet=true;
 }
 void SetUndeadId(int32 Id){
  if(Id>0){
   if(UndeadCtx.Id!=Id){
    UndeadCtx.HitActive=false;UndeadCtx.Dying=false;
    UndeadCtx.HitLogged=false;UndeadCtx.DeathLogged=false;
   }
   UndeadCtx.Id=Id;
   UndeadCtx.LastKnownId=Id;
   UndeadCtx.LastKnownAt=NowSec();
  }else{
   UndeadCtx.Id=-1;
  }
 }
 void SetUndeadTarget(bool Present,int32 Id,int32 Serial,int32 Phase,const FVector& Source,float Yaw){
  if(!Present){
   UndeadCtx.HasTarget=false;
   UndeadCtx.Id=-1;
   return;
  }
  const bool NewIdentity=(UndeadCtx.Id!=Id||UndeadCtx.Serial!=Serial);
  if(NewIdentity){
   UndeadCtx.HitActive=false;UndeadCtx.Dying=false;
   UndeadCtx.HitLogged=false;UndeadCtx.DeathLogged=false;
  }
  UndeadCtx.HasTarget=true;
  UndeadCtx.Id=Id;
  UndeadCtx.Serial=Serial;
  UndeadCtx.Phase=Phase;
  UndeadCtx.Source=Source;
  UndeadCtx.Yaw=Yaw;
  if(Id>0){
   UndeadCtx.LastKnownId=Id;
   UndeadCtx.LastKnownAt=NowSec();
  }
 }
 void SetUndeadCombatFrame(bool Present,int32 Id,int32 Serial,int32 Phase,const FVector& Source,float Yaw,
                           UStaticMesh* MeshA,UStaticMesh* MeshB,float Alpha,bool Fallback){
  SetUndeadTarget(Present,Id,Serial,Phase,Source,Yaw);
  UndeadCtx.CombatMeshA=MeshA;
  UndeadCtx.CombatMeshB=MeshB;
  UndeadCtx.CombatAlpha=Alpha;
  UndeadCtx.CombatFallback=Fallback;
 }
 void ClearGuardSlot(int32 Slot){
  if(Slot<0||Slot>=8)return;
  Guards[Slot].Visible=false;
  Guards[Slot].SmoothPosSet=false;
 }
 void SetFeet(const FVector& SourceFeet){EventFeet=SourceFeet;FeetSet=true;}
 void SetDetached(bool Value){Detached=Value;}
 bool DetachedCamera() const{return Detached;}
 bool IsHandsActive() const{return !Mode.IsEmpty();}
 bool IsUnarmed() const{return Mode==TEXT("unarmed");}
 bool IsSwordDrawn() const{return DrawnKnown&&LastDrawn;}
 // For the live skeleton (RB_ANIM=1): states it cannot follow stay here, and
 // the integration needs the meshes that carry the character materials.
 bool IsGuardDown(int32 Slot) const{
  return Slot>=0&&Slot<8&&Guards[Slot].Has&&(Guards[Slot].Dying||IsFallOrGroundPose(Guards[Slot].Pose));
 }
 bool IsUndeadDying(int32 Id) const{return UndeadCtx.Dying&&UndeadCtx.Id==Id;}
 void CollectMeshes(TArray<UStaticMesh*>& Out) const{
  for(const auto& Pair:Clips)
   for(const auto& Frame:Pair.Value.Frames)if(Frame)Out.Add(Frame.Get());
 }
 // Camera-local backward kick in cm on confirmed hit; applied in Ashen02.cpp
 // alongside HandLocal so the hands stay locked to the camera transform.
 float HandKnockbackCm() const{
  const double Now=NowSec();
  if(HandKnockUntil<=0.||Now>=HandKnockUntil)return 0.f;
  const double ElapsedSec=Now-HandKnockStart;
  const double Dur=FMath::Max(HandKnockUntil-HandKnockStart,.05);
  if(ElapsedSec<=0.)return 0.f;
  constexpr double Peak=.03;
  if(ElapsedSec<Peak)return 8.f*float(ElapsedSec/Peak);
  const float Left=float(FMath::Clamp((HandKnockUntil-Now)/FMath::Max(Dur-Peak,.05),0.,1.));
  return 8.f*Left*Left;
 }
 bool HasHandKnockback() const{return HandKnockUntil>0.&&NowSec()<HandKnockUntil;}
 FString CurrentHandsPose() const{
  if(Mode.IsEmpty())return FString();
  const FClip* C=Clip(*Mode);
  if(!C)return FString();
  return C->Frames[FrameAt(*C,Elapsed,Mode==TEXT("unarmed")||Mode==TEXT("block"))]->GetName();
 }
 FString LastHitText() const{
  return LastHit>=0?FString::Printf(TEXT("%d"),LastHit):TEXT("null");
 }
 FVector PlayerFeet() const{return FeetSet?EventFeet:PlayerSource-FVector(0.f,0.f,70.f);}
 // Returns the newly observed event kind (0 = baseline or no new event).
 bool ExternalBlood=false;
 int32 ObserveEvent(const FFightEventData& Data,uint32 Generation,FUndead& Undead){
  if(!Data.Present)return 0;
  if(Generation!=EventGeneration){EventGeneration=Generation;HasEvent=false;EventKind=0;}
  ChestOpen=(Data.Flags&1u)!=0;
  Detached=(Data.Flags&2u)!=0;
  // CombatFeedback can upgrade a hit to a death in place (same counter, kind 1->2).
  const bool DeathUpgrade=HasEvent&&Data.Counter==EventCounter&&Data.Kind==2&&EventKind!=2;
  if(HasEvent&&Data.Counter==EventCounter&&!DeathUpgrade)return 0;
  const bool First=!HasEvent;
  HasEvent=true;EventCounter=Data.Counter;EventKind=Data.Kind;
  if(First||Data.Kind==0)return 0;
  UE_LOG(LogTemp,Display,TEXT("Reborn fight event=%u kind=%u victim=%d flags=%u%s"),
   Data.Counter,Data.Kind,Data.Victim,Data.Flags,DeathUpgrade?TEXT(" upgrade=death"):TEXT(""));
  if(Data.Kind==1||Data.Kind==2){
   const double Now=NowSec();
   const bool IsDeath=(Data.Kind==2);
   const bool HasHitPos=(Data.Flags&4u)!=0;
   const FVector HitWorld=Game(Data.Hit[0],Data.Hit[1],Data.Hit[2]);
   LastHit=int32(Data.Counter);
   bool BloodSpawned=false;
   if(HasHitPos)BloodSpawned=SpawnBlood(HitWorld,IsDeath,ComputePushDir(HitWorld));
   bool MatchedGuard=false;
   if(Data.Victim!=0){
    for(auto& G:Guards){
     if(!G.Has||G.Id!=Data.Victim)continue;
     if(!G.Visible&&(Now-G.LastSample)>.35)continue;
     MatchedGuard=true;
     const FVector TargetWorld=HasHitPos?HitWorld:Game(G.Pos.X,G.Pos.Y,G.Pos.Z);
     const FVector PushDir=ComputePushDir(TargetWorld);
     const float Side=ComputeHitSide(PushDir,G.FacingYaw,Data.Counter);
     if(IsDeath){
      G.Dying=true;G.DeathStart=Now;G.DeathEventCounter=Data.Counter;
      G.DeathLogged=false;G.DeathBlood=BloodSpawned;
      G.HitActive=false;G.PushDir=PushDir;G.HitSide=Side;
      G.AttackState=2;G.StateStart=Now;G.NextAttack=Now+2.0;
      G.Elapsed=0.;G.Frame=-1;
     }else if(!G.Dying&&!IsFallOrGroundPose(G.Pose)){
      const double HitDur=ClipDuration(TEXT("guard_hit"),.52,.48,.85);
      G.HitActive=true;G.HitStart=Now;G.HitUntil=Now+HitDur;
      G.HitEventCounter=Data.Counter;G.HitLogged=false;G.HitBlood=BloodSpawned;
      G.PushDir=PushDir;G.HitSide=Side;
      G.AttackState=2;G.StateStart=Now;G.NextAttack=Now+1.25;
      G.Elapsed=0.;G.Frame=-1;
     }
     break;
    }
    const bool MatchesUndead=!MatchedGuard&&(
     (UndeadCtx.Id>0&&Data.Victim==UndeadCtx.Id)
     ||(UndeadCtx.LastKnownId>0&&Data.Victim==UndeadCtx.LastKnownId&&(Now-UndeadCtx.LastKnownAt)<=1.5));
    if(MatchesUndead){
     const FVector TargetWorld=HasHitPos?HitWorld:Game(UndeadCtx.Source.X,UndeadCtx.Source.Y,UndeadCtx.Source.Z);
     const FVector PushDir=ComputePushDir(TargetWorld);
     const float Side=ComputeHitSide(PushDir,UndeadCtx.Yaw,Data.Counter);
     if(IsDeath){
      UndeadCtx.Dying=true;UndeadCtx.DeathStart=Now;UndeadCtx.DeathEventCounter=Data.Counter;
      UndeadCtx.DeathLogged=false;UndeadCtx.DeathBlood=BloodSpawned;
      UndeadCtx.HitActive=false;UndeadCtx.PushDir=PushDir;UndeadCtx.HitSide=Side;
     }else if(!UndeadCtx.Dying&&UndeadCtx.Phase==0){
      const double HitDur=ClipDuration(TEXT("undead_hit"),.52,.48,.85);
      UndeadCtx.HitActive=true;UndeadCtx.HitStart=Now;UndeadCtx.HitUntil=Now+HitDur;
      UndeadCtx.HitEventCounter=Data.Counter;UndeadCtx.HitLogged=false;UndeadCtx.HitBlood=BloodSpawned;
      UndeadCtx.PushDir=PushDir;UndeadCtx.HitSide=Side;
     }
    }else if(!MatchedGuard&&BloodSpawned){
     UE_LOG(LogTemp,Display,TEXT("Reborn fight react shown target=unmatched victim=%d event=%u kind=%u blood=1"),
      Data.Victim,Data.Counter,Data.Kind);
    }
   }
   if(!DeathUpgrade){
    HandKnockStart=Now;HandKnockUntil=Now+.18;
   }
   (void)Undead;
   return int32(Data.Kind);
  }
  return int32(Data.Kind);
 }
 void ObserveGuard(int32 Slot,int32 Id,int32 Serial,const FVector& Source,const FString& PoseName,
                   UStaticMesh* BaseMesh=nullptr){
  if(Slot<0||Slot>=8)return;
  FGuardState& G=Guards[Slot];
  if(G.Id!=Id||G.Serial!=Serial){G=FGuardState();G.Id=Id;G.Serial=Serial;}
  const double Now=NowSec();
  if(G.Has){
   const float Moved=FVector::Dist2D(G.Pos,Source);
   const double Dt=Now-G.LastSample;
   if(Moved>0.f)G.TargetWalkPhase+=double(Moved)/55.0;
   if(Dt>.005&&Dt<1.)G.Speed=FMath::Lerp(G.Speed,FMath::Clamp(Moved/float(Dt),0.f,400.f),.5f);
   if(Moved>.1f)G.WalkUntil=Now+.35;
  }else{
   G.SmoothWorld=Game(Source.X,Source.Y,Source.Z);
   G.SmoothPosSet=true;
   G.TargetWalkPhase=0.;
   G.DisplayWalkPhase=0.;
  }
  G.PrevPos=G.Pos;G.Pos=Source;G.Has=true;G.Visible=true;G.Pose=PoseName;G.LastSample=Now;
  if(BaseMesh&&G.BaseMesh.Get()!=BaseMesh)G.BaseMesh.Reset(BaseMesh);
 }
 // Once-per-frame LPM edges from the focused input path, so the windup
 // starts on the press frame instead of the next sample, and a short tap
 // becomes one quick cut while a hold becomes the heavy slash on release.
 // Attack poses from Source never pre-play a fastattack ahead of this.
 void Input(bool Held){
  if(SampleImpaling){if(Held)HeldBlocked=true;InputHeld=Held;return;}
  if(!Held)HeldBlocked=false;
  const bool Press=Held&&!InputHeld,Release=!Held&&InputHeld;
  InputHeld=Held;
  if(Press&&!HeldBlocked&&SampleAllow&&SampleDrawn&&!SampleDetached&&Clip(TEXT("charge"))){
   Mode=TEXT("charge");Elapsed=0.;ShownFrame=-1;PressAt=NowSec();
  }else if(Release&&Mode==TEXT("charge")){
   Mode=(NowSec()-PressAt<.28&&Clip(TEXT("quick")))?TEXT("quick"):TEXT("slash");
   Elapsed=0.;ShownFrame=-1;
  }
 }
 bool ApplyHands(AStaticMeshActor* Hands,const FString& PoseName,bool Held,bool Impaling,bool SwordDrawn=true,bool Allow=true){
  HandsActor=Hands;
  SampleAllow=Allow;SampleDrawn=SwordDrawn;SampleDetached=Detached;SampleImpaling=Impaling;
  if(Impaling){
   // A press that starts during the impale must not queue a charge, and
   // no stale fight mode may overwrite the impale clip.
   if(Held)HeldBlocked=true;
   Mode.Empty();ShownFrame=-1;
   return false;
  }
  if(!Held)HeldBlocked=false;
  if(!Allow){
   if(!Mode.IsEmpty()){Mode.Empty();ShownFrame=-1;}
   return false;
  }
  // Drawn comes from the packet hand flag, not from the chest state; a
  // sheathed sword (including while moving) or a detached camera cancels
  // the weapon clips at once. Detached arrives via SetDetached, set from
  // the current sample before Apply.
  const bool Drawn=SwordDrawn&&!Detached;
  if(DrawnKnown&&LastDrawn&&!Drawn&&(Mode==TEXT("charge")||Mode==TEXT("slash")||Mode==TEXT("quick"))){
   Mode.Empty();ShownFrame=-1;
  }
  DrawnKnown=true;LastDrawn=Drawn;
  if(!DonePosePrefix.IsEmpty()&&!PoseName.StartsWith(DonePosePrefix))DonePosePrefix.Empty();
  const bool KickPose=PoseName.StartsWith(TEXT("ArmsKick")),BlockPose=PoseName.StartsWith(TEXT("ArmsBlock"));
  const bool EvadePose=PoseName.StartsWith(TEXT("ArmsEvade"))||PoseName.StartsWith(TEXT("ArmsEV"))
   ||PoseName.StartsWith(TEXT("ArmsDodge"))||PoseName.StartsWith(TEXT("ArmsRoll"));
  if(EvadePose){
   if(Mode==TEXT("charge")||Mode==TEXT("quick")||Mode==TEXT("slash")){Mode.Empty();ShownFrame=-1;}
   return false;
  }
  if(KickPose||BlockPose){
   const TCHAR* Wanted=KickPose?TEXT("kick"):TEXT("block");
   // A finished one-shot kick must not multiply while Source keeps
   // sending the same pose; the base Arms pose takes over instead.
   if(!DonePosePrefix.IsEmpty()&&PoseName.StartsWith(DonePosePrefix))return false;
   if(Drawn&&Clip(Wanted)){
    if(Mode!=Wanted){Mode=Wanted;Elapsed=0.;ShownFrame=-1;}
    return true;
   }
   if(Mode==TEXT("charge")||Mode==TEXT("quick")||Mode==TEXT("slash")||Mode==TEXT("kick")||Mode==TEXT("block")){
    Mode.Empty();ShownFrame=-1;
   }
   return false;
  }
  if(Mode==TEXT("kick")||Mode==TEXT("block")){Mode.Empty();ShownFrame=-1;return false;}
  // The windup started on the LPM press frame in Input(); while it owns
  // the hands, Source attack poses never show a fastattack ahead of it.
  // Only the release (handled there), kick, block, evade or sheathing end it.
  if(Mode==TEXT("charge")){
   if(!Drawn){Mode.Empty();ShownFrame=-1;return false;}
   return true;
  }
  if(Mode==TEXT("quick")||Mode==TEXT("slash")){
   if(!Drawn){Mode.Empty();ShownFrame=-1;return false;}
   return true;
  }
  // Sample-only fallback when no input edge was delivered this frame.
  if(Held&&!HeldBlocked&&Drawn&&Clip(TEXT("charge"))){
   Mode=TEXT("charge");Elapsed=0.;ShownFrame=-1;PressAt=NowSec();InputHeld=true;return true;
  }
  if(Mode==TEXT("unarmed")&&(Drawn||Detached)){
   Mode.Empty();ShownFrame=-1;return false;
  }
  if(!Drawn&&!Detached&&Hands&&Clip(TEXT("unarmed"))){
   // No weapon: show the animated empty hands even though the sample
   // hid the sword hands, for Idle, Step and the other quiet poses.
   if(Mode!=TEXT("unarmed")){Mode=TEXT("unarmed");Elapsed=0.;ShownFrame=-1;}
   // Swap now: Tick may be gated, and the old mesh still holds a sword.
   const FClip* Empty=Clip(TEXT("unarmed"));
   Hands->GetStaticMeshComponent()->SetStaticMesh(Empty->Frames[FrameAt(*Empty,Elapsed,true)].Get());
   Hands->SetActorHiddenInGame(false);
   return true;
  }
  if(Mode==TEXT("unarmed")){Mode.Empty();ShownFrame=-1;}
  return false;
 }
 void Tick(const TArray<AStaticMeshActor*>& GuardActors,FUndead& Undead,bool Allowed,bool Running){
  const double Now=NowSec();
  const double Dt=Running&&LastTick>0.?FMath::Clamp(Now-LastTick,0.,.1):0.;
  LastTick=Now;
  if(!Running)return;
  if(!Allowed){
   // Loading, no signal and other covered states show no body or effects.
   if(auto* A=BodyActor.Get())A->SetActorHiddenInGame(true);
   for(FBlood& Drop:Blood)if(auto* A=Drop.Actor.Get())A->SetActorHiddenInGame(true);
   UndeadMorph.ShowStatic(Undead.GetActor());
   return;
  }
  TickBlood(Dt);
  // Hands: charge holds its last frame, slash plays once, unarmed loops.
  if(auto* Hands=HandsActor.Get()){
   if(!Mode.IsEmpty()){
    if(const FClip* C=Clip(*Mode)){
     Elapsed+=Dt;
     const bool Loop=Mode==TEXT("unarmed")||Mode==TEXT("block");
     const int32 Index=int32(Elapsed*double(C->Fps));
     if((Mode==TEXT("slash")||Mode==TEXT("quick")||Mode==TEXT("kick"))&&Index>=C->Frames.Num()){
      if(Mode==TEXT("kick"))DonePosePrefix=TEXT("ArmsKick");
      Mode.Empty();ShownFrame=-1;
     }
     else{
      const int32 Frame=FrameAt(*C,Elapsed,Loop);
      ShownFrame=Frame;
      if(Hands->GetStaticMeshComponent()->GetStaticMesh()!=C->Frames[Frame].Get())
       Hands->GetStaticMeshComponent()->SetStaticMesh(C->Frames[Frame].Get());
     }
    }else Mode.Empty();
   }
  }
  // Guards: strict priority order:
  // 1) Source Fall/Ground pose (ragdoll fall always wins)
  // 2) Confirmed FX01 death (kind 2)
  // 3) Confirmed FX01 hit reaction (kind 1) with recoil + clip
  // 4) Calibrated Source BodyHit pose
  // 5) Normal chase/attack/recover/idle with smooth frame interpolation.
  const FVector Feet=PlayerFeet();
  for(int32 Slot=0;Slot<8;++Slot){
   FGuardState& G=Guards[Slot];
   AStaticMeshActor* A=GuardActors.IsValidIndex(Slot)?GuardActors[Slot]:nullptr;
   if(!A||!G.Has||A->IsHidden()){
    GuardMorphs[Slot].ShowStatic(A);
    G.Visible=false;
    G.SmoothPosSet=false;
    continue;
   }
   G.Visible=true;
   // Skip legacy CPU vertex morphing when AshenRig renders this guard.
   if((SuppressGuardMask&(1u<<Slot))!=0){
    GuardMorphs[Slot].ShowStatic(A);
    continue;
   }
   const FVector TargetWorld=Game(G.Pos.X,G.Pos.Y,G.Pos.Z);
   if(IsFallOrGroundPose(G.Pose)){
    // Source fall/ground takes absolute priority over hit clips and facing.
    GuardMorphs[Slot].ShowStatic(A,G.BaseMesh.Get());
    G.Mode.Empty();G.Frame=-1;G.HitActive=false;
    G.SmoothWorld=TargetWorld;G.SmoothPosSet=true;
    if(G.Dying&&!G.DeathLogged){
     G.DeathLogged=true;
     UE_LOG(LogTemp,Display,TEXT("Reborn fight react shown target=guard id=%d event=%u kind=2 clip=source_fall recoil=0 blood=%d"),
      G.Id,G.DeathEventCounter,G.DeathBlood?1:0);
    }
    continue;
   }
   if(!G.SmoothPosSet||FVector::DistSquared(G.SmoothWorld,TargetWorld)>120.f*120.f){
    G.SmoothWorld=TargetWorld;G.SmoothPosSet=true;
   }else{
    const float PosAlpha=1.f-FMath::Exp(-float(Dt)/.03f);
    G.SmoothWorld=FMath::Lerp(G.SmoothWorld,TargetWorld,PosAlpha);
   }
   // Rate-limited turn toward the player while alive; dying guards keep their heading.
   if(!G.FacingSet){
    G.FacingYaw=FMath::RadiansToDegrees(FMath::Atan2(Feet.Y-G.Pos.Y,Feet.X-G.Pos.X));
    G.FacingSet=true;
   }else if(!G.Dying){
    const float WantYaw=FMath::RadiansToDegrees(FMath::Atan2(Feet.Y-G.Pos.Y,Feet.X-G.Pos.X));
    float Delta=WantYaw-G.FacingYaw;
    while(Delta>180.f)Delta-=360.f;
    while(Delta<-180.f)Delta+=360.f;
    const float Step=FMath::Clamp(Delta,-240.f*float(Dt),240.f*float(Dt));
    G.FacingYaw+=Step*(FMath::Abs(Delta)<25.f?.55f:1.f);
   }
   const FQuat BaseQuat=FRotator(0.f,-G.FacingYaw,0.f).Quaternion();
   if(G.Dying){
    const double DeathElapsed=FMath::Max(Now-G.DeathStart,0.);
    const TCHAR* ShownClip=TEXT("recoil_only");
    if(const FClip* C=ClipMulti(TEXT("guard_hit"))){
     UStaticMesh *MeshA=nullptr,*MeshB=nullptr;float Alpha=0.f;
     G.Frame=AshenSampleClipFrames(C->Frames,C->Fps,DeathElapsed,false,MeshA,MeshB,Alpha);
     G.Mode=TEXT("guard_hit");
     GuardMorphs[Slot].Apply(A,MeshA,MeshB,Alpha,MorphCache);
     ShownClip=TEXT("guard_hit");
    }else if(G.BaseMesh){
     GuardMorphs[Slot].ShowStatic(A,G.BaseMesh.Get());
    }
    ApplyBodyReactionTransform(A,G.SmoothWorld,BaseQuat,G.PushDir,G.HitSide,DeathCurve(DeathElapsed),true);
    if(!G.DeathLogged){
     G.DeathLogged=true;
     UE_LOG(LogTemp,Display,TEXT("Reborn fight react shown target=guard id=%d event=%u kind=2 clip=%s recoil=1 blood=%d"),
      G.Id,G.DeathEventCounter,ShownClip,G.DeathBlood?1:0);
    }
    continue;
   }
   if(G.HitActive&&Now<G.HitUntil){
    const double HitElapsed=FMath::Max(Now-G.HitStart,0.);
    const double HitDur=FMath::Max(G.HitUntil-G.HitStart,.18);
    const TCHAR* ShownClip=TEXT("recoil_only");
    if(const FClip* C=ClipMulti(TEXT("guard_hit"))){
     UStaticMesh *MeshA=nullptr,*MeshB=nullptr;float Alpha=0.f;
     G.Frame=AshenSampleClipFrames(C->Frames,C->Fps,HitElapsed,false,MeshA,MeshB,Alpha);
     G.Mode=TEXT("guard_hit");
     GuardMorphs[Slot].Apply(A,MeshA,MeshB,Alpha,MorphCache);
     ShownClip=TEXT("guard_hit");
    }else if(const FClip* Fallback=Clip(G.Mode.IsEmpty()?TEXT("guard_idle"):*G.Mode)){
     UStaticMesh *MeshA=nullptr,*MeshB=nullptr;float Alpha=0.f;
     AshenSampleClipFrames(Fallback->Frames,Fallback->Fps,G.Elapsed,true,MeshA,MeshB,Alpha);
     GuardMorphs[Slot].Apply(A,MeshA,MeshB,Alpha,MorphCache);
    }else if(G.BaseMesh){
     GuardMorphs[Slot].ShowStatic(A,G.BaseMesh.Get());
    }
    ApplyBodyReactionTransform(A,G.SmoothWorld,BaseQuat,G.PushDir,G.HitSide,FlinchCurve(HitElapsed,HitDur),false);
    if(!G.HitLogged){
     G.HitLogged=true;
     UE_LOG(LogTemp,Display,TEXT("Reborn fight react shown target=guard id=%d event=%u kind=1 clip=%s recoil=1 blood=%d"),
      G.Id,G.HitEventCounter,ShownClip,G.HitBlood?1:0);
    }
    continue;
   }
   G.HitActive=false;
   if(G.Pose.Contains(TEXT("Hit"))){
    // Calibrated arena edge BodyHit pose from Source stays untouched.
    GuardMorphs[Slot].ShowStatic(A,G.BaseMesh.Get());
    G.Mode.Empty();G.Frame=-1;
    continue;
   }
   const float Dist=FVector::Dist2D(G.Pos,Feet);
   const TCHAR* Wanted=nullptr;
   bool Loop=true;
   if(G.AttackState==1){
    const FClip* Attack=Clip(G.AttackAlt?TEXT("guard_attack_alt"):TEXT("guard_attack"));
    if(!Attack)Attack=Clip(G.AttackAlt?TEXT("guard_attack"):TEXT("guard_attack_alt"));
    if(Attack&&Now-G.StateStart<double(Attack->Frames.Num())/double(FMath::Max(Attack->Fps,1.f))){
     Wanted=G.AttackAlt&&Clip(TEXT("guard_attack_alt"))?TEXT("guard_attack_alt"):TEXT("guard_attack");
     Loop=false;
    }else{
     G.AttackState=2;G.StateStart=Now;G.NextAttack=Now+1.15;
     Wanted=Clip(TEXT("guard_recover"))?TEXT("guard_recover"):TEXT("guard_idle");Loop=false;
    }
   }else if(G.AttackState==2){
    // Recovery is checked before the attack start, so a close player can
    // never cut the regeneration short by standing in range.
    Wanted=Clip(TEXT("guard_recover"))?TEXT("guard_recover"):TEXT("guard_idle");Loop=false;
    if(Now-G.StateStart>.6)G.AttackState=0;
   }else if(G.AttackState==0&&Dist<=85.f&&FMath::Abs(G.Pos.Z-Feet.Z)<=60.f&&Now>=G.NextAttack){
    G.AttackState=1;G.StateStart=Now;G.AttackAlt=!G.AttackAlt;G.Elapsed=0.;G.Frame=-1;
    Wanted=G.AttackAlt&&Clip(TEXT("guard_attack_alt"))?TEXT("guard_attack_alt"):TEXT("guard_attack");
    Loop=false;
    if(!Clip(Wanted)){Wanted=nullptr;G.AttackState=0;}
   }else if((Now<G.WalkUntil||G.Speed>12.f)&&Clip(TEXT("guard_walk"))){
    Wanted=TEXT("guard_walk");
   }else if(Clip(TEXT("guard_idle"))){
    Wanted=TEXT("guard_idle");
   }
   const FClip* C=Wanted?Clip(Wanted):nullptr;
   if(!C){
    GuardMorphs[Slot].ShowStatic(A,G.BaseMesh.Get());
    A->SetActorLocationAndRotation(G.SmoothWorld,BaseQuat,false,nullptr,ETeleportType::TeleportPhysics);
    G.Mode.Empty();G.Frame=-1;
    continue;
   }
   if(G.Mode!=Wanted){G.Mode=Wanted;G.Elapsed=0.;G.Frame=-1;}
   G.Elapsed+=Dt;
   UStaticMesh *MeshA=nullptr,*MeshB=nullptr;
   float Alpha=0.f;
   if(G.Mode==TEXT("guard_walk")){
    // Advance walk phase smoothly between samples while tracking measured displacement.
    if(G.Speed>8.f&&G.DisplayWalkPhase<G.TargetWalkPhase+.12)
     G.DisplayWalkPhase+=double(G.Speed)*Dt/55.0;
    const double Catchup=double(1.f-FMath::Exp(-float(Dt)/.06f));
    G.DisplayWalkPhase=FMath::Lerp(G.DisplayWalkPhase,G.TargetWalkPhase,Catchup);
    G.Frame=AshenSamplePhaseFrames(C->Frames,G.DisplayWalkPhase,MeshA,MeshB,Alpha);
   }else{
    G.Frame=AshenSampleClipFrames(C->Frames,C->Fps,G.Elapsed,Loop,MeshA,MeshB,Alpha);
   }
   if(G.Mode==TEXT("guard_recover")&&!Loop&&G.Frame>=C->Frames.Num()-1&&G.AttackState==2)G.AttackState=0;
   GuardMorphs[Slot].Apply(A,MeshA,MeshB,Alpha,MorphCache);
   A->SetActorLocationAndRotation(G.SmoothWorld,BaseQuat,false,nullptr,ETeleportType::TeleportPhysics);
  }
  // Undead: fall/down/impaled phases from FCombat always outrank standing hit reactions;
  // standing hits play undead_hit (interpolated) + physical recoil/flinch, and idle/fall
  // clips from FCombat are smoothly interpolated at source timing without sample resets.
  if(auto* A=Undead.GetActor()){
   if(A->IsHidden()||!UndeadCtx.HasTarget||SuppressUndead){
    UndeadMorph.ShowStatic(A);
   }else if(UndeadCtx.Phase>=1){
    UndeadCtx.HitActive=false;
    if(UndeadCtx.CombatFallback){
     UndeadMorph.ShowStatic(A);
    }else if(UStaticMesh* MeshA=UndeadCtx.CombatMeshA.Get()){
     UndeadMorph.Apply(A,MeshA,UndeadCtx.CombatMeshB.Get(),UndeadCtx.CombatAlpha,MorphCache);
    }else{
     UndeadMorph.ShowStatic(A);
    }
    if(UndeadCtx.Dying&&!UndeadCtx.DeathLogged){
     UndeadCtx.DeathLogged=true;
     UE_LOG(LogTemp,Display,TEXT("Reborn fight react shown target=undead id=%d event=%u kind=2 clip=phase_%d recoil=0 blood=%d"),
      UndeadCtx.Id,UndeadCtx.DeathEventCounter,UndeadCtx.Phase,UndeadCtx.DeathBlood?1:0);
    }
   }else{
    const FVector BaseLoc=Game(UndeadCtx.Source.X,UndeadCtx.Source.Y,UndeadCtx.Source.Z);
    const FQuat BaseQuat=FRotator(0.f,-UndeadCtx.Yaw,0.f).Quaternion();
    if(UndeadCtx.Dying){
     const double DeathElapsed=FMath::Max(Now-UndeadCtx.DeathStart,0.);
     const TCHAR* ShownClip=TEXT("recoil_only");
     if(const FClip* C=ClipMulti(TEXT("undead_hit"))){
      UStaticMesh *MeshA=nullptr,*MeshB=nullptr;float Alpha=0.f;
      AshenSampleClipFrames(C->Frames,C->Fps,DeathElapsed,false,MeshA,MeshB,Alpha);
      UndeadMorph.Apply(A,MeshA,MeshB,Alpha,MorphCache);
      ShownClip=TEXT("undead_hit");
     }else if(UStaticMesh* MeshA=UndeadCtx.CombatMeshA.Get()){
      UndeadMorph.Apply(A,MeshA,UndeadCtx.CombatMeshB.Get(),UndeadCtx.CombatAlpha,MorphCache);
     }
     ApplyBodyReactionTransform(A,BaseLoc,BaseQuat,UndeadCtx.PushDir,UndeadCtx.HitSide,DeathCurve(DeathElapsed),true);
     if(!UndeadCtx.DeathLogged){
      UndeadCtx.DeathLogged=true;
      UE_LOG(LogTemp,Display,TEXT("Reborn fight react shown target=undead id=%d event=%u kind=2 clip=%s recoil=1 blood=%d"),
       UndeadCtx.Id,UndeadCtx.DeathEventCounter,ShownClip,UndeadCtx.DeathBlood?1:0);
     }
    }else if(UndeadCtx.HitActive&&Now<UndeadCtx.HitUntil){
     const double HitElapsed=FMath::Max(Now-UndeadCtx.HitStart,0.);
     const double HitDur=FMath::Max(UndeadCtx.HitUntil-UndeadCtx.HitStart,.18);
     const TCHAR* ShownClip=TEXT("recoil_only");
     if(const FClip* C=ClipMulti(TEXT("undead_hit"))){
      UStaticMesh *MeshA=nullptr,*MeshB=nullptr;float Alpha=0.f;
      AshenSampleClipFrames(C->Frames,C->Fps,HitElapsed,false,MeshA,MeshB,Alpha);
      UndeadMorph.Apply(A,MeshA,MeshB,Alpha,MorphCache);
      ShownClip=TEXT("undead_hit");
     }else if(UStaticMesh* MeshA=UndeadCtx.CombatMeshA.Get()){
      UndeadMorph.Apply(A,MeshA,UndeadCtx.CombatMeshB.Get(),UndeadCtx.CombatAlpha,MorphCache);
     }
     ApplyBodyReactionTransform(A,BaseLoc,BaseQuat,UndeadCtx.PushDir,UndeadCtx.HitSide,FlinchCurve(HitElapsed,HitDur),false);
     if(!UndeadCtx.HitLogged){
      UndeadCtx.HitLogged=true;
      UE_LOG(LogTemp,Display,TEXT("Reborn fight react shown target=undead id=%d event=%u kind=1 clip=%s recoil=1 blood=%d"),
       UndeadCtx.Id,UndeadCtx.HitEventCounter,ShownClip,UndeadCtx.HitBlood?1:0);
     }
    }else{
     UndeadCtx.HitActive=false;
     if(UStaticMesh* MeshA=UndeadCtx.CombatMeshA.Get()){
      UndeadMorph.Apply(A,MeshA,UndeadCtx.CombatMeshB.Get(),UndeadCtx.CombatAlpha,MorphCache);
     }else{
      UndeadMorph.ShowStatic(A);
     }
    }
   }
  }
  // Player body (legs and lower torso) only when looking down at the feet.
  // It stays hidden when the eye drops close to the legs (crouch or a low
  // camera), so the mesh can never cross the face while moving.
  if(auto* A=BodyActor.Get()){
   const float EyeHeight=PlayerSource.Z-Feet.Z;
   const bool Show=Allowed&&PlayerSet&&PlayerPitch>=20.f&&PlayerPitch<=78.f
    &&EyeHeight>=55.f&&!Detached;
   if(!Show){A->SetActorHiddenInGame(true);}
   else{
    if(FVector::Dist2D(PrevFeet,Feet)>.5f)BodyMoveUntil=Now+.25;
    BodyMoving=Now<BodyMoveUntil;
    PrevFeet=Feet;
    const TCHAR* Wanted=BodyMoving?TEXT("body_walk"):TEXT("body_idle");
    if(!Clip(Wanted))Wanted=BodyMoving?TEXT("body_idle"):TEXT("body_walk");
    if(const FClip* C=Clip(Wanted)){
     if(BodyMode!=Wanted){BodyMode=Wanted;BodyElapsed=0.;BodyFrame=-1;}
     BodyElapsed+=Dt;
     const int32 Frame=FrameAt(*C,BodyElapsed,true);
     if(Frame!=BodyFrame){BodyFrame=Frame;A->GetStaticMeshComponent()->SetStaticMesh(C->Frames[Frame].Get());}
     A->SetActorLocationAndRotation(Game(Feet.X,Feet.Y,Feet.Z),FRotator(0.f,-PlayerYaw,0.f),
      false,nullptr,ETeleportType::TeleportPhysics);
     A->SetActorHiddenInGame(false);
    }else A->SetActorHiddenInGame(true);
   }
  }
 }
};

} // namespace Ashen
