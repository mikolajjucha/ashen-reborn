#pragma once

// In-game interface fed by the plugin's UI01 datagram (UDP 28024): the compact
// auto-fading quick belt above the reserved subtitle lane, symmetric active
// weapon (bottom-left) and spell (bottom-right) slots, and the game's own
// character sheet, books and objectives shown from the hidden window.
//
// Protocols IN02 / UI01 / UF01 / UP01 are unchanged.
// Art: Private/Hud/ui_* from Tools/ui_export.py. RB_UI=0 switches this off.
// RB_UI_AUTOHIDE=0 keeps the belt always visible.
// O: the objectives are drawn here from OB01 (AshenGoals.h) in the frame of the
// game's book (Tools/goals_export.py); RB_UI_GOALS=0 shows the game's picture.
// A picture that stops coming is dropped after 1.5 s, a line of text stands in
// and the request goes on, so it returns by itself. RB_UI_RETRY=0: as before.
// RB_UI_SHOW=goals keeps the list open, for screenshots without a keyboard.
// Tab (or I) opens the sheet of AshenSheet.h; RB_UI_SHEET=0 sends Tab to the
// game and shows its picture, as before.

#include "Common/UdpSocketBuilder.h"
#include "CoreMinimal.h"
#include "Dom/JsonObject.h"
#include "Engine/Engine.h"
#include "Engine/GameViewportClient.h"
#include "Engine/Texture2D.h"
#include "Fonts/FontMeasure.h"
#include "Framework/Application/SlateApplication.h"
#include "GameFramework/PlayerController.h"
#include "GameFramework/PlayerInput.h"
#include "ImageUtils.h"
#include "InputCoreTypes.h"
#include "Misc/FileHelper.h"
#include "Misc/Paths.h"
#include "Rendering/DrawElements.h"
#include "Serialization/JsonSerializer.h"
#include "SocketSubsystem.h"
#include "Sockets.h"
#include "Styling/CoreStyle.h"
#include "UObject/StrongObjectPtr.h"
#include "Widgets/SLeafWidget.h"
#include "AshenGoals.h"
#include "AshenUiLayout.h"
#include "AshenUiNotes.h"
#include "AshenUse.h"
#include "AshenSheet.h"

#if PLATFORM_LINUX
#include <fcntl.h>
#include <time.h>
#include <unistd.h>
#endif

namespace Ashen {

struct FUiItem {int32 Id=0,Slot=0;uint32 Model=0;int32 Count=0,Spell=0;uint32 Flags=0;};
struct FUiState {
 enum : uint32 {Inventory=1,Sheet=2,Book=4,Tutorial=8,Client=16,Stopped=32,Spell=64,Dead=128,Panels=256,
  Belt=512}; // the wheel holds the belt open; bits 16..19: the cell it points at
 uint32 Seq=0,Flags=0,ActiveModel=0;
 uint32 Blocked=0; // the game's m_iDisableInventoryBits: nonzero, no inventory now
 int32 MainSpell=0,CurSpell=0,Active=0,SkillPoints=0,Health=0;
 TArray<FUiItem> Items;
 // One malformed field rejects the datagram, so the last good state stays.
 static bool Decode(const uint8* Raw,int32 N,FUiState& Out){
  constexpr int32 Head=48,Size=24;
  if(N<Head||FMemory::Memcmp(Raw,"UI01",4)!=0)return false;
  auto At=[Raw](int32 O){return uint32(Raw[O])|uint32(Raw[O+1])<<8|uint32(Raw[O+2])<<16|uint32(Raw[O+3])<<24;};
  const uint32 Count=At(44);
  if(Count>50||N!=Head+int32(Count)*Size||At(12)&~0xf03ffu||(At(12)>>16)>8)return false;
  FUiState S;
  S.Seq=At(4);S.Flags=At(12);S.MainSpell=int32(At(16));S.CurSpell=int32(At(20));S.Active=int32(At(24));
  S.ActiveModel=At(28);S.SkillPoints=int32(At(32));S.Health=int32(At(36));S.Blocked=At(40);
  for(uint32 I=0;I<Count;++I){
   const int32 O=Head+int32(I)*Size;
   FUiItem Item;
   Item.Id=int32(At(O));Item.Slot=int32(At(O+4));Item.Model=At(O+8);Item.Count=int32(At(O+12));
   Item.Spell=int32(At(O+16));Item.Flags=At(O+20);
   if(Item.Id<1||Item.Id>4095||Item.Slot<0||Item.Slot>255||Item.Count<0||Item.Spell<0||Item.Spell>32)return false;
   S.Items.Add(Item);
  }
  Out=MoveTemp(S);return true;
 }
};

class FInventory;
class SAshenInventory : public SLeafWidget {
public:
 SLATE_BEGIN_ARGS(SAshenInventory){}
 SLATE_END_ARGS()
 void Construct(const FArguments&,const FInventory* In){Owner=In;SetCanTick(false);}
 virtual FVector2D ComputeDesiredSize(float) const override{return FVector2D(64.,64.);}
 virtual int32 OnPaint(const FPaintArgs&,const FGeometry& G,const FSlateRect&,FSlateWindowElementList& Out,
  int32 Layer,const FWidgetStyle&,bool) const override;
 int32 PaintGoals(const FGeometry& G,FSlateWindowElementList& Out,int32 Layer,const FUiLayout& L,float Fade) const;
 const FInventory* Owner=nullptr;
};

class FInventory {
 friend class SAshenInventory;
 struct FArt {int32 Cell=-1;FString Name;};
 enum class EView : uint8 {None,Sheet,Reading,Objectives};
 static constexpr int32 BeltFirst=39,BeltCells=9;
 static constexpr float ObjectivesSeconds=8.f,GoalsSeconds=20.f;
 static constexpr double BeltHoldSec=4.5;

 bool Enabled=false;
 FSocket* Socket=nullptr;
 TSharedPtr<FInternetAddr> InputAddr,PanelAddr;
 TSharedPtr<SAshenInventory> Widget;
 FUiState State;
 double StateAt=-10.,BeltWakeAt=-10.,LastUpdate=0.;
 uint64 PolledFrame=0;
 bool GameplayVisible=false,Live=false,PaintDirty=true,HadInitialSig=false;
 uint64 LastBeltSig=0;
 float BeltAlpha=0.f;

 TStrongObjectPtr<UTexture2D> ItemsTexture,BeltTexture,SelectTexture,PanelTexture;
 TArray<FSlateBrush> Cells;
 FSlateBrush BeltBrush,SelectBrush,PanelBrush;
 TStrongObjectPtr<UTexture2D> BookTexture;
 FSlateBrush BookBrush;
 FGoals Goals;
 double GoalsAt=-10.;
 bool GoalsOn=true,Retry=true,Exact=true,GoalsHeld=false;
 uint32 SinceMs=0;       // the helper's clock when the view opened
 double PictureAt=0.;    // when the last new picture arrived
 uint16 LastX=32768,LastY=32768;
 TMap<uint32,FArt> Models;
 TMap<int32,FArt> Spells;

 EView View=EView::None;
 bool Capturing=false,Swallow=false,HasPicture=false,Blank=false;
 uint32 EscTap=0,Blocked=0;
 bool PrevObjectives=false,PrevWant=false;
 double ViewSince=0.,ObjectivesUntil=0.,WantAt=0.,OpenAt=0.;
 uint32 Sent=0,FirstFrame=0,ShownFrame=0;
 int File=-1;
 FString SharedPath;
 FIntPoint Picture=FIntPoint(1280,720);

