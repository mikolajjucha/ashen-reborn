#pragma once

// What E would use now, objective and skill point notices, and the stealth eye.
// AshenInventory.h owns port 28024 and hands over the datagrams it does not know:
//  TG01 (176 bytes, Bridge/use_target.h) the game's own m_iTargetPossibleAction
//       and target, and the socket that takes an item from the inventory;
//  OB01 (552 bytes, Bridge/notices.h) objective names and skill points.
// The frame is the original corner_framer_*, the eye the original stealth_0*
// (Private/Hud/ui_use.png from Tools/ui_export.py; without it: plain lines).
// Positioned through FUiLayout so prompts never enter the belt or subtitle lane.
// RB_USE_HINT=0, RB_NOTICES=0 and RB_STEALTH=0 switch the three parts off.

#include "Components/PointLightComponent.h"
#include "CoreMinimal.h"
#include "AshenBackdrop.h"
#include "Engine/Engine.h"
#include "Engine/GameViewportClient.h"
#include "Engine/Texture2D.h"
#include "Engine/World.h"
#include "Fonts/FontMeasure.h"
#include "Framework/Application/SlateApplication.h"
#include "GameFramework/PlayerController.h"
#include "ImageUtils.h"
#include "Misc/Paths.h"
#include "Rendering/DrawElements.h"
#include "Styling/CoreStyle.h"
#include "UObject/StrongObjectPtr.h"
#include "Widgets/SLeafWidget.h"
#include "AshenGoals.h"
#include "AshenUiLayout.h"

namespace Ashen {

struct FUseTarget {
 enum : uint32 {Known=1,Dead=2,Away=4,Eye=8,Box=16,Socket=32,Ray=64,Hull=128,Stealth=256};
 uint32 Seq=0,Flags=0,Model=0,Key=0;
 int32 Action=0,Id=0,SocketId=0;
 float Stealthy=0.f;
 FVector Lo=FVector::ZeroVector,Hi=FVector::ZeroVector,SocketLo=FVector::ZeroVector,SocketHi=FVector::ZeroVector;
 FString Type,Name;
 static uint32 U32(const uint8* Raw,int32 O){return uint32(Raw[O])|uint32(Raw[O+1])<<8|uint32(Raw[O+2])<<16|uint32(Raw[O+3])<<24;}
 static float F32(const uint8* Raw,int32 O){const uint32 V=U32(Raw,O);float F;FMemory::Memcpy(&F,&V,4);return F;}
 static FString Chars(const uint8* Raw,int32 O,int32 N){
  FString S;
  for(int32 I=0;I<N&&Raw[O+I];++I)S.AppendChar(Raw[O+I]>=32&&Raw[O+I]<127?TCHAR(Raw[O+I]):TEXT('?'));
  return S;
 }
 static bool Decode(const uint8* Raw,int32 N,FUseTarget& Out){
  if(N!=176||FMemory::Memcmp(Raw,"TG01",4)!=0)return false;
  FUseTarget T;
  T.Seq=U32(Raw,4);T.Flags=U32(Raw,12);T.Action=int32(U32(Raw,16));T.Id=int32(U32(Raw,20));T.Model=U32(Raw,28);
  T.Stealthy=F32(Raw,36);T.SocketId=int32(U32(Raw,88));T.Key=U32(Raw,92);
  auto Vec=[Raw](int32 O){return FVector(F32(Raw,O),F32(Raw,O+4),F32(Raw,O+8));};
  T.Lo=Vec(64);T.Hi=Vec(76);T.SocketLo=Vec(96);T.SocketHi=Vec(108);
  if(T.Flags&~511u||!FMath::IsFinite(T.Stealthy))return false;
  for(const FVector& V:{T.Lo,T.Hi,T.SocketLo,T.SocketHi})if(V.ContainsNaN()||V.GetAbsMax()>1e6)return false;
  T.Type=Chars(Raw,120,24);T.Name=Chars(Raw,144,32);
  Out=MoveTemp(T);return true;
 }
};

struct FObjectives {
 uint32 Seq=0;int32 Points=0;
 TMap<FString,bool> Names; // name, finished
 static bool Decode(const uint8* Raw,int32 N,FObjectives& Out){
  if(N!=552||FMemory::Memcmp(Raw,"OB01",4)!=0)return false;
  FObjectives O;
  O.Seq=FUseTarget::U32(Raw,4);O.Points=int32(FUseTarget::U32(Raw,12));
  const int32 Count[2]={int32(FUseTarget::U32(Raw,16)),int32(FUseTarget::U32(Raw,20))};
  for(int32 List=0;List<2;++List){
   if(Count[List]<0||Count[List]>8)return false;
   for(int32 I=0;I<Count[List];++I){
    FString S=FUseTarget::Chars(Raw,24+(List*8+I)*33,33).ToLower();
    const bool Done=S.RemoveFromStart(TEXT("$$$"));
    if(!S.IsEmpty())O.Names.Add(S,Done);
   }
  }
  Out=MoveTemp(O);return true;
 }
};

class FUse;
class SAshenUse : public SLeafWidget {
public:
 SLATE_BEGIN_ARGS(SAshenUse){}
 SLATE_END_ARGS()
 void Construct(const FArguments&,const FUse* In){Owner=In;SetCanTick(false);}
 virtual FVector2D ComputeDesiredSize(float) const override{return FVector2D(64.,64.);}
 virtual int32 OnPaint(const FPaintArgs&,const FGeometry& G,const FSlateRect&,FSlateWindowElementList& Out,
  int32 Layer,const FWidgetStyle&,bool) const override;
 const FUse* Owner=nullptr;
};

class FUse {
 friend class SAshenUse;
 struct FNotice {FString Title,Text;bool Points=false;};
 static constexpr float NoticeSeconds=4.5f;

