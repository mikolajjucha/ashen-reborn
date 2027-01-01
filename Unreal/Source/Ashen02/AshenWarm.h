#pragma once

// A map whose meshes and textures are not in the Zen cache yet takes 6-155 s to
// load for the first time. This prepares it beforehand, in the game's own
// process: its packages are loaded one by one (loading builds the data), with a
// progress bar when the player waits for it and silently behind the main menu.
// Markers per map are the ones of Tools/dev/rozgrzej.sh (Runs/.slots/zen-map).
// RB_AUTO_WARM=0 turns all of it off.

#include "CoreMinimal.h"
#include "AshenMaps.h"
#include "AssetCompilingManager.h"
#include "HAL/FileManager.h"
#include "HAL/IConsoleManager.h"
#include "HAL/PlatformMemory.h"
#include "Misc/FileHelper.h"
#include "Misc/PackageName.h"
#include "Misc/Paths.h"
#include "UnrealClient.h"
#include "UObject/Package.h"
#include "UObject/StrongObjectPtr.h"
#include "UObject/UObjectHash.h"
#include "UObject/UObjectGlobals.h"

namespace Ashen {

class FWarm {
 FString Base,Out,Marks;
 bool Enabled=false,Scanned=false,BootPlanned=false,Fore=false;
 FDateTime Newest[MapCount],Common=FDateTime::MinValue();
 bool Tried[MapCount]={};
 // Maps to prepare before the menu, and the one the background starts with.
 TArray<uint32> Boot;uint32 First=0;
 // The job at hand.
 int32 Job=INDEX_NONE;
 TArray<FString> Packages;int32 Next=0,Failed=0;
 FDateTime Started;double From=0.,Changed=0.,MaxStep=0.,QuietSince=0.,NextState=0.;
 int32 LastNext=-1,LastLeft=-1;float Done=0.f;
 int32 SavedMeshes=-1,SavedTextures=-1;
 bool Shot=false;
 // What was prepared while the player waited: the load that follows takes it
 // from memory. Without this the collection before a change of map drops it.
 TArray<TStrongObjectPtr<UObject>> Kept;

