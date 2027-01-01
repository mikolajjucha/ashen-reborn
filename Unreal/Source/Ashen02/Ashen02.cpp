#include "CoreMinimal.h"
#include "Containers/ChunkedArray.h"
#include "Modules/ModuleManager.h"
#include "Engine/Engine.h"
#include "UnrealEngine.h"
#include "Engine/World.h"
#include "Engine/StaticMeshActor.h"
#include "Engine/StaticMesh.h"
#include "Components/StaticMeshComponent.h"
#include "Engine/PointLight.h"
#include "Components/PointLightComponent.h"
#include "Engine/ExponentialHeightFog.h"
#include "Components/ExponentialHeightFogComponent.h"
#include "Camera/CameraActor.h"
#include "Camera/CameraComponent.h"
#include "GameFramework/PlayerController.h"
#include "GameFramework/PlayerInput.h"
#include "Camera/PlayerCameraManager.h"
#include "Engine/GameViewportClient.h"
#include "InputCoreTypes.h"
#include "Serialization/JsonSerializer.h"
#include "Framework/Application/SlateApplication.h"
#include "Widgets/SOverlay.h"
#include "Widgets/Layout/SBorder.h"
#include "Widgets/Layout/SBox.h"
#include "Widgets/SBoxPanel.h"
#include "Widgets/Text/STextBlock.h"
#include "Styling/CoreStyle.h"
#include "Rendering/SlateRenderer.h"
#include "RenderingThread.h"
#include "UnrealClient.h"
#include "ContentStreaming.h"
#include "AssetCompilingManager.h"
#include "EngineUtils.h"
#include "AshenMarkWrite.h"
#include "Common/UdpSocketBuilder.h"
#include "HAL/PlatformFileManager.h"
#include "AshenEntities.h"
#include "AshenPropLink.h"
#include "AshenWorldCollision.h"
#include "AshenMove.h"
#include "AshenExtras.h"
#include "AshenDecals.h"
#include "AshenEntrance.h"
#include "AshenGate.h"
#include "AshenPlanks.h"
#include "AshenTunnel.h"
#include "AshenChest.h"
#include "AshenCoffin.h"
#include "AshenUndead.h"
#include "AshenGeneration.h"
#include "AshenL01Lights.h"
#include "AshenLook.h"
#include "AshenCamera.h"
#include "AshenLookMats.h"
#include "AshenFacades.h"
#include "AshenBones.h"
#include "AshenLoose.h"
#include "AshenNewGround.h"
#include "AshenPropTex.h"
#include "AshenNpcSlots.h"
#include "AshenChain.h"
#include "AshenWater.h"
#include "AshenSmoke.h"
#include "AshenAmbient.h"
#include "AshenWebs.h"
#include "AshenFire.h"
#include "AshenGround.h"
#include "AshenVeg.h"
#include "AshenGrass.h"
#include "AshenIvy.h"
#include "AshenTrees.h"
#include "AshenNewRocks.h"
#include "AshenScans.h"
#include "AshenFx.h"
#include "AshenLightFx.h"
#include "AshenBeams.h"
#include "AshenLowFog.h"
#include "AshenSky.h"
#include "AshenGrade.h"
#include "AshenBlood.h"
#include "AshenViewAnimation.h"
#include "AshenCombat.h"
#include "AshenHud.h"
#include "AshenScenes.h"
#include "AshenInventory.h"
#include "AshenSpells.h"
#include "AshenFight.h"
#include "AshenRig.h"
#include "AshenTracks.h"
#include "AshenBurning.h"
#include "AshenSound.h"
#include "AshenSoundPlay.h"
#include "AshenLogic.h"
#include "AshenCalls.h"
#include "AshenImpacts.h"
#include "AshenBursts.h"
#include "AshenMenu.h"
#include "AshenPso.h"
#include "AshenWarm.h"
#include <time.h>

