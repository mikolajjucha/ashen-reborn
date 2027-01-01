#pragma once

// The character sheet drawn by UE from data (Runs/karta-ue/KONTRAKT.md): the bag
// and the belt on the left, the chosen thing in the middle, the game's three
// skill panels on the right. Nothing is mirrored from the hidden window: what
// the player asks for goes to the plugin as a command.
//  in   UI01 (AshenInventory.h: the items), SH01 on UDP 28038 (skills, worn)
//  out  SC01 to UDP 28039, repeated until SH01 reports it done
//  art  Private/Hud/sheet* from Tools/sheet_export.py
// RB_UI_SHEET=0: the sheet of the game is shown, as before.

#include "../../../Bridge/sheet_wire.h"
#include "Common/UdpSocketBuilder.h"
#include "CoreMinimal.h"
#include "Dom/JsonObject.h"
#include "Engine/Engine.h"
#include "Engine/GameViewportClient.h"
#include "Engine/Texture2D.h"
#include "Fonts/FontMeasure.h"
#include "Framework/Application/SlateApplication.h"
#include "ImageUtils.h"
#include "Misc/FileHelper.h"
#include "Rendering/DrawElements.h"
#include "Serialization/JsonSerializer.h"
#include "SocketSubsystem.h"
#include "Sockets.h"
#include "Styling/CoreStyle.h"
#include "UObject/StrongObjectPtr.h"
#include "Widgets/SLeafWidget.h"
#include "AshenUiLayout.h"

namespace Ashen {

// One thing of the bag, as UI01 and the item art know it.
struct FSheetItem {
 int32 Id=0,Cell=0,Index=-1,Count=0,Spell=0;
 uint32 Flags=0,Model=0;
 const FSlateBrush* Icon=nullptr;
 FString Name;
};

// Where everything lies, in units of a 2560x1440 screen.
struct FSheetLayout {
 static constexpr double W=2420.,H=1118.,Top=96.,PanelH=920.,MidX=924.,TreeX=1548.,TreeK=2.;
 static constexpr int32 Columns=8;
 double K=1.;FVector2D Origin=FVector2D::ZeroVector;
 static FSheetLayout Of(const FVector2D& Size){
  FSheetLayout L;
  L.K=FMath::Max(.1,FMath::Min(Size.X/(W+60.),Size.Y/(H+60.)))*FMath::Min(1.f,FUiConfig::UserScale());
  L.Origin=(Size-FVector2D(W,H)*L.K)*.5;
  return L;
 }
 FVector2D At(double X,double Y) const{return Origin+FVector2D(X,Y)*K;}
 FBox2D Box(double X,double Y,double Wide,double High) const{return FBox2D(At(X,Y),At(X+Wide,Y+High));}
 // Bag cells 0..38 in rows of eight, the belt 39..47 in one row.
 FBox2D Cell(int32 C) const{
  if(C>=AshenSheet::FirstBelt)return Box(38.+92.*(C-AshenSheet::FirstBelt),Top+798.,88.,76.);
  return Box(36.+104.*(C%Columns),Top+290.+90.*(C/Columns),100.,86.);
 }
 FBox2D Worn(int32 Slot) const{return Box(183.+138.*Slot,Top+96.,120.,104.);}
 FBox2D Tree(double X,double Y,double Wide,double High) const{return Box(TreeX+X*TreeK,Top+Y*TreeK,Wide*TreeK,High*TreeK);}
 FBox2D Primary() const{return Box(MidX+60.,Top+760.,480.,58.);}
 FBox2D Second(int32 I) const{return Box(MidX+60.+244.*I,Top+828.,236.,48.);}
};

class FSheet;
class SAshenSheet : public SLeafWidget {
public:
 SLATE_BEGIN_ARGS(SAshenSheet){}
 SLATE_END_ARGS()
 void Construct(const FArguments&,FSheet* In){Owner=In;SetCanTick(false);}
 virtual FVector2D ComputeDesiredSize(float) const override{return FVector2D(64.,64.);}
 virtual int32 OnPaint(const FPaintArgs&,const FGeometry& G,const FSlateRect&,FSlateWindowElementList& Out,
  int32 Layer,const FWidgetStyle&,bool) const override;
 virtual FReply OnMouseButtonDown(const FGeometry& G,const FPointerEvent& E) override;
 virtual FReply OnMouseButtonUp(const FGeometry& G,const FPointerEvent& E) override;
 virtual FReply OnMouseButtonDoubleClick(const FGeometry& G,const FPointerEvent& E) override;
 virtual FReply OnMouseMove(const FGeometry& G,const FPointerEvent& E) override;
 virtual FReply OnMouseWheel(const FGeometry& G,const FPointerEvent& E) override;
 virtual void OnMouseLeave(const FPointerEvent&) override;
 FSheet* Owner=nullptr;
};

class FSheet {
 friend class SAshenSheet;
public:
 enum class EHit : uint8 {None,Cell,Worn,Skill,Tab,Primary,Belt,Drop};
 struct FHit {EHit Kind=EHit::None;int32 N=-1;
  bool operator==(const FHit& O) const{return Kind==O.Kind&&N==O.N;}};
private:
 struct FSkillArt {FString Key,Name;int32 Panel=0;FVector4 Rect;TArray<FVector4> Pips;TArray<FString> Text,Requires;};
 struct FItemText {FString Name,Text;bool Requires=false;FVector4 Picture=FVector4(0,0,0,0);};
 struct FPending {AshenSheet::Command C{};double At=0.,SentAt=-1.;bool Done=false;double DoneAt=0.;
  int32 Level=0;uint64 Sig=0;FString Name;};

 bool Enabled=false,Opened=false,HadState=false;
 FSocket* Socket=nullptr;
 TSharedPtr<FInternetAddr> CommandAddr;
 TSharedPtr<SAshenSheet> Widget;
 AshenSheet::State State{};
 double StateAt=-10.,OpenedAt=0.,NoteUntil=0.,BoughtAt=-10.;
 int32 BoughtField=0;
 uint32 Seq=0;
 TOptional<FPending> Pending;
 FString Note;bool NoteBad=false;

 TArray<FSheetItem> Items;bool ItemsKnown=false;
 TMap<int32,FSkillArt> Skills; // by field
 TMap<uint32,FItemText> Texts; // by model hash
 TArray<FString> TabNames;
 TArray<TStrongObjectPtr<UTexture2D>> Keep;
 FSlateBrush Panels[3],LeftBrush,MidBrush;
 TMap<FString,FSlateBrush> Icons;
 TMap<uint32,FSlateBrush> Rendered; // models the game has no icon for
 const FSlateBrush* Art(const FSheetItem& I) const{return I.Icon?I.Icon:I.Spell>0?nullptr:Rendered.Find(I.Model);}

 int32 Page=0,SelectedId=0,SelectedSkill=0;
 FHit Hover,Pressed;
 FVector2D Pointer=FVector2D::ZeroVector,PressAt=FVector2D::ZeroVector;
 int32 DragId=0;bool Dragging=false;