 static FString Env(const TCHAR* Name){return FPlatformMisc::GetEnvironmentVariable(Name);}
 // Map owning a folder of Content or Private; INDEX_NONE: shared by all.
 static int32 Owner(const FString& Folder){
  const int32 Exact=MapNumber(Folder);
  return Exact!=INDEX_NONE?Exact:MapOf(TEXT("/Game/")+Folder);
 }
 static bool Skipped(const FString& Folder){
  return Folder==TEXT("Python")||Folder==TEXT("Developers")||Folder==TEXT("Collections")||
   Folder.StartsWith(TEXT("backup-"))||Folder.StartsWith(TEXT("archiwum-"));
 }
 static void Folders(const FString& Root,TArray<FString>& Names){
  IFileManager::Get().FindFiles(Names,*(Root/TEXT("*")),false,true);
  Names.RemoveAll([](const FString& N){return Skipped(N);});
 }
 // Newest asset of every map and of the shared content, once per run.
 void Scan(){
  if(Scanned)return;
  Scanned=true;
  const double T0=FPlatformTime::Seconds();
  for(auto& T:Newest)T=FDateTime::MinValue();
  const FString Content=FPaths::ConvertRelativePathToFull(FPaths::ProjectContentDir());
  TArray<FString> Names;Folders(Content,Names);
  int32 Files=0;
  for(const FString& Name:Names){
   const int32 Map=Owner(Name);
   FDateTime& Slot=Map==INDEX_NONE?Common:Newest[Map];
   IFileManager::Get().IterateDirectoryStatRecursively(*(Content/Name),[&Slot,&Files](const TCHAR* Path,const FFileStatData& Stat){
    if(!Stat.bIsDirectory&&FStringView(Path).EndsWith(TEXT(".uasset"))){++Files;if(Stat.ModificationTime>Slot)Slot=Stat.ModificationTime;}
    return true;
   });
  }
  UE_LOG(LogTemp,Display,TEXT("Reborn WARM scan_ms=%.1f files=%d"),1000.*(FPlatformTime::Seconds()-T0),Files);
 }
 // Every /Game/ path named in the map's own descriptions.
 static void References(const FString& File,TSet<FString>& Found){
  FString Text;
  if(!FFileHelper::LoadFileToString(Text,*File))return;
  int32 At=0;
  while((At=Text.Find(TEXT("/Game/"),ESearchCase::CaseSensitive,ESearchDir::FromStart,At))!=INDEX_NONE){
   int32 End=At+6;
   while(End<Text.Len()&&(FChar::IsAlnum(Text[End])||Text[End]==TEXT('_')||Text[End]==TEXT('/')||Text[End]==TEXT('-')))++End;
   if(End>At+6&&Text[End-1]!=TEXT('/'))Found.Add(Text.Mid(At,End-At));
   At=End;
  }
 }
 void Collect(uint32 Map){
  TSet<FString> Found;
  const FString Content=FPaths::ConvertRelativePathToFull(FPaths::ProjectContentDir());
  TArray<FString> Names;Folders(Content,Names);
  // A folder with a second pass beside it (X and X2) is no longer loaded.
  for(const FString& Name:Names)if(Owner(Name)==int32(Map)&&!Names.Contains(Name+TEXT("2"))){
   TArray<FString> Files;
   IFileManager::Get().FindFilesRecursive(Files,*(Content/Name),TEXT("*.uasset"),true,false,false);
   for(FString& F:Files){F.RightChopInline(Content.Len());F.RemoveFromStart(TEXT("/"));Found.Add(TEXT("/Game/")+FPaths::ChangeExtension(F,TEXT("")));}
  }
  Folders(Base,Names);
  for(const FString& Name:Names)if(Owner(Name)==int32(Map)){
   TArray<FString> Files;
   IFileManager::Get().FindFilesRecursive(Files,*(Base/Name),TEXT("*.json"),true,false,false);
   for(const FString& F:Files)References(F,Found);
  }
  if(!Map){
   // L00's descriptions lie in the root of Private.
   TArray<FString> Files;IFileManager::Get().FindFiles(Files,*(Base/TEXT("*.json")),true,false);
   for(const FString& F:Files)References(Base/F,Found);
  }
  Packages.Reset();
  for(const FString& P:Found)if(FPackageName::DoesPackageExist(P))Packages.Add(P);
  Packages.Sort();
 }
 // Behind the menu only a few builds at a time, or it stutters.
 void Throttle(bool On){
  static const TCHAR* Names[2]={TEXT("Editor.AsyncStaticMeshCompilationMaxConcurrency"),TEXT("Editor.AsyncTextureCompilationMaxConcurrency")};
  int32* Saved[2]={&SavedMeshes,&SavedTextures};
  for(int32 I=0;I<2;++I)if(IConsoleVariable* V=IConsoleManager::Get().FindConsoleVariable(Names[I])){
   if(On){if(*Saved[I]==-1&&V->GetInt()==-1){*Saved[I]=0;V->Set(2,ECVF_SetByCode);}}
   else if(*Saved[I]==0){*Saved[I]=-1;V->Set(-1,ECVF_SetByCode);}
  }
 }
 void Start(uint32 Map,bool Foreground){
  Scan();
  if(!Foreground)Release();else Stop();   // the player's map goes before the background one
  Job=int32(Map);Fore=Foreground;Next=Failed=0;Done=0.f;LastNext=LastLeft=-1;MaxStep=0.;
  Started=FDateTime::UtcNow();From=Changed=FPlatformTime::Seconds();NextState=0.;
  Collect(Map);
  Throttle(!Foreground);
  UE_LOG(LogTemp,Display,TEXT("Reborn WARM start map=%s assets=%d front=%d list_ms=%.0f"),MapName(Map),Packages.Num(),Foreground?1:0,1000.*(FPlatformTime::Seconds()-From));
 }
 // Leaves the background job; its builds already queued finish by themselves.
 void Stop(){
  if(Job==INDEX_NONE)return;
  UE_LOG(LogTemp,Display,TEXT("Reborn WARM stop map=%s loaded=%d/%d max_step_ms=%.0f"),MapName(uint32(Job)),Next,Packages.Num(),MaxStep);
  Job=INDEX_NONE;Packages.Empty();Throttle(false);
 }
 void State(bool Busy){
  const FString Line=Busy?FString::Printf(TEXT("busy %s %d\n"),MapName(uint32(Job)),int32(Done*100)):FString(TEXT("idle\n"));
  FFileHelper::SaveStringToFile(Line,*(Out/TEXT("warm-state")),FFileHelper::EEncodingOptions::ForceUTF8WithoutBOM);
 }
 void Finish(){
  const uint32 Map=uint32(Job);
  Tried[Map]=true;
  if(!Failed&&Next>=Packages.Num()){
   const FString File=Marks/MapName(Map);
   IFileManager::Get().MakeDirectory(*Marks,true);
   if(FFileHelper::SaveStringToFile(FString(),*File))IFileManager::Get().SetTimeStamp(*File,Started);
  }
  UE_LOG(LogTemp,Display,TEXT("Reborn WARM done map=%s s=%.1f assets=%d loaded=%d failed=%d front=%d max_step_ms=%.0f ram_mb=%.0f"),
   MapName(Map),FPlatformTime::Seconds()-From,Packages.Num(),Next,Failed,Fore?1:0,MaxStep,double(FPlatformMemory::GetStats().UsedPhysical)/1048576.);
  const bool Was=Fore;
  Job=INDEX_NONE;Fore=false;Packages.Empty();Throttle(false);
  // Behind the menu nothing stays in memory; in front the map is loaded next.
  if(Was){Hide();State(false);return;}
  CollectGarbage(GARBAGE_COLLECTION_KEEPFLAGS,true);
  FMemory::Trim();
 }
 // One frame's share of the job. True: it has just ended.
 bool Work(){
  const double T0=FPlatformTime::Seconds();
  FAssetCompilingManager& Builds=FAssetCompilingManager::Get();
  int32 Left=Builds.GetNumRemainingAssets();
  // In front: as much as fits a tenth of a second. Behind the menu: one asset,
  // and only when the builds of the last ones are through.
  while(Next<Packages.Num()&&Left<(Fore?48:2)){
   UPackage* P=LoadPackage(nullptr,*Packages[Next],LOAD_NoWarn|LOAD_Quiet);
   if(!P){++Failed;UE_LOG(LogTemp,Warning,TEXT("Reborn WARM failed %s"),*Packages[Next]);}
   else if(Fore)ForEachObjectWithPackage(P,[this](UObject* O){Kept.Emplace(O);return true;},EGetObjectsFlags::None);
   ++Next;
   Left=Builds.GetNumRemainingAssets();
   if(!Fore||FPlatformTime::Seconds()-T0>.1)break;
  }
  Builds.ProcessAsyncTasks(true);
  Left=Builds.GetNumRemainingAssets();
  const double T=FPlatformTime::Seconds();
  MaxStep=FMath::Max(MaxStep,1000.*(T-T0));
  if(Next!=LastNext||Left!=LastLeft){LastNext=Next;LastLeft=Left;Changed=T;}
  if(Packages.Num())Done=FMath::Max(Done,float(Next-FMath::Min(Next,Left))/Packages.Num());
  // A build that never ends must not hold the player: go on without a marker.
  const bool Stuck=T-Changed>180.;
  if(Stuck)++Failed;
  if((Next>=Packages.Num()&&!Left)||Stuck){Finish();return true;}
  return false;
 }
 FString Message() const{
  return Env(TEXT("RB_LANG"))==TEXT("en")?TEXT("Preparing the map (first time only)"):TEXT("Przygotowuję mapę (tylko za pierwszym razem)");
 }
 void Show(){if(Draw&&Job!=INDEX_NONE)Draw(uint32(Job),Message(),Done);}
 void Hide(){if(Clear)Clear();}
public:
 // Set by the host: the menu's loading screen with this caption and share done.
 TFunction<void(uint32,const FString&,float)> Draw;
 TFunction<void()> Clear;
 bool On() const{return Enabled;}
 void Open(const FString& InBase,const FString& InOut){
  if(Enabled||BootPlanned)return;
  BootPlanned=true;Base=InBase;Out=InOut;
  Marks=Env(TEXT("RB_ZEN_MARKS"));
  // A slot of ue-slot.sh has its own copy of the Zen cache: its markers would
  // lie about the game's one.
  const bool Slot=!Env(TEXT("UE_SLOT_HELD")).IsEmpty();
  // Only a session of the launcher or of play.sh: never renders and tests.
  if(Env(TEXT("RB_AUTO_WARM"))==TEXT("0")||Env(TEXT("RB_SESSION")).IsEmpty()||Env(TEXT("RB_PLAY"))!=TEXT("1")||
     Env(TEXT("RB_VERIFY"))==TEXT("1")||(Slot&&Marks.IsEmpty()))return;
  if(Marks.IsEmpty()){
   const FString Slots=Env(TEXT("UE_SLOT_DIR"));
   Marks=(Slots.IsEmpty()?FPaths::ConvertRelativePathToFull(FPaths::ProjectDir()/TEXT("../Runs/.slots")):Slots)/TEXT("zen-map");
  }
  Enabled=true;
  const int32 Save=MapNumber(Env(TEXT("RB_WARM_SAVE_MAP")));
  First=Save==INDEX_NONE?0:uint32(Save);
  if(Cold(0))Boot.Add(0);
  if(First&&Cold(First))Boot.Add(First);
  State(false);
 }
 // True: the map was not prepared since its content last changed.
 bool Cold(uint32 Map){
  if(!Enabled||!MapReady(Map)||Tried[Map])return false;
  Scan();
  const FDateTime Mark=IFileManager::Get().GetTimeStamp(*(Marks/MapName(Map)));
  return Mark==FDateTime::MinValue()||Newest[Map]>Mark||Common>Mark;
 }
 bool Front() const{return Job!=INDEX_NONE&&Fore;}
 // A map has been loaded: the world holds what it needs.
 void Release(){Kept.Empty();}
 // The player waits for this map.
 void Prepare(uint32 Map){
  if(!Enabled||Front())return;
  Start(Map,true);Show();State(true);
 }
 // Call every frame while Front(). True: the map is prepared.
 bool Step(){
  if(!Front())return true;
  Show();
  if(Work())return true;
  const double T=FPlatformTime::Seconds();
  if(T>=NextState){NextState=T+.5;State(true);}
  // RB_WARM_SHOT=1: one picture of the message, for tests.
  if(!Shot&&Done>.2f&&Env(TEXT("RB_WARM_SHOT"))==TEXT("1")){Shot=true;FScreenshotRequest::RequestScreenshot(Out/TEXT("warm-message.png"),true,false);}
  return false;
 }
 // Before the first scene is built. True: keep waiting.
 bool Booting(){
  if(!Enabled)return false;
  if(Front()&&!Step())return true;
  if(!Boot.Num())return false;
  const uint32 Map=Boot[0];Boot.RemoveAt(0);
  Prepare(Map);
  return true;
 }
 // Every frame. Quiet: the main menu is up and nothing is being started.
 void Background(bool Quiet){
  if(!Enabled||Front())return;
  if(!Quiet){
   QuietSince=0.;
   Stop();return;
  }
  const double T=FPlatformTime::Seconds();
  if(!QuietSince)QuietSince=T;
  if(T-QuietSince<4.)return;
  if(Job!=INDEX_NONE){if(Work())QuietSince=T-3.;return;}
  // The map of the newest save, then the campaign from there on.
  for(int32 I=0;I<MapCount;++I){
   const uint32 Map=(First+I)%MapCount;
   if(Cold(Map)){Start(Map,false);return;}
  }
  QuietSince=T+56.;   // all prepared: look again in a minute
 }
};

}