namespace Ashen {
static uint64 Now(){timespec T;clock_gettime(CLOCK_MONOTONIC,&T);return uint64(T.tv_sec)*1000000000+T.tv_nsec;}
#pragma pack(push,1)
struct Packet {uint32 Magic;uint64 T;uint32 Q;float X,Y,Z,P,A,R,G,H,I;int32 Hands,Guard,Flags;};
#pragma pack(pop)
static_assert(sizeof(Packet)==64);
struct Mark {uint32 Q;uint64 T,Apply,Ready;};
struct NpcRecord {int32 Id,Serial;float X,Y,Z;int32 Pose;};
static_assert(sizeof(NpcRecord)==24);
struct GateSample {bool Present=false;uint16 Lift=65535,Pitch=65535;};
struct ExitSample {bool Present=false;uint16 Lift=0;};
struct PlankSample {bool Present=false;uint32 Mask=0;float Beam[6]={0,0,0,0,0,0};};
struct TunnelSample {bool Present=false;uint32 Mask=0;float Props[18]={};};
struct ChestSample {bool Present=false;uint32 Mask=0;float Props[12]={};};
struct CoffinSample {bool Present=false;uint32 Mask=0;float Props[6]={};};
struct UndeadSample {bool Present=false;int32 Id=-1,Serial=-1;float X=0,Y=0,Z=0,Yaw=0;int32 Phase=0;};
using Values=TArray<TSharedPtr<FJsonValue>>;
static FVector Loc(const Values &V,int I){return FVector(V[I]->AsNumber(),V[I+1]->AsNumber(),V[I+2]->AsNumber());}
static FRotator Rotation(const Values& V,int I){return FRotator(V[I+1]->AsNumber(),V[I+2]->AsNumber(),V[I]->AsNumber());}
static FVector Game(float X,float Y,float Z){return FVector(X-1408,320-Y,Z+416)*2.54;}
class FReborn : public FDefaultGameModuleImpl {
 FString Mode,Base,Out;
 FSoundTap SoundTap;
 FSoundPlay SoundPlay;
 FCalls Calls;
 FAshenLogic Logic;                       // RB_UE_LOGIC=1: map logic beside Source
 Ashen::FWorldCollision WorldCollision;   // RB_UE_WORLD=1: the ground Source walks on
 Ashen::FLookMats LookMats;
 bool WallsDrawn=false;
 Ashen::FBones Bones;
 Ashen::FLoose Loose;
 Ashen::FPropTex PropTex;
 bool Play=false,Verify=false,Campaign=false,ManualL00=false,MaterialsReady=false;
 bool DeferL01=true,DeferInit=true,MapLoaded[Ashen::MapCount]={true};
 // What a later map spawned, so that it can go when another one is entered.
 TArray<TWeakObjectPtr<AActor>> MapActors[Ashen::MapCount];
 TArray<int32> ResidentMaps{0}; // L00 and loaded chapters, in map order
 bool MapBroken[Ashen::MapCount]={};
 uint32 FailedGeneration=0;int32 MissingMap=-1;FString UnsupportedMap;uint32 PreparedMap=0;
 int32 DeferredStage=0;
 double DeferredStart=0.;
 TWeakObjectPtr<UWorld> GameWorld;
 struct FScene {
  TArray<AStaticMeshActor*> StaticActors;
  TArray<UPointLightComponent*> Lights;
  TMap<int32,AStaticMeshActor*> Moving;
  void Show(bool Visible){
   for(auto* Actor:StaticActors)Actor->SetActorHiddenInGame(!Visible);
   for(auto* Light:Lights)Light->SetVisibility(Visible);
   // Apply sets visibility and lift from the first sample on activation.
   if(!Visible)for(auto& Pair:Moving)Pair.Value->SetActorHiddenInGame(true);
  }
 };
 FScene Scenes[Ashen::MapCount];
 FEntrance Entrance;
 // Brush and prop entities from EN01, manual L00 only.
 FEntities Entities;
 FPropLink PropLink;
 FMove Move;
 bool EntitiesSceneSwapped[Ashen::MapCount]={};
 FGate Gate;
 FPlanks Planks;
 FTunnel Tunnel;
 FChest Chest;
 FCoffin Coffin;
 FViewAnimation ViewAnimation;
 FCombat Combat;
 FHud Hud;
 FSceneFx SceneFx;
 // Belt, active spell and the game's own panels (UI01); RB_UI=0 disables it.
 FInventory Inventory;
 FFight Fight;
 FUndead Undead;
 // Chapter*[I]: map I+1. L00 keeps its own members.
 static constexpr int32 ChapterCount=Ashen::MapCount-1;
 FAshenChain Chain,ChapterChain[ChapterCount];
 Ashen::FWater Water,ChapterWater[ChapterCount];
 Ashen::FSmoke Smoke,ChapterSmoke[ChapterCount];
 Ashen::FAmbient Ambient;
 Ashen::FGround Ground;
 Ashen::FVeg Veg;             // RB_VEG=0
 Ashen::FGrassTouch GrassTouch; // RB_GRASS_TOUCH=0
 Ashen::FIvy Ivy;             // RB_IVY=0
 Ashen::FTrees Trees;
 Ashen::FNewRocks NewRocks;
 Ashen::FScans Scans;
 Ashen::FFx Fx;
 Ashen::FBeams LightBeams;   // RB_BEAMS=0
 Ashen::FLowFog LowFog;      // RB_LOW_FOG=0
 Ashen::FLightFx LightFx[Ashen::MapCount];
 Ashen::FImpacts Impacts;
 bool KeyThere=false;
 Ashen::FWebs Webs;
 Ashen::FFire Fire[Ashen::MapCount];
 Ashen::FLook Look;
 Ashen::FSky Sky;
 Ashen::FBlood Blood;
 // Visible spells (SF01); RB_SPELLS=0 disables them.
 Ashen::FSpells Spells;
 Ashen::FBursts Bursts;
 Ashen::FPsoWarmup Pso;
 // Maps never loaded before are prepared under a progress bar (RB_AUTO_WARM=0).
 Ashen::FWarm Warm;
 bool WarmPaused=false;
 double SmokeLast=0.;
 // Live skeleton (Docs/ANIMACJA.md): only with RB_ANIM=1 in manual L00.
 FAshenRig Rig;
 Ashen::FBodies Bodies; // blood and fire on bodies, whoever caused it
 bool AnimRequested=false,RigOn=false;
 double RigLast=0.;
 // Main and pause menu (RB_MENU=1); inert otherwise.
 FAshenMenu Menu;
 bool MenuScene=false,RestoreScene=false;
 uint32 MapId=0,Generation=0;
 FMover ArenaMotion,ExitMotion;
 AStaticMeshActor* ExitGrid=nullptr;
 bool ExitGridVisible=false,ExitGridFullyOpen=false;
 uint64 MapShotAt=0;
 bool Waiting=false;
 TSet<FString> CapturedStates;
 TWeakObjectPtr<APlayerController> PlayerController;
 struct FPose {
  TStrongObjectPtr<UStaticMesh> Mesh;
  // Exported hands are already in camera space (firstperson.camera_space),
  // for block as for every other pose, so no per-pose offset remains.  The
  // old ArmsBlock rotation compensated the exporter ignoring the camera
  // bone's rotation.
  FTransform HandTransform{FTransform::Identity};
  float GuardYaw=-90.f;
  explicit FPose(UStaticMesh* M):Mesh(M){
   const FString Name=M->GetName();
   // Guard faces local +X, hit and fall face +Y. Keep the same arena
   // heading (-Y) across clips until the bridge supplies a body rotation.
   if(Name.StartsWith(TEXT("BodyHit"))||Name.StartsWith(TEXT("BodyFall")))
    GuardYaw=-180.f;
  }
 };
 TArray<FPose> Poses;
 AStaticMeshActor *Hands=nullptr,*Guard=nullptr;
 TArray<AStaticMeshActor*> NpcActors;
 TArray<int32> NpcIds,NpcSerials;
 int32 LastNpcCount=-1;
 void ResetExitGrid(){
  if(ExitGridVisible&&Verify)Note(TEXT("L00ExitGrid hidden"));
  ExitMotion.Clear();if(ExitGrid)ExitGrid->SetActorHiddenInGame(true);
  ExitGridVisible=false;ExitGridFullyOpen=false;
 }
 void ApplyExitGrid(const ExitSample& S){
  if(!ExitGrid)return;
  if(!S.Present){
   if(ExitGridVisible&&Verify)Note(TEXT("L00ExitGrid hidden"));
   ExitMotion.Clear();ExitGrid->SetActorHiddenInGame(true);ExitGridVisible=false;ExitGridFullyOpen=false;return;
  }
  ExitMotion.Set(ExitGrid,FTransform(FRotator(0,180,0),Game(1371.f,1513.f,-414.f+float(S.Lift)/10.f),ExitGrid->GetActorScale3D()));
  ExitGrid->SetActorHiddenInGame(false);
  if(!ExitGridVisible&&Verify)Note(TEXT("L00ExitGrid visible"));
  ExitGridVisible=true;
  if(S.Lift==1840){
   if(!ExitGridFullyOpen&&Verify)Note(TEXT("L00ExitGrid fully-open lift=1840"));
   ExitGridFullyOpen=true;
  }else ExitGridFullyOpen=false;
 }
 ACameraActor *Cam=nullptr;
 FSocket *Socket=nullptr;
 TSharedPtr<FInternetAddr> InputAddr;
 TUniquePtr<IFileHandle> ReportHandle;
 uint64 NextEndCheck=0;
 bool TimedOutReset=false;
 uint32 LastSmokeMap=MAX_uint32;
 TArray<NpcRecord> RecvNpcs;
 TArray<FEntityState> RecvEntities;
 TArray<uint8> RecvSmoke;
 TArray<Ashen::FBurstEvent> RecvBursts;
 TArray<Packet> Input;
 TChunkedArray<Mark,65536> Times;
 Mark Pending{};
 struct FFrameParts {
  uint64 Mod=0,Rig=0,Pso=0,Drain=0,Idle=0;
  uint32 Packets=0;
 };
 FFrameParts FrameWork;
 struct FGameFrame {
  uint64 Frame,Begin,End,Relay,View,MarkAt;
  uint32 Q,Generation,Scene,State;
  FFrameParts Work;
 };
 struct FSampleStamp {uint64 Relay,View;uint32 Q,Generation;};
 FSampleStamp SampleRT{}; // persists across draws until another Apply or a scene change
 struct FBackBuffer {uint64 Frame,At;FSampleStamp Sample;};
 static constexpr int32 FrameLimit=262144;
 TArray<FGameFrame> GameFrames;
 TArray<FBackBuffer> BackBuffers;
 bool TrackFrames=false,FrameDetail=false;
 uint32 LostGameFrames=0,LostBackBuffers=0;
 uint64 FrameBegin=0,FrameMarkAt=0,LastRelayAt=0,LastViewAt=0;
 FDelegateHandle FrameEnd;
 const SWindow* GameWindowRT=nullptr; // read and written on the render thread
 TSharedPtr<SBorder> StatusPanel;
 TSharedPtr<STextBlock> StatusHeading,StatusDetails;
 TSharedPtr<SOverlay> PlayNoteRoot;
 TSharedPtr<SBorder> PlayNotePanel;
 TSharedPtr<STextBlock> PlayNoteText;
 TSharedPtr<SOverlay> Crosshair;
 TSharedPtr<SBorder> CrosshairDot;
 uint32 LastHeld=0;
 static constexpr uint32 HeldLeftMouseBit=512u; // IN01 bit 9, left mouse button
 uint64 HitFlashUntil=0;
 FDelegateHandle Begin,Present;
 uint64 Start=0,Last=0,Next=0,NextStatusRead=0,NextHintRead=0;
 uint32 LastAppliedQ=0;
 bool PrevF7Down=false,PrevF2Down=false,CrosshairOn=true,WindowFocused=false;
 int32 NextMarkN=1;
 uint64 MarkShowUntil=0,HintShowUntil=0;
 FString MarkText,HintText,LastHintKey,LastHandsPose;
 // The single smoothed camera-local hand transform (see Apply).
 FTransform HandLocal;
 bool HandLocalSet=false;
 uint32 HandLocalGeneration=MAX_uint32;
 double HandLocalTime=0.;
 float LastHandKnockback=0.f;
 int32 Idx=0,Got=0,Applied=0;
 bool Done=false;
 FString SourceState,LastFileState;
 void SetStatus(const FString& State){
  if(!StatusPanel.IsValid()||!StatusHeading.IsValid()||!StatusDetails.IsValid())return;
  if(State.IsEmpty()){
   StatusPanel->SetVisibility(EVisibility::Collapsed);return;
  }
  StatusPanel->SetVisibility(EVisibility::HitTestInvisible);
  const bool Pause=State==TEXT("paused");
  const bool Unsupported=State==TEXT("unsupported");
  const bool NoSignal=State==TEXT("no-signal");
  const bool Film=State==TEXT("film");
  const bool Loading=State==TEXT("loading")||State.IsEmpty();
  if(!Pause&&!Unsupported&&!NoSignal&&!Film&&!Loading){StatusPanel->SetVisibility(EVisibility::Collapsed);return;}
  StatusPanel->SetBorderBackgroundColor(Loading?FLinearColor(0.008f,0.01f,0.015f,1.f)
   :Pause?FLinearColor(0.012f,0.015f,0.02f,0.68f):FLinearColor(0.008f,0.01f,0.015f,0.96f));
  if(Pause){
   StatusHeading->SetText(FText::FromString(TEXT("Pauza")));
   StatusDetails->SetText(FText::FromString(ManualActive()
    ?TEXT("P  Wznów    F2  Celownik    F7  Znacznik    F9  Restart L00    Esc  Wyjdź")
    :TEXT("P  Wznów    F9  Wczytaj zapis    Esc  Wyjdź")));
  }else if(Unsupported){
   StatusHeading->SetText(FText::FromString(UnsupportedMap.IsEmpty()?FString(TEXT("Koniec obsługiwanego odcinka")):
    FString::Printf(TEXT("Mapa %s nie jest jeszcze gotowa"),*UnsupportedMap)));
   StatusDetails->SetText(FText::FromString(Menu.IsEnabled()?TEXT("Wcześniejsze zapisy są bezpieczne    F9  Wczytaj zapis    Esc  Menu"):TEXT("Wcześniejsze zapisy są bezpieczne    F9  Wczytaj zapis    Esc  Wyjdź")));
  }else if(NoSignal){
   StatusHeading->SetText(FText::FromString(TEXT("Brak sygnału z gry")));
   StatusDetails->SetText(FText::FromString(Menu.IsEnabled()?TEXT("F9  Wczytaj zapis    Esc  Menu"):TEXT("F9  Wczytaj zapis    Esc  Wyjdź")));
  }else if(Film){
   // The movie plays in the source game only; UE5 never reads or copies it.
   StatusHeading->SetText(FText::FromString(TEXT("Trwa film w grze źródłowej")));
   StatusDetails->SetText(FText::FromString(Menu.IsEnabled()?TEXT("Przejście nastąpi automatycznie    Esc  Menu"):TEXT("Przejście nastąpi automatycznie    Esc  Wyjdź")));
  }else{
   // The same curtain covers F9 and the change to L01_A, which takes longer.
   StatusHeading->SetText(FText::FromString(TEXT("Wczytywanie…")));
   StatusDetails->SetText(FText::FromString(TEXT("Zmiana mapy może potrwać    Esc  Zamyka całą grę")));
  }
 }
 void CreateStatusOverlay(){
  if(!Play||!GEngine||!GEngine->GameViewport)return;
  StatusHeading=SNew(STextBlock).Text(FText::FromString(TEXT("Wczytywanie zapisu…")))
   .Font(FCoreStyle::GetDefaultFontStyle("Bold",30)).ColorAndOpacity(FLinearColor(0.91f,0.9f,0.86f));
  StatusDetails=SNew(STextBlock).Text(FText::GetEmpty())
   .Font(FCoreStyle::GetDefaultFontStyle("Regular",14)).ColorAndOpacity(FLinearColor(0.69f,0.7f,0.71f));
  StatusPanel=SNew(SBorder).BorderImage(FCoreStyle::Get().GetBrush("WhiteBrush"))
   .BorderBackgroundColor(FLinearColor(0.008f,0.01f,0.015f,1.f)).Padding(32)
   [SNew(SOverlay)
    +SOverlay::Slot().HAlign(HAlign_Center).VAlign(VAlign_Center)
    [SNew(SVerticalBox)
     +SVerticalBox::Slot().AutoHeight().HAlign(HAlign_Center).Padding(0,0,0,9)[StatusHeading.ToSharedRef()]
     +SVerticalBox::Slot().AutoHeight().HAlign(HAlign_Center)[StatusDetails.ToSharedRef()]]
    +SOverlay::Slot().HAlign(HAlign_Left).VAlign(VAlign_Bottom).Padding(0,0,0,3)
    [SNew(STextBlock).Text(FText::FromString(TEXT("THE SECOND COMING  /  0.4.0-beta.1")))
     .Font(FCoreStyle::GetDefaultFontStyle("Regular",10)).ColorAndOpacity(FLinearColor(0.53f,0.55f,0.57f))]];
  StatusPanel->SetVisibility(EVisibility::HitTestInvisible);
  GEngine->GameViewport->AddViewportWidgetContent(StatusPanel.ToSharedRef(),100);
 }
 bool ManualActive() const{return Play&&Campaign&&!Verify&&ManualL00;}
 void CreatePlayNotesOverlay(){
  if(!ManualActive()||!GEngine||!GEngine->GameViewport||PlayNoteRoot.IsValid())return;
  PlayNoteText=SNew(STextBlock).Text(FText::GetEmpty())
   .Font(FCoreStyle::GetDefaultFontStyle("Regular",14)).ColorAndOpacity(FLinearColor(0.91f,0.9f,0.86f));
  PlayNotePanel=SNew(SBorder).BorderImage(FCoreStyle::Get().GetBrush("WhiteBrush"))
   .BorderBackgroundColor(FLinearColor(0.008f,0.01f,0.015f,0.72f)).Padding(FMargin(12,7))
   [PlayNoteText.ToSharedRef()];
  PlayNotePanel->SetVisibility(EVisibility::Collapsed);
  CrosshairDot=SNew(SBorder).BorderImage(FCoreStyle::Get().GetBrush("WhiteBrush"))
   .BorderBackgroundColor(FLinearColor(0.92f,0.92f,0.88f,0.95f)).Padding(0)[SNew(SBox)];
  Crosshair=SNew(SOverlay)
   +SOverlay::Slot().HAlign(HAlign_Center).VAlign(VAlign_Center)
   [SNew(SBox).WidthOverride(9).HeightOverride(9)
    [SNew(SBorder).BorderImage(FCoreStyle::Get().GetBrush("WhiteBrush"))
     .BorderBackgroundColor(FLinearColor(0.f,0.f,0.f,0.85f)).Padding(0)[SNew(SBox)]]]
   +SOverlay::Slot().HAlign(HAlign_Center).VAlign(VAlign_Center)
   [SNew(SBox).WidthOverride(5).HeightOverride(5)[CrosshairDot.ToSharedRef()]];
  Crosshair->SetVisibility(EVisibility::Collapsed);
  PlayNoteRoot=SNew(SOverlay)
   +SOverlay::Slot().HAlign(HAlign_Center).VAlign(VAlign_Center)[Crosshair.ToSharedRef()]
   +SOverlay::Slot().HAlign(HAlign_Center).VAlign(VAlign_Top).Padding(0,24,0,0)
   [PlayNotePanel.ToSharedRef()];
  PlayNoteRoot->SetVisibility(EVisibility::HitTestInvisible);
  GEngine->GameViewport->AddViewportWidgetContent(PlayNoteRoot.ToSharedRef(),101);
 }
 void ShowPlayNote(const FString& Text,uint64 Until){
  MarkText=Text;MarkShowUntil=Until;
 }
 FMarkWrite MarkWrite;
 void AcceptMark(uint64 T){
  const int32 N=NextMarkN;
  const FString Screenshot=FString::Printf(TEXT("mark-%03d.png"),N);
  const FString MapName=Ashen::MapName(MapId);
  const FString FightPose=Fight.CurrentHandsPose();
  const FString ClipPose=Combat.CurrentHandsPose();
  FString Json=FString::Printf(
   TEXT("{\"n\":%d,\"t_ns\":%llu,\"q\":%u,\"generation\":%u,\"map\":\"%s\",\"screenshot\":\"%s\",\"target\":%s,\"hands\":\"%s\",\"last_hit\":%s"),
   N,(unsigned long long)T,LastAppliedQ,Generation,*MapName,*Screenshot,*Combat.TargetText(),
   *(!FightPose.IsEmpty()?FightPose:!ClipPose.IsEmpty()?ClipPose:LastHandsPose),*Fight.LastHitText());
  if(!MarkWrite.Request(Out/Screenshot,MoveTemp(Json),T,LastAppliedQ)){
   ShowPlayNote(TEXT("Nie zapisano znacznika"),T+2000000000ULL);return;
  }
  NextMarkN++;
  ShowPlayNote(FString::Printf(TEXT("Znacznik #%d"),N),T+1800000000ULL);
 }
 // Crosshair and hints work on every supported map; fight logic stays L00 only.
 bool NoteContextOk(uint64 T) const{
  return ManualActive()&&!SceneFx.Active()&&!Menu.IsOpen()&&!Inventory.PanelOpen()&&Generation&&!Waiting&&Last&&T<=Last+4000000000ULL&&
   SourceState!=TEXT("paused")&&SourceState!=TEXT("loading")&&
   SourceState!=TEXT("unsupported")&&SourceState!=TEXT("film");
 }
 bool HintContextOk(uint64 T) const{return MapId==0&&NoteContextOk(T);}
 void PollHint(uint64 T){
  if(!ManualActive())return;
  if(T<NextHintRead)return;
  NextHintRead=T+200000000ULL;
  if(!NoteContextOk(T)){HintText.Empty();HintShowUntil=0;return;}
  FString Raw;
  if(!FFileHelper::LoadFileToString(Raw,*(Out/TEXT("l00-hint.txt")))){HintText.Empty();HintShowUntil=0;return;}
  Raw.TrimStartAndEndInline();
  int32 First=INDEX_NONE,Second=INDEX_NONE;
  if(!Raw.FindChar(TEXT('|'),First))return;
  FString Rest=Raw.Mid(First+1);
  if(!Rest.FindChar(TEXT('|'),Second)){HintText.Empty();HintShowUntil=0;return;}
  const FString TsText=Raw.Left(First);
  const FString GenText=Rest.Left(Second);
  FString Message=Rest.Mid(Second+1);
  Message.TrimStartAndEndInline();
  auto Digits=[](const FString& S){
   if(S.IsEmpty())return false;
   for(TCHAR C:S)if(!FChar::IsDigit(C))return false;
   return true;
  };
  if(!Digits(TsText)||!Digits(GenText)||Message.IsEmpty()||Message.Len()>180||
     Message.Contains(TEXT("|"))||Message.Contains(TEXT("\n"))||Message.Contains(TEXT("\r"))){
   HintText.Empty();HintShowUntil=0;return;
  }
  const uint64 Ts=FCString::Strtoui64(*TsText,nullptr,10);
  const uint32 Gen=uint32(FCString::Strtoui64(*GenText,nullptr,10));
  constexpr uint64 HintLifetime=5000000000ULL;
  if(Gen!=Generation||Ts>T+250000000ULL||T< Ts||T-Ts>HintLifetime){
   HintText.Empty();HintShowUntil=0;return;
  }
  const FString Key=FString::Printf(TEXT("%llu|%u|%s"),(unsigned long long)Ts,Gen,*Message);
  if(Key!=LastHintKey){
   LastHintKey=Key;HintText=Message;HintShowUntil=Ts+HintLifetime;
  }else if(HintText.IsEmpty()){
   // The same hint is not shown again after pause, loading or signal loss.
   HintShowUntil=0;return;
  }
 }
 void UpdatePlayNotes(uint64 T){
  if(!ManualActive())return;
  PollHint(T);
  if(Crosshair.IsValid())
   Crosshair->SetVisibility(CrosshairOn&&WindowFocused&&NoteContextOk(T)
    ?EVisibility::HitTestInvisible:EVisibility::Collapsed);
  if(CrosshairDot.IsValid())
   CrosshairDot->SetBorderBackgroundColor(T<HitFlashUntil
    ?FLinearColor(0.62f,0.06f,0.05f,0.98f):FLinearColor(0.92f,0.92f,0.88f,0.95f));
  if(!PlayNotePanel.IsValid()||!PlayNoteText.IsValid())return;
  FString Visible;
  if(T<MarkShowUntil)Visible=MarkText;
  else if(T<HintShowUntil&&NoteContextOk(T))Visible=HintText;
  if(Visible.IsEmpty()){PlayNotePanel->SetVisibility(EVisibility::Collapsed);return;}
  PlayNoteText->SetText(FText::FromString(Visible));
  PlayNotePanel->SetVisibility(EVisibility::HitTestInvisible);
 }
 // The game went to another map or save: hide everything until its first sample.
 void LeaveScene(){
  if(!Generation||Waiting)return;
  ClearRenderSample();
  Scenes[MapId].Show(false);ResetExitGrid();Entrance.Reset();Gate.Reset(Verify,[this](const FString& S){Note(S);});Planks.Reset(Verify,[this](const FString& S){Note(S);});Tunnel.Reset(Verify,[this](const FString& S){Note(S);});Chest.Reset(Verify,[this](const FString& S){Note(S);});Coffin.Reset(Verify,[this](const FString& S){Note(S);});Undead.Reset(Verify,[this](const FString& S){Note(S);});Combat.Reset();Hud.Reset();Fight.Reset();Entities.Reset();Impacts.Reset();LastHandKnockback=0.f;Chain.Reset(MapId,Generation);for(auto& C:ChapterChain)C.Reset(MapId,Generation);Smoke.Reset();for(auto& M:ChapterSmoke)M.Reset();Blood.Reset();BloodAt.Reset();BloodDeathAt.Reset();for(auto& F:Fire)F.Reset();Hands->SetActorHiddenInGame(true);ClearNpcBindings();
  Waiting=true;ResetEye();LastViewAt=LastRelayAt=0;
 }
 // Source stands on a map UE cannot draw. The message has the picture, the
 // player's keys do not reach the game, F9 and the menu do.
 bool OffMap() const{return MissingMap>=0||SourceState==TEXT("unsupported");}
 void MapMissing(uint32 Map){
  if(MissingMap==int32(Map))return;
  MissingMap=int32(Map);UnsupportedMap=Ashen::MapName(Map);
  Note(FString::Printf(TEXT("MAP %s not ready"),*UnsupportedMap));
  LeaveScene();
  Menu.MapFailed(FString::Printf(TEXT("Mapa %s nie jest jeszcze gotowa."),*UnsupportedMap));
 }
 void ReadStatus(uint64 T){
  if(T>=NextStatusRead){
   NextStatusRead=T+100000000ULL;
   FString State;
   if(FFileHelper::LoadFileToString(State,*(Out/TEXT("source-state")))){
    State.TrimStartAndEndInline();
    // A loading marker can outlive the first datagram of the new spawn.
    if(Campaign&&Generation&&!Waiting&&State!=LastFileState&&
       (State==TEXT("loading")||State==TEXT("unsupported"))){
     LeaveScene();
    }
    if(State!=LastFileState){
     if(State==TEXT("loading"))MissingMap=-1;
     if(State==TEXT("unsupported")){
      UnsupportedMap.Empty();
      FFileHelper::LoadFileToString(UnsupportedMap,*(Out/TEXT("source-map")),FFileHelper::EHashOptions::None,FILEREAD_Silent);
      UnsupportedMap=UnsupportedMap.TrimStartAndEnd().Left(32);
     }
    }
    LastFileState=State;SourceState=State;
   }
  }
 }
 void UpdateStatus(uint64 T){
  if(!Play)return;
  if(!Campaign)ReadStatus(T);
  if(Menu.IsOpen()||Inventory.PanelOpen()){SetStatus(FString());return;}
  const uint64 Reference=Last?Last:Start;
  const bool FreshSignal=Last&&T<=Reference+4000000000ULL;
  FString Visible;
  if(SourceState==TEXT("paused")||SourceState==TEXT("unsupported")||SourceState==TEXT("film"))Visible=SourceState;
  else if(MissingMap>=0)Visible=TEXT("unsupported");
  else if(Waiting||!Last)Visible=TEXT("loading");
  // A stale "loading" state file must not cover fresh gameplay: only a
  // generation still waiting for its first accepted sample keeps the
  // opaque loading screen, and cutscenes keep their own state above.
  else if(SourceState==TEXT("loading")&&!FreshSignal)Visible=TEXT("loading");
  else if(!FreshSignal)Visible=TEXT("no-signal");
  if(Campaign&&Visible==TEXT("no-signal")){Chain.SetSignal(false);for(auto& C:ChapterChain)C.SetSignal(false);}
  SetStatus(Visible);
  if(Verify&&!FScreenshotRequest::IsScreenshotRequested()){
   const FString Key=Visible.IsEmpty()?TEXT("playing"):Visible;
   if(!CapturedStates.Contains(Key)&&T>Start+500000000ULL){
    FScreenshotRequest::RequestScreenshot(Out/(Key+TEXT(".png")),true,false);
    CapturedStates.Add(Key);
   }
  }
 }
 // One spray per blow, whether the console event or the animation reports it first.
 TMap<int32,double> BloodAt,BloodDeathAt;
 void SpillBlood(int32 Id,const FVector& At,bool Death){
  if(!Cam||Bodies.Covered(Id))return;
  const double T=FPlatformTime::Seconds();
  // A killing blow reported right after its hit still gets the death burst, once.
  double& Before=(Death?BloodDeathAt:BloodAt).FindOrAdd(Id,-10.);
  if(T-Before<(Death?3.:.3))return;
  Before=T;
  Blood.Hit(At,(At-Cam->GetActorLocation()).GetSafeNormal(),Death?1.5f:1.f);
 }
 // Measurement only: time from a sent mouse delta to the first matching angle
 // seen from Source. The predictor in AshenLook.h stays unused: Source does not
 // yet report which deltas it consumed. RB_LOOK=0 switches this off.
 AshenLook::OnsetProbe LookProbe;
 uint64 LookSampleAt=0;
 const bool LookEnabled=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_LOOK_PROBE"))!=TEXT("0");
 void SendPlayInput(){
  APlayerController* PC=PlayerController.Get();
  if(!PC||!Socket)return;
  if(PC->IsInputKeyDown(EKeys::F10)||(!Menu.IsEnabled()&&!Inventory.OwnsEscape()&&PC->IsInputKeyDown(EKeys::Escape))){
   Finish(TEXT("USER_EXIT"));return;
  }
  const uint64 CheckNow=Now();
  if(CheckNow>=NextEndCheck){
   NextEndCheck=CheckNow+100000000ULL;
   if(FPaths::FileExists(Out/TEXT("source-ended"))){Finish(TEXT("SOURCE_ENDED"));return;}
  }
  bool Focused=false;
  if(FSlateApplication::IsInitialized()&&GEngine&&GEngine->GameViewport){
   const TSharedPtr<SWindow> GameWindow=GEngine->GameViewport->GetWindow();
   const TSharedPtr<SWindow> ActiveWindow=FSlateApplication::Get().GetActiveTopLevelWindow();
   Focused=GameWindow.IsValid()&&ActiveWindow==GameWindow&&FSlateApplication::Get().IsActive();
  }
  WindowFocused=Focused;
  if(!Inventory.Poll(PC,Menu.IsOpen()))Menu.GameInput(PC,Focused);
  const bool F7Down=PC->IsInputKeyDown(EKeys::F7);
  if(ManualActive()&&Focused&&!Menu.IsOpen()&&F7Down&&!PrevF7Down){
   FrameMarkAt=Now();
  }
  PrevF7Down=F7Down;
  const bool F2Down=PC->IsInputKeyDown(EKeys::F2);
  if(ManualActive()&&Focused&&F2Down&&!PrevF2Down)CrosshairOn=!CrosshairOn;
  PrevF2Down=F2Down;
  uint32 Held=0;int32 DX=0,DY=0;
  if(Focused){
   static const FKey Keys[]={EKeys::W,EKeys::A,EKeys::S,EKeys::D,EKeys::SpaceBar,EKeys::LeftShift,EKeys::LeftControl,EKeys::E,EKeys::F,EKeys::LeftMouseButton,EKeys::RightMouseButton,EKeys::P,EKeys::F9,EKeys::Q,EKeys::X,EKeys::R,EKeys::Up,EKeys::Down,EKeys::Left,EKeys::Right,EKeys::Tab,EKeys::One,EKeys::Two,EKeys::Three,EKeys::Four,EKeys::Five,EKeys::Six,EKeys::Seven,EKeys::Eight,EKeys::Nine,EKeys::F6};
   static_assert(UE_ARRAY_COUNT(Keys)<=32,"IN01 held state must fit uint32");
   for(uint32 I=0;I<UE_ARRAY_COUNT(Keys);I++)if(PC->IsInputKeyDown(Keys[I]))Held|=1u<<I;
   // A tap shorter than one slow frame is up again by now; E must not get lost.
   if(PC->WasInputKeyJustPressed(EKeys::E))Held|=1u<<7;
   if(!Verify)Held&=~(1u<<30);
   // SceneViewport inverts Y. Leave sensitivity to the Source client.
   if(PC->PlayerInput){
    DX=FMath::RoundToInt(PC->PlayerInput->GetRawKeyValue(EKeys::MouseX));
    DY=-FMath::RoundToInt(PC->PlayerInput->GetRawKeyValue(EKeys::MouseY));
   }
  }
  Menu.FilterInput(Held,DX,DY);
  const bool Off=OffMap();
  if(Off){Held&=1u<<12;DX=DY=0;} // F9
  Inventory.Input(PC,Socket,Focused&&!Menu.IsOpen()&&!Off,Held,DX,DY);
  // IN01 is four literal bytes followed by little-endian uint32/int32/int32.
  uint8 Bytes[16]={'I','N','0','1'};
  auto Put32=[&Bytes](int32 Offset,uint32 Value){
   Bytes[Offset+0]=uint8(Value);Bytes[Offset+1]=uint8(Value>>8);Bytes[Offset+2]=uint8(Value>>16);Bytes[Offset+3]=uint8(Value>>24);
  };
  LastHeld=Held;
  if(ManualActive()&&Focused&&!Inventory.PanelOpen()&&SourceState!=TEXT("paused")&&SourceState!=TEXT("film"))
   Fight.Input((Held&HeldLeftMouseBit)!=0);
  Put32(4,Held);Put32(8,uint32(DX));Put32(12,uint32(DY));
  const uint64 SentAt=Now();
  if(!InputAddr.IsValid())InputAddr=FIPv4Endpoint(FIPv4Address::InternalLoopback,28020).ToInternetAddr();
  int32 Sent=0;Socket->SendTo(Bytes,sizeof(Bytes),Sent,*InputAddr);
  if(Focused&&Sent==int32(sizeof(Bytes)))Move.Mouse(DX,DY);
  if(LookEnabled&&LookSampleAt&&Focused&&Sent==int32(sizeof(Bytes)))LookProbe.Push(SentAt,DX,DY);
 }
 void Note(const FString& S){
  UE_LOG(LogTemp,Display,TEXT("Reborn %s"),*S);
  const FString Line=S+TEXT("\n");
  if(!ReportHandle.IsValid()&&!Out.IsEmpty()){
   ReportHandle.Reset(FPlatformFileManager::Get().GetPlatformFile().OpenWrite(*(Out/TEXT("report")),true,true));
  }
  if(ReportHandle.IsValid()){
   const FTCHARToUTF8 Utf8(*Line);
   ReportHandle->Write(reinterpret_cast<const uint8*>(Utf8.Get()),Utf8.Length());
   if(S.StartsWith(TEXT("READY"))||Done)ReportHandle->Flush();
  }else{
   FFileHelper::SaveStringToFile(Line,*(Out/TEXT("report")),FFileHelper::EEncodingOptions::ForceUTF8WithoutBOM,&IFileManager::Get(),FILEWRITE_Append);
  }
 }
 // Format only at shutdown. Bound both the UTF-16 scratch space and the UTF-8 conversion.
 template<class TRows,class TAppend>
 void WriteCsv(const TCHAR* Name,const TCHAR* Header,const TRows& Rows,TAppend Append){
  TUniquePtr<FArchive> File(IFileManager::Get().CreateFileWriter(*(Out/Name)));
  if(File){
   constexpr int32 Chunk=64*1024;
   FString Buffer(Header);Buffer.Reserve(Chunk+512);
   const auto Write=[&](){
    FTCHARToUTF8 Bytes(*Buffer,Buffer.Len());
    File->Serialize((void*)Bytes.Get(),Bytes.Length());
    Buffer.Reset();
   };
   for(const auto& Row:Rows){
    Append(Buffer,Row);
    if(Buffer.Len()>=Chunk)Write();
    if(File->IsError())break;
   }
   if(!Buffer.IsEmpty()&&!File->IsError())Write();
   if(File->Close()&&!File->IsError())return;
  }
  Note(FString(TEXT("FRAME timing write failed: "))+Name);
 }
 void Finish(const FString& Why){
  if(Done)return;
  EndGameFrame();
  Move.Close([this](const FString& S){Note(S);});
  Done=true;Pso.SaveOnExit(PlayerController.Get());
  StopFrameCapture();
  SaveFrameTimes();
  WriteCsv(TEXT("timing.csv"),TEXT("q,relay_ns,apply_ns,backbuffer_ns\n"),Times,[](FString& Csv,const Mark& M){
   Csv.Appendf(TEXT("%u,%llu,%llu,%llu\n"),M.Q,M.T,M.Apply,M.Ready);
  });
  Note(FString::Printf(TEXT("%s received=%d applied=%d backbuffers=%d"),*Why,Got,Applied,Times.Num()));
  if(ReportHandle.IsValid()){ReportHandle->Flush();ReportHandle.Reset();}
  FPlatformMisc::RequestExit(false);
 }
 void StopFrameCapture(){
  FCoreDelegates::OnEndFrame.Remove(FrameEnd);FrameEnd.Reset();
  if(Present.IsValid()){
   FlushRenderingCommands();
   if(FSlateApplication::IsInitialized()&&FSlateApplication::Get().GetRenderer())
    FSlateApplication::Get().GetRenderer()->OnBackBufferReadyToPresent().Remove(Present);
   Present.Reset();
  }
  MarkWrite.Close();
 }
 void EndGameFrame(){
  if(!FrameBegin||Done)return;
  if(GameFrames.Num()==FrameLimit){++LostGameFrames;return;}
  // Kept numeric to avoid formatting or comparing strings on the render thread.
  const uint32 State=(Menu.IsOpen()?1u:0u)|(SourceState==TEXT("paused")?2u:0u)|
   (SourceState==TEXT("film")?4u:0u)|(Waiting?8u:0u)|(Slow.Active?16u:0u)|(MenuScene?32u:0u);
  const uint64 End=Now();
  if(FrameDetail){
   // Finish can cut short the last Tick, before the engine updates its idle time.
   if(!FrameWork.Mod)FrameWork.Mod=End-FrameBegin;
   else FrameWork.Idle=FMath::Min(End-FrameBegin-FrameWork.Mod,uint64(FMath::Max(0.,FApp::GetIdleTime())*1e9));
  }
  GameFrames.Add({GFrameCounter,FrameBegin,End,LastRelayAt,LastViewAt,FrameMarkAt,
                  LastAppliedQ,Generation,SceneFx.ActiveFlags(),State,FrameWork});
  FrameBegin=0;
 }
 // Dominant measured interval, not a claim about the cause of an engine wait.
 static uint32 SpikeReason(const FFrameParts& W,uint64 Elapsed){
  if(Elapsed<=16700000)return 0;
  const uint64 Intervals[]={W.Mod-W.Rig-W.Pso-W.Drain,W.Rig,W.Idle,Elapsed-W.Mod-W.Idle,W.Pso,W.Drain};
  int32 Biggest=0;
  for(int32 I=1;I<int32(UE_ARRAY_COUNT(Intervals));++I)if(Intervals[I]>Intervals[Biggest])Biggest=I;
  return Biggest+1;
 }
 void SaveFrameTimes(){
  if(!TrackFrames)return;
  TrackFrames=false;
  FString Header=TEXT("frame,gt_begin_ns,gt_end_ns,q,generation,relay_ns,view_ns,relay_age_ns,scene_flags,state_flags,mark_request_ns");
  if(FrameDetail)Header+=TEXT(",tick_ns,rig_ns,pso_ns,drain_ns,idle_ns,gt_rest_ns,packets,spike_reason");
  Header+=TEXT("\n");
  WriteCsv(TEXT("frame-gt.csv"),*Header,GameFrames,[this](FString& Csv,const FGameFrame& F){
   Csv.Appendf(TEXT("%llu,%llu,%llu,%u,%u,%llu,%llu,%llu,%u,%u,%llu"),
    F.Frame,F.Begin,F.End,F.Q,F.Generation,F.Relay,F.View,F.Relay&&F.Relay<=F.End?F.End-F.Relay:0,F.Scene,F.State,F.MarkAt);
   if(FrameDetail){
    const FFrameParts& W=F.Work;
    const uint64 Elapsed=F.End-F.Begin;
    Csv.Appendf(TEXT(",%llu,%llu,%llu,%llu,%llu,%llu,%u,%u"),W.Mod,W.Rig,W.Pso,W.Drain,W.Idle,
                Elapsed-W.Mod-W.Idle,W.Packets,SpikeReason(W,Elapsed));
   }
   Csv+=TEXT("\n");
  });
  WriteCsv(TEXT("frame-bb.csv"),FrameDetail?TEXT("frame,backbuffer_ns,q,relay_age_ns,view_age_ns,generation\n"):
   TEXT("frame,backbuffer_ns,q,relay_age_ns,view_age_ns\n"),BackBuffers,[this](FString& Csv,const FBackBuffer& F){
    const FSampleStamp& S=F.Sample;
    Csv.Appendf(TEXT("%llu,%llu,%u,%llu,%llu"),F.Frame,F.At,S.Q,
     S.Relay&&S.Relay<=F.At?F.At-S.Relay:0,S.View&&S.View<=F.At?F.At-S.View:0);
    if(FrameDetail)Csv.Appendf(TEXT(",%u"),S.Generation);
    Csv+=TEXT("\n");
   });
  Note(FString::Printf(TEXT("FRAMES gt=%d bb=%d dropped_gt=%u dropped_bb=%u"),
   GameFrames.Num(),BackBuffers.Num(),LostGameFrames,LostBackBuffers));
  if(FrameDetail)Note(TEXT("FRAMES spike_reason (>16.7ms, largest interval): 1=mod_other 2=rig 3=idle 4=gt_rest 5=pso 6=drain"));
 }
 void ClearRenderSample(){
  if(!TrackFrames)return;
  ENQUEUE_RENDER_COMMAND(ClearAshenSample)([this](FRHICommandListImmediate&){SampleRT={};});
 }
 void Ready(SWindow& Window,ISlateViewportProvider&){
  if(GameWindowRT&&GameWindowRT!=&Window)return;
  const uint64 At=TrackFrames||Pending.Q?Now():0;
  if(TrackFrames){
   if(BackBuffers.Num()<FrameLimit)BackBuffers.Add({GFrameCounterRenderThread,At,SampleRT});
   else ++LostBackBuffers;
  }
  if(Pending.Q){Pending.Ready=At;if(Times.Num()<400000)Times.AddElement(Pending);Pending={};}
  MarkWrite.Poll();
 }
 bool ValidHeader(const Packet& B) const{
  if((B.Magic!=0x32305241&&B.Magic!=0x33305241) || B.Flags<0 || !Poses.IsValidIndex(B.Hands)|| !Poses.IsValidIndex(B.Guard))return false;
  for(float V:{B.X,B.Y,B.Z,B.P,B.A,B.R,B.G,B.H,B.I})if(!FMath::IsFinite(V)||FMath::Abs(V)>1000000.f)return false;
  return true;
 }
 bool Apply(Packet B,bool RenderHeaderGuard=true,uint64 ViewAt=0){
  if(!ValidHeader(B))return false;
  FVector P=Game(B.X,B.Y,B.Z);FRotator R(-B.P,-B.A,B.R);
  Cam->SetActorLocationAndRotation(P,R);
  const uint32 Flags=uint32(B.Flags);
  KeyThere=(Flags&(1u<<16))!=0;
  if(Campaign)Entrance.Apply(MapId,Generation,Flags,Entities,Verify,[this](const FString& S){Note(S);});
  if(Campaign){Chain.Apply(MapId,Generation,Flags);if(MapId)ChapterChain[MapId-1].Apply(MapId,Generation,0);}
  if(Campaign)Entities.ChainState(MapId,Generation,(Flags&(1u<<5))!=0,Game(549,-2351,-85));
  Hands->SetActorHiddenInGame((Flags&2u)!=0);
  if(RenderHeaderGuard)Guard->SetActorHiddenInGame((Flags&1u)==0);
  const auto& Moving=Scenes[MapId].Moving;
  // Manual play draws these two boards from EN01 (matched by place, not id).
  if(auto A=Moving.FindRef(98))A->SetActorHiddenInGame((Flags&4u)==0||Entities.IsLoaded());
  if(auto A=Moving.FindRef(99))A->SetActorHiddenInGame((Flags&8u)==0||Entities.IsLoaded());
  if(auto ArenaGate=Moving.FindRef(326)){
   // Bit 4 marks a valid sample, including lift zero (fully closed).
   const bool Visible=(Flags&16u)!=0;
   if(!Visible)ArenaMotion.Clear();
   ArenaGate->SetActorHiddenInGame(!Visible);
   if(Visible){
    const uint32 Lift=FMath::Min((Flags>>8)&0xffu,184u);
    FVector GateLoc=ArenaGate->GetActorLocation();
    GateLoc.Z=Game(0,0,float(Lift)-414.f).Z;
    ArenaMotion.Set(ArenaGate,FTransform(ArenaGate->GetActorQuat(),GateLoc,ArenaGate->GetActorScale3D()));
   }
  }
  const FPose& Arms=Poses[B.Hands];
  // One transform source for the hands: the per-pose HandTransform is
  // smoothed in camera-local space, so switching block, empty hands or
  // idle poses cannot jump, while camera rotation itself is never
  // lagged (the world transform is rebuilt from the current camera
  // every sample).  Attack poses snap, preserving Source timing.
  if(!HandLocalSet||Generation!=HandLocalGeneration){
   HandLocal=Arms.HandTransform;HandLocalSet=true;HandLocalGeneration=Generation;
   HandLocalTime=FPlatformTime::Seconds();
  }else if(Arms.Mesh->GetName().StartsWith(TEXT("ArmsStrike"))
           ||Arms.Mesh->GetName().StartsWith(TEXT("ArmsKick"))){
   HandLocal=Arms.HandTransform;
  }else{
   const double HandNow=FPlatformTime::Seconds();
   const float Dt=float(FMath::Clamp(HandNow-HandLocalTime,0.,.1));
   const float Alpha=1.f-FMath::Exp(-Dt/.045f);
   HandLocal.SetLocation(FMath::Lerp(HandLocal.GetLocation(),Arms.HandTransform.GetLocation(),Alpha));
   HandLocal.SetRotation(FQuat::Slerp(HandLocal.GetRotation(),Arms.HandTransform.GetRotation(),Alpha));
   HandLocal.SetScale3D(FMath::Lerp(HandLocal.GetScale3D(),Arms.HandTransform.GetScale3D(),Alpha));
   HandLocalTime=HandNow;
  }
  FTransform HandsTransform=HandLocal;
  const float KickBack=ManualActive()?Fight.HandKnockbackCm():0.f;
  if(KickBack>0.f)HandsTransform=HandsTransform*FTransform(FVector(-KickBack,0.f,0.f));
  Hands->SetActorTransform(HandsTransform*FTransform(R,P));
  LastHandKnockback=KickBack;
  LastHandsPose=Arms.Mesh->GetName();
  bool CombatHands=false,FightHands=false;
  if(ManualActive()){
   Fight.SetPlayer(FVector(B.X,B.Y,B.Z),B.A,B.P);
   CombatHands=Combat.ApplyHands(Hands,LastHandsPose,FVector(B.X,B.Y,B.Z),B.P,B.A,Generation,MapId);
   FightHands=Fight.ApplyHands(Hands,LastHandsPose,(LastHeld&HeldLeftMouseBit)!=0,Combat.IsImpaling(),(Flags&2u)==0,
    MapId==0&&SourceState!=TEXT("film"));
   // The empty hands use the same camera-space export as every other
   // pose, so their transform relative to the camera is the identity too.
   if(FightHands&&Fight.IsUnarmed()){
    HandLocal=FTransform::Identity;
    FTransform Empty=HandLocal;
    if(KickBack>0.f)Empty=Empty*FTransform(FVector(-KickBack,0.f,0.f));
    Hands->SetActorTransform(Empty*FTransform(R,P));
   }
  }
  if(!CombatHands&&!FightHands){
   Hands->GetStaticMeshComponent()->SetStaticMesh(Arms.Mesh.Get());
   if(ManualActive()&&!(RigOn&&Rig.IsHandsActive()))ViewAnimation.Apply(Hands,Generation,MapId);
  }
  // One visibility source: this module has the final word every sample,
  // after Combat and Fight have stated whether they own the hands (the
  // unarmed Fight state counts as visible even when the packet hid the
  // sword hands).
  Hands->SetActorHiddenInGame(!((Flags&2u)==0||FightHands));
  if(RenderHeaderGuard){
   const FPose& Body=Poses[B.Guard];
   Guard->GetStaticMeshComponent()->SetStaticMesh(Body.Mesh.Get());
   Guard->SetActorLocationAndRotation(Game(B.G,B.H,B.I),FRotator(0,Body.GuardYaw,0));
  }
  Applied++;LastAppliedQ=B.Q;
  LastRelayAt=B.T;LastViewAt=ViewAt;
  if(Got && (Mode==TEXT("live")||Mode==TEXT("test"))){
   Mark M{B.Q,B.T,Now(),0};
   const FSampleStamp Stamp{B.T,ViewAt,B.Q,Generation};
   ENQUEUE_RENDER_COMMAND(StampReborn)([this,M,Stamp](FRHICommandListImmediate&){Pending=M;SampleRT=Stamp;});
  }
  return true;
 }
 bool DecodeAR03(const uint8* Raw,int32 N,Packet& B,TArray<NpcRecord>& Records,GateSample& GateOut,PlankSample& PlanksOut,TunnelSample& TunnelOut,ChestSample& ChestOut,CoffinSample& CoffinOut,UndeadSample& UndeadOut,ExitSample& ExitOut,bool AllowGate=false,FFightEventData* FightOut=nullptr,TArray<FEntityState>* EntitiesOut=nullptr,TArray<uint8>* SmokeOut=nullptr,FHudState* HudOut=nullptr,TArray<Ashen::FBurstEvent>* BurstsOut=nullptr) const{
  if(N<68||Raw[0]!='A'||Raw[1]!='R'||Raw[2]!='0'||Raw[3]!='3')return false;
  FMemory::Memcpy(&B,Raw,64);B.Magic=0x33305241;
  if(!ValidHeader(B))return false;
  const uint32 Count=uint32(Raw[64])|(uint32(Raw[65])<<8)|(uint32(Raw[66])<<16)|(uint32(Raw[67])<<24);
  if(Count>8)return false;
  const int32 BaseSize=68+int32(Count)*24;
  if(N<BaseSize||(N!=BaseSize&&!AllowGate))return false;
  int32 Offset=BaseSize;
  auto IsMagic=[Raw,N,&Offset](const char* S){return N-Offset>=4&&FMemory::Memcmp(Raw+Offset,S,4)==0;};
  if(IsMagic("GT01")){
   if(N-Offset<8)return false;
   const uint8* Suffix=Raw+Offset;
   const uint16 Lift=uint16(Suffix[4])|(uint16(Suffix[5])<<8);
   const uint16 Pitch=uint16(Suffix[6])|(uint16(Suffix[7])<<8);
   if((Lift!=65535&&Lift>3200)||(Pitch!=65535&&Pitch>3600)||(Lift==65535&&Pitch==65535))return false;
   GateOut={true,Lift,Pitch};Offset+=8;
  }
  if(IsMagic("PL01")){
   if(N-Offset<32)return false;
   const uint8* Suffix=Raw+Offset;
   const uint32 Mask=uint32(Suffix[4])|(uint32(Suffix[5])<<8)|(uint32(Suffix[6])<<16)|(uint32(Suffix[7])<<24);
   if(Mask&~31u)return false;
   PlanksOut.Present=true;PlanksOut.Mask=Mask;
   for(int32 I=0;I<6;++I){FMemory::Memcpy(&PlanksOut.Beam[I],Suffix+8+I*4,4);if(!FMath::IsFinite(PlanksOut.Beam[I]))return false;}
   Offset+=32;
  }
  if(IsMagic("TN01")){
   if(N-Offset<80)return false;
   const uint8* Suffix=Raw+Offset;
   const uint32 Mask=uint32(Suffix[4])|(uint32(Suffix[5])<<8)|(uint32(Suffix[6])<<16)|(uint32(Suffix[7])<<24);
   if(Mask&~63u)return false;
   TunnelOut.Present=true;TunnelOut.Mask=Mask;
   for(int32 I=0;I<18;++I){FMemory::Memcpy(&TunnelOut.Props[I],Suffix+8+I*4,4);if(!FMath::IsFinite(TunnelOut.Props[I])||FMath::Abs(TunnelOut.Props[I])>1000000.f)return false;}
   Offset+=80;
  }
  if(IsMagic("CH01")){
   if(N-Offset<56)return false;
   const uint8* Suffix=Raw+Offset;
   const uint32 Mask=uint32(Suffix[4])|(uint32(Suffix[5])<<8)|(uint32(Suffix[6])<<16)|(uint32(Suffix[7])<<24);
   if(Mask&~3u||Mask==0)return false;
   ChestOut.Present=true;ChestOut.Mask=Mask;
   for(int32 I=0;I<12;++I){FMemory::Memcpy(&ChestOut.Props[I],Suffix+8+I*4,4);if(!FMath::IsFinite(ChestOut.Props[I])||FMath::Abs(ChestOut.Props[I])>1000000.f)return false;}
   Offset+=56;
  }
  if(IsMagic("CF01")){
   if(N-Offset<32)return false;
   const uint8* Suffix=Raw+Offset;
   const uint32 Mask=uint32(Suffix[4])|(uint32(Suffix[5])<<8)|(uint32(Suffix[6])<<16)|(uint32(Suffix[7])<<24);
   if(Mask&~3u)return false;
   CoffinOut.Present=true;CoffinOut.Mask=Mask;
   for(int32 I=0;I<6;++I){FMemory::Memcpy(&CoffinOut.Props[I],Suffix+8+I*4,4);if(!FMath::IsFinite(CoffinOut.Props[I])||FMath::Abs(CoffinOut.Props[I])>1000000.f)return false;}
   Offset+=32;
  }
  if(IsMagic("UN01")){
   if(N-Offset<28)return false;
   const uint8* Suffix=Raw+Offset;
   int32 Id=0,Serial=0;
   FMemory::Memcpy(&Id,Suffix+4,4);
   FMemory::Memcpy(&Serial,Suffix+8,4);
   if(Id<2||Id>4095||Serial<0)return false;
   float Pose[4];
   for(int32 I=0;I<4;++I){FMemory::Memcpy(&Pose[I],Suffix+12+I*4,4);if(!FMath::IsFinite(Pose[I])||FMath::Abs(Pose[I])>1000000.f)return false;}
   UndeadOut={true,Id,Serial,Pose[0],Pose[1],Pose[2],Pose[3]};
   Offset+=28;
  }else if(IsMagic("UN02")){
   // <4sii4fI>: magic, id, serial, x, y, z, yaw, phase (1 fall, 2 down, 3 impaled).
   if(N-Offset<32)return false;
   const uint8* Suffix=Raw+Offset;
   int32 Id=0,Serial=0;uint32 Phase=0;
   FMemory::Memcpy(&Id,Suffix+4,4);
   FMemory::Memcpy(&Serial,Suffix+8,4);
   FMemory::Memcpy(&Phase,Suffix+28,4);
   if(Id<2||Id>4095||Serial<0||Phase<1||Phase>3)return false;
   float Pose[4];
   for(int32 I=0;I<4;++I){FMemory::Memcpy(&Pose[I],Suffix+12+I*4,4);if(!FMath::IsFinite(Pose[I])||FMath::Abs(Pose[I])>1000000.f)return false;}
   UndeadOut={true,Id,Serial,Pose[0],Pose[1],Pose[2],Pose[3],int32(Phase)};
   Offset+=32;
  }
  if(IsMagic("EX01")){
   if(!AllowGate||N-Offset<6)return false;
   const uint16 Lift=uint16(Raw[Offset+4])|(uint16(Raw[Offset+5])<<8);
   if(Lift>1840)return false;
   ExitOut={true,Lift};Offset+=6;
  }
  // EX01 is often absent entirely, so FX01 is read independently after it.
  if(AllowGate&&IsMagic("FX01")){
   // <4sIIII6f>: counter, kind, victim, flags, hit xyz, feet xyz.
   if(N-Offset<44)return false;
   const uint8* Suffix=Raw+Offset;
   auto U32=[Suffix](int32 At){return uint32(Suffix[At])|(uint32(Suffix[At+1])<<8)|(uint32(Suffix[At+2])<<16)|(uint32(Suffix[At+3])<<24);};
   FFightEventData Event;
   Event.Present=true;
   Event.Counter=U32(4);Event.Kind=U32(8);Event.Victim=int32(U32(12));Event.Flags=U32(16);
   if(Event.Kind>3||(Event.Flags&~7u)||Event.Victim<0||(Event.Victim!=0&&(Event.Victim<2||Event.Victim>4095)))return false;
   for(int32 I=0;I<3;++I){
    FMemory::Memcpy(&Event.Hit[I],Suffix+20+I*4,4);
    FMemory::Memcpy(&Event.Feet[I],Suffix+32+I*4,4);
    if(!FMath::IsFinite(Event.Hit[I])||FMath::Abs(Event.Hit[I])>1000000.f
       ||!FMath::IsFinite(Event.Feet[I])||FMath::Abs(Event.Feet[I])>1000000.f)return false;
   }
   if(FightOut)*FightOut=Event;
   Offset+=44;
  }
  if(AllowGate&&IsMagic("EN01")){
   // <4sHH> then count records <HH6f>: slot, state, Source xyz and angles.
   if(N-Offset<8)return false;
   const int32 EntityCount=int32(uint32(Raw[Offset+4])|(uint32(Raw[Offset+5])<<8));
   Offset+=8;
   if(EntityCount>192||N-Offset<EntityCount*28)return false;
   for(int32 I=0;I<EntityCount;++I,Offset+=28){
    FEntityState E;
    FMemory::Memcpy(&E.Slot,Raw+Offset,2);
    FMemory::Memcpy(&E.State,Raw+Offset+2,2);
    FMemory::Memcpy(E.V,Raw+Offset+4,24);
    static const bool F7=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_UE_PROPS"))==TEXT("1");
    if(E.Slot>=FEntities::MaxSlots||(E.State>3&&!F7))return false;
    for(float V:E.V)if(!FMath::IsFinite(V)||FMath::Abs(V)>1000000.f)return false;
    if(EntitiesOut)EntitiesOut->Add(E);
   }
  }
  if(AllowGate&&IsMagic("SM01")){
   // <4sHH> then one bit per smoke emitter of smoke.json.
   if(N-Offset<8)return false;
   const int32 Bytes=(int32(uint32(Raw[Offset+4])|(uint32(Raw[Offset+5])<<8))+7)/8;
   Offset+=8;
   if(Bytes>32||N-Offset<Bytes)return false;
   if(SmokeOut)SmokeOut->Append(Raw+Offset,Bytes);
   Offset+=Bytes;
  }
  if(AllowGate&&IsMagic("XP01")){
   // <4sHH> then <IHH3f>: running number, row of bursts.json, 0, Source xyz.
   if(N-Offset<8)return false;
   const int32 Count2=int32(uint32(Raw[Offset+4])|(uint32(Raw[Offset+5])<<8));
   Offset+=8;
   if(Count2>32||N-Offset<Count2*20)return false;
   for(int32 I=0;I<Count2;++I,Offset+=20){
    Ashen::FBurstEvent E;
    FMemory::Memcpy(&E.Number,Raw+Offset,4);FMemory::Memcpy(&E.Row,Raw+Offset+4,2);FMemory::Memcpy(E.At,Raw+Offset+8,12);
    for(float V:E.At)if(!FMath::IsFinite(V)||FMath::Abs(V)>1000000.f)return false;
    if(BurstsOut)BurstsOut->Add(E);
   }
  }
  if(AllowGate&&N-Offset>=HudSuffixSize&&FMemory::Memcmp(Raw+Offset,"HP01",4)==0){
   FHudState Vitals;
   if(!DecodeHudSuffix(Raw+Offset,N-Offset,Vitals))return false;
   if(HudOut)*HudOut=Vitals;
   Offset+=HudSuffixSize;
  }
  if(Offset!=N)return false;
  Records.SetNumUninitialized(Count);TSet<int32> Seen;
  for(uint32 I=0;I<Count;I++){
   NpcRecord& R=Records[I];FMemory::Memcpy(&R,Raw+68+I*24,24);
   if(R.Id<2||R.Id>4095||Seen.Contains(R.Id)||!Poses.IsValidIndex(R.Pose))return false;
   Seen.Add(R.Id);
   for(float V:{R.X,R.Y,R.Z})if(!FMath::IsFinite(V)||FMath::Abs(V)>1000000.f)return false;
   const FString PoseName=Poses[R.Pose].Mesh->GetName();
   if(!PoseName.StartsWith(TEXT("Body")))return false;
  }
  return true;
 }
 void ApplyAR03(const TArray<NpcRecord>& Records){
  AshenNpcIdentity Identities[8];int32 RecordSlots[8];
  const int32 RecordCount=FMath::Min(Records.Num(),8);
  for(int32 I=0;I<RecordCount;I++)Identities[I]={Records[I].Id,Records[I].Serial};
  int32 NewIds[8];int32 NewSerials[8];bool Used[8];
  const int32 NewCount=AshenAssignNpcSlots(NpcIds.GetData(),NpcSerials.GetData(),Identities,RecordCount,NewIds,NewSerials,Used,RecordSlots);
  for(int32 I=0;I<RecordCount;I++){
   const int32 Slot=RecordSlots[I];
   if(Slot==INDEX_NONE)continue;
   const NpcRecord& R=Records[I];
   AStaticMeshActor* A=NpcActors[Slot];const FPose& Body=Poses[R.Pose];
   // In manual play FFight owns the guard mesh; elsewhere the base pose
   // is restored only when the actor does not already show it, so neither
   // path switches meshes on every sample.
   if(!ManualActive()&&A->GetStaticMeshComponent()->GetStaticMesh()!=Body.Mesh.Get())
    A->GetStaticMeshComponent()->SetStaticMesh(Body.Mesh.Get());
   A->SetActorLocationAndRotation(Game(R.X,R.Y,R.Z),FRotator(0,Body.GuardYaw,0));
   A->SetActorHiddenInGame(false);
   if(ManualActive())Fight.ObserveGuard(Slot,R.Id,R.Serial,FVector(R.X,R.Y,R.Z),Body.Mesh->GetName(),Body.Mesh.Get());
  }
  for(int32 I=0;I<8;I++)if(!Used[I]){
   NpcActors[I]->SetActorHiddenInGame(true);
   if(ManualActive())Fight.ClearGuardSlot(I);
  }
  if(Verify){
   for(int32 I=0;I<8;I++)if(NpcIds[I]!=NewIds[I]||NpcSerials[I]!=NewSerials[I]){
    if(NpcIds[I]>=0)Note(FString::Printf(TEXT("AR03 identity slot=%d id=%d serial=%d removed"),I,NpcIds[I],NpcSerials[I]));
    if(NewIds[I]>=0)Note(FString::Printf(TEXT("AR03 identity slot=%d id=%d serial=%d"),I,NewIds[I],NewSerials[I]));
   }
   if(LastNpcCount!=NewCount)Note(FString::Printf(TEXT("AR03 count=%d"),NewCount));
  }
  for(int32 I=0;I<8;I++){NpcIds[I]=NewIds[I];NpcSerials[I]=NewSerials[I];}
  LastNpcCount=NewCount;
 }
 void ClearNpcBindings(bool PreserveHeaderGuard=false,int32 AR02Count=-1){
  if(Verify&&LastNpcCount>=0){
   for(int32 I=0;I<8;I++)if(NpcIds[I]>=0)Note(FString::Printf(TEXT("AR03 identity slot=%d id=%d serial=%d removed"),I,NpcIds[I],NpcSerials[I]));
   if(AR02Count>=0)Note(FString::Printf(TEXT("AR02 count=%d"),AR02Count));
  }
  for(int32 I=0;I<NpcActors.Num();I++)if(!(PreserveHeaderGuard&&I==0))NpcActors[I]->SetActorHiddenInGame(true);
  NpcIds.Init(-1,8);NpcSerials.Init(0,8);LastNpcCount=-1;
 }
 TArray<TWeakObjectPtr<UMaterialInterface>> RigMaterials;
 // Character materials come from the meshes the old presentation loaded:
 // M_Local_<section>, or the same with an import suffix (_3).
 void MapRigMaterials(){
  TArray<UStaticMesh*> Sources;
  for(const FPose& P:Poses)if(P.Mesh)Sources.Add(P.Mesh.Get());
  if(AStaticMeshActor* A=Undead.GetActor())if(UStaticMesh* M=A->GetStaticMeshComponent()->GetStaticMesh())Sources.Add(M);
  Fight.CollectMeshes(Sources);
  int32 Mapped=0;FString Missing;
  const TArray<FString> Names=Rig.MaterialNames();
  for(const FString& Name:Names){
   FString Want=Name;
   for(TCHAR& C:Want)if(!FChar::IsAlnum(C))C=TEXT('_');
   Want=TEXT("M_Local_")+Want;
   UMaterialInterface *Exact=nullptr,*Suffixed=nullptr;
   for(UStaticMesh* Mesh:Sources){
    for(const FStaticMaterial& Slot:Mesh->GetStaticMaterials()){
     UMaterialInterface* Material=Slot.MaterialInterface;
     if(!Material)continue;
     const FString Asset=Material->GetName();
     if(Asset.Equals(Want,ESearchCase::IgnoreCase))Exact=Material;
     else if(!Suffixed&&Asset.StartsWith(Want+TEXT("_"))&&Asset.RightChop(Want.Len()+1).IsNumeric())Suffixed=Material;
    }
    if(Exact)break;
   }
   UMaterialInterface* Found=Exact?Exact:Suffixed;
   Rig.SetMaterial(Name,Found);
   if(Found){Mapped++;RigMaterials.Add(Found);}else Missing+=TEXT(" ")+Name;
  }
  Note(FString::Printf(TEXT("RIG materials mapped=%d/%d missing=%s"),Mapped,Names.Num(),
   Missing.IsEmpty()?TEXT("none"):*Missing));
 }
 static float EnvNumber(const TCHAR* Name,float Default){
  const FString V=FPlatformMisc::GetEnvironmentVariable(Name);
  return V.IsEmpty()?Default:FCString::Atof(*V);
 }
 // Spider lamps with the lit skin: the crystal glows by itself, and the map
 // light inside the lamp no longer burns it white or casts its huge shadow.
 int32 GlowLamps(){
  auto* Glow=LoadObject<UMaterialInterface>(nullptr,TEXT("/Game/L00Glow/M_SpiderLamp.M_SpiderLamp"),nullptr,LOAD_NoWarn|LOAD_Quiet);
  if(!Glow||EnvNumber(TEXT("RB_LAMP_GLOW"),1.f)==0.f)return 0;
  int32 Count=0;
  for(AStaticMeshActor* A:Scenes[0].StaticActors){
   UStaticMeshComponent* C=A->GetStaticMeshComponent();
   const UStaticMesh* M=C->GetStaticMesh();
   if(!M||M->GetName()!=TEXT("Detail000"))continue;
   C->SetCastShadow(false);
   // Lamps with the dark skin already carry their own material.
   if(C->GetMaterial(0)&&C->GetMaterial(0)->GetName().Contains(TEXT("skin2")))continue;
   C->SetMaterial(0,Glow);C->SetLightingChannels(false,false,false);++Count;
  }
  return Count;
 }
 // Soft, weak fill just for the first-person hands and weapon (channel 1),
 // following the camera. RB_HAND_LIGHT sets candelas; 0 switches it off.
 void AddHandLight(UWorld* W){
  const FString Value=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_HAND_LIGHT"));
  const float Candela=FMath::Clamp(Value.IsEmpty()?5.f:FCString::Atof(*Value),0.f,50.f);
  if(Candela<=0.f||!Cam)return;
  APointLight* Light=W->SpawnActor<APointLight>();
  if(!Light)return;
  UPointLightComponent* C=CastChecked<UPointLightComponent>(Light->GetLightComponent());
  C->SetMobility(EComponentMobility::Movable);
  C->SetIntensityUnits(ELightUnits::Candelas);
  C->SetIntensity(Candela);C->SetAttenuationRadius(350.f);
  C->SetSourceRadius(12.f);C->SetSoftSourceRadius(30.f);
  C->SetLightColor(FLinearColor(1.f,0.9f,0.8f));C->SetCastShadows(false);
  C->SetSpecularScale(.3f);C->SetIndirectLightingIntensity(0.f);C->SetVolumetricScatteringIntensity(0.f);
  C->SetLightingChannels(false,true,false);
  Light->AttachToActor(Cam,FAttachmentTransformRules::KeepRelativeTransform);
  // Well behind and above the eye: close to the shoulder the inverse
  // square falloff would burn out the sleeve in a swing.
  Light->SetActorRelativeLocation(FVector(-70.f,5.f,50.f));
 }
 // Source gives characters an ambient term that the level lights here lack, so
 // backlit ones turned black. This fill only reaches lighting channel 2.
 void AddNpcFill(UWorld* W){
  const FString Value=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_NPC_LIGHT"));
  const float Candela=FMath::Clamp(Value.IsEmpty()?20.f:FCString::Atof(*Value),0.f,400.f);
  if(Candela<=0.f||!Cam)return;
  APointLight* Light=W->SpawnActor<APointLight>();
  if(!Light)return;
  UPointLightComponent* C=CastChecked<UPointLightComponent>(Light->GetLightComponent());
  C->SetMobility(EComponentMobility::Movable);
  C->SetIntensityUnits(ELightUnits::Candelas);
  C->SetIntensity(Candela);C->SetAttenuationRadius(1400.f);
  C->SetSourceRadius(40.f);C->SetSoftSourceRadius(80.f);
  C->SetLightColor(FLinearColor(.9f,.95f,1.f));C->SetCastShadows(false);
  C->SetSpecularScale(.15f);C->SetIndirectLightingIntensity(0.f);C->SetVolumetricScatteringIntensity(0.f);
  C->SetLightingChannels(false,false,true);
  Light->AttachToActor(Cam,FAttachmentTransformRules::KeepRelativeTransform);
  // Far behind the eye, so an enemy at sword reach is not burnt out.
  Light->SetActorRelativeLocation(Ashen::FLightLib::Directed()?FVector(-125.f,-175.f,102.f):FVector(-200.f,-40.f,90.f));
 }
 // Static base-scene copies of driven entities go away with the first EN01.
 void SwapEntityActors(uint32 Map){
  if(Map>=uint32(Ashen::MapCount)||EntitiesSceneSwapped[Map]||!Entities.SlotCount(Map))return;
  EntitiesSceneSwapped[Map]=true;
  Scenes[Map].StaticActors.RemoveAll([this,Map](AStaticMeshActor* A){
   if(!Entities.Replaces(A,Map))return false;
   A->SetActorHiddenInGame(true);return true;
  });
 }
 void InitRig(UWorld* W,APlayerController* PC){
  if(!AnimRequested||!ManualActive())return;
  if(FPlatformMisc::GetEnvironmentVariable(TEXT("RB_HANDS"))==TEXT("bone"))Rig.Options.HandsMode=EAshenHandsMode::Bone;
  const FString Fov=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_WEAPON_FOV"));
  if(!Fov.IsEmpty())Rig.Options.WeaponFovDeg=FCString::Atof(*Fov);
  Note(FString::Printf(TEXT("RIG requested hands=%s viewmodel_fov=%.1f"),
   Rig.Options.HandsMode==EAshenHandsMode::Bone?TEXT("bone"):TEXT("game"),Rig.Options.WeaponFovDeg));
  if(!Rig.Load(W,Base/TEXT("L00Rig"),{},[this](const FString& S){Note(S);})){
   Note(TEXT("RIG off: old presentation only"));return;
  }
  MapRigMaterials();
  // The view model sits closer to the camera than the default 10 cm plane.
  PC->ConsoleCommand(TEXT("r.SetNearClipPlane 2"));
  RigOn=true;
  Entities.RigDraws=[this](uint32 Model){return RigOn&&Rig.DrawsProp(Model);};
 }
 // Hides the old presentation's components without touching actor or
 // component visibility, which the old logic keeps reading and writing.
 static void Suppress(AActor* A,bool Hide){
  if(!A)return;
  TInlineComponentArray<UPrimitiveComponent*> Parts(A);
  for(UPrimitiveComponent* Part:Parts)if(bool(Part->bHiddenInGame)!=Hide)Part->SetHiddenInGame(Hide);
 }
 // Finishing blows in slow motion: the picture runs on game time, a few server
 // ticks behind the samples, so that every frame lies between two of them.
 AshenSlow::FClock Slow;
 struct FSlowView {uint32 Q;FVector At,Feet;FQuat Turn;};
 struct FSlowSpill {double Game;int32 Id;FVector At;bool Death;};
 TArray<FSlowView> SlowViews;
 TArray<FSlowSpill> SlowSpills;
 FVector SlowFeet=FVector::ZeroVector;
 double SlowLast=0.;
 bool RigFinishing=false;
 float GameRate=1.f;
 const bool SlowOn=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_SLOWMO"))!=TEXT("0");
 void SetGameRate(float Rate){
  if(Rate==GameRate)return;
  GameRate=Blood.TimeRate=Entities.TimeRate=Rate;
  if(UWorld* W=GameWorld.Get())if(AWorldSettings* S=W->GetWorldSettings())S->SetTimeDilation(Rate);
 }
 void ResetSlow(){Slow.Reset();SlowViews.Reset();SlowSpills.Reset();SetGameRate(1.f);}
 void TickSlow(){
  RigFinishing=false;
  if(!RigOn||!Cam)return;
  if(!SlowOn){RigFinishing=SourceState==TEXT("playing")&&Rig.IsFinishing();return;}
  Rig.Playback=&Slow;
  Rig.Receive(Slow);
  const double Seconds=FPlatformTime::Seconds();
  const double Dt=SlowLast>0.&&SourceState!=TEXT("paused")?FMath::Clamp(Seconds-SlowLast,0.,.1):0.;
  SlowLast=Seconds;
  const bool Was=Slow.Active;
  RigFinishing=SourceState==TEXT("playing")&&Rig.IsFinishing();
  const double Step=Slow.Advance(Dt,RigFinishing);
  if(Dt>0.)SetGameRate(Slow.Active?FMath::Clamp(float(Step/Dt),.01f,1.5f):1.f);
  if(Was!=Slow.Active)Note(FString::Printf(TEXT("SLOW playback=%d q=%u"),Slow.Active?1:0,Slow.Last));
  for(int32 I=0;I<SlowSpills.Num();)if(!Slow.Active||Slow.Play>=SlowSpills[I].Game){
   const FSlowSpill S=SlowSpills[I];SlowSpills.RemoveAt(I);SpillBlood(S.Id,S.At,S.Death);
  }else ++I;
  if(!Slow.Active||SlowViews.IsEmpty())return;
  int32 I=SlowViews.Num()-1;
  while(I>0&&Slow.GameOf(SlowViews[I].Q)>Slow.Play)--I;
  const FSlowView& A=SlowViews[I];
  const FSlowView& B=SlowViews[FMath::Min(I+1,SlowViews.Num()-1)];
  const double Span=Slow.GameOf(B.Q)-Slow.GameOf(A.Q);
  const double T=Span>0.?FMath::Clamp((Slow.Play-Slow.GameOf(A.Q))/Span,0.,1.):1.;
  Cam->SetActorLocationAndRotation(FMath::Lerp(A.At,B.At,T),FQuat::Slerp(A.Turn,B.Turn,T));
  SlowFeet=FMath::Lerp(A.Feet,B.Feet,T);
 }
 // The camera is adjusted after scenes and slow motion choose the view.
 // Apply still supplies the original pose to combat and to the input probe.
 AshenCamera::FPresentation Eye;
 FVector EyeAhead=FVector::ZeroVector; // Source units, shown minus sampled
 bool EyeMoved=false,PlayerDead=false;
 float EyeFov=0.f;
 struct FEyeStats {double Since=0.;int32 Frames=0,Between=0,Samples=0,Cuts=0,Over=0;double Deg=0.,DegMax=0.,Units=0.,UnitsMax=0.;};
 FEyeStats WalkStats,ControlledStats;
 const bool EyeOn=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_CAMERA_SMOOTH"))!=TEXT("0");
 const bool EyeControlled=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_CAMERA_CONTROLLED"))!=TEXT("0");
 const bool EyeRecovery=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_CAMERA_RECOVERY"))!=TEXT("0");
 void ResetEye(){Eye.Reset();EyeMoved=false;EyeAhead=FVector::ZeroVector;}
 AshenCamera::EViewSource EyeMode(uint64 T) const{
  using ESource=AshenCamera::EViewSource;
  if((!EyeOn&&!Move.WantsEye())||!ManualActive()||!Last||Waiting||T-Last>4000000000ULL||
     SourceState!=TEXT("playing")||LastFileState==TEXT("paused")||LastFileState==TEXT("film")||
     PlayerDead||Menu.IsOpen()||Inventory.PanelOpen()||Slow.Active||Combat.IsImpaling()||RigFinishing)return ESource::None;
  const uint32 Scene=SceneFx.ActiveFlags();
  if(Scene==2u&&Fight.DetachedCamera())return EyeControlled?ESource::Controlled:ESource::None;
  return Scene||Fight.DetachedCamera()?ESource::None:ESource::Walking;
 }
 // Moves the camera and camera-local hands together.
 void MoveEye(const double* V){
  const FVector At=Game(V[0],V[1],V[2]);
  const FRotator Turn(-V[3],-V[4],V[5]);
  if(Cam->GetActorLocation().Equals(At,1.e-5)&&Cam->GetActorRotation().Equals(Turn,1.e-5))return;
  const FTransform Was=Cam->GetActorTransform();
  Cam->SetActorLocationAndRotation(At,Turn);
  if(Hands)Hands->SetActorTransform(Hands->GetActorTransform().GetRelativeTransform(Was)*Cam->GetActorTransform());
 }
 void TickEye(const Packet* B,uint64 ViewAt,uint32 Command,uint64 T){
  if((!EyeOn&&!Move.WantsEye())||!Cam)return;
  using ESource=AshenCamera::EViewSource;
  EyeAhead=FVector::ZeroVector;
  const ESource ViewSource=EyeMode(T);
  const float Fov=Cam->GetCameraComponent()->FieldOfView;
  const APlayerController* PC=PlayerController.Get();
  const bool Cut=Fov!=EyeFov||
   (PC&&PC->PlayerCameraManager&&PC->PlayerCameraManager->bGameCameraCutThisFrame);
  EyeFov=Fov;
  if(ViewSource==ESource::None||(B&&!ViewAt)||(!B&&(Cut||ViewSource!=Eye.Source))){
   if(!B&&EyeMoved&&Eye.Ready()&&!Slow.Active)MoveEye(Eye.Raw);
   ResetEye();return;
  }
  const double Seconds=double(Now())*1e-9;
  FEyeStats& S=ViewSource==ESource::Controlled?ControlledStats:WalkStats;
  if(B){
   const double Raw[6]={B->X,B->Y,B->Z,B->P,B->A,B->R};
   const bool Snapped=Eye.Take(ViewSource,double(B->T)*1e-9,double(ViewAt)*1e-9,Seconds,Command,Raw,Cut,EyeRecovery);
   ++S.Samples;if(Snapped)++S.Cuts;
  }
  if(!Eye.Ready())return;
  double V[6];if(EyeOn)Eye.Show(Seconds,V);else FMemory::Memcpy(V,Eye.Raw,sizeof V);
  Move.Camera(Seconds,Eye.Walking.Command,Eye.Raw,V,Cut);MoveEye(V);
  EyeMoved=true;
  const FVector Offset(V[0]-Eye.Raw[0],V[1]-Eye.Raw[1],V[2]-Eye.Raw[2]);
  if(ViewSource==ESource::Walking)EyeAhead=Offset;
  const double Units=Offset.Size();
  const double Deg=FVector(AshenCamera::Turn(V[3],Eye.Raw[3]),AshenCamera::Turn(V[4],Eye.Raw[4]),
                           AshenCamera::Turn(V[5],Eye.Raw[5])).Size();
  S.Units+=Units;S.UnitsMax=FMath::Max(S.UnitsMax,Units);
  S.Deg+=Deg;S.DegMax=FMath::Max(S.DegMax,Deg);
  if(Deg>2.||Units>6.)++S.Over;
  ++S.Frames;if(!B)++S.Between;
  if(S.Since<=0.)S.Since=Seconds;
  if(Seconds-S.Since<10.)return;
  Note(FString::Printf(TEXT("CAMERA map=%s mode=%s frames=%d between=%d samples=%d off_deg=%.2f max=%.1f off_units=%.2f max=%.1f over=%d cuts=%d"),
   Ashen::MapName(MapId),ViewSource==ESource::Controlled?TEXT("controlled"):TEXT("walking"),
   S.Frames,S.Between,S.Samples,S.Deg/S.Frames,S.DegMax,S.Units/S.Frames,S.UnitsMax,S.Over,S.Cuts));
  S=FEyeStats();S.Since=Seconds;
 }
 // Last step of a live frame, so it has the final word on who is drawn.
 void TickRig(){
  if(!RigOn)return;
  const uint64 RigBegin=FrameDetail?Now():0;
  ON_SCOPE_EXIT{if(RigBegin)FrameWork.Rig+=Now()-RigBegin;};
  const double Seconds=FPlatformTime::Seconds();
  const float Dt=RigLast>0.&&SourceState!=TEXT("paused")?float(Seconds-RigLast)*GameRate:0.f;
  RigLast=Seconds;
  const bool Show=Last&&!Waiting&&(SourceState==TEXT("playing")||SourceState==TEXT("paused"));
  const int32 TargetId=Combat.CurrentTargetId(),TargetSerial=Combat.CurrentTargetSerial();
  const FTransform View=FTransform(FVector(-Fight.HandKnockbackCm(),0.f,0.f))*Cam->GetActorTransform();
  Rig.SetSwordDrawn(Fight.IsSwordDrawn());
  Rig.SetBodyCamera(Slow.Active?Slow.Due():LastAppliedQ,Cam->GetActorTransform(),Slow.Active?SlowFeet:Fight.PlayerFeet()+EyeAhead,ManualActive()&&!Fight.DetachedCamera());
  Rig.WarmShared(MapId,Inventory.RigItems());
  Rig.SetClientView(SceneFx.Active());
  Rig.Tick(Dt,View,.6873f,Show);
  Bodies.Tick(Rig,Blood,Cam->GetWorld(),Base,MapId,Generation,Cam->GetActorLocation(),Dt,Show);
  Ashen::FTracks::Get().Tick(Rig,Cam->GetWorld(),MapId,Generation,Cam->GetActorLocation(),Dt,Show);
  for(const auto& E:Rig.HitEvents)
   SpillBlood(E.Id,Game(E.SourceFeet.X,E.SourceFeet.Y,E.SourceFeet.Z+44.f),E.Death);
  Rig.HitEvents.Reset();
  Suppress(Hands,Rig.IsHandsActive());
  for(int32 I=0;I<NpcActors.Num()&&I<8;I++)
   Suppress(NpcActors[I],NpcIds[I]>=0&&Rig.IsActive(NpcIds[I],NpcSerials[I]));
  Suppress(Undead.GetActor(),Combat.HasActiveTarget()&&Rig.IsActive(TargetId,TargetSerial));
 }
 AStaticMeshActor* SpawnMesh(UWorld* W,UStaticMesh* M,FVector P,FRotator R,bool Mobile){
  auto A=W->SpawnActor<AStaticMeshActor>(P,R);auto C=A->GetStaticMeshComponent();
  C->SetMobility(EComponentMobility::Movable);A->SetActorEnableCollision(false);C->SetStaticMesh(M);
  LookMats.Apply(C,Mobile);
  PropTex.Apply(C);
  if(!Mobile)C->SetMobility(EComponentMobility::Static);
  return A;
 }
 bool LoadSceneByIndex(UWorld* W,uint32 Index,const FString& Directory){
  FScene& Scene=Scenes[Index];
  FString S;TSharedPtr<FJsonObject> Root;
  if(!FFileHelper::LoadFileToString(S,*(Directory/TEXT("scene.json")))||
     !FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(S),Root)||!Root.IsValid())return false;
  const Values *Rows=nullptr,*Lights=nullptr,*PosePaths=nullptr;
  if(!Root->TryGetArrayField(TEXT("rows"),Rows)||Rows->IsEmpty()||
     !Root->TryGetArrayField(TEXT("lights"),Lights)||
     !Root->TryGetArrayField(TEXT("poses"),PosePaths)||PosePaths->IsEmpty())return false;
  auto Numbers=[](const Values& V,int32 StartIndex,int32 Size){
   if(V.Num()!=Size)return false;
   for(int32 I=StartIndex;I<Size;I++)if(V[I]->Type!=EJson::Number||!FMath::IsFinite(V[I]->AsNumber()))return false;
   return true;
  };
  int32 MaterialsReplaced=0;
  int32 RefinedSectors=0;
  const double RefineStart=FPlatformTime::Seconds();
  const int32 LookBefore=LookMats.Replaced;
  // Manual L00 uses the exact-material copies only when ./ashen proved
  // the cache ready; a missing copy falls back to the original Lab mesh.
  // Written only after a complete, checked import (Tools/l01_materials.sh).
  const bool L01Ready=Index==1&&IFileManager::Get().FileSize(*(Base/TEXT("L01Materials/ready.json")))>0;
  const bool RefineL00=Index==0&&ManualActive()&&MaterialsReady&&
   FPlatformMisc::GetEnvironmentVariable(TEXT("RB_REFINE"))!=TEXT("0");
  // Whole sectors with real stone relief (Tools/l00_walls.sh); they stand in
  // for the refined ones, which are then not loaded at all.
  const bool Walls=RefineL00&&FPlatformMisc::GetEnvironmentVariable(TEXT("RB_WALLS"))!=TEXT("0");
  const bool MapWalls=Index!=0&&FPlatformMisc::GetEnvironmentVariable(TEXT("RB_WALLS"))!=TEXT("0");
  int32 WallSectors=0,FacadeSectors=0;double FacadeMs=0;
  auto LoadMesh=[&](const FString& Path){
   UStaticMesh* M=nullptr;
   if(ManualActive())if(UStaticMesh* F=Ashen::FacadeMesh(Path,Index,FacadeSectors,FacadeMs)){MaterialsReplaced++;if(Index==0)++WallSectors;return F;}
   if(Index==0&&ManualActive()&&MaterialsReady){
    if(RefineL00&&Path.StartsWith(TEXT("/Game/Lab/L00Stone/"))){
     const FString Name=FPaths::GetBaseFilename(Path);
     const FString Relief=TEXT("/Game/L00Walls/")+Name+TEXT(".")+Name;
     if(UStaticMesh* R=Walls?LoadObject<UStaticMesh>(nullptr,*Relief,nullptr,LOAD_NoWarn|LOAD_Quiet|LOAD_NoRedirects):nullptr){
      ++WallSectors;
      MaterialsReplaced++;
      return R;
     }
     const FString Refined=TEXT("/Game/L00Refine/")+Name+TEXT(".")+Name;
     if(UStaticMesh* R=LoadObject<UStaticMesh>(nullptr,*Refined,nullptr,LOAD_NoWarn|LOAD_NoRedirects)){
      ++RefinedSectors;
      MaterialsReplaced++;
      return R;
     }
    }
    FString Alt=Path;
    if(Alt.ReplaceInline(TEXT("/Game/Lab/L00Stone/"),TEXT("/Game/L00Materials/L00Stone/"))||
       Alt.ReplaceInline(TEXT("/Game/Lab/Details/"),TEXT("/Game/L00Materials/Details/"))||
       Alt.ReplaceInline(TEXT("/Game/Lab/Fittings/"),TEXT("/Game/L00Materials/Fittings/"))){
     M=LoadObject<UStaticMesh>(nullptr,*Alt,nullptr,LOAD_NoWarn|LOAD_NoRedirects);
     if(M)MaterialsReplaced++;
    }
   }
   if(Index==1&&ManualActive()&&L01Ready){
    FString Alt=Path;
    // Sectors with real relief (Tools/map_walls.sh); RB_WALLS=0 keeps the flat ones.
    if(MapWalls&&Path.Contains(TEXT("Stone/"))){
     const FString Name=FPaths::GetBaseFilename(Path);
     const FString Relief=FString::Printf(TEXT("/Game/%sWalls/%s.%s"),Ashen::MapTag(Index),*Name,*Name);
     if(UStaticMesh* R=LoadObject<UStaticMesh>(nullptr,*Relief,nullptr,LOAD_NoWarn|LOAD_Quiet|LOAD_NoRedirects)){
      ++WallSectors;MaterialsReplaced++;return R;
     }
    }
    if(Alt.ReplaceInline(TEXT("/Game/Lab/L01Stone/"),TEXT("/Game/L01Materials/L01Stone/"))||
       Alt.ReplaceInline(TEXT("/Game/Lab/L01Details/"),TEXT("/Game/L01Materials/L01Details/"))){
     M=LoadObject<UStaticMesh>(nullptr,*Alt,nullptr,LOAD_NoWarn|LOAD_NoRedirects);
     if(M)MaterialsReplaced++;
    }
   }
   return M?M:LoadObject<UStaticMesh>(nullptr,*Path);
  };
  bool Moss=Index>0&&FPlatformMisc::GetEnvironmentVariable(TEXT("RB_MOSS"))!=TEXT("0");
  // Night maps stay without moss: it swallows the blue light on their roofs.
  if(Moss)if(const auto Lib=Ashen::FLightLib::Get().Data(int32(Index));Lib.IsValid()){
   FString Class;if(Lib->TryGetStringField(TEXT("class"),Class)&&Class==TEXT("noc"))Moss=false;
  }
  for(auto Row:*Rows){
   if(Row->Type!=EJson::Array||!Numbers(Row->AsArray(),1,7)||Row->AsArray()[0]->Type!=EJson::String)return false;
   auto& V=Row->AsArray();
   UStaticMesh* M=LoadMesh(V[0]->AsString());
   if(!M)return false;
   M=NewRocks.Find(M);
   auto* StaticActor=SpawnMesh(W,M,Loc(V,1),Rotation(V,4),false);
   if(Moss)StaticActor->GetStaticMeshComponent()->SetCustomPrimitiveDataFloat(4,float(Index));
   Scene.StaticActors.Add(StaticActor);
   Scans.Wall(StaticActor->GetStaticMeshComponent(),Index,Scene.StaticActors,[&](UStaticMesh* Wall){
    auto* A=SpawnMesh(W,Wall,Loc(V,1),Rotation(V,4),false);
    if(Moss)A->GetStaticMeshComponent()->SetCustomPrimitiveDataFloat(4,float(Index));
    return A;
   });
  }
  auto& Moving=Scene.Moving;
  const Values* MovingRows=nullptr;
  if(!Root->TryGetArrayField(TEXT("moving"),MovingRows)){
   if(Campaign)return false;
  }else{
   for(const auto& Row:*MovingRows){
    if(!Row.IsValid()||Row->Type!=EJson::Array)continue;
    const auto& V=Row->AsArray();if(V.Num()!=8||V[0]->Type!=EJson::Number||V[1]->Type!=EJson::String)continue;
    bool Valid=true;for(int32 I=2;I<8;I++)if(V[I]->Type!=EJson::Number||!FMath::IsFinite(V[I]->AsNumber())){Valid=false;break;}
    if(!Valid)continue;
    const double RawId=V[0]->AsNumber();
    if(RawId!=98&&RawId!=99&&RawId!=326)continue;
    const int32 Id=int32(RawId);if(Moving.Contains(Id))continue;
    UStaticMesh* M=LoadMesh(V[1]->AsString());if(!M)return false;
    Moving.Add(Id,SpawnMesh(W,M,Loc(V,2),Rotation(V,5),true));
   }
  }
  Note(FString(Ashen::MapTag(Index))+TEXT(" ")+NewRocks.Summary());
  if(FacadeSectors)Note(FString::Printf(TEXT("%sFacades sectors=%d load_ms=%.1f"),Ashen::MapTag(Index),FacadeSectors,FacadeMs));
  if(Index==0){WallsDrawn=WallSectors>0;Note(FString::Printf(TEXT("L00Walls sectors=%d"),WallSectors));}
  if(Index==0&&ManualActive()&&MaterialsReady){
   Note(FString::Printf(TEXT("L00Look materials replaced=%d"),LookMats.Replaced));
   Note(FString::Printf(TEXT("L00PropTex materials replaced=%d"),PropTex.Replaced));
  }
  if(Index==0&&ManualActive()&&MaterialsReady)
   UE_LOG(LogTemp,Display,TEXT("Reborn L00Materials replaced=%d"),MaterialsReplaced);
  if(Index==0&&ManualActive())UE_LOG(LogTemp,Display,TEXT("Reborn L00Refine sectors=%d scene_ms=%.2f"),RefinedSectors,1000.0*(FPlatformTime::Seconds()-RefineStart));
  if(L01Ready)UE_LOG(LogTemp,Display,TEXT("Reborn L01Materials replaced=%d"),MaterialsReplaced);
  if(Index!=0)Note(FString::Printf(TEXT("%sLook materials replaced=%d walls=%d scene_ms=%.0f"),Ashen::MapTag(Index),LookMats.Replaced-LookBefore,WallSectors,1000.0*(FPlatformTime::Seconds()-RefineStart)));
  if(Index!=0&&PosePaths->Num()!=Poses.Num())return false;
  for(int32 I=0;I<PosePaths->Num();I++){
   const auto& Item=(*PosePaths)[I];
   if(Item->Type!=EJson::String)return false;
   if(Index!=0){
    if(Item->AsString()!=Poses[I].Mesh->GetPathName())return false;
    continue;
   }
   auto M=LoadObject<UStaticMesh>(nullptr,*Item->AsString());if(!M)return false;Poses.Emplace(M);
  }
  // Same rows with the map's own colours and ranges (Tools/l00_lights.py).
  TArray<TSharedPtr<FJsonValue>> MapLights;bool TrueLights=false;
  if(Index==0&&ManualActive()&&FPlatformMisc::GetEnvironmentVariable(TEXT("RB_LIGHTS"))!=TEXT("0")){
   FString Text;
   if(FFileHelper::LoadFileToString(Text,*(Base/TEXT("L00Lights/lights.json")))&&
      FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Text),MapLights)&&MapLights.Num()==Lights->Num())
    {Lights=&MapLights;TrueLights=true;}
   Note(FString::Printf(TEXT("L00Lights map colours=%d rows=%d"),TrueLights?1:0,Lights->Num()));
  }
  if(Index!=0&&ManualActive()&&Ashen::FLightLib::Get().Spawn(W,Index,Scene.Lights))Lights=nullptr;
  else if(Index!=0&&ManualActive()&&Ashen::L01Lights(W,Base,Ashen::MapTag(Index),Scene.Lights))Lights=nullptr;
  if(Lights)for(auto Row:*Lights){
   if(Row->Type!=EJson::Array||!Numbers(Row->AsArray(),0,9))return false;
   auto& V=Row->AsArray();FVector At=Loc(V,0);
   // Two cistern lights touch their pedestals; move them into the room.
   if(Index==0)for(const float X:{1177.f,1641.f})
    if(At.Equals(Game(X,2088.f,-383.f),5.f))At=Game(X<1409.f?X+60.f:X-60.f,2088.f,-343.f);
   auto A=W->SpawnActor<APointLight>(At,FRotator::ZeroRotator);
   auto C=CastChecked<UPointLightComponent>(A->GetLightComponent());C->SetMobility(EComponentMobility::Movable);
   Scene.Lights.Add(C);
   FLinearColor Tint(V[3]->AsNumber(),V[4]->AsNumber(),V[5]->AsNumber());
   // Full map saturation turned pale corridors green; warm fires keep theirs.
   if(TrueLights&&Tint.R<Tint.G+.02f)Tint=FMath::Lerp(FLinearColor(.72f,.86f,1.f),Tint,.45f);
   // The camp fire's fills bleached the wall behind it; the game has deep orange.
   double Camp=1.;
   if(Index==0&&ManualActive()&&FVector::Dist(At,Game(1576.f,249.f,-395.f))<360.f*2.54f){
    if(Tint.R>2.f*Tint.G){
     Camp=EnvNumber(TEXT("RB_CAMP_LIGHT"),.5f);
     Tint.G*=EnvNumber(TEXT("RB_CAMP_WARM"),.75f);Tint.B*=.3f;
    }else Camp=EnvNumber(TEXT("RB_CAMP_COLD"),.25f);
   }
   C->SetLightColor(Tint);
   // This fill hangs 2.5 m over the corridor floor and burnt out hands and walls.
   const bool Burnt=Index==0&&At.Equals(Game(-1500.f,-4550.f,344.f),8.f)&&V[6]->AsNumber()>300.;
   // Two doubled wall lamps beside the ornate grate sit 25 cm from pale stone.
   const bool Lamp=Index==0&&(At.Equals(Game(1350.f,1471.5f,-265.f),12.f)||At.Equals(Game(1464.f,1471.5f,-265.f),12.f));
   // Fills 1-2 m from boards and barrels bleached them (RB_PROP_DIM=0 keeps them).
   double Dim=1.;
   if(Index==0&&ManualActive()&&FPlatformMisc::GetEnvironmentVariable(TEXT("RB_PROP_DIM"))!=TEXT("0")){
    if(At.Equals(Game(1360.f,1000.f,-365.f),8.f)||At.Equals(Game(1420.f,913.f,-332.f),8.f))Dim=.04;
    else if(FMath::IsNearlyEqual(V[6]->AsNumber(),130.))Dim=.35;
    else if(FMath::IsNearlyEqual(V[6]->AsNumber(),380.)&&At.Equals(Game(1353.f,857.f,-252.f),8.f))Dim=.2;
    else if(At.Equals(Game(826.f,-2256.f,370.f),8.f))Dim=.2;
    else if(At.Equals(Game(761.f,-2284.f,346.f),8.f))Dim=.45;
    // Half a metre from the door02 lever: the handle burnt out white.
    else if(At.Equals(Game(-756.f,-3494.f,294.f),8.f))Dim=.04;
   }
   // Lamps that stood out against the game's own light (lightmaps and Source
   // frames of the same views). RB_W5=0 keeps the earlier values.
   double Fit=1.;
   if(Index==0&&ManualActive()&&FPlatformMisc::GetEnvironmentVariable(TEXT("RB_W5"))!=TEXT("0")){
    static const struct{float X,Y,Z,Factor;}Fits[]={
     // Fills the map does not have: the start corridor was lit white.
     {-1500,-4550,344,.6f},{-850,-4550,362,.25f},{-1130,-4540,308,.5f},{-1770,-4570,304,.5f},
     // End corridor fill that took the orb room's purple.
     {2130,2776,155,.5f},
     // Portal and brick views brighter than in the game.
     {1528,-2017,224,.42f},{1288,-2126,224,.42f},{1408,-1979,224,.42f},{1176,-300,-322,.7f},
     // Darker than in the game: camp corner and the relief.
     {910,-2745,367,2.5f},{1526,-972,155,1.6f}};
    for(const auto& F:Fits)if(At.Equals(Game(F.X,F.Y,F.Z),8.f)){Fit=F.Factor;break;}
    if(At.Equals(Game(2130.f,2776.f,155.f),8.f))C->SetLightColor(FLinearColor(.75f,1.f,.79f));
   }
   C->SetIntensityUnits(ELightUnits::Candelas);C->SetIntensity(V[6]->AsNumber()*(Burnt?.42:Lamp?.35:1.)*Dim*Camp*Fit);C->SetAttenuationRadius(V[7]->AsNumber());C->SetSourceRadius(32);C->SetCastShadows(V[8]->AsNumber()>0);
  }
  if(Campaign)Scene.Show(false);
  return true;
 }
 // Every map after L00 loads the same way from its own data (AshenMaps.h).
 // A scene that has just been shown still has placeholder materials and only the
 // small mips. It is drawn behind a black fade until everything it uses is loaded
 // (RB_SHARP=0 shows the pop-in as before).
 bool SharpPending=false;
 int32 SharpFrames=0;double SharpFrom=0.;
 bool SharpStreaming=false;
 // A character's shader is built when it is first drawn: until then it shows the
 // plain default material. Draw each one on a speck while the picture is black.
 TArray<TWeakObjectPtr<AStaticMeshActor>> Specks;
 void WarmCharacters(){
  TSet<UMaterialInterface*> Wanted;
  for(const auto& M:RigMaterials)if(M.IsValid())Wanted.Add(M.Get());
  // The finer L00 set, and the two parents of the later chapters' textures.
  for(TObjectIterator<UMaterialInterface> It;It;++It)
   if(It->GetPathName().StartsWith(TEXT("/Game/L00RigLook/")))Wanted.Add(*It);
  for(const TCHAR* Path:{TEXT("/InterchangeAssets/gltf/MaterialInstances/MI_Default_Opaque_DS.MI_Default_Opaque_DS"),
                         TEXT("/InterchangeAssets/gltf/MaterialInstances/MI_Default_Mask_DS.MI_Default_Mask_DS")})
   if(auto* M=LoadObject<UMaterialInterface>(nullptr,Path,nullptr,LOAD_NoWarn))Wanted.Add(M);
  UStaticMesh* Cube=LoadObject<UStaticMesh>(nullptr,TEXT("/Engine/BasicShapes/Cube.Cube"));
  if(!Cube)return;
  const FVector At=Cam->GetActorLocation()+Cam->GetActorForwardVector()*40.f;
  for(UMaterialInterface* M:Wanted){
   AStaticMeshActor* A=Cam->GetWorld()->SpawnActor<AStaticMeshActor>(At,FRotator::ZeroRotator);
   if(!A)continue;
   UStaticMeshComponent* C=A->GetStaticMeshComponent();
   C->SetMobility(EComponentMobility::Movable);A->SetActorEnableCollision(false);
   C->SetStaticMesh(Cube);C->SetMaterial(0,M);A->SetActorScale3D(FVector(.005f));
   Entities.SkipSolids(A);Specks.Add(A);
  }
 }
 void DropSpecks(){
  for(const auto& A:Specks)if(A.IsValid())A->Destroy();
  Specks.Reset();
 }
 void LoadShownTextures(){
  // Materials and textures still being read from the derived data cache.
  FAssetCompilingManager::Get().FinishAllCompilation();
  Menu.PaintArt();
  TSet<UTexture*> Used;TArray<UTexture*> Textures;
  for(TActorIterator<AActor> It(Cam->GetWorld());It;++It){
   if(It->IsHidden())continue;
   TInlineComponentArray<UPrimitiveComponent*> Parts(*It);
   for(UPrimitiveComponent* C:Parts){Textures.Reset();C->GetUsedTextures(Textures,GetCachedScalabilityCVars().MaterialQualityLevel);Used.Append(Textures);}
  }
  // Also what is behind the player: turning round must not blur. The streaming
  // pool may drop them again later if it ever runs short.
  for(UTexture* X:Used)if(X)X->SetForceMipLevelsToBeResident(60.f);
  SharpStreaming=IStreamingManager::Get().StreamAllResources(.016f)>0;
 }
 // The camera's own tint, not the camera fade: the menu drives that one.
 void Blind(bool On){
  FPostProcessSettings& S=Cam->GetCameraComponent()->PostProcessSettings;
  // Black through the colour table. SceneColorTint also scales the engine's
  // pre-exposure, which the even light of FLook (AmbientCubemap) ignores: under a
  // black tint it came out 10000 times too strong and the picture stayed white for
  // two seconds after the cover. RB_BLIND_GAIN=0 brings the tint back.
  static const bool Gain=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_BLIND_GAIN"))!=TEXT("0");
  if(Gain){S.bOverride_ColorGain=On;S.ColorGain=On?FVector4(0,0,0,1):FVector4(1,1,1,1);return;}
  S.bOverride_SceneColorTint=On;S.SceneColorTint=On?FLinearColor::Black:FLinearColor::White;
 }
 void SaveCoveredPso(){
  const uint64 SaveBegin=FrameDetail?Now():0;
  Pso.SaveCovered(PlayerController.Get(),MapId,MenuScene);
  if(SaveBegin)FrameWork.Pso+=Now()-SaveBegin;
 }
 // Once per frame, after the camera and everything shown are in place.
 void Sharpen(){
  if(!Cam)return;
  if(SharpPending){
   SharpPending=false;
   static const bool On=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_SHARP"))!=TEXT("0");
   if(!On){if(MenuScene)SaveCoveredPso();return;}
   SharpFrom=FPlatformTime::Seconds();
   // A few hidden frames: the first draw asks for the materials it still lacks,
   // and geometry and light settle.
   SharpFrames=12;
   Blind(true);
   DropSpecks();
   WarmCharacters();
   Menu.PaintArt();
   LoadShownTextures();
   return;
  }
  if(!SharpFrames)return;
  // Give Slate a frame between streaming waits. A texture that never arrives
  // must not leave the picture black: give up waiting after 15 s.
  if(SharpStreaming&&FPlatformTime::Seconds()-SharpFrom<15.){
   SharpStreaming=IStreamingManager::Get().BlockTillAllRequestsFinished(.016f,false)>0;
   if(SharpStreaming)return;
  }
  if(SharpFrames==2)LoadShownTextures();
  // The capture made when the map appeared ran before the sky was drawn and
  // came out black (no sky light at all on L02).
  if(SharpFrames==5)Sky.Recapture();
  if(--SharpFrames){if(SharpFrames==9)LoadShownTextures();return;}
  DropSpecks();
  SaveCoveredPso();
  Blind(false);
  UE_LOG(LogTemp,Display,TEXT("Reborn TIMING sharpen_ms=%.1f"),1000.*(FPlatformTime::Seconds()-SharpFrom));
 }
 // Actors, sounds of effects, lights and solids of one map after L00; its meshes
 // and textures go with the garbage collection. L00 stays: it is the picture
 // behind the menu, and most of its modules load only once.
 void UnloadMap(uint32 Map){
  if(!Map||!MapLoaded[Map])return;
  if(Map==MapId)ClearRenderSample();
  const int32 At=int32(Map)-1;
  Bursts.Unload(Map);Impacts.Unload(Map);Blood.ForgetSurfaces(Map);
  int32 Count=0;
  for(const auto& Weak:MapActors[Map])if(AActor* A=Weak.Get();A&&!Bursts.Owns(A)&&!Entities.Shares(A)){A->Destroy();++Count;}
  MapActors[Map].Empty();
  Sky.Unload(int32(Map));
  Scenes[Map]=FScene();
  ChapterChain[At]=FAshenChain();ChapterWater[At]=Ashen::FWater();ChapterSmoke[At]=Ashen::FSmoke();
  Fire[Map]=Ashen::FFire();
  Ashen::FLightLib::Get().Unload(Map);LightFx[Map]=Ashen::FLightFx();LightBeams.Unload(int32(Map));LowFog.Unload(int32(Map));
  Ground.Unload(Map);Trees.Unload(Map);GrassTouch.Unload(int32(Map));Veg.Unload(int32(Map));Ivy.Unload(int32(Map));Ambient.SetLamps(Map,{});
  Entities.Unload(Map);
  LookMats.Release(int32(Map));PropTex.Release(int32(Map));
  EntitiesSceneSwapped[Map]=false;MapLoaded[Map]=false;ResidentMaps.RemoveSingle(int32(Map));LastSmokeMap=MAX_uint32;
  // Should the game come back without a new generation, it must be shown again.
  if(Map==MapId&&Generation)RestoreScene=true;
  Note(FString::Printf(TEXT("MAP %s unloaded actors=%d"),Ashen::MapName(Map),Count));
 }
 static double MemoryMb(){return double(FPlatformMemory::GetStats().UsedPhysical)/1048576.;}
 // Before the next map is read, so that two never lie in memory together.
 // RB_UNLOAD=0 keeps every map that was visited.
 void FreeOtherMaps(uint32 Map){
  static const bool On=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_UNLOAD"))!=TEXT("0");
  if(!On)return;
  if(ResidentMaps.Num()==1||(ResidentMaps.Num()==2&&Map&&MapLoaded[Map]))return;
  const double T0=FPlatformTime::Seconds(),Before=MemoryMb();
  Menu.PaintArt();
  TArray<int32> Gone;
  for(int32 I=1;I<Ashen::MapCount;++I)if(MapLoaded[I]&&uint32(I)!=Map){Gone.Add(I);UnloadMap(I);}
  FlushRenderingCommands();
  CollectGarbage(GARBAGE_COLLECTION_KEEPFLAGS,true);
  FlushRenderingCommands();
  FMemory::Trim();
  Note(FString::Printf(TEXT("MEMORY after unload ram_mb=%.0f before=%.0f ms=%.0f"),MemoryMb(),Before,1000.*(FPlatformTime::Seconds()-T0)));
  static const bool Report=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_MAP_MEMORY"))==TEXT("1");
  if(Report)for(int32 I:Gone){
   int32 Left=0;FString First;
   for(TObjectIterator<UObject> It;It;++It)if(It->IsAsset()&&Ashen::MapOf(It->GetPathName())==I){if(++Left<=12)First+=It->GetName()+TEXT(" ");}
   Note(FString::Printf(TEXT("MEMORY %s assets left=%d %s"),Ashen::MapName(I),Left,*First));
  }
  if(Report){
   // Growth from one unloading to the next shows what is not given back.
   static TMap<FName,int32> Seen;
   TMap<FName,int32> Now;int32 All=0;
   for(TObjectIterator<UObject> It;It;++It){++Now.FindOrAdd(It->GetClass()->GetFName());++All;}
   TArray<TPair<FName,int32>> Grown;
   for(const auto& P:Now)if(const int32 More=P.Value-Seen.FindRef(P.Key);More>0)Grown.Emplace(P.Key,More);
   Grown.Sort([](const auto& A,const auto& B){return A.Value>B.Value;});
   FString Line;
   if(!Seen.IsEmpty())for(int32 I=0;I<FMath::Min(12,Grown.Num());++I)Line+=FString::Printf(TEXT(" %s+%d"),*Grown[I].Key.ToString(),Grown[I].Value);
   Note(FString::Printf(TEXT("MEMORY objects=%d%s"),All,*Line));
   Seen=MoveTemp(Now);
  }
 }
 // False: the map is not ready, or its data are incomplete. The game goes on.
 bool EnsureMapLoaded(UWorld* W,uint32 Map,bool BuildSolidsNow=true){
  if(!Campaign||Map>=uint32(Ashen::MapCount)||!W)return true;
  if(!Ashen::MapReady(Map)||MapBroken[Map])return false;
  FreeOtherMaps(Map);
  if(MapLoaded[Map])return true;
  const double T0=FPlatformTime::Seconds();
  Menu.PaintArt();
  TSet<const AActor*> Before;
  for(TActorIterator<AActor> It(W);It;++It)Before.Add(*It);
  ON_SCOPE_EXIT{
   MapActors[Map].Reset();
   for(TActorIterator<AActor> It(W);It;++It)if(!Before.Contains(*It))MapActors[Map].Add(*It);
   if(MapBroken[Map])UnloadMap(Map);
  };
  MapLoaded[Map]=true;ResidentMaps.Add(int32(Map));ResidentMaps.Sort();
  // Never retried: every try would read the same incomplete data.
  if(!LoadSceneByIndex(W,Map,Base/Ashen::MapName(Map))){MapBroken[Map]=true;return false;}
  Menu.PaintArt();
  const FString Tag=Ashen::MapTag(Map);
  FScene& Scene=Scenes[Map];
  auto MeshFn=[this,W](UStaticMesh* M,FVector P,FRotator R,bool Mobile){return SpawnMesh(W,M,P,R,Mobile);};
  if(ManualActive()){
   Entities.LoadChapter(Map,Base,MeshFn);
   Note(FString::Printf(TEXT("%sEntities models=%d slots=%d"),*Tag,Entities.ModelCount(Map),Entities.SlotCount(Map)));
   Note(Tag+TEXT(" ")+Ashen::FObjectLook::Get().Summary());
   Note(FString::Printf(TEXT("%sDecals actors=%d"),*Tag,Ashen::LoadDecals(Base,*Tag,Scene.StaticActors,MeshFn)));
   if(MaterialsReady){
    ChapterChain[Map-1].Load(W,[](float X,float Y,float Z){return Game(X,Y,Z);},Tag+TEXT("Ropes"),TEXT("/Game/")+Tag+TEXT("Ropes"),Map);
    // surface_<name>.bin goes with M_Water_<name> (Tools/l01_water.py).
    TArray<FString> Names;TArray<TPair<FString,FString>> Surfaces;
    IFileManager::Get().FindFiles(Names,*(Base/(Tag+TEXT("Water/surface_*.bin"))),true,false);
    Names.Sort();
    for(const FString& Name:Names)if(!Name.Contains(TEXT("_skybox")))Surfaces.Emplace(Name,TEXT("M_Water_")+FPaths::GetBaseFilename(Name).RightChop(8));   // the sea of the sky room is part of AshenSky
    if(Surfaces.Num())ChapterWater[Map-1].Load(W,Base,Scene.StaticActors,Tag+TEXT("Water"),TEXT("/Game/")+Tag+TEXT("Water"),{TEXT("M_old_sandstone_02")},Surfaces);
   }
   ChapterSmoke[Map-1].Load(W,Base,Tag+TEXT("Smoke"),Map);ChapterSmoke[Map-1].Shade(Scene.Lights);
   Bursts.Load(W,Base,Map);
   Note(FString::Printf(TEXT("Sky %s late hidden=%d"),*Tag,Sky.HideLate(W,Base,Map)));
   if(FPlatformMisc::GetEnvironmentVariable(TEXT("RB_FIRE"))!=TEXT("0")){
    Fire[Map].Load(W,Base,Map,Scene.Lights);
    Note(FString::Printf(TEXT("Fire map=%u enabled=%d/%d lights=%d"),Map,Fire[Map].EnabledCount(),Fire[Map].FireCount(),Fire[Map].LightCount()));
   }
   Ground.Load(W,Base,Map,Scene.StaticActors);
   Veg.Load(W,Base,int32(Map));GrassTouch.Load(W,Base,int32(Map));
   Ivy.Load(W,Base,int32(Map));
   Trees.Load(W,Base,Map,Scene.StaticActors);
   Note(Ashen::LoadNewGround(W,Base,int32(Map),Scene.StaticActors,[this](AStaticMeshActor* A){Entities.SkipSolids(A);}));
   Ambient.SetLamps(Map,Scene.Lights);
   Look.Soften(Scene.Lights,Map);
   Ashen::FLightLib::Get().Finish(Map);
   LightFx[Map].Load(W,Base,Map,MeshFn);
   LightBeams.Load(W,Base,int32(Map));LowFog.Load(W,Base,int32(Map));
   // Before stage 4 the deferred step builds both maps, L00 first.
   if(BuildSolidsNow&&DeferredStage>=4){
    Entities.BeginSolidsMap(W,Map,Scene.StaticActors,true);
    FString Summary;
    Entities.StepSolids(0.,&Summary);
    if(!Summary.IsEmpty())Note(Summary);
   }
  }
  Warm.Release();
  UE_LOG(LogTemp,Display,TEXT("Reborn TIMING %s_load_ms=%.1f deferred=%d"),*Tag.ToLower(),1000.*(FPlatformTime::Seconds()-T0),DeferL01?1:0);
  Note(FString::Printf(TEXT("MEMORY %s loaded ram_mb=%.0f"),Ashen::MapName(Map),MemoryMb()));
  return true;
 }
 void PumpDeferredInit(bool FlushAll){
  if(DeferredStage>=5)return;
  UWorld* W=GameWorld.Get();
  APlayerController* PC=PlayerController.Get();
  if(!W||!PC)return;
  if(DeferredStart<=0.)DeferredStart=FPlatformTime::Seconds();
  auto MeshFn=[this,W](UStaticMesh* M,FVector P,FRotator R,bool Mobile){return SpawnMesh(W,M,P,R,Mobile);};
  do{
   const double S0=FPlatformTime::Seconds();
   if(DeferredStage==0){
    if(ManualActive()){Combat.Load(Base);Combat.CreateMarker();}
    UE_LOG(LogTemp,Display,TEXT("Reborn TIMING defer_combat_ms=%.1f"),1000.*(FPlatformTime::Seconds()-S0));
    DeferredStage=1;
   }else if(DeferredStage==1){
    // Loaded after the solids list used to be built: never a collision prop.
    if(ManualActive())Fight.Load(Base,[this,&MeshFn](UStaticMesh* M,FVector P,FRotator R,bool Mobile){
     AStaticMeshActor* A=MeshFn(M,P,R,Mobile);Entities.SkipSolids(A);return A;});
    UE_LOG(LogTemp,Display,TEXT("Reborn TIMING defer_fight_ms=%.1f"),1000.*(FPlatformTime::Seconds()-S0));
    DeferredStage=2;
   }else if(DeferredStage==2){
    InitRig(W,PC);
    UE_LOG(LogTemp,Display,TEXT("Reborn TIMING defer_rig_ms=%.1f"),1000.*(FPlatformTime::Seconds()-S0));
    DeferredStage=3;
   }else if(DeferredStage==3){
    if(Campaign&&ManualActive()){
     int32 LastMap=0;
     for(int32 I=1;I<Ashen::MapCount;++I)if(MapLoaded[I])LastMap=I;
     // The props of every map go with the last one.
     for(int32 I=0;I<=LastMap;++I)if(MapLoaded[I])Entities.BeginSolidsMap(W,I,Scenes[I].StaticActors,I==LastMap);
    }
    DeferredStage=4;
   }else if(DeferredStage==4){
    if(Campaign&&ManualActive()){
     FString Summary;
     if(!Entities.StepSolids(FlushAll?0.:6.,&Summary))break;
     if(!Summary.IsEmpty())Note(Summary);
    }
    UE_LOG(LogTemp,Display,TEXT("Reborn TIMING defer_all_done_ms=%.1f flush=%d"),1000.*(FPlatformTime::Seconds()-DeferredStart),FlushAll?1:0);
    DeferredStage=5;
   }
  }while(FlushAll&&DeferredStage<5);
 }
 bool Init(UWorld* W,APlayerController* PC){
  const double InitStart=FPlatformTime::Seconds();
  GameWorld=W;
  if(Play&&Campaign)Menu.InitArt(Base,Out);
  auto Mesh=[this,W](UStaticMesh* M,FVector P,FRotator R,bool Mobile){return SpawnMesh(W,M,P,R,Mobile);};
  if(!LoadSceneByIndex(W,0,Base))return false;
  if(Campaign){
   if(AStaticMeshActor* GateGrid=Scenes[0].Moving.FindRef(326)){
    ExitGrid=Mesh(GateGrid->GetStaticMeshComponent()->GetStaticMesh(),Game(1371.f,1513.f,-414.f),FRotator(0,180,0),true);
    ResetExitGrid();
   }
  }
  if(Campaign){
   Entrance.Load(Base,Mesh);
   Note(FString::Printf(TEXT("L00Entrance models=%d/3"),Entrance.ModelCount()));
   Gate.Load(Base,Mesh);
   Note(FString::Printf(TEXT("L00Gate models=%d/2"),Gate.ModelCount()));
   Planks.Load(Base,Mesh,ManualActive());
   Note(FString::Printf(TEXT("L00Planks models=%d instances=%d"),Planks.ModelCount(),Planks.InstanceCount()));
   Tunnel.Load(Base,Mesh);
   Note(FString::Printf(TEXT("L00Tunnel models=%d instances=%d"),Tunnel.ModelCount(),Tunnel.InstanceCount()));
   Chest.Load(Base,Mesh);
   Note(FString::Printf(TEXT("L00Chest models=%d instances=%d"),Chest.ModelCount(),Chest.InstanceCount()));
   Coffin.Load(Mesh);
   Undead.Load(Mesh);
   if(ManualActive()){
    Entities.LoadL00(Base,Mesh);
    // Water levels for sinking/floating debris (AshenEntities.h, RB_WATER_SINK).
    Entities.WaterAt=[this](uint32 Map,const FVector& At,double& Z){
     if(!Map)return Water.LevelAt(At,Z);
     return Map-1<ChapterCount&&ChapterWater[Map-1].LevelAt(At,Z);
    };
    Note(FString::Printf(TEXT("L00Entities models=%d slots=%d"),Entities.ModelCount(),Entities.SlotCount()));
    Note(TEXT("L00 ")+Ashen::FObjectLook::Get().Summary());
   }
   Chain.Load(W,[](float X,float Y,float Z){return Game(X,Y,Z);});
   if(ManualActive()&&MaterialsReady)
    Note(FString::Printf(TEXT("L00Extras actors=%d"),Ashen::LoadExtras(Base,Scenes[0].StaticActors,true,Mesh,WallsDrawn)));
   if(ManualActive()&&MaterialsReady)Note(FString::Printf(TEXT("L00Glow lamps=%d"),GlowLamps()));
   if(ManualActive()&&MaterialsReady){Fx.Load(W,Base,Mesh);LightBeams.Load(W,Base,0);LowFog.Load(W,Base,0);}
   if(ManualActive()&&MaterialsReady){
    const int32 FirstRelief=Scenes[0].StaticActors.Num();
    Bones.Load(W,Base,Scenes[0].StaticActors);
    for(int32 I=FirstRelief;I<Scenes[0].StaticActors.Num();++I)
     LookMats.ApplyRelief(Scenes[0].StaticActors[I]->GetStaticMeshComponent());
    Note(FString::Printf(TEXT("L00Bones floors=%d models=%d loose=%d"),Bones.Floors,Bones.Models,Bones.Loose));
    Loose.Load(W,Base,Bones.SetName(),Bones.LooseComponents(),Scenes[0].StaticActors);
    Note(Ashen::LoadNewGround(W,Base,0,Scenes[0].StaticActors,[this](AStaticMeshActor* A){Entities.SkipSolids(A);}));
    Water.Load(W,Base,Scenes[0].StaticActors);
   }
   // Actors added after LoadSceneByIndex hid the scene: hide them until its first Show(true).
   if(Campaign)Scenes[0].Show(false);
   if(ManualActive()){
    Smoke.Load(W,Base);
    if(FPlatformMisc::GetEnvironmentVariable(TEXT("RB_FIRE"))!=TEXT("0")){
     Fire[0].Load(W,Base,0,Scenes[0].Lights);
     Note(FString::Printf(TEXT("Fire map=0 enabled=%d/%d lights=%d"),Fire[0].EnabledCount(),Fire[0].FireCount(),Fire[0].LightCount()));
    }
    Spells.Load(W,Base);
    Blood.Load(W,Base);Fight.ExternalBlood=Blood.IsLoaded();
    Impacts.Load(W,Base);
    // Before Ambient, which then leaves these web slots alone.
    Note(FString::Printf(TEXT("L00Webs slots=%d"),Webs.Load(Base,Scenes[0].StaticActors)));
    Ambient.Load(W,Base,Scenes[0].StaticActors,Scenes[0].Lights,Scenes[1].Lights);
    Note(FString::Printf(TEXT("L00Smoke emitters=%d enabled=%d"),Smoke.EmitterCount(),Smoke.EnabledCount()));
   }
  }
  auto F=W->SpawnActor<AExponentialHeightFog>(FVector(0,0,-300),FRotator::ZeroRotator)->GetComponent();
  F->SetMobility(EComponentMobility::Movable);F->SetFogDensity(.15f);F->SetFogHeightFalloff(.045f);F->SetFogInscatteringColor(FLinearColor(.23,.36,.52));
  if(ManualActive()){
   Sky.Load(W,Base);
   Look.Load(W);Look.Soften(Scenes[0].Lights,0);
  }
  if(Campaign&&!DeferL01&&!EnsureMapLoaded(W,1,false))return false;
  Hands=Mesh(nullptr,FVector::ZeroVector,FRotator::ZeroRotator,true);Hands->GetStaticMeshComponent()->SetCastShadow(false);
  // Channel 1 is lit only by the hands' own fill light.
  Hands->GetStaticMeshComponent()->SetLightingChannels(true,true,false);
  Guard=Mesh(nullptr,FVector::ZeroVector,FRotator::ZeroRotator,true);
  NpcActors.Add(Guard);
  for(int32 I=1;I<8;I++)NpcActors.Add(Mesh(nullptr,FVector::ZeroVector,FRotator::ZeroRotator,true));
  // Channel 2 is lit only by the characters' fill light.
  for(AStaticMeshActor* A:NpcActors)A->GetStaticMeshComponent()->SetLightingChannels(true,false,true);
  if(AStaticMeshActor* A=Undead.GetActor())A->GetStaticMeshComponent()->SetLightingChannels(true,false,true);
  NpcIds.Init(-1,8);NpcSerials.Init(0,8);ClearNpcBindings();
  Entities.SkipSolids(Hands);for(AStaticMeshActor* A:NpcActors)Entities.SkipSolids(A);
  Cam=W->SpawnActor<ACameraActor>();
  // Source default_fov is horizontal at 4:3. Preserve vertical coverage at 16:9.
  constexpr float SourceFov=85.f;
  const float HalfWidth=FMath::Tan(FMath::DegreesToRadians(SourceFov*.5f))*(16.f/9.f)/(4.f/3.f);
  Cam->GetCameraComponent()->SetFieldOfView(2.f*FMath::RadiansToDegrees(FMath::Atan(HalfWidth)));
  PC->bAutoManageActiveCameraTarget=false;PC->SetViewTarget(Cam);
  PlayerController=PC;
  if(Play){PC->SetInputMode(FInputModeGameOnly());PC->bShowMouseCursor=false;}
  if(auto Pawn=PC->GetPawn())Pawn->SetActorHiddenInGame(true);
  PC->ConsoleCommand(TEXT("r.EyeAdaptationQuality 0"));PC->ConsoleCommand(TEXT("r.Tonemapper.Sharpen 0.6"));
  if(ManualActive())PC->ConsoleCommand(TEXT("r.MaxAnisotropy 16"));
  // A map shown for the first time casts shadows from coarse Nanite meshes until
  // the fine ones stream in; without this the shadow cache kept them as black blobs.
  if(ManualActive()&&FPlatformMisc::GetEnvironmentVariable(TEXT("RB_SHADOW_STREAM"))!=TEXT("0"))
   PC->ConsoleCommand(TEXT("r.Nanite.VSMInvalidateOnLODDelta 1"));
  PC->ConsoleCommand(TEXT("r.ScreenPercentage 100"));PC->ConsoleCommand(TEXT("t.MaxFPS 60"));
  if(FPlatformMisc::GetEnvironmentVariable(TEXT("RB_GT_SYNC"))==TEXT("1"))
   PC->ConsoleCommand(TEXT("r.GTSyncType 1"));
  if(!Campaign){
   TArray<uint8> Bytes;
   if(!FFileHelper::LoadFileToArray(Bytes,*(Base/(Mode==TEXT("shots")?TEXT("shots.bin"):TEXT("loop.bin"))))||Bytes.Num()<64||Bytes.Num()%64)return false;
   Input.SetNumUninitialized(Bytes.Num()/64);FMemory::Memcpy(Input.GetData(),Bytes.GetData(),Bytes.Num());
  }
  if(Mode==TEXT("live")){
   Socket=FUdpSocketBuilder(TEXT("Local-L00")).AsNonBlocking().BoundToEndpoint(FIPv4Endpoint(FIPv4Address::InternalLoopback,28019)).WithReceiveBufferSize(262144).Build();
   if(!Socket)return false;
   if(ManualActive())Move.Open([this](const FString& S){Note(S);});
   if(ManualActive())PropLink.Open([this](const FString& S){Note(S);});
  }
  if(TrackFrames||ManualActive()){
   const SWindow* Window=GEngine->GameViewport->GetWindow().Get();
   ENQUEUE_RENDER_COMMAND(AshenGameWindow)([this,Window](FRHICommandListImmediate&){GameWindowRT=Window;});
  }
  Present=FSlateApplication::Get().GetRenderer()->OnBackBufferReadyToPresent().AddRaw(this,&FReborn::Ready);
  if(ManualActive()&&IFileManager::Get().MakeDirectory(*Out,true))MarkWrite.Bind(GEngine->GameViewport->Viewport);
  if(Play)CreateStatusOverlay();
  CreatePlayNotesOverlay();
  if(ManualActive()){Hud.Create(Base);SceneFx.Create(Base);Inventory.Create(Base,Out);}
  if(ManualActive()){
   auto AddFightLight=[this,W](const FVector& SourcePos,float Candela,float Radius,float SourceRadius,FLinearColor Colour=FLinearColor(1.f,0.82f,0.62f)){
    APointLight* Light=W->SpawnActor<APointLight>(Game(SourcePos.X,SourcePos.Y,SourcePos.Z),FRotator::ZeroRotator);
    if(!Light)return;
    UPointLightComponent* C=CastChecked<UPointLightComponent>(Light->GetLightComponent());
    C->SetMobility(EComponentMobility::Movable);
    C->SetIntensityUnits(ELightUnits::Candelas);
    C->SetIntensity(Candela);C->SetAttenuationRadius(Radius);C->SetSourceRadius(SourceRadius);
    C->SetLightColor(Colour);C->SetCastShadows(false);
    C->SetVolumetricScatteringIntensity(Look.FillGlow());
    // Scene light membership makes the fills follow L00 visibility;
    // hidden until the scene's first Show(true).
    Scenes[0].Lights.Add(C);
    C->SetVisibility(false);
   };
   // Soft local fill for the chest and the arena, manual L00 only, in the
   // same candela range the Source channel itself uses.
   AddFightLight(FVector(1414.f,-2179.f,272.f),24.f,550.f,60.f);
   AddFightLight(FVector(1721.f,817.f,-325.f),55.f,900.f,140.f);
   // Gentle local fill for the planks and the hanging chain, kept in the
   // same low candela range as the Source channel fills.
   AddFightLight(FVector(249.f,-2445.f,116.f),22.f,650.f,50.f);
   // Beside the snapped chain, not on its axis: links and hands were burnt out.
   AddFightLight(FVector(629.f,-2351.f,5.f),18.f,650.f,50.f);
   AddFightLight(FVector(629.f,-2351.f,235.f),18.f,650.f,50.f);
   // The cistern has a single usable light; lift its floor and walls.
   AddFightLight(FVector(1409.f,1930.f,-150.f),45.f,1200.f,80.f);
   // Boards and crates in the tunnel before the arena were almost black.
   AddFightLight(FVector(860.f,-2370.f,432.f),14.f,420.f,30.f);
   AddFightLight(FVector(820.f,-2215.f,425.f),10.f,420.f,30.f);
   // Corners of the arena level that the game keeps readable, in its neutral
   // tone: barrels, crates, the arches over the far wall; and the tunnel door.
   if(const float Fill=EnvNumber(TEXT("RB_DARK_FILL"),1.f);Fill>0.f){
    const FLinearColor Stone(.86f,.95f,1.f);
    AddFightLight(FVector(1630.f,1325.f,-340.f),4.f*Fill,560.f,60.f,Stone);
    AddFightLight(FVector(1585.f,1090.f,-430.f),4.f*Fill,560.f,60.f,Stone);
    AddFightLight(FVector(-648.f,-3950.f,370.f),7.f*Fill,800.f,60.f,Stone);
    AddFightLight(FVector(2050.f,950.f,-170.f),45.f*Fill,2200.f,120.f,Stone);
   }
  }
  if(ManualActive()){AddHandLight(W);AddNpcFill(W);}
  if(!DeferInit||!Campaign)PumpDeferredInit(true);
  Start=Now()+2500000000ULL;Next=Start;
  if(!Campaign)Apply(Input[0]);
  if(Play&&Campaign){
   Menu.NeedsPrep=[this](uint32 Map){return Warm.Cold(Map);};
   Menu.Init(PC,Base,Out);
   if(Menu.IsOpen())SetStatus(FString());
  }
  UE_LOG(LogTemp,Display,TEXT("Reborn TIMING init_ms=%.1f defer_l01=%d defer_init=%d"),1000.*(FPlatformTime::Seconds()-InitStart),DeferL01?1:0,DeferInit?1:0);
  Applied=0;Note(TEXT("READY ")+Mode);return true;
 }
 // The main menu took the picture: forget the old game so
 // that the next sample builds its scene again, whatever its generation.
 void ForgetGame(){
  ClearRenderSample();
  if(MapId!=0)Scenes[MapId].Show(false);
  Generation=0;MapId=0;Waiting=false;Last=0;FailedGeneration=0;MissingMap=-1;
  LastAppliedQ=0;LastRelayAt=LastViewAt=0;ResetEye();
  RestoreScene=true;SourceState.Empty();LastFileState.Empty();
  ResetSlow();
 }
 void EnterMenuScene(){
  MenuScene=true;
  // The backdrop is L00: nothing of a later map may stay in the picture.
  if(MapId!=0){
   for(auto& M:ChapterWater)M.Show(false);
   for(auto& M:ChapterSmoke){M.Reset();M.Show(false);}
   for(int32 I:ResidentMaps)if(I){Fire[I].Show(false);LightFx[I].Show(false);}
   for(auto& M:ChapterChain)M.Reset(0,0);
   Entities.Reset();Look.Map(0);
  }
  ForgetGame();
  Scenes[0].Show(true);SharpPending=true;
  for(auto& Pair:Scenes[0].Moving)Pair.Value->SetActorHiddenInGame(Pair.Key==98||Pair.Key==99);
  Hands->SetActorHiddenInGame(true);ClearNpcBindings();ResetExitGrid();
  Undead.Reset(Verify,[this](const FString& S){Note(S);});Combat.Reset();Fight.Reset();
  Ambient.Hide();Ground.Hide();Trees.Hide();Veg.Hide();Ivy.Hide();Fx.Show(false);
  Spells.Reset();
  Smoke.Reset();Blood.Reset();for(auto& F:Fire)F.Reset();LastHandKnockback=0.f;HandLocalSet=false;
  // The last L00 game must not stay in the backdrop or under the next loading screen.
  if(FPlatformMisc::GetEnvironmentVariable(TEXT("RB_MENU_RESET"))!=TEXT("0")){
   const auto Quiet=[](const FString&){};
   Entrance.Reset();Gate.Reset(false,Quiet);Planks.Reset(false,Quiet);Tunnel.Reset(false,Quiet);
   Chest.Reset(false,Quiet);Coffin.Reset(false,Quiet);Chain.Reset(0,0);Entities.Reset();
   Hud.Reset();BloodAt.Reset();BloodDeathAt.Reset();
  }
  HintText.Empty();HintShowUntil=0;MarkShowUntil=0;
  if(Crosshair.IsValid())Crosshair->SetVisibility(EVisibility::Collapsed);
  if(PlayNotePanel.IsValid())PlayNotePanel->SetVisibility(EVisibility::Collapsed);
  SetStatus(FString());
 }
 void LeaveMenuScene(){
  MenuScene=false;Menu.EndBackdrop();
  Scenes[0].Show(false);Water.Show(false);Smoke.Show(false);Entities.Reset();Sky.Show(0,false);Fire[0].Show(false);Ambient.Hide();Ground.Hide();Trees.Hide();Veg.Hide();Ivy.Hide();Fx.Show(false);
 }
 void TickMenuScene(){
  if(!MenuScene)EnterMenuScene();
  uint8 Drain[8192];int32 N=0;
  const uint64 DrainBegin=FrameDetail?Now():0;
  while(Socket&&Socket->Recv(Drain,sizeof(Drain),N)&&N>0)++FrameWork.Packets;
  if(DrainBegin)FrameWork.Drain=Now()-DrainBegin;
  SendPlayInput();
  if(Done)return;
  Menu.DriveCamera(Cam);
  Water.Show(true);
  const double Seconds=FPlatformTime::Seconds();
  const float Dt=SmokeLast>0.?FMath::Clamp(float(Seconds-SmokeLast),0.f,.1f):0.f;SmokeLast=Seconds;
  Smoke.SetMap(0);Smoke.Show(true);
  if(Cam)Smoke.Tick(Dt,Cam->GetActorLocation());
  Sky.Show(0,true);Fire[0].Show(true);
  if(Cam){Sky.Tick(Cam->GetActorLocation());Fire[0].Tick(Dt,Cam->GetActorLocation());Ambient.Tick(Dt,Cam->GetActorLocation(),0,true);Fx.Show(true);Fx.Tick(Dt,Cam->GetActorLocation(),true);LightBeams.Tick(Dt,Cam->GetActorLocation(),0,true);LowFog.Tick(Cam->GetActorLocation(),0,true);}
  TickRig();
  Sharpen();
 }
 // A map never prepared: the game waits, paused where the menu can, until it
 // is. True while it is being prepared.
 bool WarmFirst(uint32 Map){
  if(!Warm.Front()&&Map<uint32(Ashen::MapCount)&&!MapLoaded[Map]&&Warm.Cold(Map)){
   Warm.Prepare(Map);
   if(Menu.IsEnabled()&&!Menu.IsOpen()){WarmPaused=true;Menu.HoldGame(true);}
  }
  return Warm.Front();
 }
 // Behind the menu: the next maps. Under a loading screen or at a change of
 // map: the one the player waits for. True: nothing else happens this frame.
 bool TickWarm(){
  if(Menu.Held())Warm.Prepare(Menu.HeldMap());
  // The loading screen's map, also the target of a change of map in play.
  else if(const uint32 Map=Menu.LoadingMap())WarmFirst(Map);
  if(Warm.Front()){
   if(!Warm.Step()){
    uint8 Drain[8192];int32 N=0;
    while(Socket&&Socket->Recv(Drain,sizeof(Drain),N)&&N>0){}
    if(FPaths::FileExists(Out/TEXT("source-ended")))Finish(TEXT("SOURCE_ENDED"));
    return true;
   }
   Menu.Release();
   if(WarmPaused){WarmPaused=false;if(!Menu.IsOpen())Menu.HoldGame(false);}
  }
  Warm.Background(Menu.Quiet());
  return false;
 }
 void Tick(){
  if(Done||!GEngine)return;
  if(Cam)Scans.Sample(MapId);
  FrameBegin=TrackFrames?Now():0;FrameMarkAt=0;
  FrameWork={};
  ON_SCOPE_EXIT{if(FrameDetail&&FrameBegin)FrameWork.Mod=Now()-FrameBegin;};
  MarkWrite.Expire();
  SoundPlay.Tick(Last?Ashen::MapName(MapId):nullptr,SourceState==TEXT("paused"),Menu.HidesGame());
  Logic.Tick(FPlatformTime::Seconds());
  if(!Cam){
   for(auto& C:GEngine->GetWorldContexts())if(C.WorldType==EWorldType::Game&&C.World()&&C.World()->HasBegunPlay()){
    if(auto PC=C.World()->GetFirstPlayerController()){
     Warm.Draw=[this](uint32 Map,const FString& Caption,float Share){Menu.InitArt(Base,Out);Menu.Prep(Map,Caption,Share);};
     Warm.Clear=[this](){Menu.EndPrep();};
     Warm.Open(Base,Out);if(Warm.Booting())return;if(!Init(C.World(),PC))Finish(TEXT("INIT_ERROR"));return;}
   }
   return;
  }
  const uint64 PsoBegin=FrameDetail?Now():0;
  Pso.Tick(Cam->GetWorld());
  if(PsoBegin)FrameWork.Pso=Now()-PsoBegin;
  if(Menu.IsEnabled()){
   Menu.Tick(Last&&!Waiting&&!SharpPending&&!SharpFrames&&Now()<=Last+1000000000ULL);
   if(Menu.WantsExit()){Finish(TEXT("USER_EXIT"));return;}
   if(TickWarm())return;
   // Once per load: samples decide from then on.
   if(const uint32 Map=Menu.LoadingMap();Map!=PreparedMap){PreparedMap=Map;if(Map)EnsureMapLoaded(GameWorld.Get(),Map);}
   if(Menu.InBackdrop()){PumpDeferredInit(false);TickMenuScene();return;}
   if(MenuScene)LeaveMenuScene();
  }
  PumpDeferredInit(false);
  uint64 T=Now();if(T<Start)return;
  if(Mode==TEXT("live")){
   if(Play)SendPlayInput();
   if(Done)return;
   if(Campaign)ReadStatus(T);
   Packet B{};TArray<NpcRecord> Npcs;GateSample GateState;PlankSample PlankState;TunnelSample TunnelState;ChestSample ChestState;CoffinSample CoffinState;UndeadSample UndeadState;ExitSample ExitState;FFightEventData FightState;FHudState HudState;bool Fresh=false,IsAR03=false;int32 N;
   // Compare against the newest fully validated sample in this drain.
   uint32 NextMap=MapId,NextGeneration=Generation;
   uint64 NextLookAt=0;uint32 NextCommand=0;
   uint8 Raw[8192];
   const uint64 DrainBegin=FrameDetail?Now():0;
   while(Socket->Recv(Raw,sizeof(Raw),N)&&N>0){
    ++FrameWork.Packets;
    Packet Candidate{};RecvNpcs.Reset();RecvEntities.Reset();RecvSmoke.Reset();RecvBursts.Reset();GateSample CandidateGate;PlankSample CandidatePlanks;TunnelSample CandidateTunnel;ChestSample CandidateChest;CoffinSample CandidateCoffin;UndeadSample CandidateUndead;ExitSample CandidateExit;FFightEventData CandidateFight;FHudState CandidateHud;
    uint64 LookAt=0;uint32 Command=0;
    if(Campaign&&N>=96&&FMemory::Memcmp(Raw+N-16,"LK01",4)==0){
     N-=16;for(uint32 I=0;I<8;++I)LookAt|=uint64(Raw[N+4+I])<<(8*I);
     for(uint32 I=0;I<4;++I)Command|=uint32(Raw[N+12+I])<<(8*I);
    }
    const uint8* FogAt=nullptr;
    if(Campaign&&N>=116&&FMemory::Memcmp(Raw+N-36,"FG01",4)==0){N-=36;FogAt=Raw+N;}
    if(Campaign){
     if(N<80||FMemory::Memcmp(Raw,"AR04",4)!=0)continue;
     auto ReadLE=[](const uint8* P){
      return uint32(P[0])|(uint32(P[1])<<8)|(uint32(P[2])<<16)|(uint32(P[3])<<24);
     };
     const uint32 Map=ReadLE(Raw+4),Gen=ReadLE(Raw+8);
     if(Gen<=FailedGeneration||!AshenGenerationAllowed(Map,Gen,NextMap,NextGeneration,Waiting,Generation)||!DecodeAR03(Raw+12,N-12,Candidate,RecvNpcs,CandidateGate,CandidatePlanks,CandidateTunnel,CandidateChest,CandidateCoffin,CandidateUndead,CandidateExit,true,&CandidateFight,&RecvEntities,&RecvSmoke,&CandidateHud,&RecvBursts)||
        (Map!=0&&(CandidateGate.Present||CandidatePlanks.Present||CandidateTunnel.Present||CandidateChest.Present||CandidateCoffin.Present||CandidateUndead.Present||CandidateExit.Present)))continue;
     // The old game still talks while the map of another save is prepared.
     if(PreparedMap&&(Gen==Generation||!Generation)&&Map!=PreparedMap)continue;
     // Where the destination was not known before (no menu, ./ashen l00).
     if(WarmFirst(Map)){Fresh=false;break;}
     if(Gen!=NextGeneration)ClearRenderSample();
     if(Ashen::MapReady(Map)&&!MapBroken[Map])Menu.MapSample(Map,Gen);
     if(!EnsureMapLoaded(GameWorld.Get(),Map)){
      // Never replay an earlier sample from this drain after its actors were freed.
      FailedGeneration=Gen;Fresh=false;MapMissing(Map);continue;
     }
     MissingMap=-1;NextMap=Map;NextGeneration=Gen;Sky.GameFog(int32(Map),Gen,FogAt);
     if(ManualActive()&&!RecvEntities.IsEmpty()){
      Entities.Ingest(Gen,RecvEntities,Map);
      if(WorldCollision.MovementReady(Map))for(const auto& E:RecvEntities)
       WorldCollision.MoveEntity(Entities.SourceNumber(Map,E.Slot),E.V,E.State);
      if(Map)Bursts.TakeTrails(Map,RecvSmoke);
      if(!RecvSmoke.IsEmpty())(Map?ChapterSmoke[Map-1]:Smoke).SetEnabled(RecvSmoke.GetData(),RecvSmoke.Num()*8);
      SwapEntityActors(Map);
     }
    }else if(N==64){FMemory::Memcpy(&Candidate,Raw,64);if(Candidate.Magic!=0x32305241||!ValidHeader(Candidate))continue;}
    else if(!DecodeAR03(Raw,N,Candidate,RecvNpcs,CandidateGate,CandidatePlanks,CandidateTunnel,CandidateChest,CandidateCoffin,CandidateUndead,CandidateExit))continue;
    NextLookAt=LookAt;NextCommand=Command;
    B=Candidate;Npcs=RecvNpcs;GateState=CandidateGate;PlankState=CandidatePlanks;TunnelState=CandidateTunnel;ChestState=CandidateChest;CoffinState=CandidateCoffin;UndeadState=CandidateUndead;ExitState=CandidateExit;FightState=CandidateFight;HudState=CandidateHud;IsAR03=(N!=64);Got++;Fresh=true;
   }
   if(DrainBegin)FrameWork.Drain=Now()-DrainBegin;
   if(Warm.Front())return;
   if(Fresh){
    PumpDeferredInit(true);
    TimedOutReset=false;
    if(NextGeneration!=Generation){
     LookProbe.Reset();LookSampleAt=0;ResetEye();
     HintText.Empty();HintShowUntil=0;LastHintKey.Empty();LastAppliedQ=0;
     ArenaMotion.Clear();ResetExitGrid();Entrance.Reset();BloodAt.Reset();BloodDeathAt.Reset();
     ClearNpcBindings();Gate.Reset(Verify,[this](const FString& S){Note(S);});
     Planks.Reset(Verify,[this](const FString& S){Note(S);});
     Tunnel.Reset(Verify,[this](const FString& S){Note(S);});
     Chest.Reset(Verify,[this](const FString& S){Note(S);});
     Coffin.Reset(Verify,[this](const FString& S){Note(S);});
     Undead.Reset(Verify,[this](const FString& S){Note(S);});Combat.Reset();Hud.Reset();Fight.Reset();Impacts.Reset();LastHandKnockback=0.f;
     // Entities reset themselves on the first EN01 of a new generation.
     if(Generation&&!Waiting&&MapId!=NextMap)Scenes[MapId].Show(false);
     if(!Generation||Waiting||MapId!=NextMap){Scenes[NextMap].Show(true);SharpPending=true;}
     Generation=NextGeneration;MapId=NextMap;Waiting=false;
     // Rain traces the roofs before Entities.Tick on the first frame.
     Entities.ActivateSolids(MapId);
     Chain.Reset(MapId,Generation);for(auto& C:ChapterChain)C.Reset(MapId,Generation);
     Smoke.Reset();for(auto& M:ChapterSmoke)M.Reset();Blood.Reset();for(auto& F:Fire)F.Reset();
     if(RigOn)Rig.Reset(Generation);
     ResetSlow();
     Note(FString::Printf(TEXT("AR04 map=%s generation=%u"),Ashen::MapName(MapId),Generation));
     MapShotAt=Now()+1500000000ULL;
    }
    if(HudState.Present){
     Hud.SetState(HudState);Hud.SetWeapon(Fight.IsSwordDrawn()&&!Inventory.KnowsInventory()?TEXT("Krótki miecz"):TEXT(""));
    }
    if(ManualActive()&&FightState.Present){
     Fight.SetDetached((FightState.Flags&2u)!=0);
     Entities.SetFeet(FightState.Feet[2]);
     Fight.SetFeet(FVector(FightState.Feet[0],FightState.Feet[1],FightState.Feet[2]));
    }
    if(RestoreScene){RestoreScene=false;Scenes[MapId].Show(true);SharpPending=true;}
    if(ManualActive()&&MapId)Bursts.Play(MapId,Generation,RecvBursts,Blood,Entities);
    const bool Valid=Apply(B,!IsAR03,NextLookAt);
    if(Valid){
     PlayerDead=HudState.Dead();
     if(SlowOn&&RigOn){
      if(SlowViews.Num()&&int32(LastAppliedQ-SlowViews.Last().Q)<=0)SlowViews.Reset();
      if(SlowViews.Num()>=48)SlowViews.RemoveAt(0);
      SlowViews.Add({LastAppliedQ,Cam->GetActorLocation(),Fight.PlayerFeet(),Cam->GetActorQuat()});
     }
     const bool LookFixed=(uint32(B.Flags)&2u)==0&&(!FightState.Present||(FightState.Flags&2u)==0);
     LookSampleAt=LookEnabled&&LookFixed?NextLookAt:0;
     if(LookSampleAt&&Cam){
      const FRotator At=Cam->GetActorRotation();
      const double Ms=LookProbe.Observe(LookSampleAt,AshenLook::Angles{-At.Pitch,-At.Yaw});
      if(Ms>=0)Note(FString::Printf(TEXT("LOOK mouse_to_source_getpos_ms=%.2f"),Ms));
     }else LookProbe.Reset();
     if(IsAR03)ApplyAR03(Npcs);else ClearNpcBindings(true,int32(uint32(B.Flags)&1u));
     if(Campaign)Gate.Apply(MapId,Generation,GateState.Present&&GateState.Lift!=65535,GateState.Lift,
       GateState.Present&&GateState.Pitch!=65535,GateState.Pitch,Verify,[this](const FString& S){Note(S);});
     // The plugin reports props within 950 units; farther away a missing one is only culled.
     const auto BreakProp=[this,&FightState](const AStaticMeshActor* A){
      if(!ManualActive()||!FightState.Present)return;
      const FVector Feet=FVector(FightState.Feet[0]-1408.f,320.f-FightState.Feet[1],FightState.Feet[2]+416.f)*2.54f;
      const FBox Box=A->GetComponentsBoundingBox(true);
      if(FVector::Dist(Feet,Box.GetCenter())<850.f*2.54f)Entities.Drop(A,
        A->GetStaticMeshComponent()->GetStaticMesh()->GetName()==TEXT("Planks")?FName(TEXT("Plank")):FName(TEXT("Wood")));
     };
     if(Campaign)Planks.Apply(MapId,Generation,PlankState.Present,PlankState.Mask,PlankState.Beam,Verify,[this](const FString& S){Note(S);},BreakProp);
     if(Campaign)Tunnel.Apply(MapId,Generation,TunnelState.Present,TunnelState.Mask,TunnelState.Props,Verify,[this](const FString& S){Note(S);},BreakProp);
     if(Campaign)Chest.Apply(MapId,Generation,ChestState.Present,ChestState.Mask,ChestState.Props,Verify,[this](const FString& S){Note(S);},ManualActive());
     if(Campaign)Coffin.Apply(MapId,Generation,CoffinState.Present,CoffinState.Mask,CoffinState.Props,Verify,[this](const FString& S){Note(S);});
     if(Campaign)Chain.SetCoffinState(CoffinState.Present&&!Coffin.HasChains(),CoffinState.Mask);
     if(Campaign){
      if(UndeadState.Phase>0&&!ManualActive())Undead.Reset(Verify,[this](const FString& S){Note(S);});
      else if(ManualActive())Combat.ApplyTarget(Undead,FCombatTargetData{UndeadState.Present,UndeadState.Id,UndeadState.Serial,UndeadState.X,UndeadState.Y,UndeadState.Z,UndeadState.Yaw,UndeadState.Phase});
      else Undead.Apply(MapId,Generation,UndeadState.Present,UndeadState.Id,UndeadState.Serial,UndeadState.X,UndeadState.Y,UndeadState.Z,UndeadState.Yaw,Verify,[this](const FString& S){Note(S);});
     }
     if(Campaign&&ManualActive()&&FightState.Present){
      Fight.SetFeet(FVector(FightState.Feet[0],FightState.Feet[1],FightState.Feet[2]));
      Fight.SetUndeadTarget(Combat.HasActiveTarget(),Combat.CurrentTargetId(),
       Combat.CurrentTargetSerial(),Combat.CurrentTargetPhase(),
       Combat.CurrentTargetSource(),Combat.CurrentTargetYaw());
      const int32 NewKind=Fight.ObserveEvent(FightState,Generation,Undead);
      if(NewKind==1||NewKind==2)HitFlashUntil=T+250000000ULL;
      if((NewKind==1||NewKind==2)&&(FightState.Flags&4u)&&Cam){
       const FVector HitAt=Game(FightState.Hit[0],FightState.Hit[1],FightState.Hit[2]);
       if(Slow.Active)SlowSpills.Add({Slow.Latest,FightState.Victim,HitAt,NewKind==2});
       else SpillBlood(FightState.Victim,HitAt,NewKind==2);
      }
     }
     if(Campaign)ApplyExitGrid(MapId==0?ExitState:ExitSample{});
     if(Play&&!Last)Note(TEXT("LIVE INPUT"));Last=T;
     SourceState=MapId!=0&&LastFileState==TEXT("paused")?TEXT("paused"):TEXT("playing");
    }
   }
   SceneFx.Tick(Cam,PlayerController.Get(),MapId,Generation,Last&&!Waiting,
    [this](const FString& Scene){return Calls.Tick(Last&&!Waiting,SourceState==TEXT("paused"),Scene);},[this](const FString& S){Note(S);});
   TickSlow();
   UpdateStatus(T);
   WorldCollision.Tick(GameWorld.Get(),Base,MapId,Generation&&!Waiting);
   Move.Tick(WorldCollision,MapId,Generation,WindowFocused&&EyeMode(T)==AshenCamera::EViewSource::Walking&&T<=Last+100000000ULL,T,[this](const FString& S){Note(S);});
   TickEye(Fresh?&B:nullptr,NextLookAt,NextCommand,T);
   UpdatePlayNotes(T);
   Hud.Update(NoteContextOk(T));
   Inventory.Update(NoteContextOk(T));
   if(Campaign)Coffin.Tick();
   if(ManualActive()){
    uint32 RigGuardMask=0;bool RigUndead=false;
    if(RigOn){
     for(int32 I=0;I<NpcActors.Num()&&I<8;I++)
      if(NpcIds[I]>=0&&Rig.IsActive(NpcIds[I],NpcSerials[I]))RigGuardMask|=1u<<I;
     RigUndead=Combat.HasActiveTarget()&&Rig.IsActive(Combat.CurrentTargetId(),Combat.CurrentTargetSerial());
    }
    Fight.SetSuppressed(RigGuardMask,RigUndead);
    Combat.TickNpc(Undead,HintContextOk(T),SourceState==TEXT("film"));
    UStaticMesh *UndeadA=nullptr,*UndeadB=nullptr;
    float UndeadAlpha=0.f;bool UndeadFallback=false;
    Combat.SampleNpcFrames(UndeadA,UndeadB,UndeadAlpha,UndeadFallback);
    Fight.SetUndeadCombatFrame(Combat.HasActiveTarget(),Combat.CurrentTargetId(),
     Combat.CurrentTargetSerial(),Combat.CurrentTargetPhase(),
     Combat.CurrentTargetSource(),Combat.CurrentTargetYaw(),
     UndeadA,UndeadB,UndeadAlpha,UndeadFallback);
    Fight.Tick(NpcActors,Undead,HintContextOk(T),SourceState!=TEXT("paused"));
    // Keep hit knockback strictly in camera-local space alongside HandLocal.
    if(Hands&&Cam&&HandLocalSet){
     const float KickBack=Fight.HandKnockbackCm();
     if(KickBack>0.f||LastHandKnockback>0.f){
      FTransform HandsTransform=HandLocal;
      if(KickBack>0.f)HandsTransform=HandsTransform*FTransform(FVector(-KickBack,0.f,0.f));
      Hands->SetActorTransform(HandsTransform*Cam->GetActorTransform());
      LastHandKnockback=KickBack;
     }
    }
    // Exactly one hands source per frame: FFight clips win while active,
    // otherwise FCombat restores its own frame by actual mesh.
    if(!Fight.IsHandsActive())Combat.TickHands(SourceState!=TEXT("paused"));
    // No clip owns the hands: never leave a stale clip frame (or an empty
    // hand) standing between samples, e.g. right after an impale ends.
    if(!Fight.IsHandsActive()&&!Combat.IsHandsActive()&&Hands&&!ViewAnimation.IsBlending()){
     if(const FPose* RestPose=Poses.FindByPredicate([this](const FPose& P){
      return P.Mesh.IsValid()&&P.Mesh->GetName()==LastHandsPose;}))
      if(Hands->GetStaticMeshComponent()->GetStaticMesh()!=RestPose->Mesh.Get())
       Hands->GetStaticMeshComponent()->SetStaticMesh(RestPose->Mesh.Get());
    }
    // Short optional blends between neighbouring numbered fight/combat
    // frames; incompatible topology falls back to the static frame.
    if((Fight.IsHandsActive()||Combat.IsHandsActive())&&Hands&&!(RigOn&&Rig.IsHandsActive()))
     ViewAnimation.Apply(Hands,Generation,MapId);
    Combat.UpdateMarker(PlayerController.Get(),HintContextOk(T));
   }
   if(!(RigOn&&Rig.IsHandsActive()))ViewAnimation.Tick();
   // A paused Source sends no samples; keep the world as it was behind the menu.
   if(Campaign&&Last&&!TimedOutReset&&T>Last+4000000000ULL&&
      SourceState!=TEXT("paused")&&SourceState!=TEXT("film")){
    TimedOutReset=true;
    ResetExitGrid();
    Gate.Reset(Verify,[this](const FString& S){Note(S);});
    Planks.Reset(Verify,[this](const FString& S){Note(S);});
    Tunnel.Reset(Verify,[this](const FString& S){Note(S);});
    Chest.Reset(Verify,[this](const FString& S){Note(S);});
    Coffin.Reset(Verify,[this](const FString& S){Note(S);});
    Undead.Reset(Verify,[this](const FString& S){Note(S);});Combat.Reset();Fight.Reset();Entities.Reset();Impacts.Reset();LastHandKnockback=0.f;
   }
   Water.Show(Generation&&!Waiting&&MapId==0);for(int32 I:ResidentMaps)if(I)ChapterWater[I-1].Show(Generation&&!Waiting&&MapId==uint32(I));
   Sky.Show(int32(MapId),Generation&&!Waiting&&MapLoaded[MapId]);if(MapLoaded[MapId])Look.Map(int32(MapId));
   if(Cam)Sky.Tick(Cam->GetActorLocation());
   {
    const double SmokeNow=FPlatformTime::Seconds();
    const float SmokeDt=SmokeLast>0.?FMath::Clamp(float(SmokeNow-SmokeLast),0.f,.1f):0.f;SmokeLast=SmokeNow;
    const float SimDt=SourceState==TEXT("paused")?0.f:SmokeDt*GameRate;
    if(MapId!=LastSmokeMap){LastSmokeMap=MapId;Smoke.SetMap(MapId);for(auto& M:ChapterSmoke)M.SetMap(MapId);}
    Smoke.Show(Generation&&!Waiting&&MapId==0);
    if(Cam)Smoke.Tick(SimDt,Cam->GetActorLocation());
    for(int32 I:ResidentMaps)if(I){
     ChapterSmoke[I-1].Show(Generation&&!Waiting&&MapId==uint32(I));
     if(Cam)ChapterSmoke[I-1].Tick(SimDt,Cam->GetActorLocation());
    }
    for(int32 I:ResidentMaps){
     Fire[I].Show(Generation&&!Waiting&&MapId==uint32(I));
     if(Cam)Fire[I].Tick(SimDt,Cam->GetActorLocation());
     LightFx[I].Show(Generation&&!Waiting&&MapId==uint32(I));
     if(Cam)LightFx[I].Tick(SimDt,Cam->GetActorLocation());
    }
    if(Cam)Ashen::FLightLib::Get().Tick(SimDt,Cam->GetActorLocation(),int32(MapId),Generation&&!Waiting&&MapLoaded[MapId]);
    Blood.Show(Generation&&!Waiting&&Ashen::HasFightFx(MapId),MapId);
    if(Cam)Blood.Tick(SimDt,Cam->GetActorLocation());
    if(Cam)Bursts.Tick(SimDt,Cam->GetActorLocation(),Generation&&!Waiting&&MapId!=0,Entities);
    // After the blood: it takes decals off moving props, the marks give them back.
    if(Cam&&RigOn&&ManualActive())Impacts.Tick(SimDt,MapId,Cam->GetActorTransform(),Rig,Blood,Entities,Hands);
    Webs.Tick(SimDt);
    if(Cam)Ambient.Tick(SimDt,Cam->GetActorLocation(),MapId,Generation&&!Waiting);
    if(Cam)Ground.Tick(SimDt,Cam->GetActorLocation(),MapId,Generation&&!Waiting);
    if(Cam)Veg.Tick(SimDt,Cam->GetActorLocation(),int32(MapId),Generation&&!Waiting&&MapLoaded[MapId]);
    if(Cam&&GrassTouch.Enabled()){
     TArray<Ashen::FGrassTouch::FToucher> Touch;
     Touch.Add({Cam->GetActorLocation()-FVector(0,0,165.f),90.f,false});
     if(RigOn)for(const AshenAnim::FTrack& Trk:Rig.Table().Tracks){
      if(!Trk.Used||(Trk.R.Flags&(AshenAnim::kViewModel|AshenAnim::kHidden)))continue;
      const FVector Feet=FVector(Trk.R.Pos[0]-1408.f,320.f-Trk.R.Pos[1],Trk.R.Pos[2]+416.f)*2.54;
      const bool Dead=(Trk.R.Flags&AshenAnim::kDead)!=0;
      Touch.Add({Feet,Dead?125.f:70.f,Dead});
     }
     if(RigOn)for(const auto& R:Rig.Table().Ragdolls)if(R.H.Count>0&&R.Bones[0].Bone>=0)
      Touch.Add({FVector(R.Bones[0].Pos[0]-1408.f,320.f-R.Bones[0].Pos[1],R.Bones[0].Pos[2]+416.f)*2.54,125.f,true});
     FVector CutAt,CutDir;if(Impacts.ConsumeCut(CutAt,CutDir))GrassTouch.Cut(CutAt,CutDir);
     GrassTouch.Tick(SimDt,Cam->GetActorLocation(),Cam->GetActorRotation().Vector(),Touch);
    }
    Ivy.Tick(int32(MapId),Generation&&!Waiting&&MapLoaded[MapId]);
    Trees.Tick(MapId,Generation&&!Waiting);
    Fx.Show(Generation&&!Waiting&&MapId==0);
    if(Cam)Fx.Tick(SimDt,Cam->GetActorLocation(),KeyThere);
    if(Cam)LightBeams.Tick(SimDt,Cam->GetActorLocation(),int32(MapId),Generation&&!Waiting&&MapLoaded[MapId]);
    if(Cam)LowFog.Tick(Cam->GetActorLocation(),int32(MapId),Generation&&!Waiting&&MapLoaded[MapId]);
   }
   if(Campaign&&Generation&&!Waiting&&MapId==0&&SourceState!=TEXT("paused")){Entrance.Tick();Gate.Tick();ArenaMotion.Tick();ExitMotion.Tick();}

   {TArray<FVector> Src;Src.Add(Game(Fight.PlayerFeet().X,Fight.PlayerFeet().Y,Fight.PlayerFeet().Z));for(AStaticMeshActor* A:NpcActors)Src.Add(A&&!A->IsHidden()?A->GetActorLocation():FVector(0,0,-9999));Loose.Tick(Src);}
   if(PropLink.IsOn())PropLink.Tick(PlayerController.Get(),Entities,Base,MapId,Generation,
      WindowFocused&&NoteContextOk(T)&&T<=Last+400000000ULL,[this](const FString& S){Note(S);});
   Entities.Tick(Generation&&!Waiting,[this](const FString& S){Note(S);},MapId);
   TickRig();
   MarkWrite.Service(LastAppliedQ);
   if(FrameMarkAt)AcceptMark(FrameMarkAt);
   Sharpen();
   Menu.SceneProgress(MapId,Generation,Waiting,SharpFrames,SharpPending,SourceState);
   for(const auto& S:Rig.Severs)Blood.Sever(S.Key,S.Stump,S.Out,S.Part,S.PartValid,S.Undead,S.Age);
   Blood.TickBlade(SourceState==TEXT("paused")?0.f:FMath::Min(float(FApp::GetDeltaTime()),.1f)*GameRate);
   if(Cam)Spells.Tick(SourceState==TEXT("paused")?0.f:FMath::Clamp(float(FApp::GetDeltaTime()),0.f,.1f)*GameRate,Cam->GetActorTransform(),Generation,
                      Generation&&!Waiting&&SourceState!=TEXT("film"));
   if(Campaign&&Verify&&MapShotAt&&T>=MapShotAt&&!Waiting&&SourceState==TEXT("playing")&&
      !FScreenshotRequest::IsScreenshotRequested()){
    FScreenshotRequest::RequestScreenshot(Out/FString::Printf(TEXT("map-%u.png"),Generation),false,false);
    MapShotAt=0;
   }
   if(!Play){
    if(Last&&T-Last>4000000000ULL)Finish(TEXT("END"));
    else if(!Last&&T-Start>135000000000ULL)Finish(TEXT("NO_DATA"));
   }
  }else if(Mode==TEXT("shots")){
   ViewAnimation.Tick();
   if(T<Next||FScreenshotRequest::IsScreenshotRequested())return;
   if(Idx==Input.Num()){Finish(TEXT("GALLERY"));return;}
   if(Last==0){Apply(Input[Idx]);Last=T;Next=T+1500000000ULL;return;}
   FString Key=FString::FromInt(Input[Idx].Q);
   FScreenshotRequest::RequestScreenshot(Out/(Key+TEXT(".png")),false,false);Note(Key);
   Idx++;Last=0;Next=T+300000000ULL;
  }else{
   ViewAnimation.Tick();
   int32 Prior=Idx;
   while(Idx<Input.Num()&&Input[Idx].T-Input[0].T<=T-Start)Idx++;
   Got+=Idx-Prior;
   if(Idx>Prior)Apply(Input[Idx-1]);
   if(Idx==Input.Num()&&T-Start>Input.Last().T-Input[0].T+1000000000ULL){
    if(Mode==TEXT("test"))Finish(TEXT("REPLAY"));else {Idx=0;Start=T;}
   }
  }
 }
