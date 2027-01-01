#pragma once

#include "CoreMinimal.h"
#include "Engine/Engine.h"
#include "Engine/GameViewportClient.h"
#include "Engine/Texture2D.h"
#include "Fonts/FontMeasure.h"
#include "Framework/Application/SlateApplication.h"
#include "ImageUtils.h"
#include "Misc/Paths.h"
#include "Rendering/DrawElements.h"
#include "Styling/CoreStyle.h"
#include "UObject/StrongObjectPtr.h"
#include "Widgets/SLeafWidget.h"
#include "AshenUiLayout.h"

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

class FHud;
class SAshenHud : public SLeafWidget {
public:
 SLATE_BEGIN_ARGS(SAshenHud){}
 SLATE_END_ARGS()
 void Construct(const FArguments&,const FHud* In){Owner=In;SetCanTick(false);}
 virtual FVector2D ComputeDesiredSize(float) const override{return FVector2D(64.,64.);}
 virtual int32 OnPaint(const FPaintArgs&,const FGeometry& G,const FSlateRect&,FSlateWindowElementList& Out,
  int32 Layer,const FWidgetStyle&,bool) const override;
 const FHud* Owner=nullptr;
};

// Redesigned in-game HUD on Slate (z-order 103):
// Original Dark Messiah vertical glass vials (life + adrenaline on bottom-left,
// mana on bottom-right), gentle auto-fade when full/idle, low-HP crimson pulse
// + hurt flash, fallback weapon name and an atmospheric gothic death screen.
// Driven by FUiLayout so nothing enters the reserved subtitle lane.
// RB_HUD=0 disables it; RB_UI_AUTOHIDE=0 keeps full vitals permanently visible.
class FHud {
 friend class SAshenHud;
 static constexpr double IdleHoldSec=3.5;

 FHudState State;
 FString Weapon;
 bool Created=false,Enabled=true,Visible=false;
 float PrevHealth=0.f,PrevMana=0.f,PrevStam=0.f;
 bool PrevHealthKnown=false,PrevManaKnown=false,PrevStamKnown=false;
 double HealthChangedAt=-10.,ManaChangedAt=-10.,StamChangedAt=-10.;
 double FlashStart=-10.,DeathStart=-10.,LastUpdate=0.;
 bool WasDead=false;
 float HealthAlpha=0.f,ManaAlpha=0.f,StamAlpha=0.f,DeathAlpha=0.f;

 TSharedPtr<SAshenHud> Widget;
 TStrongObjectPtr<UTexture2D> FlashTexture,BarsTexture;
 FSlateBrush FlashBrush,BarsBaseBrush;
 // UV regions in BarsTexture (256x320 strip from Private/Hud/ui_bars.png).
 FBox2f UvTallEmpty,UvLife,UvMana,UvAdrenEmpty,UvAdren,UvLifeLow;
 bool HasBarArt=false;

 static double NowSec(){return FPlatformTime::Seconds();}

