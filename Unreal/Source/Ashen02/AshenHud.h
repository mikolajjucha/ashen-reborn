#pragma once

#include "CoreMinimal.h"
#include "Engine/Engine.h"
#include "Engine/GameViewportClient.h"
#include "Engine/Texture2D.h"
#include "Brushes/SlateColorBrush.h"
#include "Framework/Application/SlateApplication.h"
#include "Styling/CoreStyle.h"
#include "Widgets/Layout/SBorder.h"
#include "Widgets/Layout/SBox.h"
#include "Widgets/Notifications/SProgressBar.h"
#include "Widgets/SBoxPanel.h"
#include "Widgets/SOverlay.h"
#include "Widgets/Text/STextBlock.h"

namespace Ashen {

// HP01 suffix sent by the Bridge plugin at the end of an AR03/AR04 datagram:
// <4sffffffI> health, max health, mana, max mana, stamina, max stamina,
// flags (1 health known, 2 mana known, 4 stamina known, 8 player dead).
// An element whose known flag is clear is never drawn.
struct FHudState {
 bool Present=false;
 float Health=0.f,MaxHealth=0.f,Mana=0.f,MaxMana=0.f,Stamina=0.f,MaxStamina=0.f;
 uint32 Flags=0;
 bool HealthKnown() const{return Present&&(Flags&1u)!=0&&MaxHealth>0.f;}
 bool ManaKnown() const{return Present&&(Flags&2u)!=0&&MaxMana>0.f;}
 bool StaminaKnown() const{return Present&&(Flags&4u)!=0&&MaxStamina>0.f;}
 bool Dead() const{return Present&&(Flags&8u)!=0;}
 static float Fraction(float Value,float Max){
  return Max>0.f?FMath::Clamp(Value/Max,0.f,1.f):0.f;
 }
 float HealthFraction() const{return Fraction(Health,MaxHealth);}
 float ManaFraction() const{return Fraction(Mana,MaxMana);}
 float StaminaFraction() const{return Fraction(Stamina,MaxStamina);}
};

inline constexpr int32 HudSuffixSize=32; // 4 + 6*4 + 4

// Decodes one HP01 suffix at At (Available bytes from At). False leaves Out
// untouched, so a malformed suffix never blanks the last good sample.
inline bool DecodeHudSuffix(const uint8* At,int32 Available,FHudState& Out){
 if(!At||Available<HudSuffixSize)return false;
 if(FMemory::Memcmp(At,"HP01",4)!=0)return false;
 FHudState Next;
 Next.Present=true;
 float* Values[]={&Next.Health,&Next.MaxHealth,&Next.Mana,&Next.MaxMana,&Next.Stamina,&Next.MaxStamina};
 for(int32 I=0;I<6;++I){
  FMemory::Memcpy(Values[I],At+4+I*4,4);
  if(!FMath::IsFinite(*Values[I])||FMath::Abs(*Values[I])>1000000.f)return false;
 }
 FMemory::Memcpy(&Next.Flags,At+28,4);
 if(Next.Flags&~15u)return false;
 if(((Next.Flags&1u)&&Next.MaxHealth<=0.f)||((Next.Flags&2u)&&Next.MaxMana<=0.f)||
    ((Next.Flags&4u)&&Next.MaxStamina<=0.f))return false;
 Out=Next;
 return true;
}

// Discreet in-game HUD on Slate (z-order 103, above the play notes at 101):
// health, mana and stamina/adrenaline bars, the current weapon, a short red
// flash when health drops and a death screen pointing at F9. It draws only
// data the HP01 suffix marks as known. RB_HUD=0 disables it entirely.
class FHud {
 FHudState State;
 FString Weapon;
 bool Created=false;
 bool Enabled=true;
 float PrevHealth=0.f;
 bool PrevHealthKnown=false;
 double FlashStart=-10.;
 float AppliedScale=0.f;
 int32 LastHp=INT_MIN,LastMaxHp=INT_MIN,LastMana=INT_MIN,LastMaxMana=INT_MIN,LastStam=INT_MIN,LastMaxStam=INT_MIN;
 FString LastWeaponShown;

 TSharedPtr<SOverlay> Root;
 TSharedPtr<SBorder> HurtFlash;
 TSharedPtr<SBorder> Panel;
 TSharedPtr<SVerticalBox> BarsBox;
 TSharedPtr<SBox> HealthBox,ManaBox,StaminaBox;
 TSharedPtr<SProgressBar> HealthBar,ManaBar,StaminaBar;
 TSharedPtr<STextBlock> HealthText,ManaText,StaminaText,WeaponText;
 TSharedPtr<SBorder> DeathPanel;
 TSharedPtr<STextBlock> DeathHeading,DeathDetails;
 TStrongObjectPtr<UTexture2D> FlashTexture;
 FSlateBrush FlashBrush;
 FProgressBarStyle BarStyle;

