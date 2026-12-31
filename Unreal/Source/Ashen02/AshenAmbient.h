#pragma once

#include "CoreMinimal.h"
#include "Camera/CameraActor.h"
#include "Components/InstancedStaticMeshComponent.h"
#include "Components/PointLightComponent.h"
#include "Engine/StaticMesh.h"
#include "Engine/StaticMeshActor.h"
#include "Engine/World.h"
#include "GameFramework/Actor.h"
#include "Materials/MaterialInstanceDynamic.h"
#include "Misc/FileHelper.h"
#include "Serialization/JsonSerializer.h"
#include "UObject/UObjectIterator.h"

namespace Ashen {

// Small life in L00: hanging chains and webs sway, dust drifts near lamps and
// water drips from fixed, geometry-checked points (Tools/l00_ambient.sh).
// L01_A gets dust only. Nothing here collides. RB_AMBIENT=0 switches it off.
class FAmbient {
 static constexpr int32 Motes=320,DropsPerPoint=7,RingsPerPoint=2;
 static constexpr float Box=900.f;          // edge of the dust volume, cm
 static constexpr float Gravity=981.f,DripRange=2600.f;
 struct FDrip { FVector Top; float Floor=0.f,Period=3.f,Phase=0.f; bool Water=false; };
 struct FLamp { FVector At; float Reach=0.f; FLinearColor Colour; };

 TWeakObjectPtr<UInstancedStaticMeshComponent> Dust,Drops,Rings;
 TArray<TWeakObjectPtr<UMaterialInstanceDynamic>> Sway;
 TArray<FDrip> Drips;
 TArray<TWeakObjectPtr<UPointLightComponent>> Lamps[2];
 TArray<FVector> Seeds;
 TArray<FTransform> DustT,DropT,RingT;
 float Time=0.f,SwayTime=0.f;
 double CostSum=0.;int32 CostCount=0;
 bool Loaded=false,DripsActive=false;

 static FVector Game(float X,float Y,float Z){return FVector(X-1408.f,320.f-Y,Z+416.f)*2.54f;}
 static FTransform Hidden(){return FTransform(FQuat::Identity,FVector::ZeroVector,FVector::ZeroVector);}
 static float Hash(int32 A,int32 B){return FMath::Frac(FMath::Sin(A*127.1f+B*311.7f)*43758.5453f);}

 static UInstancedStaticMeshComponent* Pool(UWorld* W,UStaticMesh* Plane,UMaterialInterface* Material,int32 Count){
  AActor* Actor=W->SpawnActor<AActor>();
  if(!Actor||!Material)return nullptr;
  auto* C=NewObject<UInstancedStaticMeshComponent>(Actor);
  Actor->SetRootComponent(C);
  C->SetStaticMesh(Plane);C->SetMaterial(0,Material);
  C->SetMobility(EComponentMobility::Movable);
  C->SetCollisionEnabled(ECollisionEnabled::NoCollision);
  C->SetCastShadow(false);C->SetNumCustomDataFloats(4);
  C->RegisterComponent();C->SetVisibility(false);
  for(int32 I=0;I<Count;++I)C->AddInstance(Hidden(),true);
  return C;
 }
 static UMaterialInterface* Material(const TCHAR* Name){
  return LoadObject<UMaterialInterface>(nullptr,*FString::Printf(TEXT("/Game/L00Ambient/%s.%s"),Name,Name),nullptr,LOAD_NoWarn);
 }

