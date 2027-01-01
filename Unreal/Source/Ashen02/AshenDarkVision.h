#pragma once

// Dark Vision (spell 1, wizard_eye) for AshenSpells.h. The game does three
// things while the spell lasts: tone map scale 8, a small constant added to
// every lightmap, and the colour table materials/correction/wizard_eye.raw.
// Here: more exposure, a faint ambient cubemap and the same table
// (Private/SpellFx/wizard_eye.raw) as the colour grading LUT. The full scale 8
// turned every lit wall flat white in this renderer, so the exposure is lower
// and the table is read from its darker half; the ambient makes up for it. The strength is
// the player's own fade from SF01, so its length, entry and exit are Source's.
// The release has no Wzrd_Eye_dudv material, so the original draws no ripple.
// RB_DARK_VISION=0 leaves the older plain tint; RB_DARK_VISION_<NAME> tunes.
// The table itself is white from a fifth of the range up, so on a tone-mapped
// picture it washed out everything that was not black. Soft(): the same colours
// (deep blue to white), placed by brightness on a curve that opens the dark and
// stops short of white. The eye may open in the dark, the glow is held down.
// RB_DARK_VISION_SOFT=0: the table as it is, with the older exposure.

#include "CoreMinimal.h"
#include "Engine/PostProcessVolume.h"
#include "Engine/Texture2D.h"
#include "Engine/TextureCube.h"
#include "Engine/World.h"
#include "Misc/FileHelper.h"
#include "UObject/StrongObjectPtr.h"

namespace Ashen {

class FDarkVision {
 TWeakObjectPtr<APostProcessVolume> Volume;
 TStrongObjectPtr<UTexture2D> Table;
 float Weight=0.f,Target=0.f;
 bool Ready=false,Told=false;

