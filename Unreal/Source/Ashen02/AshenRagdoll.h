#pragma once

#include "AshenDebris.h"
#include "AshenPhysicsData.h"
#include "PhysicsProxy/SingleParticlePhysicsProxy.h"

// Corpses calculated here instead of in Source. The game dissolves the undead
// about a second after they fall: the body loses its weight, drifts up for two
// seconds and is removed in mid-air. Here it stays, so its own solids and joints
// (Private/Physics/Ragdolls.bin) keep it on the ground and bring it to rest.
namespace Ashen {

// The last samples of one body from Source, UE world space.
struct FRagTrail {
 struct FShot {uint32 Ms=0;TArray<FTransform> At;};
 TArray<int32> Bones;
 TArray<FShot> Shots; // oldest first
 struct FPoint {uint32 Ms=0;FVector At;};
 TArray<FPoint> Path; // centre of the body, 0.4 s
 void Add(uint32 Ms,const TArray<int32>& InBones,TArray<FTransform>&& At){
  if(InBones!=Bones||(Shots.Num()&&Ms-Shots.Last().Ms>250u)){Bones=InBones;Shots.Reset();Path.Reset();}
  if(Shots.Num()&&Ms==Shots.Last().Ms)return;
  if(Shots.Num()>=4)Shots.RemoveAt(0);
  FVector Centre=FVector::ZeroVector;
  for(const FTransform& T:At)Centre+=T.GetLocation()/FMath::Max(1,At.Num());
  while(Path.Num()&&Ms-Path[0].Ms>400u)Path.RemoveAt(0);
  Path.Add({Ms,Centre});
  Shots.Add({Ms,MoveTemp(At)});
 }
 // Over the whole trail (about 50 ms): one server step is too short, the
 // stream repeats some of them.
 bool Speeds(TArray<FVector>& Linear,TArray<FVector>& Angular) const{
  Linear.Init(FVector::ZeroVector,Bones.Num());Angular=Linear;
  if(Shots.Num()<2)return false;
  const FShot& A=Shots[0];const FShot& B=Shots.Last();
  const double Dt=(B.Ms-A.Ms)*.001;
  if(Dt<.005)return false;
  for(int32 I=0;I<Bones.Num();++I){
   Linear[I]=(B.At[I].GetLocation()-A.At[I].GetLocation())/Dt;
   FQuat Q=B.At[I].GetRotation()*A.At[I].GetRotation().Inverse();
   Q.EnforceShortestArcWith(FQuat::Identity);
   Angular[I]=Q.ToRotationVector()/Dt;
  }
  return true;
 }
 // Dissolving: a steady climb of 15-250 cm/s, nearly straight up and without
 // gravity, for 0.3 s. Anything thrown loses 450 cm/s in that time. Checked on
 // the recordings of 13 games (Runs/fiz-ciala/unoszenie.py).
 bool Floating() const{
  if(Path.Num()<3)return false;
  const int32 I=Path.Num()-1;int32 J=I;
  while(J>0&&Path[I].Ms-Path[J].Ms<150u)--J;
  int32 H=J;
  while(H>0&&Path[I].Ms-Path[H].Ms<300u)--H;
  const double D1=(Path[I].Ms-Path[J].Ms)*.001,D2=(Path[J].Ms-Path[H].Ms)*.001;
  if(D1<.14||D1>.25||D2<.1||D2>.25)return false;
  const FVector A=(Path[I].At-Path[J].At)/D1,B=(Path[J].At-Path[H].At)/D2;
  auto Up=[](const FVector& V){return V.Z>15.&&V.Z<250.&&V.SizeSquared2D()<75.*75.;};
  return Up(A)&&Up(B)&&FMath::Abs(A.Z-B.Z)<75.;
 }
 bool Moving() const{
  TArray<FVector> V,W;
  if(!Speeds(V,W))return false;
  for(const FVector& X:V)if(X.SizeSquared()>FMath::Square(15.))return true;
  return false;
 }
};

class FRagdolls {
public:
 // RB_UE_RAGDOLL: 0 = never, 1 = when Source dissolves a body or lets go of a
 // moving one, 2 = from death.
 static int32 Mode(){
  static const int32 M=[]{
   const FString V=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_UE_RAGDOLL"));
   return V==TEXT("0")||!FPhysData::Enabled()?0:V==TEXT("2")?2:1;
  }();
  return M;
 }
 struct FStats {uint32 Taken=0,Rested=0,Forced=0,Lost=0,Caught=0;double TakeMs=0.,RestAt=0.;} Stats;
 struct FBodyState {FVector V,W;};
 struct FOne {
  uint64 Key=0;
  const FPhysModel* Model=nullptr;
  FPhysSpawn Spawn;
  TArray<int32> Solid; // per bone of the trail
  TArray<FVector> Centre;          // last frame, per solid
  TArray<FTransform> Mark;double MarkAt=0.;
  TArray<FBodyState> Held;         // while paused
  double Age=0.,Top=0.;
  int32 Calm=0;
 };
 static constexpr int32 MaxLive=16;