 // Only the hanging spans of the map export move. The climbable chains are
 // added by code, not listed there, and therefore keep zero amplitude; so do
 // the crate and coffin groups.
 void LoadChains(const FString& Base){
  TArray<FString> Rows;
  if(!FFileHelper::LoadFileToStringArray(Rows,*(Base/TEXT("L00Ropes/spans.csv"))))return;
  struct FSpan{TArray<FVector> P;TArray<double> L;bool Vertical=false;float Phase=0.f,Angle=0.f;};
  TArray<FSpan> Spans;
  for(const FString& Row:Rows){
   TArray<FString> Cells;Row.ParseIntoArray(Cells,TEXT(","),false);
   if(Cells.Num()<9||Cells[0]!=TEXT("static"))continue;
   FSpan S;
   for(int32 I=3;I+2<Cells.Num();I+=3)
    S.P.Add(Game(FCString::Atof(*Cells[I]),FCString::Atof(*Cells[I+1]),FCString::Atof(*Cells[I+2])));
   S.L.Add(0.);
   for(int32 I=1;I<S.P.Num();++I)S.L.Add(S.L.Last()+FVector::Distance(S.P[I-1],S.P[I]));
   const FVector D=S.P.Last()-S.P[0];
   S.Vertical=D.Size2D()<10.f;
   if(S.Vertical&&D.Z>0){Algo::Reverse(S.P);}
   S.Phase=Hash(Spans.Num(),3)*2.f*PI;
   // Across the chord, so a slack chain swings out of its own plane.
   S.Angle=S.Vertical?Hash(Spans.Num(),5)*2.f*PI:FMath::Atan2(D.X,-D.Y);
   Spans.Add(MoveTemp(S));
  }
  UMaterialInterface* Parent=Material(TEXT("M_Chain"));
  if(!Parent||Spans.IsEmpty())return;
  int32 Moving=0;
  for(TObjectIterator<UInstancedStaticMeshComponent> It;It;++It){
   UInstancedStaticMeshComponent* C=*It;
   const UStaticMesh* Mesh=C->GetStaticMesh();
   if(!Mesh||!Mesh->GetPathName().StartsWith(TEXT("/Game/L00Ropes/ChainLink/"))||!C->GetWorld())continue;
   auto* MID=UMaterialInstanceDynamic::Create(Parent,C);
   C->SetNumCustomDataFloats(4);
   for(int32 I=0;I<C->GetInstanceCount();++I){
    FTransform T;C->GetInstanceTransform(I,T,true);
    const FVector At=T.GetLocation();
    float Amp=0.f,Phase=0.f,Angle=0.f,Speed=1.f;
    double Best=4.; // cm from the exported curve
    for(const FSpan& S:Spans)for(int32 K=1;K<S.P.Num();++K){
     const FVector Near=FMath::ClosestPointOnSegment(At,S.P[K-1],S.P[K]);
     const double Gap=FVector::Distance(At,Near);
     if(Gap>=Best)continue;
     Best=Gap;
     const double Length=S.L.Last();
     const double Along=(S.L[K-1]+FVector::Distance(S.P[K-1],Near))/FMath::Max(Length,1.);
     // Free end: grows downwards. Two anchors: still ends, loose middle.
     const float Shape=S.Vertical&&S.P.Num()==2?float(Along*Along):FMath::Sin(PI*FMath::Clamp(float(Along),0.f,1.f));
     Amp=Shape*FMath::Clamp(float(Length)*.022f,1.f,6.f);
     Phase=S.Phase;Angle=S.Angle;
     Speed=FMath::Clamp(FMath::Sqrt(981.f/FMath::Max(float(Length),40.f))*.8f,.9f,2.2f);
    }
    if(Amp>.05f)++Moving;
    C->SetCustomDataValue(I,0,Amp,false);C->SetCustomDataValue(I,1,Phase,false);
    C->SetCustomDataValue(I,2,Angle,false);C->SetCustomDataValue(I,3,Speed,false);
   }
   C->SetMaterial(0,MID);
   C->MarkRenderStateDirty();
   Sway.Add(MID);
  }
  UE_LOG(LogTemp,Display,TEXT("Ambient: swaying chain links=%d"),Moving);
 }

