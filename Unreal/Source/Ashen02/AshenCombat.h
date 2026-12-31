#pragma once

#include "CoreMinimal.h"
#include "Engine/Engine.h"
#include "Engine/GameViewportClient.h"
#include "Engine/StaticMesh.h"
#include "Engine/StaticMeshActor.h"
#include "GameFramework/PlayerController.h"
#include "Framework/Application/SlateApplication.h"
#include "Serialization/JsonSerializer.h"
#include "Styling/CoreStyle.h"
#include "Widgets/Layout/SBorder.h"
#include "Widgets/SBoxPanel.h"
#include "Widgets/SCanvas.h"
#include "Widgets/Text/STextBlock.h"
#include "AshenUndead.h"
#include "AshenNpcAnimation.h"

namespace Ashen {

// UN02 target carried in the UN01 suffix slot (manual L00 only).
struct FCombatTargetData {
 bool Present=false;
 int32 Id=-1,Serial=-1;
 float X=0.f,Y=0.f,Z=0.f,Yaw=0.f;
 int32 Phase=0; // 0 = UN01 standing, 1 falling, 2 down, 3 impaled
};

// Real animation clips for manual L00, from the optional local manifest
// Private/L00Combat/clips.json. Every clip is optional: without one the
// undead falls back to a laid-flat base pose and the hands keep the
// existing Arms poses (and FViewAnimation morphs).
class FCombat {
 struct FClip {
  float Fps=12.f;
  TArray<TStrongObjectPtr<UStaticMesh>> Frames;
  bool Empty() const{return Frames.IsEmpty();}
 };
 TMap<FString,FClip> Clips;
 bool Loaded=false;

 bool HasTarget=false;
 int32 TargetId=-1,TargetSerial=-1,TargetPhase=0;
 FVector TargetSource=FVector::ZeroVector;
 float TargetYaw=0.f;
 double ClipStart=0.;
 FString ActiveClip;
 int32 LoggedPhase=-1;

 TWeakObjectPtr<AStaticMeshActor> HandsActor;
 FString PrevPose,HeroMode;
 double HeroStart=0.,HeroElapsed=0.,LastHandTick=0.,NpcElapsed=0.,LastNpcTick=0.;
 FVector PlayerSource=FVector::ZeroVector;
 float PlayerPitch=0.f,PlayerYaw=0.f;
 bool WeaponDrawn=true;
 uint32 HandsGeneration=MAX_uint32,HandsMap=MAX_uint32;

 TSharedPtr<SCanvas> MarkerRoot;
 SCanvas::FSlot* MarkerSlot=nullptr;
 SCanvas::FSlot* GlyphSlot=nullptr;
 TSharedPtr<SBorder> MarkerPanel;
 TSharedPtr<STextBlock> MarkerText,MarkerGlyph;
 FString ShownText;
 int32 ShownHandFrame=-1;

