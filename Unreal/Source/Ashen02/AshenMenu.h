#pragma once

// Main menu, pause, load, settings, loading and error screens on Slate
// (z-order 200). Active only with RB_PLAY=1 and RB_LAUNCHER=1 (set by
// Bridge/launcher.py) or RB_MENU=1; otherwise every call is a no-op and
// ./ashen l00 behaves as before.
//
// Contract with Bridge:
//  UE -> Bridge: UDP 127.0.0.1:28023, <4sIB3x64s> "MN01", sequence, command,
//   save name; the same sequence is resent every 200 ms until acknowledged.
//  Bridge -> UE: $RB_OUT/menu.json, replaced atomically:
//   {"ack":n,"state":"menu|starting|loading|playing|paused|error",
//    "message":"...","saves":[{"name","label","map","time","thumb"}]}
//  Settings: $RB_BASE/settings.json (Bridge reads sensitivity and invert_y).
//  Pictures: $RB_BASE/Loading/{logo.png,loading_<map>.jpg,loading_hint.jpg},
//   made locally by Tools/loading_screens.py; without them the text is used.

#include "AshenFilm.h"
#include "Camera/CameraActor.h"
#include "Common/UdpSocketBuilder.h"
#include "Dom/JsonObject.h"
#include "Engine/Engine.h"
#include "Engine/GameViewportClient.h"
#include "Framework/Application/SlateApplication.h"
#include "GameFramework/PlayerController.h"
#include "ImageUtils.h"
#include "InputCoreTypes.h"
#include "Misc/FileHelper.h"
#include "Misc/Paths.h"
#include "Engine/Texture2D.h"
#include "UObject/StrongObjectPtr.h"
#include "Serialization/JsonSerializer.h"
#include "Sockets.h"
#include "SocketSubsystem.h"
#include "Styling/CoreStyle.h"
#include "UnrealClient.h"
#include "Styling/SlateBrush.h"
#include "Widgets/Colors/SComplexGradient.h"
#include "Widgets/Images/SImage.h"
#include "Widgets/Input/SButton.h"
#include "Widgets/Layout/SBorder.h"
#include "Widgets/Layout/SBox.h"
#include "Widgets/Layout/SDPIScaler.h"
#include "Widgets/Layout/SScaleBox.h"
#include "Widgets/Layout/SScrollBox.h"
#include "Widgets/SBoxPanel.h"
#include "Widgets/SCompoundWidget.h"
#include "Widgets/SOverlay.h"
#include "Widgets/Text/STextBlock.h"

enum class EAshenMenuScreen : uint8 {Closed,Main,Pause,Load,Settings,Loading,Error,Difficulty};

// Takes keyboard focus while the menu is open and forwards keys to it.
class SAshenMenuRoot : public SCompoundWidget {
public:
 SLATE_BEGIN_ARGS(SAshenMenuRoot){}
  SLATE_EVENT(FOnKeyDown,OnKey)
  SLATE_DEFAULT_SLOT(FArguments,Content)
 SLATE_END_ARGS()
 void Construct(const FArguments& Args){Key=Args._OnKey;ChildSlot[Args._Content.Widget];}
 virtual bool SupportsKeyboardFocus() const override{return true;}
 virtual FReply OnKeyDown(const FGeometry& Geometry,const FKeyEvent& Event) override{
  return Key.IsBound()?Key.Execute(Geometry,Event):FReply::Unhandled();
 }
 virtual FReply OnMouseButtonDown(const FGeometry&,const FPointerEvent&) override{
  return FReply::Handled().SetUserFocus(AsShared(),EFocusCause::Mouse);
 }
private:
 FOnKeyDown Key;
};

class FAshenMenu {
 using EScreen=EAshenMenuScreen;
 enum ECommand : uint8 {NewGame=1,Continue,LoadSave,SaveGame,ResumeGame,PauseGame,ToMainMenu,Quit,ApplySettings,NewGameIntro};
 struct FCommand {uint32 Seq;uint8 Kind;FString Name;double Since,Sent;};
 struct FSaveEntry {FString Name,Label,Map,Time,Thumb;};
 struct FItem {
  FString Label;
  TFunction<FString()> Value;          // settings rows
  TFunction<void(int32)> Adjust;       // settings rows, -1 / +1
  TFunction<void()> Activate;
  bool Enabled=true;
  int32 Save=INDEX_NONE;               // row of the save list
 };
 struct FThumb {TStrongObjectPtr<UTexture2D> Texture;FSlateBrush Brush;};
 struct FSettings {
  float Sensitivity=3.f;               // Source "sensitivity"; its config has 3.01
  bool InvertY=false;
  FString Resolution;                  // empty: keep the launch resolution
  int32 Window=0;                      // 0 windowed, 1 borderless, 2 fullscreen
  int32 Scale=100,Shadows=3,Gi=3,Fps=60,Brightness=100,Music=100;
 };

 bool Enabled=false,Exit=false,Testing=false;
 TWeakObjectPtr<APlayerController> Player;
 FString Base,Out;
 FSocket* Socket=nullptr;

 EScreen Screen=EScreen::Closed,Parent=EScreen::Main;
 int32 Selected=0;
 TArray<FItem> Items;
 bool Dirty=true;
 TSharedPtr<SAshenMenuRoot> Root;
 TSharedPtr<SBox> Body;
 TSharedPtr<SScrollBox> Scroll;
 TArray<TSharedPtr<SWidget>> Rows;
 TArray<TSharedPtr<FThumb>> Thumbs;
 TSharedPtr<SWidget> Notice;
 // Game logo and the loading picture, which lies above the menu and fades
 // out over the started game.
 TSharedPtr<FThumb> LogoArt,Art;
 TSharedPtr<SBox> ArtRoot;
 FString ArtName;
 float ArtAlpha=0.f;
 double ArtTime=0.;

 TArray<FCommand> Queue;
 uint32 NextSeq=1,Ack=0;
 FString State=TEXT("menu"),Message;
 TArray<FSaveEntry> Saves;
 FString SavesKey;
 double NextRead=0.;

 // The load that the loading screen follows.
 uint32 LoadSeq=0;
 uint8 LoadKind=NewGame;
 FString LoadName,ErrorText,Toast;
 double LoadStarted=0.,LoadAcked=0.,PlayingSince=0.,MenuSince=0.,ToastUntil=0.,QuitAt=0.,LastResume=0.,LostFocusAt=0.;
 bool SawLoading=false,Confirm=false,SaveWait=false,MouseTouched=false,FromLoading=false;
 int32 ConfirmIndex=-1;

 bool PrevEsc=false,PrevP=false,PrevF6=false,SwallowHeld=false;
 int32 SkipMouse=0;
 double OpenedAt=0.,ClosedAt=0.;
 FString FixedCamera;

 FSettings Settings,Applied;
 bool SettingsChanged=false,VideoTouched=false;

 // Films (AshenFilm.h): the intro of a new game and the pictures of the films
 // Source plays itself on a map change; menu music.
 FAshenFilm Film;
 FAshenMusic Music;
 bool SourceFilm=false;
 double NextFilmRead=0.;
 static bool Allowed(const TCHAR* Env){return FPlatformMisc::GetEnvironmentVariable(Env)!=TEXT("0");}
 UWorld* World() const{return Player.IsValid()?Player->GetWorld():nullptr;}
 // record.py writes "film" to source-state and the film name to $RB_OUT/film.
 void TickSourceFilm(){
  const double T=NowSec();
  if(T>=NextFilmRead&&Allowed(TEXT("RB_FILMS"))){
   NextFilmRead=T+.1;
   FString Now,Which;
   const bool On=FFileHelper::LoadFileToString(Now,*(Out/TEXT("source-state")))&&Now.TrimStartAndEnd()==TEXT("film")&&
    FFileHelper::LoadFileToString(Which,*(Out/TEXT("film")));
   if(On&&!SourceFilm&&!Film.Busy()&&(State==TEXT("playing")||State==TEXT("loading"))){
    SourceFilm=true;Film.Play(World(),Base,Which.TrimStartAndEnd(),true);
   }else if(!On&&SourceFilm){
    SourceFilm=false;if(Film.IsMuted())Film.End();
   }
  }
  Film.Hide(Screen!=EScreen::Closed);
 }