 FSheet Card; // the character sheet drawn here
 bool CardEsc=false;
 FUiNotes Notes;
 FUse Use; // the prompt for E, notices and the stealth eye (TG01, OB01)
 TWeakObjectPtr<APlayerController> Player;
 bool Lost=false,PictureSaid=false,TextShown=false;
 static double NowSec(){return FPlatformTime::Seconds();}

 static uint64 BeltSignature(const FUiState& S){
  uint64 H=1469598103934665603ULL;
  auto Mix=[&H](uint64 V){H=(H^V)*1099511628211ULL;};
  Mix(uint64(S.Active));Mix(uint64(S.MainSpell));Mix(uint64(S.ActiveModel));
  Mix(uint64(S.Flags&(FUiState::Inventory|FUiState::Spell|FUiState::Belt|0xf0000u)));
  for(const FUiItem& It:S.Items){
   if(It.Slot>=BeltFirst&&It.Slot<BeltFirst+BeltCells){
    Mix(uint64(It.Slot));Mix(uint64(It.Id));Mix(uint64(It.Count));Mix(uint64(It.Spell));Mix(uint64(It.Flags&1u));
   }
  }
  return H;
 }

 // Which item lies in which cell; equipped ones have cells of their own.
 static uint32 Places(const FUiState& S){
  uint32 Sum=uint32(S.Items.Num());
  for(const FUiItem& Item:S.Items)Sum+=HashCombine(uint32(Item.Id),uint32(Item.Slot)<<16|uint32(Item.Count));
  return Sum;
 }
 FUiNotes::FNow Snapshot() const{
  FUiNotes::FNow S;
  S.Live=Live;S.Panel=Capturing;
  if(!Live)return S;
  S.Flags=State.Flags;S.Blocked=State.Blocked;S.Active=State.Active;S.MainSpell=State.MainSpell;S.Items=State.Items.Num();
  for(const FUiItem& Item:State.Items){
   const int32 Cell=Item.Slot-BeltFirst;
   if(Cell>=0&&Cell<BeltCells)S.Filled|=1u<<Cell;
  }
  return S;
 }
 void NotePicture(){
  if(View==EView::None||PictureSaid)return;
  const bool Got=HasPicture&&!Blank;
  if(!Got&&NowSec()-ViewSince<1.)return;
  PictureSaid=true;
  Notes.Picture(*FString::Printf(TEXT("picture %s after %.0f ms %dx%d"),
   Got?TEXT("shown"):HasPicture?TEXT("black"):TEXT("missing"),(NowSec()-ViewSince)*1000.,Picture.X,Picture.Y));
 }
 bool Fresh() const{return NowSec()-StateAt<1.;}
 // The game repeats OB01 every half second; without it (RB_NOTICES=0) its own picture is shown.
 bool NativeGoals() const{return GoalsOn&&NowSec()-GoalsAt<2.;}
 // CLOCK_MONOTONIC in milliseconds, as ui_panel.py stamps its pictures.
 static uint32 ClockMs(){
#if PLATFORM_LINUX
  timespec T;clock_gettime(CLOCK_MONOTONIC,&T);
  return uint32(uint64(T.tv_sec)*1000u+uint64(T.tv_nsec)/1000000u);
#else
  return 0;
#endif
 }
 bool Polled() const{return PolledFrame&&GFrameCounter-PolledFrame<=2;}

