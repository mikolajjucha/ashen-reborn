#pragma once

#include "CoreMinimal.h"
#include "Components/ExponentialHeightFogComponent.h"
#include "Components/StaticMeshComponent.h"
#include "Dom/JsonObject.h"
#include "Engine/PostProcessVolume.h"
#include "Engine/StaticMesh.h"
#include "Engine/StaticMeshActor.h"
#include "Engine/World.h"
#include "EngineUtils.h"
#include "HAL/PlatformMisc.h"
#include "Materials/MaterialInstanceDynamic.h"
#include "Misc/FileHelper.h"
#include "Serialization/JsonSerializer.h"
#include "AshenMaps.h"
#include "ProceduralMeshComponent.h"

namespace Ashen {
// How far the original let the player see: env_fog_controller as the game draws
// it (Docs/Oryginal/zasieg-widzenia.md). Straight line from fogstart to full
// cover at fogend, height fog only where the map switched it on.
// Data: Private/Far/far.json (Tools/far_export.py), /Game/SharedMats/M_far_fog.
// RB_FAR_LOOK=0 off, 1 (default) every map except the accepted L00 to L02_B2,
// 2 those five too. RB_FAR_MAX limits the brightness of the fog,
// RB_FAR_STATE="start=2500 end=5500 color=50,50,60" tries a state of the game,
// RB_FAR_DARK=2.1: gain of dark fogs without a clear foreground, 1 = off.
// RB_FAR_CULL=0 keeps props that the fog hides completely.
// RB_HORIZON=0: the 3D skybox as exported. Otherwise Horizon() below gives it depth.
// The game changes its fog while it runs (FG01, Bridge/campaign.py): about one
// second to the new state, at once after a load. RB_FOG_STATE=0 ignores it.
class FFarLook {
public:
 // Fields of Source's fogparams_t which the campaign uses.
 struct FState {
  bool On=false,Blend=false,Height=false;int32 Type=0;
  float Start=0.f,End=0.f,Top=0.f,Bottom=0.f;
  FColor Color=FColor::Black,Second=FColor::Black,Low=FColor::Black;
 };
 // FG01: the fog the game draws right now. Height bit 7: that field was set by
 // an input of the map, so it counts even when it equals the host's.
#pragma pack(push,1)
 struct FPacket {ANSICHAR Magic[4];uint8 On,Blend,Type,Height;float Start,End,Top,Bottom;uint8 Color[4],Second[4],Low[4];};
#pragma pack(pop)
 static_assert(sizeof(FPacket)==36);

private:
 struct FMap {bool Known=false,Sky=false;FState Own,Host;FVector Dir=FVector::ZeroVector;float Max=1.f,Farthest=0.f;};
 TArray<FMap> Maps;
 FState Now;
 // What is drawn: lengths in cm, colours already limited, switches as weights.
 struct FView {
  float On=0.f,Deep=0.f,Blend=0.f,Start=0.f,End=0.f,Top=0.f,Bottom=0.f;
  FLinearColor Tint=FLinearColor::Black,Second=FLinearColor::Black,Low=FLinearColor::Black;
 };
 FView View,Aim;
 bool Moving=false,Used=false;
 double MoveEnd=0.,SnapEnd=0.,LogAt=0.;
 FPacket Sent{},Taken{};
 bool HasSent=false;
 int32 SentMap=INDEX_NONE;uint32 SentGen=0;
 TWeakObjectPtr<APostProcessVolume> Lamps;
 int32 Shown=INDEX_NONE;
 float Cutoff=40000.f;
 TWeakObjectPtr<APostProcessVolume> Volume;
 TWeakObjectPtr<UMaterialInstanceDynamic> Fog;
 TWeakObjectPtr<UExponentialHeightFogComponent> Shared;