 static double NowSec(){return FPlatformTime::Seconds();}
 static FLinearColor Srgb(uint8 R,uint8 G,uint8 B,float A=1.f){
  FLinearColor C=FLinearColor::FromSRGBColor(FColor(R,G,B));C.A=A;return C;
 }
 static FLinearColor Bone(float A=1.f){return Srgb(226,214,190,A);}
 static FLinearColor Dim(){return Srgb(150,142,128);}
 static FLinearColor Ember(float A=1.f){return Srgb(214,112,42,A);}
 static FLinearColor Ink(float A){return Srgb(10,9,8,A);}
 // Faces of the engine's default font: Light, Regular, Bold.
 static FSlateFontInfo Font(const ANSICHAR* Face,int32 Size,int32 Spacing=0){
  FSlateFontInfo F=FCoreStyle::GetDefaultFontStyle(Face,Size);
  F.LetterSpacing=Spacing;return F;
 }
 static TSharedRef<STextBlock> Text(const FString& S,const FSlateFontInfo& F,const FLinearColor& Color){
  return SNew(STextBlock).Text(FText::FromString(S)).Font(F).ColorAndOpacity(Color)
   .ShadowOffset(FVector2D(1.f,1.f)).ShadowColorAndOpacity(FLinearColor(0.f,0.f,0.f,.85f));
 }
 static TSharedRef<SWidget> Fill(const FLinearColor& Color){
  return SNew(SBorder).BorderImage(FCoreStyle::Get().GetBrush("WhiteBrush")).BorderBackgroundColor(Color).Padding(0)[SNew(SBox)];
 }
 static TSharedRef<SWidget> Line(float Width,const FLinearColor& Color){
  return SNew(SBox).WidthOverride(Width).HeightOverride(2.f)[Fill(Color)];
 }

 // ---- settings ----------------------------------------------------------
 FString SettingsPath() const{return Base/TEXT("settings.json");}
 TSharedPtr<FJsonObject> ReadObject(const FString& Path) const{
  FString Raw;TSharedPtr<FJsonObject> O;
  if(!FFileHelper::LoadFileToString(Raw,*Path))return nullptr;
  const TSharedRef<TJsonReader<>> Reader=TJsonReaderFactory<>::Create(Raw);
  if(!FJsonSerializer::Deserialize(Reader,O))return nullptr;
  return O;
 }
 void LoadSettings(){
  const TSharedPtr<FJsonObject> O=ReadObject(SettingsPath());
  if(!O)return;
  double N=0.;bool B=false;FString S;
  if(O->TryGetNumberField(TEXT("sensitivity"),N))Settings.Sensitivity=FMath::Clamp(float(N),.1f,20.f);
  if(O->TryGetBoolField(TEXT("invert_y"),B))Settings.InvertY=B;
  if(O->TryGetStringField(TEXT("resolution"),S))Settings.Resolution=S;
  if(O->TryGetStringField(TEXT("window"),S))Settings.Window=S==TEXT("fullscreen")?2:S==TEXT("borderless")?1:0;
  if(O->TryGetNumberField(TEXT("render_scale"),N))Settings.Scale=FMath::Clamp(int32(N),50,100);
  if(O->TryGetNumberField(TEXT("shadows"),N))Settings.Shadows=FMath::Clamp(int32(N),0,3);
  if(O->TryGetNumberField(TEXT("gi"),N))Settings.Gi=FMath::Clamp(int32(N),0,3);
  if(O->TryGetNumberField(TEXT("fps_limit"),N))Settings.Fps=FMath::Clamp(int32(N),0,500);
  if(O->TryGetNumberField(TEXT("brightness"),N))Settings.Brightness=FMath::Clamp(int32(N),60,140);
  if(O->TryGetNumberField(TEXT("music_volume"),N))Settings.Music=FMath::Clamp(int32(N),0,100);
 }
 void SaveSettings(){
  if(!SettingsChanged)return;
  SettingsChanged=false;
  TSharedPtr<FJsonObject> O=ReadObject(SettingsPath());
  if(!O)O=MakeShared<FJsonObject>();
  // Bridge turns these keys into console lines, so write them only when the
  // player chose a value; otherwise the game keeps its own.
  if(MouseTouched||O->HasField(TEXT("sensitivity")))
   O->SetNumberField(TEXT("sensitivity"),FMath::RoundToDouble(double(Settings.Sensitivity)*100.)/100.);
  if(MouseTouched||O->HasField(TEXT("invert_y")))O->SetBoolField(TEXT("invert_y"),Settings.InvertY);
  O->SetStringField(TEXT("resolution"),Settings.Resolution);
  O->SetStringField(TEXT("window"),Settings.Window==2?TEXT("fullscreen"):Settings.Window==1?TEXT("borderless"):TEXT("windowed"));
  O->SetNumberField(TEXT("render_scale"),Settings.Scale);
  O->SetNumberField(TEXT("shadows"),Settings.Shadows);
  O->SetNumberField(TEXT("gi"),Settings.Gi);
  O->SetNumberField(TEXT("fps_limit"),Settings.Fps);
  O->SetNumberField(TEXT("brightness"),Settings.Brightness);
  O->SetNumberField(TEXT("music_volume"),Settings.Music);
  FString Raw;
  const TSharedRef<TJsonWriter<>> Writer=TJsonWriterFactory<>::Create(&Raw);
  FJsonSerializer::Serialize(O.ToSharedRef(),Writer);
  const FString Temp=SettingsPath()+TEXT(".tmp");
  if(!FFileHelper::SaveStringToFile(Raw,*Temp,FFileHelper::EEncodingOptions::ForceUTF8WithoutBOM)||
     !IFileManager::Get().Move(*SettingsPath(),*Temp,true,true)){
   Say(TEXT("Nie udało się zapisać ustawień"),4.);return;
  }
  Enqueue(ApplySettings);
 }
 void Command(const FString& S){
  if(Player.IsValid())Player->ConsoleCommand(S);
 }
 void ApplyVideo(bool Resolution){
  // Values equal to the defaults are only sent after they were changed once.
  const FSettings Default;
  auto Want=[this](int32 Now,int32 Was,int32 Def){return Now!=Was||(!VideoTouched&&Now!=Def);};
  if(Want(Settings.Scale,Applied.Scale,Default.Scale))Command(FString::Printf(TEXT("r.ScreenPercentage %d"),Settings.Scale));
  if(Want(Settings.Shadows,Applied.Shadows,Default.Shadows))Command(FString::Printf(TEXT("sg.ShadowQuality %d"),Settings.Shadows));
  if(Want(Settings.Gi,Applied.Gi,Default.Gi)){
   // DefaultEngine.ini pins the Lumen switches, so scalability alone cannot turn it off.
   Command(FString::Printf(TEXT("sg.GlobalIlluminationQuality %d"),Settings.Gi));
   Command(FString::Printf(TEXT("r.Lumen.DiffuseIndirect.Allow %d"),Settings.Gi>0?1:0));
  }
  if(Want(Settings.Fps,Applied.Fps,Default.Fps))Command(FString::Printf(TEXT("t.MaxFPS %d"),Settings.Fps));
  if(Want(Settings.Brightness,Applied.Brightness,Default.Brightness)&&GEngine)
   GEngine->DisplayGamma=2.2f+float(Settings.Brightness-100)/100.f;
  if(Resolution&&!Settings.Resolution.IsEmpty()&&
     (Settings.Resolution!=Applied.Resolution||Settings.Window!=Applied.Window||!VideoTouched)){
   Command(FString::Printf(TEXT("r.SetRes %s%s"),*Settings.Resolution,
    Settings.Window==2?TEXT("f"):Settings.Window==1?TEXT("wf"):TEXT("w")));
  }
  const FString KeptResolution=Applied.Resolution;const int32 KeptWindow=Applied.Window;
  Applied=Settings;
  if(!Resolution){Applied.Resolution=KeptResolution;Applied.Window=KeptWindow;}
 }
 void Changed(){SettingsChanged=true;VideoTouched=true;ApplyVideo(false);}