 UTexture2D* Image(const FString& Path,FSlateBrush& Brush){
  UTexture2D* Texture=FPaths::FileExists(Path)?FImageUtils::ImportFileAsTexture2D(Path):nullptr;
  if(!Texture)return nullptr;
  Brush.SetResourceObject(Texture);
  Brush.ImageSize=FVector2D(Texture->GetSizeX(),Texture->GetSizeY());
  Brush.DrawAs=ESlateBrushDrawType::Image;
  return Texture;
 }
 void LoadArt(const FString& Dir){
  FSlateBrush Atlas;
  ItemsTexture=TStrongObjectPtr<UTexture2D>(Image(Dir/TEXT("ui_items.png"),Atlas));
  BeltTexture=TStrongObjectPtr<UTexture2D>(Image(Dir/TEXT("ui_belt.png"),BeltBrush));
  SelectTexture=TStrongObjectPtr<UTexture2D>(Image(Dir/TEXT("ui_select.png"),SelectBrush));
  BookTexture=TStrongObjectPtr<UTexture2D>(Image(Dir/TEXT("ui_book.png"),BookBrush));
  FString Text;TSharedPtr<FJsonObject> Root;
  if(!FFileHelper::LoadFileToString(Text,*(Dir/TEXT("ui_items.json")))||
     !FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Text),Root)||!Root.IsValid())return;
  const TArray<TSharedPtr<FJsonValue>>* Size=nullptr;int32 Columns=0;
  if(ItemsTexture.IsValid()&&Root->TryGetArrayField(TEXT("cell"),Size)&&Size->Num()==2&&
     Root->TryGetNumberField(TEXT("columns"),Columns)&&Columns>0){
   const float W=float((*Size)[0]->AsNumber()),H=float((*Size)[1]->AsNumber());
   const float TW=float(ItemsTexture->GetSizeX()),TH=float(ItemsTexture->GetSizeY());
   if(W>=1.f&&H>=1.f)for(int32 I=0;I<Columns*int32(TH/H);++I){
    FSlateBrush B=Atlas;
    const float X=float(I%Columns)*W,Y=float(I/Columns)*H;
    B.ImageSize=FVector2D(W,H);
    B.SetUVRegion(FBox2f(FVector2f(X/TW,Y/TH),FVector2f((X+W)/TW,(Y+H)/TH)));
    Cells.Add(B);
   }
  }
  auto Read=[&](const TCHAR* Field,TFunctionRef<void(const FString&,const FArt&)> Add){
   const TSharedPtr<FJsonObject>* Map=nullptr;
   if(!Root->TryGetObjectField(Field,Map))return;
   for(const auto& Pair:(*Map)->Values){
    const TSharedPtr<FJsonObject>* Entry=nullptr;
    if(!Pair.Value.IsValid()||!Pair.Value->TryGetObject(Entry))continue;
    FArt Art;
    (*Entry)->TryGetNumberField(TEXT("cell"),Art.Cell);(*Entry)->TryGetStringField(TEXT("name"),Art.Name);
    if(!Cells.IsValidIndex(Art.Cell))Art.Cell=-1;
    Add(FString(Pair.Key),Art);
   }
  };
  Read(TEXT("items"),[this](const FString& Key,const FArt& Art){Models.Add(FParse::HexNumber(*Key),Art);});
  Read(TEXT("spells"),[this](const FString& Key,const FArt& Art){Spells.Add(FCString::Atoi(*Key),Art);});
 }
 const FArt* Find(const FUiItem& Item) const{
  return Item.Spell>0?Spells.Find(Item.Spell):Item.Model?Models.Find(Item.Model):nullptr;
 }

 void CloseFile(){
#if PLATFORM_LINUX
  if(File>=0)close(File);
#endif
  File=-1;
 }
 void ReadPicture(){
#if PLATFORM_LINUX
  if(File<0){
   if(NowSec()-OpenAt<.1)return;
   OpenAt=NowSec();
   File=open(TCHAR_TO_UTF8(*SharedPath),O_RDONLY|O_CLOEXEC|O_NOFOLLOW);
   if(File<0)return;
  }
  struct FHeader {char Magic[4];uint32 Width,Height,Stride,Frame,Index,Ms,Blank;} Head,After;
  if(pread(File,&Head,sizeof Head,0)!=ssize_t(sizeof Head)||FMemory::Memcmp(Head.Magic,"UF01",4)!=0)return;
  // A picture from before the view opened shows the game without the panel.
  const bool Old=Retry&&int32(Head.Ms-SinceMs)<0;
  if(Old||Head.Frame==ShownFrame||Head.Frame==FirstFrame){
   // The helper makes a new file when the size changes or after a restart.
   if(NowSec()-OpenAt>(Retry?.3:1.)){CloseFile();OpenAt=0.;}
   return;
  }
  if(Head.Width<320||Head.Width>8192||Head.Height<200||Head.Height>8192||Head.Stride!=Head.Width*4||Head.Index>1)return;
  const SIZE_T Size=SIZE_T(Head.Stride)*Head.Height;
  uint8* Data=static_cast<uint8*>(FMemory::Malloc(Size));
  const bool Read=pread(File,Data,Size,off_t(64+Head.Index*Size))==ssize_t(Size)&&
   pread(File,&After,sizeof After,0)==ssize_t(sizeof After)&&After.Frame-Head.Frame<2u;
  if(!Read){FMemory::Free(Data);return;}
  OpenAt=NowSec();ShownFrame=Head.Frame;Blank=Head.Blank!=0;
  for(SIZE_T I=3;I<Size;I+=4)Data[I]=255;
  if(!PanelTexture.IsValid()||PanelTexture->GetSizeX()!=int32(Head.Width)||PanelTexture->GetSizeY()!=int32(Head.Height)){
   UTexture2D* Texture=UTexture2D::CreateTransient(int32(Head.Width),int32(Head.Height),PF_B8G8R8A8);
   if(!Texture){FMemory::Free(Data);return;}
   Texture->SRGB=true;Texture->Filter=TF_Bilinear;Texture->NeverStream=true;Texture->UpdateResource();
   PanelTexture=TStrongObjectPtr<UTexture2D>(Texture);
   PanelBrush.SetResourceObject(Texture);PanelBrush.DrawAs=ESlateBrushDrawType::Image;
   PanelBrush.ImageSize=FVector2D(Head.Width,Head.Height);
   Picture=FIntPoint(int32(Head.Width),int32(Head.Height));
  }
  FUpdateTextureRegion2D* Region=new FUpdateTextureRegion2D(0,0,0,0,Head.Width,Head.Height);
  PanelTexture->UpdateTextureRegions(0,1,Region,Head.Stride,4,Data,[](uint8* D,const FUpdateTextureRegion2D* R){
   FMemory::Free(D);delete R;});
  if(Lost){Lost=false;Notes.Picture(TEXT("picture back"));}
  HasPicture=true;PictureAt=NowSec();
#endif
 }
 void DropLostPicture(){
  if(!Retry||!HasPicture||NowSec()-PictureAt<1.5)return;
  HasPicture=false;Lost=PictureSaid=true;PaintDirty=true;
  Notes.Picture(TEXT("picture lost, asking again"));
 }
 void Want(bool On){
  if(On==PrevWant&&(!On||NowSec()-WantAt<.1))return;
  PrevWant=On;WantAt=NowSec();
  const uint8 Bytes[8]={'U','P','0','1',uint8(On?1:0),0,0,0};
  int32 Done=0;
  if(!PanelAddr.IsValid())PanelAddr=FIPv4Endpoint(FIPv4Address::InternalLoopback,28025).ToInternetAddr();
  Socket->SendTo(Bytes,sizeof Bytes,Done,*PanelAddr);
 }
 void SetView(EView Next){
  if(Next==View)return;
  // The list of objectives and a panel of the game share no picture.
  if(View==EView::None||Next==EView::None||(Retry&&(View==EView::Objectives||Next==EView::Objectives))){
   HasPicture=false;Blank=false;FirstFrame=ShownFrame;ViewSince=NowSec();SinceMs=ClockMs();CloseFile();OpenAt=0.;
  }
  View=Next;PaintDirty=true;PictureSaid=Lost=false;
  static const TCHAR* const Names[4]={TEXT("closed"),TEXT("sheet"),TEXT("book or tutorial"),TEXT("objectives")};
  Notes.Picture(Names[int32(Next)]);
 }
 void Capture(APlayerController* PC,bool On,bool MenuOpen){
  if(On==Capturing)return;
  Capturing=On;Swallow=true;Blocked=~0x6fu;
  if(MenuOpen||!GEngine||!GEngine->GameViewport)return;
  if(On){
   FInputModeGameAndUI Mode;
   Mode.SetLockMouseToViewportBehavior(EMouseLockMode::DoNotLock);Mode.SetHideCursorDuringCapture(false);
   PC->SetInputMode(Mode);PC->bShowMouseCursor=true;
   GEngine->GameViewport->SetMouseCaptureMode(EMouseCaptureMode::NoCapture);
   int32 W=0,H=0;PC->GetViewportSize(W,H);
   PC->SetMouseLocation(W/2,H/2);
  }else{
   PC->SetInputMode(FInputModeGameOnly());PC->bShowMouseCursor=false;
  }
  if(FSlateApplication::IsInitialized())FSlateApplication::Get().SetAllUserFocusToGameViewport();
 }
 // Tab and Esc belong to the sheet of AshenSheet.h; the game never hears them.
 void CardKeys(APlayerController* PC,bool MenuOpen,bool Reading,bool GameSheet){
  const bool Dead=Live&&(State.Flags&FUiState::Dead)!=0;
  const bool Open=PC->WasInputKeyJustPressed(EKeys::Tab)||PC->WasInputKeyJustPressed(EKeys::I);
  const bool Esc=Card.IsOpen()&&PC->WasInputKeyJustPressed(EKeys::Escape);
  CardEsc=Esc;
  if(MenuOpen||Reading||GameSheet||Dead)Card.SetOpen(false);
  else if(Esc||(Open&&Card.IsOpen()))Card.SetOpen(false);
  else if(Open)Card.SetOpen(true);
  static const FKey Digits[9]={EKeys::One,EKeys::Two,EKeys::Three,EKeys::Four,EKeys::Five,EKeys::Six,EKeys::Seven,EKeys::Eight,EKeys::Nine};
  if(Card.IsOpen())for(int32 N=0;N<9;++N)if(PC->WasInputKeyJustPressed(Digits[N]))Card.BeltKey(N);
 }
 void CardTick(){
  Card.Receive();
  TArray<FSheetItem> Now;
  const bool Known=KnowsInventory();
  if(Known&&Card.IsOpen())for(const FUiItem& Item:State.Items){
   FSheetItem S;
   S.Id=Item.Id;S.Cell=Item.Slot;S.Index=AshenSheet::itemIndex(Item.Flags);S.Count=Item.Count;S.Spell=Item.Spell;
   S.Flags=Item.Flags;S.Model=Item.Model;
   if(const FArt* A=Find(Item)){S.Name=A->Name;if(A->Cell>=0)S.Icon=&Cells[A->Cell];}
   Now.Add(MoveTemp(S));
  }
  Card.Tick(MoveTemp(Now),Known);
 }
 FBox2D Fit(const FVector2D& Size) const{
  const double Scale=FMath::Min(Size.X/Picture.X,Size.Y/Picture.Y);
  const FVector2D Used(Picture.X*Scale,Picture.Y*Scale),Corner=(Size-Used)*.5;
  return FBox2D(Corner,Corner+Used);
 }

