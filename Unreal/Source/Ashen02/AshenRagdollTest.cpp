// Proof for AshenRagdoll.h without Source and without the game: bodies as they
// were when Source let go of them, over a cut-out of the real ground. On request:
//   UnrealEditor Ashen02.uproject -game -nullrhi -ExecCmds="rb.RagTest <Private> <file.rgt> <out>"
#include "AshenRagdoll.h"
#include "Engine/Engine.h"
#include "HAL/IConsoleManager.h"

#if !UE_BUILD_SHIPPING
namespace AshenRagTest {
using namespace Ashen;

FString Report;
void Line(const FString& S){Report+=S+TEXT("\n");UE_LOG(LogTemp,Display,TEXT("RagTest %s"),*S);}

struct FCase {
 FString Name,Path;bool Still=false;TArray<FVector> Ground;TArray<FName> Bones;FRagTrail Trail;
};
template<class T> T Get(FArchive& Ar){T V{};Ar.Serialize(&V,sizeof V);return V;}
FString Str(FArchive& Ar){
 const uint16 N=Get<uint16>(Ar);TArray<ANSICHAR> Raw;Raw.SetNumUninitialized(N);Ar.Serialize(Raw.GetData(),N);
 return FString(FUTF8ToTCHAR(Raw.GetData(),N));
}
FVector Vec(FArchive& Ar){const float X=Get<float>(Ar),Y=Get<float>(Ar),Z=Get<float>(Ar);return FVector(X,Y,Z);}
bool Read(const FString& File,TArray<FCase>& Out){
 TArray<uint8> Bytes;if(!FFileHelper::LoadFileToArray(Bytes,*File))return false;
 FMemoryReader Ar(Bytes);
 if(Get<uint32>(Ar)!=0x31544752u)return false; // RGT1
 for(uint32 N=Get<uint32>(Ar);N&&!Ar.IsError();--N){
  FCase& C=Out.AddDefaulted_GetRef();C.Name=Str(Ar);C.Still=Get<uint8>(Ar)!=0;C.Path=Str(Ar);
  for(uint32 T=Get<uint32>(Ar)*3;T;--T)C.Ground.Add(Vec(Ar));
  TArray<int32> Index;
  for(uint32 B=Get<uint32>(Ar);B;--B){Index.Add(C.Bones.Num());C.Bones.Add(FName(*Str(Ar)));}
  for(uint32 S=Get<uint32>(Ar);S;--S){
   const uint32 Ms=Get<uint32>(Ar);TArray<FTransform> At;
   for(int32 B=0;B<C.Bones.Num();++B){
    const FVector P=Vec(Ar);const float X=Get<float>(Ar),Y=Get<float>(Ar),Z=Get<float>(Ar),W=Get<float>(Ar);
    At.Add(FTransform(FQuat(X,Y,Z,W).GetNormalized(),P));
   }
   C.Trail.Add(Ms,Index,MoveTemp(At));
  }
 }
 return !Ar.IsError();
}

struct FTestWorld {
 UWorld* W=nullptr;
 FTestWorld(const TArray<FVector>& Ground){
  W=UWorld::CreateWorld(EWorldType::Game,false,TEXT("AshenRagTest"));
  GEngine->CreateNewWorldContext(EWorldType::Game).SetCurrentWorld(W);
  W->InitializeActorsForPlay(FURL());W->BeginPlay();
  AActor* A=W->SpawnActor<AActor>();
  auto* C=NewObject<UProceduralMeshComponent>(A);A->SetRootComponent(C);
  C->bUseComplexAsSimpleCollision=true;
  C->SetCollisionObjectType(ECC_GameTraceChannel17);C->SetCollisionResponseToAllChannels(ECR_Ignore);
  C->SetCollisionResponseToChannel(ECC_GameTraceChannel15,ECR_Block);
  C->SetCollisionEnabled(ECollisionEnabled::QueryAndPhysics);
  TArray<int32> Index;for(int32 I=0;I<Ground.Num();++I)Index.Add(I);
  C->CreateMeshSection(0,Ground,Index,{},{},TArray<FColor>(),{},true);
  C->RegisterComponent();
 }
 ~FTestWorld(){GEngine->DestroyWorldContext(W);W->DestroyWorld(false);}
 void Tick(float Dt){W->Tick(LEVELTICK_All,Dt);++GFrameCounter;}
};

// Height of a point over the surface: negative = under it.
double Over(const UWorld* W,const FVector& P){
 FVector At,N;
 return FDebris::Between(W,P+FVector(0,0,60),P-FVector(0,0,1000),At,N)?P.Z-At.Z:1000.;
}
// Lowest hull point of every body over the ground.
double Lowest(const UWorld* W,const FRagdolls::FOne& O,TArray<double>* Each=nullptr){
 double Low=1000.;
 for(int32 S=0;S<O.Spawn.Bodies.Num();++S)if(const auto* C=O.Spawn.Bodies[S]){
  const FTransform T=C->GetComponentTransform();double Mine=1000.;
  for(const auto& H:O.Model->Solids[S].Hulls)for(const FVector& V:H)Mine=FMath::Min(Mine,Over(W,T.TransformPosition(V)));
  if(Each)Each->Add(Mine);
  Low=FMath::Min(Low,Mine);
 }
 return Low;
}

double Shift(const TArray<FTransform>& A,const TArray<FTransform>& B){
 FVector D=FVector::ZeroVector;for(int32 I=0;I<A.Num();++I)D+=(B[I].GetLocation()-A[I].GetLocation())/A.Num();
 return D.Size2D();
}
void Fall(const FString& Base,const FCase& C,float Frame,const FString& Out,bool Csv,bool Pause=false){
 FTestWorld T(C.Ground);FRagdolls D;D.Load(T.W,Base);
 T.Tick(Frame);
 auto Name=[&C](int32 B){return C.Bones[B];};
 if(!D.Take(1,C.Path,Name,C.Trail,C.Still)){Line(FString::Printf(TEXT("ZLE: %s nieprzejete"),*C.Name));return;}
 const double TakeMs=D.Stats.TakeMs;
 TArray<FTransform> At=C.Trail.Shots.Last().At;
 const double Start=Lowest(T.W,*D.Find(1));
 double Deep=0.,Time=0.,DeepTime=0.;double Final=0.;TArray<double> Each;FString Track;
 TArray<FVector> Before;double Jerk=0.;
 auto End=FRagdolls::EEnd::Live;
 while(End==FRagdolls::EEnd::Live&&Time<12.){
  if(Pause&&Time>.25){ // one second in the menu
   Pause=false;D.Tick(0.f);T.Tick(Frame);D.Pose(1,At);const TArray<FTransform> Was=At;
   for(int32 I=0;I<60;++I){D.Tick(0.f);T.Tick(1.f/60);}
   D.Pose(1,At);double Off=0.;for(int32 B=0;B<At.Num();++B)Off=FMath::Max(Off,FVector::Dist(Was[B].GetLocation(),At[B].GetLocation()));
   Line(FString::Printf(TEXT("%s pauza 1 s: najwieksze przesuniecie kosci %.2f cm"),*C.Name,Off));
  }
  T.Tick(Frame);Time+=Frame;
  D.Tick(Frame);D.Pose(1,At);
  Each.Reset();Final=Lowest(T.W,*D.Find(1),&Each);
  Deep=FMath::Min(Deep,Final);if(Final<-3.)DeepTime+=Frame;
  if(Csv)for(int32 B=0;B<At.Num();++B){
   const FVector P=At[B].GetLocation()/2.54;
   Track+=FString::Printf(TEXT("%.4f,0,rg01,1,1,%d,0,%.3f,%.3f,%.3f,0,0,0,0,0,0,0\n"),Time,B,P.X+1408.,320.-P.Y,P.Z-416.);
  }
  Before=D.Find(1)->Centre;
  End=D.Settle(1);
 }
 FString Heights;double High=0.;for(double H:Each){Heights+=FString::Printf(TEXT(" %.0f"),H);High=FMath::Max(High,H);}
 Line(FString::Printf(TEXT("%s klatka=%.4f start=%+.1f cm koniec=%+.1f cm najglebiej=%.1f cm (%.2f s ponizej -3) spoczynek=%.2f s %s zlapane=%u przejecie=%.1f ms"),
  *C.Name,Frame,Start,Final,Deep,DeepTime,Time,
  End==FRagdolls::EEnd::Lost?TEXT("ZGUBIONE"):D.Stats.Forced?TEXT("wymuszony"):TEXT("sam"),D.Stats.Caught,TakeMs));
 Line(FString::Printf(TEXT("   przesuniecie w poziomie %.0f cm, dol kazdej bryly nad podlozem cm:%s"),Shift(C.Trail.Shots.Last().At,At),*Heights));
 if(Csv)FFileHelper::SaveStringToFile(TEXT("t,q,kind,id,serial,bone,model,x,y,z,pitch,yaw,roll,vx,vy,vz,speed\n")+Track,
  *(Out/C.Name+TEXT(".csv")));
}

void Cost(const FString& Base,const FCase& C){
 FTestWorld T(C.Ground);FRagdolls D;D.Load(T.W,Base);
 for(int32 I=0;I<30;++I)T.Tick(1.f/90);
 auto Run=[&](int32 N){double Sum=0.,Most=0.;for(int32 I=0;I<N;++I){
   const double B=FPlatformTime::Seconds();T.Tick(1.f/90);D.Tick(1.f/90);
   TArray<FTransform> At=C.Trail.Shots.Last().At;for(uint64 K=1;K<=8;++K)D.Pose(K,At);
   const double Ms=(FPlatformTime::Seconds()-B)*1000.;Sum+=Ms;Most=FMath::Max(Most,Ms);}
  return FVector2D(Sum/N,Most);};
 const FVector2D Empty=Run(60);
 auto Name=[&C](int32 B){return C.Bones[B];};
 for(uint64 K=1;K<=8;++K)D.Take(K,C.Path,Name,C.Trail);
 const FVector2D Full=Run(90);
 Line(FString::Printf(TEXT("koszt klatki 1/90 s: pusty swiat %.3f ms, %d cial %.3f ms (najwiecej %.3f), przejecie jednego do %.1f ms"),
  Empty.X,D.Live(),Full.X,Full.Y,D.Stats.TakeMs));
}

void Run(const TArray<FString>& Args){
 if(Args.Num()<3)return;
 TArray<FCase> Cases;Report.Reset();
 if(!Read(Args[1],Cases))Line(TEXT("ZLE: brak pliku proby"));
 for(const FCase& C:Cases)for(float F:{1.f/90,1.f/60,1.f/30})Fall(Args[0],C,F,Args[2],F<.012f);
 if(Cases.Num()>1)Fall(Args[0],Cases[1],1.f/60,Args[2],false,true);
 if(Cases.Num())Cost(Args[0],Cases[0]);
 FFileHelper::SaveStringToFile(Report,*(Args[2]/TEXT("rag-test.txt")),FFileHelper::EEncodingOptions::ForceUTF8WithoutBOM);
 FPlatformMisc::RequestExit(false);
}
FAutoConsoleCommand Command(TEXT("rb.RagTest"),TEXT("Ashen: proof of AshenRagdoll.h, <Private> <file.rgt> <out>"),
 FConsoleCommandWithArgsDelegate::CreateStatic(&Run));
}
#endif
