#pragma once
// RB_UE_SOUND=1: UE plays the game's sound from SD01 (AshenMix.h) and Source runs
// at volume 0. Off by default. The mix is added to UE's main submix on the audio
// thread, so neither a stall of Source nor of the game thread interrupts it.
// RB_UE_SCAPES=0 leaves soundscapes to Source events, RB_UE_SOUND_WALLS=0 turns
// off damping behind walls, RB_UE_SOUND_REC=1 writes $RB_OUT/ue-mix.wav.
#include "AshenMix.h"
#include "AudioDevice.h"
#include "CoreMinimal.h"
#include "Engine/Engine.h"
#include "HAL/PlatformMisc.h"
#include "HAL/Runnable.h"
#include "HAL/RunnableThread.h"
#include "ISubmixBufferListener.h"
#include "Misc/Paths.h"
#include "Sound/SoundSubmix.h"

namespace Ashen {
class FSoundPlay {
 class FOut final : public ISubmixBufferListener {
  FString Name=TEXT("AshenMix");
 public:
  AshenMix::Mixer Mix;
  virtual void OnNewSubmixBuffer(const USoundSubmix*,float* Data,int32 Samples,int32 Channels,const int32 Rate,double) override{
   if(Channels>0)Mix.Render(Data,Samples/Channels,Channels,Rate,FPlatformTime::Seconds());
  }
  virtual bool IsRenderingAudio() const override{return true;}
  virtual const FString& GetListenerName() const override{return Name;}
 };
 class FLoader final : public FRunnable {
  AshenMix::Mixer& Mix;
  std::atomic<bool> Quit{false};
 public:
  explicit FLoader(AshenMix::Mixer& M):Mix(M){}
  virtual uint32 Run() override{
   while(!Quit){Mix.Work(FPlatformTime::Seconds());FPlatformProcess::Sleep(.01f);}
   return 0;
  }
  virtual void Stop() override{Quit=true;}
 };
 TSharedPtr<FOut,ESPMode::ThreadSafe> Out;
 TUniquePtr<FLoader> Loader;
 TUniquePtr<FRunnableThread> Thread;
 Audio::FDeviceId Device=INDEX_NONE;
 const TCHAR* Map=nullptr;
 float Volume=1.f;
 bool Warned=false;

 static FString Env(const TCHAR* Name){return FPlatformMisc::GetEnvironmentVariable(Name);}
public:
 bool IsOpen() const{return Out.IsValid();}
 void Push(const AshenSound::Packet& P){Out->Mix.Push(P,FPlatformTime::Seconds());}
 // Before the SD01 receiver starts.
 bool Open(const FString& Base,const FString& Run){
  if(Env(TEXT("RB_UE_SOUND"))!=TEXT("1"))return false;
  const TSharedPtr<FOut,ESPMode::ThreadSafe> New=MakeShared<FOut,ESPMode::ThreadSafe>();
  AshenMix::Mixer& M=New->Mix;
  M.UseScapes=Env(TEXT("RB_UE_SCAPES"))!=TEXT("0");
  M.UseWalls=Env(TEXT("RB_UE_SOUND_WALLS"))!=TEXT("0");
  M.Log=[](const std::string& S){UE_LOG(LogTemp,Display,TEXT("Reborn SOUND %s"),UTF8_TO_TCHAR(S.c_str()));};
  const FString Tape=Env(TEXT("RB_UE_SOUND_REC"))==TEXT("1")?Run/TEXT("ue-mix.wav"):FString();
  if(!M.Open(TCHAR_TO_UTF8(*(Base/TEXT("Sound"))),TCHAR_TO_UTF8(*(Env(TEXT("RB_HOST"))/TEXT("game"))),TCHAR_TO_UTF8(*Tape))){
   UE_LOG(LogTemp,Error,TEXT("Reborn SOUND no Private/Sound/index.txt; run Tools/sound_export.py"));
   return false;
  }
  if(const FString V=Env(TEXT("RB_VOLUME"));!V.IsEmpty())Volume=FMath::Clamp(FCString::Atof(*V),0.f,1.f);
  M.Gain=0.f;
  Out=New;
  Loader=MakeUnique<FLoader>(M);
  Thread.Reset(FRunnableThread::Create(Loader.Get(),TEXT("AshenSound"),0,TPri_AboveNormal));
  UE_LOG(LogTemp,Display,TEXT("Reborn SOUND files=%d soundscapes=%d volume=%.2f"),int32(M.Files.Count()),int32(M.ScapeCount()),Volume);
  return true;
 }
 // Game thread, every frame. InMap: null before the first game sample.
 void Tick(const TCHAR* InMap,bool Paused,bool Silent){
  if(!Out)return;
  FAudioDevice* D=GEngine?GEngine->GetMainAudioDeviceRaw():nullptr;
  if(!D&&!Warned){Warned=true;UE_LOG(LogTemp,Warning,TEXT("Reborn SOUND no audio device"));}
  if(D&&D->DeviceID!=Device){
   Device=D->DeviceID;
   D->RegisterSubmixBufferListener(Out.ToSharedRef(),D->GetMainSubmixObject());
   UE_LOG(LogTemp,Display,TEXT("Reborn SOUND device=%u rate=%d"),Device,int32(D->GetSampleRate()));
  }
  AshenMix::Mixer& M=Out->Mix;
  M.Paused=Paused;
  M.Gain=Silent?0.f:Volume;
  if(InMap!=Map){Map=InMap;M.SetMap(InMap?TCHAR_TO_UTF8(*FString(InMap).ToLower()):"");}
 }
 // After the SD01 receiver stopped.
 void Close(){
  if(!Out)return;
  if(Thread){Thread->Kill(true);Thread.Reset();Loader.Reset();}
  if(FAudioDevice* D=GEngine?GEngine->GetMainAudioDeviceRaw():nullptr;D&&D->DeviceID==Device)
   D->UnregisterSubmixBufferListener(Out.ToSharedRef(),D->GetMainSubmixObject());
  UE_LOG(LogTemp,Display,TEXT("Reborn SOUND %s"),UTF8_TO_TCHAR(Out->Mix.Report().c_str()));
  Out.Reset(); // the audio thread may still hold the last reference; the recording ends with it
 }
};
}