 static double NowSec(){return FPlatformTime::Seconds();}
 bool Fresh() const{return HadState&&NowSec()-StateAt<2.;}
 void Say(const FString& Text,bool Bad=true){
  Note=Text;NoteBad=Bad;NoteUntil=NowSec()+4.;
  UE_LOG(LogTemp,Display,TEXT("Reborn SHEET note %s"),*Text);
 }
 const FSheetItem* ById(int32 Id) const{
  return Id?Items.FindByPredicate([Id](const FSheetItem& I){return I.Id==Id;}):nullptr;
 }
 const FSheetItem* InCell(int32 Cell) const{
  return Items.FindByPredicate([Cell](const FSheetItem& I){return I.Cell==Cell;});
 }
 const FSheetItem* WornIn(int32 Slot) const{
  if(!Fresh()||Slot<0||Slot>=8)return nullptr;
  const int32 Index=State.equipped[Slot];
  return Index<0?nullptr:Items.FindByPredicate([Index](const FSheetItem& I){return I.Index==Index;});
 }
 uint8 Usable(const FSheetItem& I) const{
  return Fresh()&&I.Index>=0&&I.Index<AshenSheet::ItemCount?State.usable[I.Index]:0;
 }
 bool IsWorn(const FSheetItem& I) const{return (Usable(I)&AshenSheet::Equipped)!=0||(I.Flags&1u)!=0;}
 AshenSheet::Skill SkillState(int32 Field) const{
  const int32 N=Field-AshenSheet::FirstSkill;
  return Fresh()&&N>=0&&N<AshenSheet::SkillCount?State.skill[N]:AshenSheet::Skill{0,0,255,0};
 }
 FString ItemName(const FSheetItem& I) const{
  const FItemText* T=I.Spell>0?nullptr:Texts.Find(I.Model);
  return T&&!T->Name.IsEmpty()?T->Name:!I.Name.IsEmpty()?I.Name:FString(TEXT("Nieznany przedmiot"));
 }
 int32 FirstFree(int32 From,int32 To) const{
  for(int32 C=From;C<To;++C)if(!InCell(C))return C;
  return -1;
 }
 uint64 Signature() const{
  uint64 H=1469598103934665603ULL;
  auto Mix=[&H](uint64 V){H=(H^V)*1099511628211ULL;};
  for(const FSheetItem& I:Items){Mix(I.Id);Mix(I.Cell);Mix(I.Count);Mix(I.Flags&3u);}
  for(int32 V:State.equipped)Mix(uint64(uint32(V)));
  for(uint8 V:State.usable)Mix(V);
  return H;
 }
 static const TCHAR* Reason(int32 Result){
  switch(Result){
   case AshenSheet::NoPlayer:return TEXT("Gra nie jest jeszcze gotowa.");
   case AshenSheet::IsPaused:return TEXT("Gra jest zatrzymana.");
   case AshenSheet::IsFrozen:return TEXT("Nie teraz: trwa scena.");
   case AshenSheet::MissingItem:return TEXT("Tego przedmiotu już tam nie ma.");
   case AshenSheet::Requirement:return TEXT("Brakuje wymaganej umiejętności.");
   case AshenSheet::TooExpensive:return TEXT("Za mało punktów umiejętności.");
   case AshenSheet::MaxLevel:return TEXT("Ta umiejętność ma już najwyższy poziom.");
   case AshenSheet::Unavailable:return TEXT("Ta czynność nie działa z tą wersją gry.");
   case AshenSheet::Refused:return TEXT("Gra odmówiła.");
   case AshenSheet::IsDead:return TEXT("Sareth nie żyje.");
   case AshenSheet::BadSession:case AshenSheet::Stale:return TEXT("Gra się zmieniła, spróbuj jeszcze raz.");
   default:return TEXT("Polecenie odrzucone.");
  }
 }
 // Why nothing can be done right now; empty when commands may go.
 FString Closed() const{
  if(!Fresh())return TEXT("Brak danych z gry.");
  if(State.flags&AshenSheet::Paused)return TEXT("Gra jest zatrzymana.");
  if(State.flags&AshenSheet::Frozen)return TEXT("Nie teraz: trwa scena.");
  if(!(State.flags&AshenSheet::Ready))return TEXT("Teraz nie można nic zrobić.");
  return FString();
 }
 void Transmit(){
  int32 Done=0;
  if(!CommandAddr.IsValid())CommandAddr=FIPv4Endpoint(FIPv4Address::InternalLoopback,AshenSheet::CommandPort).ToInternetAddr();
  Socket->SendTo(reinterpret_cast<const uint8*>(&Pending->C),sizeof(AshenSheet::Command),Done,*CommandAddr);
  Pending->SentAt=NowSec();
 }
 bool Send(uint32 Kind,uint32 Arg,uint32 Arg2,const FString& Name){
  const FString Why=Closed();
  if(!Why.IsEmpty()){Say(Why);return false;}
  if(Pending&&!Pending->Done){Say(TEXT("Chwila, gra jeszcze odpowiada."),false);return false;}
  FPending P;
  FMemory::Memcpy(P.C.magic,"SC01",4);
  Seq=FMath::Max(Seq,State.doneSeq)+1;
  P.C.seq=Seq;P.C.session=State.session;P.C.kind=Kind;P.C.arg=Arg;P.C.arg2=Arg2;
  P.At=NowSec();P.Name=Name;P.Sig=Signature();
  if(Kind==AshenSheet::Buy)P.Level=SkillState(int32(Arg)).level;
  Pending=P;Transmit();Note.Empty();
  UE_LOG(LogTemp,Display,TEXT("Reborn SHEET command seq=%u kind=%u arg=%u arg2=%u %s"),Seq,Kind,Arg,Arg2,*Name);
  return true;
 }
 // Never silence: a reply, a change on the sheet, or a sentence saying neither came.
 void Follow(){
  if(!Pending)return;
  FPending& P=*Pending;
  const double Now=NowSec();
  if(!P.Done){
   if(HadState&&State.session==P.C.session&&State.doneSeq==P.C.seq){
    P.Done=true;P.DoneAt=Now;
    UE_LOG(LogTemp,Display,TEXT("Reborn SHEET done seq=%u result=%d"),P.C.seq,State.doneResult);
    if(State.doneResult!=AshenSheet::Sent){Say(Reason(State.doneResult));Pending.Reset();}
   }else if(Now-P.At>=1.){Say(TEXT("Gra nie odpowiedziała."));Pending.Reset();}
   else if(Now-P.SentAt>=.1)Transmit();
   return;
  }
  if(P.C.kind==AshenSheet::Buy){
   const int32 Level=SkillState(int32(P.C.arg)).level;
   if(Level>P.Level){Say(FString::Printf(TEXT("Kupiono: %s, poziom %d"),*P.Name,Level),false);Pending.Reset();return;}
  }else if(Signature()!=P.Sig){Pending.Reset();return;}
  if(Now-P.DoneAt>1.5){Say(TEXT("Gra nie wykonała polecenia."));Pending.Reset();}
 }
 FString Lacking(int32 Field) const{
  const FSkillArt* A=Skills.Find(Field);
  if(!A)return FString();
  FString List;
  for(const FString& Need:A->Requires)for(const auto& Pair:Skills)if(Pair.Value.Key==Need){
   if(!List.IsEmpty())List+=TEXT(" lub ");
   List+=Pair.Value.Name;
  }
  return List;
 }
 // Why the next level cannot be bought, empty when it can.
 FString Blocked(int32 Field) const{
  if(!Fresh())return TEXT("Brak danych z gry.");
  const AshenSheet::Skill S=SkillState(Field);
  if(!(S.state&AshenSheet::Exists))return TEXT("Niedostępne w tej grze.");
  if(S.state&AshenSheet::AtMax)return TEXT("Najwyższy poziom.");
  if(S.state&AshenSheet::NeedsSkill){
   const FString Need=Lacking(Field);
   return Need.IsEmpty()?FString(TEXT("Wymaga innej umiejętności.")):TEXT("Najpierw: ")+Need;
  }
  if(S.state&AshenSheet::NeedsPoints)return S.cost!=255
   ?FString::Printf(TEXT("Za mało punktów: masz %d, potrzeba %d."),State.points,int32(S.cost))
   :FString(TEXT("Za mało punktów."));
  return (S.state&AshenSheet::CanBuy)?FString():FString(TEXT("Nie można teraz kupić."));
 }
 void Buy(int32 Field){
  const FSkillArt* A=Skills.Find(Field);
  if(!A)return;
  // A hand that double clicks and then presses the button must not buy twice.
  if(Field==BoughtField&&NowSec()-BoughtAt<.6)return;
  const FString Why=Blocked(Field);
  if(!Why.IsEmpty()){Say(Why);return;}
  if(Send(AshenSheet::Buy,uint32(Field),0,A->Name)){BoughtField=Field;BoughtAt=NowSec();}
 }
 void Use(const FSheetItem& I){
  if(!Closed().IsEmpty()){Say(Closed());return;}
  const uint8 U=Usable(I);
  if(I.Index<0){Say(TEXT("Gra nie podała, który to przedmiot."));return;}
  if(U&AshenSheet::CannotUse){Say(TEXT("Brakuje wymaganej umiejętności."));return;}
  if(U&AshenSheet::Equipped){Say(TEXT("To jest już założone."),false);return;}
  if(!(U&AshenSheet::CanUse)){Say(TEXT("Tego nie można założyć ani użyć."));return;}
  Send(AshenSheet::Use,uint32(I.Index),uint32(I.Id),ItemName(I));
 }
 void Move(const FSheetItem& I,int32 To){
  if(To==I.Cell)return;
  if(I.Cell<0||I.Cell>=AshenSheet::CellCount){Say(TEXT("Tego nie można przenieść."));return;}
  Send(AshenSheet::Move,uint32(I.Cell),uint32(To),ItemName(I));
 }
 void ToggleBelt(const FSheetItem& I){
  const bool On=I.Cell>=AshenSheet::FirstBelt&&I.Cell<AshenSheet::CellCount;
  const int32 To=On?FirstFree(0,AshenSheet::FirstBelt):FirstFree(AshenSheet::FirstBelt,AshenSheet::CellCount);
  if(To<0){Say(On?TEXT("Plecak jest pełny."):TEXT("Pas jest pełny. Klawisze 1–9 podmieniają miejsce."));return;}
  Move(I,To);
 }
 FHit Hit(const FSheetLayout& L,const FVector2D& P) const{
  for(int32 C=0;C<AshenSheet::CellCount;++C)if(L.Cell(C).IsInside(P))return {EHit::Cell,C};
  for(int32 S=0;S<4;++S)if(L.Worn(S).IsInside(P))return {EHit::Worn,S};
  for(int32 T=0;T<3;++T)if(L.Tree(45.+59.*T,6.,50.,58.).IsInside(P))return {EHit::Tab,T};
  for(const auto& Pair:Skills){
   const FVector4& R=Pair.Value.Rect;
   if(Pair.Value.Panel==Page&&L.Tree(R.X,R.Y,R.Z,R.W).IsInside(P))return {EHit::Skill,Pair.Key};
  }
  if(ById(SelectedId)){
   if(L.Primary().IsInside(P))return {EHit::Primary,0};
   if(L.Second(0).IsInside(P))return {EHit::Belt,0};
   if(L.Second(1).IsInside(P))return {EHit::Drop,0};
  }else if(SelectedSkill&&L.Primary().IsInside(P))return {EHit::Primary,0};
  return {};
 }
 const FSheetItem* ItemAt(const FHit& H) const{
  return H.Kind==EHit::Cell?InCell(H.N):H.Kind==EHit::Worn?WornIn(H.N):nullptr;
 }
 void Press(const FSheetLayout& L,const FVector2D& P,const FKey& Button,bool Double){
  Pointer=P;Hover=Hit(L,P);
  if(Hover.Kind!=EHit::None)Note.Empty();
  const FSheetItem* I=ItemAt(Hover);
  if(Button==EKeys::RightMouseButton){
   if(I){SelectedId=I->Id;SelectedSkill=0;Use(*I);}
   else if(Hover.Kind==EHit::Skill){SelectedSkill=Hover.N;SelectedId=0;}
   return;
  }
  if(Button!=EKeys::LeftMouseButton)return;
  switch(Hover.Kind){
   case EHit::Cell:case EHit::Worn:
    SelectedSkill=0;SelectedId=I?I->Id:0;
    if(I&&Double)Use(*I);
    else if(I){Pressed=Hover;PressAt=P;DragId=I->Id;Dragging=false;}
    break;
   case EHit::Skill:
    SelectedSkill=Hover.N;SelectedId=0;
    if(Double)Buy(Hover.N);
    break;
   case EHit::Tab:Page=Hover.N;break;
   case EHit::Primary:
    if(const FSheetItem* Chosen=ById(SelectedId))Use(*Chosen);
    else if(SelectedSkill)Buy(SelectedSkill);
    break;
   case EHit::Belt:if(const FSheetItem* Chosen=ById(SelectedId))ToggleBelt(*Chosen);break;
   case EHit::Drop:
    if(const FSheetItem* Chosen=ById(SelectedId)){
     if(Chosen->Index<0)Say(TEXT("Gra nie podała, który to przedmiot."));
     else if(IsWorn(*Chosen))Say(TEXT("Najpierw załóż coś innego: tego nie można upuścić z ręki."));
     else Send(AshenSheet::Drop,uint32(Chosen->Index),uint32(Chosen->Id),ItemName(*Chosen));
    }
    break;
   default:break;
  }
 }
 void Release(const FSheetLayout& L,const FVector2D& P){
  const FSheetItem* I=Dragging?ById(DragId):nullptr;
  DragId=0;Dragging=false;
  if(!I)return;
  const FHit To=Hit(L,P);
  if(To.Kind==EHit::Cell)Move(*I,To.N);
  else if(To.Kind==EHit::Worn)Use(*I);
 }
 void Moved(const FSheetLayout& L,const FVector2D& P){
  Pointer=P;Hover=Hit(L,P);
  if(DragId&&!Dragging&&FVector2D::Distance(P,PressAt)>10.*L.K)Dragging=true;
 }

