#pragma once

// Shared layout, scaling, palette and original DM font for all in-game UI
// modules (AshenHud.h, AshenInventory.h, AshenUse.h, AshenScenes.h).
//
// Design reference height is 1440 px (U = ViewportHeight / 1440 * RB_UI_SCALE).
// Every screen band is derived from ONE layout solver so the bottom-centre
// SubtitleRect is exclusively reserved for dialogue captions (up to 3 lines)
// and no HUD, belt, notice or use-prompt element can ever intersect it.
//
// Environment controls:
//  RB_UI_SCALE    float multiplier (default 1.0, clamped 0.65..1.75)
//  RB_UI_AUTOHIDE 0 disables idle fading of full vitals and inactive belt

#include "CoreMinimal.h"
#include "Engine/Engine.h"
#include "Engine/GameViewportClient.h"
#include "Fonts/CompositeFont.h"
#include "Fonts/SlateFontInfo.h"
#include "Framework/Application/SlateApplication.h"
#include "Misc/Paths.h"
#include "Styling/CoreStyle.h"
#include "Widgets/SWidget.h"

namespace Ashen {

struct FUiPalette {
 static FLinearColor Srgb(uint8 R,uint8 G,uint8 B,float A=1.f){
  FLinearColor C=FLinearColor::FromSRGBColor(FColor(R,G,B,255));
  C.A=A;return C;
 }
 // Shared palette with the redesigned menu.
 static FLinearColor Text(float A=1.f){return Srgb(0xE6,0xDC,0xC3,A);}        // #E6DCC3
 static FLinearColor Muted(float A=1.f){return Srgb(0x9C,0x92,0x7D,A);}       // #9C927D
 static FLinearColor Gold(float A=1.f){return Srgb(0xB8,0x92,0x3F,A);}        // #B8923F
 static FLinearColor Bg(float A=1.f){return Srgb(0x0D,0x0B,0x09,A);}          // #0D0B09
 static FLinearColor Danger(float A=1.f){return Srgb(0x8E,0x2A,0x1E,A);}      // #8E2A1E
 static FLinearColor DangerBright(float A=1.f){return Srgb(0xC2,0x3B,0x2B,A);}
 static FLinearColor Mana(float A=1.f){return Srgb(0x2B,0x6E,0x94,A);}
 static FLinearColor Shadow(float A=0.92f){return FLinearColor(0.f,0.f,0.f,A);}
};

struct FUiConfig {
 static float UserScale(){
  static bool Loaded=false;
  static float Value=1.f;
  if(!Loaded){
   Loaded=true;
   const FString Raw=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_UI_SCALE"));
   if(!Raw.IsEmpty()){
    const float Parsed=FCString::Atof(*Raw);
    if(FMath::IsFinite(Parsed)&&Parsed>0.01f)Value=FMath::Clamp(Parsed,0.65f,1.75f);
   }
  }
  return Value;
 }
 static bool AutoHide(){
  static bool Loaded=false;
  static bool Value=true;
  if(!Loaded){
   Loaded=true;
   Value=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_UI_AUTOHIDE"))!=TEXT("0");
  }
  return Value;
 }
 static FVector2D ViewportLocalSize(const TSharedPtr<SWidget>& Widget=nullptr){
  if(Widget.IsValid()){
   const FVector2D Local=Widget->GetCachedGeometry().GetLocalSize();
   if(Local.X>=64.&&Local.Y>=64.)return Local;
  }
  FVector2D Px(1280.,720.);
  if(GEngine&&GEngine->GameViewport)GEngine->GameViewport->GetViewportSize(Px);
  const float AppScale=FSlateApplication::IsInitialized()
   ?FMath::Max(FSlateApplication::Get().GetApplicationScale(),0.01f):1.f;
  return Px/AppScale;
 }
};

class FUiFont {
 static TSharedPtr<const FCompositeFont>& Store(){
  static TSharedPtr<const FCompositeFont> Font;
  return Font;
 }
public:
 static void Init(const FString& BaseDir){
  if(Store().IsValid())return;
  auto FindPair=[](const FString& Dir,FString& Reg,FString& Bold)->bool{
   if(Dir.IsEmpty())return false;
   const FString R=Dir/TEXT("DM.ttf");
   if(!FPaths::FileExists(R))return false;
   Reg=R;
   const FString B=Dir/TEXT("DMb.ttf");
   Bold=FPaths::FileExists(B)?B:R;
   return true;
  };
  FString Reg,Bold;
  const FString Host=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_HOST"));
  if(!FindPair(BaseDir/TEXT("Hud"),Reg,Bold)&&!FindPair(Host/TEXT("game/mm/resource"),Reg,Bold))return;
  TSharedRef<FStandaloneCompositeFont> Composite=MakeShared<FStandaloneCompositeFont>();
  Composite->DefaultTypeface.Fonts.Add(
   FTypefaceEntry(FName("Regular"),Reg,EFontHinting::Default,EFontLoadingPolicy::LazyLoad));
  Composite->DefaultTypeface.Fonts.Add(
   FTypefaceEntry(FName("Bold"),Bold,EFontHinting::Default,EFontLoadingPolicy::LazyLoad));
  Store()=Composite;
  UE_LOG(LogTemp,Display,TEXT("Reborn UIFONT loaded DM font from %s"),*Reg);
 }
 // PointsAt1440: point size authored for 2560x1440 (at 96 DPI, 14 pt ~= 19 px em,
 // 18 pt ~= 24 px em). Scales cleanly with FUiLayout::U.
 static FSlateFontInfo Get(float PointsAt1440,float U,bool Bold=false){
  const int32 Pt=FMath::Max(9,FMath::RoundToInt(PointsAt1440*U));
  if(Store().IsValid())return FSlateFontInfo(Store(),float(Pt),Bold?FName("Bold"):FName("Regular"));
  return FCoreStyle::GetDefaultFontStyle(Bold?"Bold":"Regular",Pt);
 }
};

struct FUiLayout {
 FVector2D Size=FVector2D(2560.,1440.);
 float U=1.f; // 1.0 at 1440p with RB_UI_SCALE=1

