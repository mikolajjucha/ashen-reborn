#pragma once

#include "CoreMinimal.h"
#include "HAL/PlatformMisc.h"
#include "AshenFx.h"
#include "AshenLightLib.h"
#include "CollisionQueryParams.h"
#include "Materials/MaterialInterface.h"

namespace Ashen {

// Effects of one map after L00 with the "fx" patterns of AshenLightLib.h, read
// from Private/<Tag>Fx/fx.json: beams, screen glows and butterflies (FFx),
// light shafts (models/fx/ray_of_lux), rain and the disc of the sun. Whatever
// has no data or no imported asset is left out. RB_FX=0 switches it off.
class FLightFx {
 using FObject=TSharedPtr<FJsonObject>;
 struct FDrop {double X=0.,Y=0.,Z=0.,Floor=0.;FLinearColor Tint=FLinearColor::White;float Alpha=0.f;bool Wet=false,Pending=false;};
 struct FCloud {FVector Center=FVector::ZeroVector,Extent=FVector::ZeroVector;FLinearColor Tint=FLinearColor::White;float Alpha=1.f;};
 FFx Fx;
 TArray<TWeakObjectPtr<AStaticMeshActor>> Shafts;
 TWeakObjectPtr<UInstancedStaticMeshComponent> RainC,SunC;
 TArray<FCloud> Clouds;
 TArray<FDrop> Drops;
 TArray<FTransform> RainT;
 FRandomStream Rand{4177};
 FVector ToSun=FVector::ZeroVector;
 float Box=900.f,Speed=900.f,Length=45.f,Width=.5f,RainLevel=.35f,Far=30000.f,SunSize=0.f;
 bool Loaded=false,Visible=false,Started=false;
 static constexpr int32 RainBatch=100;
 int32 RainCursor=0;
 bool RainReady=false;

