#pragma once

#include "CoreMinimal.h"
#include "AshenBeams.h"
#include "Components/InstancedStaticMeshComponent.h"
#include "Components/StaticMeshComponent.h"
#include "Engine/StaticMesh.h"
#include "Engine/StaticMeshActor.h"
#include "Engine/World.h"
#include "GameFramework/Actor.h"
#include "HAL/PlatformMisc.h"
#include "Materials/MaterialInterface.h"
#include "Misc/FileHelper.h"
#include "Serialization/JsonSerializer.h"

namespace Ashen {

// L00 effects (Tools/l00_extras_fx.py): additive light rays, spotlight beams,
// moths and bats, tutorial glints and the key/crystal sprites. Nothing here
// collides or lights the room. RB_FX=0 switches all of it off, RB_GLINTS=0
// only the glints.
class FFx {
 // UE 5.9 tracks instance transform/custom-data changes itself. Visibility,
 // materials and pool setup keep their normal full render-state updates.
 bool InstanceUpdates=false;
 struct FBeam { FVector Start,End; float Width=0.f; FLinearColor Colour; };
 struct FSprite { FVector At; float Size=0.f; int32 Kind=0; };
 struct FSwarm { FVector Center; float Radius=0.f,Inner=0.f,Speed=0.f,Size=0.f,Reach=0.f; int32 Count=0,First=0; bool Bat=false; };
 struct FSwarmUnit { float R=0.f,Rate=0.f,P1=0.f,P2=0.f,P3=0.f,Turn=1.f,FlapRate=17.f,Size=1.f; };
 static constexpr int32 Kinds=3;              // glint, key, glow
 // A glint starts hidden in Source and the tutorial event which shows it is
 // not sent to us: it is drawn only when the player is this close.
 static constexpr float GlintFar=1400.f,GlintNear=900.f;

 TArray<TWeakObjectPtr<AStaticMeshActor>> Rays;
 TWeakObjectPtr<UInstancedStaticMeshComponent> BeamC,SpriteC[Kinds],MothC,BatC;
 TArray<FBeam> Beams;
 TArray<FSprite> Sprites[Kinds];
 TArray<FSwarm> Swarms;
 TArray<FSwarmUnit> MothPre,BatPre;
 TArray<FTransform> BeamT,SpriteT[Kinds],MothT,BatT;
 float Time=0.f,BeamLevel=.16f,GlowLevel=.25f;
 double CostSum=0.;int32 CostCount=0;
 FVector LastCamera=FVector::ZeroVector;
 bool Loaded=false,Visible=false,Glints=true,HasLastCam=false,LastKeyThere=false;

 static FTransform Gone(){return FTransform(FQuat::Identity,FVector::ZeroVector,FVector::ZeroVector);}
 static float Hash(int32 A,int32 B){return FMath::Frac(FMath::Sin(A*127.1f+B*311.7f)*43758.5453f);}
 static FVector Vector(const TSharedPtr<FJsonObject>& O,const TCHAR* Key){
  const TArray<TSharedPtr<FJsonValue>>* V=nullptr;
  if(!O->TryGetArrayField(Key,V)||V->Num()!=3)return FVector::ZeroVector;
  return FVector((*V)[0]->AsNumber(),(*V)[1]->AsNumber(),(*V)[2]->AsNumber());
 }
 static float Num(const TSharedPtr<FJsonObject>& O,const TCHAR* Key){
  double V=0.;O->TryGetNumberField(Key,V);return float(V);
 }
 static UInstancedStaticMeshComponent* Pool(UWorld* W,UStaticMesh* Plane,const TCHAR* Name,int32 Count){
  auto* Material=LoadObject<UMaterialInterface>(nullptr,*FString::Printf(TEXT("/Game/L00Fx/%s.%s"),Name,Name),nullptr,LOAD_NoWarn);
  if(!Material||Count<=0)return nullptr;
  AActor* Actor=W->SpawnActor<AActor>();
  if(!Actor)return nullptr;
  auto* C=NewObject<UInstancedStaticMeshComponent>(Actor);
  Actor->SetRootComponent(C);
  C->SetStaticMesh(Plane);C->SetMaterial(0,Material);
  C->SetMobility(EComponentMobility::Movable);
  C->SetCollisionEnabled(ECollisionEnabled::NoCollision);
  C->SetCastShadow(false);C->SetNumCustomDataFloats(4);
  C->RegisterComponent();C->SetVisibility(false);
  for(int32 I=0;I<Count;++I)C->AddInstance(Gone(),true);
  return C;
 }
 static void Data(UInstancedStaticMeshComponent* C,int32 I,float Strength,const FLinearColor& Colour){
  const float V[4]={Strength,Colour.R,Colour.G,Colour.B};
  C->SetCustomData(I,MakeArrayView(V,4),false);
 }
 // Engine plane: 100 cm, normal +Z, u along X, v along Y.
 static FTransform Face(const FVector& At,const FVector& Camera,float Width,float Height){
  const FVector To=(Camera-At).GetSafeNormal();
  const FVector Side=FVector::CrossProduct(To,FVector::UpVector).GetSafeNormal();
  if(Side.IsNearlyZero())return Gone();
  return FTransform(FRotationMatrix::MakeFromXZ(Side,To).ToQuat(),At,FVector(Width/100.f,Height/100.f,1.f));
 }