 // Spider webs: the outline stays where it hangs, the middle breathes.
 int32 LoadWebs(const FString& Base,const TArray<AStaticMeshActor*>& Actors){
  FString Text;TSharedPtr<FJsonObject> Root;const TSharedPtr<FJsonObject>* Paths=nullptr;
  if(!FFileHelper::LoadFileToString(Text,*(Base/TEXT("props.json")))||
     !FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Text),Root)||!Root.IsValid()||
     !Root->TryGetObjectField(TEXT("paths"),Paths))return 0;
  TSet<FString> Names;
  for(const auto& Pair:(*Paths)->Values)
   if(FString(Pair.Key).Contains(TEXT("webmodel")))Names.Add(Pair.Value->AsString());
  UMaterialInterface* Parent=Material(TEXT("M_Web"));
  if(!Parent)return 0;
  TMap<FString,UMaterialInstanceDynamic*> Made;
  int32 Count=0;
  for(AStaticMeshActor* A:Actors){
   auto* C=A->GetStaticMeshComponent();
   if(!C->GetStaticMesh()||!Names.Contains(C->GetStaticMesh()->GetName()))continue;
   for(int32 I=0;I<C->GetNumMaterials();++I){
    const UMaterialInterface* Old=C->GetMaterial(I);
    if(!Old)continue;
    FString Name=Old->GetName();Name.RemoveFromStart(TEXT("M_"));
    UMaterialInstanceDynamic* MID=Made.FindRef(Name);
    if(!MID){
     const FString Stem=TEXT("/Game/L00Materials/Details/Details/Textures/")+Name;
     auto* D=LoadObject<UTexture>(nullptr,*(Stem+TEXT("_D.")+Name+TEXT("_D")),nullptr,LOAD_NoWarn);
     auto* N=LoadObject<UTexture>(nullptr,*(Stem+TEXT("_N.")+Name+TEXT("_N")),nullptr,LOAD_NoWarn);
     if(!D||!N)continue;
     MID=UMaterialInstanceDynamic::Create(Parent,C);
     MID->SetTextureParameterValue(TEXT("D"),D);MID->SetTextureParameterValue(TEXT("N"),N);
     Made.Add(Name,MID);Sway.Add(MID);
    }
    C->SetMaterial(I,MID);++Count;
   }
  }
  return Count;
 }

 void Billboard(FTransform& T,const FVector& At,const FVector& Camera,float Width,float Height){
  const FVector To=(Camera-At).GetSafeNormal();
  // Plane: normal +Z, keep its Y axis as close to world up as possible.
  const FVector Side=FVector::CrossProduct(FVector::UpVector,To).GetSafeNormal();
  if(Side.IsNearlyZero()){T=Hidden();return;}
  T=FTransform(FRotationMatrix::MakeFromXZ(Side,To).ToQuat(),At,FVector(Width/100.f,Height/100.f,1.f));
 }
 static void Data(UInstancedStaticMeshComponent* C,int32 I,float Alpha,const FLinearColor& Colour){
  C->SetCustomDataValue(I,0,Alpha,false);
  C->SetCustomDataValue(I,1,Colour.R,false);C->SetCustomDataValue(I,2,Colour.G,false);
  C->SetCustomDataValue(I,3,Colour.B,false);
 }
 static float Light(const TArray<FLamp>& Near,const FVector& At,FLinearColor& Colour){
  float Sum=0.f;FLinearColor Mix(0,0,0);
  for(const FLamp& L:Near){
   const float D=float(FVector::Distance(At,L.At));
   if(D>=L.Reach)continue;
   const float W=FMath::Square(1.f-D/L.Reach);
   Sum+=W;Mix+=L.Colour*W;
  }
  Colour=Sum>.001f?Mix*(1.f/Sum):FLinearColor(.5f,.55f,.6f);
  return FMath::Min(Sum,1.f);
 }