 static FTransform Gone(){return FTransform(FQuat::Identity,FVector::ZeroVector,FVector::ZeroVector);}
 static UInstancedStaticMeshComponent* Pool(UWorld* W,const TCHAR* Asset,int32 Count){
  auto* Plane=LoadObject<UStaticMesh>(nullptr,TEXT("/Engine/BasicShapes/Plane.Plane"));
  auto* Material=LoadObject<UMaterialInterface>(nullptr,Asset,nullptr,LOAD_NoWarn);
  AActor* Actor=Plane&&Material&&Count>0?W->SpawnActor<AActor>():nullptr;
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
 static void Paint(UInstancedStaticMeshComponent* C,int32 I,float Strength,const FLinearColor& Tint){
  const float V[4]={Strength,Tint.R,Tint.G,Tint.B};
  C->SetCustomData(I,MakeArrayView(V,4),false);
 }
 // A drop somewhere around the camera; it falls to the first surface under
 // its cloud, so roofs keep the rain out. One trace per drop.
 void Fall(int32 I,const FVector& Camera,bool Anywhere){
  FDrop& D=Drops[I];
  D.X=Camera.X+Rand.FRandRange(-Box,Box);D.Y=Camera.Y+Rand.FRandRange(-Box,Box);
  D.Z=Camera.Z+(Anywhere?Rand.FRandRange(-Box,Box):Box);
  D.Floor=Camera.Z-Box;D.Wet=false;
  for(const FCloud& Cloud:Clouds){
   if(FMath::Abs(D.X-Cloud.Center.X)>Cloud.Extent.X||FMath::Abs(D.Y-Cloud.Center.Y)>Cloud.Extent.Y)continue;
   const double Top=Cloud.Center.Z+Cloud.Extent.Z;
   if(Top<=D.Floor)continue;
   FHitResult Hit;
   UWorld* W=RainC.IsValid()?RainC->GetWorld():nullptr;
   if(W&&W->LineTraceSingleByObjectType(Hit,FVector(D.X,D.Y,Top),FVector(D.X,D.Y,D.Floor),
      FCollisionObjectQueryParams(ECC_GameTraceChannel17),FCollisionQueryParams(SCENE_QUERY_STAT(AshenRain),false)))D.Floor=Hit.ImpactPoint.Z;
   D.Tint=Cloud.Tint;D.Alpha=Cloud.Alpha;D.Wet=D.Floor<Camera.Z+Box;
   if(!D.Wet)D.Floor=Camera.Z-Box; // under a high roof: no new trace every frame
   break;
  }
 }

public:
 template<class TMesh>
 void Load(UWorld* W,const FString& Base,int32 Map,TMesh&& Mesh){
  FLightLib& Lib=FLightLib::Get();
  const FObject Data=Lib.Data(Map);
  if(Loaded||!W||!Data.IsValid()||FPlatformMisc::GetEnvironmentVariable(TEXT("RB_FX"))==TEXT("0"))return;
  Loaded=true;
  const FObject* Named=nullptr;
  Data->TryGetObjectField(TEXT("fx"),Named);
  auto Pattern=[&](const TCHAR* Kind){
   FString Name;
   if(Named)(*Named)->TryGetStringField(Kind,Name);
   return Lib.Pattern(TEXT("fx"),nullptr,Name);
  };
  const FString Folder=FString(MapTag(Map))+TEXT("Fx");
  Fx.Load(W,Base,Mesh,*Folder,FLightLib::Number(Pattern(TEXT("beams")),TEXT("level"),1.f),FLightLib::Number(Pattern(TEXT("sprites")),TEXT("level"),1.f));

  FString Text;FObject Root;
  int32 Lost=0;
  if(FFileHelper::LoadFileToString(Text,*(Base/Folder/TEXT("fx.json")),FFileHelper::EHashOptions::None,FILEREAD_Silent)&&
     FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Text),Root)&&Root.IsValid()){
   const TArray<TSharedPtr<FJsonValue>>* Rows=nullptr;
   const FObject *Assets=nullptr,*Meshes=nullptr;
   if(Root->TryGetObjectField(TEXT("fx_assets"),Assets))(*Assets)->TryGetObjectField(TEXT("meshes"),Meshes);
   const float Cull=FLightLib::Number(Pattern(TEXT("rays")),TEXT("cull"),9000.f);
   if(Meshes&&Root->TryGetArrayField(TEXT("shafts"),Rows))for(const auto& Row:*Rows){
    const FObject O=Row.IsValid()&&Row->Type==EJson::Object?Row->AsObject():FObject();
    if(!O.IsValid())continue;
    bool On=true;FString Model,Asset;FVector At,R;const FObject* Info=nullptr;
    O->TryGetBoolField(TEXT("enabled"),On);O->TryGetStringField(TEXT("model"),Model);
    if(!On)continue;                      // shown by a map event we do not get
    if(!FLightLib::Vector(O,TEXT("pos"),At)||!FLightLib::Vector(O,TEXT("rot"),R)||!(*Meshes)->TryGetObjectField(Model,Info)){++Lost;continue;}
    if(!(*Info)->TryGetStringField(TEXT("asset"),Asset)&&(*Info)->TryGetStringField(TEXT("glb"),Asset)){
     const FString Name=FPaths::GetBaseFilename(Asset);
     Asset=FString::Printf(TEXT("/Game/FxShared/StaticMeshes/%s.%s"),*Name,*Name);
    }
    UStaticMesh* M=LoadObject<UStaticMesh>(nullptr,*Asset,nullptr,LOAD_NoWarn|LOAD_NoRedirects|LOAD_Quiet);
    // A shaft that was imported as a solid surface would be a wall of light.
    bool Clear=M!=nullptr;
    if(M)for(const auto& Slot:M->GetStaticMaterials())
     Clear&=Slot.MaterialInterface&&!IsOpaqueOrMaskedBlendMode(Slot.MaterialInterface->GetBlendMode());
    AStaticMeshActor* A=Clear?Mesh(M,At,FRotator(R.X,R.Y,R.Z),false):nullptr;
    if(!A){++Lost;continue;}
    A->SetActorScale3D(FVector(FMath::Max(FLightLib::Number(O,TEXT("scale"),1.f),.01f)));
    auto* C=A->GetStaticMeshComponent();
    C->SetCastShadow(false);C->SetCollisionEnabled(ECollisionEnabled::NoCollision);
    const float Fade=FLightLib::Number(O,TEXT("fade_max"),0.f);
    C->SetCullDistance(Fade>0.f?FMath::Min(Fade,Cull):Cull);
    A->SetActorHiddenInGame(true);Shafts.Add(A);
   }
  }