 void LoadBarArt(const FString& Base){
  if(Base.IsEmpty())return;
  const FString StripPath=Base/TEXT("Hud/ui_bars.png");
  if(FPaths::FileExists(StripPath)){
   if(UTexture2D* Tex=FImageUtils::ImportFileAsTexture2D(StripPath)){
    if(Tex->GetSizeX()==256&&Tex->GetSizeY()==320){
     BarsTexture=TStrongObjectPtr<UTexture2D>(Tex);
     BarsBaseBrush.SetResourceObject(Tex);
     BarsBaseBrush.DrawAs=ESlateBrushDrawType::Image;
     BarsBaseBrush.Tiling=ESlateBrushTileType::NoTile;
     auto Uv=[](float X,float Y,float W,float H){
      return FBox2f(FVector2f(X/256.f,Y/320.f),FVector2f((X+W)/256.f,(Y+H)/320.f));
     };
     UvTallEmpty=Uv(0,0,44,314);
     UvLife=Uv(48,0,44,314);
     UvMana=Uv(96,0,44,314);
     UvAdrenEmpty=Uv(144,0,21,251);
     UvAdren=Uv(176,0,21,251);
     UvLifeLow=Uv(208,0,44,314);
     HasBarArt=true;
     return;
    }
   }
  }
  // Fallback to Private/Hud/T_gui.png (already in repo Private/Hud, 1024x1024).
  const FString GuiPath=Base/TEXT("Hud/T_gui.png");
  if(FPaths::FileExists(GuiPath)){
   if(UTexture2D* Tex=FImageUtils::ImportFileAsTexture2D(GuiPath)){
    if(Tex->GetSizeX()==1024&&Tex->GetSizeY()==1024){
     BarsTexture=TStrongObjectPtr<UTexture2D>(Tex);
     BarsBaseBrush.SetResourceObject(Tex);
     BarsBaseBrush.DrawAs=ESlateBrushDrawType::Image;
     BarsBaseBrush.Tiling=ESlateBrushTileType::NoTile;
     auto Uv=[](float X,float Y,float W,float H){
      return FBox2f(FVector2f(X/1024.f,Y/1024.f),FVector2f((X+W)/1024.f,(Y+H)/1024.f));
     };
     UvTallEmpty=Uv(980,2,22,155);
     UvLife=Uv(846,2,22,155);
     UvMana=Uv(916,2,22,155);
     UvAdrenEmpty=Uv(756,2,12,124);
     UvAdren=Uv(737,2,12,124);
     UvLifeLow=Uv(892,2,22,155);
     HasBarArt=true;
    }
   }
  }
 }

public:
 bool IsEnabled() const{return Enabled;}
 void Create(const FString& Base=FString()){
  if(Created)return;
  Created=true;
  Enabled=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_HUD"))!=TEXT("0");
  if(!Enabled||!GEngine||!GEngine->GameViewport)return;
  FUiFont::Init(Base);
  LoadBarArt(Base);
  if(UTexture2D* Tex=LoadObject<UTexture2D>(nullptr,
      TEXT("/Game/Hud/T_almost_dead.T_almost_dead"),nullptr,LOAD_NoWarn|LOAD_NoRedirects)){
   FlashTexture=TStrongObjectPtr<UTexture2D>(Tex);
   FlashBrush.SetResourceObject(Tex);
   FlashBrush.ImageSize=FVector2D(float(Tex->GetSizeX()),float(Tex->GetSizeY()));
   FlashBrush.DrawAs=ESlateBrushDrawType::Image;
   FlashBrush.Tiling=ESlateBrushTileType::NoTile;
  }
  SAssignNew(Widget,SAshenHud,this).Visibility(EVisibility::Collapsed);
  GEngine->GameViewport->AddViewportWidgetContent(Widget.ToSharedRef(),103);
  UE_LOG(LogTemp,Display,TEXT("Reborn HUD ready texture=%d barArt=%d scale=%.2f autohide=%d"),
   FlashTexture.IsValid()?1:0,HasBarArt?1:0,FUiConfig::UserScale(),FUiConfig::AutoHide()?1:0);
 }
 void Destroy(){
  if(Widget.IsValid()){
   Widget->Owner=nullptr;
   if(GEngine&&GEngine->GameViewport)GEngine->GameViewport->RemoveViewportWidgetContent(Widget.ToSharedRef());
  }
  Widget.Reset();FlashTexture.Reset();BarsTexture.Reset();HasBarArt=false;Created=false;
 }
 void Reset(){
  State=FHudState();Weapon.Empty();
  PrevHealthKnown=PrevManaKnown=PrevStamKnown=false;
  HealthChangedAt=ManaChangedAt=StamChangedAt=-10.;
  FlashStart=DeathStart=-10.;WasDead=false;
  HealthAlpha=ManaAlpha=StamAlpha=DeathAlpha=0.f;
 }
 // A fresh HP01 sample. A health drop arms the red flash; any value change wakes its vial.
 void SetState(const FHudState& Next){
  const double Now=NowSec();
  if(Next.HealthKnown()){
   if(PrevHealthKnown&&Next.Health<PrevHealth-0.01f&&!Next.Dead())FlashStart=Now;
   if(!PrevHealthKnown||FMath::Abs(Next.Health-PrevHealth)>0.1f)HealthChangedAt=Now;
   PrevHealth=Next.Health;PrevHealthKnown=true;
  }else PrevHealthKnown=false;
  if(Next.ManaKnown()){
   if(!PrevManaKnown||FMath::Abs(Next.Mana-PrevMana)>0.1f)ManaChangedAt=Now;
   PrevMana=Next.Mana;PrevManaKnown=true;
  }else PrevManaKnown=false;
  if(Next.StaminaKnown()){
   if(!PrevStamKnown||FMath::Abs(Next.Stamina-PrevStam)>0.1f)StamChangedAt=Now;
   PrevStam=Next.Stamina;PrevStamKnown=true;
  }else PrevStamKnown=false;
  if(Next.Dead()&&!WasDead)DeathStart=Now;
  WasDead=Next.Dead();
  State=Next;
 }
 void SetWeapon(const FString& Name){Weapon=Name;}
 const FHudState& CurrentState() const{return State;}