 bool LoadTexture(const FString& Path,FSlateBrush& Brush){
  UTexture2D* T=FPaths::FileExists(Path)?FImageUtils::ImportFileAsTexture2D(Path):nullptr;
  if(!T)return false;
  Keep.Emplace(T);
  Brush.SetResourceObject(T);Brush.ImageSize=FVector2D(T->GetSizeX(),T->GetSizeY());Brush.DrawAs=ESlateBrushDrawType::Image;
  return true;
 }
 bool Load(const FString& Dir){
  FString Text;TSharedPtr<FJsonObject> Root;
  if(!FFileHelper::LoadFileToString(Text,*(Dir/TEXT("sheet.json")))||
     !FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Text),Root)||!Root.IsValid())return false;
  for(int32 I=0;I<3;++I)if(!LoadTexture(Dir/FString::Printf(TEXT("sheet_panel%d.png"),I),Panels[I]))return false;
  FSlateBrush Atlas;
  if(!LoadTexture(Dir/TEXT("sheet_left.png"),LeftBrush)||!LoadTexture(Dir/TEXT("sheet_mid.png"),MidBrush)||
     !LoadTexture(Dir/TEXT("sheet_icons.png"),Atlas))return false;
  FSlateBrush Food;LoadTexture(Dir/TEXT("sheet_food.png"),Food);
  auto Vector=[](const TArray<TSharedPtr<FJsonValue>>& A){
   return A.Num()==4?FVector4(A[0]->AsNumber(),A[1]->AsNumber(),A[2]->AsNumber(),A[3]->AsNumber()):FVector4(0,0,0,0);
  };
  auto Strings=[](const TSharedPtr<FJsonObject>& O,const TCHAR* Field){
   TArray<FString> Out;O->TryGetStringArrayField(Field,Out);return Out;
  };
  const TSharedPtr<FJsonObject>* Map=nullptr;
  if(Root->TryGetObjectField(TEXT("icons"),Map))for(const auto& Pair:(*Map)->Values){
   const FVector4 R=Vector(Pair.Value->AsArray());
   const double TW=Atlas.ImageSize.X,TH=Atlas.ImageSize.Y;
   FSlateBrush B=Atlas;B.ImageSize=FVector2D(R.Z,R.W);
   B.SetUVRegion(FBox2f(FVector2f(R.X/TW,R.Y/TH),FVector2f((R.X+R.Z)/TW,(R.Y+R.W)/TH)));
   Icons.Add(FString(Pair.Key),B);
  }
  if(Root->TryGetObjectField(TEXT("skills"),Map))for(const auto& Pair:(*Map)->Values){
   const TSharedPtr<FJsonObject> O=Pair.Value->AsObject();
   if(!O.IsValid())continue;
   FSkillArt A;
   O->TryGetStringField(TEXT("key"),A.Key);O->TryGetStringField(TEXT("name"),A.Name);O->TryGetNumberField(TEXT("panel"),A.Panel);
   A.Rect=Vector(O->GetArrayField(TEXT("rect")));
   for(const auto& Pip:O->GetArrayField(TEXT("pips")))A.Pips.Add(Vector(Pip->AsArray()));
   A.Text=Strings(O,TEXT("text"));A.Requires=Strings(O,TEXT("requires"));
   Skills.Add(FCString::Atoi(*FString(Pair.Key)),MoveTemp(A));
  }
  if(Root->TryGetObjectField(TEXT("items"),Map))for(const auto& Pair:(*Map)->Values){
   const TSharedPtr<FJsonObject> O=Pair.Value->AsObject();
   if(!O.IsValid())continue;
   FItemText T;
   O->TryGetStringField(TEXT("name"),T.Name);O->TryGetStringField(TEXT("text"),T.Text);O->TryGetBoolField(TEXT("requires"),T.Requires);
   const TArray<TSharedPtr<FJsonValue>>* Where=nullptr;
   if(O->TryGetArrayField(TEXT("picture"),Where)&&Food.GetResourceObject()){
    const FVector4 R=Vector(*Where);const double TW=Food.ImageSize.X,TH=Food.ImageSize.Y;
    FSlateBrush B=Food;B.ImageSize=FVector2D(R.Z,R.W);
    B.SetUVRegion(FBox2f(FVector2f(R.X/TW,R.Y/TH),FVector2f((R.X+R.Z)/TW,(R.Y+R.W)/TH)));
    Rendered.Add(FParse::HexNumber(*FString(Pair.Key)),B);
   }
   Texts.Add(FParse::HexNumber(*FString(Pair.Key)),MoveTemp(T));
  }
  TabNames=Strings(Root,TEXT("tabs"));
  return Skills.Num()>0;
 }
 void Show(bool On){
  if(Widget.IsValid())Widget->SetVisibility(On?EVisibility::Visible:EVisibility::Collapsed);
 }