  const TArray<TSharedPtr<FJsonValue>>* Rows=nullptr;
  if(Data->TryGetArrayField(TEXT("rain"),Rows))for(const auto& Row:*Rows){
   const FObject O=Row.IsValid()&&Row->Type==EJson::Object?Row->AsObject():FObject();
   FCloud C;FVector Tint;
   if(!FLightLib::Vector(O,TEXT("center"),C.Center)||!FLightLib::Vector(O,TEXT("extent"),C.Extent)||!FLightLib::Vector(O,TEXT("color"),Tint))continue;
   C.Tint=FLinearColor(Tint.X,Tint.Y,Tint.Z);C.Alpha=FLightLib::Number(O,TEXT("alpha"),1.f);
   Clouds.Add(C);
  }
  if(Clouds.Num()){
   const FObject P=Pattern(TEXT("rain"));
   Box=FLightLib::Number(P,TEXT("box"),Box);Speed=FLightLib::Number(P,TEXT("speed"),Speed);
   Length=FLightLib::Number(P,TEXT("length"),Length);Width=FLightLib::Number(P,TEXT("width"),Width);
   RainLevel=FLightLib::Number(P,TEXT("level"),RainLevel);
   const int32 Count=FMath::Clamp(int32(FLightLib::Number(P,TEXT("count"),350.f)),0,2000);
   RainC=Pool(W,TEXT("/Game/L00Fx/M_Beam.M_Beam"),Count);
   if(RainC.IsValid()){Drops.SetNum(Count);RainT.Init(Gone(),Count);}
  }
  const FObject* Sun=nullptr;FVector Tint;
  ToSun=Lib.ToSun(Map);
  if(Data->TryGetObjectField(TEXT("sun"),Sun)&&FLightLib::Vector(*Sun,TEXT("color"),Tint)&&!ToSun.IsNearlyZero()){
   const FObject P=Pattern(TEXT("sun"));
   Far=FLightLib::Number(P,TEXT("distance"),Far);
   const float Degrees=FLightLib::Number(*Sun,TEXT("size"),16.f)*FLightLib::Number(P,TEXT("degrees"),.25f);
   SunSize=2.f*Far*FMath::Tan(FMath::DegreesToRadians(FMath::Clamp(Degrees,.1f,40.f)*.5f));
   SunC=Pool(W,TEXT("/Game/L00Fx/M_Glow.M_Glow"),1);
   if(SunC.IsValid())Paint(SunC.Get(),0,FLightLib::Number(P,TEXT("level"),.8f),FLinearColor(Tint.X,Tint.Y,Tint.Z));
  }
  UE_LOG(LogTemp,Display,TEXT("LightFx %s shafts=%d without mesh=%d rain=%d sun=%d"),MapName(Map),Shafts.Num(),Lost,Drops.Num(),SunC.IsValid());
 }

 void Show(bool In){
  if(!Loaded)return;
  Fx.Show(In);
  if(Visible==In)return;
  Visible=In;Started=false;RainCursor=0;RainReady=false;
  for(const auto& A:Shafts)if(A.IsValid())A->SetActorHiddenInGame(!In);
  if(auto* C=RainC.Get())C->SetVisibility(In);
  if(auto* C=SunC.Get())C->SetVisibility(In);
 }