 // ---- protocol ----------------------------------------------------------
 uint32 Enqueue(uint8 Kind,const FString& Name=FString()){
  FCommand C{NextSeq++,Kind,Name,NowSec(),0.};
  Queue.Add(C);
  UE_LOG(LogTemp,Display,TEXT("Reborn MENU command=%d seq=%u name=%s"),int32(Kind),C.Seq,*Name);
  SendHead();
  return C.Seq;
 }
 void SendHead(){
  if(!Socket||Queue.IsEmpty()||NowSec()-Queue[0].Sent<.2)return;
  FCommand& C=Queue[0];C.Sent=NowSec();
  uint8 Bytes[76]={'M','N','0','1'};
  for(int32 I=0;I<4;++I)Bytes[4+I]=uint8(C.Seq>>(8*I));
  Bytes[8]=C.Kind;
  const FTCHARToUTF8 Utf(*C.Name);
  FMemory::Memcpy(Bytes+12,Utf.Get(),FMath::Min(Utf.Length(),63));
  int32 Count=0;
  Socket->SendTo(Bytes,sizeof(Bytes),Count,*FIPv4Endpoint(FIPv4Address::InternalLoopback,28023).ToInternetAddr());
 }
 void ReadBridge(){
  const double T=NowSec();
  if(T<NextRead)return;
  NextRead=T+.1;
  const TSharedPtr<FJsonObject> O=ReadObject(Out/TEXT("menu.json"));
  if(!O)return;
  double N=0.;
  if(O->TryGetNumberField(TEXT("ack"),N)&&N>=0.)Ack=uint32(N);
  FString NewState,NewMessage;
  O->TryGetStringField(TEXT("state"),NewState);
  O->TryGetStringField(TEXT("message"),NewMessage);
  const TArray<TSharedPtr<FJsonValue>>* List=nullptr;
  TArray<FSaveEntry> Next;FString Key;
  if(O->TryGetArrayField(TEXT("saves"),List))for(const TSharedPtr<FJsonValue>& V:*List){
   const TSharedPtr<FJsonObject>* E=nullptr;
   if(!V||!V->TryGetObject(E))continue;
   FSaveEntry S;
   (*E)->TryGetStringField(TEXT("name"),S.Name);
   if(S.Name.IsEmpty())continue;
   (*E)->TryGetStringField(TEXT("label"),S.Label);
   (*E)->TryGetStringField(TEXT("map"),S.Map);
   (*E)->TryGetStringField(TEXT("thumb"),S.Thumb);
   (*E)->TryGetStringField(TEXT("time"),S.Time);
   Key+=S.Name+TEXT("\n")+S.Label+S.Map+S.Time+S.Thumb+TEXT("\n");
   Next.Add(MoveTemp(S));
  }
  if(Key!=SavesKey){SavesKey=Key;Saves=MoveTemp(Next);Dirty=true;}
  const bool NewText=NewMessage!=Message;
  if(NewText){
   Message=NewMessage;Dirty=true;
   if(SaveWait&&!Message.IsEmpty()){Say(Message,3.);if(Message!=TEXT("Zapisywanie..."))SaveWait=false;}
  }
  if(!NewState.IsEmpty()&&NewState!=State){
   const FString Old=State;State=NewState;Dirty=true;
   UE_LOG(LogTemp,Display,TEXT("Reborn MENU state=%s ack=%u"),*State,Ack);
   OnStateChanged(Old);
  }
 }
 void OnStateChanged(const FString&){
  // The loading screen follows the state itself (TickLoading).
  if(Screen==EScreen::Loading)return;
  if(State==TEXT("error")){ShowError(Message);return;}
  if(!Queue.IsEmpty())return;
  if(State==TEXT("menu")){
   if(Screen==EScreen::Closed||(Screen!=EScreen::Error&&Parent==EScreen::Pause)){
    // A game that was running ended on its own: say why.
    if(!Message.IsEmpty())ShowError(Message);
    else Go(EScreen::Main);
   }
  }else if(State==TEXT("paused")&&Screen==EScreen::Closed&&NowSec()-LastResume>2.){
   Go(EScreen::Pause);
  }
 }
 void Dequeue(){
  const double T=NowSec();
  while(!Queue.IsEmpty()&&Ack>=Queue[0].Seq){
   if(Queue[0].Seq==LoadSeq)LoadAcked=T;
   Queue.RemoveAt(0);
   if(!Queue.IsEmpty()){Queue[0].Since=T;Queue[0].Sent=0.;}
  }
  if(!Queue.IsEmpty()&&T-Queue[0].Since>20.){
   const FCommand Lost=Queue[0];Queue.RemoveAt(0);
   if(!Queue.IsEmpty())Queue[0].Since=T;
   if(Lost.Kind==NewGame||Lost.Kind==NewGameIntro||Lost.Kind==Continue||Lost.Kind==LoadSave)
    ShowError(TEXT("Program uruchamiający grę nie odpowiada. Zamknij Ashen Reborn i uruchom ponownie."));
   else if(Lost.Kind!=Quit)Say(TEXT("Program uruchamiający grę nie odpowiada"),4.);
  }
  SendHead();
 }
 // Intro: the film covers the loading; the launcher keeps the game paused and
 // silent until the menu sends ResumeGame.
 void StartLoad(uint8 Kind,const FString& Name,bool Intro=false){
  LoadKind=Kind;LoadName=Name;LoadStarted=NowSec();LoadAcked=0.;PlayingSince=0.;MenuSince=0.;SawLoading=false;
  SaveWait=false;
  // A newer load replaces whatever still waited for an answer.
  Queue.Reset();
  Film.Stop();SourceFilm=false;
  Intro=Intro&&Kind==NewGame&&Allowed(TEXT("RB_INTRO"))&&Film.Play(World(),Base,TEXT("intro"),false);
  LoadSeq=Enqueue(Intro?uint8(NewGameIntro):Kind,Name);
  PrepareArt();
  Go(EScreen::Loading);
 }
 void TickLoading(bool Fresh){
  const double T=NowSec();
  if(!LoadAcked){return;}
  if(Film.Busy()){
   // A failed start ends the film; otherwise nothing moves until it is over.
   if(State==TEXT("error")||(State==TEXT("menu")&&!Message.IsEmpty()&&T-LoadAcked>.3))Film.Stop();
   else{LoadStarted=T;return;}
  }
  if(State==TEXT("error")){if(T-LoadAcked>.3)ShowError(Message);return;}
  // launcher.py reports a failed start or load as "menu" with a reason.
  if(State==TEXT("menu")&&!Message.IsEmpty()&&T-LoadAcked>.3){ShowError(Message);return;}
  if(State==TEXT("starting")||State==TEXT("loading")){SawLoading=true;PlayingSince=0.;MenuSince=0.;}
  else if(State==TEXT("playing")||State==TEXT("paused")){
   MenuSince=0.;
   if(!SawLoading&&T-LoadAcked<1.5)return;
   if(!PlayingSince){
    PlayingSince=T;
    if(State==TEXT("paused"))Enqueue(ResumeGame);
    Dirty=true;
   }
   // Keep the screen until UE has its own first sample of the new game.
   if((Fresh&&T-PlayingSince>.3)||T-PlayingSince>10.){Close();return;}
  }else if(State==TEXT("menu")){
   if(!MenuSince)MenuSince=T;
   if(T-MenuSince>8.)ShowError(TEXT("Gra wróciła do menu i nie wczytała mapy."));
  }
  if(Screen==EScreen::Loading&&T-LoadStarted>300.)ShowError(TEXT("Wczytywanie trwa zbyt długo."));
 }
 void Say(const FString& What,double Seconds){Toast=What;ToastUntil=NowSec()+Seconds;}
 void ShowError(const FString& Why){
  FromLoading=Screen==EScreen::Loading;
  ErrorText=Why.IsEmpty()?TEXT("Nieznany błąd. Szczegóły są w katalogu sesji (Runs)."):Why;
  Go(EScreen::Error);
 }