 static double NowSec(){return FPlatformTime::Seconds();}
 static FVector Game(float X,float Y,float Z){return FVector(X-1408.f,320.f-Y,Z+416.f)*2.54f;}
 const FClip* Clip(const TCHAR* Name) const{
  const FClip* Found=Clips.Find(Name);
  return Found&&!Found->Empty()?Found:nullptr;
 }
 int32 FrameAt(const FClip& C,double Elapsed,bool Loop) const{
  const int32 Index=int32(Elapsed*double(C.Fps));
  if(Loop)return ((Index%C.Frames.Num())+C.Frames.Num())%C.Frames.Num();
  return FMath::Clamp(Index,0,C.Frames.Num()-1);
 }
 enum class EAim : uint8 { Ready, NoWeapon, Above, TooFar, TooClose, OffAim };
 // One shared direction check for the impale clip and its screen advice:
 // distance 38-55, feet not above the target, yaw and downward pitch both
 // within about 9 degrees of the eye-to-aim line.
 EAim EvaluateImpale() const{
  if(!WeaponDrawn)return EAim::NoWeapon;
  if((PlayerSource.Z-70.f)-TargetSource.Z>30.f)return EAim::Above;
  const float Dist=FVector::Dist2D(PlayerSource,TargetSource);
  if(Dist>55.f)return EAim::TooFar;
  if(Dist<38.f)return EAim::TooClose;
  const float WantYaw=FMath::RadiansToDegrees(FMath::Atan2(TargetSource.Y-PlayerSource.Y,TargetSource.X-PlayerSource.X));
  float YawDelta=PlayerYaw-WantYaw;
  while(YawDelta>180.f)YawDelta-=360.f;
  while(YawDelta<-180.f)YawDelta+=360.f;
  const float WantPitch=FMath::RadiansToDegrees(FMath::Atan2(PlayerSource.Z-(TargetSource.Z+8.f),FMath::Max(Dist,1.f)));
  if(FMath::Abs(YawDelta)>9.f||PlayerPitch<5.f||FMath::Abs(PlayerPitch-WantPitch)>9.f)return EAim::OffAim;
  return EAim::Ready;
 }
 void PlaceNpc(FUndead& Undead){
  const TCHAR* Name=TargetPhase==1?TEXT("fall"):TargetPhase>=2?TEXT("down"):TEXT("idle");
  if(const FClip* C=Clip(Name)){
   if(ActiveClip!=Name){
    ActiveClip=Name;
    UE_LOG(LogTemp,Display,TEXT("Reborn combat clip=%s id=%d phase=%d"),Name,TargetId,TargetPhase);
   }
   Undead.SetMesh(C->Frames[FrameAt(*C,NpcElapsed,TargetPhase==0)].Get());
   Undead.PlaceClip(TargetSource,TargetYaw);
  }else if(TargetPhase>=1){
   ActiveClip=TEXT("fallback");
   Undead.PlaceFallback(TargetSource,TargetYaw);
  }else{
   ActiveClip=TEXT("base");
   Undead.RestoreBase();
   Undead.PlaceClip(TargetSource,TargetYaw);
  }
 }

public:
 void Load(const FString& Base){
  if(Loaded)return;
  Loaded=true;
  FString Text;
  if(!FFileHelper::LoadFileToString(Text,*(Base/TEXT("L00Combat/clips.json"))))return;
  TSharedPtr<FJsonObject> Root;
  if(!FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Text),Root)||!Root.IsValid())return;
  for(const TCHAR* Name:{TEXT("idle"),TEXT("fall"),TEXT("down"),TEXT("impale"),TEXT("walk"),TEXT("rest")}){
   const TSharedPtr<FJsonObject>* Object=nullptr;
   if(!Root->TryGetObjectField(Name,Object)||!Object||!Object->IsValid())continue;
   const TArray<TSharedPtr<FJsonValue>>* Frames=nullptr;
   if(!(*Object)->TryGetArrayField(TEXT("frames"),Frames)||!Frames)continue;
   FClip ClipData;
   double Fps=12.;
   if((*Object)->TryGetNumberField(TEXT("fps"),Fps))ClipData.Fps=float(FMath::Clamp(Fps,1.,60.));
   for(const auto& Item:*Frames){
    if(Item->Type!=EJson::String)continue;
    const FString Path=Item->AsString();
    if(!Path.StartsWith(TEXT("/Game/L00Combat/")))continue;
    if(UStaticMesh* Mesh=LoadObject<UStaticMesh>(nullptr,*Path,nullptr,LOAD_NoWarn|LOAD_NoRedirects))
     ClipData.Frames.Emplace(Mesh);
   }
   if(!ClipData.Frames.IsEmpty())Clips.Add(Name,MoveTemp(ClipData));
  }
  UE_LOG(LogTemp,Display,TEXT("Reborn combat clips=%d"),Clips.Num());
 }
 void Reset(){
  HasTarget=false;TargetId=-1;TargetSerial=-1;TargetPhase=0;LoggedPhase=-1;
  ActiveClip.Empty();HeroMode.Empty();PrevPose.Empty();ShownHandFrame=-1;
  if(MarkerPanel.IsValid())MarkerPanel->SetVisibility(EVisibility::Collapsed);
  if(MarkerGlyph.IsValid())MarkerGlyph->SetVisibility(EVisibility::Collapsed);
 }
 void Destroy(){
  Reset();
  if(MarkerRoot.IsValid()&&GEngine&&GEngine->GameViewport)
   GEngine->GameViewport->RemoveViewportWidgetContent(MarkerRoot.ToSharedRef());
  MarkerRoot.Reset();MarkerPanel.Reset();MarkerText.Reset();MarkerGlyph.Reset();
  MarkerSlot=nullptr;GlyphSlot=nullptr;
  Clips.Reset();
 }
 FString CurrentHandsPose() const{
  if(HeroMode.IsEmpty())return FString();
  const FClip* C=Clip(*HeroMode);
  if(!C)return FString();
  return C->Frames[FrameAt(*C,HeroElapsed,HeroMode!=TEXT("impale"))]->GetName();
 }
 bool HasActiveTarget() const{return HasTarget;}
 int32 CurrentTargetId() const{return HasTarget?TargetId:-1;}
 int32 CurrentTargetSerial() const{return HasTarget?TargetSerial:-1;}
 int32 CurrentTargetPhase() const{return HasTarget?TargetPhase:0;}
 FVector CurrentTargetSource() const{return TargetSource;}
 float CurrentTargetYaw() const{return TargetYaw;}
 bool SampleNpcFrames(UStaticMesh*& OutA,UStaticMesh*& OutB,float& OutAlpha,bool& OutFallback) const{
  OutA=nullptr;OutB=nullptr;OutAlpha=0.f;OutFallback=false;
  if(!HasTarget)return false;
  const TCHAR* Name=TargetPhase==1?TEXT("fall"):TargetPhase>=2?TEXT("down"):TEXT("idle");
  if(const FClip* C=Clip(Name)){
   AshenSampleClipFrames(C->Frames,C->Fps,NpcElapsed,TargetPhase==0,OutA,OutB,OutAlpha);
   return OutA!=nullptr;
  }
  OutFallback=(TargetPhase>=1);
  return false;
 }
 bool HasDownTarget() const{return HasTarget&&TargetPhase==2;}
 bool IsImpaling() const{return HeroMode==TEXT("impale");}
 bool IsHandsActive() const{return !HeroMode.IsEmpty();}
 FString TargetText() const{
  if(!HasTarget)return TEXT("null");
  return FString::Printf(TEXT("[%.1f,%.1f,%.1f]"),TargetSource.X,TargetSource.Y,TargetSource.Z);
 }
 void ApplyTarget(FUndead& Undead,const FCombatTargetData& S){
  if(!S.Present){
   if(HasTarget)UE_LOG(LogTemp,Display,TEXT("Reborn combat target removed id=%d"),TargetId);
   HasTarget=false;TargetPhase=0;ActiveClip.Empty();
   Undead.Reset();
   return;
  }
  const bool Changed=!HasTarget||TargetId!=S.Id||TargetSerial!=S.Serial||TargetPhase!=S.Phase;
  HasTarget=true;TargetId=S.Id;TargetSerial=S.Serial;TargetPhase=S.Phase;
  TargetSource=FVector(S.X,S.Y,S.Z);TargetYaw=S.Yaw;
  if(Changed){
   ClipStart=NowSec();NpcElapsed=0.;LastNpcTick=NowSec();ActiveClip.Empty();
   if(LoggedPhase!=S.Phase||Changed){
    LoggedPhase=S.Phase;
    UE_LOG(LogTemp,Display,TEXT("Reborn combat phase=%d id=%d serial=%d pos=(%.0f,%.0f,%.0f)"),
     S.Phase,S.Id,S.Serial,S.X,S.Y,S.Z);
   }
  }
  PlaceNpc(Undead);
 }
 void TickNpc(FUndead& Undead,bool Allowed,bool Film){
  if(!HasTarget)return;
  if(Film){Undead.HideActor();LastNpcTick=NowSec();return;}
  if(!Allowed){LastNpcTick=NowSec();return;}
  const double Now=NowSec();
  if(LastNpcTick>0.)NpcElapsed+=FMath::Clamp(Now-LastNpcTick,0.,.1);
  LastNpcTick=Now;
  PlaceNpc(Undead);
 }
 // Returns true when a combat clip owns the hands for this sample, so the
 // caller skips FViewAnimation; false keeps the existing Arms behaviour.
 bool ApplyHands(AStaticMeshActor* Hands,const FString& PoseName,const FVector& SourcePos,float Pitch,float Yaw,
                 uint32 Generation=MAX_uint32,uint32 MapId=MAX_uint32){
  HandsActor=Hands;PlayerSource=SourcePos;PlayerPitch=Pitch;PlayerYaw=Yaw;
  WeaponDrawn=Hands&&!Hands->IsHidden();
  const bool StrikeStart=PoseName.StartsWith(TEXT("ArmsStrike"))&&!PrevPose.StartsWith(TEXT("ArmsStrike"));
  const bool ContextChanged=Generation!=HandsGeneration||MapId!=HandsMap;
  HandsGeneration=Generation;HandsMap=MapId;
  PrevPose=PoseName;
  if(ContextChanged&&!HeroMode.IsEmpty()){
   // F9 or a map change must not keep writing the old generation's clip
   // frames between samples; the Wanted logic below restarts cleanly.
   HeroMode.Empty();ShownHandFrame=-1;HeroElapsed=0.;LastHandTick=NowSec();
  }
  if(HeroMode==TEXT("impale")){
   // After a confirmed impale (phase 3 or target gone) let the return
   // finish; anything else the player does interrupts the long clip.
   const bool Confirmed=!HasTarget||TargetPhase==3;
   const bool Interrupt=!Confirmed&&(ContextChanged||!WeaponDrawn
    ||PoseName.StartsWith(TEXT("ArmsKick"))||PoseName.StartsWith(TEXT("ArmsBlock"))||StrikeStart);
   if(!Interrupt)return true;
   HeroMode.Empty();ShownHandFrame=-1;HeroElapsed=0.;
   UE_LOG(LogTemp,Display,TEXT("Reborn combat impale interrupted pose=%s"),*PoseName);
   return false;
  }
  if(StrikeStart&&HasDownTarget()&&WeaponDrawn&&Clip(TEXT("impale"))&&EvaluateImpale()==EAim::Ready){
   HeroMode=TEXT("impale");HeroStart=NowSec();HeroElapsed=0.;LastHandTick=NowSec();ShownHandFrame=-1;
   UE_LOG(LogTemp,Display,TEXT("Reborn combat impale start dist=%.0f pitch=%.0f yaw=%.0f"),
    FVector::Dist2D(PlayerSource,TargetSource),Pitch,Yaw);
   return true;
  }
  const TCHAR* Wanted=PoseName.StartsWith(TEXT("ArmsIdle"))?TEXT("rest"):
   PoseName.StartsWith(TEXT("ArmsStep"))?TEXT("walk"):nullptr;
  if(Wanted&&Clip(Wanted)){
   if(HeroMode!=Wanted){HeroMode=Wanted;HeroStart=NowSec();HeroElapsed=0.;LastHandTick=NowSec();ShownHandFrame=-1;}
   return true;
  }
  HeroMode.Empty();ShownHandFrame=-1;
  return false;
 }
 void TickHands(bool Running=true){
  auto* Hands=HandsActor.Get();
  const double Now=NowSec();
  if(Running&&LastHandTick>0.)HeroElapsed+=FMath::Clamp(Now-LastHandTick,0.,.1);
  LastHandTick=Now;
  if(!Hands||HeroMode.IsEmpty()||!Running)return;
  const FClip* C=Clip(*HeroMode);
  if(!C){HeroMode.Empty();return;}
  const bool Loop=HeroMode!=TEXT("impale");
  const int32 Index=int32(HeroElapsed*double(C->Fps));
  if(!Loop&&Index>=C->Frames.Num()){HeroMode.Empty();ShownHandFrame=-1;return;}
  const int32 Frame=FrameAt(*C,HeroElapsed,Loop);
  ShownHandFrame=Frame;
  // Another clip may have written the mesh while this one was inactive,
  // so restore by actual mesh, not by the cached frame number.
  if(Hands->GetStaticMeshComponent()->GetStaticMesh()!=C->Frames[Frame].Get())
   Hands->GetStaticMeshComponent()->SetStaticMesh(C->Frames[Frame].Get());
 }
 void CreateMarker(){
  if(MarkerRoot.IsValid()||!GEngine||!GEngine->GameViewport)return;
  MarkerText=SNew(STextBlock).Text(FText::GetEmpty())
   .Font(FCoreStyle::GetDefaultFontStyle("Regular",12)).ColorAndOpacity(FLinearColor(0.92f,0.9f,0.84f));
  MarkerPanel=SNew(SBorder).BorderImage(FCoreStyle::Get().GetBrush("WhiteBrush"))
   .BorderBackgroundColor(FLinearColor(0.008f,0.01f,0.015f,0.78f)).Padding(FMargin(8,4))
   [MarkerText.ToSharedRef()];
  MarkerPanel->SetVisibility(EVisibility::Collapsed);
  MarkerGlyph=SNew(STextBlock).Text(FText::FromString(TEXT("◆")))
   .Font(FCoreStyle::GetDefaultFontStyle("Bold",13)).ColorAndOpacity(FLinearColor(0.98f,0.85f,0.45f))
   .ShadowOffset(FVector2D(1.f,1.f)).ShadowColorAndOpacity(FLinearColor(0.f,0.f,0.f,0.9f));
  MarkerGlyph->SetVisibility(EVisibility::Collapsed);
  MarkerRoot=SNew(SCanvas)
   +SCanvas::Slot().Expose(GlyphSlot).Position(FVector2D(-100.f,-100.f)).Size(FVector2D(18.f,18.f))
   [MarkerGlyph.ToSharedRef()]
   +SCanvas::Slot().Expose(MarkerSlot).Position(FVector2D(-300.f,-100.f)).Size(FVector2D(210.f,30.f))
   [MarkerPanel.ToSharedRef()];
  MarkerRoot->SetVisibility(EVisibility::HitTestInvisible);
  GEngine->GameViewport->AddViewportWidgetContent(MarkerRoot.ToSharedRef(),102);
 }
 // Screen marker on the down target at Source aim xyz+(0,0,8). In frame it
 // is a small glyph exactly on the target with the advice below it; off
 // frame (including behind) it becomes a discreet direction at the edge.
 // It only ever advises; success is never claimed here.
 void UpdateMarker(APlayerController* PC,bool Allowed){
  if(!MarkerPanel.IsValid()||!MarkerText.IsValid()||!MarkerGlyph.IsValid())return;
  auto HideAll=[this](){
   MarkerPanel->SetVisibility(EVisibility::Collapsed);
   MarkerGlyph->SetVisibility(EVisibility::Collapsed);
  };
  if(!PC||!Allowed||!HasDownTarget()){HideAll();return;}
  const FVector World=Game(TargetSource.X,TargetSource.Y,TargetSource.Z)+FVector(0.f,0.f,8.f*2.54f);
  FVector ViewLoc;FRotator ViewRot;
  PC->GetPlayerViewPoint(ViewLoc,ViewRot);
  const FVector ToTarget=World-ViewLoc;
  if(ToTarget.IsNearlyZero()){HideAll();return;}
  const FVector Dir=ToTarget.GetSafeNormal();
  const FVector Forward=ViewRot.Vector();
  const FVector Right=FVector::CrossProduct(FVector::UpVector,Forward).GetSafeNormal();
  const FVector Up=FVector::CrossProduct(Forward,Right).GetSafeNormal();
  const float CamForward=FVector::DotProduct(Dir,Forward);
  const float CamRight=FVector::DotProduct(Dir,Right);
  const float CamUp=FVector::DotProduct(Dir,Up);
  FVector2D ViewportPx(0.f,0.f);
  if(GEngine&&GEngine->GameViewport)GEngine->GameViewport->GetViewportSize(ViewportPx);
  if(ViewportPx.X<=0.f){HideAll();return;}
  // Convert viewport pixels into the marker root's own Slate units from
  // its real geometry, since DPI there need not match application scale.
  FVector2D LocalSize=MarkerRoot->GetCachedGeometry().GetLocalSize();
  if(LocalSize.X<=0.f){
   const float Scale=FSlateApplication::IsInitialized()
    ?FMath::Max(FSlateApplication::Get().GetApplicationScale(),0.01f):1.f;
   LocalSize=ViewportPx/Scale;
  }
  const FVector2D Viewport=LocalSize;
  const float ToLocal=Viewport.X/ViewportPx.X;
  auto SetText=[this](const FString& Text){
   if(Text!=ShownText){ShownText=Text;MarkerText->SetText(FText::FromString(Text));}
  };
  auto ShowEdge=[this,&Viewport,&SetText](const FString& Text,const FVector2D& Pos){
   MarkerGlyph->SetVisibility(EVisibility::Collapsed);
   SetText(Text);
   if(MarkerSlot)MarkerSlot->SetPosition(Pos-FVector2D(105.f,15.f));
   MarkerPanel->SetVisibility(EVisibility::HitTestInvisible);
  };
  FVector2D ScreenPx=FVector2D::ZeroVector;
  const bool Projected=CamForward>0.f&&PC->ProjectWorldLocationToScreen(World,ScreenPx,false);
  const FVector2D Screen=ScreenPx*ToLocal;
  const bool InFrame=Projected&&Screen.X>=12.f&&Screen.Y>=12.f&&Screen.X<=Viewport.X-12.f&&Screen.Y<=Viewport.Y-12.f;
  if(!InFrame){
   if(CamForward<=0.f){
    if(CamRight>.2f)ShowEdge(TEXT("Obróć się w prawo →"),FVector2D(Viewport.X-115.f,Viewport.Y*.5f));
    else if(CamRight<-.2f)ShowEdge(TEXT("Obróć się w lewo ←"),FVector2D(115.f,Viewport.Y*.5f));
    else ShowEdge(TEXT("Obróć się za siebie"),FVector2D(Viewport.X*.5f,40.f));
   }else if(CamUp<-.2f&&CamUp<=-FMath::Abs(CamRight)){
    ShowEdge(TEXT("Spójrz w dół ↓"),FVector2D(Viewport.X*.5f,Viewport.Y-24.f));
   }else if(CamUp>.2f&&CamUp>=FMath::Abs(CamRight)){
    ShowEdge(TEXT("Spójrz w górę ↑"),FVector2D(Viewport.X*.5f,24.f));
   }else if(CamRight>.2f){
    ShowEdge(TEXT("Spójrz w prawo →"),FVector2D(Viewport.X-115.f,Viewport.Y*.5f));
   }else{
    ShowEdge(TEXT("Spójrz w lewo ←"),FVector2D(115.f,Viewport.Y*.5f));
   }
   return;
  }
  FString Text;
  switch(EvaluateImpale()){
   case EAim::NoWeapon:Text=TEXT("Naciśnij 1 — wyciągnij broń");break;
   case EAim::Above:Text=TEXT("Zejdź na dół do powalonego");break;
   case EAim::TooFar:Text=TEXT("Podejdź bliżej do powalonego");break;
   case EAim::TooClose:Text=TEXT("Cofnij się od powalonego");break;
   case EAim::OffAim:Text=TEXT("Wyceluj w powalonego");break;
   default:Text=TEXT("Przytrzymaj LPM ~1 s");break;
  }
  SetText(Text);
  if(GlyphSlot)GlyphSlot->SetPosition(Screen-FVector2D(9.f,9.f));
  MarkerGlyph->SetVisibility(EVisibility::HitTestInvisible);
  if(MarkerSlot)MarkerSlot->SetPosition(FVector2D(
   FMath::Clamp(Screen.X,110.f,FMath::Max(Viewport.X-110.f,110.f))-105.f,
   FMath::Clamp(Screen.Y+22.f,16.f,FMath::Max(Viewport.Y-16.f,16.f))-15.f));
  MarkerPanel->SetVisibility(EVisibility::HitTestInvisible);
 }
};

} // namespace Ashen
