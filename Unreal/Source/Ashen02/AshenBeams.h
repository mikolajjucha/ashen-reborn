#pragma once

#include "CoreMinimal.h"
#include "AshenMaps.h"
#include "Components/InstancedStaticMeshComponent.h"
#include "Dom/JsonObject.h"
#include "Engine/StaticMesh.h"
#include "Engine/World.h"
#include "GameFramework/Actor.h"
#include "HAL/PlatformMisc.h"
#include "Materials/MaterialInterface.h"
#include "Misc/FileHelper.h"
#include "Misc/Paths.h"
#include "Serialization/JsonSerializer.h"

namespace Ashen {

// Light shafts of every map: Private/<Tag>Beams/beams.json (Tools/beams.py,
// from the map's own entities and geometry) drawn with the classes of
// Unreal/Config/LightLib/beams.json. One soft additive card per shaft which
// turns to the eye around its own axis, and a few motes of dust in the nearest
// ones. Nothing here lights or collides. RB_BEAMS=0 switches it off and leaves
// the older beams of AshenFx.h; RB_BEAM_LEVEL scales, RB_BEAM_DUST=0 no motes,
// RB_BEAM_END=0 fades all of them the same way.
class FBeams {
 using FObject=TSharedPtr<FJsonObject>;
 struct FBeam {
  FVector A=FVector::ZeroVector,B=FVector::ZeroVector,Dir=FVector::ForwardVector;
  FLinearColor Colour=FLinearColor::White;
  float W0=50.f,W1=80.f,Length=1.f,Level=0.f,Near=250.f,Dust=1.f,Seed=0.f,Presence=0.f,Strength=0.f,End=.5f;
  int32 Slot=-1;
  bool Wanted=false;
 };
 struct FMapBeams {
  bool Tried=false;
  TArray<FBeam> Beams;
  TWeakObjectPtr<UInstancedStaticMeshComponent> Cards,Motes;
  TArray<int32> Owner;                  // beam of each card, -1 free
  TArray<FTransform> CardT,MoteT;
  int32 Limit=0,DustBeams=0,PerBeam=0;
  float Cull=7000.f,CullFade=1500.f,Fade=.8f;
 };
 FMapBeams Maps[MapCount];
 float Wait=0.f,Time=0.f;
 double Last=0.,CostSum=0.;
 int32 CostCount=0,Shown=-1;
 FVector LastCamera=FVector::ZeroVector;