 static double NowSec(){return FPlatformTime::Seconds();}
 static TSharedPtr<STextBlock> MakeText(int32 Size,bool Bold=false){
  return SNew(STextBlock).Text(FText::GetEmpty())
   .Font(FCoreStyle::GetDefaultFontStyle(Bold?"Bold":"Regular",Size))
   .ColorAndOpacity(FLinearColor(0.92f,0.9f,0.84f))
   .ShadowOffset(FVector2D(1.f,1.f)).ShadowColorAndOpacity(FLinearColor(0.f,0.f,0.f,0.9f));
 }
 TSharedPtr<SProgressBar> MakeBar(const FLinearColor& Fill){
  TSharedPtr<SProgressBar> Bar;
  SAssignNew(Bar,SProgressBar).Style(&BarStyle).BarFillType(EProgressBarFillType::LeftToRight)
   .BarFillStyle(EProgressBarFillStyle::Scale).FillColorAndOpacity(Fill);
  return Bar;
 }
 void AddRow(TSharedPtr<STextBlock>& Label,TSharedPtr<SBox>& Box,
             TSharedPtr<SProgressBar>& Bar,const TCHAR* Name){
  Label=MakeText(11);
  Label->SetText(FText::FromString(Name));
  Box=SNew(SBox).WidthOverride(248.f).HeightOverride(11.f)[Bar.ToSharedRef()];
  BarsBox->AddSlot().AutoHeight().Padding(0.f,2.f)[Label.ToSharedRef()];
  BarsBox->AddSlot().AutoHeight().Padding(0.f,0.f,0.f,4.f)[Box.ToSharedRef()];
 }
 void ApplyScale(float Scale){
  if(FMath::Abs(Scale-AppliedScale)<0.01f)return;
  AppliedScale=Scale;
  const float Width=248.f*Scale,Height=11.f*Scale;
  for(TSharedPtr<SBox> Box:{HealthBox,ManaBox,StaminaBox})
   if(Box.IsValid()){Box->SetWidthOverride(Width);Box->SetHeightOverride(Height);}
  auto SetFont=[Scale](TSharedPtr<STextBlock> Text,int32 Base,bool Bold=false){
   if(Text.IsValid())Text->SetFont(FCoreStyle::GetDefaultFontStyle(Bold?"Bold":"Regular",
    FMath::Max(8,FMath::RoundToInt(float(Base)*Scale))));
  };
  SetFont(HealthText,11);SetFont(ManaText,11);SetFont(StaminaText,11);SetFont(WeaponText,12);
  SetFont(DeathHeading,30,true);SetFont(DeathDetails,14);
 }

public:
 bool IsEnabled() const{return Enabled;}
 void Create(){
  if(Created)return;
  Created=true;
  Enabled=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_HUD"))!=TEXT("0");
  if(!Enabled||!GEngine||!GEngine->GameViewport)return;
  BarStyle.BackgroundImage=FSlateColorBrush(FLinearColor(0.02f,0.02f,0.025f,0.85f));
  BarStyle.FillImage=FSlateColorBrush(FLinearColor::White);
  // Optional original hurt-overlay art exported to /Game/Hud; a flat red
  // brush is the fallback when the import has not run.
  if(UTexture2D* Tex=LoadObject<UTexture2D>(nullptr,
      TEXT("/Game/Hud/T_almost_dead.T_almost_dead"),nullptr,LOAD_NoWarn|LOAD_NoRedirects)){
   FlashTexture=TStrongObjectPtr<UTexture2D>(Tex);
   FlashBrush.SetResourceObject(Tex);
   FlashBrush.ImageSize=FVector2D(float(Tex->GetSizeX()),float(Tex->GetSizeY()));
   FlashBrush.DrawAs=ESlateBrushDrawType::Image;
   FlashBrush.Tiling=ESlateBrushTileType::NoTile;
  }
  HealthBar=MakeBar(FLinearColor(0.62f,0.1f,0.08f,0.95f));
  ManaBar=MakeBar(FLinearColor(0.15f,0.3f,0.62f,0.95f));
  StaminaBar=MakeBar(FLinearColor(0.75f,0.55f,0.16f,0.95f));
  HurtFlash=SNew(SBorder).Padding(0)[SNew(SBox)];
  if(FlashTexture.IsValid()){
   HurtFlash->SetBorderImage(&FlashBrush);
   HurtFlash->SetBorderBackgroundColor(FLinearColor(1.f,1.f,1.f,0.f));
  }else{
   HurtFlash->SetBorderImage(FCoreStyle::Get().GetBrush("WhiteBrush"));
   HurtFlash->SetBorderBackgroundColor(FLinearColor(0.55f,0.02f,0.01f,0.f));
  }
  HurtFlash->SetVisibility(EVisibility::Collapsed);
  BarsBox=SNew(SVerticalBox);
  AddRow(HealthText,HealthBox,HealthBar,TEXT("Życie"));
  AddRow(ManaText,ManaBox,ManaBar,TEXT("Mana"));
  AddRow(StaminaText,StaminaBox,StaminaBar,TEXT("Wytrzymałość"));
  Panel=SNew(SBorder).BorderImage(FCoreStyle::Get().GetBrush("WhiteBrush"))
   .BorderBackgroundColor(FLinearColor(0.008f,0.01f,0.015f,0.62f))
   .Padding(FMargin(10.f,7.f))[BarsBox.ToSharedRef()];
  WeaponText=MakeText(12);
  DeathHeading=MakeText(30,true);
  DeathHeading->SetText(FText::FromString(TEXT("Nie żyjesz")));
  DeathDetails=MakeText(14);
  DeathDetails->SetText(FText::FromString(TEXT("F9  Wczytaj zapis    Esc  Wyjdź")));
  DeathPanel=SNew(SBorder).BorderImage(FCoreStyle::Get().GetBrush("WhiteBrush"))
   .BorderBackgroundColor(FLinearColor(0.008f,0.01f,0.015f,0.88f)).Padding(32)
   [SNew(SVerticalBox)
    +SVerticalBox::Slot().AutoHeight().HAlign(HAlign_Center).Padding(0,0,0,9)[DeathHeading.ToSharedRef()]
    +SVerticalBox::Slot().AutoHeight().HAlign(HAlign_Center)[DeathDetails.ToSharedRef()]];
  DeathPanel->SetVisibility(EVisibility::Collapsed);
  Root=SNew(SOverlay)
   +SOverlay::Slot()[HurtFlash.ToSharedRef()]
   +SOverlay::Slot().HAlign(HAlign_Left).VAlign(VAlign_Bottom).Padding(22.f,0.f,0.f,20.f)
    [Panel.ToSharedRef()]
   +SOverlay::Slot().HAlign(HAlign_Right).VAlign(VAlign_Bottom).Padding(0.f,0.f,22.f,20.f)
    [WeaponText.ToSharedRef()]
   +SOverlay::Slot().HAlign(HAlign_Center).VAlign(VAlign_Center)[DeathPanel.ToSharedRef()];
  Root->SetVisibility(EVisibility::Collapsed);
  GEngine->GameViewport->AddViewportWidgetContent(Root.ToSharedRef(),103);
  UE_LOG(LogTemp,Display,TEXT("Reborn HUD ready texture=%d"),FlashTexture.IsValid()?1:0);
 }
 void Destroy(){
  if(Root.IsValid()&&GEngine&&GEngine->GameViewport)
   GEngine->GameViewport->RemoveViewportWidgetContent(Root.ToSharedRef());
  Root.Reset();FlashTexture.Reset();Created=false;
 }
 void Reset(){
  State=FHudState();Weapon.Empty();PrevHealthKnown=false;FlashStart=-10.;
  LastHp=LastMaxHp=LastMana=LastMaxMana=LastStam=LastMaxStam=INT_MIN;LastWeaponShown.Empty();
 }
 // A fresh HP01 sample. A health drop arms the red flash; healing never does.
 void SetState(const FHudState& Next){
  if(Next.HealthKnown()&&PrevHealthKnown&&Next.Health<PrevHealth-0.01f&&!Next.Dead())
   FlashStart=NowSec();
  State=Next;
  if(Next.HealthKnown()){PrevHealth=Next.Health;PrevHealthKnown=true;}
  else PrevHealthKnown=false;
 }
 void SetWeapon(const FString& Name){Weapon=Name;}
 const FHudState& CurrentState() const{return State;}

