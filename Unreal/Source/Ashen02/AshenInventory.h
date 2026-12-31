#pragma once

// In-game interface fed by the plugin's UI01 datagram (UDP 28024): the belt with
// the original icons, the active weapon and spell, and the game's own character
// sheet, books and objectives shown from the hidden window.
//
// The sheet is not rebuilt here. While Source reports it open, Bridge/ui_panel.py
// copies the game's picture to /dev/shm and the pointer goes back in IN02, sent
// to controls.py right before IN01:
//  <4sIIhHHH> "IN02", sequence, taps (1 [, 2 ], 4 o, 8 Escape, 16 Tab), wheel,
//  pointer x and y in 1/65535 of the picture, panel open.
// Art: Private/Hud/ui_* from Tools/ui_export.py; without it names and icons are
// missing but everything works. RB_UI=0 switches all of this off.
// AshenUiNotes.h logs every step of a key and tells the player when it cannot act.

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
#include "AshenUiNotes.h"
#include "AshenUse.h"

#if PLATFORM_LINUX
#include <fcntl.h>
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
 const FInventory* Owner=nullptr;
};

class FInventory {
 friend class SAshenInventory;
 struct FArt {int32 Cell=-1;FString Name;};
 enum class EView : uint8 {None,Sheet,Reading,Objectives};
 static constexpr int32 BeltFirst=39,BeltCells=9;
 static constexpr float ObjectivesSeconds=8.f;

 bool Enabled=false;
 FSocket* Socket=nullptr;
 TSharedPtr<FInternetAddr> InputAddr,PanelAddr;
 TSharedPtr<SAshenInventory> Widget;
 FUiState State;
 double StateAt=-10.;
 uint64 PolledFrame=0;
 bool GameplayVisible=false,Live=false,PaintDirty=true;

 TStrongObjectPtr<UTexture2D> ItemsTexture,BeltTexture,SelectTexture,PanelTexture;
 TArray<FSlateBrush> Cells;
 FSlateBrush BeltBrush,SelectBrush,PanelBrush;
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