 // Dt is zero while the game is paused.
 void Tick(float Dt,const FVector& Camera){
  if(!Loaded||!Visible)return;
  static const bool Recreate=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_FX_ISM"))==TEXT("0");
  Fx.Tick(Dt,Camera,false);
  if(auto* C=SunC.Get()){
   const FVector Side=FVector::CrossProduct(-ToSun,FVector::UpVector).GetSafeNormal();
   if(!Side.IsNearlyZero())
    C->UpdateInstanceTransform(0,FTransform(FRotationMatrix::MakeFromXZ(Side,-ToSun).ToQuat(),Camera+ToSun*Far,FVector(SunSize/100.f,SunSize/100.f,1.f)),true,Recreate,true);
  }
  auto* C=RainC.Get();
  if(!C||(Started&&Dt<=0.f))return;
  Dt=FMath::Clamp(Dt,0.f,.1f);
  static const bool Batched=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_RAIN_BATCH"))!=TEXT("0");
  // Rotate after exhausting the budget so a teleport cannot starve the last drops.
  const int32 Start=RainCursor;
  int32 Left=RainBatch;
  bool Waiting=false;
  for(int32 N=0;N<Drops.Num();++N){
   int32 I=Start+N;
   if(I>=Drops.Num())I-=Drops.Num();
   FDrop& D=Drops[I];
   if(!Batched){
    if(!Started)Fall(I,Camera,true);
    D.Z-=Speed*Dt;
    if(D.Z<FMath::Max(D.Floor,Camera.Z-Box)||FMath::Abs(D.X-Camera.X)>Box||FMath::Abs(D.Y-Camera.Y)>Box)Fall(I,Camera,false);
   }else{
    const bool Seed=!Started||D.Pending;
    if(!Seed)D.Z-=Speed*Dt;
    if(Seed||D.Z<FMath::Max(D.Floor,Camera.Z-Box)||FMath::Abs(D.X-Camera.X)>Box||FMath::Abs(D.Y-Camera.Y)>Box){
     if(!Left){
      D.Pending=true;Waiting=true;RainT[I]=Gone();
      continue;
     }
     if(--Left==0)RainCursor=(I+1)%Drops.Num();
     D.Pending=false;
     // Spread the initial rain vertically. Later respawns always start at the
     // top, even when deferred, to preserve the normal time between traces.
     Fall(I,Camera,Seed&&!RainReady);
     // A seed below the first hit can start at the top of this same checked column.
     // A roof above the whole box leaves D.Wet false.
     if(Seed&&D.Z<D.Floor)D.Z=Camera.Z+Box;
    }
   }
   const FVector At(D.X,D.Y,D.Z+Length*.5);
   FVector Out=Camera-At;Out.Z=0.;
   const double Away=Out.Size();
   if(!D.Wet||D.Z<D.Floor||Away<40.){RainT[I]=Gone();continue;}
   // Upright strip that turns to the camera around its own axis.
   Out/=Away;
   const FVector Down=-FVector::UpVector,Side=FVector::CrossProduct(Down,Out);
   RainT[I]=FTransform(FMatrix(Side,Down,Out,FVector::ZeroVector).ToQuat(),At,FVector(Width/100.f,Length/100.f,1.f));
   Paint(C,I,RainLevel*D.Alpha*FMath::Clamp(1.f-float(Away)/(Box*1.2f),0.f,1.f),D.Tint);
  }
  if(!RainReady&&!Waiting){
   RainReady=true;
   int32 Wet=0;
   for(const FDrop& D:Drops)Wet+=D.Wet;
   UE_LOG(LogTemp,Display,TEXT("LightFx rain drops=%d in the open=%d"),Drops.Num(),Wet);
  }
  Started=true;
  C->BatchUpdateInstancesTransforms(0,RainT,true,Recreate,true);
 }
};

}