public:
 void Create(const FString& Base,const FString& Out){
  auto On=[](const TCHAR* Name){return FPlatformMisc::GetEnvironmentVariable(Name)!=TEXT("0");};
  Enabled=On(TEXT("RB_UI"));GoalsOn=On(TEXT("RB_UI_GOALS"));Retry=On(TEXT("RB_UI_RETRY"));Exact=On(TEXT("RB_UI_POINTER"));
  GoalsHeld=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_UI_SHOW"))==TEXT("goals");
  if(!Enabled||Socket||!GEngine||!GEngine->GameViewport)return;
  Socket=FUdpSocketBuilder(TEXT("Local-UI")).AsNonBlocking()
   .BoundToEndpoint(FIPv4Endpoint(FIPv4Address::InternalLoopback,28024)).WithReceiveBufferSize(65536).Build();
  if(!Socket){Enabled=false;UE_LOG(LogTemp,Warning,TEXT("Reborn UI: port 28024 busy, interface off"));return;}
  FUiFont::Init(Base);
  FString Session=Out;FPaths::NormalizeDirectoryName(Session);
  SharedPath=TEXT("/dev/shm/ashen-ui-")+FPaths::GetCleanFilename(Session);
  LoadArt(Base/TEXT("Hud"));Notes.Create();Use.Create(Base/TEXT("Hud"));Card.Create(Base);
  SAssignNew(Widget,SAshenInventory,this).Visibility(EVisibility::HitTestInvisible);
  GEngine->GameViewport->AddViewportWidgetContent(Widget.ToSharedRef(),104);
  UE_LOG(LogTemp,Display,TEXT("Reborn UI ready items=%d spells=%d icons=%d belt=%d"),
   Models.Num(),Spells.Num(),Cells.Num(),BeltTexture.IsValid()?1:0);
 }
 void Destroy(){
  if(Widget.IsValid()){
   Widget->Owner=nullptr;
   if(GEngine&&GEngine->GameViewport)GEngine->GameViewport->RemoveViewportWidgetContent(Widget.ToSharedRef());
  }
  Widget.Reset();CloseFile();Use.Destroy();Card.Destroy();
  ItemsTexture.Reset();BeltTexture.Reset();SelectTexture.Reset();PanelTexture.Reset();BookTexture.Reset();
  if(Socket){Socket->Close();ISocketSubsystem::Get(PLATFORM_SOCKETSUBSYSTEM)->DestroySocket(Socket);}
  Socket=nullptr;Enabled=false;
 }
 bool PanelOpen() const{return Enabled&&Capturing&&Polled();}
 // An open panel, and the key that has just closed it, keep Escape for themselves.
 bool OwnsEscape() const{return Enabled&&Card.On()&&(Capturing||Swallow);}
 const FUiState* RigItems() const{return KnowsInventory()?&State:nullptr;}
 bool KnowsInventory() const{return Enabled&&Live&&(State.Flags&FUiState::Inventory)!=0;}

 bool Poll(APlayerController* PC,bool MenuOpen){
  if(!Enabled)return false;
  PolledFrame=GFrameCounter;Player=PC;
  uint8 Raw[2048];int32 N=0;
  const double Now=NowSec();
  while(Socket->Recv(Raw,sizeof Raw,N)&&N>0){
   if(N>=4&&FMemory::Memcmp(Raw,"UI01",4)!=0){
    if(FGoals::Decode(Raw,N,Goals))GoalsAt=Now;
    Use.Receive(Raw,N);continue;
   }
   FUiState Next;
   if(!FUiState::Decode(Raw,N,Next)||(Fresh()&&int32(Next.Seq-State.Seq)<=0&&State.Seq-Next.Seq<600u))continue;
   const uint64 Sig=BeltSignature(Next);
   if(!HadInitialSig||Sig!=LastBeltSig){
    HadInitialSig=true;LastBeltSig=Sig;BeltWakeAt=Now;
   }
   if((Next.Flags&FUiState::Belt)!=0)BeltWakeAt=Now;
   if(View==EView::Sheet)Notes.Changed(State.SkillPoints,Next.SkillPoints,State.Active,Next.Active,Places(State),Places(Next));
   State=MoveTemp(Next);StateAt=Now;PaintDirty=true;
  }
  const bool PrevLive=Live;
  Live=Fresh();
  if(Live!=PrevLive)PaintDirty=true;
  const bool Known=Live&&(State.Flags&FUiState::Client)!=0&&(State.Flags&FUiState::Dead)==0;
  const bool Reading=Known&&(State.Flags&(FUiState::Book|FUiState::Tutorial))!=0;
  const bool Sheet=Known&&(State.Flags&FUiState::Sheet)!=0;
  if(GoalsHeld)ObjectivesUntil=Now+1.;
  if(!Live||MenuOpen||Reading||Sheet)ObjectivesUntil=0.;
  if(Card.On()){CardKeys(PC,MenuOpen,Reading,Sheet);CardTick();}
  Capture(PC,(Reading||Sheet||Card.IsOpen())&&!MenuOpen,MenuOpen);
  SetView(MenuOpen?EView::None:Reading?EView::Reading:Sheet?EView::Sheet:
   Now<ObjectivesUntil?EView::Objectives:EView::None);
  const bool Shown=View!=EView::None&&!(View==EView::Objectives&&NativeGoals());
  Want(Shown);
  if(Shown){ReadPicture();DropLostPicture();NotePicture();}
  Notes.Tick(Snapshot(),Now);
  if(!Capturing&&Swallow&&!PC->IsInputKeyDown(EKeys::Escape)&&!PC->IsInputKeyDown(EKeys::P))Swallow=false;
  return Capturing||(Swallow&&!MenuOpen)||CardEsc;
 }
 void Input(APlayerController* PC,FSocket* From,bool Active,uint32& Held,int32& DX,int32& DY){
  if(!Enabled||!From)return;
  uint32 Taps=0;int32 Wheel=0;uint16 X=32768,Y=32768;
  // Tab is the sheet's own key: it reaches the game only to close the game's sheet.
  if(Card.On()&&View!=EView::Sheet&&View!=EView::Reading)Held&=~(1u<<20);
  if(Card.IsOpen()){
   // Nothing goes to the game: no keys, no mouse, and no pointer of a game panel.
   Held=0;DX=DY=0;Blocked=~0x6fu;PrevObjectives=false;
   Notes.Keys(0,Snapshot(),NowSec());
   SendPanel(From,0,0,32768,32768,false);
   return;
  }
  const bool Esc=Active&&PC->IsInputKeyDown(EKeys::Escape);
  const bool Objectives=Active&&PC->IsInputKeyDown(EKeys::O);
  if(Active){
   if(PC->IsInputKeyDown(EKeys::LeftBracket))Taps|=1;
   if(PC->IsInputKeyDown(EKeys::RightBracket))Taps|=2;
   if(PC->PlayerInput)Wheel=FMath::Clamp(FMath::RoundToInt(PC->PlayerInput->GetRawKeyValue(EKeys::MouseWheelAxis)),-8,8);
  }
  if(Active){
   static const FKey Cells9[9]={EKeys::One,EKeys::Two,EKeys::Three,EKeys::Four,EKeys::Five,EKeys::Six,EKeys::Seven,EKeys::Eight,EKeys::Nine};
   if(Notes.Hints&&PC->IsInputKeyDown(EKeys::I)&&!Card.On())Held|=1u<<20;
   uint32 Keys=(Held&(1u<<20)||(!Card.On()&&PC->IsInputKeyDown(EKeys::Tab))?FUiNotes::Tab:0u)|(Objectives?FUiNotes::Objectives:0u)|
    (Wheel?FUiNotes::Wheel:0u)|(Taps&1?FUiNotes::Previous:0u)|(Taps&2?FUiNotes::Next:0u);
   for(int32 Cell=0;Cell<9;++Cell)if(PC->IsInputKeyDown(Cells9[Cell]))Keys|=FUiNotes::Belt<<Cell;
   Notes.Keys(Keys,Snapshot(),NowSec());
  }else Notes.Keys(0,Snapshot(),NowSec());
  if(!Esc)EscTap=0;
  else if(Capturing&&!EscTap)EscTap=View==EView::Reading?8:16;
  Blocked&=Held;Held&=~Blocked;
  if(Capturing&&Exact){
   // A click shorter than one slow frame is up again by now.
   if(PC->WasInputKeyJustPressed(EKeys::LeftMouseButton))Held|=1u<<9;
   if(PC->WasInputKeyJustPressed(EKeys::RightMouseButton))Held|=1u<<10;
  }
  if(Capturing){
   Taps|=EscTap;
   constexpr uint32 Allowed=1u<<5|1u<<6|1u<<9|1u<<10|1u<<12|1u<<20|0x1ffu<<21;
   Held&=Allowed;DX=DY=0;
   int32 W=0,H=0;float MX=0.f,MY=0.f;
   PC->GetViewportSize(W,H);
   if(Exact){X=LastX;Y=LastY;} // a pointer outside the window stays where it left
   if(W>0&&H>0&&PC->GetMousePosition(MX,MY)){
    if(Exact){MX+=.5f;MY+=.5f;} // the middle of the pixel under the pointer
    const FBox2D Box=Fit(FVector2D(W,H));
    X=uint16(FMath::Clamp((MX-Box.Min.X)/Box.GetSize().X,0.,1.)*65535.);
    Y=uint16(FMath::Clamp((MY-Box.Min.Y)/Box.GetSize().Y,0.,1.)*65535.);
    LastX=X;LastY=Y;
   }
  }else if(Objectives){
   Taps|=4;
   if(!PrevObjectives)ObjectivesUntil=NowSec()<ObjectivesUntil?0.:NowSec()+(NativeGoals()?GoalsSeconds:ObjectivesSeconds);
  }
  PrevObjectives=Objectives;
  SendPanel(From,Taps,Wheel,X,Y,Capturing);
 }
 // IN02: taps, wheel and the pointer over a panel of the game.
 void SendPanel(FSocket* From,uint32 Taps,int32 Wheel,uint16 X,uint16 Y,bool Panel){
  uint8 Bytes[20]={'I','N','0','2'};
  auto Put=[&Bytes](int32 At,uint32 Value,int32 Size){for(int32 I=0;I<Size;++I)Bytes[At+I]=uint8(Value>>(8*I));};
  Put(4,++Sent,4);Put(8,Taps,4);Put(12,uint32(Wheel),2);Put(14,X,2);Put(16,Y,2);Put(18,Panel?1:0,2);
  int32 Done=0;
  if(!InputAddr.IsValid())InputAddr=FIPv4Endpoint(FIPv4Address::InternalLoopback,28020).ToInternetAddr();
  From->SendTo(Bytes,sizeof Bytes,Done,*InputAddr);
 }
 void Update(bool Visible){
  const double Now=NowSec();
  const float Dt=LastUpdate>0.?float(FMath::Clamp(Now-LastUpdate,0.,0.1)):0.016f;
  LastUpdate=Now;
  if(GameplayVisible!=Visible){GameplayVisible=Visible;PaintDirty=true;}
  Use.Update(Player.Get(),Visible&&!Card.IsOpen()&&View!=EView::Sheet&&View!=EView::Reading&&!(View==EView::Objectives&&NativeGoals()),Live&&(State.Flags&FUiState::Dead)!=0,
   [this](uint32 Model){const FArt* A=Model?Models.Find(Model):nullptr;return A?A->Name:FString();});

  const double WakeAt=FMath::Max(BeltWakeAt,Notes.LastBeltKeyAt());
  const bool Picking=(State.Flags&FUiState::Belt)!=0;
  const bool Told=!Notes.Text(Now).IsEmpty();
  const bool WantBelt=GameplayVisible&&KnowsInventory()&&(State.Flags&FUiState::Dead)==0&&
   (!FUiConfig::AutoHide()||Picking||Told||(Now-WakeAt<BeltHoldSec));
  const float PrevAlpha=BeltAlpha;
  BeltAlpha=FMath::Clamp(BeltAlpha+Dt*(WantBelt?6.5f:-1.6f),0.f,1.f);
  if(FMath::Abs(BeltAlpha-PrevAlpha)>0.002f)PaintDirty=true;
  if(View!=EView::None)PaintDirty=true;
  if(Told||TextShown)PaintDirty=true;
  TextShown=Told;
  if(PaintDirty&&Widget.IsValid()){PaintDirty=false;Widget->Invalidate(EInvalidateWidgetReason::Paint);}
 }
};