 static FTransform Gone(){return FTransform(FQuat::Identity,FVector::ZeroVector,FVector::ZeroVector);}
 static float Hash(int32 A,int32 B){return FMath::Frac(FMath::Abs(FMath::Sin(A*127.1f+B*311.7f))*43758.5453f);}
 static float Setting(const TCHAR* Name,float Default){
  const FString V=FPlatformMisc::GetEnvironmentVariable(Name);
  return V.IsEmpty()?Default:FCString::Atof(*V);
 }
 static FObject Read(const FString& Path){
  FString Text;FObject Root;
  if(!FFileHelper::LoadFileToString(Text,*Path,FFileHelper::EHashOptions::None,FILEREAD_Silent)||
     !FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Text),Root))return nullptr;
  return Root;
 }
 static float Number(const FObject& O,const TCHAR* Key,float Fallback){
  double V=0.;return O.IsValid()&&O->TryGetNumberField(Key,V)&&FMath::IsFinite(V)?float(V):Fallback;
 }
 static FObject Child(const FObject& O,const TCHAR* Key){
  const FObject* C=nullptr;
  return O.IsValid()&&O->TryGetObjectField(Key,C)?*C:FObject();
 }
 static bool Vector(const FObject& O,const TCHAR* Key,FVector& Out,int32 Count=3){
  const TArray<TSharedPtr<FJsonValue>>* V=nullptr;
  if(!O.IsValid()||!O->TryGetArrayField(Key,V)||V->Num()<Count)return false;
  Out=FVector((*V)[0]->AsNumber(),(*V)[1]->AsNumber(),Count>2?(*V)[2]->AsNumber():0.);
  return !Out.ContainsNaN();
 }
 static UInstancedStaticMeshComponent* Pool(UWorld* W,UStaticMesh* Plane,UMaterialInterface* Material,int32 Count,int32 Floats){
  AActor* Actor=Plane&&Material&&Count>0?W->SpawnActor<AActor>():nullptr;
  if(!Actor)return nullptr;
  auto* C=NewObject<UInstancedStaticMeshComponent>(Actor);
  Actor->SetRootComponent(C);
  C->SetStaticMesh(Plane);C->SetMaterial(0,Material);
  C->SetMobility(EComponentMobility::Movable);
  C->SetCollisionEnabled(ECollisionEnabled::NoCollision);
  C->SetCastShadow(false);C->SetNumCustomDataFloats(Floats);
  C->bAffectDynamicIndirectLighting=false;C->bAffectDistanceFieldLighting=false;
  C->bVisibleInRayTracing=false;
  C->RegisterComponent();C->SetVisibility(false);
  for(int32 I=0;I<Count;++I)C->AddInstance(Gone(),true);
  return C;
 }
 static void Show(FMapBeams& M,bool In){
  if(auto* C=M.Cards.Get();C&&C->IsVisible()!=In)C->SetVisibility(In);
  if(auto* C=M.Motes.Get();C&&C->IsVisible()!=In)C->SetVisibility(In);
 }
 // Engine plane: 100 cm, u along +X, v along +Y, normal +Z.
 static FTransform Along(const FVector& A,const FVector& Dir,float Length,float Width,const FVector& Camera,float& Across){
  const FVector Centre=A+Dir*(Length*.5f);
  const FVector To=(Camera-Centre).GetSafeNormal();
  const FVector Side=FVector::CrossProduct(Dir,To);
  Across=float(Side.Size());
  if(Across<.02f)return Gone();
  const FVector X=Side/Across,Normal=FVector::CrossProduct(X,Dir).GetSafeNormal();
  return FTransform(FMatrix(X,Dir,Normal,FVector::ZeroVector).ToQuat(),Centre,FVector(Width/100.f,Length/100.f,1.f));
 }

 void Choose(FMapBeams& M,const FVector& Camera){
  struct FNear{float Score;int32 Index;};
  TArray<FNear,TInlineAllocator<128>> Order;
  for(int32 I=0;I<M.Beams.Num();++I){
   FBeam& B=M.Beams[I];
   const float D=float(FMath::PointDistToSegment(Camera,B.A,B.B));
   // A shaft in use stays a little longer, so none blinks at the limit.
   if(D<M.Cull)Order.Add({D-FMath::Min(B.Length,600.f)*.5f-(B.Wanted?250.f:0.f),I});
   B.Wanted=false;
  }
  Order.Sort([](const FNear& A,const FNear& B){return A.Score<B.Score;});
  for(int32 N=0;N<FMath::Min(Order.Num(),M.Limit);++N)M.Beams[Order[N].Index].Wanted=true;
 }

 void Draw(FMapBeams& M,float Dt,float Real,const FVector& Camera,bool Jumped){
  const float Scale=Setting(TEXT("RB_BEAM_LEVEL"),1.f);
  auto* Cards=M.Cards.Get();
  if(!Cards)return;
  for(int32 I=0;I<M.Beams.Num();++I){
   FBeam& B=M.Beams[I];
   const float To=B.Wanted?1.f:0.f;
   B.Presence=Jumped?To:FMath::FInterpConstantTo(B.Presence,To,Real,1.f/M.Fade);
   if(B.Slot>=0&&B.Presence<=0.f&&!B.Wanted){M.Owner[B.Slot]=-1;M.CardT[B.Slot]=Gone();B.Slot=-1;}
   if(B.Slot<0&&B.Presence>0.f){
    const int32 Free=M.Owner.Find(-1);
    if(Free==INDEX_NONE)B.Presence=0.f;
    else{M.Owner[Free]=I;B.Slot=Free;}
   }
  }
  for(int32 S=0;S<M.Owner.Num();++S){
   if(M.Owner[S]<0){M.CardT[S]=Gone();continue;}
   FBeam& B=M.Beams[M.Owner[S]];
   float Across=0.f;
   M.CardT[S]=Along(B.A,B.Dir,B.Length,B.W1,Camera,Across);
   const float D=float(FMath::PointDistToSegment(Camera,B.A,B.B));
   // No bright sheet when looking down the shaft or standing inside it,
   // and none that appears at the edge of the drawing distance.
   const float Near=.25f+.75f*FMath::Clamp((D-B.W1*.25f)/FMath::Max(B.Near,1.f),0.f,1.f);
   const float Reach=FMath::Clamp((M.Cull-D)/M.CullFade,0.f,1.f);
   B.Strength=B.Level*Scale*B.Presence*Across*Across*Near*Reach;
   const float Data[8]={B.Strength,B.Colour.R,B.Colour.G,B.Colour.B,FMath::Clamp(B.W0/B.W1,.05f,1.f),B.Near,B.Seed,B.End};
   Cards->SetCustomData(S,MakeArrayView(Data,8),false);
  }
  Cards->BatchUpdateInstancesTransforms(0,M.CardT,true,Recreate(),true);
  Motes(M,Dt,Camera);
 }

 // UE 5.9 tracks instance changes itself; RB_FX_ISM=0 rebuilds the render state.
 static bool Recreate(){
  static const bool On=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_FX_ISM"))==TEXT("0");
  return On;
 }
 // Dust in the nearest shafts: slow specks on fixed paths, no simulation.
 void Motes(FMapBeams& M,float Dt,const FVector& Camera){
  auto* C=M.Motes.Get();
  if(!C)return;
  TArray<TPair<float,int32>,TInlineAllocator<32>> Near;
  for(const int32 I:M.Owner)if(I>=0&&M.Beams[I].Strength>.002f&&M.Beams[I].Dust>0.f){
   const float D=float(FMath::PointDistToSegment(Camera,M.Beams[I].A,M.Beams[I].B));
   if(D<1600.f)Near.Emplace(D,I);
  }
  Near.Sort([](const TPair<float,int32>& A,const TPair<float,int32>& B){return A.Key<B.Key;});
  int32 At=0;
  for(int32 N=0;N<FMath::Min(Near.Num(),M.DustBeams);++N){
   const FBeam& B=M.Beams[Near[N].Value];
   const FVector Side=FVector::CrossProduct(B.Dir,FMath::Abs(B.Dir.Z)<.95?FVector::UpVector:FVector::ForwardVector).GetSafeNormal();
   const FVector Up=FVector::CrossProduct(Side,B.Dir);
   const int32 Id=Near[N].Value;
   for(int32 K=0;K<M.PerBeam;++K,++At){
    const float T=FMath::Frac(Hash(Id,K*7+1)+Time*(.004f+.008f*Hash(Id,K*7+2))*(Hash(Id,K*7+3)<.3f?-1.f:1.f)+10.f);
    const float Turn=Hash(Id,K*7+4)*2.f*PI+Time*(Hash(Id,K*7+5)-.5f)*.25f;
    const float R=FMath::Sqrt(Hash(Id,K*7+6))*.4f*FMath::Lerp(B.W0,B.W1,T);
    FVector P=B.A+B.Dir*(T*B.Length)+(Side*FMath::Cos(Turn)+Up*FMath::Sin(Turn))*R;
    P.Z+=FMath::Sin(Time*.45f+K*2.4f)*5.f;
    const float D=float(FVector::Dist(P,Camera));
    const float Glow=B.Strength*(B.Dust*5.f)*FMath::Clamp((D-35.f)/90.f,0.f,1.f)*FMath::Clamp((1400.f-D)/500.f,0.f,1.f)*
     FMath::Clamp(T*6.f,0.f,1.f)*FMath::Clamp((1.f-T)*3.f,0.f,1.f)*(.65f+.35f*FMath::Sin(Time*(.7f+Hash(Id,K))+K));
    if(Glow<.003f){M.MoteT[At]=Gone();continue;}
    const FVector To=(Camera-P)/FMath::Max(D,1.f);
    const FVector X=FVector::CrossProduct(To,FVector::UpVector).GetSafeNormal();
    if(X.IsNearlyZero()){M.MoteT[At]=Gone();continue;}
    const float Size=(.7f+1.1f*Hash(Id,K*7+7))*.01f;
    M.MoteT[At]=FTransform(FRotationMatrix::MakeFromXZ(X,To).ToQuat(),P,FVector(Size,Size,1.f));
    const float Data[4]={Glow,B.Colour.R,B.Colour.G,B.Colour.B};
    C->SetCustomData(At,MakeArrayView(Data,4),false);
   }
  }
  for(;At<M.MoteT.Num();++At)M.MoteT[At]=Gone();
  C->BatchUpdateInstancesTransforms(0,M.MoteT,true,Recreate(),true);
 }