 bool HintOn=true,NoticesOn=true,StealthOn=true,Shown=false;
 TSharedPtr<SAshenUse> Widget;
 TWeakObjectPtr<APlayerController> Player;
 TStrongObjectPtr<UTexture2D> Art;
 FSlateBrush Corner[4],Eye[9];
 FUseTarget Target;
 double TargetAt=-10.;
 // What is drawn: kept for the fade when the target is gone.
 FString Prompt;
 FVector Lo=FVector::ZeroVector,Hi=FVector::ZeroVector;
 float Alpha=0.f,Focus=0.f;
 int32 ShownId=0;
 TSet<FString> Said;
 TWeakObjectPtr<UPointLightComponent> Light;

 FObjectives Goals;
 bool HaveGoals=false;
 double GoalsAt=-10.;
 TArray<FNotice> Queue;
 float NoticeAge=0.f;
 double LastUpdate=0.;
 uint64 UpdateFrame=0;
 FDelegateHandle Backdrop;

 static double NowSec(){return FPlatformTime::Seconds();}
 static FVector World(const FVector& V){return FVector(V.X-1408.,320.-V.Y,V.Z+416.)*2.54;}
 static bool Env(const TCHAR* Name){return FPlatformMisc::GetEnvironmentVariable(Name)!=TEXT("0");}
 void Once(const FString& Line){
  if(Said.Num()<200&&!Said.Contains(Line)){Said.Add(Line);UE_LOG(LogTemp,Display,TEXT("Reborn USE %s"),*Line);}
 }
 // Our own wording; the game has no Polish text. Unknown names are logged.
 static const TCHAR* Goal(const FString& Name){return GoalText(Name);}
 void Notify(const TCHAR* Title,const FString& Name){
  const TCHAR* Text=Goal(Name);
  UE_LOG(LogTemp,Display,TEXT("Reborn NOTICE %s %s%s"),Title,*Name,Text?TEXT(""):TEXT(" (no text)"));
  if(Queue.Num()<8)Queue.Add({Title,Text?FString(Text):FString(TEXT("O — lista celów"))});
 }
 void Compare(FObjectives&& Next){
  // The first state, and the first after a gap (a loaded save, a new map), is
  // where the game stands and not news.
  if(HaveGoals&&NowSec()-GoalsAt<1.5){
   for(const auto& Pair:Next.Names){
    const bool* Before=Goals.Names.Find(Pair.Key);
    if(Pair.Value?!(Before&&*Before):!Before)Notify(Pair.Value?TEXT("CEL WYKONANY"):TEXT("NOWY CEL"),Pair.Key);
   }
   const int32 More=Next.Points-Goals.Points;
   if(More>0&&Queue.Num()<8){
    UE_LOG(LogTemp,Display,TEXT("Reborn NOTICE skill points +%d"),More);
    Queue.Add({More==1?FString(TEXT("PUNKT UMIEJĘTNOŚCI")):FString::Printf(TEXT("PUNKTY UMIEJĘTNOŚCI: +%d"),More),
     FString::Printf(TEXT("Do wydania: %d. Tab — karta postaci"),Next.Points),true});
   }
  }
  Goals=MoveTemp(Next);HaveGoals=true;GoalsAt=NowSec();
 }
 // The words for the confirmed values of m_iTargetPossibleAction. Anything else
 // gets the plain prompt and one log line.
 FString Words(const FUseTarget& T,bool Socket,TFunctionRef<FString(uint32)> NameOf){
  if(Socket){
   const FString Key=NameOf(T.Key);
   if(!(T.Flags&FUseTarget::Hull))return Key.IsEmpty()?FString(TEXT("Wyceluj w zamek")):TEXT("Wyceluj w zamek: ")+Key;
   return Key.IsEmpty()?FString(TEXT("E — użyj przedmiotu")):TEXT("E — włóż: ")+Key;
  }
  const FString Name=NameOf(T.Model);
  if(T.Action==2||T.Action==5){
   const TCHAR* Verb=T.Action==5?TEXT("weź"):TEXT("podnieś");
   if(Name.IsEmpty())Once(FString::Printf(TEXT("no name: action %d %s model %08x \"%s\""),T.Action,*T.Type,T.Model,*T.Name));
   return Name.IsEmpty()?FString::Printf(TEXT("E — %s"),Verb):FString::Printf(TEXT("E — %s: %s"),Verb,*Name);
  }
  if(T.Action!=3)Once(FString::Printf(TEXT("unknown action %d %s model %08x \"%s\""),T.Action,*T.Type,T.Model,*T.Name));
  return TEXT("E — użyj");
 }
 void Glow(UWorld* W,float Power){
  UPointLightComponent* L=Light.Get();
  if(!L&&Power<=0.f)return;
  if(!L){
   FActorSpawnParameters Params;Params.ObjectFlags|=RF_Transient;
   AActor* A=W?W->SpawnActor<AActor>(AActor::StaticClass(),FTransform::Identity,Params):nullptr;
   if(!A)return;
   L=NewObject<UPointLightComponent>(A);
   L->SetMobility(EComponentMobility::Movable);L->SetIntensityUnits(ELightUnits::Candelas);
   L->SetCastShadows(false);L->SetAffectGlobalIllumination(false);L->SetAffectReflection(false);
   L->SetSpecularScale(.2f);L->SetLightColor(FLinearColor(1.f,.86f,.62f));
   A->SetRootComponent(L);L->RegisterComponent();
   Light=L;
  }
  L->SetVisibility(Power>.001f);
  if(Power<=.001f)return;
  const FVector A=World(Lo),B=World(Hi),Centre=(A+B)*.5;
  const float Radius=float((B-A).GetAbs().GetMax())*.5f;
  FVector From=Centre+FVector(0,0,30);FRotator Unused;
  if(Player.IsValid())Player->GetPlayerViewPoint(From,Unused);
  const float Off=FMath::Clamp(Radius*1.6f,18.f,70.f);
  L->SetWorldLocation(Centre+(From-Centre).GetSafeNormal()*Off+FVector(0,0,Off*.4f));
  L->SetAttenuationRadius(FMath::Clamp(Off+Radius*1.8f,45.f,170.f));
  L->SetIntensity(Power*FMath::Square(Off/30.f));
 }

public:
 void Create(const FString& Dir){
  HintOn=Env(TEXT("RB_USE_HINT"));NoticesOn=Env(TEXT("RB_NOTICES"));StealthOn=Env(TEXT("RB_STEALTH"));
  if(!(HintOn||NoticesOn||StealthOn)||Widget.IsValid()||!GEngine||!GEngine->GameViewport)return;
  // One strip: four 100x100 corners (tl tr br bl), then nine 87x87 eyes.
  const FString Path=Dir/TEXT("ui_use.png");
  UTexture2D* Texture=FPaths::FileExists(Path)?FImageUtils::ImportFileAsTexture2D(Path):nullptr;
  if(Texture&&Texture->GetSizeX()==1183&&Texture->GetSizeY()==100){
   Art=TStrongObjectPtr<UTexture2D>(Texture);
   auto Cut=[Texture](FSlateBrush& B,float X,float S){
    B.SetResourceObject(Texture);B.ImageSize=FVector2D(S,S);B.DrawAs=ESlateBrushDrawType::Image;
    B.SetUVRegion(FBox2f(FVector2f(X/1183.f,0.f),FVector2f((X+S)/1183.f,S/100.f)));
   };
   for(int32 I=0;I<4;++I)Cut(Corner[I],I*100.f,100.f);
   for(int32 I=0;I<9;++I)Cut(Eye[I],400.f+I*87.f,87.f);
  }
  SAssignNew(Widget,SAshenUse,this).Visibility(EVisibility::HitTestInvisible);
  GEngine->GameViewport->AddViewportWidgetContent(Widget.ToSharedRef(),102);
  // Left for the main menu: no light at the last target, no notice for the next game.
  Backdrop=BackdropBegan().AddLambda([this](ACameraActor*){
   Alpha=0.f;ShownId=0;Glow(nullptr,0.f);Queue.Reset();NoticeAge=0.f;HaveGoals=false;
  });
  UE_LOG(LogTemp,Display,TEXT("Reborn USE ready hint=%d notices=%d stealth=%d art=%d"),HintOn,NoticesOn,StealthOn,Art.IsValid()?1:0);
 }
 void Destroy(){
  BackdropBegan().Remove(Backdrop);Backdrop.Reset();
  if(Widget.IsValid()){
   Widget->Owner=nullptr;
   if(GEngine&&GEngine->GameViewport)GEngine->GameViewport->RemoveViewportWidgetContent(Widget.ToSharedRef());
  }
  Widget.Reset();Art.Reset();
  if(Light.IsValid()&&Light->GetOwner())Light->GetOwner()->Destroy();
  Light.Reset();
 }
 void Receive(const uint8* Raw,int32 N){
  if(!Widget.IsValid())return;
  FUseTarget T;FObjectives O;
  if(FUseTarget::Decode(Raw,N,T)){
   if(NowSec()-TargetAt<1.&&int32(T.Seq-Target.Seq)<=0&&Target.Seq-T.Seq<600u)return;
   Target=MoveTemp(T);TargetAt=NowSec();
  }else if(NoticesOn&&FObjectives::Decode(Raw,N,O))Compare(MoveTemp(O));
 }
 // Visible: live play only, so no prompt in scenes, pause, menus and panels.
 void Update(APlayerController* PC,bool Visible,bool Dead,TFunctionRef<FString(uint32)> NameOf){
  if(!Widget.IsValid())return;
  const double Now=NowSec();
  const float Delta=float(FMath::Clamp(Now-LastUpdate,0.,.1));
  LastUpdate=Now;UpdateFrame=GFrameCounter;Player=PC;
  const bool Alive=Visible&&!Dead&&(Target.Flags&(FUseTarget::Dead|FUseTarget::Away))==0;
  const bool Fresh=Now-TargetAt<.3;
  const bool Socket=(Target.Flags&FUseTarget::Socket)!=0&&
   ((Target.Flags&FUseTarget::Hull)||Target.Action==0||Target.Action==3);
  const bool Has=HintOn&&Alive&&Fresh&&(Socket||((Target.Flags&FUseTarget::Known)&&(Target.Flags&FUseTarget::Box)&&
   Target.Action!=0&&Target.Action!=1&&Target.Id>0));
  if(Has){
   const int32 Id=Socket?Target.SocketId:Target.Id;
   if(Id!=ShownId){ShownId=Id;Alpha=0.f;}
   Lo=Socket?Target.SocketLo:Target.Lo;Hi=Socket?Target.SocketHi:Target.Hi;
   Prompt=Words(Target,Socket,NameOf);
   Focus=Socket&&!(Target.Flags&FUseTarget::Ray)?.6f:1.f;
  }
  if(!Alive)Alpha=0.f;
  else Alpha=FMath::Clamp(Alpha+Delta*(Has?8.f:-6.f),0.f,1.f);
  if(Alpha<=0.f)ShownId=0;
  const float Pulse=.5f+.5f*FMath::Sin(float(FMath::Fmod(Now,1000.))*4.f);
  Glow(PC?PC->GetWorld():nullptr,Alpha*Focus*(.55f+.45f*Pulse)*1.2f);
  if(Visible&&!Dead&&Queue.Num()){
   NoticeAge+=Delta;
   if(NoticeAge>NoticeSeconds){Queue.RemoveAt(0);NoticeAge=0.f;}
  }
  Shown=Alive;
  Widget->Invalidate(EInvalidateWidgetReason::Paint);
 }
};

inline int32 SAshenUse::OnPaint(const FPaintArgs&,const FGeometry& G,const FSlateRect&,
  FSlateWindowElementList& Out,int32 Layer,const FWidgetStyle&,bool) const{
 const FUse* U=Owner;
 if(!U||!U->Shown||GFrameCounter-U->UpdateFrame>2)return Layer;
 const FVector2D Size=G.GetLocalSize();
 if(Size.X<64.||Size.Y<64.)return Layer;
 const FUiLayout L=FUiLayout::Compute(Size);
 const float S=L.U;
 const FSlateBrush* White=FCoreStyle::Get().GetBrush("WhiteBrush");
 const auto Measure=FSlateApplication::Get().GetRenderer()->GetFontMeasureService();

 auto Box=[&](const FVector2D& At,const FVector2D& Extent,const FSlateBrush* Brush,const FLinearColor& Tint){
  if(Extent.X<=0.||Extent.Y<=0.||Tint.A<=0.002f)return;
  FSlateDrawElement::MakeBox(Out,Layer,G.ToPaintGeometry(FVector2f(Extent),FSlateLayoutTransform(FVector2f(At))),
   Brush,ESlateDrawEffect::None,Tint);
 };
 auto DrawText=[&](const FString& Str,FVector2D At,float Pt1440,const FLinearColor& Tint,bool Bold)->FVector2D{
  const FSlateFontInfo Font=FUiFont::Get(Pt1440,S,Bold);
  const FVector2D Extent(Measure->Measure(Str,Font));
  At.X=FMath::Clamp(At.X-Extent.X*.5,L.SafeLeft,FMath::Max(L.SafeLeft,L.SafeRight-Extent.X));
  const float Sh=FMath::Max(1.f,1.4f*S);
  FSlateDrawElement::MakeText(Out,Layer,G.ToPaintGeometry(FVector2f(Extent),FSlateLayoutTransform(FVector2f(At)+FVector2f(Sh,Sh))),
   Str,Font,ESlateDrawEffect::None,FUiPalette::Shadow(0.92f*Tint.A));
  FSlateDrawElement::MakeText(Out,Layer+1,G.ToPaintGeometry(FVector2f(Extent),FSlateLayoutTransform(FVector2f(At))),
   Str,Font,ESlateDrawEffect::None,Tint);
  return Extent;
 };

 // 1. World-space use prompt (E) with compact gothic corners and strict band clamping.
 if(U->Alpha>0.f&&U->Player.IsValid()){
  int32 W=0,H=0;U->Player->GetViewportSize(W,H);
  FBox2D Rect(ForceInit);int32 Seen=0;
  if(W>0&&H>0)for(int32 I=0;I<8;++I){
   FVector2D P;
   const FVector V(I&1?U->Hi.X:U->Lo.X,I&2?U->Hi.Y:U->Lo.Y,I&4?U->Hi.Z:U->Lo.Z);
   if(!U->Player->ProjectWorldLocationToScreen(FUse::World(V),P,false))continue;
   ++Seen;Rect+=FVector2D(P.X*Size.X/W,P.Y*Size.Y/H);
  }
  if(Seen==8){
   const FVector2D Centre=Rect.GetCenter(),Half=Rect.GetExtent();
   const double R=FMath::Clamp(FMath::Max(Half.X,Half.Y)*1.05,Size.Y*.035,Size.Y*.145);
   const double C=FMath::Min(42.*S,R*.78);
   // Clamp bottom corner above the reserved subtitle lane.
   const double TopY=FMath::Max(L.SafeTop,Centre.Y-R);
   const double BotY=FMath::Min(L.UseBracketMaxBottom,Centre.Y+R);
   const double LeftX=FMath::Max(L.SafeLeft,Centre.X-R);
   const double RightX=FMath::Min(L.SafeRight,Centre.X+R);
   const FLinearColor Tint=FUiPalette::Text(U->Alpha*(U->Focus>=1.f?0.95f:0.55f));
   const FVector2D At[4]={
    FVector2D(LeftX,TopY),FVector2D(RightX-C,TopY),
    FVector2D(RightX-C,BotY-C),FVector2D(LeftX,BotY-C)};
   for(int32 I=0;I<4;++I){
    if(U->Art.IsValid()){
     Box(At[I]+FVector2D(S,S)*1.4,FVector2D(C,C),&U->Corner[I],FUiPalette::Shadow(0.85f*Tint.A));
     Box(At[I],FVector2D(C,C),&U->Corner[I],Tint);
     continue;
    }
    const double T=FMath::Max(1.5,1.8*S),Len=C*.42;
    const bool Right=I==1||I==2,Low=I>=2;
    const FLinearColor Line=FUiPalette::Gold(Tint.A);
    Box(At[I]+FVector2D(Right?C-Len:0.,Low?C-T:0.),FVector2D(Len,T),White,Line);
    Box(At[I]+FVector2D(Right?C-T:0.,Low?C-Len:0.),FVector2D(T,Len),White,Line);
   }
   ++Layer;
   // Measure prompt and keep it strictly above BeltNoteRect / BeltRect / SubtitleRect.
   const FSlateFontInfo Font=FUiFont::Get(15.f,S,true);
   const FVector2D TextExt(Measure->Measure(U->Prompt,Font));
   const double PadX=12.*S,PadY=5.*S;
   const double PillH=TextExt.Y+PadY*2.;
   double Y=BotY+8.*S;
   if(Y+PillH>L.UseTextMaxBottom){
    const double Above=TopY-PillH-8.*S;
    Y=(Above>=L.SafeTop+8.*S)?Above:(L.UseTextMaxBottom-PillH);
   }
   Y=FMath::Clamp(Y,L.SafeTop+8.*S,L.UseTextMaxBottom-PillH);
   const double PillW=TextExt.X+PadX*2.;
   const double PillX=FMath::Clamp(Centre.X-PillW*.5,L.SafeLeft,FMath::Max(L.SafeLeft,L.SafeRight-PillW));
   Box(FVector2D(PillX,Y),FVector2D(PillW,PillH),White,FUiPalette::Bg(0.56f*U->Alpha));
   Box(FVector2D(PillX,Y+PillH-FMath::Max(1.,1.5*S)),FVector2D(PillW,FMath::Max(1.,1.5*S)),White,
    FUiPalette::Gold(0.72f*U->Alpha));
   ++Layer;
   DrawText(U->Prompt,FVector2D(PillX+PillW*.5,Y+PadY),15.f,FUiPalette::Text(U->Alpha),true);
   Layer+=2;
  }
 }

 // 2. Top-centre objective / skill-point notices in shared gold & parchment palette.
 if(U->NoticesOn&&U->Queue.Num()){
  const auto& N=U->Queue[0];
  const float A=FMath::Clamp(FMath::Min(U->NoticeAge/.35f,(FUse::NoticeSeconds-U->NoticeAge)/.65f),0.f,1.f);
  const float Flash=N.Points?FMath::Square(FMath::Sin(U->NoticeAge*PI)):0.f;
  const FLinearColor TitleCol=FMath::Lerp(FUiPalette::Gold(A),FUiPalette::Text(A),N.Points?0.45f*Flash:0.f);
  const double Y=L.NoticesTopY;
  const FVector2D TExt(Measure->Measure(N.Title,FUiFont::Get(14.f,S,true)));
  const FVector2D SExt(Measure->Measure(N.Text,FUiFont::Get(17.5f,S,false)));
  const double PadX=22.*S,PadY=8.*S;
  const double StripW=FMath::Max(FMath::Max(TExt.X,SExt.X)+PadX*2.,220.*S);
  const double StripH=TExt.Y+10.*S+SExt.Y+PadY*2.;
  Box(FVector2D(L.CenterX-StripW*.5,Y-PadY),FVector2D(StripW,StripH),White,FUiPalette::Bg(0.46f*A));
  ++Layer;
  DrawText(N.Title,FVector2D(L.CenterX,Y),14.f,TitleCol,true);
  const double RuleW=FMath::Max(TExt.X+36.*S,180.*S);
  Box(FVector2D(L.CenterX-RuleW*.5,Y+TExt.Y+4.*S),FVector2D(RuleW,FMath::Max(1.,1.2*S)),White,
   FUiPalette::Gold(0.65f*A));
  DrawText(N.Text,FVector2D(L.CenterX,Y+TExt.Y+10.*S),17.5f,FUiPalette::Text(A),false);
  Layer+=2;
 }

 // 3. Compact stealth eye at bottom-right above spell icon (left of mana vial).
 if(U->StealthOn&&U->Art.IsValid()&&(U->Target.Flags&FUseTarget::Stealth)&&FUse::NowSec()-U->TargetAt<.3){
  const float Seen=FMath::Clamp(1.f-U->Target.Stealthy,0.f,1.f);
  const FVector2D At=L.StealthEyeRect.Min,Extent=L.StealthEyeRect.GetSize();
  Box(At,Extent,&U->Eye[0],FUiPalette::Muted(0.75f));
  ++Layer;
  const FLinearColor ActiveTint=Seen>0.65f?FUiPalette::DangerBright(0.92f):FUiPalette::Gold(0.9f);
  for(int32 I=0;I<4;++I){
   const float Part=FMath::Clamp((Seen-.25f*I)*4.f,0.f,1.f);
   if(Part>0.f)Box(At,Extent,&U->Eye[1+I],FLinearColor(ActiveTint.R,ActiveTint.G,ActiveTint.B,ActiveTint.A*Part));
  }
  ++Layer;
 }
 return Layer;
}

} // namespace Ashen