// The objectives in the frame of the game's book: what is open first, then what
// is done; the list shrinks its type before it would leave the frame.
inline int32 SAshenInventory::PaintGoals(const FGeometry& G,FSlateWindowElementList& Out,int32 Layer,
  const FUiLayout& L,float Fade) const{
 const FInventory* I=Owner;
 const FSlateBrush* White=FCoreStyle::Get().GetBrush("WhiteBrush");
 const auto Measure=FSlateApplication::Get().GetRenderer()->GetFontMeasureService();
 struct FLine {FString Str;float Pt=0.f;bool Bold=false;int32 Mark=0;FLinearColor Tint;double Before=0.,Indent=0.;};
 // The book is 713x990: the knots end 262 from either end, plain rails between.
 constexpr double BookW=713.,BookH=990.,Cap=300.,Rail=45.;
 const FVector2D Room=L.ObjectivesMaxRect.GetSize();
 const double K=FMath::Min(FMath::Min(700.*L.U,Room.X)/BookW,Room.Y/(2.*Cap+Rail));
 const double W=BookW*K,Side=84.*K,Top=62.*K,Bottom=72.*K;
 TArray<FLine> Lines;
 double Text=0.;
 auto Height=[&](const FLine& A){return double(Measure->GetMaxCharacterHeight(FUiFont::Get(A.Pt,1.f,A.Bold)));};
 for(float Shrink=1.f;;Shrink-=.08f){
  const float U=L.U*Shrink;
  Lines.Reset();
  auto Add=[&](const FString& Str,float Pt,bool Bold,int32 Mark,const FLinearColor& Tint,double Before){
   const FSlateFontInfo Font=FUiFont::Get(Pt*U,1.f,Bold);
   const double Indent=Mark?30.*U:0.,Limit=W-2.*Side-Indent;
   TArray<FString> Words;Str.ParseIntoArray(Words,TEXT(" "));
   FString Row;bool First=true;
   auto Flush=[&]{
    if(Row.IsEmpty())return;
    Lines.Add({Row,Pt*U,Bold,First?Mark:0,Tint,First?Before*U:0.,Indent});Row.Reset();First=false;
   };
   for(const FString& Word:Words){
    const FString Longer=Row.IsEmpty()?Word:Row+TEXT(" ")+Word;
    if(!Row.IsEmpty()&&Measure->Measure(Longer,Font).X>Limit){Flush();Row=Word;}
    else Row=Longer;
   }
   Flush();
  };
  const bool Both=I->Goals.List[0].Num()&&I->Goals.List[1].Num();
  for(int32 List=0;List<2;++List){
   if(!I->Goals.List[List].Num())continue;
   if(Both||List)Add(List?TEXT("POBOCZNE"):TEXT("GŁÓWNE"),12.5f,true,0,FUiPalette::Gold(Fade),List&&Both?22.:0.);
   for(const bool Done:{false,true})for(const FGoals::FGoal& Goal:I->Goals.List[List]){
    if(Goal.Done!=Done)continue;
    const TCHAR* Words=GoalText(Goal.Name);
    Add(Words?Words:TEXT("Nowe zadanie"),Done?15.f:18.f,false,Done?2:1,Done?FUiPalette::Muted(.85f*Fade):FUiPalette::Text(Fade),Done?8.:12.);
   }
  }
  if(!Lines.Num())Add(TEXT("Nie masz teraz żadnych celów"),17.f,false,0,FUiPalette::Muted(Fade),12.);
  Text=0.;
  for(const FLine& A:Lines)Text+=A.Before+Height(A);
  if(Shrink<.6f||Top+96.*L.U+Text+40.*L.U+Bottom<=Room.Y)break;
 }
 const double H=FMath::Clamp(Top+96.*L.U+Text+40.*L.U+Bottom,(2.*Cap+Rail)*K,FMath::Max((2.*Cap+Rail)*K,Room.Y));
 const FVector2D Corner(L.CenterX-W*.5,L.ObjectivesMaxRect.Min.Y+(Room.Y-H)*.42);

 auto Box=[&](const FVector2D& At,const FVector2D& Extent,const FSlateBrush* Brush,const FLinearColor& Tint){
  FSlateDrawElement::MakeBox(Out,Layer,G.ToPaintGeometry(FVector2f(Extent),FSlateLayoutTransform(FVector2f(At))),
   Brush,ESlateDrawEffect::None,Tint);
 };
 auto Write=[&](const FString& Str,FVector2D At,float Pt,float Align,const FLinearColor& Tint,bool Bold){
  const FSlateFontInfo Font=FUiFont::Get(Pt,1.f,Bold);
  const FVector2D Extent(Measure->Measure(Str,Font));
  At.X-=Extent.X*Align;
  FSlateDrawElement::MakeText(Out,Layer+1,G.ToPaintGeometry(FVector2f(Extent),FSlateLayoutTransform(FVector2f(At))),
   Str,Font,ESlateDrawEffect::None,Tint);
 };
 if(I->BookTexture.IsValid()){
  // Three pieces, whole pixels at the seams: only the plain rails stretch.
  const double Y0=FMath::RoundToDouble(Corner.Y),Y1=FMath::RoundToDouble(Corner.Y+Cap*K),
   Y2=FMath::RoundToDouble(Corner.Y+H-Cap*K),Y3=FMath::RoundToDouble(Corner.Y+H);
  auto Piece=[&](double From,double To,double V0,double V1){
   FSlateBrush Part=I->BookBrush;
   Part.SetUVRegion(FBox2f(FVector2f(0.f,V0/BookH),FVector2f(1.f,V1/BookH)));
   if(To>From)Box(FVector2D(Corner.X,From),FVector2D(W,To-From),&Part,FLinearColor(1,1,1,.97f*Fade));
  };
  Piece(Y0,Y1,0.,Cap);Piece(Y1,Y2,Cap,Cap+Rail);Piece(Y2,Y3,BookH-Cap,BookH);
 }else{
  const FVector2D B(2.*L.U,2.*L.U);
  Box(Corner-B,FVector2D(W,H)+B*2.,White,FUiPalette::Gold(.6f*Fade));
  ++Layer;
  Box(Corner,FVector2D(W,H),White,FUiPalette::Bg(.97f*Fade));
 }
 ++Layer;
 double Y=Corner.Y+Top;
 Write(TEXT("CELE"),FVector2D(L.CenterX,Y),24.f*L.U,.5f,FUiPalette::Gold(Fade),true);
 Box(FVector2D(L.CenterX-90.*L.U,Y+52.*L.U),FVector2D(180.*L.U,FMath::Max(1.,1.5*L.U)),White,FUiPalette::Gold(.6f*Fade));
 Y+=72.*L.U;
 for(const FLine& A:Lines){
  Y+=A.Before;
  const double Row=Height(A),X=Corner.X+Side;
  Write(A.Str,FVector2D(X+A.Indent,Y),A.Pt,0.f,A.Tint,A.Bold);
  if(A.Mark){
   const double C=Y+Row*.5,R=7.*L.U,M=X+9.*L.U;
   TArray<FVector2f> Points;
   if(A.Mark==1)Points={FVector2f(M-R,C),FVector2f(M,C-R),FVector2f(M+R,C),FVector2f(M,C+R),FVector2f(M-R,C)};
   else Points={FVector2f(M-R,C),FVector2f(M-R*.2,C+R*.8),FVector2f(M+R*1.2,C-R)};
   FSlateDrawElement::MakeLines(Out,Layer+1,G.ToPaintGeometry(),MoveTemp(Points),ESlateDrawEffect::None,
    A.Mark==1?FUiPalette::Gold(Fade):FUiPalette::Muted(.9f*Fade),true,FMath::Max(1.2f,1.9f*L.U));
  }
  Y+=Row;
 }
 const double Foot=Corner.Y+H-Bottom-14.*L.U;
 const FString Points=I->Goals.Points>0?FString::Printf(TEXT("Punkty umiejętności: %d   ·   Tab  karta postaci"),I->Goals.Points)
  :FString(TEXT("O  zamknij"));
 Write(Points,FVector2D(L.CenterX,Foot),12.5f*L.U,.5f,I->Goals.Points>0?FUiPalette::Gold(.9f*Fade):FUiPalette::Muted(.9f*Fade),false);
 return Layer+2;
}