 static FString Text(const TCHAR* Name){return FPlatformMisc::GetEnvironmentVariable(Name);}
 static float Setting(const TCHAR* Name,float Default){const FString V=Text(Name);return V.IsEmpty()?Default:FCString::Atof(*V);}
 static FVector Triple(const TSharedPtr<FJsonObject>& O,const TCHAR* Key){
  const TArray<TSharedPtr<FJsonValue>>* V=nullptr;
  return O->TryGetArrayField(Key,V)&&V->Num()==3?FVector((*V)[0]->AsNumber(),(*V)[1]->AsNumber(),(*V)[2]->AsNumber()):FVector::ZeroVector;
 }
 static FColor Colour(const TSharedPtr<FJsonObject>& O,const TCHAR* Key){
  const FVector V=Triple(O,Key);return FColor(uint8(V.X),uint8(V.Y),uint8(V.Z));
 }
 static bool State(const TSharedPtr<FJsonObject>& Row,const TCHAR* Key,FState& S){
  const TSharedPtr<FJsonObject>* Found=nullptr;
  if(!Row->TryGetObjectField(Key,Found))return false;
  const auto& O=*Found;
  auto Number=[&](const TCHAR* K){double D=0.;O->TryGetNumberField(K,D);return float(D);};
  S.On=Number(TEXT("enabled"))>0.f;S.Blend=Number(TEXT("blend"))>0.f;S.Height=Number(TEXT("height"))>0.f;S.Type=int32(Number(TEXT("type")));
  S.Start=Number(TEXT("start"));S.End=Number(TEXT("end"));S.Top=Number(TEXT("height_start"));S.Bottom=Number(TEXT("height_end"));
  S.Color=Colour(O,TEXT("color"));S.Second=Colour(O,TEXT("color2"));S.Low=Colour(O,TEXT("height_color"));
  return true;
 }
 void Read(){
  Maps.SetNum(MapCount);
  FString Json;TSharedPtr<FJsonObject> Root;const TArray<TSharedPtr<FJsonValue>>* Rows=nullptr;
  if(!FFileHelper::LoadFileToString(Json,*(Text(TEXT("RB_BASE"))/TEXT("Far/far.json")),FFileHelper::EHashOptions::None,FILEREAD_Silent)||
     !FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Json),Root)||!Root.IsValid()||!Root->TryGetArrayField(TEXT("maps"),Rows))return;
  for(const auto& Item:*Rows){
   const auto Row=Item->AsObject();
   const int32 I=Row.IsValid()?MapNumber(Row->GetStringField(TEXT("map"))):INDEX_NONE;
   if(I==INDEX_NONE)continue;
   FMap& M=Maps[I];M.Known=true;
   State(Row,TEXT("fog"),M.Own);State(Row,TEXT("host"),M.Host);
   const TSharedPtr<FJsonObject>* Own=nullptr;
   if(Row->TryGetObjectField(TEXT("fog"),Own))M.Dir=(Triple(*Own,TEXT("dir"))*FVector(1,-1,1)).GetSafeNormal();
   double D=0.;if(Row->TryGetNumberField(TEXT("max"),D))M.Max=float(D);
   if(Row->TryGetNumberField(TEXT("end_max"),D))M.Farthest=float(D)*2.54f;
   Row->TryGetBoolField(TEXT("sky_seen"),M.Sky);
  }
 }
 // Bright fog of a dark map: same hue, brightness up to the limit of the map.
 static FLinearColor Lit(const FColor& C,float Max){
  const FLinearColor L=FLinearColor::FromSRGBColor(C);
  const float Now=L.GetLuminance();
  return Now>Max?L*(Max/Now):L;
 }

 // The view of a state. A switched off part keeps its lengths while it fades.
 FView Target(const FState& S) const {
  const float Max=Setting(TEXT("RB_FAR_MAX"),Maps[Shown].Max);
  FView V;
  V.On=S.On&&S.End>S.Start?1.f:0.f;V.Blend=S.Blend?1.f:0.f;
  V.Deep=S.Height&&S.Type==2&&S.Top>S.Bottom?Setting(TEXT("RB_HEIGHT_FOG"),1.f):0.f;
  V.Start=S.Start*2.54f;V.End=S.End*2.54f;V.Top=(S.Top+416.f)*2.54f;V.Bottom=(S.Bottom+416.f)*2.54f;
  // A dark fog which starts at the eye (L08_B 0-1500) covers everything, and our
  // film curve shows its colour at half of what the game put on the screen: a
  // hall with such a fog ended in black. It gets that light back; fogs with a
  // clear foreground or a bright colour stay as they are. The blend is smooth,
  // because the game moves its fogs. RB_FAR_DARK=1 keeps the plain colour.
  const float Near=S.End>0.f?1.f-FMath::SmoothStep(.02f,.1f,S.Start/S.End):0.f;
  auto Seen=[Near](const FLinearColor& C){
   const float Dim=1.f-FMath::SmoothStep(.02f,.05f,C.GetLuminance());
   return C*FMath::Lerp(1.f,FMath::Max(Setting(TEXT("RB_FAR_DARK"),2.1f),1.f),Near*Dim);
  };
  V.Tint=Seen(Lit(S.Color,Max));V.Second=S.Blend?Seen(Lit(S.Second,Max)):V.Tint;V.Low=Lit(S.Low,Max);
  return V;
 }
 void Go(bool Snap){
  Aim=Target(Now);
  const double Time=FPlatformTime::Seconds();
  if(Snap){View=Aim;Moving=false;Apply();}
  else{
   if(Aim.On<=0.f){Aim.Start=View.Start;Aim.End=View.End;}else if(View.On<=0.f){View.Start=Aim.Start;View.End=Aim.End;}
   if(Aim.Deep<=0.f){Aim.Top=View.Top;Aim.Bottom=View.Bottom;}else if(View.Deep<=0.f){View.Top=Aim.Top;View.Bottom=Aim.Bottom;}
   Moving=true;MoveEnd=Time+1.5;
  }
  // The end of L12_C moves the fog ten times a second.
  if(!Snap&&Time<LogAt)return;
  LogAt=Time+.5;
  UE_LOG(LogTemp,Display,TEXT("FarLook %s on=%d %.0f-%.0f color=%s height=%d %.0f..%.0f max=%.3f %s%s"),MapTag(Shown),Aim.On>0.f,Now.Start,Now.End,
    *Now.Color.ToString(),Now.Height&&Now.Type==2,Now.Top,Now.Bottom,Setting(TEXT("RB_FAR_MAX"),Maps[Shown].Max),Used?TEXT("game"):TEXT("map"),Snap?TEXT(""):TEXT(" smooth"));
 }

 void Apply(){
  auto* F=Shared.Get();auto* M=Fog.Get();
  if(!F||!M||Shown==INDEX_NONE)return;
  const bool On=View.On>0.f;
  const float Start=View.Start,End=View.End;
  const FLinearColor Under=(View.Tint+View.Second)*.5f;
  // The engine's fog stays for smoke, flames and glass, and its density feeds
  // the halos of the lamps. Without fog on the map only the halos remain.
  // No map starts with a range under 1500 units; L05_B sends one of a single unit.
  const float Density=On?View.On*.11f*7000.f*2.54f/FMath::Max(End-Start,1500.f*2.54f):.05f;
  const float Near=F->bEnableVolumetricFog?float(F->VolumetricFogDistance):0.f;
  const float Skip=FMath::Max(On?Start:1.e7f,Near);
  F->SetFogDensity(Density);F->SetFogHeightFalloff(.01f);F->SetStartDistance(On?Start:1.e7f);F->SetFogMaxOpacity(1.f);
  F->SetFogInscatteringColor(Under);F->SetFogCutoffDistance(Cutoff);
  auto Set=[&](const TCHAR* K,float V){M->SetScalarParameterValue(K,V);};
  Set(TEXT("Cutoff"),Cutoff);Set(TEXT("Density"),Density);Set(TEXT("Falloff"),1.e-5f);Set(TEXT("Base"),float(F->GetComponentLocation().Z));
  Set(TEXT("Skip"),Skip);Set(TEXT("Start"),Start);Set(TEXT("End"),End);Set(TEXT("On"),View.On);
  Set(TEXT("Blend"),View.Blend);Set(TEXT("Top"),View.Top);Set(TEXT("Bottom"),View.Bottom);Set(TEXT("Deep"),View.Deep);
  M->SetVectorParameterValue(TEXT("Tint"),View.Tint);M->SetVectorParameterValue(TEXT("Second"),View.Second);
  M->SetVectorParameterValue(TEXT("Under"),Under);M->SetVectorParameterValue(TEXT("Low"),View.Low);
  M->SetVectorParameterValue(TEXT("Dir"),FLinearColor(Maps[Shown].Dir));
  // The bounced light of the streets is fogged by its own material: same start
  // as the engine's fog, so that taking that fog off again is exact.
  if(auto* Street=Lamps.Get())for(auto& B:Street->Settings.WeightedBlendables.Array)if(auto* L=Cast<UMaterialInstanceDynamic>(B.Object)){
   L->SetScalarParameterValue(TEXT("FogStart"),FMath::Max(Start,Near));
   L->SetScalarParameterValue(TEXT("FogHalf"),On?1000.f/Density:1.e9f);
  }
 }

 static void Try(FState& S){
  TArray<FString> Parts;Text(TEXT("RB_FAR_STATE")).ParseIntoArrayWS(Parts);
  for(const FString& P:Parts){
   FString K,V;if(!P.Split(TEXT("="),&K,&V))continue;
   TArray<FString> N;V.ParseIntoArray(N,TEXT(","));
   const float X=FCString::Atof(*V);
   const FColor C=N.Num()==3?FColor(uint8(FCString::Atoi(*N[0])),uint8(FCString::Atoi(*N[1])),uint8(FCString::Atoi(*N[2]))):FColor::Black;
   if(K==TEXT("on"))S.On=X>0.f;else if(K==TEXT("start"))S.Start=X;else if(K==TEXT("end"))S.End=X;
   else if(K==TEXT("height"))S.Height=X>0.f;else if(K==TEXT("type"))S.Type=int32(X);
   else if(K==TEXT("top"))S.Top=X;else if(K==TEXT("bottom"))S.Bottom=X;
   else if(K==TEXT("color"))S.Color=C;else if(K==TEXT("low"))S.Low=C;
  }
 }

