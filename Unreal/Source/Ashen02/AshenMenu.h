#pragma once

// Main menu, pause, load, settings, loading and error screens on Slate
// (z-order 200). Active only with RB_PLAY=1 and RB_LAUNCHER=1 (set by
// Bridge/launcher.py) or RB_MENU=1. The loading layer is also used by ./ashen l00.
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

#include "AshenBackdrop.h"
#include "AshenFilm.h"
#include "AshenMaps.h"
#include "Camera/CameraActor.h"
#include "Camera/CameraComponent.h"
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

enum class EAshenMenuScreen : uint8 {Closed,Main,Pause,Load,Settings,Loading,Error,Difficulty,GameOver};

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
 struct FSaveEntry {FString Name,Label,Map,Time,Thumb;bool Ready=true;};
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
  bool English=false;                  // texts of the game; Bridge/language.py, at the next start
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
 TSharedPtr<FThumb> LogoArt,Art,Runes;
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
 bool EndMissed=false;                 // "menu" came while a command waited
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
 static FLinearColor Bone(float A=1.f){return Srgb(230,220,195,A);}
 static FLinearColor Dim(){return Srgb(156,146,125);}
 static FLinearColor Ember(float A=1.f){return Srgb(184,146,63,A);}
 static FLinearColor Ink(float A){return Srgb(13,11,9,A);}
 // One Polish DM face from the host. Engine faces only if the export is missing.
 TSharedPtr<const FCompositeFont> Typeface;
 FSlateFontInfo Font(const ANSICHAR* Face,int32 Size,int32 Spacing=0) const{
  FSlateFontInfo F=Typeface?FSlateFontInfo(Typeface,float(Size)):FCoreStyle::GetDefaultFontStyle(Face,Size);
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
  if(O->TryGetStringField(TEXT("language"),S))Settings.English=S==TEXT("en");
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
  O->SetStringField(TEXT("language"),Settings.English?TEXT("en"):TEXT("pl"));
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
  if(Holding||!Socket||Queue.IsEmpty()||NowSec()-Queue[0].Sent<.2)return;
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
   (*E)->TryGetBoolField(TEXT("ready"),S.Ready); // false: UE cannot draw that map yet
   Key+=(S.Ready?TEXT("1"):TEXT("0"))+S.Name+TEXT("\n")+S.Label+S.Map+S.Time+S.Thumb+TEXT("\n");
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
  EndMissed=false;
  // The loading screen follows the state itself (TickLoading).
  if(Screen==EScreen::Loading)return;
  if(State==TEXT("error")){ShowError(Message);return;}
  if(!Queue.IsEmpty()){EndMissed=State==TEXT("menu")||State==TEXT("gameover");return;}
  if(State==TEXT("gameover")){
   if(Screen==EScreen::Closed||(Screen!=EScreen::Error&&Parent==EScreen::Pause))Go(EScreen::GameOver);
   return;
  }
  // The game went on by itself, for example with a load of its own.
  if(Parent==EScreen::GameOver&&Screen!=EScreen::Error&&(State==TEXT("playing")||State==TEXT("loading"))){Close();return;}
  if(State==TEXT("menu")){
   if(Screen==EScreen::Closed||(Screen!=EScreen::Error&&Parent!=EScreen::Main)){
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
  // A held command has not been sent yet: it cannot be overdue.
  if(Holding&&!Queue.IsEmpty())Queue[0].Since=T;
  if(!Queue.IsEmpty()&&T-Queue[0].Since>20.){
   const FCommand Lost=Queue[0];Queue.RemoveAt(0);
   if(!Queue.IsEmpty())Queue[0].Since=T;
   if(Lost.Kind==NewGame||Lost.Kind==NewGameIntro||Lost.Kind==Continue||Lost.Kind==LoadSave)
    ShowError(TEXT("Program uruchamiający grę nie odpowiada. Zamknij grę i uruchom ponownie."));
   else if(Lost.Kind!=Quit)Say(TEXT("Program uruchamiający grę nie odpowiada"),4.);
  }
  if(EndMissed&&Queue.IsEmpty()&&!QuitAt)OnStateChanged(State);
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
  BeginArt(LoadMap());
  // A map never prepared: the command waits until it is (AshenWarm.h).
  const int32 Map=Ashen::MapNumber(LoadMap());
  Holding=Map!=INDEX_NONE&&NeedsPrep&&NeedsPrep(uint32(Map));HoldMap=Holding?uint32(Map):0;
  LoadSeq=Enqueue(Intro?uint8(NewGameIntro):Kind,Name);
  Go(EScreen::Loading);
  TickArt();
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
   if(Fresh&&T-PlayingSince>.3&&(!Art||Displayed>=1.f)){Close();return;}
  }else if(State==TEXT("gameover")){
   if(SawLoading){Go(EScreen::GameOver);return;}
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
  if(Next==EScreen::Main||Next==EScreen::Pause||Next==EScreen::GameOver)Parent=Next;
  if(Next!=EScreen::Loading)Automatic=false;
  if(Next==EScreen::Main)LastGeneration=0;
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
   case EScreen::Load:Go(Parent,Parent==EScreen::GameOver?1:2);break;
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
   Add(TEXT("Kontynuuj"),[this](){StartLoad(Continue,FString());},Newest()!=nullptr);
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
  }else if(Screen==EScreen::GameOver){
   Add(TEXT("Wczytaj ostatni zapis"),[this](){StartLoad(Continue,FString());},Newest()!=nullptr);
   Add(TEXT("Wczytaj inny zapis"),[this](){Go(EScreen::Load);},!Saves.IsEmpty());
   Add(TEXT("Menu główne"),[this](){Enqueue(ToMainMenu);Go(EScreen::Main);});
   Add(TEXT("Wyjście"),[this](){RequestQuit();});
  }else if(Screen==EScreen::Load){
   for(int32 I=0;I<Saves.Num();++I){
    const FString Name=Saves[I].Name;
    Add(Saves[I].Label.IsEmpty()?Name:Saves[I].Label,[this,Name](){StartLoad(LoadSave,Name);},Saves[I].Ready).Save=I;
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
   Option(TEXT("Język gry"),
    [this](){return FString(Settings.English?TEXT("Angielski"):TEXT("Polski"));},
    [this](int32){Settings.English=!Settings.English;SettingsChanged=true;
     Say(TEXT("Język zmieni się po ponownym uruchomieniu gry"),4.);});
   Add(TEXT("Przywróć domyślne"),[this](){
    const FString Resolution=Settings.Resolution;const int32 Window=Settings.Window;const bool English=Settings.English;
    Settings=FSettings();Settings.Resolution=Resolution;Settings.Window=Window;Settings.English=English;MouseTouched=true;Changed();});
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
  // Keys still pressed from the lost fight must not choose anything.
  if(Screen==EScreen::GameOver&&NowSec()-OpenedAt<.7)return;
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
  if(Key==EKeys::F9&&Screen==EScreen::GameOver){Activate(0);return true;}
  return false;
 }

 // ---- widgets -----------------------------------------------------------
 TSharedRef<SWidget> Row(int32 Index){
  const FItem& I=Items[Index];
  const bool Option=bool(I.Adjust),IsSave=I.Save!=INDEX_NONE;
  const FLinearColor Color=I.Enabled?Bone():Srgb(96,90,82);
  auto IsSelected=[this,Index](){return Selected==Index&&Items.IsValidIndex(Index)&&Items[Index].Enabled;};
  auto Visible=[IsSelected](){return IsSelected()?EVisibility::HitTestInvisible:EVisibility::Hidden;};
  auto Label=[&](int32 Size){
   return SNew(STextBlock).Text(FText::FromString(I.Label)).Font(Font("Regular",Size,18))
    .ShadowOffset(FVector2D(1,1)).ShadowColorAndOpacity(Ink(.95f))
    .ColorAndOpacity_Lambda([IsSelected,Color](){return FSlateColor(IsSelected()?Srgb(232,191,104):Color);});
  };
  TSharedRef<SHorizontalBox> Line=SNew(SHorizontalBox)
   +SHorizontalBox::Slot().AutoWidth().VAlign(VAlign_Center).Padding(0,0,18,0)
   [SNew(SBox).WidthOverride(9).HeightOverride(9).Visibility_Lambda(Visible)
    .RenderTransform(FSlateRenderTransform(FQuat2D(PI/4.f))).RenderTransformPivot(FVector2D(.5,.5))[Fill(Ember())]];
  if(IsSave){
   const FSaveEntry& S=Saves[I.Save];
   FString Thumb=S.Thumb;
   if(!Thumb.IsEmpty()&&FPaths::IsRelative(Thumb))Thumb=Out/Thumb;
   // Source sometimes writes an entirely black BGR24 screenshot during a fade.
   if(Thumb.EndsWith(TEXT(".tga"))&&IFileManager::Get().FileSize(*Thumb)<=1048576){
    TArray<uint8> Raw;
    if(FFileHelper::LoadFileToArray(Raw,*Thumb)&&Raw.Num()>=18&&Raw[2]==2&&Raw[16]==24){
     const int32 First=18+Raw[0];
     const int64 Count=3LL*(Raw[12]+256*Raw[13])*(Raw[14]+256*Raw[15]);
     if(Count>0&&First+Count<=Raw.Num()&&FMemory::MemIsZero(Raw.GetData()+First,Count))Thumb.Empty();
    }
   }
   if(Thumb.IsEmpty()||!FPaths::FileExists(Thumb)){
    if(Ashen::MapNumber(S.Map)!=INDEX_NONE)
     Thumb=Base/TEXT("Loading")/(TEXT("thumb_")+S.Map.Left(3).ToLower()+TEXT(".jpg"));
   }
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
    [SNew(SBox).WidthOverride(144.f).HeightOverride(81.f)[Picture]];
   FString Detail=S.Map;
   if(!S.Ready)Detail+=TEXT(" – mapa nie jest jeszcze gotowa");
   if(!S.Time.IsEmpty()&&!I.Label.Contains(S.Time))Detail+=(Detail.IsEmpty()?TEXT(""):TEXT("    "))+S.Time;
   Line->AddSlot().FillWidth(1.f).VAlign(VAlign_Center)
    [SNew(SVerticalBox)
     +SVerticalBox::Slot().AutoHeight()[Label(19)]
     +SVerticalBox::Slot().AutoHeight().Padding(0,4,0,0)[Text(Detail,Font("Light",14),Dim())]];
  }else{
   Line->AddSlot().FillWidth(1.f).VAlign(VAlign_Center).Padding(0,Option?3:8,0,Option?3:8)
    [Label(Option?17:22)];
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
      [SNew(STextBlock).Font(Font("Regular",17)).ColorAndOpacity(Bone())
       .Text_Lambda([this,Index](){return Items.IsValidIndex(Index)&&Items[Index].Value
         ?FText::FromString(Items[Index].Value()):FText::GetEmpty();})]];
    Line->AddSlot().AutoWidth().VAlign(VAlign_Center)[Arrow(TEXT("›"),1)];
   }
  }
  return SNew(SButton).ButtonStyle(FCoreStyle::Get(),"NoBorder").IsFocusable(false).ContentPadding(0)
   .HAlign(HAlign_Fill).VAlign(VAlign_Fill)
   .OnHovered_Lambda([this,Index](){if(Items.IsValidIndex(Index)&&Items[Index].Enabled)Selected=Index;})
   .OnClicked_Lambda([this,Index](){Activate(Index);return FReply::Handled();})
   [Line];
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
 // The save behind "Kontynuuj": the list starts with the newest one.
 const FSaveEntry* Newest() const{return Saves.FindByPredicate([](const FSaveEntry& S){return S.Ready;});}
 // The map the pending load leads to, as far as the menu knows it.
 FString LoadMap() const{
  if(LoadKind==NewGame)return TEXT("L00");
  if(LoadKind==Continue)return Newest()?Newest()->Map:FString();
  for(const FSaveEntry& S:Saves)if(S.Name==LoadName)return S.Map;
  return FString();
 }
 // Completed work only. Seconds from play_20261231_203710 (boot to console,
 // spawn, AR04) and ostre/out/po5 (chapter builds and three mip passes).
 float Target=0,Displayed=0;
 bool Automatic=false,HasSample=false;
 bool Holding=false;uint32 HoldMap=0;
 uint32 LastGeneration=0,BeforeLoad=0;
 uint32 TransitionMap=0;
 double NextTransitionRead=0.;
 double NextStageRead=0.;
 int64 TimingOffset=0,ConsoleOffset=0;
 FString ConsolePath;
 // Read only complete new lines. A new boot replaces the old console file.
 static FString Tail(const FString& Path,int64& Offset){
  if(Path.IsEmpty())return {};
  const int64 End=IFileManager::Get().FileSize(*Path);
  if(End<=0||End==Offset)return {};
  TUniquePtr<FArchive> File(IFileManager::Get().CreateFileReader(*Path,FILEREAD_AllowWrite));
  if(!File)return {};
  const int64 Size=File->TotalSize();
  if(Size<=0)return {};
  if(Size<Offset)Offset=0;
  const int64 Start=FMath::Max<int64>(Offset,Size-65536);
  TArray<ANSICHAR> Bytes;Bytes.SetNumUninitialized(Size-Start+1);
  File->Seek(Start);File->Serialize(Bytes.GetData(),Size-Start);
  if(File->IsError())return {};
  int32 N=Bytes.Num()-1;
  while(N&&Bytes[N-1]!='\n')--N;
  Bytes[N]=0;Offset=Start+N;
  return FString(ANSI_TO_TCHAR(Bytes.GetData()));
 }
 FString Chapter,Stage;
 void Credit(float Seconds,const TCHAR* Caption){
  if(Seconds<Target)return;
  Target=Seconds;Stage=Caption;
 }
 // The picture of the map, else of its chapter (L02_A shares the city with B1),
 // else the general one. Only known names from menu.json.
 FString ArtFile(const FString& Map) const{
  if(Ashen::MapNumber(Map)!=INDEX_NONE){
   const FString Exact=TEXT("loading_")+Map.ToLower()+TEXT(".jpg");
   if(FPaths::FileExists(Base/TEXT("Loading")/Exact))return Exact;
   TArray<FString> Files;
   IFileManager::Get().FindFiles(Files,*(Base/TEXT("Loading")/(TEXT("loading_")+Map.Left(3).ToLower()+TEXT("_*.jpg"))),true,false);
   if(Files.Num()){Files.Sort();return Files[0];}
  }
  return TEXT("loading_hint.jpg");
 }
 void PrepareArt(const FString& Map){
  if(!ArtRoot)return;
  Chapter=Map.Left(3).ToLower();
  const FString File=ArtFile(Map);
  if(Art&&ArtName==File)return;
  ArtRoot->SetContent(SNullWidget::NullWidget);
  Art=Picture(File);ArtName=File;
  if(!Art)Art=Picture(TEXT("loading_hint.jpg"));
  if(Art)ArtRoot->SetContent(ArtPage());
 }
 void BeginArt(const FString& Map,bool Auto=false){
  if(!ArtRoot)return;
  Automatic=Auto;HasSample=false;BeforeLoad=LastGeneration;
  Target=Displayed=0;NextStageRead=0.;
  TimingOffset=Auto?0:FMath::Max<int64>(0,IFileManager::Get().FileSize(*(Out/TEXT("source-timing.log"))));
  ConsoleOffset=Auto||ConsolePath.IsEmpty()?0:FMath::Max<int64>(0,IFileManager::Get().FileSize(*ConsolePath));
  Stage=TEXT("Uruchamianie gry");
  PrepareArt(Map);
 }
 void SourceProgress(){
  if(HasSample||NowSec()<NextStageRead)return;
  NextStageRead=NowSec()+.2;
  const FString Path=Out/TEXT("source-timing.log");
  // record.py logs timing only once per process. F9 and chapter changes
  // have another Spawn Server line in the marked host, before the first AR04.
  const FString Console=Tail(ConsolePath,ConsoleOffset);
  const int32 At=Console.Find(TEXT("Spawn Server "),ESearchCase::IgnoreCase,ESearchDir::FromEnd);
  if(At>=0){
   // The name ends with a space, a line or a colon before a landmark.
   const FString Rest=Console.Mid(At+13).TrimStart();
   int32 End=0;while(End<Rest.Len()&&(FChar::IsAlnum(Rest[End])||Rest[End]==TEXT('_')))++End;
   if(const int32 I=Ashen::MapNumber(Rest.Left(End));I!=INDEX_NONE){
    if(Automatic)PrepareArt(Ashen::MapName(I));
    Credit(17.f,TEXT("Wczytywanie mapy"));
   }
  }
  const FString Log=Tail(Path,TimingOffset);
  if(Log.Contains(TEXT("stage=game_sh_enter")))Credit(.82f,TEXT("Uruchamianie gry"));
  if(Log.Contains(TEXT("stage=proton_exec")))Credit(.88f,TEXT("Uruchamianie gry"));
  if(Log.Contains(TEXT("source=1")))Credit(7.9f,TEXT("Przygotowywanie mapy"));
  if(Log.Contains(TEXT("stage=console_log_open")))Credit(7.9f,TEXT("Przygotowywanie mapy"));
  if(Log.Contains(TEXT("stage=spawn_server")))Credit(17.f,TEXT("Wczytywanie mapy"));
  if(Log.Contains(TEXT("stage=first_rb01")))Credit(32.8f,TEXT("Ustawianie kamery"));
 }
 // A map prepared before it can be loaded (AshenWarm.h): the same picture and
 // bar, with its own caption and share done.
 bool Preparing=false;float PrepDone=0.f;FString PrepText;
 float LoadFill() const{return Preparing?PrepDone:Displayed;}
 // No exported pictures at all: the title instead of one, the same bar.
 TSharedRef<SWidget> BarePage(){
  return SNew(SOverlay)
   +SOverlay::Slot()[Fill(Srgb(9,8,7))]
   +SOverlay::Slot()
   [SNew(SDPIScaler).DPIScale_Lambda([this](){return Scale();})
    [SNew(SBox).HAlign(HAlign_Center).VAlign(VAlign_Center)
     [SNew(SVerticalBox)
      +SVerticalBox::Slot().AutoHeight().HAlign(HAlign_Center).Padding(0,0,0,56)[Logo(44)]
      +SVerticalBox::Slot().AutoHeight().HAlign(HAlign_Center)
      [SNew(STextBlock).Font(Font("Light",22,40)).ColorAndOpacity(Bone())
       .Text_Lambda([this](){return FText::FromString(LoadingText());})]
      +SVerticalBox::Slot().AutoHeight().HAlign(HAlign_Center).Padding(0,20,0,0)
      [SNew(SBox).WidthOverride(640.f).HeightOverride(8.f).HAlign(HAlign_Left)
       [SNew(SBox).WidthOverride_Lambda([this](){return FOptionalSize(640.f*LoadFill());}).Clipping(EWidgetClipping::ClipToBounds)
        [Fill(Ember())]]]]]];
 }
 TSharedRef<SWidget> ArtPage(){
  const float SlotWidth=1440.f;  // picture pixels of the 2560x1440 art
  TSharedRef<SWidget> Bar=SNew(SBox).WidthOverride(SlotWidth).HeightOverride(16.f).HAlign(HAlign_Left)
   [SNew(SBox).WidthOverride_Lambda([this,SlotWidth](){return FOptionalSize(SlotWidth*LoadFill());}).Clipping(EWidgetClipping::ClipToBounds)
    [Fill(Ember())]];
  TSharedRef<SWidget> Painted=SNew(SBox).WidthOverride(2560.f).HeightOverride(1440.f)
   [SNew(SOverlay)
    +SOverlay::Slot()[SNew(SImage).Image(&Art->Brush)]
    // Dimmed bottom, under the slot so that its glow stays bright.
    +SOverlay::Slot().VAlign(VAlign_Bottom)
    [SNew(SBox).HeightOverride(380.f)
     [SNew(SComplexGradient).Orientation(Orient_Horizontal)
      .GradientColors(TArray<FLinearColor>({Ink(0.f),Ink(.7f),Ink(.8f),Ink(.55f)}))]]
    +SOverlay::Slot().HAlign(HAlign_Left).VAlign(VAlign_Top).Padding(560,1352,0,0)[Bar]
    // In picture pixels, so that it stays above the frame of the bar at any size.
    +SOverlay::Slot().HAlign(HAlign_Center).VAlign(VAlign_Bottom).Padding(0,0,0,118)
    [SNew(STextBlock).Font(Font("Regular",21,120)).ColorAndOpacity(Bone())
     .ShadowOffset(FVector2D(1.5f,1.5f)).ShadowColorAndOpacity(FLinearColor::Black)
     .Text_Lambda([this](){return FText::FromString(LoadingText());})]];
  // Fill the window and crop, never stretch; the bottom with the slot stays.
  return SNew(SScaleBox).Stretch(EStretch::ScaleToFill).HAlign(HAlign_Center).VAlign(VAlign_Bottom)
   .Clipping(EWidgetClipping::ClipToBounds)[Painted];
 }
 void TickArt(){
  const double T=NowSec();
  const float Step=FMath::Clamp(float(T-ArtTime),0.f,1.f/30.f);
  ArtTime=T;
  if(!ArtRoot)return;
  if(Preparing){
   ArtAlpha=1.f;ArtRoot->SetRenderOpacity(1.f);ArtRoot->SetVisibility(EVisibility::HitTestInvisible);return;
  }
  if(!Art)return;
  if(Screen==EScreen::Loading||Automatic){
   SourceProgress();
   // Ease only towards a confirmed milestone, even after a long GT stall.
   Displayed=FMath::Min(Target/38.6f,Displayed+Step*1.35f);
   ArtAlpha=1.f;
   if(Automatic&&Displayed>=1.f)Automatic=false;
  }
  else if(Screen==EScreen::Closed)ArtAlpha=FMath::Max(0.f,ArtAlpha-Step/.8f);
  else ArtAlpha=0.f;
  ArtRoot->SetRenderOpacity(ArtAlpha);
  ArtRoot->SetVisibility(ArtAlpha>0.f?EVisibility::HitTestInvisible:EVisibility::Collapsed);
  if(ArtAlpha<=0.f&&Screen!=EScreen::Loading&&!Automatic){
   ArtRoot->SetContent(SNullWidget::NullWidget);Art.Reset();ArtName.Empty();
  }
 }
 // The original title, "The Second Coming" only as a line under it.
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
  Box->AddSlot().AutoHeight().HAlign(HAlign_Center).Padding(0,12,0,0)
   [Text(TEXT("THE SECOND COMING"),Font("Regular",FMath::Max(14,Size/4),370),Ember())];
  return Box;
 }
 TSharedRef<SWidget> Heading(const FString& Title) const{
  return SNew(SVerticalBox)
   +SVerticalBox::Slot().AutoHeight()[Text(Title,Font("Regular",32,30),Bone())]
   +SVerticalBox::Slot().AutoHeight().HAlign(HAlign_Left).Padding(2,6,0,18)[Line(178.f,Ember(.7f))];
 }
 // Left shade so text stays readable over the moving scene.
 static TSharedRef<SWidget> Shade(){
  return SNew(SHorizontalBox)
   +SHorizontalBox::Slot().FillWidth(.84f)
   [SNew(SComplexGradient).Orientation(Orient_Vertical)
    .GradientColors(TArray<FLinearColor>({Ink(.99f),Ink(.94f),Ink(.54f),Ink(0.f)}))]
   +SHorizontalBox::Slot().FillWidth(.16f)[SNew(SBox)];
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
  if(Preparing)return PrepText;
  if(Art)return Stage;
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
  if(Screen!=EScreen::Loading){
   if(Parent==EScreen::GameOver)Page->AddSlot()[Fill(Ink(.8f))];
   else if(Parent==EScreen::Pause||Screen==EScreen::Error)Page->AddSlot()[Fill(Ink(.53f))];
   if(Screen==EScreen::Settings||Screen==EScreen::Load)Page->AddSlot()[Fill(Ink(.3f))];
   Page->AddSlot()[Shade()];
   if(Runes)Page->AddSlot()[SNew(SScaleBox).RenderOpacity(.37f).Stretch(EStretch::ScaleToFill)
    .Clipping(EWidgetClipping::ClipToBounds)[SNew(SImage).Image(&Runes->Brush)]];
  }
  if(Screen==EScreen::Main){
   Page->AddSlot().HAlign(HAlign_Left).VAlign(VAlign_Center).Padding(94,0,0,20)
    [SNew(SVerticalBox)
     +SVerticalBox::Slot().AutoHeight().Padding(0,0,0,34)[Logo(60)]
     +SVerticalBox::Slot().AutoHeight().Padding(24,0,0,0)[List(0,Items.Num(),390.f)]];
  }else if(Screen==EScreen::Difficulty){
   Page->AddSlot().HAlign(HAlign_Left).VAlign(VAlign_Center).Padding(94,0,0,20)
    [SNew(SVerticalBox)
     +SVerticalBox::Slot().AutoHeight()[Heading(TEXT("Poziom trudności"))]
     +SVerticalBox::Slot().AutoHeight()[List(0,Items.Num(),330.f)]];
  }else if(Screen==EScreen::Pause){
   Page->AddSlot().HAlign(HAlign_Left).VAlign(VAlign_Center).Padding(94,0,0,0)
    [SNew(SVerticalBox)
     +SVerticalBox::Slot().AutoHeight()[Heading(TEXT("Pauza"))]
     +SVerticalBox::Slot().AutoHeight()[List(0,Items.Num(),500.f)]];
  }else if(Screen==EScreen::GameOver){
   Page->AddSlot().HAlign(HAlign_Left).VAlign(VAlign_Center).Padding(94,0,0,0)
    [SNew(SVerticalBox)
     +SVerticalBox::Slot().AutoHeight()[Heading(TEXT("Koniec gry"))]
     +SVerticalBox::Slot().AutoHeight()[List(0,Items.Num(),500.f)]];
  }else if(Screen==EScreen::Load){
   SAssignNew(Scroll,SScrollBox);
   const int32 Count=Items.Num()-1;
   for(int32 I=0;I<Count;++I){
    Rows[I]=Row(I);
    Scroll->AddSlot().Padding(0,0,8,4)[Rows[I].ToSharedRef()];
   }
   Page->AddSlot().HAlign(HAlign_Left).VAlign(VAlign_Fill).Padding(94,70,0,64)
    [SNew(SBox).WidthOverride(700.f)
     [SNew(SVerticalBox)
      +SVerticalBox::Slot().AutoHeight()[Heading(TEXT("Wczytaj grę"))]
      +SVerticalBox::Slot().FillHeight(1.f)[Scroll.ToSharedRef()]
      +SVerticalBox::Slot().AutoHeight().Padding(0,10,0,0)[List(Count,Items.Num(),220.f)]]];
   if(!Count)Page->AddSlot().HAlign(HAlign_Center).VAlign(VAlign_Center)
    [Text(TEXT("Brak zapisów"),Font("Light",18),Dim())];
  }else if(Screen==EScreen::Settings){
   Page->AddSlot().HAlign(HAlign_Left).VAlign(VAlign_Center).Padding(94,0,0,12)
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
   Page->AddSlot().HAlign(HAlign_Left).VAlign(VAlign_Center).Padding(94,0,0,0)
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
   if(Screen==EScreen::Pause&&Allowed(TEXT("RB_UI_HINTS")))
    Page->AddSlot().HAlign(HAlign_Left).VAlign(VAlign_Bottom).Padding(94,0,0,30)
     [Text(TEXT("Tab   Ekwipunek      O   Cele      F6   Zapisz      F9   Wczytaj"),Font("Light",13),Dim())];
   if(Screen==EScreen::Main&&!Message.IsEmpty())Page->AddSlot().HAlign(HAlign_Right).VAlign(VAlign_Top).Padding(0,22,28,0)
    [Text(Message,Font("Light",12),Bone(.8f))];
  }
  if(Screen==EScreen::Main)Page->AddSlot().HAlign(HAlign_Right).VAlign(VAlign_Bottom).Padding(0,0,28,22)
   [Text(TEXT("0.4.0-beta.1"),Font("Light",11),Dim())];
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

  Runes=Picture(TEXT("runes.png"));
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
 // Call every frame while a map is being prepared. Needs InitArt.
 void Prep(uint32 Map,const FString& Caption,float Share){
  if(!ArtRoot)return;
  PrepText=Caption;PrepDone=Share;
  if(!Preparing){
   Preparing=true;
   PrepareArt(Ashen::MapName(Map));
   if(!Art)ArtRoot->SetContent(BarePage());
  }
  TickArt();
 }
 void EndPrep(){
  if(!Preparing)return;
  Preparing=false;
  if(!Art){ArtRoot->SetContent(SNullWidget::NullWidget);ArtRoot->SetVisibility(EVisibility::Collapsed);ArtAlpha=0.f;}
  // A load takes over with its stages; else the full bar stays and fades.
  else if(Screen!=EScreen::Loading&&!Automatic){Stage=PrepText;Displayed=1.f;Target=38.6f;}
 }
 void InitArt(const FString& InBase,const FString& InOut){
  if(ArtRoot||!GEngine||!GEngine->GameViewport)return;
  Base=InBase;Out=InOut;
  const FString Host=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_HOST"));
  if(!Host.IsEmpty()&&FPaths::FileExists(Host/TEXT(".ashen-l00-sandbox")))
   ConsolePath=Host/TEXT("game/ashen_r2/console.log");
  const FString File=Base/TEXT("Loading/DM.ttf");
  if(FPaths::FileExists(File))Typeface=MakeShared<FCompositeFont>(FName("Regular"),File,EFontHinting::Default,EFontLoadingPolicy::LazyLoad);
  if(!Allowed(TEXT("RB_LOADING_ART")))return;
  SAssignNew(ArtRoot,SBox).Visibility(EVisibility::Collapsed);
  GEngine->GameViewport->AddViewportWidgetContent(ArtRoot.ToSharedRef(),202);
  if(FPlatformMisc::GetEnvironmentVariable(TEXT("RB_LAUNCHER"))!=TEXT("1")&&
     FPlatformMisc::GetEnvironmentVariable(TEXT("RB_MENU"))!=TEXT("1")){
   BeginArt(TEXT("L00"),true);TickArt();PaintArt();
  }
 }
 void PaintArt(){
  // Called on the game thread from OnBeginFrame, outside Slate input/paint.
  if(Art&&ArtAlpha>0&&FSlateApplication::IsInitialized()&&!Film.Busy())
   FSlateApplication::Get().Tick(ESlateTickType::Widgets);
 }
 void MapSample(uint32 Map,uint32 Gen){
  if(!ArtRoot||!Gen||Gen==LastGeneration)return;
  if(Screen==EScreen::Closed&&!Automatic)BeginArt(Ashen::MapName(Map),true);
  LastGeneration=Gen;
  if(Screen!=EScreen::Loading&&!Automatic)return;
  PrepareArt(Ashen::MapName(Map));HasSample=true;
  Credit(33.7f,TEXT("Przygotowywanie sceny"));
  TickArt();PaintArt();
 }
 // The sample came from a map that cannot be drawn: no picture will follow.
 void MapFailed(const FString& Why){
  if(Automatic){Automatic=false;ArtAlpha=0.f;}
  if(Enabled&&Screen==EScreen::Loading)ShowError(Why);
 }
 void SceneProgress(uint32 Map,uint32 Gen,bool Waiting,int32 Frames,bool Pending,const FString& Status){
  // Source publishes the destination when it starts loading. Let the host
  // prepare that scene while the automatic loading screen covers the game.
  static const bool PreloadTransition=Allowed(TEXT("RB_PRELOAD_TRANSITION"));
  if(!Enabled||!PreloadTransition||!Waiting||Status!=TEXT("loading")||Screen!=EScreen::Closed){
   TransitionMap=0;NextTransitionRead=0.;
  }else if(NowSec()>=NextTransitionRead){
   NextTransitionRead=NowSec()+.2;
   FString Destination;
   const uint32 Previous=TransitionMap;
   TransitionMap=0;
   if(FFileHelper::LoadFileToString(Destination,*(Out/TEXT("source-map")),FFileHelper::EHashOptions::None,FILEREAD_Silent)){
    const int32 TargetMap=Ashen::MapNumber(Destination.TrimStartAndEnd());
    if(TargetMap>0&&Ashen::MapReady(uint32(TargetMap)))TransitionMap=uint32(TargetMap);
   }
   if(TransitionMap&&TransitionMap!=Previous)
    UE_LOG(LogTemp,Display,TEXT("Reborn TIMING preload_transition map=%s"),Ashen::MapName(TransitionMap));
  }
  if(!ArtRoot)return;
  if(Screen==EScreen::Closed&&Waiting&&!Automatic&&Status==TEXT("loading")){
   BeginArt(Ashen::MapName(Map),true);
   TimingOffset=FMath::Max<int64>(0,IFileManager::Get().FileSize(*(Out/TEXT("source-timing.log"))));
   Credit(17.f,TEXT("Wczytywanie mapy"));
  }
  if(Automatic&&(Status==TEXT("unsupported")||Status==TEXT("film")||Screen!=EScreen::Closed)){
   Automatic=false;ArtAlpha=0.f;
  }
  if((Automatic||Screen==EScreen::Loading)&&Gen&&!Waiting&&Gen!=BeforeLoad&&HasSample){
   Credit(36.1f+2.5f*(Pending?0.f:(12-Frames)/12.f),Frames||Pending?TEXT("Wczytywanie tekstur"):TEXT("Gotowe"));
  }
  if(Screen==EScreen::Closed&&Art)TickArt();
 }
 bool IsEnabled() const{return Enabled;}
 bool IsOpen() const{return Enabled&&Screen!=EScreen::Closed;}
 bool WantsExit() const{return Exit;}
 // Number of the map behind the loading screen; 0 also when it is unknown.
 // Set by the host: true when the map has to be prepared before it is loaded.
 TFunction<bool(uint32)> NeedsPrep;
 bool Held() const{return Holding;}
 uint32 HeldMap() const{return HoldMap;}
 void Release(){
  if(!Holding)return;
  Holding=false;
  if(!Queue.IsEmpty()){Queue[0].Since=LoadStarted=NowSec();Queue[0].Sent=0.;SendHead();}
 }
 // Pause and resume around a map that is prepared during play.
 void HoldGame(bool On){if(Enabled)Enqueue(On?uint8(PauseGame):uint8(ResumeGame));}
 // The main menu is up and nothing is being started: time for background work.
 bool Quiet() const{return InBackdrop()&&!Film.Busy()&&Queue.IsEmpty()&&!QuitAt;}
 uint32 LoadingMap() const{
  if(Enabled&&Screen==EScreen::Loading)
   return uint32(FMath::Max(0,Ashen::MapNumber(LoadMap())));
  return Enabled&&Screen==EScreen::Closed?TransitionMap:0;
 }
 // The game behind the main menu, a film or the loading screen is not heard.
 bool HidesGame() const{return InBackdrop()||Film.Busy()||(Enabled&&Screen==EScreen::Loading);}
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
  if(Screen!=EScreen::Closed)TickArt();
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
  // The menu scene fills ultrawide windows. Restore gameplay framing on exit.
  if(!BackdropCamera.IsValid()){
   BackdropCamera=Camera->GetCameraComponent();
   WasConstrained=BackdropCamera->bConstrainAspectRatio;
   BackdropCamera->SetConstraintAspectRatio(false);
   Ashen::BackdropBegan().Broadcast(Camera);
  }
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
  if(BackdropCamera.IsValid())BackdropCamera->SetConstraintAspectRatio(WasConstrained);
  BackdropCamera.Reset();
  if(!Faded)return;
  Faded=false;
  if(APlayerController* PC=Player.Get())if(PC->PlayerCameraManager)PC->PlayerCameraManager->StopCameraFade();
 }
 void Shutdown(){
  if(!Enabled&&!ArtRoot)return;
  Enabled=false;
  Film.Stop();Music.Stop();
  if(Root&&GEngine&&GEngine->GameViewport)GEngine->GameViewport->RemoveViewportWidgetContent(Root.ToSharedRef());
  if(Notice&&GEngine&&GEngine->GameViewport)GEngine->GameViewport->RemoveViewportWidgetContent(Notice.ToSharedRef());
  if(ArtRoot&&GEngine&&GEngine->GameViewport)GEngine->GameViewport->RemoveViewportWidgetContent(ArtRoot.ToSharedRef());
  ArtRoot.Reset();Art.Reset();LogoArt.Reset();Runes.Reset();
  Notice.Reset();Root.Reset();Body.Reset();Scroll.Reset();Rows.Reset();Thumbs.Reset();
  if(Socket){ISocketSubsystem::Get(PLATFORM_SOCKETSUBSYSTEM)->DestroySocket(Socket);Socket=nullptr;}
 }
private:
 TWeakObjectPtr<UCameraComponent> BackdropCamera;
 bool WasConstrained=false,Faded=false;
};
