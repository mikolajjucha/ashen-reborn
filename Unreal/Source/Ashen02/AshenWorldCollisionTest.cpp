// Proof for AshenWorldCollision.h without Source and without the game: a private
// world. Only on request (queries from Tools/world_collision_ue.py):
//   UnrealEditor Ashen02.uproject -game -nullrhi -ExecCmds="rb.WorldTest <Private> <queries> <out>"
#include "AshenWorldCollision.h"
#include "Engine/Engine.h"
#include "HAL/IConsoleManager.h"

#if !UE_BUILD_SHIPPING
namespace AshenWorldTest {
using namespace Ashen;

struct FTestWorld {
 UWorld* W=nullptr;
 FTestWorld(){
  W=UWorld::CreateWorld(EWorldType::Game,false,TEXT("AshenWorldTest"));
  GEngine->CreateNewWorldContext(EWorldType::Game).SetCurrentWorld(W);
  W->InitializeActorsForPlay(FURL());W->BeginPlay();
 }
 ~FTestWorld(){GEngine->DestroyWorldContext(W);W->DestroyWorld(false);}
 void Tick(){W->Tick(LEVELTICK_All,0.015f);++GFrameCounter;}
};

// Feet gap over the ground as the CPU check measures it: from z+2 (or +0.01) down to z-96.
bool Gap(const FWorldCollision& C,const UWorld* W,const FVector& P,bool Duck,double& Out,FHitResult& H){
 for(const double Up:{2.,0.01}){
  if(!C.SweepPlayer(W,P+FVector(0,0,Up),P-FVector(0,0,96.),Duck,H))return false;
  if(!H.bStartPenetrating){Out=H.Time*(96.+Up)-Up;return true;}
 }
 return false;
}
// One step of 40 units along +X the way Source does it: up 18, forward, down.
double Step(const FWorldCollision& C,const UWorld* W,const FVector& From){
 FHitResult H;
 FVector P=From+FVector(0,0,18.);
 const FVector To=P+FVector(40,0,0);
 if(C.SweepPlayer(W,P,To,false,H))return -1.;
 if(!C.SweepPlayer(W,To,To-FVector(0,0,36.),false,H)||H.bStartPenetrating)return -2.;
 return To.Z-H.Time*36.;
}

void Run(const TArray<FString>& Args,UWorld*){
 if(Args.Num()<3){UE_LOG(LogTemp,Warning,TEXT("rb.WorldTest <Private> <queries> <out>"));return;}
 FString Report,Text;
 auto Line=[&](const FString& S){Report+=S+TEXT("\n");UE_LOG(LogTemp,Display,TEXT("WorldTest: %s"),*S);};
 FTestWorld T;FWorldCollision C;
 TArray<FString> Rows;
 FFileHelper::LoadFileToString(Text,*Args[1]);
 Text.ParseIntoArrayLines(Rows);
 FString Map;
 int32 Total=0,Within=0,Both=0,Miss=0;double Worst=0.,SweepUs=0.;int32 Sweeps=0;
 TArray<double> Errors;TArray<FString> Bad;TMap<FName,int32> Surfaces;
 auto Close=[&]{
  if(!Total)return;
  Errors.Sort();
  Line(FString::Printf(TEXT("%s: zapytań %d, zgodne z CPU do 1 cm %d (%.2f%%), oba bez podłoża %d, rozjazd trafił/nie %d, mediana %.3f cm, p99 %.3f cm, max %.2f cm, przemiatanie %.1f us"),
   *Map,Total,Within,100.*Within/Total,Both,Miss,Errors.Num()?Errors[Errors.Num()/2]:0.,Errors.Num()?Errors[Errors.Num()*99/100]:0.,Worst,Sweeps?SweepUs/Sweeps:0.));
  for(const FString& B:Bad)Line(TEXT("   ")+B);
  FString S;for(const auto& P:Surfaces)S+=FString::Printf(TEXT(" %s=%d"),*P.Key.ToString(),P.Value);
  Line(TEXT("   materiały pod stopami:")+S);
  Total=Within=Both=Miss=Sweeps=0;Worst=SweepUs=0.;Errors.Reset();Bad.Reset();Surfaces.Reset();
 };
 for(const FString& Row:Rows){
  TArray<FString> F;Row.ParseIntoArray(F,TEXT(" "));
  if(F.Num()==2&&F[0]==TEXT("map")){
   Close();Map=F[1];
   C.Release();CollectGarbage(GARBAGE_COLLECTION_KEEPFLAGS);
   if(!C.Load(T.W,Args[0],*Map)){Line(Map+TEXT(": nie wczytano"));continue;}
   T.Tick();
   Line(FString::Printf(TEXT("%s: wczytanie %.0f ms, pamięć %.1f MiB, brył %d, disp %d, encji %d, materiałów %d"),*Map,C.BuildMs,C.BuildBytes/1048576.,
    C.Get().Solid.Num(),C.Get().Meshes.Num(),C.Get().Entities.Num(),C.Get().Surfaces.Num()));
   continue;
  }
  if(F.Num()==2&&F[0]==TEXT("step")){
   // Synthetic map STEP: floor, a 45 cm step at y=0 and a 47 cm step at y=200.
   const double Height=FCString::Atod(*F[1]);
   const double Y=Height<18.?0.:200.;
   const double Z=Step(C,T.W,FVector(-20,Y,0.03125));
   Line(FString::Printf(TEXT("stopień %.1f cm: %s (stopy po próbie %.2f j.)"),Height*2.54,FMath::Abs(Z-Height)<0.4?TEXT("WCHODZI"):TEXT("NIE WCHODZI"),Z));
   continue;
  }
  if(F.Num()<5)continue;
  const FVector P(FCString::Atod(*F[0]),FCString::Atod(*F[1]),FCString::Atod(*F[2]));
  const bool Duck=F[3]==TEXT("1");
  const double Want=FCString::Atod(*F[4]);
  double Got=999.;FHitResult H;
  const uint64 C0=FPlatformTime::Cycles64();
  const bool Found=Gap(C,T.W,P,Duck,Got,H);
  SweepUs+=FPlatformTime::ToSeconds64(FPlatformTime::Cycles64()-C0)*1e6;++Sweeps;
  ++Total;
  const bool Wanted=Want<900.;
  if(!Found&&!Wanted){++Both;++Within;continue;}
  if(Found!=Wanted){
   ++Miss;
   if(Bad.Num()<8){
    const UProceduralMeshComponent* Part=Cast<UProceduralMeshComponent>(H.GetComponent());
    Bad.Add(FString::Printf(TEXT("%.1f %.1f %.1f cpu %.2f ue %.2f startsolid %d głębokość %.2f cm %s normalna %s punkt %.1f %.1f %.1f ściana %d"),P.X,P.Y,P.Z,Want,Got,
     H.bStartPenetrating?1:0,H.PenetrationDepth,Part?(Part->bUseComplexAsSimpleCollision?TEXT("siatka"):C.EntityOf(Part)?*C.EntityOf(Part)->Class:TEXT("bryła")):TEXT("-"),*H.ImpactNormal.ToCompactString(),
     H.ImpactPoint.X/2.54+1408.,320.-H.ImpactPoint.Y/2.54,H.ImpactPoint.Z/2.54-416.,H.FaceIndex));
   }
   continue;
  }
  const double E=FMath::Abs(Got-Want)*2.54;
  Errors.Add(E);Worst=FMath::Max(Worst,E);
  if(E<=1.)++Within;else if(Bad.Num()<8)Bad.Add(FString::Printf(TEXT("%.1f %.1f %.1f cpu %.2f ue %.2f"),P.X,P.Y,P.Z,Want,Got));
  if(Total%16==1)Surfaces.FindOrAdd(C.SurfaceAt(H.ImpactPoint,H.ImpactNormal))++;
 }
 Close();
 C.Release();
 FFileHelper::SaveStringToFile(Report,*Args[2]);
 FPlatformMisc::RequestExit(false);
}
FAutoConsoleCommandWithWorldAndArgs Command(TEXT("rb.WorldTest"),TEXT("world collision: rb.WorldTest <Private> <queries> <out>"),
 FConsoleCommandWithWorldAndArgsDelegate::CreateStatic(&Run));
}
#endif