 void Swarm(UInstancedStaticMeshComponent* C,TArray<FTransform>& T,const TArray<FSwarmUnit>& Pre,bool Bat,const FVector& Camera){
  if(!C)return;
  bool Any=false;
  for(const FSwarm& S:Swarms){
   if(S.Bat!=Bat)continue;
   const bool Near=FVector::DistSquared(S.Center,Camera)<double(S.Reach)*double(S.Reach);
   Any|=Near;
   for(int32 K=0;K<S.Count;++K){
    const int32 I=S.First+K;
    if(!Near){T[I]=Gone();continue;}
    const FSwarmUnit& U=Pre[I];
    const float TR=Time*U.Rate;
    const float A=TR+U.P1,B=TR*1.37f+U.P2,H=TR*.71f+U.P3;
    FVector P=S.Center+FVector(FMath::Cos(A)*U.R,FMath::Sin(A*U.Turn)*U.R*(.55f+.45f*FMath::Sin(H)),
                               FMath::Sin(B)*U.R*.35f);
    if(!Bat)P+=FVector(FMath::Sin(Time*5.1f+I),FMath::Sin(Time*4.3f+I*2.f),FMath::Sin(Time*6.2f+I*3.f))*3.f;
    if(FVector::DistSquared(P,Camera)<FMath::Square(25.f)){T[I]=Gone();continue;}
    const float Flap=.3f+.7f*FMath::Abs(FMath::Sin(Time*U.FlapRate+I));
    T[I]=Face(P,Camera,U.Size*Flap,U.Size*(Bat?.5f:1.f));
   }
  }
  if(C->IsVisible()||Any)C->BatchUpdateInstancesTransforms(0,T,true,!InstanceUpdates,true);
  if(C->IsVisible()!=Any)C->SetVisibility(Any);
 }

public:
 bool IsLoaded()const{return Loaded;}