 // ---- screens -----------------------------------------------------------
 void Go(EScreen Next,int32 Select=0){
  const bool WasClosed=Screen==EScreen::Closed;
  if(Screen==EScreen::Settings&&Next!=EScreen::Settings){ApplyVideo(true);SaveSettings();}
  if(Next==EScreen::Main||Next==EScreen::Pause)Parent=Next;
  Screen=Next;Selected=Select;Confirm=false;Dirty=true;
  if(WasClosed&&Next!=EScreen::Closed)Capture(true);
  UE_LOG(LogTemp,Display,TEXT("Reborn MENU screen=%d"),int32(Screen));
 }
 void Close(){
  if(Screen==EScreen::Closed)return;
  if(Screen==EScreen::Settings){ApplyVideo(true);SaveSettings();}
  Screen=EScreen::Closed;Dirty=true;Parent=EScreen::Pause;
  SwallowHeld=true;SkipMouse=3;LostFocusAt=0.;ClosedAt=NowSec();
  Capture(false);
  UE_LOG(LogTemp,Display,TEXT("Reborn MENU screen=0"));
 }
 void Capture(bool Menu){
  APlayerController* PC=Player.Get();
  if(!PC||!Root)return;
  PC->FlushPressedKeys();
  if(Menu){
   Root->SetVisibility(EVisibility::Visible);
   FInputModeUIOnly Mode;Mode.SetWidgetToFocus(Root);
   Mode.SetLockMouseToViewportBehavior(EMouseLockMode::DoNotLock);
   PC->SetInputMode(Mode);PC->bShowMouseCursor=true;
   OpenedAt=NowSec();
  }else{
   Root->SetVisibility(EVisibility::Collapsed);
   PC->SetInputMode(FInputModeGameOnly());PC->bShowMouseCursor=false;
   if(FSlateApplication::IsInitialized())FSlateApplication::Get().SetAllUserFocusToGameViewport();
  }
 }
 // Empty name: Bridge makes a new save; "quick" is the F6/F9 slot.
 void Save(const FString& Name){
  SaveWait=true;Say(TEXT("Zapisuję…"),6.);Message.Empty();
  Enqueue(SaveGame,Name);
 }
 void Resume(){Close();LastResume=NowSec();Enqueue(ResumeGame);}
 void OpenPause(){
  if(Screen!=EScreen::Closed)return;
  Go(EScreen::Pause);Enqueue(PauseGame);
 }
 void Back(){
  switch(Screen){
   case EScreen::Pause:Resume();break;
   case EScreen::Load:Go(Parent,2);break;
   case EScreen::Settings:Go(Parent,3);break;
   case EScreen::Difficulty:Go(EScreen::Main,1);break;
   case EScreen::Error:Enqueue(ToMainMenu);Go(EScreen::Main);break;
   default:break;
  }
 }
 void RequestQuit(){
  Enqueue(Quit);QuitAt=NowSec();Say(TEXT("Zamykanie…"),5.);
 }
 // Destructive entries need a second press while a game is running.
 void Confirmed(int32 Index,TFunction<void()> Do){
  if(Confirm&&ConfirmIndex==Index){Confirm=false;Do();return;}
  Confirm=true;ConfirmIndex=Index;Dirty=true;
 }
 FItem& Add(const FString& Label,TFunction<void()> Activate,bool On=true){
  FItem I;I.Label=Label;I.Activate=MoveTemp(Activate);I.Enabled=On;
  return Items[Items.Add(MoveTemp(I))];
 }
 void Option(const FString& Label,TFunction<FString()> Value,TFunction<void(int32)> Adjust){
  FItem& I=Add(Label,nullptr);I.Value=MoveTemp(Value);I.Adjust=MoveTemp(Adjust);
  I.Activate=[Do=I.Adjust](){Do(0);};
 }
 // Dir 0 (Enter or a click on the row) cycles forward.
 static int32 Step(int32 Index,int32 Count,int32 Dir){
  return Dir?FMath::Clamp(Index+Dir,0,Count-1):(Index+1)%Count;
 }
 static void StepNumber(int32& Value,const TArray<int32>& Values,int32 Dir){
  int32 Index=0;
  for(int32 I=1;I<Values.Num();++I)if(FMath::Abs(Values[I]-Value)<FMath::Abs(Values[Index]-Value))Index=I;
  Value=Values[Step(Index,Values.Num(),Dir)];
 }
 TArray<FString> Resolutions() const{
  FDisplayMetrics M;FDisplayMetrics::RebuildDisplayMetrics(M);
  TArray<FString> Result={FString()};
  for(const FIntPoint P:{FIntPoint(1280,720),FIntPoint(1600,900),FIntPoint(1920,1080),FIntPoint(2560,1440),FIntPoint(3840,2160)})
   if(M.PrimaryDisplayWidth<1280||(P.X<=M.PrimaryDisplayWidth&&P.Y<=M.PrimaryDisplayHeight))
    Result.Add(FString::Printf(TEXT("%dx%d"),P.X,P.Y));
  return Result;
 }
 void BuildItems(){
  Items.Reset();
  if(Screen==EScreen::Main){
   Add(TEXT("Kontynuuj"),[this](){StartLoad(Continue,FString());},!Saves.IsEmpty());
   Add(TEXT("Nowa gra"),[this](){Go(EScreen::Difficulty,1);});
   Add(TEXT("Wczytaj"),[this](){Go(EScreen::Load);},!Saves.IsEmpty());
   Add(TEXT("Ustawienia"),[this](){Go(EScreen::Settings);});
   Add(TEXT("Wyjście"),[this](){RequestQuit();});
  }else if(Screen==EScreen::Difficulty){
   // Names understood by Bridge/launcher.py (DIFFICULTY).
   Add(TEXT("Łatwa"),[this](){StartLoad(NewGame,TEXT("easy"),true);});
   Add(TEXT("Normalna"),[this](){StartLoad(NewGame,TEXT("normal"),true);});
   Add(TEXT("Trudna"),[this](){StartLoad(NewGame,TEXT("hard"),true);});
   Add(TEXT("Wróć"),[this](){Back();});
  }else if(Screen==EScreen::Pause){
   Add(TEXT("Wróć do gry"),[this](){Resume();});
   Add(TEXT("Zapisz"),[this](){Save(FString());});
   Add(TEXT("Wczytaj"),[this](){Go(EScreen::Load);},!Saves.IsEmpty());
   Add(TEXT("Ustawienia"),[this](){Go(EScreen::Settings);});
   Add(Confirm&&ConfirmIndex==4?TEXT("Na pewno wyjść do menu?"):TEXT("Menu główne"),
    [this](){Confirmed(4,[this](){Enqueue(ToMainMenu);Go(EScreen::Main);});});
   Add(Confirm&&ConfirmIndex==5?TEXT("Na pewno zamknąć grę?"):TEXT("Wyjście"),
    [this](){Confirmed(5,[this](){RequestQuit();});});
  }else if(Screen==EScreen::Load){
   for(int32 I=0;I<Saves.Num();++I){
    const FString Name=Saves[I].Name;
    Add(Saves[I].Label.IsEmpty()?Name:Saves[I].Label,[this,Name](){StartLoad(LoadSave,Name);}).Save=I;
   }
   Add(TEXT("Wróć"),[this](){Back();});
  }else if(Screen==EScreen::Settings){
   Option(TEXT("Rozdzielczość"),
    [this](){return Settings.Resolution.IsEmpty()?FString(TEXT("Domyślna")):Settings.Resolution.Replace(TEXT("x"),TEXT(" × "));},
    [this](int32 Dir){
     const TArray<FString> R=Resolutions();
     Settings.Resolution=R[Step(FMath::Max(0,R.Find(Settings.Resolution)),R.Num(),Dir)];Changed();});
   Option(TEXT("Tryb okna"),
    [this](){return FString(Settings.Window==2?TEXT("Pełny ekran"):Settings.Window==1?TEXT("Bez ramki"):TEXT("W oknie"));},
    [this](int32 Dir){
     Settings.Window=Step(Settings.Window,3,Dir);
     if(Settings.Resolution.IsEmpty()){
      FVector2D Size(1600.,900.);
      if(GEngine&&GEngine->GameViewport)GEngine->GameViewport->GetViewportSize(Size);
      Settings.Resolution=FString::Printf(TEXT("%dx%d"),int32(Size.X),int32(Size.Y));
     }
     Changed();});
   Option(TEXT("Skala renderowania"),
    [this](){return FString::Printf(TEXT("%d%%"),Settings.Scale);},
    [this](int32 Dir){StepNumber(Settings.Scale,{50,60,67,75,85,100},Dir);Changed();});
   Option(TEXT("Cienie"),
    [this](){const TCHAR* N[]={TEXT("Niskie"),TEXT("Średnie"),TEXT("Wysokie"),TEXT("Najwyższe")};return FString(N[Settings.Shadows]);},
    [this](int32 Dir){Settings.Shadows=Step(Settings.Shadows,4,Dir);Changed();});
   Option(TEXT("Oświetlenie globalne"),
    [this](){const TCHAR* N[]={TEXT("Wyłączone"),TEXT("Średnie"),TEXT("Wysokie"),TEXT("Najwyższe")};return FString(N[Settings.Gi]);},
    [this](int32 Dir){Settings.Gi=Step(Settings.Gi,4,Dir);Changed();});
   Option(TEXT("Limit klatek"),
    [this](){return Settings.Fps?FString::Printf(TEXT("%d FPS"),Settings.Fps):FString(TEXT("Bez limitu"));},
    [this](int32 Dir){
     const int32 List[]={30,60,90,120,144,0};int32 I=1;
     for(int32 K=0;K<6;++K)if(List[K]==Settings.Fps)I=K;
     Settings.Fps=List[Step(I,6,Dir)];Changed();});
   Option(TEXT("Jasność"),
    [this](){return FString::Printf(TEXT("%d%%"),Settings.Brightness);},
    [this](int32 Dir){StepNumber(Settings.Brightness,{60,70,80,90,100,110,120,130,140},Dir);Changed();});
   Option(TEXT("Czułość myszy"),
    [this](){return FString::Printf(TEXT("%.1f"),Settings.Sensitivity);},
    [this](int32 Dir){
     float Next=FMath::RoundToFloat(Settings.Sensitivity*2.f+float(Dir?Dir:1))/2.f;
     if(!Dir&&Next>10.f)Next=.5f;
     Settings.Sensitivity=FMath::Clamp(Next,.5f,10.f);SettingsChanged=MouseTouched=true;});
   Option(TEXT("Odwróć oś Y"),
    [this](){return FString(Settings.InvertY?TEXT("Tak"):TEXT("Nie"));},
    [this](int32){Settings.InvertY=!Settings.InvertY;SettingsChanged=MouseTouched=true;});
   Option(TEXT("Muzyka w menu"),
    [this](){return Settings.Music?FString::Printf(TEXT("%d%%"),Settings.Music):FString(TEXT("Wyłączona"));},
    [this](int32 Dir){StepNumber(Settings.Music,{0,10,20,30,40,50,60,70,80,90,100},Dir);SettingsChanged=true;});
   Add(TEXT("Przywróć domyślne"),[this](){
    const FString Resolution=Settings.Resolution;const int32 Window=Settings.Window;
    Settings=FSettings();Settings.Resolution=Resolution;Settings.Window=Window;MouseTouched=true;Changed();});
   Add(TEXT("Wróć"),[this](){Back();});
  }else if(Screen==EScreen::Error){
   Add(TEXT("Spróbuj ponownie"),[this](){StartLoad(LoadKind,LoadName);},LoadSeq!=0);
   Add(TEXT("Menu główne"),[this](){Back();});
   Add(TEXT("Wyjście"),[this](){RequestQuit();});
  }
  if(!Items.IsValidIndex(Selected))Selected=0;
  for(int32 I=0;I<Items.Num()&&!Items[Selected].Enabled;++I)Selected=(Selected+1)%Items.Num();
 }
 void Activate(int32 Index){
  if(!Items.IsValidIndex(Index)||!Items[Index].Enabled)return;
  Selected=Index;
  const TFunction<void()> Do=Items[Index].Activate;
  Dirty=true;
  if(Do)Do();
 }
 void Move(int32 Dir){
  if(Items.IsEmpty())return;
  for(int32 I=0;I<Items.Num();++I){
   Selected=(Selected+Dir+Items.Num())%Items.Num();
   if(Items[Selected].Enabled)break;
  }
  if(Confirm){Confirm=false;Dirty=true;}
  if(Scroll&&Rows.IsValidIndex(Selected)&&Rows[Selected]&&Items[Selected].Save!=INDEX_NONE)
   Scroll->ScrollDescendantIntoView(Rows[Selected],false);
 }
 bool Press(const FKey& Key,bool Repeat){
  if(Screen==EScreen::Closed)return false;
  if(Dirty)Rebuild();
  if(Key==EKeys::Up||Key==EKeys::W){Move(-1);return true;}
  if(Key==EKeys::Down||Key==EKeys::S){Move(1);return true;}
  if(Key==EKeys::Left||Key==EKeys::A||Key==EKeys::Right||Key==EKeys::D){
   const int32 Dir=(Key==EKeys::Left||Key==EKeys::A)?-1:1;
   if(Items.IsValidIndex(Selected)&&Items[Selected].Adjust){const auto Do=Items[Selected].Adjust;Do(Dir);}
   return true;
  }
  if(Repeat)return true;
  if(Key==EKeys::Enter||Key==EKeys::SpaceBar){Activate(Selected);return true;}
  if(Key==EKeys::Escape||Key==EKeys::BackSpace||(Key==EKeys::P&&Screen==EScreen::Pause)){
   // Esc while loading: pause the game being loaded and show the pause menu.
   if(Screen==EScreen::Loading){
    if(Key==EKeys::Escape){Go(EScreen::Pause);Enqueue(PauseGame);}
    return true;
   }
   // The press that opened the pause menu must not close it again.
   if(NowSec()-OpenedAt>.15)Back();
   return true;
  }
  if(Key==EKeys::F10){RequestQuit();return true;}
  return false;
 }