public:
 bool On() const{return Enabled;}
 bool IsOpen() const{return Enabled&&Opened;}
 void Create(const FString& Base){
  if(Socket||FPlatformMisc::GetEnvironmentVariable(TEXT("RB_UI_SHEET"))==TEXT("0")||!GEngine||!GEngine->GameViewport)return;
  FUiFont::Init(Base);
  if(!Load(Base/TEXT("Hud"))){
   UE_LOG(LogTemp,Warning,TEXT("Reborn SHEET no art (Tools/sheet_export.py), the game's sheet is shown"));return;
  }
  Socket=FUdpSocketBuilder(TEXT("Local-Sheet")).AsNonBlocking()
   .BoundToEndpoint(FIPv4Endpoint(FIPv4Address::InternalLoopback,AshenSheet::StatePort)).WithReceiveBufferSize(32768).Build();
  if(!Socket){UE_LOG(LogTemp,Warning,TEXT("Reborn SHEET port 28038 busy, the game's sheet is shown"));return;}
  SAssignNew(Widget,SAshenSheet,this);
  GEngine->GameViewport->AddViewportWidgetContent(Widget.ToSharedRef(),110);
  Enabled=true;Show(false);
  UE_LOG(LogTemp,Display,TEXT("Reborn SHEET ready skills=%d items=%d icons=%d"),Skills.Num(),Texts.Num(),Icons.Num());
 }
 void Destroy(){
  if(Widget.IsValid()){
   Widget->Owner=nullptr;
   if(GEngine&&GEngine->GameViewport)GEngine->GameViewport->RemoveViewportWidgetContent(Widget.ToSharedRef());
  }
  Widget.Reset();Keep.Reset();Icons.Reset();Rendered.Reset();
  if(Socket){Socket->Close();ISocketSubsystem::Get(PLATFORM_SOCKETSUBSYSTEM)->DestroySocket(Socket);}
  Socket=nullptr;Enabled=Opened=false;
 }
 void Receive(){
  if(!Enabled)return;
  uint8 Raw[512];int32 N=0;
  while(Socket->Recv(Raw,sizeof Raw,N)&&N>0){
   if(N!=sizeof(AshenSheet::State)||FMemory::Memcmp(Raw,"SH01",4)!=0)continue;
   AshenSheet::State Next;FMemory::Memcpy(&Next,Raw,sizeof Next);
   if(Fresh()&&Next.session==State.session&&int32(Next.seq-State.seq)<=0&&State.seq-Next.seq<600u)continue;
   if(HadState&&Next.session!=State.session)Pending.Reset();
   State=Next;StateAt=NowSec();HadState=true;
  }
 }
 void SetOpen(bool Want){
  if(!Enabled||Want==Opened)return;
  Opened=Want;DragId=0;Dragging=false;Hover={};Note.Empty();
  if(Want){OpenedAt=NowSec();Pending.Reset();}
  Show(Want);
  UE_LOG(LogTemp,Display,TEXT("Reborn SHEET %s items=%d data=%d"),Want?TEXT("open"):TEXT("closed"),Items.Num(),Fresh()?1:0);
 }
 // Keys 1..9 put the chosen thing on that place of the belt.
 void BeltKey(int32 N){
  if(!Opened||N<0||N>8)return;
  if(const FSheetItem* I=ById(SelectedId))Move(*I,AshenSheet::FirstBelt+N);
  else Say(TEXT("Najpierw wybierz przedmiot."),false);
 }
 void Tick(TArray<FSheetItem>&& Now,bool Known){
  if(!Enabled)return;
  Items=MoveTemp(Now);ItemsKnown=Known;
  if(SelectedId&&!ById(SelectedId))SelectedId=0;
  Follow();
  if(Opened&&Widget.IsValid())Widget->Invalidate(EInvalidateWidgetReason::Paint);
 }
 int32 Paint(const FGeometry& G,FSlateWindowElementList& Out,int32 Layer) const;
};