public:
 virtual void StartupModule() override{
  Pso.Init();
  Mode=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_MODE"));
  Base=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_BASE"));
  Out=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_OUT"));
  Play=Mode==TEXT("live")&&FPlatformMisc::GetEnvironmentVariable(TEXT("RB_PLAY"))==TEXT("1");
  Campaign=Mode==TEXT("live")&&FPlatformMisc::GetEnvironmentVariable(TEXT("RB_CAMPAIGN"))==TEXT("1");
  Verify=(Play||Campaign)&&FPlatformMisc::GetEnvironmentVariable(TEXT("RB_VERIFY"))==TEXT("1");
  ManualL00=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_MANUAL_L00"))==TEXT("1");
  MaterialsReady=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_L00_MATERIALS_READY"))==TEXT("1");
  AnimRequested=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_ANIM"))==TEXT("1");
  DeferL01=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_DEFER_L01"))!=TEXT("0");
  DeferInit=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_DEFER_INIT"))!=TEXT("0");
  if(!Base.IsEmpty()&&!Out.IsEmpty()&&FParse::Param(FCommandLine::Get(),TEXT("game"))){
   if(Mode==TEXT("live")){
    const bool Mixed=SoundPlay.Open(Base,Out),Called=Calls.Open(Base);
    if(Mixed||Called)SoundTap.Sink=[this,Mixed](const AshenSound::Packet& P){if(Mixed)SoundPlay.Push(P);Calls.Push(P);};
    SoundTap.Open(Out);
    Logic.Open(Base,Out);
   }
   TrackFrames=Mode==TEXT("live")&&FPlatformMisc::GetEnvironmentVariable(TEXT("RB_FRAME_TIMING"))!=TEXT("0");
   FrameDetail=TrackFrames&&FPlatformMisc::GetEnvironmentVariable(TEXT("RB_FRAME_DETAIL"))!=TEXT("0");
   Times.Reserve(400000);
   if(TrackFrames){
    GameFrames.Reserve(FrameLimit);BackBuffers.Reserve(FrameLimit);
    FrameEnd=FCoreDelegates::OnEndFrame.AddRaw(this,&FReborn::EndGameFrame);
   }
   Begin=FCoreDelegates::OnBeginFrame.AddRaw(this,&FReborn::Tick);
  }
 }
 virtual void ShutdownModule() override{
  Move.Close([this](const FString& S){Note(S);});WorldCollision.ShutdownMovement();
  PropLink.Close();
  SoundTap.Close();SoundPlay.Close();
  Logic.Close();
  StopFrameCapture();
  SaveFrameTimes();
  Menu.Shutdown();
  Hud.Destroy();
  SceneFx.Destroy();
  Inventory.Destroy();
  Spells.Destroy();
  Combat.Destroy();
  Fight.Destroy();
  ViewAnimation.Reset();
  if(RigOn)Rig.Shutdown();
  if(ReportHandle.IsValid()){ReportHandle->Flush();ReportHandle.Reset();}
  FCoreDelegates::OnBeginFrame.Remove(Begin);
  if(StatusPanel.IsValid()&&GEngine&&GEngine->GameViewport)GEngine->GameViewport->RemoveViewportWidgetContent(StatusPanel.ToSharedRef());
  if(PlayNoteRoot.IsValid()&&GEngine&&GEngine->GameViewport)GEngine->GameViewport->RemoveViewportWidgetContent(PlayNoteRoot.ToSharedRef());
  if(Socket)ISocketSubsystem::Get(PLATFORM_SOCKETSUBSYSTEM)->DestroySocket(Socket);
  Poses.Reset();LookMats.Release();PropTex.Release();Undead.Release();
 }
};
}
using FAshenModule=Ashen::FReborn;
IMPLEMENT_PRIMARY_GAME_MODULE(FAshenModule,Ashen02,"Ashen02");