 // GameplayVisible is the caller's live-play context: false in pause, film,
 // loading, unsupported and no-signal states, so the HUD never covers them.
 void Update(bool GameplayVisible){
  if(!Widget.IsValid())return;
  const double Now=NowSec();
  const float Dt=LastUpdate>0.?float(FMath::Clamp(Now-LastUpdate,0.,0.1)):0.016f;
  LastUpdate=Now;
  const bool AnyBar=State.HealthKnown()||State.ManaKnown()||State.StaminaKnown();
  const bool Show=Enabled&&GameplayVisible&&(AnyBar||State.Dead()||!Weapon.IsEmpty());
  Visible=Show;
  Widget->SetVisibility(Show?EVisibility::HitTestInvisible:EVisibility::Collapsed);
  if(!Show)return;

  const bool Auto=FUiConfig::AutoHide();
  auto Step=[Dt](float& A,bool Want){
   A=FMath::Clamp(A+Dt*(Want?6.f:-1.5f),0.f,1.f);
  };
  const bool WantHp=State.HealthKnown()&&!State.Dead()&&
   (!Auto||State.Health<State.MaxHealth-0.5f||(Now-HealthChangedAt<IdleHoldSec));
  const bool WantMana=State.ManaKnown()&&!State.Dead()&&
   (!Auto||State.Mana<State.MaxMana-0.5f||(Now-ManaChangedAt<IdleHoldSec));
  const bool WantStam=State.StaminaKnown()&&!State.Dead()&&
   (!Auto||(State.Stamina>0.5f&&State.Stamina<State.MaxStamina-0.5f)||(Now-StamChangedAt<IdleHoldSec));
  Step(HealthAlpha,WantHp);
  Step(ManaAlpha,WantMana);
  Step(StamAlpha,WantStam);
  DeathAlpha=State.Dead()?FMath::Clamp(DeathAlpha+Dt*2.8f,0.f,1.f):0.f;
  Widget->Invalidate(EInvalidateWidgetReason::Paint);
 }
};