inline int32 FSheet::Paint(const FGeometry& G,FSlateWindowElementList& Out,int32 Layer) const{
 const FVector2D Size=G.GetLocalSize();
 if(!Opened||Size.X<64.||Size.Y<64.)return Layer;
 const FSheetLayout L=FSheetLayout::Of(Size);
 const float K=float(L.K);
 const FSlateBrush* White=FCoreStyle::Get().GetBrush("WhiteBrush");
 const auto Measure=FSlateApplication::Get().GetRenderer()->GetFontMeasureService();
 const float Fade=FMath::Clamp(float(NowSec()-OpenedAt)/.08f,.35f,1.f);

 // Layers: 0 ground, 1 frames, 2 cells, 3 icons, 4 marks, 5 text, 7 drag.
 auto Draw=[&](int32 On,const FBox2D& R,const FSlateBrush* Brush,const FLinearColor& Tint){
  const FVector2D E=R.GetSize();
  if(E.X<=0.||E.Y<=0.)return;
  FSlateDrawElement::MakeBox(Out,Layer+On,G.ToPaintGeometry(FVector2f(E),FSlateLayoutTransform(FVector2f(R.Min))),
   Brush,ESlateDrawEffect::None,Tint*FLinearColor(1,1,1,Fade));
 };
 auto Edge=[&](int32 On,const FBox2D& R,const FLinearColor& Tint,double Wide){
  const double B=FMath::Max(1.,Wide*K);
  Draw(On,FBox2D(R.Min,FVector2D(R.Max.X,R.Min.Y+B)),White,Tint);
  Draw(On,FBox2D(FVector2D(R.Min.X,R.Max.Y-B),R.Max),White,Tint);
  Draw(On,FBox2D(FVector2D(R.Min.X,R.Min.Y+B),FVector2D(R.Min.X+B,R.Max.Y-B)),White,Tint);
  Draw(On,FBox2D(FVector2D(R.Max.X-B,R.Min.Y+B),FVector2D(R.Max.X,R.Max.Y-B)),White,Tint);
 };
 auto Lines=[&](int32 On,TArray<FVector2f>&& Points,const FLinearColor& Tint,double Wide){
  FSlateDrawElement::MakeLines(Out,Layer+On,G.ToPaintGeometry(),MoveTemp(Points),ESlateDrawEffect::None,
   Tint*FLinearColor(1,1,1,Fade),true,float(FMath::Max(1.,Wide*K)));
 };
 auto Ring=[&](int32 On,const FVector2D& C,double R,const FLinearColor& Tint,double Wide){
  TArray<FVector2f> P;
  for(int32 I=0;I<=40;++I){const double A=UE_DOUBLE_TWO_PI*I/40.;P.Add(FVector2f(C+FVector2D(FMath::Cos(A),FMath::Sin(A))*R));}
  Lines(On,MoveTemp(P),Tint,Wide);
 };
 auto Write=[&](int32 On,const FString& Str,const FVector2D& At,float Pt,float Align,const FLinearColor& Tint,bool Bold)->FVector2D{
  if(Str.IsEmpty())return FVector2D::ZeroVector;
  const FSlateFontInfo Font=FUiFont::Get(Pt,K,Bold);
  const FVector2D E(Measure->Measure(Str,Font)),P(At.X-E.X*Align,At.Y);
  const double Sh=FMath::Max(1.,1.4*K);
  FSlateDrawElement::MakeText(Out,Layer+On,G.ToPaintGeometry(FVector2f(E),FSlateLayoutTransform(FVector2f(P+FVector2D(Sh,Sh)))),
   Str,Font,ESlateDrawEffect::None,FUiPalette::Shadow(.9f*Tint.A*Fade));
  FSlateDrawElement::MakeText(Out,Layer+On+1,G.ToPaintGeometry(FVector2f(E),FSlateLayoutTransform(FVector2f(P))),
   Str,Font,ESlateDrawEffect::None,Tint*FLinearColor(1,1,1,Fade));
  return E;
 };
 // Wrapped text, left aligned; returns the y below it (design units).
 auto Paragraph=[&](const FString& Str,double X,double Y,double Wide,double Bottom,float Pt,const FLinearColor& Tint)->double{
  const FSlateFontInfo Font=FUiFont::Get(Pt,K,false);
  const double Row=Measure->GetMaxCharacterHeight(Font)/L.K;
  TArray<FString> Blocks;Str.ParseIntoArray(Blocks,TEXT("\n"),false);
  for(const FString& Block:Blocks){
   if(Block.IsEmpty()){Y+=Row*.5;continue;}
   TArray<FString> Words;Block.ParseIntoArray(Words,TEXT(" "));
   FString Line;
   auto Flush=[&](bool Cut){
    if(Line.IsEmpty()||Y+Row>Bottom)return;
    Write(5,Cut&&Y+Row*2.>Bottom?Line+TEXT("…"):Line,L.At(X,Y),Pt,0.f,Tint,false);Y+=Row;Line.Reset();
   };
   for(const FString& Word:Words){
    const FString Longer=Line.IsEmpty()?Word:Line+TEXT(" ")+Word;
    if(!Line.IsEmpty()&&Measure->Measure(Longer,Font).X>Wide*L.K){Flush(true);Line=Word;}
    else Line=Longer;
   }
   Flush(false);
   if(Y+Row>Bottom)break;
  }
  return Y;
 };
 auto Icon=[&](const TCHAR* Name){return Icons.Find(Name);};
 const FLinearColor Gold=FUiPalette::Gold(),Text=FUiPalette::Text(),Muted=FUiPalette::Muted(),
  Leather=FUiPalette::Srgb(0x1B,0x13,0x0C),Warm=FUiPalette::Srgb(0x3A,0x28,0x14),Red=FUiPalette::Srgb(0xD0,0x6A,0x52),
  Bright=FUiPalette::Srgb(0xF2,0xD3,0x87);

 Draw(0,FBox2D(FVector2D::ZeroVector,Size),White,FUiPalette::Bg(.90f));
 Draw(1,L.Box(0.,FSheetLayout::Top,900.,FSheetLayout::PanelH),&LeftBrush,FLinearColor::White);
 Draw(1,L.Box(FSheetLayout::MidX,FSheetLayout::Top,600.,FSheetLayout::PanelH),&MidBrush,FLinearColor::White);
 Draw(1,L.Tree(0.,0.,435.,390.),&Panels[FMath::Clamp(Page,0,2)],FLinearColor::White);

 // Titles and points.
 Write(5,TEXT("EKWIPUNEK"),L.At(450.,30.),30.f,.5f,Gold,true);
 Write(5,TEXT("SARETH"),L.At(FSheetLayout::MidX+300.,30.),30.f,.5f,Gold,true);
 Write(5,TEXT("UMIEJĘTNOŚCI"),L.At(FSheetLayout::TreeX+435.,30.),30.f,.5f,Gold,true);
 const FString Points=Fresh()?FString::FromInt(State.points):FString(TEXT("–"));
 const double PointsY=FSheetLayout::Top+390.*FSheetLayout::TreeK+26.;
 Draw(2,L.Box(FSheetLayout::TreeX+24.,PointsY,822.,104.),White,Leather);
 Edge(3,L.Box(FSheetLayout::TreeX+24.,PointsY,822.,104.),Gold.CopyWithNewOpacity(.55f),1.5);
 Write(5,TEXT("Punkty umiejętności"),L.At(FSheetLayout::TreeX+60.,PointsY+34.),22.f,0.f,Text,false);
 Write(5,Points,L.At(FSheetLayout::TreeX+810.,PointsY+12.),52.f,1.f,Fresh()&&State.points>0?Bright:Muted,true);

 // Worn things.
 static const TCHAR* const WornNames[4]={TEXT("Broń"),TEXT("Tarcza"),TEXT("Zbroja"),TEXT("Pierścień")};
 Write(5,TEXT("ZAŁOŻONE"),L.At(450.,FSheetLayout::Top+52.),18.f,.5f,Muted,true);
 const FSheetItem* Dragged=Dragging?ById(DragId):nullptr;
 auto Cell=[&](const FBox2D& R,const FSheetItem* I,bool Hovered,bool Marked,const FSlateBrush* Ghost){
  const bool Chosen=I&&I->Id==SelectedId;
  Draw(2,R,White,Marked?Warm:Leather);
  Edge(3,R,Chosen?Bright:Hovered?Gold:Gold.CopyWithNewOpacity(Marked?.7f:.28f),Chosen?3.:1.5);
  if(I&&I!=Dragged){
   // The art is 88x76: keep its shape inside the cell.
   const double Scale=FMath::Min(R.GetSize().X/88.,R.GetSize().Y/76.)*.94;
   const FVector2D E(88.*Scale,76.*Scale),C=R.GetCenter();
   if(const FSlateBrush* Picture=Art(*I))Draw(3,FBox2D(C-E*.5,C+E*.5),Picture,FLinearColor::White);
   else Write(5,ItemName(*I).Left(9),FVector2D(C.X,C.Y-10.*K),14.f,.5f,Text,false);
   if(I->Count>1)Write(5,FString::FromInt(I->Count),FVector2D(R.Max.X-6.*K,R.Max.Y-28.*K),18.f,1.f,Text,true);
  }else if(!I&&Ghost){
   const FVector2D E=Ghost->ImageSize*(.95*K),C=R.GetCenter();
   Draw(3,FBox2D(C-E*.5,C+E*.5),Ghost,FLinearColor(1,1,1,.42f));
  }
  if(Marked&&I){
   const FVector2D C(R.Max.X-11.*K,R.Min.Y+11.*K);const double D=7.*K;
   Lines(4,{FVector2f(C+FVector2D(-D,0)),FVector2f(C+FVector2D(0,-D)),FVector2f(C+FVector2D(D,0)),
    FVector2f(C+FVector2D(0,D)),FVector2f(C+FVector2D(-D,0))},Bright,3.);
  }
 };
 for(int32 S=0;S<4;++S){
  const FBox2D R=L.Worn(S);
  Cell(R,WornIn(S),Hover==FHit{EHit::Worn,S},false,Icon(*FString::Printf(TEXT("ghost%d"),S)));
  Write(5,WornNames[S],FVector2D(R.GetCenter().X,R.Max.Y+6.*K),15.f,.5f,Muted,false);
 }
 Write(5,TEXT("PLECAK"),L.At(450.,FSheetLayout::Top+248.),18.f,.5f,Muted,true);
 Write(5,TEXT("PAS"),L.At(450.,FSheetLayout::Top+756.),18.f,.5f,Muted,true);
 for(int32 C=0;C<AshenSheet::CellCount;++C){
  const FSheetItem* I=InCell(C);
  const FBox2D R=L.Cell(C);
  Cell(R,I,Hover==FHit{EHit::Cell,C},I&&IsWorn(*I),nullptr);
  if(C>=AshenSheet::FirstBelt)
   Write(5,FString::FromInt(C-AshenSheet::FirstBelt+1),R.Min+FVector2D(7.,2.)*K,14.f,0.f,Muted,true);
 }
 if(!ItemsKnown)Write(5,TEXT("Gra nie przysłała jeszcze ekwipunku."),L.At(450.,FSheetLayout::Top+500.),20.f,.5f,Text,true);

 // The three panels of the game: its own tabs, icons, level gems and joints.
 static const TCHAR* const TabIcon[3]={TEXT("tab0"),TEXT("tab1"),TEXT("tab2")};
 for(int32 T=0;T<3;++T){
  const FBox2D R=L.Tree(45.+59.*T,6.,50.,58.);
  const bool Here=T==Page,Over=Hover==FHit{EHit::Tab,T};
  if(const FSlateBrush* B=Icon(TabIcon[T]))Draw(3,R,B,Here?FLinearColor::White:FLinearColor(1,1,1,Over?.85f:.5f));
  bool CanBuy=false;
  for(const auto& Pair:Skills)CanBuy=CanBuy||(Pair.Value.Panel==T&&(SkillState(Pair.Key).state&AshenSheet::CanBuy));
  if(CanBuy){
   const FVector2D C(R.Max.X-8.*K,R.Min.Y+10.*K);
   for(double D=6.;D>0.;D-=2.)Ring(4,C,D*K,Bright,2.5);
  }
 }
 {
  const FString Title=TabNames.IsValidIndex(Page)?TabNames[Page]:FString();
  float Pt=19.f;
  while(Pt>13.f&&Measure->Measure(Title,FUiFont::Get(Pt,K,true)).X>180.*FSheetLayout::TreeK*L.K)Pt-=1.f;
  Write(5,Title,L.Tree(214.,19.,0.,0.).Min,Pt,0.f,Text,true);
 }
 for(const auto& Pair:Skills){
  const FSkillArt& A=Pair.Value;
  if(A.Panel!=Page)continue;
  const AshenSheet::Skill S=SkillState(Pair.Key);
  const bool Owned=S.level>0,CanBuy=(S.state&AshenSheet::CanBuy)!=0,Locked=(S.state&AshenSheet::NeedsSkill)!=0;
  const bool Over=Hover==FHit{EHit::Skill,Pair.Key},Chosen=SelectedSkill==Pair.Key;
  const FBox2D R=L.Tree(A.Rect.X,A.Rect.Y,A.Rect.Z,A.Rect.W);
  const FVector2D C=R.GetCenter();const double Rad=R.GetSize().X*.5;
  if(const FSlateBrush* B=Icons.Find(A.Key+(Owned?TEXT("_on"):TEXT("_off"))))
   Draw(3,R,B,!Fresh()?FLinearColor(1,1,1,.35f):Owned||CanBuy?FLinearColor::White
    :Locked?FLinearColor(.28f,.25f,.22f,1.f):FLinearColor(.72f,.68f,.62f,1.f));
  if(CanBuy){Ring(4,C,Rad+2.*K,Bright,5.);Ring(4,C,Rad+8.*K,Gold.CopyWithNewOpacity(.55f),2.);}
  if(Chosen)Ring(4,C,Rad+13.*K,Text,2.5);
  else if(Over)Ring(4,C,Rad+13.*K,Text.CopyWithNewOpacity(.55f),2.);
  for(int32 P=0;P<A.Pips.Num();++P){
   const FVector4& V=A.Pips[P];
   if(const FSlateBrush* B=Icon(P<S.level?TEXT("pip_on"):TEXT("pip_off")))
    Draw(4,L.Tree(V.X,V.Y,V.Z,V.W),B,Fresh()?FLinearColor::White:FLinearColor(1,1,1,.35f));
  }
  if(CanBuy&&S.cost!=255){
   const FVector2D At(R.Max.X-4.*K,R.Max.Y-6.*K);
   const FBox2D Badge(At-FVector2D(22.,17.)*K,At+FVector2D(22.,17.)*K);
   Draw(5,Badge,White,Leather);Edge(6,Badge,Bright,2.);
   Write(7,FString::FromInt(S.cost),FVector2D(At.X,At.Y-16.*K),18.f,.5f,Bright,true);
  }
 }

 // The middle: the skill under the pointer, else what was chosen.
 const double MX=FSheetLayout::MidX,MC=MX+300.,Top=FSheetLayout::Top;
 const int32 Looked=Hover.Kind==EHit::Skill?Hover.N:SelectedSkill;
 const FSheetItem* Item=Hover.Kind==EHit::Skill?nullptr:ById(SelectedId);
 const FSkillArt* Skill=Item?nullptr:Skills.Find(Looked);
 auto Button=[&](const FBox2D& R,const FString& Label,bool Able,EHit Kind,float Pt){
  const bool Over=Hover.Kind==Kind;
  Draw(2,R,White,Able?(Over?FUiPalette::Srgb(0x6A,0x4C,0x22):Warm):Leather);
  Edge(3,R,Able?(Over?Bright:Gold):Gold.CopyWithNewOpacity(.25f),Able?2.5:1.5);
  Write(5,Label,FVector2D(R.GetCenter().X,R.GetCenter().Y-Pt*.72f*K),Pt,.5f,Able?Text:Muted.CopyWithNewOpacity(.75f),true);
 };
 auto Plate=[&](const FSlateBrush* Brush,const FVector2D& Extent,const FLinearColor& Tint){
  const FBox2D R=L.Box(MC-130.,Top+60.,260.,216.);
  Draw(2,R,White,Leather);Edge(3,R,Gold.CopyWithNewOpacity(.45f),1.5);
  if(Brush){const FVector2D C=R.GetCenter(),E=Extent*K;Draw(3,FBox2D(C-E*.5,C+E*.5),Brush,Tint);}
 };
 auto Heading=[&](const FString& Str){
  float Pt=30.f;
  while(Pt>20.f&&Measure->Measure(Str,FUiFont::Get(Pt,K,true)).X>500.*L.K)Pt-=2.f;
  Write(5,Str,L.At(MC,Top+296.),Pt,.5f,Text,true);
 };
 // A sentence about the chosen thing does not stand under another one's description.
 const bool Telling=!Note.IsEmpty()&&NowSec()<NoteUntil&&(Hover.Kind!=EHit::Skill||Hover.N==SelectedSkill);
 if(Item){
  const FItemText* T=Item->Spell>0?nullptr:Texts.Find(Item->Model);
  Plate(Art(*Item),FVector2D(220.,190.),FLinearColor::White);
  Heading(ItemName(*Item));
  const uint8 U=Usable(*Item);
  const bool OnBelt=Item->Cell>=AshenSheet::FirstBelt&&Item->Cell<AshenSheet::CellCount;
  FString Where=IsWorn(*Item)?FString(TEXT("Założone")):(U&AshenSheet::CannotUse)?FString(TEXT("Brakuje wymaganej umiejętności"))
   :OnBelt?FString::Printf(TEXT("Na pasie, klawisz %d"),Item->Cell-AshenSheet::FirstBelt+1):FString(TEXT("W plecaku"));
  if(Item->Count>1)Where+=FString::Printf(TEXT("  ·  sztuk: %d"),Item->Count);
  Write(5,Where,L.At(MC,Top+344.),18.f,.5f,(U&AshenSheet::CannotUse)?Red:IsWorn(*Item)?Bright:Muted,false);
  const FString Body=Item->Spell>0?FString(TEXT("Zaklęcie. Wybierz je, aby było pod ręką."))
   :T?T->Text:FString();
  Paragraph(Body,MX+62.,Top+394.,476.,Top+(Telling?680.:730.),18.f,Text);
  const bool Able=Closed().IsEmpty()&&Item->Index>=0;
  Button(L.Primary(),TEXT("Załóż / Użyj"),Able&&(U&AshenSheet::CanUse)&&!(U&(AshenSheet::Equipped|AshenSheet::CannotUse)),EHit::Primary,22.f);
  Button(L.Second(0),OnBelt?TEXT("Zdejmij z pasa"):TEXT("Na pas"),Closed().IsEmpty(),EHit::Belt,18.f);
  Button(L.Second(1),TEXT("Upuść"),Able&&!IsWorn(*Item),EHit::Drop,18.f);
 }else if(Skill){
  const AshenSheet::Skill S=SkillState(Looked);
  Plate(Icons.Find(Skill->Key+(S.level>0?TEXT("_on"):TEXT("_off"))),FVector2D(156.,156.),FLinearColor::White);
  Heading(Skill->Name);
  const int32 Max=Fresh()&&S.max?S.max:FMath::Max(1,Skill->Text.Num());
  Write(5,Fresh()?FString::Printf(TEXT("Poziom %d z %d"),int32(S.level),Max):FString::Printf(TEXT("Poziomów: %d"),Max),
   L.At(MC,Top+344.),18.f,.5f,S.level>0?Bright:Muted,false);
  double Y=Top+394.;
  for(int32 N=0;N<Skill->Text.Num();++N){
   const bool Has=N<S.level,Next=N==S.level;
   // A long tree of levels shows what is next in full, the rest in one glance.
   if(Skill->Text.Num()>1){
    if(Y>Top+690.)break;
    Write(5,FString::Printf(TEXT("Poziom %d%s"),N+1,Has?TEXT("  ·  masz"):TEXT("")),L.At(MX+62.,Y),16.f,0.f,Has?Bright:Next?Gold:Muted,true);
    Y+=28.;
   }
   Y=Paragraph(Skill->Text[N],MX+62.,Y,476.,Top+716.,Skill->Text.Num()>1?16.f:19.f,Has||Next?Text:Muted)+12.;
  }
  const FString Why=Blocked(Looked);
  if(!Why.IsEmpty()&&!Telling)Write(5,Why,L.At(MC,Top+724.),17.f,.5f,(S.state&AshenSheet::AtMax)?Muted:Red,false);
  const bool Hovering=Looked!=SelectedSkill;
  const FString Price=(S.state&AshenSheet::AtMax)?FString(TEXT("Kupione"))
   :S.cost!=255&&Fresh()?FString::Printf(TEXT("Kup  ·  %d pkt"),int32(S.cost)):FString(TEXT("Kup"));
  // Only looked at: no button that could pass for a locked one.
  if(Hovering&&Why.IsEmpty()){
   Write(5,FString::Printf(TEXT("Koszt: %d pkt"),int32(S.cost)),L.At(MC,Top+768.),22.f,.5f,Bright,true);
   Write(5,TEXT("Kliknij, aby wybrać. Dwuklik kupuje."),L.At(MC,Top+826.),16.f,.5f,Text,false);
  }else Button(L.Primary(),Price,Why.IsEmpty()&&Closed().IsEmpty()&&!Hovering,EHit::Primary,22.f);
 }else{
  Write(5,TEXT("Wybierz przedmiot"),L.At(MC,Top+390.),24.f,.5f,Muted,true);
  Write(5,TEXT("albo umiejętność."),L.At(MC,Top+430.),24.f,.5f,Muted,true);
 }
 if(Telling)Write(5,Note,L.At(MC,Top+716.),18.f,.5f,NoteBad?Red:Bright,true);

 if(!Fresh()&&NowSec()-OpenedAt>.3){
  const FBox2D R=L.Box(MX-330.,-96.,1260.,82.);
  Draw(6,R,White,FUiPalette::Srgb(0x2A,0x12,0x0D));Edge(7,R,Red,2.);
  Write(8,TEXT("Gra nie przysyła danych karty. Zakupy i zakładanie chwilowo nie działają."),
   FVector2D(R.GetCenter().X,R.GetCenter().Y-15.*K),20.f,.5f,Text,true);
 }
 Write(5,TEXT("Tab / Esc  zamknij   ·   dwuklik lub prawy klik  załóż, użyj, kup   ·   przeciągnij  przenieś   ·   1–9  na pas"),
  L.At(FSheetLayout::W*.5,FSheetLayout::Top+FSheetLayout::PanelH+38.),18.f,.5f,Muted,false);
 if(const FSlateBrush* Held=Dragged?Art(*Dragged):nullptr){
  const FVector2D E=FVector2D(100.,86.)*K;
  Draw(9,FBox2D(Pointer-E*.5,Pointer+E*.5),Held,FLinearColor(1,1,1,.92f));
 }
 return Layer+10;
}