 // GameplayVisible is the caller's live-play context: false in pause, film,
 // loading, unsupported and no-signal states, so the HUD never covers them.
 void Update(bool GameplayVisible){
  if(!Root.IsValid())return;
  const bool AnyBar=State.HealthKnown()||State.ManaKnown()||State.StaminaKnown();
  const bool Show=Enabled&&GameplayVisible&&(AnyBar||State.Dead()||!Weapon.IsEmpty());
  Root->SetVisibility(Show?EVisibility::HitTestInvisible:EVisibility::Collapsed);
  if(!Show)return;
  // Scale from the real viewport height: the layout is authored at 720p
  // and grows to 3x at 2160p, clamped so small windows stay readable.
  FVector2D ViewportPx(1280.f,720.f);
  if(GEngine&&GEngine->GameViewport)GEngine->GameViewport->GetViewportSize(ViewportPx);
  FVector2D Local=Root->GetCachedGeometry().GetLocalSize();
  if(Local.Y<=0.f&&ViewportPx.Y>0.f){
   const float AppScale=FSlateApplication::IsInitialized()
    ?FMath::Max(FSlateApplication::Get().GetApplicationScale(),0.01f):1.f;
   Local=ViewportPx/AppScale;
  }
  if(Local.Y>0.f)ApplyScale(FMath::Clamp(Local.Y/720.f,0.8f,3.f));
  auto SetRow=[](TSharedPtr<SBox> Box,TSharedPtr<SProgressBar> Bar,
                 TSharedPtr<STextBlock> Text,bool Known,float Fraction,
                 const TCHAR* Name,int32 Cur,int32 Max,int32& LastCur,int32& LastMax,const FLinearColor& Fill){
   if(Box.IsValid())Box->SetVisibility(Known?EVisibility::HitTestInvisible:EVisibility::Collapsed);
   if(Text.IsValid()){
    Text->SetVisibility(Known?EVisibility::HitTestInvisible:EVisibility::Collapsed);
    if(Known&&(Cur!=LastCur||Max!=LastMax)){
     LastCur=Cur;LastMax=Max;
     Text->SetText(FText::FromString(FString::Printf(TEXT("%s  %d / %d"),Name,Cur,Max)));
    }
   }
   if(Bar.IsValid()&&Known){Bar->SetPercent(Fraction);Bar->SetFillColorAndOpacity(Fill);}
  };
  SetRow(HealthBox,HealthBar,HealthText,State.HealthKnown(),State.HealthFraction(),
   TEXT("Życie"),FMath::RoundToInt(State.Health),FMath::RoundToInt(State.MaxHealth),LastHp,LastMaxHp,
   State.HealthFraction()<0.3f?FLinearColor(0.85f,0.12f,0.08f,0.98f):FLinearColor(0.62f,0.1f,0.08f,0.95f));
  SetRow(ManaBox,ManaBar,ManaText,State.ManaKnown(),State.ManaFraction(),
   TEXT("Mana"),FMath::RoundToInt(State.Mana),FMath::RoundToInt(State.MaxMana),LastMana,LastMaxMana,
   FLinearColor(0.15f,0.3f,0.62f,0.95f));
  SetRow(StaminaBox,StaminaBar,StaminaText,State.StaminaKnown(),State.StaminaFraction(),
   TEXT("Wytrzymałość"),FMath::RoundToInt(State.Stamina),FMath::RoundToInt(State.MaxStamina),LastStam,LastMaxStam,
   FLinearColor(0.75f,0.55f,0.16f,0.95f));
  if(WeaponText.IsValid()){
   WeaponText->SetVisibility(Weapon.IsEmpty()?EVisibility::Collapsed:EVisibility::HitTestInvisible);
   if(!Weapon.IsEmpty()&&Weapon!=LastWeaponShown){LastWeaponShown=Weapon;WeaponText->SetText(FText::FromString(Weapon));}
  }
  if(DeathPanel.IsValid())
   DeathPanel->SetVisibility(State.Dead()?EVisibility::HitTestInvisible:EVisibility::Collapsed);
  if(HurtFlash.IsValid()){
   const double Age=NowSec()-FlashStart;
   const float Alpha=(Age>=0.&&Age<0.45)?float(0.32*(1.-Age/0.45)):0.f;
   HurtFlash->SetVisibility(Alpha>0.003f?EVisibility::HitTestInvisible:EVisibility::Collapsed);
   if(Alpha>0.003f)HurtFlash->SetBorderBackgroundColor(FlashTexture.IsValid()
    ?FLinearColor(1.f,1.f,1.f,Alpha):FLinearColor(0.55f,0.02f,0.01f,Alpha));
  }
 }
};

} // namespace Ashen