 double SafeLeft=28.,SafeRight=2532.,SafeTop=24.,SafeBottom=1416.,CenterX=1280.;
 double SafeWidth=2504.;

 // Reserved exclusively for dialogue subtitles (bottom centre, up to 3 lines).
 FBox2D SubtitleRect;
 // Quick belt strictly above SubtitleRect.
 FBox2D BeltRect;
 // Wheel picker / key notes / subtle belt hint strictly above BeltRect.
 FBox2D BeltNoteRect;
 // Hard vertical ceilings for world-space use prompt (E).
 double UseTextMaxBottom=1100.;
 double UseBracketMaxBottom=1280.;
 // Top-centre objective / skill-point notice anchor.
 double NoticesTopY=100.;

 // Bottom-left cluster: Life + Adrenaline vertical vials & active weapon slot.
 FBox2D LifeTubeRect,AdrenTubeRect,WeaponIconRect;
 double LifeNumberY=1392.;
 double LeftClusterMaxX=320.;

 // Bottom-right cluster: Mana vertical vial, active spell slot & stealth eye.
 FBox2D ManaTubeRect,SpellIconRect,StealthEyeRect;
 double ManaNumberY=1392.;
 double RightClusterMinX=2240.;

 // Safe bounds for objectives overlay (O), never touching belt or subtitles.
 FBox2D ObjectivesMaxRect;