 static float Setting(const TCHAR* Name,float Default){
  const FString V=FPlatformMisc::GetEnvironmentVariable(Name);
  return V.IsEmpty()?Default:FCString::Atof(*V);
 }
 // 32x32x32 RGB, red fastest, to the engine's 16 slices of 16x16 (blue across).
 // Input is what the table looks up: below 1 it reads a darker part of it,
 // because the exposure above has already lifted the picture.
 static FVector3f Soft(const FVector3f& In,const TArray<uint8>& Raw){
  static const float Power=Setting(TEXT("RB_DARK_VISION_LIFT"),.5f),Top=Setting(TEXT("RB_DARK_VISION_TOP"),.84f),Own=Setting(TEXT("RB_DARK_VISION_COLOUR"),.35f);
  auto Light=[](const FVector3f& C){return C.X*.299f+C.Y*.587f+C.Z*.114f;};
  auto Grey=[&Raw](int32 I){const uint8* P=&Raw[3*(I*1024+I*32+I)];return FVector3f(P[0],P[1],P[2])/255.f;};
  const float L=Light(In),Want=Top*FMath::Pow(L,Power);
  // The grey of the table that is as bright as wanted; darker than all: its first, dimmed.
  FVector3f Tint=Grey(0);
  if(Want<=Light(Tint))Tint*=Want/FMath::Max(Light(Tint),1.e-3f);
  else for(int32 I=1;I<32;++I){
   const FVector3f A=Grey(I-1),B=Grey(I);
   if(Light(B)<Want&&I<31)continue;
   Tint=FMath::Lerp(A,B,FMath::Clamp((Want-Light(A))/FMath::Max(Light(B)-Light(A),1.e-3f),0.f,1.f));break;
  }
  // Less blue than the table: deep blue hides what the spell should show.
  Tint=FMath::Lerp(Tint,FVector3f(Light(Tint)),.4f);
  const FVector3f Hue=L>.01f?In/L:FVector3f::OneVector;
  const FVector3f C=Tint*(FVector3f::OneVector+(Hue-FVector3f::OneVector)*Own);
  return FVector3f(FMath::Clamp(C.X,0.f,1.f),FMath::Clamp(C.Y,0.f,1.f),FMath::Clamp(C.Z,0.f,1.f));
 }
 static UTexture2D* Build(const TArray<uint8>& Raw,float Input,bool Gentle){
  constexpr int32 N=16;
  UTexture2D* T=UTexture2D::CreateTransient(N*N,N,PF_B8G8R8A8);
  if(!T)return nullptr;
  auto At=[&Raw](int32 R,int32 G,int32 B){const uint8* P=&Raw[3*(B*1024+G*32+R)];return FVector3f(P[0],P[1],P[2]);};
  uint8* Out=static_cast<uint8*>(T->GetPlatformData()->Mips[0].BulkData.Lock(LOCK_READ_WRITE));
  for(int32 B=0;B<N;++B)for(int32 G=0;G<N;++G)for(int32 R=0;R<N;++R){
   const FVector3f P=FVector3f(R,G,B)*(31.f/15.f*Input);
   const int32 X=FMath::Min(int32(P.X),30),Y=FMath::Min(int32(P.Y),30),Z=FMath::Min(int32(P.Z),30);
   const FVector3f F=P-FVector3f(X,Y,Z);
   auto Row=[&](int32 J,int32 K){return FMath::Lerp(At(X,Y+J,Z+K),At(X+1,Y+J,Z+K),F.X);};
   const FVector3f C=Gentle?Soft(FVector3f(R,G,B)/15.f,Raw)*255.f:FMath::Lerp(FMath::Lerp(Row(0,0),Row(1,0),F.Y),FMath::Lerp(Row(0,1),Row(1,1),F.Y),F.Z);
   uint8* D=Out+4*(G*N*N+B*N+R);
   D[0]=uint8(FMath::RoundToInt(C.Z));D[1]=uint8(FMath::RoundToInt(C.Y));D[2]=uint8(FMath::RoundToInt(C.X));D[3]=255;
  }
  T->GetPlatformData()->Mips[0].BulkData.Unlock();
  T->SRGB=false;T->Filter=TF_Bilinear;T->AddressX=TA_Clamp;T->AddressY=TA_Clamp;T->NeverStream=true;
  T->LODGroup=TEXTUREGROUP_ColorLookupTable;T->UpdateResource();
  return T;
 }

public:
 // False: the caller keeps its own plain tint.
 bool Load(UWorld* W,const FString& Base){
  if(Ready)return true;
  if(!W||FPlatformMisc::GetEnvironmentVariable(TEXT("RB_DARK_VISION"))==TEXT("0"))return false;
  TArray<uint8> Raw;
  if(!FFileHelper::LoadFileToArray(Raw,*(Base/TEXT("SpellFx/wizard_eye.raw")),FILEREAD_Silent)||Raw.Num()!=32*32*32*3){
   UE_LOG(LogTemp,Warning,TEXT("Reborn dark vision: no SpellFx/wizard_eye.raw, plain tint instead"));return false;
  }
  const bool Gentle=Setting(TEXT("RB_DARK_VISION_SOFT"),1.f)!=0.f;
  Table=TStrongObjectPtr<UTexture2D>(Build(Raw,FMath::Clamp(Setting(TEXT("RB_DARK_VISION_INPUT"),.45f),.05f,1.f),Gentle));
  auto* V=Table.IsValid()?W->SpawnActor<APostProcessVolume>():nullptr;
  if(!V)return false;
  V->bUnbound=true;V->Priority=20.f;V->BlendWeight=0.f;V->bEnabled=false;
  FPostProcessSettings& S=V->Settings;
  // On top of the everyday bias of AshenGrade.h.
  S.bOverride_AutoExposureBias=true;
  S.AutoExposureBias=Setting(TEXT("RB_LOOK_EXPOSURE"),-.5f)+Setting(TEXT("RB_DARK_VISION_EXPOSURE"),Gentle?1.f:1.3f);
  if(Gentle){
   // The corridor of Dark Vision (AshenGrade.h) forbids this to the bare eye.
   S.bOverride_AutoExposureMinBrightness=true;S.AutoExposureMinBrightness=Setting(TEXT("RB_DARK_VISION_MIN"),-4.5f);
   S.bOverride_BloomIntensity=true;S.BloomIntensity=Setting(TEXT("RB_DARK_VISION_BLOOM"),.2f);
   S.bOverride_LocalExposureHighlightContrastScale=true;S.LocalExposureHighlightContrastScale=.5f;
  }
  S.bOverride_ColorGradingLUT=true;S.ColorGradingLUT=Table.Get();
  S.bOverride_ColorGradingIntensity=true;S.ColorGradingIntensity=FMath::Clamp(Setting(TEXT("RB_DARK_VISION_LUT"),1.f),0.f,1.f);
  S.bOverride_FilmGrainIntensity=true;S.FilmGrainIntensity=0.f;
  if(auto* Cube=LoadObject<UTextureCube>(nullptr,TEXT("/Engine/EngineResources/GrayLightTextureCube.GrayLightTextureCube"),nullptr,LOAD_NoWarn)){
   S.bOverride_AmbientCubemapIntensity=true;S.AmbientCubemapIntensity=Setting(TEXT("RB_DARK_VISION_AMBIENT"),.08f);
   S.bOverride_AmbientCubemapTint=true;S.AmbientCubemapTint=FLinearColor::White;
   S.AmbientCubemap=Cube;
  }
  Volume=V;Ready=true;
  UE_LOG(LogTemp,Display,TEXT("Reborn dark vision: ready ambient=%d"),S.AmbientCubemap?1:0);
  return true;
 }
 bool IsReady() const{return Ready;}
 // SF01 header word: fade 0..255, seconds left, bit 16 spell on, bit 17 known.
 void Accept(uint32 Word){
  Target=Word&(1u<<17)?float(Word&255u)/255.f:0.f;
  const bool On=(Word&(1u<<16))!=0&&(Word&(1u<<17))!=0;
  if(On!=Told){Told=On;UE_LOG(LogTemp,Display,TEXT("Reborn dark vision: %s left=%us"),On?TEXT("on"):TEXT("off"),(Word>>8)&255u);}
 }
 bool Busy() const{return Weight>0.f||Target>0.f;}
 void Reset(){Weight=Target=0.f;Told=false;Apply();}
 // Source steps its fade 60 times a second or less; this only takes the edges off.
 void Tick(float Dt){Weight=FMath::FInterpConstantTo(Weight,Target,Dt,4.f);Apply();}
 void Apply(){
  if(auto* V=Volume.Get()){V->BlendWeight=Weight*Weight*(3.f-2.f*Weight);V->bEnabled=Weight>0.f;}
 }
 void Destroy(){Table.Reset();Ready=false;Weight=Target=0.f;}
};

} // namespace Ashen