 void Load(UWorld* W,const FString& Base){
  Clear();World=W;Ready=false;
  if(!Mode()||!W||!Data.Load(Base,TEXT("Ragdolls")))return;
  Ready=true;
 }
 bool IsReady() const{return Ready;}
 int32 Live() const{return Ones.Num();}
 const FOne* Find(uint64 Key) const{return Ones.FindByPredicate([Key](const FOne& O){return O.Key==Key;});}

 // Still: start without speed. False: no data for this model, no ground to
 // fall on, or no room.
 bool Take(uint64 Key,const FString& Path,TFunctionRef<FName(int32)> BoneName,const FRagTrail& Trail,bool Still=false){
  UWorld* W=World.Get();
  if(!Ready||!W||Trail.Shots.IsEmpty()||Ones.Num()>=MaxLive||Find(Key))return false;
  const FPhysModel* M=Data.Find(Path);
  if(!M)return false;
  const double Begin=FPlatformTime::Seconds();
  const TArray<FTransform>& Now=Trail.Shots.Last().At;
  FOne O;O.Key=Key;O.Model=M;
  TArray<int32> Of;Of.Init(INDEX_NONE,M->Solids.Num());
  for(int32 I=0;I<Trail.Bones.Num();++I){
   int32 S=M->Solids.Num()==1&&Trail.Bones.Num()==1?0:INDEX_NONE;
   if(S==INDEX_NONE){
    const FName Name=BoneName(Trail.Bones[I]);
    S=M->Solids.IndexOfByPredicate([Name](const FPhysSolid& X){return X.Bone==Name;});
   }
   O.Solid.Add(S);
   if(S!=INDEX_NONE)Of[S]=I;
  }
  int32 Count=0;bool Ground=false;
  double Lift=0.; // a corpse may lie partly in the ground, which would shoot it out
  for(int32 S=0;S<Of.Num();++S)if(Of[S]!=INDEX_NONE){
   ++Count;
   const FVector C=Now[Of[S]].TransformPosition(M->Solids[S].Com);
   FVector At,N;
   if(!Ground&&FDebris::Between(W,C,C-FVector(0,0,3000),At,N))Ground=true;
   for(const auto& Hull:M->Solids[S].Hulls)for(const FVector& X:Hull){
    const FVector P=Now[Of[S]].TransformPosition(X);
    if(FDebris::Between(W,P+FVector(0,0,25),P,At,N)&&N.Z>.5)Lift=FMath::Max(Lift,At.Z-P.Z);
   }
  }
  if(!Count||!Ground)return false;
  Prepare(W);
  O.Spawn=Data.Spawn(W,*M,[&](int32 S,FTransform& To){
   if(Of[S]==INDEX_NONE)return false;
   To=Now[Of[S]];To.AddToTranslation(FVector(0,0,Lift));return true;
  });
  if(!O.Spawn.Actor)return false;
  TArray<FVector> V,R;Trail.Speeds(V,R);
  if(Still){V.Init(FVector::ZeroVector,V.Num());R=V;}
  for(int32 S=0;S<Of.Num();++S){
   auto* C=O.Spawn.Bodies[S];
   O.Centre.Add(FVector::ZeroVector);
   if(!C)continue;
   C->SetVisibility(false);C->SetCastShadow(false);
   FDebris::Join(C);
   FBodyInstance& B=C->BodyInstance;
   B.bUseCCD=true;
   FPhysData::MassProperties(C,M->Solids[S]);
   if(auto H=B.GetPhysicsActorHandle())H->GetGameThreadAPI().SetGravityGroupIndex(GravityGroup);
   const int32 I=Of[S];
   const FVector Arm=Now[I].TransformVector(M->Solids[S].Com);
   C->SetPhysicsLinearVelocity((V[I]+FVector::CrossProduct(R[I],Arm)).GetClampedToMaxSize(2500.));
   C->SetPhysicsAngularVelocityInRadians(R[I].GetClampedToMaxSize(25.));
   O.Centre[S]=Now[I].TransformPosition(M->Solids[S].Com)+FVector(0,0,Lift);
   O.Top=FMath::Max(O.Top,O.Centre[S].Z);
  }
  // The joints of Source measure angles differently: a pose it allows may be
  // outside a limit here, and the joint would throw the limb back in.
  for(auto* J:O.Spawn.Joints)Widen(J->ConstraintInstance);
  Ones.Add(MoveTemp(O));
  ++Stats.Taken;Stats.TakeMs=FMath::Max(Stats.TakeMs,(FPlatformTime::Seconds()-Begin)*1000.);
  return true;
 }
 // World transforms of the bones of the trail; those without a body are left alone.
 bool Pose(uint64 Key,TArray<FTransform>& InOut) const{
  const FOne* O=Find(Key);
  if(!O||InOut.Num()!=O->Solid.Num())return false;
  for(int32 I=0;I<InOut.Num();++I)if(O->Solid[I]!=INDEX_NONE)InOut[I]=O->Spawn.Bodies[O->Solid[I]]->GetComponentTransform();
  return true;
 }
 void Drop(uint64 Key){
  const int32 I=Ones.IndexOfByPredicate([Key](const FOne& O){return O.Key==Key;});
  if(I!=INDEX_NONE)Remove(I);
 }
 void Keep(const TSet<uint64>& Owned){for(int32 I=Ones.Num()-1;I>=0;--I)if(!Owned.Contains(Ones[I].Key))Remove(I);}
 void Clear(){while(Ones.Num())Remove(Ones.Num()-1);}
 enum class EEnd:uint8 {Live,Rest,Lost};
 // Before the poses are read. Dt 0 = the game is paused.
 void Tick(float Dt){
  if(Ones.IsEmpty())return;
  if(Dt<=0.f){for(FOne& O:Ones)Hold(O);return;}
  for(FOne& O:Ones){Release(O);Guard(O);O.Age+=Dt;}
 }
 // After the pose was read: has it come to rest? Then its bodies are gone and the pose stays.
 EEnd Settle(uint64 Key){
  const int32 I=Ones.IndexOfByPredicate([Key](const FOne& O){return O.Key==Key;});
  if(I==INDEX_NONE)return EEnd::Rest;
  FOne& O=Ones[I];
  if(O.Held.Num())return EEnd::Live;
  double Low=O.Top;
  for(const FVector& C:O.Centre)if(!C.IsZero())Low=FMath::Min(Low,C.Z);
  if(Low<O.Top-5000.){++Stats.Lost;Remove(I);return EEnd::Lost;}
  if(O.Age-O.MarkAt<.3)return EEnd::Live;
  // IVP: asleep after 0.3 s within 1 cm.
  bool Still=O.Mark.Num()>0;
  TArray<FTransform> Now;
  for(int32 S=0;S<O.Spawn.Bodies.Num();++S){
   const auto* C=O.Spawn.Bodies[S];
   Now.Add(C?C->GetComponentTransform():FTransform::Identity);
   if(Still&&C&&(FVector::DistSquared(Now[S].TransformPosition(O.Model->Solids[S].Com),O.Mark[S].TransformPosition(O.Model->Solids[S].Com))>1.||
      Now[S].GetRotation().AngularDistance(O.Mark[S].GetRotation())>.05))Still=false;
  }
  O.Mark=MoveTemp(Now);O.MarkAt=O.Age;
  const bool Late=O.Age>8.;
  if(!Still&&!Late){
   // Chaos keeps a pile of linked bodies creeping where IVP would sleep.
   if(O.Age>2.)for(auto* C:O.Spawn.Bodies)if(C){
    const float More=float(O.Age-2.);
    C->SetLinearDamping(More);C->SetAngularDamping(1.5f+3.f*More);
   }
   return EEnd::Live;
  }
  ++(Still?Stats.Rested:Stats.Forced);Stats.RestAt=O.Age;
  Remove(I);
  return EEnd::Rest;
 }

private:
 static constexpr uint32 GravityGroup=1; // group 0 belongs to the world
 FPhysData Data;
 TWeakObjectPtr<UWorld> World;
 TWeakObjectPtr<UWorld> Prepared;
 TArray<FOne> Ones;
 bool Ready=false,Stepping=false;