 static FUiLayout Compute(const FVector2D& InSize){
  FUiLayout L;
  L.Size=InSize;
  const double W=FMath::Max(InSize.X,320.),H=FMath::Max(InSize.Y,200.);
  L.U=FMath::Clamp(float(H)/1440.f,0.45f,2.25f)*FUiConfig::UserScale();
  const double U=double(L.U);

  const double MarginX=28.*U,MarginY=24.*U;
  // Ergonomic ultrawide clamp: 16:9 and 16:10 use full width minus MarginX;
  // 21:9 pulls corners gently inward to max ~2.05 * H so vitals stay in view.
  L.SafeWidth=FMath::Min(W-2.*MarginX,H*2.05);
  L.SafeLeft=(W-L.SafeWidth)*0.5;
  L.SafeRight=L.SafeLeft+L.SafeWidth;
  L.SafeTop=MarginY;
  L.SafeBottom=H-MarginY;
  L.CenterX=W*0.5;

  // 1. Reserved subtitle lane at bottom centre (3 lines of 18pt DM font + padding).
  const double SubW=FMath::Min(940.*U,L.SafeWidth*0.46);
  const double SubH=124.*U;
  L.SubtitleRect=FBox2D(
   FVector2D(L.CenterX-SubW*0.5,L.SafeBottom-SubH),
   FVector2D(L.CenterX+SubW*0.5,L.SafeBottom));

  // 2. Quick belt strictly above SubtitleRect (original 959x171 aspect, ~58% scale).
  const double BeltW=FMath::Min(672.*U,L.SafeWidth*0.44);
  const double BeltH=BeltW*(171./959.);
  const double BeltBottom=L.SubtitleRect.Min.Y-14.*U;
  L.BeltRect=FBox2D(
   FVector2D(L.CenterX-BeltW*0.5,BeltBottom-BeltH),
   FVector2D(L.CenterX+BeltW*0.5,BeltBottom));

  // 3. Belt/wheel caption and key notes strictly above BeltRect.
  const double NoteH=34.*U;
  const double NoteBottom=L.BeltRect.Min.Y-8.*U;
  L.BeltNoteRect=FBox2D(
   FVector2D(L.SubtitleRect.Min.X,NoteBottom-NoteH),
   FVector2D(L.SubtitleRect.Max.X,NoteBottom));

  // 4. Hard ceilings for world-space use prompt (E).
  L.UseTextMaxBottom=L.BeltNoteRect.Min.Y-12.*U;
  L.UseBracketMaxBottom=L.SubtitleRect.Min.Y-10.*U;

  // 5. Top-centre notices.
  L.NoticesTopY=L.SafeTop+76.*U;

  // 6. Vertical gothic vials + compact weapon/spell slots in symmetric corners.
  const double TubeH=176.*U,TubeW=TubeH*(44./314.);
  const double AdrenH=140.*U,AdrenW=AdrenH*(21./251.);
  const double NumH=24.*U;
  const double IconW=76.*U,IconH=66.*U;

  L.LifeTubeRect=FBox2D(
   FVector2D(L.SafeLeft,L.SafeBottom-NumH-TubeH),
   FVector2D(L.SafeLeft+TubeW,L.SafeBottom-NumH));
  L.LifeNumberY=L.SafeBottom-NumH+2.*U;

  const double AdrenX=L.LifeTubeRect.Max.X+5.*U;
  L.AdrenTubeRect=FBox2D(
   FVector2D(AdrenX,L.SafeBottom-NumH-AdrenH),
   FVector2D(AdrenX+AdrenW,L.SafeBottom-NumH));

  const double WeaponX=L.AdrenTubeRect.Max.X+14.*U;
  L.WeaponIconRect=FBox2D(
   FVector2D(WeaponX,L.SafeBottom-IconH),
   FVector2D(WeaponX+IconW,L.SafeBottom));
  L.LeftClusterMaxX=FMath::Min(L.SubtitleRect.Min.X-24.*U,L.WeaponIconRect.Max.X+220.*U);

  L.ManaTubeRect=FBox2D(
   FVector2D(L.SafeRight-TubeW,L.SafeBottom-NumH-TubeH),
   FVector2D(L.SafeRight,L.SafeBottom-NumH));
  L.ManaNumberY=L.SafeBottom-NumH+2.*U;

  const double SpellRight=L.ManaTubeRect.Min.X-14.*U;
  L.SpellIconRect=FBox2D(
   FVector2D(SpellRight-IconW,L.SafeBottom-IconH),
   FVector2D(SpellRight,L.SafeBottom));
  L.RightClusterMinX=FMath::Max(L.SubtitleRect.Max.X+24.*U,L.SpellIconRect.Min.X-220.*U);

  const double EyeSize=60.*U;
  L.StealthEyeRect=FBox2D(
   FVector2D(L.SpellIconRect.Max.X-EyeSize,L.SpellIconRect.Min.Y-14.*U-EyeSize),
   FVector2D(L.SpellIconRect.Max.X,L.SpellIconRect.Min.Y-14.*U));

  // 7. Objectives safe area: strictly above BeltNoteRect.
  L.ObjectivesMaxRect=FBox2D(
   FVector2D(L.CenterX-L.SafeWidth*0.26,L.SafeTop+20.*U),
   FVector2D(L.CenterX+L.SafeWidth*0.26,FMath::Max(L.SafeTop+120.*U,L.BeltNoteRect.Min.Y-16.*U)));

  return L;
 }
};

} // namespace Ashen