 template<class TMesh>
 void Load(UWorld* W,const FString& Base,TMesh&& Mesh,const TCHAR* Folder=TEXT("L00Fx"),float BeamScale=1.f,float GlowScale=1.f){
  if(Loaded||!W||FPlatformMisc::GetEnvironmentVariable(TEXT("RB_FX"))==TEXT("0"))return;
  InstanceUpdates=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_FX_INSTANCES"))!=TEXT("0");
  Glints=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_GLINTS"))!=TEXT("0");
  const FString Dir=Base/Folder;
  BeamLevel=.16f*BeamScale;GlowLevel=.25f*GlowScale;
  const bool First=!FCString::Strcmp(Folder,TEXT("L00Fx"));   // later maps have no ready.json
  FString Json;TSharedPtr<FJsonObject> Root;
  if((First&&!FPaths::FileExists(Dir/TEXT("ready.json")))||
     !FFileHelper::LoadFileToString(Json,*(Dir/TEXT("fx.json")))||
     !FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Json),Root)||!Root.IsValid())return;
  UStaticMesh* Plane=LoadObject<UStaticMesh>(nullptr,TEXT("/Engine/BasicShapes/Plane.Plane"));
  if(!Plane)return;
  const TArray<TSharedPtr<FJsonValue>>* Rows=nullptr;
  if(Root->TryGetArrayField(TEXT("rays"),Rows))for(const auto& Row:*Rows){
   const auto O=Row->AsObject();if(!O.IsValid())continue;
   const FString Name=O->GetStringField(TEXT("mesh"));
   const FString Path=FString::Printf(TEXT("/Game/L00Fx/Rays/StaticMeshes/%s.%s"),*Name,*Name);
   UStaticMesh* M=LoadObject<UStaticMesh>(nullptr,*Path,nullptr,LOAD_NoWarn|LOAD_NoRedirects);
   if(!M)continue;
   const FVector R=Vector(O,TEXT("rot"));
   AStaticMeshActor* A=Mesh(M,Vector(O,TEXT("pos")),FRotator(R.X,R.Y,R.Z),false);
   if(!A)continue;
   A->GetStaticMeshComponent()->SetCastShadow(false);
   A->SetActorHiddenInGame(true);Rays.Add(A);
  }
  // AshenBeams.h draws them where it has its own data (RB_BEAMS=0: here again).
  if(!FBeams::Owns(Dir)&&Root->TryGetArrayField(TEXT("beams"),Rows))for(const auto& Row:*Rows){
   const auto O=Row->AsObject();if(!O.IsValid())continue;
   const FVector C=Vector(O,TEXT("color"));
   Beams.Add({Vector(O,TEXT("start")),Vector(O,TEXT("end")),Num(O,TEXT("width")),FLinearColor(C.X,C.Y,C.Z)});
  }
  if(Root->TryGetArrayField(TEXT("sprites"),Rows))for(const auto& Row:*Rows){
   const auto O=Row->AsObject();if(!O.IsValid())continue;
   const FString Kind=O->GetStringField(TEXT("kind"));
   const int32 K=Kind==TEXT("glint")?0:Kind==TEXT("key")?1:2;
   Sprites[K].Add({Vector(O,TEXT("pos")),Num(O,TEXT("size")),K});
  }
  int32 Moths=0,Bats=0;
  if(Root->TryGetArrayField(TEXT("moths"),Rows))for(const auto& Row:*Rows){
   const auto O=Row->AsObject();if(!O.IsValid())continue;
   FSwarm S;
   S.Bat=O->GetStringField(TEXT("kind"))==TEXT("bat");
   S.Center=Vector(O,TEXT("center"));S.Radius=Num(O,TEXT("radius"));S.Inner=Num(O,TEXT("inner"));
   S.Speed=Num(O,TEXT("speed"));S.Size=Num(O,TEXT("size"));S.Reach=Num(O,TEXT("reach"));
   S.Count=FMath::Clamp(int32(Num(O,TEXT("count"))),0,64);
   int32& Total=S.Bat?Bats:Moths;
   S.First=Total;Total+=S.Count;Swarms.Add(S);
  }
  BeamC=Pool(W,Plane,TEXT("M_Beam"),Beams.Num());
  const TCHAR* Names[Kinds]={TEXT("M_Glint"),TEXT("M_Key"),TEXT("M_Glow")};
  for(int32 K=0;K<Kinds;++K){
   SpriteC[K]=Pool(W,Plane,Names[K],Sprites[K].Num());
   SpriteT[K].Init(Gone(),Sprites[K].Num());
  }
  MothC=Pool(W,Plane,TEXT("M_Moth"),Moths);BatC=Pool(W,Plane,TEXT("M_Bat"),Bats);
  BeamT.Init(Gone(),Beams.Num());MothT.Init(Gone(),Moths);BatT.Init(Gone(),Bats);
  MothPre.SetNum(Moths);BatPre.SetNum(Bats);
  for(const FSwarm& S:Swarms){
   TArray<FSwarmUnit>& Pre=S.Bat?BatPre:MothPre;
   for(int32 K=0;K<S.Count;++K){
    const int32 I=S.First+K;
    const float R=FMath::Lerp(S.Inner,S.Radius,Hash(I,3));
    const float Rate=S.Speed/FMath::Max(R,20.f)*(.6f+.8f*Hash(I,5));
    Pre[I]={R,Rate,Hash(I,7)*2.f*PI,Hash(I,11)*2.f*PI,Hash(I,13)*2.f*PI,
            Hash(I,17)<.5f?-1.f:1.f,(S.Bat?11.f:17.f)*(.85f+.3f*Hash(I,19)),S.Size*(.8f+.4f*Hash(I,23))};
   }
  }
  Loaded=true;
  UE_LOG(LogTemp,Display,TEXT("Fx: rays=%d beams=%d moths=%d bats=%d sprites=%d/%d/%d"),
         Rays.Num(),Beams.Num(),Moths,Bats,Sprites[0].Num(),Sprites[1].Num(),Sprites[2].Num());
 }

 void Show(bool In){
  if(!Loaded||Visible==In)return;
  Visible=In;HasLastCam=false;
  for(const auto& A:Rays)if(A.IsValid())A->SetActorHiddenInGame(!In);
  if(In)return;
  for(auto* C:{BeamC.Get(),SpriteC[0].Get(),SpriteC[1].Get(),SpriteC[2].Get(),MothC.Get(),BatC.Get()})
   if(C)C->SetVisibility(false);
 }

 // Dt is zero while the game is paused. KeyThere: the Source key still lies
 // on its pedestal (its sprite is switched off when it is taken).
 void Tick(float Dt,const FVector& Camera,bool KeyThere){
  if(!Loaded||!Visible)return;
  Dt=FMath::Clamp(Dt,0.f,.1f);
  if(Dt<=0.f&&HasLastCam&&KeyThere==LastKeyThere&&Camera.Equals(LastCamera,.01f))return;
  LastCamera=Camera;LastKeyThere=KeyThere;HasLastCam=true;
  const double Begin=FPlatformTime::Seconds();
  Time+=Dt;
  if(auto* C=BeamC.Get()){
   for(int32 I=0;I<Beams.Num();++I){
    const FBeam& B=Beams[I];
    const FVector Axis=B.End-B.Start;
    const float Length=float(Axis.Size());
    const FVector Dir=Axis.GetSafeNormal(),Center=B.Start+Axis*.5;
    // Axial billboard; v=0 (the bright end) sits at the start.
    const FVector To=(Camera-Center).GetSafeNormal();
    const FVector Side=FVector::CrossProduct(Dir,To).GetSafeNormal();
    if(Side.IsNearlyZero()||Length<1.f){BeamT[I]=Gone();continue;}
    const FVector Normal=FVector::CrossProduct(Side,Dir).GetSafeNormal();
    BeamT[I]=FTransform(FMatrix(Side,Dir,Normal,FVector::ZeroVector).ToQuat(),Center,
                        FVector(B.Width/100.f,Length/100.f,1.f));
    // No bright sheet when looking along the beam or standing inside it.
    const float Across=float(FVector::CrossProduct(Dir,To).Size());
    const float Away=float(FVector::Dist(FMath::ClosestPointOnSegment(Camera,B.Start,B.End),Camera));
    Data(C,I,BeamLevel*Across*Across*FMath::Clamp((Away-30.f)/250.f,0.f,1.f),B.Colour);
   }
   if(C->IsVisible()!=(Beams.Num()>0))C->SetVisibility(Beams.Num()>0);
   if(Beams.Num()>0)C->BatchUpdateInstancesTransforms(0,BeamT,true,!InstanceUpdates,true);
  }
  for(int32 K=0;K<Kinds;++K){
   auto* C=SpriteC[K].Get();
   if(!C)continue;
   bool Any=false;
   for(int32 I=0;I<Sprites[K].Num();++I){
    const FSprite& S=Sprites[K][I];
    const float D=float(FVector::Dist(S.At,Camera));
    float Strength=0.f,Size=S.Size;
    if(K==0&&Glints){
     const float Beat=FMath::Pow(.5f+.5f*FMath::Sin(Time*3.f+I*1.7f),3.f);
     Strength=(.45f+.55f*Beat)*FMath::Clamp((GlintFar-D)/(GlintFar-GlintNear),0.f,1.f);
     Size*=.75f+.25f*Beat;
    }else if(K==1&&KeyThere)Strength=.35f+.05f*FMath::Sin(Time*2.f);
    else if(K==2)Strength=GlowLevel;
    Strength*=FMath::Clamp((D-60.f)/120.f,0.f,1.f);
    Any|=Strength>.002f;
    // Drawn a little towards the eye, so the item does not cut it in half.
    SpriteT[K][I]=Strength>.002f?Face(S.At+(Camera-S.At).GetSafeNormal()*12.f,Camera,Size,Size):Gone();
    Data(C,I,Strength,FLinearColor::White);
   }
   if(C->IsVisible()||Any)C->BatchUpdateInstancesTransforms(0,SpriteT[K],true,!InstanceUpdates,true);
   if(C->IsVisible()!=Any)C->SetVisibility(Any);
  }
  Swarm(MothC.Get(),MothT,MothPre,false,Camera);
  Swarm(BatC.Get(),BatT,BatPre,true,Camera);
  CostSum+=FPlatformTime::Seconds()-Begin;
  if(++CostCount==300){
   UE_LOG(LogTemp,Display,TEXT("Fx: cpu_ms=%.3f"),CostSum*1000./CostCount);
   CostSum=0.;CostCount=0;
  }
 }
};

} // namespace Ashen