inline int32 SAshenHud::OnPaint(const FPaintArgs&,const FGeometry& G,const FSlateRect&,
  FSlateWindowElementList& Out,int32 Layer,const FWidgetStyle&,bool) const{
 const FHud* H=Owner;
 if(!H||!H->Visible)return Layer;
 const FVector2D Size=G.GetLocalSize();
 if(Size.X<64.||Size.Y<64.)return Layer;
 const FUiLayout L=FUiLayout::Compute(Size);
 const float U=L.U;
 const FSlateBrush* White=FCoreStyle::Get().GetBrush("WhiteBrush");
 const auto Measure=FSlateApplication::Get().GetRenderer()->GetFontMeasureService();
 const double Now=FHud::NowSec();

 auto Box=[&](const FVector2D& At,const FVector2D& Extent,const FSlateBrush* Brush,const FLinearColor& Tint){
  if(Extent.X<=0.||Extent.Y<=0.||Tint.A<=0.002f)return;
  FSlateDrawElement::MakeBox(Out,Layer,G.ToPaintGeometry(FVector2f(Extent),FSlateLayoutTransform(FVector2f(At))),
   Brush,ESlateDrawEffect::None,Tint);
 };
 auto DrawText=[&](const FString& S,FVector2D At,float Pt1440,float Align,const FLinearColor& Tint,bool Bold=false){
  if(S.IsEmpty()||Tint.A<=0.002f)return;
  const FSlateFontInfo Font=FUiFont::Get(Pt1440,U,Bold);
  const FVector2D Ext(Measure->Measure(S,Font));
  At.X-=Ext.X*Align;
  const float Sh=FMath::Max(1.f,1.4f*U);
  FSlateDrawElement::MakeText(Out,Layer,G.ToPaintGeometry(FVector2f(Ext),FSlateLayoutTransform(FVector2f(At)+FVector2f(Sh,Sh))),
   S,Font,ESlateDrawEffect::None,FUiPalette::Shadow(0.92f*Tint.A));
  FSlateDrawElement::MakeText(Out,Layer+1,G.ToPaintGeometry(FVector2f(Ext),FSlateLayoutTransform(FVector2f(At))),
   S,Font,ESlateDrawEffect::None,Tint);
 };

 // 1. Hurt flash and subtle low-HP crimson edge vignette.
 const double FlashAge=Now-H->FlashStart;
 const float HitAlpha=(FlashAge>=0.&&FlashAge<0.45)?float(0.32*(1.-FlashAge/0.45)):0.f;
 const bool LowHp=H->State.HealthKnown()&&!H->State.Dead()&&H->State.HealthFraction()<0.30f;
 const float LowPulse=LowHp?(0.15f+0.08f*(0.5f+0.5f*FMath::Sin(float(FMath::Fmod(Now,1000.))*3.5f))):0.f;
 const float VigAlpha=FMath::Max(HitAlpha,LowPulse);
 if(VigAlpha>0.003f){
  if(H->FlashTexture.IsValid())Box(FVector2D::ZeroVector,Size,&H->FlashBrush,FLinearColor(1.f,1.f,1.f,VigAlpha));
  else Box(FVector2D::ZeroVector,Size,White,FUiPalette::Danger(VigAlpha*0.55f));
  ++Layer;
 }

 // Helper to draw one vertical gothic glass vial (original art or clean fallback).
 auto DrawVial=[&](const FBox2D& Rect,float Frac,float Alpha,const FBox2f& EmptyUv,const FBox2f& FillUv,
                   const FLinearColor& FallbackFill,bool PulseLow=false){
  if(Alpha<=0.005f)return;
  const FVector2D Pos=Rect.Min,Ext=Rect.GetSize();
  const float Clamped=FMath::Clamp(Frac,0.f,1.f);
  if(H->HasBarArt&&H->BarsTexture.IsValid()){
   FSlateBrush EmptyB=H->BarsBaseBrush;
   EmptyB.ImageSize=Ext;
   EmptyB.SetUVRegion(EmptyUv);
   Box(Pos,Ext,&EmptyB,FLinearColor(1.f,1.f,1.f,0.88f*Alpha));
   if(Clamped>0.003f){
    const double FillH=Ext.Y*Clamped;
    const double FillY=Rect.Max.Y-FillH;
    const FBox2f ActiveUv=PulseLow?H->UvLifeLow:FillUv;
    const float V0=ActiveUv.Min.Y+(ActiveUv.Max.Y-ActiveUv.Min.Y)*(1.f-Clamped);
    FSlateBrush FillB=H->BarsBaseBrush;
    FillB.ImageSize=FVector2D(Ext.X,FillH);
    FillB.SetUVRegion(FBox2f(FVector2f(ActiveUv.Min.X,V0),FVector2f(ActiveUv.Max.X,ActiveUv.Max.Y)));
    const float Pulse=PulseLow?(0.82f+0.18f*FMath::Sin(float(FMath::Fmod(Now,1000.))*5.f)):1.f;
    Box(FVector2D(Pos.X,FillY),FVector2D(Ext.X,FillH),&FillB,FLinearColor(Pulse,Pulse,Pulse,0.96f*Alpha));
    // Crisp subtle liquid meniscus line.
    if(Clamped<0.99f)Box(FVector2D(Pos.X+2.*U,FillY),FVector2D(FMath::Max(2.,Ext.X-4.*U),FMath::Max(1.,1.5*U)),
     White,FUiPalette::Text(0.45f*Alpha));
   }
  }else{
   const double B=FMath::Max(1.,1.5*U);
   Box(Pos-FVector2D(B,B),Ext+FVector2D(B,B)*2.,White,FUiPalette::Gold(0.45f*Alpha));
   Box(Pos,Ext,White,FUiPalette::Bg(0.78f*Alpha));
   if(Clamped>0.003f){
    const double FillH=Ext.Y*Clamped;
    Box(FVector2D(Pos.X,Rect.Max.Y-FillH),FVector2D(Ext.X,FillH),White,
     FLinearColor(FallbackFill.R,FallbackFill.G,FallbackFill.B,0.95f*Alpha));
   }
  }
 };

 // 2. Bottom-left: Life + Adrenaline vials (no heavy box, no redundant text labels).
 if(!H->State.Dead()){
  if(H->State.HealthKnown()&&H->HealthAlpha>0.005f){
   DrawVial(L.LifeTubeRect,H->State.HealthFraction(),H->HealthAlpha,H->UvTallEmpty,H->UvLife,
    LowHp?FUiPalette::DangerBright():FUiPalette::Danger(),LowHp);
   const FLinearColor NumCol=LowHp?FUiPalette::DangerBright(H->HealthAlpha):FUiPalette::Text(H->HealthAlpha);
   DrawText(FString::FromInt(FMath::RoundToInt(H->State.Health)),
    FVector2D(L.LifeTubeRect.GetCenter().X,L.LifeNumberY),15.f,0.5f,NumCol,true);
  }
  if(H->State.StaminaKnown()&&H->StamAlpha>0.005f){
   DrawVial(L.AdrenTubeRect,H->State.StaminaFraction(),H->StamAlpha,H->UvAdrenEmpty,H->UvAdren,
    FUiPalette::Gold());
  }
  // 3. Bottom-right: Mana vial.
  if(H->State.ManaKnown()&&H->ManaAlpha>0.005f){
   DrawVial(L.ManaTubeRect,H->State.ManaFraction(),H->ManaAlpha,H->UvTallEmpty,H->UvMana,
    FUiPalette::Mana());
   DrawText(FString::FromInt(FMath::RoundToInt(H->State.Mana)),
    FVector2D(L.ManaTubeRect.GetCenter().X,L.ManaNumberY),15.f,0.5f,FUiPalette::Text(H->ManaAlpha),true);
  }
  // 4. Fallback weapon name only when Inventory does not own icons.
  if(!H->Weapon.IsEmpty()){
   DrawText(H->Weapon,FVector2D(L.WeaponIconRect.Min.X,L.WeaponIconRect.Max.Y-24.*U),14.f,0.f,FUiPalette::Text(0.88f));
  }
  Layer+=2;
 }

 // 5. Death screen: atmospheric dark veil + gothic rules, no heavy opaque box.
 if(H->State.Dead()&&H->DeathAlpha>0.005f){
  const float DA=H->DeathAlpha;
  Box(FVector2D::ZeroVector,Size,White,FUiPalette::Bg(0.84f*DA));
  if(H->FlashTexture.IsValid())Box(FVector2D::ZeroVector,Size,&H->FlashBrush,FLinearColor(0.85f,0.22f,0.18f,0.26f*DA));
  ++Layer;
  const double MidY=Size.Y*0.44;
  const double RuleW=280.*U,RuleH=FMath::Max(1.,1.5*U);
  Box(FVector2D(L.CenterX-RuleW*0.5,MidY-14.*U),FVector2D(RuleW,RuleH),White,FUiPalette::Gold(0.8f*DA));
  DrawText(TEXT("Nie żyjesz"),FVector2D(L.CenterX,MidY),38.f,0.5f,FUiPalette::DangerBright(DA),true);
  Box(FVector2D(L.CenterX-RuleW*0.5,MidY+66.*U),FVector2D(RuleW,RuleH),White,FUiPalette::Gold(0.8f*DA));
  DrawText(TEXT("F9  Wczytaj zapis     ·     Esc  Menu"),FVector2D(L.CenterX,MidY+84.*U),16.f,0.5f,
   FUiPalette::Text(0.95f*DA),false);
  Layer+=2;
 }
 return Layer;
}

} // namespace Ashen