 // ---- widgets -----------------------------------------------------------
 TSharedRef<SWidget> Row(int32 Index){
  const FItem& I=Items[Index];
  const bool Option=bool(I.Adjust),IsSave=I.Save!=INDEX_NONE;
  const FLinearColor Color=I.Enabled?Bone():Srgb(96,90,82);
  auto IsSelected=[this,Index](){return Selected==Index&&Items.IsValidIndex(Index)&&Items[Index].Enabled;};
  auto Visible=[IsSelected](){return IsSelected()?EVisibility::HitTestInvisible:EVisibility::Hidden;};
  TSharedRef<SHorizontalBox> Line=SNew(SHorizontalBox)
   +SHorizontalBox::Slot().AutoWidth().VAlign(VAlign_Fill).Padding(0,0,14,0)
   [SNew(SBox).WidthOverride(3.f).Visibility_Lambda(Visible)[Fill(Ember())]];
  if(IsSave){
   const FSaveEntry& S=Saves[I.Save];
   FString Thumb=S.Thumb;
   if(!Thumb.IsEmpty()&&FPaths::IsRelative(Thumb))Thumb=Out/Thumb;
   TSharedRef<SWidget> Picture=Fill(Srgb(30,27,24));
   if(!Thumb.IsEmpty()&&FPaths::FileExists(Thumb)){
    // Source writes TGA thumbnails, which Slate cannot open by path.
    if(UTexture2D* Texture=FImageUtils::ImportFileAsTexture2D(Thumb)){
     TSharedPtr<FThumb> T=MakeShared<FThumb>();
     T->Texture=TStrongObjectPtr<UTexture2D>(Texture);
     T->Brush.SetResourceObject(Texture);T->Brush.ImageSize=FVector2D(112.,63.);
     T->Brush.DrawAs=ESlateBrushDrawType::Image;
     Thumbs.Add(T);
     Picture=SNew(SImage).Image(&T->Brush);
    }
   }
   Line->AddSlot().AutoWidth().VAlign(VAlign_Center).Padding(0,5,18,5)
    [SNew(SBox).WidthOverride(112.f).HeightOverride(63.f)[Picture]];
   FString Detail=S.Map;
   if(!S.Time.IsEmpty())Detail+=(Detail.IsEmpty()?TEXT(""):TEXT("    "))+S.Time;
   Line->AddSlot().FillWidth(1.f).VAlign(VAlign_Center)
    [SNew(SVerticalBox)
     +SVerticalBox::Slot().AutoHeight()[Text(I.Label,Font("Regular",17),Color)]
     +SVerticalBox::Slot().AutoHeight().Padding(0,4,0,0)[Text(Detail,Font("Light",12),Dim())]];
  }else{
   Line->AddSlot().FillWidth(1.f).VAlign(VAlign_Center).Padding(0,Option?3:8,0,Option?3:8)
    [Text(I.Label,Font("Light",Option?15:21,Option?20:40),Color)];
   if(Option){
    auto Arrow=[this,Index](const TCHAR* Glyph,int32 Dir){
     return SNew(SButton).ButtonStyle(FCoreStyle::Get(),"NoBorder").IsFocusable(false).ContentPadding(FMargin(10,0))
      .OnClicked_Lambda([this,Index,Dir](){
       if(Items.IsValidIndex(Index)&&Items[Index].Adjust){Selected=Index;const auto Do=Items[Index].Adjust;Do(Dir);}
       return FReply::Handled();})
      [Text(Glyph,Font("Regular",18),Ember())];
    };
    Line->AddSlot().AutoWidth().VAlign(VAlign_Center)[Arrow(TEXT("‹"),-1)];
    Line->AddSlot().AutoWidth().VAlign(VAlign_Center)
     [SNew(SBox).WidthOverride(170.f).HAlign(HAlign_Center)
      [SNew(STextBlock).Font(Font("Regular",15)).ColorAndOpacity(Bone())
       .Text_Lambda([this,Index](){return Items.IsValidIndex(Index)&&Items[Index].Value
         ?FText::FromString(Items[Index].Value()):FText::GetEmpty();})]];
    Line->AddSlot().AutoWidth().VAlign(VAlign_Center)[Arrow(TEXT("›"),1)];
   }
  }
  return SNew(SButton).ButtonStyle(FCoreStyle::Get(),"NoBorder").IsFocusable(false).ContentPadding(0)
   .HAlign(HAlign_Fill).VAlign(VAlign_Fill)
   .OnHovered_Lambda([this,Index](){if(Items.IsValidIndex(Index)&&Items[Index].Enabled)Selected=Index;})
   .OnClicked_Lambda([this,Index](){Activate(Index);return FReply::Handled();})
   [SNew(SBorder).BorderImage(FCoreStyle::Get().GetBrush("WhiteBrush")).Padding(FMargin(0,1,12,1))
    .BorderBackgroundColor_Lambda([IsSelected](){return FSlateColor(IsSelected()?Ember(.13f):FLinearColor(0,0,0,0));})
    [Line]];
 }
 TSharedRef<SWidget> List(int32 From,int32 To,float Width){
  TSharedRef<SVerticalBox> Box=SNew(SVerticalBox);
  for(int32 I=From;I<To;++I){
   Rows[I]=Row(I);
   Box->AddSlot().AutoHeight()[Rows[I].ToSharedRef()];
  }
  return SNew(SBox).WidthOverride(Width)[Box];
 }
 // ---- pictures ----------------------------------------------------------
 TSharedPtr<FThumb> Picture(const FString& File) const{
  const FString Path=Base/TEXT("Loading")/File;
  if(!FPaths::FileExists(Path))return nullptr;
  const double Start=NowSec();
  UTexture2D* Texture=FImageUtils::ImportFileAsTexture2D(Path);
  if(!Texture)return nullptr;
  TSharedPtr<FThumb> T=MakeShared<FThumb>();
  T->Texture=TStrongObjectPtr<UTexture2D>(Texture);
  T->Brush.SetResourceObject(Texture);
  T->Brush.ImageSize=FVector2D(Texture->GetSizeX(),Texture->GetSizeY());
  T->Brush.DrawAs=ESlateBrushDrawType::Image;
  UE_LOG(LogTemp,Display,TEXT("Reborn MENU picture=%s %dx%d ms=%.1f"),*File,Texture->GetSizeX(),Texture->GetSizeY(),(NowSec()-Start)*1000.);
  return T;
 }
 // The map the pending load leads to, as far as the menu knows it.
 FString LoadMap() const{
  if(LoadKind==NewGame)return TEXT("L00");
  if(LoadKind==Continue)return Saves.IsEmpty()?FString():Saves[0].Map;  // newest first
  for(const FSaveEntry& S:Saves)if(S.Name==LoadName)return S.Map;
  return FString();
 }
 // As the original game: a map without its own picture gets the common one.
 void PrepareArt(){
  if(!ArtRoot)return;
  const FString Map=LoadMap().ToLower();
  FString File=TEXT("loading_")+Map+TEXT(".jpg");
  if(Map.IsEmpty()||!FPaths::FileExists(Base/TEXT("Loading")/File))File=TEXT("loading_hint.jpg");
  if(Art&&ArtName==File)return;
  ArtRoot->SetContent(SNullWidget::NullWidget);
  Art=Picture(File);ArtName=File;
  if(Art)ArtRoot->SetContent(ArtPage());
 }
 // Glow that runs along the slot painted at the bottom of every original
 // loading picture. The load reports no percentage: the fill only creeps
 // towards the end and completes when the game plays.
 float LoadFill() const{
  if(PlayingSince)return 1.f;
  return .92f*(1.f-FMath::Exp(-float(NowSec()-LoadStarted)/10.f));
 }
 TSharedRef<SWidget> ArtPage(){
  const float SlotWidth=1440.f;  // picture pixels of the 2560x1440 art
  TSharedRef<SWidget> Bar=SNew(SBox).WidthOverride(SlotWidth).HeightOverride(16.f).HAlign(HAlign_Left)
   [SNew(SBox).WidthOverride_Lambda([this,SlotWidth](){return FOptionalSize(SlotWidth*LoadFill());}).Clipping(EWidgetClipping::ClipToBounds)
    [SNew(SOverlay)
     +SOverlay::Slot()[Fill(Ember(.85f))]
     +SOverlay::Slot().HAlign(HAlign_Left)
     [SNew(SBox).WidthOverride(220.f)
      .RenderTransform_Lambda([this](){
       return TOptional<FSlateRenderTransform>(FSlateRenderTransform(FVector2D(FMath::Fmod(NowSec()*900.,1660.)-220.,0.)));})
      [SNew(SComplexGradient).Orientation(Orient_Vertical)
       .GradientColors(TArray<FLinearColor>({Bone(0.f),Bone(.8f),Bone(0.f)}))]]]];
  TSharedRef<SWidget> Painted=SNew(SBox).WidthOverride(2560.f).HeightOverride(1440.f)
   [SNew(SOverlay)
    +SOverlay::Slot()[SNew(SImage).Image(&Art->Brush)]
    // Dimmed bottom, under the slot so that its glow stays bright.
    +SOverlay::Slot().VAlign(VAlign_Bottom)
    [SNew(SBox).HeightOverride(380.f)
     [SNew(SComplexGradient).Orientation(Orient_Horizontal)
      .GradientColors(TArray<FLinearColor>({Ink(0.f),Ink(.7f),Ink(.8f),Ink(.55f)}))]]
    +SOverlay::Slot().HAlign(HAlign_Left).VAlign(VAlign_Top).Padding(560,1352,0,0)[Bar]];
  return SNew(SOverlay)
   // Fill the window and crop, never stretch; the bottom with the slot stays.
   +SOverlay::Slot()
   [SNew(SScaleBox).Stretch(EStretch::ScaleToFill).HAlign(HAlign_Center).VAlign(VAlign_Bottom)
    .Clipping(EWidgetClipping::ClipToBounds)[Painted]]
   +SOverlay::Slot()
   [SNew(SDPIScaler).DPIScale_Lambda([this](){return Scale();})
    [SNew(SBox).HAlign(HAlign_Center).VAlign(VAlign_Bottom).Padding(FMargin(0,0,0,58))
     [SNew(SVerticalBox)
      +SVerticalBox::Slot().AutoHeight().HAlign(HAlign_Center)
      [SNew(STextBlock).Font(Font("Regular",15,120)).ColorAndOpacity(Bone())
       .ShadowOffset(FVector2D(1.f,1.f)).ShadowColorAndOpacity(FLinearColor::Black)
       .Text_Lambda([this](){return FText::FromString(LoadingText());})]
      +SVerticalBox::Slot().AutoHeight().HAlign(HAlign_Center).Padding(0,3,0,0)
      [SNew(STextBlock).Font(Font("Light",11)).ColorAndOpacity(Dim())
       .ShadowOffset(FVector2D(1.f,1.f)).ShadowColorAndOpacity(FLinearColor::Black)
       .Text_Lambda([this](){return LoadAcked?FText::FromString(Message):FText::GetEmpty();})]]]];
 }
 // Fade in on the loading screen, fade out over the started game, and go at
 // once when another screen (pause, error) takes over.
 void TickArt(){
  const double T=NowSec();
  const float Step=ArtTime?FMath::Min(float(T-ArtTime),1.f/30.f):0.f;  // a hitch must not skip the fade
  ArtTime=T;
  if(!ArtRoot||!Art)return;
  if(Screen==EScreen::Loading)ArtAlpha=FMath::Min(1.f,ArtAlpha+Step/.45f);
  else if(Screen==EScreen::Closed)ArtAlpha=FMath::Max(0.f,ArtAlpha-Step/.8f);
  else ArtAlpha=0.f;
  ArtRoot->SetRenderOpacity(ArtAlpha);
  ArtRoot->SetVisibility(ArtAlpha>0.f?EVisibility::HitTestInvisible:EVisibility::Collapsed);
  if(ArtAlpha<=0.f&&Screen!=EScreen::Loading){
   ArtRoot->SetContent(SNullWidget::NullWidget);Art.Reset();ArtName.Empty();
  }
 }
 // The original title, "Ashen Reborn" only as a line under it.
 TSharedRef<SWidget> Logo(int32 Size) const{
  TSharedRef<SVerticalBox> Box=SNew(SVerticalBox);
  if(LogoArt){
   const float Width=Size*7.2f;
   Box->AddSlot().AutoHeight()
    [SNew(SBox).WidthOverride(Width).HeightOverride(Width*LogoArt->Brush.ImageSize.Y/LogoArt->Brush.ImageSize.X)
     [SNew(SImage).Image(&LogoArt->Brush)]];
  }else{
   Box->AddSlot().AutoHeight().HAlign(HAlign_Center)[Text(TEXT("DARK MESSIAH"),Font("Bold",Size*7/10,60),Bone())];
   Box->AddSlot().AutoHeight().HAlign(HAlign_Center)[Text(TEXT("OF MIGHT AND MAGIC"),Font("Regular",Size*3/10,120),Srgb(222,184,90))];
  }
  Box->AddSlot().AutoHeight().HAlign(HAlign_Right).Padding(0,4,LogoArt?Size*0.35f:0.f,0)
   [Text(TEXT("ASHEN REBORN"),Font("Regular",FMath::Max(10,Size/5),520),Ember())];
  return Box;
 }
 static TSharedRef<SWidget> Heading(const FString& Title){
  return SNew(SVerticalBox)
   +SVerticalBox::Slot().AutoHeight()[Text(Title,Font("Light",30,120),Bone())]
   +SVerticalBox::Slot().AutoHeight().HAlign(HAlign_Left).Padding(2,6,0,18)[Line(90.f,Ember())];
 }
 // Left shade so text stays readable over the moving scene.
 static TSharedRef<SWidget> Shade(){
  return SNew(SHorizontalBox)
   +SHorizontalBox::Slot().FillWidth(.62f)
   [SNew(SComplexGradient).Orientation(Orient_Vertical)
    .GradientColors(TArray<FLinearColor>({Ink(.97f),Ink(.9f),Ink(.55f),Ink(0.f)}))]
   +SHorizontalBox::Slot().FillWidth(.38f)[SNew(SBox)];
 }
 TSharedRef<SWidget> Spinner(){
  TSharedRef<SHorizontalBox> Box=SNew(SHorizontalBox);
  for(int32 I=0;I<9;++I)Box->AddSlot().AutoWidth().Padding(4,0)
   [SNew(SBox).WidthOverride(22.f).HeightOverride(3.f)
    [SNew(SBorder).BorderImage(FCoreStyle::Get().GetBrush("WhiteBrush")).Padding(0)
     .BorderBackgroundColor_Lambda([I](){
      const float Wave=float(FMath::Fmod(NowSec()*7.,14.))-float(I);
      return FSlateColor(Ember(Wave>=0.f&&Wave<4.f?1.f-Wave*.22f:.16f));})
     [SNew(SBox)]]];
  return Box;
 }
 FString LoadingText() const{
  if(State==TEXT("loading")&&LoadAcked)return TEXT("Wczytuję mapę…");
  if(PlayingSince)return TEXT("Za chwilę…");
  return TEXT("Uruchamiam grę…");
 }
 void Rebuild(){
  Dirty=false;
  if(!Body)return;
  BuildItems();
  Rows.Reset();Rows.SetNum(Items.Num());Thumbs.Reset();Scroll.Reset();
  TSharedRef<SOverlay> Page=SNew(SOverlay);
  const bool Over=Parent==EScreen::Pause;  // above the running game
  const FString Hint=Screen==EScreen::Settings
   ?TEXT("Strzałki: wybór i zmiana    Enter: zatwierdź    Esc: wróć")
   :Screen==EScreen::Main?TEXT("Strzałki: wybór    Enter: zatwierdź")
   :TEXT("Strzałki: wybór    Enter: zatwierdź    Esc: wróć");
  if(Screen==EScreen::Main){
   Page->AddSlot()[Shade()];
   Page->AddSlot().HAlign(HAlign_Left).VAlign(VAlign_Center).Padding(84,0,0,20)
    [SNew(SVerticalBox)
     +SVerticalBox::Slot().AutoHeight().Padding(0,0,0,34)[Logo(64)]
     +SVerticalBox::Slot().AutoHeight()[List(0,Items.Num(),330.f)]];
  }else if(Screen==EScreen::Difficulty){
   Page->AddSlot()[Shade()];
   Page->AddSlot().HAlign(HAlign_Left).VAlign(VAlign_Center).Padding(84,0,0,20)
    [SNew(SVerticalBox)
     +SVerticalBox::Slot().AutoHeight()[Heading(TEXT("Poziom trudności"))]
     +SVerticalBox::Slot().AutoHeight()[List(0,Items.Num(),330.f)]];
  }else if(Screen==EScreen::Pause){
   Page->AddSlot()[Fill(Ink(.5f))];
   Page->AddSlot()[Shade()];
   Page->AddSlot().HAlign(HAlign_Left).VAlign(VAlign_Center).Padding(84,0,0,0)
    [SNew(SVerticalBox)
     +SVerticalBox::Slot().AutoHeight()[Heading(TEXT("Pauza"))]
     +SVerticalBox::Slot().AutoHeight()[List(0,Items.Num(),360.f)]];
  }else if(Screen==EScreen::Load){
   Page->AddSlot()[Fill(Ink(Over?.86f:.78f))];
   SAssignNew(Scroll,SScrollBox);
   const int32 Count=Items.Num()-1;
   for(int32 I=0;I<Count;++I){
    Rows[I]=Row(I);
    Scroll->AddSlot().Padding(0,0,8,4)[Rows[I].ToSharedRef()];
   }
   Page->AddSlot().HAlign(HAlign_Center).VAlign(VAlign_Fill).Padding(0,56,0,64)
    [SNew(SBox).WidthOverride(700.f)
     [SNew(SVerticalBox)
      +SVerticalBox::Slot().AutoHeight()[Heading(TEXT("Wczytaj grę"))]
      +SVerticalBox::Slot().FillHeight(1.f)[Scroll.ToSharedRef()]
      +SVerticalBox::Slot().AutoHeight().Padding(0,10,0,0)[List(Count,Items.Num(),220.f)]]];
   if(!Count)Page->AddSlot().HAlign(HAlign_Center).VAlign(VAlign_Center)
    [Text(TEXT("Brak zapisów"),Font("Light",18),Dim())];
  }else if(Screen==EScreen::Settings){
   Page->AddSlot()[Fill(Ink(Over?.86f:.78f))];
   Page->AddSlot().HAlign(HAlign_Center).VAlign(VAlign_Center).Padding(0,0,0,24)
    [SNew(SVerticalBox)
     +SVerticalBox::Slot().AutoHeight()[Heading(TEXT("Ustawienia"))]
     +SVerticalBox::Slot().AutoHeight()[List(0,Items.Num(),640.f)]];
  }else if(Screen==EScreen::Loading&&Art){
   Page->AddSlot()[Fill(Srgb(0,0,0))];  // under the fading picture
  }else if(Screen==EScreen::Loading){
   Page->AddSlot()[Fill(Srgb(9,8,7))];
   Page->AddSlot().HAlign(HAlign_Center).VAlign(VAlign_Center)
    [SNew(SVerticalBox)
     +SVerticalBox::Slot().AutoHeight().HAlign(HAlign_Center).Padding(0,0,0,56)[Logo(44)]
     +SVerticalBox::Slot().AutoHeight().HAlign(HAlign_Center)
     [SNew(STextBlock).Font(Font("Light",22,40)).ColorAndOpacity(Bone())
      .Text_Lambda([this](){return FText::FromString(LoadingText());})]
     +SVerticalBox::Slot().AutoHeight().HAlign(HAlign_Center).Padding(0,10,0,22)
     [SNew(STextBlock).Font(Font("Light",13)).ColorAndOpacity(Dim())
      .Text_Lambda([this](){return LoadAcked?FText::FromString(Message):FText::GetEmpty();})]
     +SVerticalBox::Slot().AutoHeight().HAlign(HAlign_Center)[Spinner()]];
  }else if(Screen==EScreen::Error){
   Page->AddSlot()[Fill(Srgb(12,8,7,.96f))];
   Page->AddSlot().HAlign(HAlign_Center).VAlign(VAlign_Center)
    [SNew(SBox).WidthOverride(640.f)
     [SNew(SVerticalBox)
      +SVerticalBox::Slot().AutoHeight()
       [Heading(FromLoading?TEXT("Nie udało się uruchomić gry"):TEXT("Gra się zatrzymała"))]
      +SVerticalBox::Slot().AutoHeight().Padding(0,0,0,26)
      [SNew(STextBlock).Font(Font("Light",15)).ColorAndOpacity(Bone()).WrapTextAt(620.f)
       .Text(FText::FromString(ErrorText))]
      +SVerticalBox::Slot().AutoHeight().HAlign(HAlign_Left)[List(0,Items.Num(),330.f)]]];
  }
  if(Screen!=EScreen::Loading){
   Page->AddSlot().HAlign(HAlign_Left).VAlign(VAlign_Bottom).Padding(84,0,0,22)
    [Text(Hint,Font("Light",11),Dim())];
   if(Screen==EScreen::Pause&&FPlatformMisc::GetEnvironmentVariable(TEXT("RB_UI_HINTS"))!=TEXT("0"))
    Page->AddSlot().HAlign(HAlign_Left).VAlign(VAlign_Bottom).Padding(84,0,0,42)
     [Text(TEXT("W grze:  Tab lub I ekwipunek i postać    1–9 pas (broń i zaklęcia)    kółko zmiana    O cele    F6 / F9 zapis / wczytanie"),
      Font("Light",11),Bone(.8f))];
   if(Screen==EScreen::Main&&!Message.IsEmpty())Page->AddSlot().HAlign(HAlign_Right).VAlign(VAlign_Top).Padding(0,22,28,0)
    [Text(Message,Font("Light",12),Bone(.8f))];
  }
  Page->AddSlot().HAlign(HAlign_Right).VAlign(VAlign_Bottom).Padding(0,0,28,22)
   [Text(TEXT("0.2.0-beta.2"),Font("Light",11),Dim())];
  Body->SetContent(Page);
 }
 // The layout is authored at 1280x720 and scaled with the window.
 float Scale() const{
  FVector2D Size(1280.,720.);
  if(GEngine&&GEngine->GameViewport)GEngine->GameViewport->GetViewportSize(Size);
  float App=1.f;
  if(Root){
   const FVector2D Local=Root->GetCachedGeometry().GetLocalSize();
   if(Local.X>0.&&Local.Y>0.)Size=Local;
   else if(FSlateApplication::IsInitialized())App=FMath::Max(FSlateApplication::Get().GetApplicationScale(),.01f);
  }
  return FMath::Clamp(float(FMath::Min(Size.X/1280.,Size.Y/720.))/App,.5f,4.f);
 }
 void CreateWidget(){
  SAssignNew(Root,SAshenMenuRoot)
   .OnKey_Lambda([this](const FGeometry&,const FKeyEvent& E){
    return Press(E.GetKey(),E.IsRepeat())?FReply::Handled():FReply::Unhandled();})
   [SNew(SDPIScaler).DPIScale_Lambda([this](){return Scale();})[SAssignNew(Body,SBox)]];
  Root->SetVisibility(EVisibility::Collapsed);
  GEngine->GameViewport->AddViewportWidgetContent(Root.ToSharedRef(),200);
  Notice=SNew(SDPIScaler).Visibility(EVisibility::HitTestInvisible).DPIScale_Lambda([this](){return Scale();})
   [SNew(SOverlay)
    +SOverlay::Slot().HAlign(HAlign_Center).VAlign(VAlign_Bottom).Padding(0,0,0,48)
    [SNew(STextBlock).Font(Font("Regular",14)).ColorAndOpacity(Ember())
     .ShadowOffset(FVector2D(1.f,1.f)).ShadowColorAndOpacity(FLinearColor::Black)
     .Text_Lambda([this](){return NowSec()<ToastUntil?FText::FromString(Toast):FText::GetEmpty();})]];
  GEngine->GameViewport->AddViewportWidgetContent(Notice.ToSharedRef(),201);
  SAssignNew(ArtRoot,SBox).Visibility(EVisibility::Collapsed);
  GEngine->GameViewport->AddViewportWidgetContent(ArtRoot.ToSharedRef(),202);
  LogoArt=Picture(TEXT("logo.png"));
 }
 // Test input, only with RB_MENU_TEST=1: one command per line in $RB_OUT/menu-test.
 void ReadTestInput(){
  FString Raw;
  const FString Path=Out/TEXT("menu-test");
  if(!FFileHelper::LoadFileToString(Raw,*Path))return;
  IFileManager::Get().Delete(*Path);
  TArray<FString> Lines;Raw.ParseIntoArrayLines(Lines);
  for(const FString& L:Lines){
   if(Dirty)Rebuild();
   if(L.StartsWith(TEXT("shot:")))FScreenshotRequest::RequestScreenshot(Out/(L.Mid(5)+TEXT(".png")),true,false);
   else if(L.StartsWith(TEXT("cam:")))FixedCamera=L.Mid(4);
   else if(L==TEXT("game-esc"))OpenPause();
   else if(L==TEXT("skip"))Film.Skip();
   else if(L.StartsWith(TEXT("film:")))Film.Play(World(),Base,L.Mid(5),false);
   else if(L==TEXT("game-f6"))Save(TEXT("quick"));
   else{
    const FKey Key=L==TEXT("up")?EKeys::Up:L==TEXT("down")?EKeys::Down:L==TEXT("left")?EKeys::Left
     :L==TEXT("right")?EKeys::Right:L==TEXT("enter")?EKeys::Enter:L==TEXT("esc")?EKeys::Escape:EKeys::Invalid;
    OpenedAt=0.;
    Press(Key,false);
   }
  }
 }

public:
 bool IsEnabled() const{return Enabled;}
 bool IsOpen() const{return Enabled&&Screen!=EScreen::Closed;}
 bool WantsExit() const{return Exit;}
 bool IsLoadingL01() const{return Enabled&&Screen==EScreen::Loading&&LoadMap().Equals(TEXT("L01_A"),ESearchCase::IgnoreCase);}
 // True while the main menu owns the picture: the host draws the L00 backdrop
 // and ignores game samples.
 bool InBackdrop() const{
  return Enabled&&Parent==EScreen::Main&&
   (Screen==EScreen::Main||Screen==EScreen::Load||Screen==EScreen::Settings||Screen==EScreen::Difficulty);
 }