 FUiNotes Notes;
 FUse Use; // the prompt for E, notices and the stealth eye (TG01, OB01)
 TWeakObjectPtr<APlayerController> Player;
 bool PictureSaid=false,TextShown=false;
 static double NowSec(){return FPlatformTime::Seconds();}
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
 // One line when a game panel gets its first picture, or has none after a second.
 void NotePicture(){
  if(View==EView::None||PictureSaid)return;
  const bool Got=HasPicture&&!Blank;
  if(!Got&&NowSec()-ViewSince<1.)return;
  PictureSaid=true;
  Notes.Picture(*FString::Printf(TEXT("picture %s after %.0f ms %dx%d"),
   Got?TEXT("shown"):HasPicture?TEXT("black"):TEXT("missing"),(NowSec()-ViewSince)*1000.,Picture.X,Picture.Y));
 }
 bool Fresh() const{return NowSec()-StateAt<1.;}
 // Counted in frames, not seconds: a slow frame must not make the belt blink.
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
 // Plain reads: a picture file that shrinks or vanishes is only a short read.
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
  if(Head.Frame==ShownFrame||Head.Frame==FirstFrame){
   // The helper may have started a new file (another size or another run).
   if(NowSec()-OpenAt>1.){CloseFile();OpenAt=0.;}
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
  HasPicture=true;
#endif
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
  if(View==EView::None||Next==EView::None){
   HasPicture=false;Blank=false;FirstFrame=ShownFrame;ViewSince=NowSec();CloseFile();OpenAt=0.;
  }
  View=Next;PaintDirty=true;PictureSaid=false;
  static const TCHAR* const Names[4]={TEXT("closed"),TEXT("sheet"),TEXT("book or tutorial"),TEXT("objectives")};
  Notes.Picture(Names[int32(Next)]);
 }
 void Capture(APlayerController* PC,bool On,bool MenuOpen){
  if(On==Capturing)return;
  // Keys and clicks that opened or closed the panel do not act on the other
  // side; walking continues.
  Capturing=On;Swallow=true;Blocked=~0x6fu;
  if(MenuOpen||!GEngine||!GEngine->GameViewport)return; // The menu sets its own mode.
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
 // The game's picture inside a view of this size, without stretching.
 FBox2D Fit(const FVector2D& Size) const{
  const double Scale=FMath::Min(Size.X/Picture.X,Size.Y/Picture.Y);
  const FVector2D Used(Picture.X*Scale,Picture.Y*Scale),Corner=(Size-Used)*.5;
  return FBox2D(Corner,Corner+Used);
 }

public:
 void Create(const FString& Base,const FString& Out){
  Enabled=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_UI"))!=TEXT("0");
  if(!Enabled||Socket||!GEngine||!GEngine->GameViewport)return;
  Socket=FUdpSocketBuilder(TEXT("Local-UI")).AsNonBlocking()
   .BoundToEndpoint(FIPv4Endpoint(FIPv4Address::InternalLoopback,28024)).WithReceiveBufferSize(65536).Build();
  if(!Socket){Enabled=false;UE_LOG(LogTemp,Warning,TEXT("Reborn UI: port 28024 busy, interface off"));return;}
  FString Session=Out;FPaths::NormalizeDirectoryName(Session);
  SharedPath=TEXT("/dev/shm/ashen-ui-")+FPaths::GetCleanFilename(Session);
  LoadArt(Base/TEXT("Hud"));Notes.Create();Use.Create(Base/TEXT("Hud"));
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
  Widget.Reset();CloseFile();Use.Destroy();
  ItemsTexture.Reset();BeltTexture.Reset();SelectTexture.Reset();PanelTexture.Reset();
  if(Socket){Socket->Close();ISocketSubsystem::Get(PLATFORM_SOCKETSUBSYSTEM)->DestroySocket(Socket);}
  Socket=nullptr;Enabled=false;
 }
 // True while a game panel owns the mouse and keys.
 bool PanelOpen() const{return Enabled&&Capturing&&Polled();}
 // The weapon and spell shown at the lower right replace the fixed HUD text.
 bool KnowsInventory() const{return Enabled&&Live&&(State.Flags&FUiState::Inventory)!=0;}

 // Once per frame before the menu looks at Escape. True: keep the menu out.
 bool Poll(APlayerController* PC,bool MenuOpen){
  if(!Enabled)return false;
  PolledFrame=GFrameCounter;Player=PC;
  uint8 Raw[2048];int32 N=0;
  while(Socket->Recv(Raw,sizeof Raw,N)&&N>0){
   if(N>=4&&FMemory::Memcmp(Raw,"UI01",4)!=0){Use.Receive(Raw,N);continue;}
   FUiState Next;
   if(!FUiState::Decode(Raw,N,Next)||(Fresh()&&int32(Next.Seq-State.Seq)<=0&&State.Seq-Next.Seq<600u))continue;
   State=MoveTemp(Next);StateAt=NowSec();PaintDirty=true;
  }
  const bool PrevLive=Live;
  Live=Fresh();
  if(Live!=PrevLive)PaintDirty=true;
  const bool Known=Live&&(State.Flags&FUiState::Client)!=0&&(State.Flags&FUiState::Dead)==0;
  const bool Reading=Known&&(State.Flags&(FUiState::Book|FUiState::Tutorial))!=0;
  const bool Sheet=Known&&(State.Flags&FUiState::Sheet)!=0;
  if(!Live||MenuOpen||Reading||Sheet)ObjectivesUntil=0.;
  Capture(PC,(Reading||Sheet)&&!MenuOpen,MenuOpen);
  SetView(MenuOpen?EView::None:Reading?EView::Reading:Sheet?EView::Sheet:
   NowSec()<ObjectivesUntil?EView::Objectives:EView::None);
  Want(View!=EView::None);
  if(View!=EView::None)ReadPicture();
  NotePicture();
  Notes.Tick(Snapshot(),NowSec());
  // The key that closed the panel must not open the pause menu.
  if(!Capturing&&Swallow&&!PC->IsInputKeyDown(EKeys::Escape)&&!PC->IsInputKeyDown(EKeys::P))Swallow=false;
  return Capturing||(Swallow&&!MenuOpen);
 }
 // Sends IN02 and trims IN01 while a panel is open.
 void Input(APlayerController* PC,FSocket* From,bool Active,uint32& Held,int32& DX,int32& DY){
  if(!Enabled||!From)return;
  uint32 Taps=0;int32 Wheel=0;uint16 X=32768,Y=32768;
  const bool Esc=Active&&PC->IsInputKeyDown(EKeys::Escape);
  const bool Objectives=Active&&PC->IsInputKeyDown(EKeys::O);
  if(Active){
   if(PC->IsInputKeyDown(EKeys::LeftBracket))Taps|=1;
   if(PC->IsInputKeyDown(EKeys::RightBracket))Taps|=2;
   if(PC->PlayerInput)Wheel=FMath::Clamp(FMath::RoundToInt(PC->PlayerInput->GetRawKeyValue(EKeys::MouseWheelAxis)),-8,8);
  }
  if(Active){
   static const FKey Cells9[9]={EKeys::One,EKeys::Two,EKeys::Three,EKeys::Four,EKeys::Five,EKeys::Six,EKeys::Seven,EKeys::Eight,EKeys::Nine};
   // I opens the sheet like Tab; the game itself has no such key.
   if(Notes.Hints&&PC->IsInputKeyDown(EKeys::I))Held|=1u<<20;
   uint32 Keys=(Held&(1u<<20)||PC->IsInputKeyDown(EKeys::Tab)?FUiNotes::Tab:0u)|(Objectives?FUiNotes::Objectives:0u)|
    (Wheel?FUiNotes::Wheel:0u)|(Taps&1?FUiNotes::Previous:0u)|(Taps&2?FUiNotes::Next:0u);
   for(int32 Cell=0;Cell<9;++Cell)if(PC->IsInputKeyDown(Cells9[Cell]))Keys|=FUiNotes::Belt<<Cell;
   Notes.Keys(Keys,Snapshot(),NowSec());
  }else Notes.Keys(0,Snapshot(),NowSec());
  // The choice holds until release: closing a book must not close the sheet too.
  if(!Esc)EscTap=0;
  else if(Capturing&&!EscTap)EscTap=View==EView::Reading?8:16; // the sheet closes on Tab
  Blocked&=Held;Held&=~Blocked;
  if(Capturing){
   Taps|=EscTap;
   constexpr uint32 Allowed=1u<<5|1u<<6|1u<<9|1u<<10|1u<<12|1u<<20|0x1ffu<<21;
   Held&=Allowed;DX=DY=0;
   int32 W=0,H=0;float MX=0.f,MY=0.f;
   PC->GetViewportSize(W,H);
   if(W>0&&H>0&&PC->GetMousePosition(MX,MY)){
    const FBox2D Box=Fit(FVector2D(W,H));
    X=uint16(FMath::Clamp((MX-Box.Min.X)/Box.GetSize().X,0.,1.)*65535.);
    Y=uint16(FMath::Clamp((MY-Box.Min.Y)/Box.GetSize().Y,0.,1.)*65535.);
   }
  }else if(Objectives){
   Taps|=4;
   if(!PrevObjectives)ObjectivesUntil=NowSec()<ObjectivesUntil?0.:NowSec()+ObjectivesSeconds;
  }
  PrevObjectives=Objectives;
  uint8 Bytes[20]={'I','N','0','2'};
  auto Put=[&Bytes](int32 At,uint32 Value,int32 Size){for(int32 I=0;I<Size;++I)Bytes[At+I]=uint8(Value>>(8*I));};
  Put(4,++Sent,4);Put(8,Taps,4);Put(12,uint32(Wheel),2);Put(14,X,2);Put(16,Y,2);Put(18,Capturing?1:0,2);
  int32 Done=0;
  if(!InputAddr.IsValid())InputAddr=FIPv4Endpoint(FIPv4Address::InternalLoopback,28020).ToInternetAddr();
  From->SendTo(Bytes,sizeof Bytes,Done,*InputAddr);
 }
 void Update(bool Visible){
  if(GameplayVisible!=Visible){GameplayVisible=Visible;PaintDirty=true;}
  Use.Update(Player.Get(),Visible&&View!=EView::Sheet&&View!=EView::Reading,Live&&(State.Flags&FUiState::Dead)!=0,
   [this](uint32 Model){const FArt* A=Model?Models.Find(Model):nullptr;return A?A->Name:FString();});
  if(View!=EView::None)PaintDirty=true;
  const bool Told=!Notes.Text(NowSec()).IsEmpty();
  if(Told||TextShown)PaintDirty=true;
  TextShown=Told;
  if(PaintDirty&&Widget.IsValid()){PaintDirty=false;Widget->Invalidate(EInvalidateWidgetReason::Paint);}
 }
};

inline int32 SAshenInventory::OnPaint(const FPaintArgs&,const FGeometry& G,const FSlateRect&,
  FSlateWindowElementList& Out,int32 Layer,const FWidgetStyle&,bool) const{
 using EView=FInventory::EView;
 const FInventory* I=Owner;
 // The frame loop stops calling Poll in the main menu and while loading.
 if(!I||!I->Enabled||!I->Polled())return Layer;
 const FVector2D Size=G.GetLocalSize();
 if(Size.X<64.||Size.Y<64.)return Layer;
 const float Scale=FMath::Clamp(float(Size.Y)/720.f,.8f,3.f);
 const FSlateBrush* White=FCoreStyle::Get().GetBrush("WhiteBrush");
 auto Box=[&](const FVector2D& At,const FVector2D& Extent,const FSlateBrush* Brush,const FLinearColor& Tint){
  FSlateDrawElement::MakeBox(Out,Layer,G.ToPaintGeometry(FVector2f(Extent),FSlateLayoutTransform(FVector2f(At))),
   Brush,ESlateDrawEffect::None,Tint);
 };
 const auto Measure=FSlateApplication::Get().GetRenderer()->GetFontMeasureService();
 // Align: 0 left, .5 centre, 1 right of At.
 auto Text=[&](const FString& S,FVector2D At,float Points,float Align,const FLinearColor& Tint,bool Bold=false){
  if(S.IsEmpty())return;
  const FSlateFontInfo Font=FCoreStyle::GetDefaultFontStyle(Bold?"Bold":"Regular",FMath::Max(7,FMath::RoundToInt(Points*Scale)));
  const FVector2D Extent(Measure->Measure(S,Font));
  At.X-=Extent.X*Align;
  for(const float Shift:{1.5f,0.f})
   FSlateDrawElement::MakeText(Out,Layer+(Shift>0.f?0:1),
    G.ToPaintGeometry(FVector2f(Extent),FSlateLayoutTransform(FVector2f(At)+FVector2f(Shift,Shift))),S,Font,
    ESlateDrawEffect::None,Shift>0.f?FLinearColor(0,0,0,.9f*Tint.A):Tint);
 };
 const FLinearColor Ivory(.92f,.9f,.84f);
 const float Age=float(FInventory::NowSec()-I->ViewSince);
 if(I->View!=EView::None){
  const float Fade=I->HasPicture?FMath::Clamp(Age/.12f,0.f,1.f):0.f;
  const FBox2D Fit=I->Fit(Size);
  if(I->View==EView::Objectives){
   if(!I->HasPicture||I->Blank)return Layer;
   // Objectives of hud1024x720: 470x502, centred, right above the 109 high belt.
   const FVector2D Min((I->Picture.X-470.)*.5,I->Picture.Y-109.-502.),Extent(470.,502.);
   FSlateBrush Part=I->PanelBrush;
   Part.SetUVRegion(FBox2f(FVector2f(Min.X/I->Picture.X,Min.Y/I->Picture.Y),
    FVector2f((Min.X+Extent.X)/I->Picture.X,(Min.Y+Extent.Y)/I->Picture.Y)));
   const FVector2D Unit(Fit.GetSize().X/I->Picture.X,Fit.GetSize().Y/I->Picture.Y);
   Box(Fit.Min+Min*Unit,Extent*Unit,&Part,FLinearColor(1,1,1,Fade));
   return Layer+1;
  }
  Box(FVector2D::ZeroVector,Size,White,FLinearColor(.004f,.004f,.006f,FMath::Clamp(Age/.12f,0.f,1.f)*.9f));
  ++Layer;
  if(I->HasPicture&&!I->Blank)Box(Fit.Min,Fit.GetSize(),&I->PanelBrush,FLinearColor(1,1,1,Fade));
  else if(Age>1.f){
   Text(TEXT("Nie udało się pokazać panelu gry"),FVector2D(Size.X*.5,Size.Y*.45),18.f,.5f,Ivory,true);
   Text(TEXT("Tab lub Esc  Zamknij"),FVector2D(Size.X*.5,Size.Y*.45+34.*Scale),13.f,.5f,Ivory);
  }
  return Layer+2;
 }
 if(!I->GameplayVisible||(I->State.Flags&FUiState::Dead)!=0)return Layer;
 // What the last key could not do, above the belt.
 if((I->State.Flags&FUiState::Belt)==0)Text(I->Notes.Text(FInventory::NowSec()),FVector2D(Size.X*.5,Size.Y-152.*Scale),15.f,.5f,Ivory,true);
 if(!I->KnowsInventory())return Layer+2;
 if(I->Notes.Hints)Text(TEXT("Tab  ekwipunek · O  cele"),FVector2D(Size.X*.5,Size.Y-124.*Scale),9.f,.5f,
  FLinearColor(Ivory.R,Ivory.G,Ivory.B,.6f));
 Layer+=2;
 // Belt art and cells are authored for 1600x1200: 959x171, cells 88x76.
 const float U=.6f*Scale;
 const FVector2D Belt(959.*U,171.*U),Corner((Size.X-Belt.X)*.5,Size.Y-Belt.Y-8.*Scale);
 if(I->BeltTexture.IsValid())Box(Corner,Belt,&I->BeltBrush,FLinearColor(1,1,1,.92f));
 else Box(Corner,Belt,White,FLinearColor(.008f,.01f,.015f,.62f));
 ++Layer;
 // The cell under the wheel, as the game marks it in its hidden window.
 const bool Picking=(I->State.Flags&FUiState::Belt)!=0;
 const FInventory::FArt* PointedAt=nullptr;
 if(Picking){
  const FVector2D At=Corner+FVector2D(52.5+95.6*(I->State.Flags>>16),57.5)*U,Extent(88.*U,76.*U);
  const float B=2.f*Scale;
  Box(At-FVector2D(B,B),Extent+FVector2D(B,B)*2.,White,FLinearColor(1.f,.82f,.4f,.95f));
  Box(At,Extent,White,FLinearColor(.05f,.04f,.03f,1.f));
  ++Layer;
 }
 const FUiItem* Weapon=nullptr;
 for(const FUiItem& Item:I->State.Items){
  if(Item.Flags&1)Weapon=&Item;
  const int32 Cell=Item.Slot-FInventory::BeltFirst;
  if(Cell<0||Cell>=FInventory::BeltCells)continue;
  const FVector2D At=Corner+FVector2D(52.5+95.6*Cell,57.5)*U,Extent(88.*U,76.*U);
  const auto* Art=I->Find(Item);
  const bool Pointed=(I->State.Flags&FUiState::Belt)!=0&&int32(I->State.Flags>>16)==Cell;
  if(Pointed)PointedAt=Art;
  const bool Chosen=(Item.Flags&1)||(Item.Spell>0&&Item.Spell==I->State.MainSpell);
  if(Chosen&&I->SelectTexture.IsValid())Box(At,Extent,&I->SelectBrush,FLinearColor(1.f,.8f,.45f,.38f));
  else if(Chosen)Box(At,Extent,White,FLinearColor(1.f,.8f,.45f,.25f));
  ++Layer;
  if(Art&&Art->Cell>=0)Box(At,Extent,&I->Cells[Art->Cell],FLinearColor::White);
  else Text(Art?Art->Name.Left(9):FString(TEXT("?")),At+FVector2D(Extent.X*.5,Extent.Y*.3),7.f,.5f,Ivory);
  if(Item.Count>1)Text(FString::FromInt(Item.Count),At+FVector2D(Extent.X-3.*Scale,1.*Scale),10.f,1.f,Ivory,true);
 }
 if(Picking)Text(PointedAt&&!PointedAt->Name.IsEmpty()?PointedAt->Name+TEXT(" — LPM: wybierz"):FString(TEXT("Puste miejsce")),
  FVector2D(Size.X*.5,Size.Y-152.*Scale),15.f,.5f,Ivory,true);
 if(!I->BeltTexture.IsValid())for(int32 Cell=0;Cell<FInventory::BeltCells;++Cell)
  Text(FString::FromInt(Cell+1),Corner+FVector2D(52.5+95.6*Cell,130.)*U,9.f,0.f,Ivory);
 // Lower right: the chosen spell above the weapon in hand.
 float Bottom=float(Size.Y)-20.f*Scale;
 auto Row=[&](const FInventory::FArt* Art){
  if(!Art||Art->Name.IsEmpty())return;
  const FVector2D Extent(66.*Scale,57.*Scale),At(Size.X-22.*Scale-Extent.X,Bottom-Extent.Y);
  if(Art->Cell>=0)Box(At,Extent,&I->Cells[Art->Cell],FLinearColor::White);
  Text(Art->Name,FVector2D(Art->Cell>=0?At.X-8.*Scale:Size.X-22.*Scale,At.Y+Extent.Y*.5-9.*Scale),12.f,1.f,Ivory);
  Bottom-=float(Extent.Y)+4.f*Scale;
 };
 Row(Weapon?I->Find(*Weapon):I->Models.Find(I->State.ActiveModel));
 if((I->State.Flags&FUiState::Spell)!=0)Row(I->Spells.Find(I->State.MainSpell));
 return Layer+2;
}

} // namespace Ashen