inline int32 SAshenInventory::OnPaint(const FPaintArgs&,const FGeometry& G,const FSlateRect&,
  FSlateWindowElementList& Out,int32 Layer,const FWidgetStyle&,bool) const{
 using EView=FInventory::EView;
 const FInventory* I=Owner;
 if(!I||!I->Enabled||!I->Polled())return Layer;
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
 // Align: 0 left, 0.5 centre, 1 right of At.
 auto DrawText=[&](const FString& Str,FVector2D At,float Pt1440,float Align,const FLinearColor& Tint,bool Bold=false)->FVector2D{
  if(Str.IsEmpty()||Tint.A<=0.002f)return FVector2D::ZeroVector;
  const FSlateFontInfo Font=FUiFont::Get(Pt1440,S,Bold);
  const FVector2D Extent(Measure->Measure(Str,Font));
  At.X-=Extent.X*Align;
  const float Sh=FMath::Max(1.f,1.4f*S);
  FSlateDrawElement::MakeText(Out,Layer,G.ToPaintGeometry(FVector2f(Extent),FSlateLayoutTransform(FVector2f(At)+FVector2f(Sh,Sh))),
   Str,Font,ESlateDrawEffect::None,FUiPalette::Shadow(0.92f*Tint.A));
  FSlateDrawElement::MakeText(Out,Layer+1,G.ToPaintGeometry(FVector2f(Extent),FSlateLayoutTransform(FVector2f(At))),
   Str,Font,ESlateDrawEffect::None,Tint);
  return Extent;
 };
 auto FrameBox=[&](const FBox2D& Rect,float BgAlpha,float BorderAlpha){
  const double B=FMath::Max(1.,1.2*S);
  Box(Rect.Min-FVector2D(B,B),Rect.GetSize()+FVector2D(B,B)*2.,White,FUiPalette::Gold(BorderAlpha));
  Box(Rect.Min,Rect.GetSize(),White,FUiPalette::Bg(BgAlpha));
 };

 const double Now=FInventory::NowSec();
 const float Age=float(Now-I->ViewSince);

 // 1. Character sheet / book / objectives overlays.
 if(I->View!=EView::None){
  const float Fade=I->HasPicture?FMath::Clamp(Age/.12f,0.f,1.f):0.f;
  const FBox2D Fit=I->Fit(Size);
  if(I->View==EView::Objectives){
   if(I->NativeGoals())return PaintGoals(G,Out,Layer,L,FMath::Clamp(Age/.15f,0.f,1.f));
   if(!I->HasPicture||I->Blank)return Layer;
   // Crop objectives from hud1024x720 (470x502) and fit strictly inside ObjectivesMaxRect
   // so it never overlaps the belt or reserved subtitle lane.
   const FVector2D Min((I->Picture.X-470.)*.5,I->Picture.Y-109.-502.),Extent(470.,502.);
   FSlateBrush Part=I->PanelBrush;
   Part.SetUVRegion(FBox2f(FVector2f(Min.X/I->Picture.X,Min.Y/I->Picture.Y),
    FVector2f((Min.X+Extent.X)/I->Picture.X,(Min.Y+Extent.Y)/I->Picture.Y)));
   const FVector2D MaxExt=L.ObjectivesMaxRect.GetSize();
   const double K=FMath::Min(MaxExt.X/Extent.X,MaxExt.Y/Extent.Y);
   const FVector2D DrawExt=Extent*K;
   const FVector2D DrawAt(L.CenterX-DrawExt.X*.5,L.ObjectivesMaxRect.Min.Y+(MaxExt.Y-DrawExt.Y)*.5);
   Box(DrawAt,DrawExt,&Part,FLinearColor(1,1,1,Fade));
   return Layer+1;
  }
  Box(FVector2D::ZeroVector,Size,White,FUiPalette::Bg(FMath::Clamp(Age/.12f,0.f,1.f)*0.88f));
  ++Layer;
  if(I->HasPicture&&!I->Blank){
   // Subtle antique-gold 1px frame around the fitted game sheet.
   const double B=FMath::Max(1.,1.5*S);
   Box(Fit.Min-FVector2D(B,B),Fit.GetSize()+FVector2D(B,B)*2.,White,FUiPalette::Gold(0.45f*Fade));
   Box(Fit.Min,Fit.GetSize(),&I->PanelBrush,FLinearColor(1,1,1,Fade));
   if(I->View==EView::Sheet&&I->Notes.Legend){
    // The sheet itself never says that one click on a skill does nothing.
    Layer+=2;
    const int32 Left=I->State.SkillPoints;
    const FString Rows[2]={Left>0?FString::Printf(TEXT("Punkty umiejętności: %d   ·   kliknij umiejętność, żeby ją kupić"),Left)
      :FString(TEXT("Brak punktów umiejętności")),
     FString(TEXT("Prawy klik  załóż lub użyj   ·   Przeciągnij  przenieś   ·   Tab  zamknij"))};
    const FVector2D A(Measure->Measure(Rows[0],FUiFont::Get(17.f,S,true))),B2(Measure->Measure(Rows[1],FUiFont::Get(14.f,S,false)));
    const FVector2D Pad(18.*S,9.*S),Plate(FMath::Max(A.X,B2.X)+Pad.X*2.,A.Y+B2.Y+Pad.Y*2.);
    const FVector2D At(L.CenterX-Plate.X*.5,Fit.Min.Y+14.*S);
    FrameBox(FBox2D(At,At+Plate),.82f*Fade,.5f*Fade);
    ++Layer;
    DrawText(Rows[0],FVector2D(L.CenterX,At.Y+Pad.Y),17.f,.5f,Left>0?FUiPalette::Gold(Fade):FUiPalette::Muted(Fade),true);
    DrawText(Rows[1],FVector2D(L.CenterX,At.Y+Pad.Y+A.Y),14.f,.5f,FUiPalette::Text(.9f*Fade));
   }
  }else if(Age>(I->Retry?.6f:1.f)){
   DrawText(I->Retry?TEXT("Brak obrazu panelu, ponawiam próbę…"):TEXT("Nie udało się pokazać panelu gry"),FVector2D(L.CenterX,Size.Y*.44),20.f,.5f,FUiPalette::Text(),true);
   DrawText(TEXT("Tab lub Esc  Zamknij"),FVector2D(L.CenterX,Size.Y*.44+36.*S),15.f,.5f,FUiPalette::Muted());
  }
  return Layer+2;
 }

 if(!I->GameplayVisible||(I->State.Flags&FUiState::Dead)!=0)return Layer;

 // 2. Key-failure message (strictly inside BeltNoteRect, above BeltRect & SubtitleRect).
 const bool Picking=(I->State.Flags&FUiState::Belt)!=0;
 const FString NoteStr=I->Notes.Text(Now);
 if(!Picking&&!NoteStr.IsEmpty()){
  DrawText(NoteStr,FVector2D(L.CenterX,L.BeltNoteRect.Min.Y+4.*S),15.f,.5f,FUiPalette::Text(),true);
 }
 if(!I->KnowsInventory())return Layer+2;

 // Find equipped weapon & highlighted wheel item even while the belt is faded out.
 const FUiItem* Weapon=nullptr;
 const FInventory::FArt* PointedAt=nullptr;
 for(const FUiItem& Item:I->State.Items){
  if(Item.Flags&1)Weapon=&Item;
  const int32 Cell=Item.Slot-FInventory::BeltFirst;
  if(Picking&&Cell>=0&&Cell<FInventory::BeltCells&&int32(I->State.Flags>>16)==Cell)PointedAt=I->Find(Item);
 }

 // 3. Auto-fading compact quick belt strictly above SubtitleRect.
 const float BA=I->BeltAlpha;
 if(BA>0.005f){
  const FVector2D Corner=L.BeltRect.Min,BeltExt=L.BeltRect.GetSize();
  const double BeltScale=BeltExt.X/959.;
  if(I->BeltTexture.IsValid())Box(Corner,BeltExt,&I->BeltBrush,FLinearColor(1,1,1,0.92f*BA));
  else FrameBox(L.BeltRect,0.72f*BA,0.5f*BA);
  ++Layer;

  if(Picking){
   const FVector2D At=Corner+FVector2D(52.5+95.6*(I->State.Flags>>16),57.5)*BeltScale;
   const FVector2D Extent(88.*BeltScale,76.*BeltScale);
   const double B=FMath::Max(1.5,2.*S);
   Box(At-FVector2D(B,B),Extent+FVector2D(B,B)*2.,White,FUiPalette::Gold(0.95f*BA));
   Box(At,Extent,White,FUiPalette::Bg(0.92f*BA));
   ++Layer;
  }

  for(const FUiItem& Item:I->State.Items){
   const int32 Cell=Item.Slot-FInventory::BeltFirst;
   if(Cell<0||Cell>=FInventory::BeltCells)continue;
   const FVector2D At=Corner+FVector2D(52.5+95.6*Cell,57.5)*BeltScale;
   const FVector2D Extent(88.*BeltScale,76.*BeltScale);
   const auto* Art=I->Find(Item);
   const bool Chosen=(Item.Flags&1)||(Item.Spell>0&&Item.Spell==I->State.MainSpell);
   if(Chosen&&I->SelectTexture.IsValid())Box(At,Extent,&I->SelectBrush,FUiPalette::Gold(0.55f*BA));
   else if(Chosen)Box(At,Extent,White,FUiPalette::Gold(0.28f*BA));
   ++Layer;
   if(Art&&Art->Cell>=0)Box(At,Extent,&I->Cells[Art->Cell],FLinearColor(1,1,1,BA));
   else DrawText(Art?Art->Name.Left(8):FString(TEXT("?")),At+FVector2D(Extent.X*.5,Extent.Y*.28),11.f,.5f,FUiPalette::Text(BA));
   if(Item.Count>1)DrawText(FString::FromInt(Item.Count),At+FVector2D(Extent.X-3.*S,1.*S),13.5f,1.f,FUiPalette::Text(BA),true);
  }

  if(!I->BeltTexture.IsValid())for(int32 Cell=0;Cell<FInventory::BeltCells;++Cell)
   DrawText(FString::FromInt(Cell+1),Corner+FVector2D(52.5+95.6*Cell,130.)*BeltScale,12.f,0.f,FUiPalette::Muted(BA));

  // Caption strictly inside BeltNoteRect above the belt.
  if(Picking){
   const FString PickLabel=PointedAt&&!PointedAt->Name.IsEmpty()
    ?PointedAt->Name+TEXT("  ·  LPM: wybierz"):FString(TEXT("Puste miejsce"));
   const FSlateFontInfo Font=FUiFont::Get(15.f,S,true);
   const FVector2D Ext(Measure->Measure(PickLabel,Font));
   const double PadX=12.*S,PadY=4.*S;
   const double PillW=Ext.X+PadX*2.,PillH=Ext.Y+PadY*2.;
   const double PillY=L.BeltNoteRect.Max.Y-PillH;
   Box(FVector2D(L.CenterX-PillW*.5,PillY),FVector2D(PillW,PillH),White,FUiPalette::Bg(0.58f*BA));
   Box(FVector2D(L.CenterX-PillW*.5,PillY+PillH-FMath::Max(1.,1.5*S)),FVector2D(PillW,FMath::Max(1.,1.5*S)),
    White,FUiPalette::Gold(0.75f*BA));
   ++Layer;
   DrawText(PickLabel,FVector2D(L.CenterX,PillY+PadY),15.f,.5f,FUiPalette::Text(BA),true);
  }else if(NoteStr.IsEmpty()&&I->Notes.Hints){
   DrawText(TEXT("Tab  ekwipunek   ·   O  cele"),FVector2D(L.CenterX,L.BeltNoteRect.Max.Y-24.*S),
    13.5f,.5f,FUiPalette::Text(0.78f*BA),false);
  }
  Layer+=2;
 }

 // 4. Symmetric corner slots: Weapon at bottom-left (next to Life vial),
 //    Spell at bottom-right (next to Mana vial). Quiet when idle, crisp on switch.
 const float SlotAlpha=FMath::Lerp(0.78f,1.f,BA);
 const float NameAlpha=BA*0.92f;

 const FInventory::FArt* WeaponArt=Weapon?I->Find(*Weapon):I->Models.Find(I->State.ActiveModel);
 if(WeaponArt&&!WeaponArt->Name.IsEmpty()){
  FrameBox(L.WeaponIconRect,0.48f*SlotAlpha,0.42f*SlotAlpha);
  ++Layer;
  if(WeaponArt->Cell>=0)Box(L.WeaponIconRect.Min,L.WeaponIconRect.GetSize(),&I->Cells[WeaponArt->Cell],
   FLinearColor(1,1,1,SlotAlpha));
  if(Weapon&&Weapon->Count>1)DrawText(FString::FromInt(Weapon->Count),
   FVector2D(L.WeaponIconRect.Max.X-4.*S,L.WeaponIconRect.Min.Y+2.*S),13.5f,1.f,FUiPalette::Text(SlotAlpha),true);
  if(NameAlpha>0.02f){
   const double MaxW=FMath::Max(60.*S,L.LeftClusterMaxX-(L.WeaponIconRect.Max.X+10.*S));
   FString Label=WeaponArt->Name;
   const FSlateFontInfo NF=FUiFont::Get(14.f,S,false);
   while(Label.Len()>4&&Measure->Measure(Label,NF).X>MaxW)Label.LeftChopInline(1);
   DrawText(Label,FVector2D(L.WeaponIconRect.Max.X+10.*S,L.WeaponIconRect.GetCenter().Y-11.*S),
    14.f,0.f,FUiPalette::Text(NameAlpha),false);
  }
 }

 if((I->State.Flags&FUiState::Spell)!=0){
  const FInventory::FArt* SpellArt=I->Spells.Find(I->State.MainSpell);
  if(SpellArt&&!SpellArt->Name.IsEmpty()){
   FrameBox(L.SpellIconRect,0.48f*SlotAlpha,0.48f*SlotAlpha);
   ++Layer;
   if(SpellArt->Cell>=0)Box(L.SpellIconRect.Min,L.SpellIconRect.GetSize(),&I->Cells[SpellArt->Cell],
    FLinearColor(1,1,1,SlotAlpha));
   if(NameAlpha>0.02f){
    const double MaxW=FMath::Max(60.*S,(L.SpellIconRect.Min.X-10.*S)-L.RightClusterMinX);
    FString Label=SpellArt->Name;
    const FSlateFontInfo NF=FUiFont::Get(14.f,S,false);
    while(Label.Len()>4&&Measure->Measure(Label,NF).X>MaxW)Label.LeftChopInline(1);
    DrawText(Label,FVector2D(L.SpellIconRect.Min.X-10.*S,L.SpellIconRect.GetCenter().Y-11.*S),
     14.f,1.f,FUiPalette::Text(NameAlpha),false);
   }
  }
 }
 return Layer+2;
}

} // namespace Ashen
