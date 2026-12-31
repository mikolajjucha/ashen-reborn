#pragma once

// Original films and menu music from files made by Tools/film_export.py:
// $RB_BASE/Film/<name>.{mjpg,idx,wav} and $RB_BASE/Music/menu.wav. Without the
// files every call fails quietly and the game behaves as before.
// Sound needs an audio device: ./ashen drops -NoSound for the menu launcher.

#include "Components/AudioComponent.h"
#include "Engine/Engine.h"
#include "Engine/GameViewportClient.h"
#include "Engine/Texture2D.h"
#include "Framework/Application/SlateApplication.h"
#include "HAL/PlatformFileManager.h"
#include "ImageCore.h"
#include "ImageUtils.h"
#include "Kismet/GameplayStatics.h"
#include "Misc/FileHelper.h"
#include "Misc/Paths.h"
#include "Sound/SoundWaveProcedural.h"
#include "Styling/CoreStyle.h"
#include "Styling/SlateBrush.h"
#include "UObject/StrongObjectPtr.h"
#include "Widgets/Images/SImage.h"
#include "Widgets/Layout/SBorder.h"
#include "Widgets/Layout/SBox.h"
#include "Widgets/Layout/SScaleBox.h"
#include "Widgets/SCompoundWidget.h"
#include "Widgets/SOverlay.h"

// One PCM stream, played once or in a loop.
class FAshenSound {
 TStrongObjectPtr<USoundWaveProcedural> Wave;
 TStrongObjectPtr<UAudioComponent> Voice;
 TArray<uint8> Pcm;
 bool Loop=false;
 int32 Queued=0;
public:
 static bool ReadWav(const FString& Path,int32& Rate,int32& Channels,TArray<uint8>& Out){
  TArray<uint8> Raw;
  if(!FPaths::FileExists(Path)||!FFileHelper::LoadFileToArray(Raw,*Path)||Raw.Num()<44)return false;
  auto U32=[&Raw](int64 At){return uint32(Raw[At])|uint32(Raw[At+1])<<8|uint32(Raw[At+2])<<16|uint32(Raw[At+3])<<24;};
  int32 Bits=0;
  for(int64 At=12;At+8<=Raw.Num();){
   const int64 Size=FMath::Min<int64>(U32(At+4),Raw.Num()-At-8);
   if(!FMemory::Memcmp(&Raw[At],"fmt ",4)&&Size>=16){
    Channels=Raw[At+10];Rate=int32(U32(At+12));Bits=Raw[At+22];
   }else if(!FMemory::Memcmp(&Raw[At],"data",4)&&Bits==16&&Channels>0&&Rate>0){
    Out=TArray<uint8>(&Raw[At+8],int32(Size-Size%(2*Channels)));return Out.Num()>0;
   }
   At+=8+Size+(Size&1);
  }
  return false;
 }
 bool Play(UWorld* World,const FString& Path,float Volume,bool InLoop){
  Stop();
  int32 Rate=0,Channels=0;
  if(!World||!World->GetAudioDeviceRaw()||!ReadWav(Path,Rate,Channels,Pcm))return false;
  Wave=TStrongObjectPtr<USoundWaveProcedural>(NewObject<USoundWaveProcedural>());
  Wave->SetSampleRate(Rate);Wave->NumChannels=Channels;
  Wave->Duration=INDEFINITELY_LOOPING_DURATION;
  Wave->SoundGroup=SOUNDGROUP_Default;
  Wave->VirtualizationMode=EVirtualizationMode::PlayWhenSilent;
  Loop=InLoop;Queued=Pcm.Num();
  Wave->QueueAudio(Pcm.GetData(),Pcm.Num());
  if(!Loop)Pcm.Empty(); // QueueAudio owns its copy; only loops need the source buffer.
  UAudioComponent* C=UGameplayStatics::CreateSound2D(World,Wave.Get(),1.f,1.f,0.f,nullptr,true,false);
  if(!C){Stop();return false;}
  Voice=TStrongObjectPtr<UAudioComponent>(C);
  C->bIsUISound=true;
  C->SetVolumeMultiplier(FMath::Max(Volume,.001f));
  C->Play();
  return true;
 }
 bool Active() const{return Voice.IsValid();}
 bool Playing() const{return Voice.IsValid()&&Voice->IsPlaying();}
 // Bytes the mixer has taken so far; proof that the device really pulls audio.
 int32 Consumed() const{return Wave.IsValid()?Queued-Wave->GetAvailableAudioByteCount():0;}
 void Volume(float V){if(Voice.IsValid())Voice->SetVolumeMultiplier(FMath::Max(V,.001f));}
 void Tick(){
  if(Loop&&Wave.IsValid()&&Wave->GetAvailableAudioByteCount()<Pcm.Num()/2){
   Queued+=Pcm.Num();Wave->QueueAudio(Pcm.GetData(),Pcm.Num());
  }
 }
 void Stop(){
  if(Voice.IsValid())Voice->Stop();
  Voice.Reset();Wave.Reset();Pcm.Empty();Loop=false;
 }
};