public:
 static bool Enabled(){
  static const bool On=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_BEAMS"))!=TEXT("0");
  return On;
 }
 // True when this system draws the beams of a map, so that the older ones of
 // AshenFx.h (folder <Tag>Fx) stay out. Both materials must have been imported.
 static bool Owns(const FString& FxFolder){
  return Enabled()&&FxFolder.EndsWith(TEXT("Fx"))&&
   FPaths::FileExists(FxFolder.LeftChop(2)+TEXT("Beams/beams.json"))&&
   LoadObject<UMaterialInterface>(nullptr,TEXT("/Game/Beams/M_Beam.M_Beam"),nullptr,LOAD_NoWarn|LOAD_Quiet);
 }

 // While the map loads: data, both materials and every instance.
 void Load(UWorld* W,const FString& Base,int32 Map){
  if(!W||Map<0||Map>=MapCount||!Enabled()||Maps[Map].Tried)return;
  FMapBeams& M=Maps[Map];
  M.Tried=true;
  const FObject Root=Read(Base/(FString(MapTag(Map))+TEXT("Beams/beams.json")));
  const FObject Config=Read(FPaths::ProjectConfigDir()/TEXT("LightLib/beams.json"));
  const TArray<TSharedPtr<FJsonValue>>* Rows=nullptr;
  FString Name;
  if(!Root.IsValid()||!Config.IsValid()||!Root->TryGetStringField(TEXT("map"),Name)||Name!=MapName(Map)||
     !Root->TryGetArrayField(TEXT("beams"),Rows))return;
  const FObject Classes=Child(Config,TEXT("classes")),Budget=Child(Config,TEXT("budget"));
  for(int32 I=0;I<Rows->Num();++I){
   const FObject O=(*Rows)[I]->Type==EJson::Object?(*Rows)[I]->AsObject():FObject();
   FVector Colour,Width;FBeam B;FString Kind;
   if(!O.IsValid()||!O->TryGetStringField(TEXT("t"),Kind)||!Vector(O,TEXT("a"),B.A)||!Vector(O,TEXT("b"),B.B)||
      !Vector(O,TEXT("c"),Colour)||!Vector(O,TEXT("w"),Width,2))continue;
   const FObject Class=Child(Classes,*Kind);
   B.Length=float(FVector::Dist(B.A,B.B));
   B.Level=Number(Class,TEXT("level"),0.f)*Number(O,TEXT("k"),1.f);
   if(B.Length<50.f||B.Level<=0.f)continue;
   B.Dir=(B.B-B.A)/B.Length;
   B.W0=FMath::Clamp(float(Width.X),5.f,800.f);B.W1=FMath::Clamp(float(Width.Y),10.f,800.f);
   B.Colour=FLinearColor(Colour.X,Colour.Y,Colour.Z);
   B.Near=Number(Class,TEXT("near"),250.f);B.Dust=Number(Class,TEXT("dust"),1.f);
   B.Seed=Hash(I,Map+1);
   // A shaft which reaches a surface stays bright down to it, one which ends in
   // the air fades from its source on. Older files have no "h". RB_BEAM_END=0
   // is the older fade of both, over the lower half.
   if(const float Hit=Number(O,TEXT("h"),-1.f);Hit>=0.f&&Setting(TEXT("RB_BEAM_END"),1.f)!=0.f)
    B.End=Hit>0.f?Number(Config,TEXT("end_floor"),.7f):Number(Config,TEXT("end_air"),.05f);
   M.Beams.Add(B);
  }
  M.Limit=int32(Number(Budget,TEXT("beams"),20.f));
  M.Limit=int32(Number(Child(Child(Config,TEXT("maps")),MapName(Map)),TEXT("beams"),float(M.Limit)));
  M.Limit=FMath::Clamp(int32(Setting(TEXT("RB_BEAM_LIMIT"),float(M.Limit))),0,64);
  M.Cull=Number(Budget,TEXT("cull"),M.Cull);M.CullFade=FMath::Max(Number(Budget,TEXT("cull_fade"),M.CullFade),1.f);
  M.Fade=FMath::Max(Number(Budget,TEXT("fade_seconds"),M.Fade),.01f);
  M.DustBeams=Setting(TEXT("RB_BEAM_DUST"),1.f)!=0.f?FMath::Clamp(int32(Number(Budget,TEXT("dust_beams"),5.f)),0,16):0;
  M.PerBeam=FMath::Clamp(int32(Number(Budget,TEXT("motes"),60.f)),0,200);
  if(M.Beams.IsEmpty()||M.Limit<=0){M.Beams.Reset();return;}
  auto* Plane=LoadObject<UStaticMesh>(nullptr,TEXT("/Engine/BasicShapes/Plane.Plane"));
  auto* Shaft=LoadObject<UMaterialInterface>(nullptr,TEXT("/Game/Beams/M_Beam.M_Beam"),nullptr,LOAD_NoWarn);
  auto* Speck=LoadObject<UMaterialInterface>(nullptr,TEXT("/Game/Beams/M_Mote.M_Mote"),nullptr,LOAD_NoWarn);
  // A few spare cards: shafts fading out still hold theirs.
  const int32 Cards=FMath::Min(M.Beams.Num(),M.Limit+8);
  M.Cards=Pool(W,Plane,Shaft,Cards,8);
  if(!M.Cards.IsValid()){M.Beams.Reset();return;}
  M.Owner.Init(-1,Cards);M.CardT.Init(Gone(),Cards);
  const int32 Specks=M.DustBeams*M.PerBeam;
  M.Motes=Pool(W,Plane,Speck,Specks,4);
  M.MoteT.Init(Gone(),M.Motes.IsValid()?Specks:0);
  UE_LOG(LogTemp,Display,TEXT("Beams %s count=%d limit=%d cards=%d motes=%d"),MapName(Map),M.Beams.Num(),M.Limit,Cards,M.MoteT.Num());
 }

 // Dt is zero while the game is paused; only the dust stops then.
 void Tick(float Dt,const FVector& Camera,int32 Map,bool Visible){
  const double Now=FPlatformTime::Seconds();
  const float Real=Last>0.?FMath::Clamp(float(Now-Last),0.f,.1f):0.f;
  Last=Now;
  const int32 Want=Visible&&Map>=0&&Map<MapCount&&!Maps[Map].Beams.IsEmpty()?Map:-1;
  if(Shown!=Want){
   if(Shown>=0)Show(Maps[Shown],false);
   if(Want>=0)Show(Maps[Want],true);
   Shown=Want;Wait=0.f;LastCamera=FVector(1.e9,0.,0.);
  }
  if(Want<0)return;
  FMapBeams& M=Maps[Want];
  const double Begin=FPlatformTime::Seconds();
  Time+=FMath::Clamp(Dt,0.f,.1f);Wait-=Real;
  const bool Jumped=FVector::DistSquared(Camera,LastCamera)>FMath::Square(500.);
  LastCamera=Camera;
  if(Wait<=0.f||Jumped){Wait=.25f;Choose(M,Camera);}
  Draw(M,Dt,Real,Camera,Jumped);
  CostSum+=FPlatformTime::Seconds()-Begin;
  if(++CostCount==600){
   UE_LOG(LogTemp,Display,TEXT("Beams: cpu_ms=%.3f"),CostSum*1000./CostCount);
   CostSum=0.;CostCount=0;
  }
 }

 // The actors belong to the map and go with it (UnloadMap).
 void Unload(int32 Map){
  if(Map<0||Map>=MapCount)return;
  if(Shown==Map)Shown=-1;
  for(auto* C:{Maps[Map].Cards.Get(),Maps[Map].Motes.Get()})if(C&&C->GetOwner())C->GetOwner()->Destroy();
  Maps[Map]=FMapBeams();
 }
};

} // namespace Ashen