 // Nothing else in the world changes: the other bodies keep their gravity.
 void Prepare(UWorld* W){
  Steps(true);
  if(Prepared==W)return;
  Prepared=W;
  FPhysData::Setup(W,false);
  if(FPhysScene* Scene=W->GetPhysicsScene()){
   auto* Solver=Scene->GetSolver();
   Solver->EnqueueCommandImmediate([Solver]{
    Solver->GetEvolution()->GetGravityForces().SetAcceleration(Chaos::FVec3(0,0,FPhysData::Gravity),GravityGroup);
   });
  }
 }
 // A fall covers 10 cm in one frame, more than a limb is thick.
 void Steps(bool Fine){
  if(Fine==Stepping)return;
  Stepping=Fine;
  UPhysicsSettings* S=UPhysicsSettings::Get();
  S->bSubstepping=Fine;S->MaxSubstepDeltaTime=1.f/120.f;S->MaxSubsteps=6;
 }
 void Remove(int32 I){
  if(AActor* A=Ones[I].Spawn.Actor;IsValid(A))A->Destroy();
  Ones.RemoveAt(I);
  if(Ones.IsEmpty())Steps(false);
 }
 static void Widen(FConstraintInstance& J){
  const float T=FMath::RadiansToDegrees(FMath::Abs(J.GetCurrentTwist()))+1.f;
  const float S1=FMath::RadiansToDegrees(FMath::Abs(J.GetCurrentSwing1()))+1.f;
  const float S2=FMath::RadiansToDegrees(FMath::Abs(J.GetCurrentSwing2()))+1.f;
  if(J.GetAngularTwistMotion()==ACM_Limited&&T>J.GetAngularTwistLimit())J.SetAngularTwistLimit(ACM_Limited,FMath::Min(T,179.f));
  if(J.GetAngularSwing1Motion()==ACM_Limited&&S1>J.GetAngularSwing1Limit())J.SetAngularSwing1Limit(ACM_Limited,FMath::Min(S1,179.f));
  if(J.GetAngularSwing2Motion()==ACM_Limited&&S2>J.GetAngularSwing2Limit())J.SetAngularSwing2Limit(ACM_Limited,FMath::Min(S2,179.f));
 }
 static void Hold(FOne& O){
  if(O.Held.Num())return;
  for(auto* C:O.Spawn.Bodies){
   FBodyState& H=O.Held.AddZeroed_GetRef();
   if(!C)continue;
   H.V=C->GetPhysicsLinearVelocity();H.W=C->GetPhysicsAngularVelocityInRadians();
   C->PutRigidBodyToSleep();
  }
 }
 static void Release(FOne& O){
  if(O.Held.IsEmpty())return;
  for(int32 I=0;I<O.Held.Num();++I)if(auto* C=O.Spawn.Bodies[I]){
   C->WakeRigidBody();
   C->SetPhysicsLinearVelocity(O.Held[I].V);C->SetPhysicsAngularVelocityInRadians(O.Held[I].W);
  }
  O.Held.Reset();
 }
 // The scene is a shell of triangles: a limb whose centre gets behind one would
 // pull the rest out of the world.
 void Guard(FOne& O){
  UWorld* W=World.Get();
  if(!W)return;
  for(int32 S=0;S<O.Spawn.Bodies.Num();++S)if(auto* C=O.Spawn.Bodies[S]){
   const FVector Com=C->GetComponentTransform().TransformPosition(O.Model->Solids[S].Com);
   FVector At,N;
   if(FVector::DistSquared(Com,O.Centre[S])>.01&&FDebris::Between(W,O.Centre[S],Com,At,N)){
    const FVector Back=At+N*3.;
    FVector V=C->GetPhysicsLinearVelocity();
    V-=N*FMath::Min(0.,FVector::DotProduct(V,N));
    C->SetWorldLocation(C->GetComponentLocation()+Back-Com,false,nullptr,ETeleportType::TeleportPhysics);
    C->SetPhysicsLinearVelocity(V);
    O.Centre[S]=Back;++Stats.Caught;
   }else O.Centre[S]=Com;
  }
 }
};

}