// Menu music: the original Menu.wav (menu_3d, soundscape Menu_Zic, volume 0.5).
class FAshenMusic {
 FAshenSound Sound;
 float Level=0.f;
 double Last=0.,Retry=0.,Report=0.;
public:
 // Call every frame. Want: the main menu is on the screen. Percent: setting.
 void Tick(UWorld* World,const FString& Base,bool Want,int32 Percent){
  const double T=FPlatformTime::Seconds();
  const float Step=Last?FMath::Min(float(T-Last),.1f):0.f;Last=T;
  Want=Want&&Percent>0&&FPlatformMisc::GetEnvironmentVariable(TEXT("RB_MENU_MUSIC"))!=TEXT("0");
  if(Want&&!Sound.Active()&&T>=Retry){
   Level=0.f;Retry=T+5.;
   const bool Ok=Sound.Play(World,Base/TEXT("Music/menu.wav"),0.f,true);
   UE_LOG(LogTemp,Display,TEXT("Reborn MUSIC menu audio=%s"),Ok?TEXT("open"):TEXT("failed"));
   Report=Ok?T+2.:0.;
  }
  if(!Sound.Active())return;
  Level=Want?FMath::Min(1.f,Level+Step/1.5f):FMath::Max(0.f,Level-Step/.8f);
  if(!Want&&Level<=0.f){Sound.Stop();Retry=0.;UE_LOG(LogTemp,Display,TEXT("Reborn MUSIC menu stop"));return;}
  Sound.Volume(Level*.5f*float(Percent)/100.f);
  Sound.Tick();
  if(Report&&T>=Report){
   Report=0.;
   UE_LOG(LogTemp,Display,TEXT("Reborn MUSIC menu playing=%d consumed=%d"),int32(Sound.Playing()),Sound.Consumed());
  }
 }
 void Stop(){Sound.Stop();}
};

// Takes the keys while a film with its own sound plays.
class SAshenFilmRoot : public SCompoundWidget {
public:
 SLATE_BEGIN_ARGS(SAshenFilmRoot){}
  SLATE_EVENT(FSimpleDelegate,OnSkip)
  SLATE_EVENT(FSimpleDelegate,OnQuit)
  SLATE_DEFAULT_SLOT(FArguments,Content)
 SLATE_END_ARGS()
 void Construct(const FArguments& Args){Skip=Args._OnSkip;Quit=Args._OnQuit;ChildSlot[Args._Content.Widget];}
 virtual bool SupportsKeyboardFocus() const override{return true;}
 virtual FReply OnKeyDown(const FGeometry&,const FKeyEvent& E) override{
  if(!E.IsRepeat()){
   const FKey Key=E.GetKey();
   if(Key==EKeys::Escape||Key==EKeys::SpaceBar||Key==EKeys::Enter)Skip.ExecuteIfBound();
   else if(Key==EKeys::F10)Quit.ExecuteIfBound();
  }
  return FReply::Handled();
 }
 virtual FReply OnMouseButtonDown(const FGeometry&,const FPointerEvent&) override{
  Skip.ExecuteIfBound();
  return FReply::Handled().SetUserFocus(AsShared(),EFocusCause::Mouse);
 }
private:
 FSimpleDelegate Skip,Quit;
};

// Full screen film: fade to black, picture with kept proportions, fade out.
class FAshenFilm {
 enum class EStage : uint8 {Idle,Black,Show,Out,Clear};
 static constexpr float BlackTime=.35f,InTime=.4f,OutTime=.4f,ClearTime=.4f;
 EStage Stage=EStage::Idle;
 TSharedPtr<SWidget> Root;
 TSharedPtr<SAshenFilmRoot> Focus;
 TSharedPtr<SBorder> Back;
 TSharedPtr<SImage> Picture;
 FSlateBrush Brush;
 TStrongObjectPtr<UTexture2D> Texture;
 TUniquePtr<IFileHandle> Video;
 TArray<int64> Offsets;
 TArray<uint8> Packet;
 TWeakObjectPtr<UWorld> World;
 FAshenSound Sound;
 FString Name,SoundPath;
 float Fps=25.f,Alpha=0.f,Volume=1.f;
 double Clock=0.,Started=0.,StageAt=0.,Report=0.;
 int32 Frame=-1,Shown=0;
 bool Muted=false,SkipAsked=false,QuitAsked=false;