public:
 // Depth for the 3D skybox of any map. The fog of the sky room is complete at 200 m of
 // apparent distance, so islands, towers and the sea ended in one flat colour.
 // 1. That fog now stops short of full cover at the farthest thing of each section.
 // 2. A room with a sea gets three ranges of land behind its own islands, made of those
 //    same islands, each range paler than the one before, and a band of haze where the
 //    sea meets the sky.
 // Vertices stand at their apparent size round the origin of the Source map; the actor
 // moves with the eye (AshenSky.h), so nothing here can ever cover the map.
 static void Horizon(AActor* Room,const TSharedPtr<FJsonObject>& Info){
  auto* C=Room?Cast<UProceduralMeshComponent>(Room->GetRootComponent()):nullptr;
  if(!C||!Info.IsValid()||Setting(TEXT("RB_HORIZON"),1.f)==0.f)return;
  const TSharedPtr<FJsonObject> *Sky=nullptr,*Map=nullptr;
  if(!Info->TryGetObjectField(TEXT("sky_fog"),Sky)||!Info->TryGetObjectField(TEXT("map_fog"),Map)||
     (*Sky)->GetIntegerField(TEXT("enabled"))==0)return;
  const FVector Centre(-1408.*2.54,320.*2.54,416.*2.54);
  const float Start=(*Sky)->GetNumberField(TEXT("start")),End=(*Sky)->GetNumberField(TEXT("end"));
  // Black sky fog of the nights: the far roofs take the air of the map instead.
  const FLinearColor A=FLinearColor::FromSRGBColor(Colour(*Sky,TEXT("color"))),B=FLinearColor::FromSRGBColor(Colour(*Map,TEXT("color")));
  const FLinearColor Air(FMath::Max(A.R,B.R),FMath::Max(A.G,B.G),FMath::Max(A.B,B.B));
  int32 Water=INDEX_NONE;double Level=0.;
  struct FPart{int32 Section;double Far=0.,Low=1e9,High=-1e9;};
  TArray<FPart> Parts;
  const int32 Count=C->GetNumSections();
  for(int32 S=0;S<Count;S++){
   const auto* Q=C->GetProcMeshSection(S);
   auto* M=Cast<UMaterialInstanceDynamic>(C->GetMaterial(S));
   if(!Q||!M||Q->ProcVertexBuffer.IsEmpty())continue;
   FPart P;P.Section=S;
   for(const auto& V:Q->ProcVertexBuffer){
    P.Far=FMath::Max(P.Far,FVector::Dist2D(V.Position,Centre));
    P.Low=FMath::Min(P.Low,V.Position.Z);P.High=FMath::Max(P.High,V.Position.Z);
   }
   const bool Sea=M->Parent&&M->Parent->GetName()==TEXT("M_SkySea");
   if(Sea){Water=S;Level=P.High;}else Parts.Add(P);
   const float Cover=Sea?.92f:.58f;
   // The player walks up to some 100 m away from the origin of the map.
   P.Far+=9000.;
   M->SetScalarParameterValue(TEXT("FogEnd"),FMath::Max(End,Start+(float(P.Far/2.54)-Start)/Cover));
   M->SetVectorParameterValue(TEXT("FogColor"),Air);
  }
  int32 Ranges=0;
  if(Water!=INDEX_NONE)for(const FPart& P:Parts){
   // Land: whatever stands in the water and is no tower.
   if(P.Low>Level+300.||P.High<Level+200.||P.High>Level+6000.)continue;
   const FProcMeshSection Land=*C->GetProcMeshSection(P.Section);
   auto* Own=Cast<UMaterialInstanceDynamic>(C->GetMaterial(P.Section));
   // The single islands of the model: whole groups would run through one another.
   TMap<FIntVector,int32> Weld;TArray<int32> Root,Corner;
   for(const auto& V:Land.ProcVertexBuffer){
    const FIntVector Key(FMath::RoundToInt32(V.Position.X/2.),FMath::RoundToInt32(V.Position.Y/2.),FMath::RoundToInt32(V.Position.Z/2.));
    int32& I=Weld.FindOrAdd(Key,INDEX_NONE);
    if(I==INDEX_NONE)I=Root.Add(Root.Num());
    Corner.Add(I);
   }
   auto Find=[&Root](int32 I){while(Root[I]!=I)I=Root[I]=Root[Root[I]];return I;};
   for(int32 I=0;I+2<Land.ProcIndexBuffer.Num();I+=3)for(int32 K=1;K<3;K++)
    Root[Find(Corner[Land.ProcIndexBuffer[I+K]])]=Find(Corner[Land.ProcIndexBuffer[I]]);
   struct FIsland{FBox Box=FBox(ForceInit);TArray<int32> Triangles;};
   TMap<int32,FIsland> Found;
   for(int32 I=0;I+2<Land.ProcIndexBuffer.Num();I+=3){
    FIsland& One=Found.FindOrAdd(Find(Corner[Land.ProcIndexBuffer[I]]));
    One.Triangles.Add(I);
    for(int32 K=0;K<3;K++)One.Box+=Land.ProcVertexBuffer[Land.ProcIndexBuffer[I+K]].Position;
   }
   TArray<FIsland> Islands;
   for(auto& F:Found)if(F.Value.Triangles.Num()>=24&&F.Value.Box.Min.Z<Level+300.&&F.Value.Box.GetSize().Z>200.)Islands.Add(MoveTemp(F.Value));
   if(Islands.IsEmpty())continue;
   // Apparent sizes in cm: distance, width and height of one piece, cover of the air.
   static constexpr struct{float Radius,Wide[2],High[2],Cover;int32 Copies;} Layers[]={
    {32500.f,{4000.f,7500.f},{1300.f,2700.f},.60f,15},{38000.f,{9000.f,15000.f},{2600.f,5200.f},.74f,22},{43500.f,{14000.f,22000.f},{4800.f,9500.f},.86f,20}};
   FRandomStream Random(1931);
   for(const auto& L:Layers){
    TArray<FVector> At;TArray<FVector2D> UV,UV2,None;TArray<FLinearColor> Shade;TArray<int32> Indices;
    for(int32 K=0;K<L.Copies;K++){
     const FIsland& One=Islands[Random.RandRange(0,Islands.Num()-1)];
     const FVector Size=One.Box.GetSize(),Middle=One.Box.GetCenter();
     const double Angle=2.*UE_DOUBLE_PI*(K+Random.FRandRange(-.35f,.35f))/L.Copies,Turn=Random.FRandRange(0.f,2.f*UE_PI);
     const double Wide=Random.FRandRange(L.Wide[0],L.Wide[1])/FMath::Max(Size.X,Size.Y),High=Random.FRandRange(L.High[0],L.High[1])/Size.Z;
     const FVector Place(Centre.X+FMath::Cos(Angle)*L.Radius,Centre.Y+FMath::Sin(Angle)*L.Radius,Level);
     for(const int32 T:One.Triangles)for(int32 J=0;J<3;J++){
      const auto& V=Land.ProcVertexBuffer[Land.ProcIndexBuffer[T+J]];
      const FVector D=FVector(V.Position.X-Middle.X,V.Position.Y-Middle.Y,V.Position.Z-Level).RotateAngleAxisRad(Turn,FVector::UpVector);
      Indices.Add(At.Num());
      At.Add(Place+FVector(D.X*Wide,D.Y*Wide,D.Z*High));
      UV.Add(V.UV0);UV2.Add(V.UV1);
      Shade.Add(FLinearColor(V.Color.R/255.f,V.Color.G/255.f,V.Color.B/255.f,V.Color.A/255.f));
     }
    }
    auto* M=UMaterialInstanceDynamic::Create(Own->Parent,Room);
    M->CopyParameterOverrides(Own);
    // The same paleness over the whole range, a little less on its near side.
    M->SetScalarParameterValue(TEXT("FogStart"),0.f);
    M->SetScalarParameterValue(TEXT("FogEnd"),L.Radius/2.54f/L.Cover);
    M->SetVectorParameterValue(TEXT("FogColor"),Air*1.12f);
    const int32 S=C->GetNumSections();
    C->CreateMeshSection_LinearColor(S,At,Indices,TArray<FVector>(),UV,UV2,None,None,Shade,TArray<FProcMeshTangent>(),false,false);
    C->SetMaterial(S,M);Ranges++;
   }
  }
  auto* Haze=Water==INDEX_NONE?nullptr:LoadObject<UMaterialInterface>(nullptr,TEXT("/Game/Veg/M_Haze.M_Haze"),nullptr,LOAD_NoWarn|LOAD_Quiet);
  if(Haze){
   static constexpr struct{float Up,Cover;} Rows[]={{-1200.f,0.f},{0.f,.6f},{1500.f,.72f},{3200.f,.42f},{5600.f,.16f},{9000.f,0.f}};
   constexpr int32 Sides=48,Height=UE_ARRAY_COUNT(Rows);
   TArray<FVector> At;TArray<FLinearColor> Shade;TArray<int32> Indices;TArray<FVector2D> None;
   for(const auto& R:Rows)for(int32 K=0;K<=Sides;K++){
    const double Angle=2.*UE_DOUBLE_PI*K/Sides;
    At.Emplace(Centre.X+FMath::Cos(Angle)*45000.,Centre.Y+FMath::Sin(Angle)*45000.,Level+R.Up);
    Shade.Emplace(Air.R*1.2f,Air.G*1.2f,Air.B*1.2f,R.Cover);
   }
   for(int32 Y=0;Y+1<Height;Y++)for(int32 K=0;K<Sides;K++){
    const int32 I=Y*(Sides+1)+K;
    Indices.Append({I,I+1,I+Sides+2,I,I+Sides+2,I+Sides+1});
   }
   const int32 S=C->GetNumSections();
   C->CreateMeshSection_LinearColor(S,At,Indices,TArray<FVector>(),None,None,None,None,Shade,TArray<FProcMeshTangent>(),false,false);
   C->SetMaterial(S,Haze);
  }
  UE_LOG(LogTemp,Display,TEXT("Horizon sections=%d sea=%d ranges=%d haze=%d"),Count,Water!=INDEX_NONE,Ranges,Haze!=nullptr);
 }
 static bool Owns(int32 Map){
  static const int32 Mode=int32(Setting(TEXT("RB_FAR_LOOK"),1.f));
  return Map>=0&&Map<MapCount&&(Mode>=2||(Mode==1&&Map>4));
 }
 bool Ready(int32 Map){
  if(!Owns(Map))return false;
  if(Maps.IsEmpty())Read();
  return Maps[Map].Known;
 }

 // In place of the exponential fog of AshenSky.h. False: that one stays.
 bool Show(int32 Map,UExponentialHeightFogComponent* F,float Limit,APostProcessVolume* Street){
  if(!F||!Ready(Map)){Hide();return false;}
  if(!Volume.IsValid()){
   auto* Parent=LoadObject<UMaterialInterface>(nullptr,TEXT("/Game/SharedMats/M_far_fog.M_far_fog"),nullptr,LOAD_NoWarn);
   auto* V=Parent?F->GetWorld()->SpawnActor<APostProcessVolume>():nullptr;
   if(!V)return false;
   auto* M=UMaterialInstanceDynamic::Create(Parent,V);
   V->bUnbound=true;V->Settings.WeightedBlendables.Array.Add(FWeightedBlendable(1.f,M));
   Volume=V;Fog=M;
  }
  Volume->bEnabled=true;Shared=F;Cutoff=Limit;Shown=Map;Now=Maps[Map].Own;Try(Now);
  Lamps=Street;Used=false;LogAt=0.;Go(true);
  return true;
 }
 // Another load of the same map: back to its first state, without a passage.
 void Restart(){Now=Maps[Shown].Own;Try(Now);Used=false;Go(true);}
 void Hide(){if(auto* V=Volume.Get())V->bEnabled=false;Shown=INDEX_NONE;}

 // Every accepted sample: FG01 behind it, or null. Used in Tick, after Show.
 void Receive(int32 Map,uint32 Gen,const uint8* Bytes){
  static const bool Use=Setting(TEXT("RB_FOG_STATE"),1.f)!=0.f;
  if(!Use)return;
  if(Map!=SentMap||Gen!=SentGen){SentMap=Map;SentGen=Gen;HasSent=false;if(Used&&Map==Shown)Restart();}
  if(!Bytes)return;
  FPacket P;FMemory::Memcpy(&P,Bytes,sizeof P);
  auto Sane=[](float V){return FMath::IsFinite(V)&&FMath::Abs(V)<=131072.f;};
  if(!Sane(P.Start)||!Sane(P.End)||!Sane(P.Top)||!Sane(P.Bottom)||P.End<=P.Start)return;
  Sent=P;HasSent=true;
 }
 // Values the host's own copy of the map starts with mean "not changed": the
 // original map decides. Cheap when nothing moved.
 void Tick(){
  if(Shown==INDEX_NONE)return;
  const double Time=FPlatformTime::Seconds();
  if(HasSent&&SentMap==Shown&&(!Used||FMemory::Memcmp(&Sent,&Taken,sizeof Sent)!=0)){
   const FPacket& P=Sent;
   const FState &Own=Maps[Shown].Own,&Host=Maps[Shown].Host;
   auto Pick=[](auto New,auto First,auto Original){return New==First?Original:New;};
   auto Rgb=[](const uint8* C){return FColor(C[0],C[1],C[2]);};
   FState S;
   S.On=Pick(P.On!=0,Host.On,Own.On);S.Blend=Pick(P.Blend!=0,Host.Blend,Own.Blend);
   S.Height=P.Height&128?(P.Height&1)!=0:Pick(P.Height!=0,Host.Height,Own.Height);
   S.Type=Pick(int32(P.Type),Host.Type,Own.Type);S.Start=Pick(P.Start,Host.Start,Own.Start);S.End=Pick(P.End,Host.End,Own.End);
   S.Top=Pick(P.Top,Host.Top,Own.Top);S.Bottom=Pick(P.Bottom,Host.Bottom,Own.Bottom);
   S.Color=Pick(Rgb(P.Color),Host.Color,Own.Color);S.Second=Pick(Rgb(P.Second),Host.Second,Own.Second);S.Low=Pick(Rgb(P.Low),Host.Low,Own.Low);
   Try(S);
   // A load restores the fog within the first samples; that is not a change.
   if(!Used)SnapEnd=Time+1.;
   const bool Same=S.On==Now.On&&S.Blend==Now.Blend&&S.Height==Now.Height&&S.Type==Now.Type&&S.Start==Now.Start&&S.End==Now.End&&
     S.Top==Now.Top&&S.Bottom==Now.Bottom&&S.Color==Now.Color&&S.Second==Now.Second&&S.Low==Now.Low;
   Used=true;Taken=Sent;Now=S;
   if(!Same)Go(Time<SnapEnd);
  }
  if(!Moving)return;
  auto* F=Shared.Get();
  const float Step=F?1.f-FMath::Exp(-4.f*FMath::Min(F->GetWorld()->GetDeltaSeconds(),.1f)):1.f;
  if(Time>=MoveEnd){View=Aim;Moving=false;Apply();return;}
  for(float FView::*V:{&FView::On,&FView::Deep,&FView::Start,&FView::End,&FView::Top,&FView::Bottom})View.*V=FMath::Lerp(View.*V,Aim.*V,Step);
  for(FLinearColor FView::*V:{&FView::Tint,&FView::Second,&FView::Low})View.*V=FMath::Lerp(View.*V,Aim.*V,Step);
  // Both colours are equal without the blend, so its switch never shows.
  View.Blend=FMath::Max(View.Blend,Aim.Blend);
  Apply();
 }

 // Props behind full fog are not drawn at all. Only on maps where no sky shows:
 // against a sky even a fully fogged thing is a shape and would pop.
 // RB_FAR_CULL=18 (metres) is a measurement only: small props end there on every
 // map, as the original's fademaxdist had it.
 template<class TBelongs> void Cull(UWorld* W,int32 Map,TBelongs Belongs){
  const float Metres=Setting(TEXT("RB_FAR_CULL"),1.f);
  if(!W||!Ready(Map)||Metres<=0.f)return;
  const FMap& M=Maps[Map];const bool Trial=Metres>1.f;
  if(!Trial&&(!M.Own.On||M.Sky||M.Farthest<=0.f))return;
  const float Limit=Trial?Metres*100.f:M.Farthest;
  int32 Count=0;
  for(TActorIterator<AStaticMeshActor> It(W);It;++It){
   auto* C=It->GetStaticMeshComponent();
   const UStaticMesh* Mesh=C->GetStaticMesh();
   if(!Mesh||!Belongs(Mesh->GetPathName())||(Trial&&C->Bounds.SphereRadius>400.f))continue;
   // Measured from the middle of the bounds, so the near side may stand closer.
   C->SetCullDistance(Limit+C->Bounds.SphereRadius);Count++;
  }
  UE_LOG(LogTemp,Display,TEXT("FarLook %s cull=%d at %.0f m"),MapTag(Map),Count,Limit/100.f);
 }
};
}