 // Call once, after the host has set its own console defaults.
 void Init(APlayerController* PC,const FString& InBase,const FString& InOut){
  auto Set=[](const TCHAR* Name){return FPlatformMisc::GetEnvironmentVariable(Name)==TEXT("1");};
  if(Enabled||!(Set(TEXT("RB_LAUNCHER"))||Set(TEXT("RB_MENU")))||!Set(TEXT("RB_PLAY"))||
     !PC||!GEngine||!GEngine->GameViewport)return;
  Enabled=true;Player=PC;Base=InBase;Out=InOut;
  Testing=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_MENU_TEST"))==TEXT("1");
  Socket=FUdpSocketBuilder(TEXT("Ashen-Menu")).AsNonBlocking().Build();
  // A leftover acknowledgement must not confirm new commands.
  if(const TSharedPtr<FJsonObject> O=ReadObject(Out/TEXT("menu.json"))){
   double N=0.;if(O->TryGetNumberField(TEXT("ack"),N)&&N>0.)NextSeq=uint32(N)+1;
  }
  LoadSettings();ApplyVideo(true);VideoTouched=true;
  CreateWidget();
  Go(EScreen::Main);
 }
 // Every frame, before the host reads game samples. Fresh: a sample arrived
 // within the last second.
 void Tick(bool Fresh){
  if(!Enabled)return;
  ReadBridge();
  Dequeue();
  if(Testing)ReadTestInput();
  TickSourceFilm();
  Film.Tick();
  if(Film.TakeQuit())RequestQuit();
  Music.Tick(World(),Base,InBackdrop()&&!Film.Busy(),Settings.Music);
  if(Screen==EScreen::Loading)TickLoading(Fresh);
  TickArt();
  if(QuitAt&&(Queue.IsEmpty()||NowSec()-QuitAt>1.5))Exit=true;
  if(Screen!=EScreen::Closed&&!Film.OwnsInput()){
   if(Dirty)Rebuild();
   // Regaining the window must give the keys back to the menu.
   if(FSlateApplication::IsInitialized()&&FSlateApplication::Get().IsActive()&&Root&&
      !Root->HasKeyboardFocus()&&!Root->HasFocusedDescendants())
    FSlateApplication::Get().SetKeyboardFocus(Root,EFocusCause::SetDirectly);
  }
 }
 // Call from the host's input step: Esc, P or loss of focus open the pause
 // menu, F6 asks for a quick save. F9 stays a key of the game ("load quick").
 void GameInput(APlayerController* PC,bool Focused){
  if(!Enabled||!PC)return;
  const bool Esc=PC->IsInputKeyDown(EKeys::Escape),P=PC->IsInputKeyDown(EKeys::P),F6=PC->IsInputKeyDown(EKeys::F6);
  if(Screen==EScreen::Closed){
   if(F6&&!PrevF6&&Focused)Save(TEXT("quick"));
   // Key repeat of the press that closed the menu must not reopen it.
   if(((Esc&&!PrevEsc)||(P&&!PrevP))&&NowSec()-ClosedAt>.4)OpenPause();
   else if(!Focused&&State==TEXT("playing")&&!Testing){
    if(!LostFocusAt)LostFocusAt=NowSec();
    else if(NowSec()-LostFocusAt>.3)OpenPause();
   }else LostFocusAt=0.;
  }
  PrevEsc=Esc;PrevP=P;PrevF6=F6;
 }
 // Nothing reaches the game while the menu is open; P belongs to the menu.
 void FilterInput(uint32& Held,int32& DX,int32& DY){
  if(!Enabled)return;
  Held&=~(1u<<11);
  if(Screen!=EScreen::Closed){Held=0;DX=DY=0;return;}
  // The click or key that closed the menu must not act in the game.
  if(SwallowHeld){if(Held)Held=0;else SwallowHeld=false;}
  if(SkipMouse>0){--SkipMouse;DX=DY=0;}
 }
 // Slow camera over the already loaded L00: two shots with a dip to black.
 void DriveCamera(ACameraActor* Camera){
  if(!Camera)return;
  struct FShot {FVector From,To;FRotator Start,End;};  // Source units, pitch/yaw
  static const FShot Shots[2]={
   {{1440,720,-400},{1380,660,-404},{5,-86,0},{5,-94,0}},        // arena, spider lamp
   {{-1480,-4680,300},{-1530,-4720,296},{7,-122,0},{7,-136,0}}}; // chains by the white torch
  const double Length=24.,Time=FMath::Fmod(NowSec(),Length*2.);
  const FShot& S=Shots[Time<Length?0:1];
  const float A=float(FMath::Fmod(Time,Length)/Length);
  FVector At=FMath::Lerp(S.From,S.To,A);
  float Pitch=FMath::Lerp(S.Start.Pitch,S.End.Pitch,A),Yaw=FMath::Lerp(S.Start.Yaw,S.End.Yaw,A);
  if(Testing&&!FixedCamera.IsEmpty()){
   TArray<FString> V;FixedCamera.ParseIntoArray(V,TEXT(","));
   if(V.Num()==5){
    At=FVector(FCString::Atod(*V[0]),FCString::Atod(*V[1]),FCString::Atod(*V[2]));
    Pitch=FCString::Atof(*V[3]);Yaw=FCString::Atof(*V[4]);
   }
  }
  // Same conversion as Game() and the live camera in Ashen02.cpp.
  Camera->SetActorLocationAndRotation(FVector(At.X-1408.,320.-At.Y,At.Z+416.)*2.54,FRotator(-Pitch,-Yaw,0.f));
  if(APlayerController* PC=Player.Get())if(PC->PlayerCameraManager){
   const double Left=FMath::Min(FMath::Fmod(Time,Length),Length-FMath::Fmod(Time,Length));
   const float Black=Testing?0.f:float(FMath::Clamp(1.-Left/1.5,0.,1.));
   PC->PlayerCameraManager->SetManualCameraFade(Black,FLinearColor::Black,false);
   Faded=true;
  }
 }
 void EndBackdrop(){
  if(!Faded)return;
  Faded=false;
  if(APlayerController* PC=Player.Get())if(PC->PlayerCameraManager)PC->PlayerCameraManager->StopCameraFade();
 }
 void Shutdown(){
  if(!Enabled)return;
  Enabled=false;
  Film.Stop();Music.Stop();
  if(Root&&GEngine&&GEngine->GameViewport)GEngine->GameViewport->RemoveViewportWidgetContent(Root.ToSharedRef());
  if(Notice&&GEngine&&GEngine->GameViewport)GEngine->GameViewport->RemoveViewportWidgetContent(Notice.ToSharedRef());
  if(ArtRoot&&GEngine&&GEngine->GameViewport)GEngine->GameViewport->RemoveViewportWidgetContent(ArtRoot.ToSharedRef());
  ArtRoot.Reset();Art.Reset();LogoArt.Reset();
  Notice.Reset();Root.Reset();Body.Reset();Scroll.Reset();Rows.Reset();Thumbs.Reset();
  if(Socket){ISocketSubsystem::Get(PLATFORM_SOCKETSUBSYSTEM)->DestroySocket(Socket);Socket=nullptr;}
 }
private:
 bool Faded=false;
};
