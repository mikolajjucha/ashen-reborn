// Proof for AshenPhysicsData.h without Source and without the game: a private
// world, ticked by hand. Only on request:
//   UnrealEditor Ashen02.uproject -game -nullrhi -ExecCmds="rb.PhysTest <Private> <out>"
#include "AshenPhysicsData.h"
#include "AshenMaps.h"
#include "Chaos/ChaosEngineInterface.h"
#include "Components/BoxComponent.h"
#include "Engine/Engine.h"
#include "HAL/IConsoleManager.h"
#include "PhysicsEngine/BodySetup.h"

#if !UE_BUILD_SHIPPING
namespace AshenPhysTest {
using namespace Ashen;

FString Report;
int32 Failures=0;
void Line(const FString& S){Report+=S+TEXT("\n");UE_LOG(LogTemp,Display,TEXT("PhysTest: %s"),*S);}
void Check(const TCHAR* What,double Got,double Want,double Tolerance){
 const bool Ok=FMath::Abs(Got-Want)<=Tolerance;
 if(!Ok)++Failures;
 Line(FString::Printf(TEXT("  %s %s: %.4f (wzorzec %.4f ± %.4f)"),Ok?TEXT("OK  "):TEXT("ŹLE "),What,Got,Want,Tolerance));
}

struct FTestWorld {
 UWorld* W=nullptr;
 FTestWorld(){
  W=UWorld::CreateWorld(EWorldType::Game,false,TEXT("AshenPhysTest"));
  GEngine->CreateNewWorldContext(EWorldType::Game).SetCurrentWorld(W);
  W->InitializeActorsForPlay(FURL());W->BeginPlay();
  FPhysData::Setup(W);
 }
 ~FTestWorld(){GEngine->DestroyWorldContext(W);W->DestroyWorld(false);}
 void Tick(float Dt){W->Tick(LEVELTICK_All,Dt);++GFrameCounter;}
 void Floor(const FPhysData& Data){
  AActor* A=W->SpawnActor<AActor>();
  auto* B=NewObject<UBoxComponent>(A);A->SetRootComponent(B);
  B->SetBoxExtent(FVector(20000,20000,100));B->SetWorldLocation(FVector(0,0,-100));
  B->SetCollisionProfileName(TEXT("BlockAll"));
  B->BodyInstance.SetPhysMaterialOverride(Data.Material(TEXT("default")));
  B->RegisterComponent();
 }
};

FBox Bounds(const FPhysModel& M,const FTransform& At){
 FBox B(ForceInit);
 for(const FPhysSolid& S:M.Solids){const FTransform T=S.Bind*At;for(const auto& H:S.Hulls)for(const FVector& P:H)B+=T.TransformPosition(P);}
 return B;
}
double Lowest(const FPhysSpawn& P,const FPhysModel& M){
 double Z=TNumericLimits<double>::Max();
 for(int32 I=0;I<P.Bodies.Num();++I){
  const FTransform T=P.Bodies[I]->GetComponentTransform();
  for(const auto& H:M.Solids[I].Hulls)for(const FVector& V:H)Z=FMath::Min(Z,T.TransformPosition(V).Z);
 }
 return Z;
}
double Separation(const FPhysSpawn& P,const FPhysModel& M){
 double Most=0;
 for(const FPhysJoint& J:M.Joints){
  const FVector Local=M.Solids[J.Parent].Bind.InverseTransformPosition(M.Solids[J.Child].Bind.GetLocation());
  Most=FMath::Max(Most,FVector::Dist(P.Bodies[J.Parent]->GetComponentTransform().TransformPosition(Local),P.Bodies[J.Child]->GetComponentLocation()));
 }
 return Most;
}
// Joint angles about the child bone axes, as the limits are written: worst excess.
double OverLimit(const FPhysSpawn& P,const FPhysModel& M){
 double Most=0;
 for(int32 I=0;I<P.Joints.Num();++I){
  const FConstraintInstance& C=P.Joints[I]->ConstraintInstance;
  const FPhysJoint& J=M.Joints[I];const FVector Half=(J.Max-J.Min)*0.5;
  const double Twist=FMath::Abs(FMath::RadiansToDegrees(C.GetCurrentTwist()));
  const double S1=FMath::Abs(FMath::RadiansToDegrees(C.GetCurrentSwing1()));
  const double S2=FMath::Abs(FMath::RadiansToDegrees(C.GetCurrentSwing2()));
  Most=FMath::Max3(Most,Twist-Half.X,FMath::Max(S1-Half.Z,S2-Half.Y));
 }
 return Most;
}

void Static(const FPhysData& Data,const FString& Name,double Mass,int32 Parts,const FVector* Size,const double* ComZ,const FVector* J){
 const FPhysModel* M=Data.Find(Name);
 Line(Name);
 if(!M){++Failures;Line(TEXT("  ŹLE brak modelu"));return;}
 FTestWorld T;
 const double T0=FPlatformTime::Seconds();
 const FPhysSpawn P=Data.Spawn(T.W,*M,FTransform(FVector(0,0,500)));
 const double Ms=(FPlatformTime::Seconds()-T0)*1000;
 T.Tick(FPhysData::Step);
 double Total=0;int32 Elements=0;
 for(auto* C:P.Bodies){Total+=C->BodyInstance.GetBodyMass();Elements+=C->ProcMeshBodySetup->AggGeom.ConvexElems.Num();}
 Check(TEXT("masa kg (Chaos)"),Total,Mass,0.01);
 Check(TEXT("liczba otoczek"),Elements,Parts,0);
 Line(FString::Printf(TEXT("  ciała %d, więzy %d, utworzenie %.1f ms"),P.Bodies.Num(),P.Joints.Num(),Ms));
 const FBox B=Bounds(*M,FTransform::Identity);
 if(Size)for(int32 I=0;I<3;++I)Check(TEXT("wymiar cm"),B.GetSize()[I],(*Size)[I],0.1);
 if(ComZ){
  const FVector Local=P.Bodies[0]->GetComponentTransform().InverseTransformPosition(P.Bodies[0]->BodyInstance.GetCOMPosition());
  Check(TEXT("środek masy Z cm"),Local.Z,*ComZ,0.1);
 }
 const FVector I=P.Bodies[0]->BodyInstance.GetBodyInertiaTensor()/1e4;
 Line(FString::Printf(TEXT("  bezwładność pierwszej bryły kg·m²: %.4f %.4f %.4f"),I.X,I.Y,I.Z));
 if(J)for(int32 A=0;A<3;++A)Check(TEXT("bezwładność kg·m²"),I[A],(*J)[A],0.01*(*J)[A]);
 if(!M->Joints.IsEmpty()){
  double Worst=0;for(int32 K=0;K<P.Bodies.Num();++K)Worst=FMath::Max(Worst,FMath::Abs(P.Bodies[K]->BodyInstance.GetBodyMass()-M->Solids[K].Mass));
  Check(TEXT("największy błąd masy ciała kg"),Worst,0,0.01);
  Check(TEXT("liczba więzów"),P.Joints.Num(),14,0);
 }
}

// Lowest point 254 cm over the floor; free fall time, then three seconds of rest.
void Drop(const FPhysData& Data,const FString& Name,float Frame,bool Rest){
 const FPhysModel* M=Data.Find(Name);
 if(!M){++Failures;return;}
 FTestWorld T;T.Floor(Data);
 const double Low=Bounds(*M,FTransform::Identity).Min.Z;
 const FPhysSpawn P=Data.Spawn(T.W,*M,FTransform(FVector(0,0,254-Low)));
 double Time=0,Before=Lowest(P,*M),Hit=-1,Speed=0,Deep=0,Sep=0,Rise=0,Last=0;int32 Under=0;
 const double Start=Before;
 const int32 Frames=FMath::CeilToInt((Rest?4.0:1.0)/Frame);
 for(int32 F=0;F<Frames;++F){
  const double V=-P.Bodies[0]->GetPhysicsLinearVelocity().Z;
  T.Tick(Frame);Time+=Frame;
  const double Now=Lowest(P,*M);
  if(Hit<0){
   if(Now<=0.5){Hit=Before>Now?Time-Frame+Frame*FMath::Clamp((Before-0.)/(Before-Now),0.,1.):Time;Speed=FMath::Max(V,-P.Bodies[0]->GetPhysicsLinearVelocity().Z);}
  }else{Deep=FMath::Max(Deep,-Now);Rise=FMath::Max(Rise,Now);if(Now<-2)++Under;Last=-Now;}
  Sep=FMath::Max(Sep,Separation(P,*M));
  Before=Now;
 }
 Line(FString::Printf(TEXT("spadek %s, klatka %.4f s, najniższy punkt na starcie %.1f cm"),*Name,Frame,Start));
 Check(TEXT("czas do podłogi s"),Hit,0.577,0.03);
 Check(TEXT("prędkość uderzenia cm/s"),Speed,879.9,44.);
 if(!Rest)return;
 Line(FString::Printf(TEXT("  zagłębienie: najwięcej %.2f cm, klatek głębiej niż 2 cm: %d, na końcu %.2f cm"),Deep,Under,Last));
 Check(TEXT("zagłębienie na końcu cm (próg §8.2: 2)"),Last,0,2.);
 int32 Awake=0;double Fast=0,Mass=0;
 for(auto* C:P.Bodies){Awake+=C->BodyInstance.IsInstanceAwake()?1:0;Fast=FMath::Max(Fast,C->GetPhysicsLinearVelocity().Size());Mass+=C->BodyInstance.GetBodyMass();}
 Line(FString::Printf(TEXT("  po %.1f s: obudzonych ciał %d/%d, najszybsze %.2f cm/s, masa %.4f kg, uniesienie po uderzeniu do %.2f cm"),
   Time,Awake,P.Bodies.Num(),Fast,Mass,Rise));
 for(int32 I=0;I<P.Joints.Num();++I){
  const FConstraintInstance& C=P.Joints[I]->ConstraintInstance;const FPhysJoint& J=M->Joints[I];const FVector H=(J.Max-J.Min)*0.5;
  const double A=FMath::RadiansToDegrees(C.GetCurrentTwist()),B=FMath::RadiansToDegrees(C.GetCurrentSwing2()),S=FMath::RadiansToDegrees(C.GetCurrentSwing1());
  if(FMath::Abs(A)-H.X>3||FMath::Abs(B)-H.Y>3||FMath::Abs(S)-H.Z>3)
   Line(FString::Printf(TEXT("    %s→%s X %.1f/%.1f Y %.1f/%.1f Z %.1f/%.1f (kąt/pół zakresu)"),
     *M->Solids[J.Parent].Bone.ToString(),*M->Solids[J.Child].Bone.ToString(),A,H.X,B,H.Y,S,H.Z));
 }
 if(!M->Joints.IsEmpty())Line(FString::Printf(TEXT("  więzy: rozejście najwyżej %.2f cm; przekroczenie kątów na końcu %.1f°"),Sep,OverLimit(P,*M)));
}

void Materials(const FPhysData& Data,const FString& Base){
 // The table itself is the reference: every pair as Chaos would combine it.
 TArray<uint8> Bytes;FFileHelper::LoadFileToArray(Bytes,*(Base/TEXT("Physics/materials.bin")));
 struct FRow{FName Name;float F,E;};TArray<FRow> Rows;
 int32 At=20;
 while(At+2<=Bytes.Num()){
  uint16 N;FMemory::Memcpy(&N,&Bytes[At],2);At+=2;
  FRow R;R.Name=FName(*FString(FUTF8ToTCHAR(reinterpret_cast<const ANSICHAR*>(&Bytes[At]),N)));At+=N;
  FMemory::Memcpy(&R.F,&Bytes[At],4);FMemory::Memcpy(&R.E,&Bytes[At+4],4);At+=24;
  Rows.Add(R);
 }
 double WorstF=0,WorstE=0;
 for(const FRow& A:Rows)for(const FRow& B:Rows){
  const UPhysicalMaterial* M=Data.Material(A.Name),*N=Data.Material(B.Name);
  using C=Chaos::FChaosPhysicsMaterial;
  auto Mode=[](const UPhysicalMaterial* P,bool Restitution){return static_cast<C::ECombineMode>(int32(Restitution?P->RestitutionCombineMode.GetValue():P->FrictionCombineMode.GetValue()));};
  const double F=C::CombineHelper(M->Friction,N->Friction,C::ChooseCombineMode(Mode(M,false),Mode(N,false)));
  const double E=C::CombineHelper(M->Restitution,N->Restitution,C::ChooseCombineMode(Mode(M,true),Mode(N,true)));
  WorstF=FMath::Max(WorstF,FMath::Abs(F-double(A.F)*B.F));
  WorstE=FMath::Max(WorstE,FMath::Abs(FMath::Min(1.,E)-FMath::Min(1.,double(A.E)*B.E)));
 }
 Line(FString::Printf(TEXT("materiały: %d, par %d"),Data.SurfaceCount(),Rows.Num()*Rows.Num()));
 Check(TEXT("liczba powierzchni"),Data.SurfaceCount(),94,0);
 Check(TEXT("największy błąd tarcia pary"),WorstF,0,1e-4);
 Check(TEXT("największy błąd sprężystości pary (po obcięciu)"),WorstE,0,1e-4);
 Check(TEXT("nieznana nazwa = default"),Data.Material(TEXT("wood_barrel"))==Data.Material(TEXT("default")),1,0);
}

// A 1 m cube dropped flat from 100 cm: rebound speed over impact speed.
double Bounce(const FPhysData& Data,const TCHAR* Surface){
 FTestWorld T;T.Floor(Data);
 FPhysSolid S;S.Surface=Surface;S.Mass=10;S.Inertia=FVector(10.*100*100/6);
 TArray<FVector>& H=S.Hulls.AddDefaulted_GetRef();
 for(int32 I=0;I<8;++I)H.Add(FVector(I&1?50:-50,I&2?50:-50,I&4?50:-50));
 AActor* A=T.W->SpawnActor<AActor>();
 auto* C=Data.Body(A,S,FTransform(FVector(0,0,150)));
 double In=0,Out=0;
 for(int32 F=0;F<120;++F){
  T.Tick(FPhysData::Step);
  const double V=C->GetPhysicsLinearVelocity().Z;
  if(Out<=0){if(V<0)In=FMath::Max(In,-V);else if(In>0)Out=V;}
  else Out=FMath::Max(Out,V);
 }
 return In>0?Out/In:-1;
}

// F5: break{} counts and fade times of barrel and crate, then the tick cost
// of 40 loose part bodies resting on the floor.
void Breaks(const FPhysData& Data){
 Line(TEXT("== rozpad (F5): części z break{}"));
 for(const TCHAR* Name:{TEXT("models/props/furnitures/humans/barrel01.mdl"),TEXT("models/props/tools/humans/crates/crated_new.mdl")}){
  const FPhysModel* M=Data.Find(Name);
  if(!M){++Failures;Line(FString::Printf(TEXT("  ŹLE brak modelu %s"),Name));continue;}
  FString Fades;
  for(const FPhysBreak& B:M->Breaks)Fades+=FString::Printf(TEXT("%s%.1f"),Fades.IsEmpty()?TEXT(""):TEXT("/"),B.Fade);
  Line(FString::Printf(TEXT("  %s: części=%d fadetime=%s"),Name,M->Breaks.Num(),*Fades));
  Check(TEXT("liczba części break{}"),M->Breaks.Num(),6,0);
 }
 const FPhysModel* Part=Data.Find(TEXT("models/props/furnitures/humans/barrel01_cha2.mdl"));
 if(!Part){++Failures;Line(TEXT("  ŹLE brak modelu części barrel01_cha2"));}
 else{
  FTestWorld T;T.Floor(Data);
  TArray<UProceduralMeshComponent*> Bodies;
  for(int32 I=0;I<40;++I)
   for(auto* C:Data.Spawn(T.W,*Part,FTransform(FVector((I%8)*160.,(I/8)*160.,120.))).Bodies)Bodies.Add(C);
  double TickMs=0;
  for(int32 F=0;F<120;++F){const double T0=FPlatformTime::Seconds();T.Tick(FPhysData::Step);TickMs+=(FPlatformTime::Seconds()-T0)*1000;}
  int32 Awake=0;double Low=1e9;
  for(int32 I=0;I<Bodies.Num();++I){
   auto* C=Bodies[I];Awake+=C->BodyInstance.IsInstanceAwake()?1:0;
   const FTransform Xf=C->GetComponentTransform();
   const FPhysSolid& S=Part->Solids[FMath::Min(I,Part->Solids.Num()-1)];
   for(const auto& Hull:S.Hulls)for(const FVector& V:Hull)Low=FMath::Min(Low,Xf.TransformPosition(V).Z);
  }
  Line(FString::Printf(TEXT("  40 ciał części: tick %.3f ms/klatkę (120 klatek), obudzonych %d/%d, najniższy punkt otoczki %.2f cm"),
    TickMs/120,Awake,Bodies.Num(),Low));
 }
}

void Run(const TArray<FString>& Args){
 if(Args.Num()<2){UE_LOG(LogTemp,Error,TEXT("rb.PhysTest <Private> <out>"));return;}
 const FString Base=Args[0],Out=Args[1];
 Report.Reset();Failures=0;
 FPhysData Data;

 Line(TEXT("== wczytanie wszystkich map"));
 SIZE_T Most=0;FString Largest;double LargestMs=0,All=0;
 for(int32 I=0;I<MapCount;++I){
  const double T0=FPlatformTime::Seconds();
  const bool Ok=Data.Load(Base,MapName(I));
  const double Ms=(FPlatformTime::Seconds()-T0)*1000;
  if(!Ok){++Failures;Line(FString::Printf(TEXT("  ŹLE %s"),MapName(I)));continue;}
  All+=Ms;
  if(Data.Bytes()>Most){Most=Data.Bytes();Largest=MapName(I);LargestMs=Ms;}
 }
 Line(FString::Printf(TEXT("  32 mapy %.1f ms; największa %s: %.1f ms, %.2f MiB w pamięci"),All,*Largest,LargestMs,Most/1048576.));
 {
  Data.Load(Base,*Largest);
  FTestWorld T;int32 Bodies=0,Models=0;
  const double T0=FPlatformTime::Seconds();
  for(const auto& P:Data.All()){Bodies+=Data.Spawn(T.W,P.Value,FTransform(FVector(Models*3000.,0,0))).Bodies.Num();++Models;}
  Line(FString::Printf(TEXT("  bryły Chaos dla wszystkich %d modeli %s naraz: %d ciał w %.0f ms (%.2f ms/ciało)"),
    Models,*Largest,Bodies,(FPlatformTime::Seconds()-T0)*1000,(FPlatformTime::Seconds()-T0)*1000/FMath::Max(1,Bodies)));
 }

 if(!Data.Load(Base,TEXT("Proba"))){++Failures;Line(TEXT("ŹLE brak Proba.bin"));}
 const FString Barrel=TEXT("models/props/furnitures/humans/wood_barrel_01.mdl");
 const FString Crate=TEXT("models/props/furnitures/humans/chests/crate01.mdl");
 const FString Guard=TEXT("models/npc/guard/npc_guard.mdl");
 Line(TEXT("== materiały"));Materials(Data,Base);
 for(const TCHAR* S:{TEXT("default"),TEXT("metal_bouncy"),TEXT("quicksand")})
  Line(FString::Printf(TEXT("  odbicie sześcianu %s o default: %.3f (iloczyn po obcięciu %s)"),S,Bounce(Data,S),
    FCString::Strcmp(S,TEXT("default"))==0?TEXT("0.0625"):FCString::Strcmp(S,TEXT("quicksand"))==0?TEXT("0.50"):TEXT("1.00")));
 Line(TEXT("== bryły (fizyka-1 §12.1)"));
 const FVector BarrelSize(93.018,93.018,121.920),BarrelJ(9.8393,9.8393,5.1223),CrateSize(116.688,207.379,89.089);
 const double BarrelCom=60.962;
 Static(Data,Barrel,80,1,&BarrelSize,&BarrelCom,&BarrelJ);
 Static(Data,Crate,100,3,&CrateSize,nullptr,nullptr);
 double GuardMass=0;if(const FPhysModel* M=Data.Find(Guard))for(const auto& S:M->Solids)GuardMass+=S.Mass;
 Static(Data,Guard,GuardMass,15,nullptr,nullptr,nullptr);
 Line(FString::Printf(TEXT("  suma mas brył strażnika %.4f kg; totalmass w pliku %.1f kg"),GuardMass,Data.Find(Guard)?Data.Find(Guard)->TotalMass:0.f));

 Line(TEXT("== spadek z 254 cm, krok 0,015 s"));
 for(const FString& Name:{Barrel,Crate,Guard})Drop(Data,Name,FPhysData::Step,true);

 Line(TEXT("== spadek przy 60 kl./s ze stałym krokiem fizyki (FixedStep)"));
 UPhysicsSettings* S=UPhysicsSettings::Get();
 const bool WasAsync=S->bTickPhysicsAsync;const float WasStep=S->AsyncFixedTimeStepSize;
 FPhysData::FixedStep();
 Drop(Data,Barrel,1.f/60,false);
 S->bTickPhysicsAsync=WasAsync;S->AsyncFixedTimeStepSize=WasStep;

 if(Data.Load(Base,TEXT("L00")))Breaks(Data);else{++Failures;Line(TEXT("ŹLE brak L00.bin"));}

 Line(FString::Printf(TEXT("== niezaliczone: %d"),Failures));
 FFileHelper::SaveStringToFile(Report,*(Out/TEXT("phys-test.txt")),FFileHelper::EEncodingOptions::ForceUTF8WithoutBOM);
 FPlatformMisc::RequestExit(false);
}

FAutoConsoleCommand Command(TEXT("rb.PhysTest"),TEXT("Ashen: proof of AshenPhysicsData.h, <Private> <out>"),
 FConsoleCommandWithArgsDelegate::CreateStatic(&Run));
}
#endif