 static double NowSec(){return FPlatformTime::Seconds();}
 void Enter(EStage Next){Stage=Next;StageAt=NowSec();}
 void Decode(int32 Index){
  const int64 Size=Offsets[Index+1]-Offsets[Index];
  if(Size<=0||Size>8<<20)return;
  Packet.SetNumUninitialized(int32(Size));
  if(!Video->Seek(Offsets[Index])||!Video->Read(Packet.GetData(),Size))return;
  FImage Image;
  if(!FImageUtils::DecompressImage(Packet.GetData(),Size,Image))return;
  Image.ChangeFormat(ERawImageFormat::BGRA8,EGammaSpace::sRGB);
  if(!Texture.IsValid()||Texture->GetSizeX()!=Image.SizeX||Texture->GetSizeY()!=Image.SizeY){
   UTexture2D* New=UTexture2D::CreateTransient(Image.SizeX,Image.SizeY,PF_B8G8R8A8);
   if(!New)return;
   New->SRGB=true;New->UpdateResource();
   Texture=TStrongObjectPtr<UTexture2D>(New);
   Brush.SetResourceObject(New);
   Brush.ImageSize=FVector2D(Image.SizeX,Image.SizeY);
   Brush.DrawAs=ESlateBrushDrawType::Image;
   if(Picture)Picture->SetImage(&Brush);
  }
  const int32 Bytes=Image.SizeX*Image.SizeY*4;
  uint8* Copy=static_cast<uint8*>(FMemory::Malloc(Bytes));
  FMemory::Memcpy(Copy,Image.RawData.GetData(),Bytes);
  const FUpdateTextureRegion2D* Region=new FUpdateTextureRegion2D(0,0,0,0,Image.SizeX,Image.SizeY);
  Texture->UpdateTextureRegions(0,1,Region,Image.SizeX*4,4,Copy,
   [](uint8* Data,const FUpdateTextureRegion2D* R){FMemory::Free(Data);delete R;});
  ++Shown;
 }
 void Remove(){
  Sound.Stop();Video.Reset();Offsets.Empty();
  if(Root&&GEngine&&GEngine->GameViewport)GEngine->GameViewport->RemoveViewportWidgetContent(Root.ToSharedRef());
  Root.Reset();Focus.Reset();Back.Reset();Picture.Reset();Texture.Reset();
  Stage=EStage::Idle;
  if(FSlateApplication::IsInitialized())FSlateApplication::Get().SetAllUserFocusToGameViewport();
 }
 void Finish(const TCHAR* Why){
  if(Stage==EStage::Idle||Stage==EStage::Out||Stage==EStage::Clear)return;
  UE_LOG(LogTemp,Display,TEXT("Reborn FILM end name=%s reason=%s seconds=%.1f frames_shown=%d audio_bytes=%d"),
   *Name,Why,Started?NowSec()-Started:0.,Shown,Sound.Consumed());
  Enter(EStage::Out);
 }

public:
 // A film not yet gone: the menu behind it must wait.
 bool Busy() const{return Stage==EStage::Black||Stage==EStage::Show||Stage==EStage::Out;}
 bool Active() const{return Stage!=EStage::Idle;}
 bool OwnsInput() const{return Busy()&&!Muted;}
 bool IsMuted() const{return Muted;}
 bool TakeQuit(){const bool Q=QuitAsked;QuitAsked=false;return Q;}
 // Muted: Source plays the same film and its sound; only the picture is shown.
 bool Play(UWorld* InWorld,const FString& Base,const FString& InName,bool InMuted,int32 Z=300){
  Remove();
  Name=InName.ToLower();Muted=InMuted;World=InWorld;
  for(const TCHAR C:Name)if(!FChar::IsAlnum(C)&&C!=TEXT('_'))return false;
  if(Name.IsEmpty()||!InWorld||!GEngine||!GEngine->GameViewport)return false;
  const FString Stem=Base/TEXT("Film")/Name;
  TArray<FString> Lines;
  if(!FPaths::FileExists(Stem+TEXT(".idx"))||!FFileHelper::LoadFileToStringArray(Lines,*(Stem+TEXT(".idx")))||Lines.Num()<3){
   UE_LOG(LogTemp,Display,TEXT("Reborn FILM missing name=%s"),*Name);return false;
  }
  Fps=FCString::Atof(*Lines[0]);
  Offsets.Reset();
  for(int32 I=1;I<Lines.Num();++I)if(!Lines[I].IsEmpty())Offsets.Add(FCString::Atoi64(*Lines[I]));
  Video.Reset(FPlatformFileManager::Get().GetPlatformFile().OpenRead(*(Stem+TEXT(".mjpg"))));
  if(!Video||Offsets.Num()<2||Fps<1.f){Video.Reset();return false;}
  SoundPath=Stem+TEXT(".wav");
  Frame=-1;Shown=0;Alpha=0.f;Started=0.;Report=0.;SkipAsked=false;QuitAsked=false;
  Brush=FSlateBrush();Brush.DrawAs=ESlateBrushDrawType::NoDrawType;
  TSharedRef<SWidget> Page=SNew(SOverlay)
   +SOverlay::Slot()[SAssignNew(Back,SBorder).BorderImage(FCoreStyle::Get().GetBrush("WhiteBrush"))
     .BorderBackgroundColor(FLinearColor::Black).Padding(0)[SNew(SBox)]]
   +SOverlay::Slot()[SNew(SScaleBox).Stretch(EStretch::ScaleToFit)[SAssignNew(Picture,SImage).Image(&Brush)]];
  Back->SetRenderOpacity(0.f);Picture->SetRenderOpacity(0.f);
  if(Muted){
   Page->SetVisibility(EVisibility::HitTestInvisible);Root=Page;
  }else{
   SAssignNew(Focus,SAshenFilmRoot)
    .OnSkip_Lambda([this](){SkipAsked=true;})
    .OnQuit_Lambda([this](){QuitAsked=SkipAsked=true;})
    [Page];
   Root=Focus;
  }
  GEngine->GameViewport->AddViewportWidgetContent(Root.ToSharedRef(),Z);
  Enter(EStage::Black);
  UE_LOG(LogTemp,Display,TEXT("Reborn FILM play name=%s frames=%d fps=%g muted=%d"),*Name,Offsets.Num()-1,Fps,int32(Muted));
  return true;
 }
 // Source finished (or left) its film.
 void End(){Finish(TEXT("source"));}
 void Hide(bool Hidden){
  if(Root&&Muted)Root->SetVisibility(Hidden?EVisibility::Collapsed:EVisibility::HitTestInvisible);
 }
 void Tick(){
  if(Stage==EStage::Idle)return;
  const double T=NowSec(),In=T-StageAt;
  if(!World.IsValid()){Remove();return;}
  if(OwnsInput()&&Focus&&FSlateApplication::IsInitialized()&&FSlateApplication::Get().IsActive()&&!Focus->HasKeyboardFocus())
   FSlateApplication::Get().SetKeyboardFocus(Focus,EFocusCause::SetDirectly);
  if(Stage==EStage::Black){
   Back->SetRenderOpacity(FMath::Min(1.f,float(In)/BlackTime));
   // A press that started the film must not skip it.
   SkipAsked=QuitAsked;
   if(In<BlackTime)return;
   Back->SetRenderOpacity(1.f);
   bool Audio=false;
   if(!Muted)Audio=Sound.Play(World.Get(),SoundPath,Volume,false);
   Started=T;Clock=T+(Audio?.05:0.);Report=Audio?T+2.:0.;
   if(!Muted)UE_LOG(LogTemp,Display,TEXT("Reborn FILM audio=%s name=%s"),Audio?TEXT("open"):TEXT("failed"),*Name);
   Enter(EStage::Show);
  }else if(Stage==EStage::Show){
   if(Report&&T>=Report){
    Report=0.;
    UE_LOG(LogTemp,Display,TEXT("Reborn FILM audio playing=%d consumed=%d"),int32(Sound.Playing()),Sound.Consumed());
   }
   const int32 Count=Offsets.Num()-1,Next=FMath::Max(0,int32((T-Clock)*Fps));
   if(SkipAsked&&T-Started>.5){Finish(TEXT("skip"));return;}
   SkipAsked=QuitAsked;
   if(Next>=Count){Finish(TEXT("done"));return;}
   if(Next!=Frame){Frame=Next;Decode(Frame);}
   Alpha=FMath::Min(1.f,float(In)/InTime);
   Picture->SetRenderOpacity(Texture.IsValid()?Alpha:0.f);
  }else if(Stage==EStage::Out){
   const float Left=FMath::Max(0.f,1.f-float(In)/OutTime);
   Picture->SetRenderOpacity(Alpha*Left);Sound.Volume(Volume*Left);
   if(In<OutTime)return;
   Sound.Stop();Video.Reset();
   if(!Muted&&FSlateApplication::IsInitialized())FSlateApplication::Get().SetAllUserFocusToGameViewport();
   if(Root)Root->SetVisibility(EVisibility::HitTestInvisible);
   Enter(EStage::Clear);
  }else{
   Root->SetRenderOpacity(FMath::Max(0.f,1.f-float(In)/ClearTime));
   if(In>=ClearTime)Remove();
  }
 }
 void Stop(){if(Stage!=EStage::Idle)Remove();}
 // Same as a skip key; used by the menu's test input.
 void Skip(){if(OwnsInput())SkipAsked=true;}
};