inline int32 SAshenSheet::OnPaint(const FPaintArgs&,const FGeometry& G,const FSlateRect&,FSlateWindowElementList& Out,
  int32 Layer,const FWidgetStyle&,bool) const{
 return Owner?Owner->Paint(G,Out,Layer):Layer;
}
inline FReply SAshenSheet::OnMouseButtonDown(const FGeometry& G,const FPointerEvent& E){
 if(!Owner)return FReply::Unhandled();
 Owner->Press(FSheetLayout::Of(G.GetLocalSize()),G.AbsoluteToLocal(E.GetScreenSpacePosition()),E.GetEffectingButton(),false);
 Invalidate(EInvalidateWidgetReason::Paint);
 return Owner->DragId?FReply::Handled().CaptureMouse(SharedThis(this)):FReply::Handled();
}
inline FReply SAshenSheet::OnMouseButtonDoubleClick(const FGeometry& G,const FPointerEvent& E){
 if(!Owner)return FReply::Unhandled();
 Owner->Press(FSheetLayout::Of(G.GetLocalSize()),G.AbsoluteToLocal(E.GetScreenSpacePosition()),E.GetEffectingButton(),true);
 Invalidate(EInvalidateWidgetReason::Paint);
 return FReply::Handled();
}
inline FReply SAshenSheet::OnMouseButtonUp(const FGeometry& G,const FPointerEvent& E){
 if(!Owner)return FReply::Unhandled();
 if(E.GetEffectingButton()!=EKeys::LeftMouseButton)return FReply::Handled();
 Owner->Release(FSheetLayout::Of(G.GetLocalSize()),G.AbsoluteToLocal(E.GetScreenSpacePosition()));
 Invalidate(EInvalidateWidgetReason::Paint);
 return FReply::Handled().ReleaseMouseCapture();
}
inline FReply SAshenSheet::OnMouseMove(const FGeometry& G,const FPointerEvent& E){
 if(!Owner)return FReply::Unhandled();
 Owner->Moved(FSheetLayout::Of(G.GetLocalSize()),G.AbsoluteToLocal(E.GetScreenSpacePosition()));
 Invalidate(EInvalidateWidgetReason::Paint);
 return FReply::Handled();
}
inline FReply SAshenSheet::OnMouseWheel(const FGeometry&,const FPointerEvent& E){
 if(!Owner)return FReply::Unhandled();
 Owner->Page=(Owner->Page+(E.GetWheelDelta()<0.f?1:2))%3;
 Invalidate(EInvalidateWidgetReason::Paint);
 return FReply::Handled();
}
inline void SAshenSheet::OnMouseLeave(const FPointerEvent&){
 if(Owner&&!Owner->DragId)Owner->Hover={};
}

} // namespace Ashen