public:
 void Load(UWorld* W,const FString& Base,const TArray<AStaticMeshActor*>& Actors,
           const TArray<UPointLightComponent*>& Lights0,const TArray<UPointLightComponent*>& Lights1){
  if(Loaded||!W||FPlatformMisc::GetEnvironmentVariable(TEXT("RB_AMBIENT"))==TEXT("0"))return;
  for(auto* L:Lights0)Lamps[0].Add(L);
  for(auto* L:Lights1)Lamps[1].Add(L);
  UStaticMesh* Plane=LoadObject<UStaticMesh>(nullptr,TEXT("/Engine/BasicShapes/Plane.Plane"));
  if(!Plane)return;
  FString Text;TSharedPtr<FJsonObject> Root;const TArray<TSharedPtr<FJsonValue>>* Rows=nullptr;
  if(FFileHelper::LoadFileToString(Text,*(Base/TEXT("L00Ambient/ambient.json")))&&
     FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Text),Root)&&Root.IsValid()&&
     Root->TryGetArrayField(TEXT("drips"),Rows))
   for(const auto& Row:*Rows){
    const TArray<TSharedPtr<FJsonValue>>* V=nullptr;
    if(!Row->TryGetArray(V)||V->Num()!=5)continue;
    FDrip D;
    D.Top=FVector((*V)[0]->AsNumber(),(*V)[1]->AsNumber(),(*V)[2]->AsNumber());
    D.Floor=float((*V)[3]->AsNumber());D.Water=(*V)[4]->AsNumber()>0.;
    D.Period=1.7f+1.9f*Hash(Drips.Num(),11);D.Phase=Hash(Drips.Num(),13)*D.Period;
    Drips.Add(D);
   }
  Dust=Pool(W,Plane,Material(TEXT("M_Mote")),Motes);
  Drops=Pool(W,Plane,Material(TEXT("M_Mote")),Drips.Num()*DropsPerPoint);
  Rings=Pool(W,Plane,Material(TEXT("M_Ring")),Drips.Num()*RingsPerPoint);
  if(!Dust.IsValid())return;
  FRandomStream Rand(4111);
  for(int32 I=0;I<Motes;++I)Seeds.Add(FVector(Rand.FRand(),Rand.FRand(),Rand.FRand())*Box);
  DustT.Init(Hidden(),Motes);
  DropT.Init(Hidden(),Drips.Num()*DropsPerPoint);
  RingT.Init(Hidden(),Drips.Num()*RingsPerPoint);
  LoadChains(Base);
  const int32 Webs=LoadWebs(Base,Actors);
  Loaded=true;
  UE_LOG(LogTemp,Display,TEXT("Ambient: drips=%d webs=%d"),Drips.Num(),Webs);
 }

 void Hide(){
  for(auto* C:{Dust.Get(),Drops.Get(),Rings.Get()})if(C&&C->IsVisible())C->SetVisibility(false);
 }

 // Dt is zero while the game is paused: everything holds its place.
 void Tick(float Dt,const FVector& Camera,uint32 MapId,bool Visible){
  if(!Loaded)return;
  if(!Visible||MapId>1){Hide();return;}
  const double Begin=FPlatformTime::Seconds();
  Dt=FMath::Clamp(Dt,0.f,.1f);
  Time+=Dt;
  if(Dt>0.f)for(auto& M:Sway)if(M.IsValid())M->SetScalarParameterValue(TEXT("SwayTime"),Time);

  TArray<FLamp> Near;
  for(const auto& Weak:Lamps[MapId]){
   const UPointLightComponent* L=Weak.Get();
   if(!L||!L->IsVisible()||L->Intensity<=0.f)continue;
   const float Reach=FMath::Min(L->AttenuationRadius*.6f,650.f);
   if(FVector::Distance(L->GetComponentLocation(),Camera)>Reach+Box)continue;
   Near.Add({L->GetComponentLocation(),Reach,L->GetLightColor()});
  }

  if(auto* C=Dust.Get()){
   C->SetVisibility(true);
   const FVector Corner=Camera-FVector(Box*.5f);
   for(int32 I=0;I<Motes;++I){
    const float A=Seeds[I].X*.021f,B=Seeds[I].Y*.017f;
    FVector P=Seeds[I]+FVector(FMath::Sin(Time*.21f+A)*18.f+Time*3.f,FMath::Cos(Time*.17f+B)*18.f,
                               FMath::Sin(Time*.13f+A+B)*12.f-Time*1.6f);
    // World-fixed motes, repeated so that the volume follows the camera.
    for(int32 K=0;K<3;++K){P[K]=FMath::Fmod(P[K]-Corner[K],Box);if(P[K]<0)P[K]+=Box;P[K]+=Corner[K];}
    const float D=float(FVector::Distance(P,Camera));
    FLinearColor Colour;
    const float Lit=Light(Near,P,Colour);
    const float Fade=FMath::Clamp((D-45.f)/90.f,0.f,1.f)*FMath::Clamp((Box*.5f-D)/120.f,0.f,1.f);
    const float Alpha=(.01f+1.3f*Lit*Lit)*Fade*(.45f+.55f*Hash(I,17));
    const float Size=.8f+1.2f*Hash(I,19)*Hash(I,23);
    if(Alpha<.004f)DustT[I]=Hidden();else Billboard(DustT[I],P,Camera,Size,Size);
    Data(C,I,Alpha,Colour);
   }
   C->BatchUpdateInstancesTransforms(0,DustT,true,true,true);
  }

  auto* DropC=Drops.Get();auto* RingC=Rings.Get();
  if(DropC&&RingC&&!Drips.IsEmpty()){
   bool Any=false;
   if(MapId==0)for(const FDrip& D:Drips)
    Any|=FVector::Dist2D(D.Top,Camera)<DripRange&&FMath::Abs(Camera.Z-D.Floor)<1400.f;
   DropC->SetVisibility(Any);RingC->SetVisibility(Any);
   if(Any){
    for(int32 I=0;I<Drips.Num();++I){
     const FDrip& D=Drips[I];
     const float Fall=FMath::Sqrt(2.f*FMath::Max(D.Top.Z-D.Floor,1.f)/Gravity);
     // The period never cuts a fall or its ring short.
     const float Period=FMath::Max(D.Period,Fall+1.f);
     const float T=FMath::Fmod(Time+D.Phase,Period);
     const FVector Hit(D.Top.X,D.Top.Y,D.Floor);
     FLinearColor Colour;
     const float Lit=Light(Near,Hit+FVector(0,0,60),Colour);
     Colour=FMath::Lerp(FLinearColor(.55f,.66f,.72f),Colour,.5f);
     const float Shine=.14f+.5f*Lit;
     const int32 Base=I*DropsPerPoint;
     for(int32 K=0;K<DropsPerPoint;++K){DropT[Base+K]=Hidden();Data(DropC,Base+K,0.f,Colour);}
     if(T<Fall){
      const float Speed=Gravity*T;
      const FVector P(D.Top.X,D.Top.Y,D.Top.Z-.5f*Gravity*T*T);
      const float Length=FMath::Clamp(Speed*.012f,1.2f,13.f);
      Billboard(DropT[Base],P+FVector(0,0,Length*.5f),Camera,1.1f,Length);
      Data(DropC,Base,Shine,Colour);
     }else if(T<Fall+.3f){
      const float S=T-Fall;
      for(int32 K=1;K<DropsPerPoint;++K){
       const float Angle=Hash(I,K)*2.f*PI,Out=25.f+35.f*Hash(K,I),Up=55.f+60.f*Hash(I+K,7);
       const FVector P=Hit+FVector(FMath::Cos(Angle)*Out*S,FMath::Sin(Angle)*Out*S,Up*S-.5f*Gravity*S*S+.5f);
       if(P.Z<D.Floor)continue;
       Billboard(DropT[Base+K],P,Camera,.9f,.9f);
       Data(DropC,Base+K,Shine*(1.f-S/.3f),Colour);
      }
     }
     for(int32 K=0;K<RingsPerPoint;++K){
      const int32 Slot=I*RingsPerPoint+K;
      const float Life=D.Water?.95f:.5f;
      const float S=(T-Fall-K*.16f)/Life;
      if(S<0.f||S>=1.f||(!D.Water&&K>0)){RingT[Slot]=Hidden();Data(RingC,Slot,0.f,Colour);continue;}
      const float Size=D.Water?6.f+62.f*FMath::Sqrt(S):3.f+16.f*FMath::Sqrt(S);
      RingT[Slot]=FTransform(FQuat::Identity,Hit+FVector(0,0,.4f+.2f*K),FVector(Size/100.f,Size/100.f,1.f));
      Data(RingC,Slot,Shine*FMath::Square(1.f-S)*(D.Water?.8f:.55f),Colour);
     }
    }
    DropC->BatchUpdateInstancesTransforms(0,DropT,true,true,true);
    RingC->BatchUpdateInstancesTransforms(0,RingT,true,true,true);
   }
  }
  CostSum+=FPlatformTime::Seconds()-Begin;
  if(++CostCount==300){
   UE_LOG(LogTemp,Display,TEXT("Ambient: cpu_ms=%.3f lamps=%d"),CostSum*1000./CostCount,Near.Num());
   CostSum=0.;CostCount=0;
  }
 }
};

} // namespace Ashen
