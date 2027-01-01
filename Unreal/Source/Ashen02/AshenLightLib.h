#pragma once

#include "CoreMinimal.h"
#include "AshenMaps.h"
#include "RenderUtils.h"
#include "Components/PointLightComponent.h"
#include "Components/SpotLightComponent.h"
#include "Components/StaticMeshComponent.h"
#include "Dom/JsonObject.h"
#include "Engine/PointLight.h"
#include "Engine/StaticMesh.h"
#include "Engine/StaticMeshActor.h"
#include "Engine/SpotLight.h"
#include "Engine/World.h"
#include "EngineUtils.h"
#include "HAL/IConsoleManager.h"
#include "HAL/PlatformMisc.h"
#include "Misc/FileHelper.h"
#include "Misc/PackageName.h"
#include "Misc/Paths.h"
#include "Serialization/JsonSerializer.h"

namespace Ashen {

// Shared patterns of light, fire, smoke and environment. The values are in
// Unreal/Config/LightLib/patterns.json; Private/<Tag>Lights/lib.json, written by
// Tools/light_lib.py, names the pattern of every light and effect of a map.
// A new map is data only. Maps in "frozen" keep their own accepted values.
// RB_LIGHTLIB=0 switches the library off, RB_LIGHTLIB=all also tries it on the
// frozen maps. No file or a broken one: the map loads the way it did before.
class FLightLib {
 using FObject=TSharedPtr<FJsonObject>;
 using FValues=TArray<TSharedPtr<FJsonValue>>;
 struct FLamp {
  TWeakObjectPtr<UPointLightComponent> Comp;
  FVector At=FVector::ZeroVector;
  float Cd=0.f,Reach=0.f,Cull=0.f,Flicker=0.f,Phase=0.f,Source=0.f,Soft=0.f,Fog=0.f;
  bool Shadow=false,On=true,Shaded=false;
 };
 struct FMapLib {
  bool Tried=false;
  FObject Root,Class;
  TArray<FLamp> Lamps;
  FVector ToSun=FVector::ZeroVector;
 };
 FMapLib Libs[MapCount];
 struct FThing {TWeakObjectPtr<UStaticMeshComponent> Body;TWeakObjectPtr<UPointLightComponent> Lights[2];FVector Centre=FVector::ZeroVector;float R=0.f;};
 struct FHung {TArray<FThing> Things;TArray<TWeakObjectPtr<UPointLightComponent>> Lamps;};
 FHung Hung[MapCount];
 double HangAt=0.;
 float SunLack[MapCount]={};
 bool HasSun[MapCount]={};
 struct FPane {FVector At=FVector::ZeroVector,Colour=FVector::OneVector;float Size=1.f;};
 struct FGlow {TWeakObjectPtr<UPointLightComponent> Comp;int32 Pane=-1;float Share=0.f;};
 TArray<FPane> Panes;TArray<FGlow> Glows;
 int32 PaneMap=INDEX_NONE;
 static float HangLevel(){
  static const FString V=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_HANG_LIGHT"));
  return V.IsEmpty()?1.f:FCString::Atof(*V);
 }
 // Free distance (cm) of the lamps next to a wall, after Clear() moved them.
 TMap<TWeakObjectPtr<UPointLightComponent>,float> Room;
 bool Frozen[MapCount]={};
 FObject Patterns;
 FString Base;
 TSet<FString> Told;
 float K=46.f,Gamma=.45f,Time=0.f,Wait=0.f;
 int32 MaxLights=96,MaxShadows=32,Shown=-1;
 int32 CrowdFrom=6,CrowdRays=4,RaysFull=-1,RaysSet=-1;
 bool Crowded=false;

 static FObject Read(const FString& Path){
  FString Text;FObject Root;
  if(!FFileHelper::LoadFileToString(Text,*Path,FFileHelper::EHashOptions::None,FILEREAD_Silent)||
     !FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Text),Root))return nullptr;
  return Root;
 }
 static bool Exists(const FString& Asset){
  FString Package=Asset,Rest;
  Asset.Split(TEXT("."),&Package,&Rest);
  return !Package.IsEmpty()&&FPackageName::DoesPackageExist(Package);
 }
 static const FValues& List(const FObject& O,const TCHAR* Key){
  static const FValues None;
  const FValues* V=nullptr;
  return O.IsValid()&&O->TryGetArrayField(Key,V)?*V:None;
 }
 static FObject Object(const TSharedPtr<FJsonValue>& V){
  return V.IsValid()&&V->Type==EJson::Object?V->AsObject():FObject();
 }
 static FObject Child(const FObject& O,const TCHAR* Key){
  const FObject* C=nullptr;
  return O.IsValid()&&O->TryGetObjectField(Key,C)?*C:FObject();
 }
 static bool Two(const FObject& O,const TCHAR* Key,float& A,float& B){
  const FValues& V=List(O,Key);
  if(V.Num()!=2)return false;
  A=float(V[0]->AsNumber());B=float(V[1]->AsNumber());
  return true;
 }
 static FString Text(const FObject& O,const TCHAR* Key){FString S;if(O.IsValid())O->TryGetStringField(Key,S);return S;}
 static void Scale(const FObject& O,const TCHAR* Key,float By){O->SetNumberField(Key,Number(O,Key,0.f)*By);}
 static float Flame(float T){return .55f*FMath::Sin(T*11.3f)+.3f*FMath::Sin(T*23.9f+1.7f)+.35f*FMath::Sin(T*5.1f+.6f);}
 // Every shadowed lamp whose light reaches the eye costs a full screen of shadow
 // rays. Among many of them half the rays gave the same still frames.
 // Never on the frozen maps. RB_SHADOW_RAYS=0 keeps all rays everywhere.
 void Rays(bool Crowd){
  static const bool Off=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_SHADOW_RAYS"))==TEXT("0");
  static IConsoleVariable* V=IConsoleManager::Get().FindConsoleVariable(TEXT("r.Shadow.Virtual.SMRT.RayCountLocal"));
  if(Off||!V)return;
  const int32 Now=V->GetInt();
  if(Now!=RaysSet)RaysFull=Now;   // first call, or someone else changed the value
  RaysSet=Crowd?FMath::Min(RaysFull,CrowdRays):RaysFull;
  // AshenGrade.h sets the full count by code; a lower priority would be ignored.
  if(Now!=RaysSet)V->Set(RaysSet,ECVF_SetByCode);
 }
 void Tell(const FString& What){
  if(Told.Contains(What))return;
  Told.Add(What);
  UE_LOG(LogTemp,Warning,TEXT("LightLib: %s"),*What);
 }

 FLightLib(){
  Base=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_BASE"));
  const FString Mode=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_LIGHTLIB"));
  if(Mode==TEXT("0"))return;
  Patterns=Read(FPaths::ProjectConfigDir()/TEXT("LightLib/patterns.json"));
  if(!Patterns.IsValid()){Tell(TEXT("no usable patterns.json, library off"));return;}
  if(Mode!=TEXT("all"))for(const auto& V:List(Patterns,TEXT("frozen"))){
   const int32 I=MapNumber(V->AsString());
   if(I>=0)Frozen[I]=true;
  }
  const FObject Rule=Child(Patterns,TEXT("rule")),Budget=Child(Patterns,TEXT("budget"));
  K=Number(Rule,TEXT("k"),K);Gamma=Number(Rule,TEXT("gamma"),Gamma);
  MaxLights=int32(Number(Budget,TEXT("lights"),MaxLights));
  MaxShadows=int32(Number(Budget,TEXT("shadows"),MaxShadows));
  CrowdFrom=int32(Number(Budget,TEXT("crowd"),CrowdFrom));
  CrowdRays=int32(Number(Budget,TEXT("crowd_rays"),CrowdRays));
 }

 FMapLib* Of(int32 Map){
  if(!Patterns.IsValid()||Map<0||Map>=MapCount||Frozen[Map])return nullptr;
  FMapLib& M=Libs[Map];
  if(!M.Tried){
   M.Tried=true;
   const FString Path=Base/(FString(MapTag(Map))+TEXT("Lights/lib.json"));
   M.Root=Read(Path);
   if(M.Root.IsValid()&&(Text(M.Root,TEXT("map"))!=MapName(Map)||Number(M.Root,TEXT("version"),0.f)!=1.f||!M.Root->HasTypedField<EJson::Array>(TEXT("lights"))))M.Root=nullptr;
   if(M.Root.IsValid())M.Class=Pattern(TEXT("classes"),TEXT("default_class"),Text(M.Root,TEXT("class")));
   else Tell(FString::Printf(TEXT("%s has no usable lib.json, old values used"),MapName(Map)));
  }
  return M.Root.IsValid()?&M:nullptr;
 }

public:
 static bool Mega(){
  static const auto* Project=IConsoleManager::Get().FindConsoleVariable(TEXT("r.MegaLights.EnableForProject"));
  static const auto* Allowed=IConsoleManager::Get().FindConsoleVariable(TEXT("r.MegaLights.Allowed"));
  return IsRayTracingEnabled()&&GRHISupportsInlineRayTracing&&Project&&Project->GetInt()&&Allowed&&Allowed->GetInt();
 }
 static bool Directed(){
  static const bool On=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_DRAMA"))==TEXT("1");
  return On;
 }
 static FLightLib& Get(){static FLightLib Lib;return Lib;}

 static float Number(const FObject& O,const TCHAR* Key,float Fallback){
  double V=0.;return O.IsValid()&&O->TryGetNumberField(Key,V)&&FMath::IsFinite(V)?float(V):Fallback;
 }
 static bool Vector(const FObject& O,const TCHAR* Key,FVector& Out){
  const FValues& V=List(O,Key);
  if(V.Num()<3)return false;
  Out=FVector(V[0]->AsNumber(),V[1]->AsNumber(),V[2]->AsNumber());
  return !Out.ContainsNaN();
 }
 // A pattern by name; an unknown one is logged and replaced by the default.
 FObject Pattern(const TCHAR* Section,const TCHAR* Default,const FString& Name){
  const FObject All=Child(Patterns,Section);
  FObject P=Name.IsEmpty()?FObject():Child(All,*Name);
  if(!P.IsValid()){
   const FString Other=Default?Text(Patterns,Default):FString();
   Tell(FString::Printf(TEXT("unknown pattern %s/%s, using '%s'"),Section,*Name,*Other));
   if(!Other.IsEmpty())P=Child(All,*Other);
  }
  return P;
 }
 // Data of a map for AshenLightFx.h; null when the library does not serve it.
 FObject Data(int32 Map){FMapLib* M=Of(Map);return M?M->Root:FObject();}
 FVector ToSun(int32 Map){FMapLib* M=Of(Map);return M?M->ToSun:FVector::ZeroVector;}
 // Day look of AshenSky and AshenGrade for maps without "day" in maps.h.
 bool Day(int32 Map){FMapLib* M=Of(Map);return M&&Number(M->Class,TEXT("day"),0.f)>0.f;}
 // Bounced light of the whole map from its lightmaps (Tools/light_fill.py).
 // RB_FILL=0: only the older street grid, where the map has one.
 bool Fill(int32 Map){return Of(Map)&&FPlatformMisc::GetEnvironmentVariable(TEXT("RB_FILL"))!=TEXT("0");}
 FObject Section(const TCHAR* Name){return Child(Patterns,Name);}
 // How many stops the map's own sun or moon is weaker than that of L01_A; 0 on
 // maps without one (crypts live from their lamps). AshenSky.h tells it.
 float Dim(int32 Map) const{return Map>=0&&Map<MapCount?SunLack[Map]:0.f;}
 bool Sunless(int32 Map) const{return Map>=0&&Map<MapCount&&!HasSun[Map];}
 void Sun(int32 Map,float Brightness){if(Map>=0&&Map<MapCount)HasSun[Map]=Brightness>0.f,SunLack[Map]=Brightness>0.f?FMath::Clamp(FMath::Log2(1000.f/Brightness),0.f,4.f):0.f;}

 // Lit windows at night: Private/WindowGlow/<Tag>.json (Tools/window_glow.py,
 // groups of the map's own "illum" panes). The few nearest groups get one weak
 // warm light without shadows, which passes softly from group to group.
 // patterns.json/"windows"; RB_WINDOW_GLOW=0 off, other numbers scale it.
 void Windows(UWorld* W,int32 Map,const FVector& Camera){
  static const float Level=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_WINDOW_GLOW")).IsEmpty()?1.f:FCString::Atof(*FPlatformMisc::GetEnvironmentVariable(TEXT("RB_WINDOW_GLOW")));
  const FObject Rule=Child(Patterns,TEXT("windows"));
  if(Level<=0.f||!Rule.IsValid()||!W)return;
  if(Map!=PaneMap){
   PaneMap=Map;Panes.Reset();
   const FObject Root=Map>=0&&Map<MapCount?Read(Base/TEXT("WindowGlow")/(FString(MapTag(Map))+TEXT(".json"))):FObject();
   if(Root.IsValid()&&Text(Root,TEXT("map"))==MapName(Map))for(const auto& V:List(Root,TEXT("groups"))){
    FPane P;const FObject O=Object(V);
    if(Vector(O,TEXT("p"),P.At)&&Vector(O,TEXT("c"),P.Colour)){P.Size=FMath::Clamp(Number(O,TEXT("s"),1.f),.2f,4.f);Panes.Add(P);}
   }
   for(auto& G:Glows)if(auto* C=G.Comp.Get()){C->SetIntensity(0.f);C->SetVisibility(false);G.Pane=-1;G.Share=0.f;}
   const int32 Count=Directed()?16:FMath::Clamp(int32(Number(Rule,TEXT("lights"),6.f)),0,8);
   if(Panes.Num()&&Glows.IsEmpty())for(int32 I=0;I<Count;++I){
    auto* A=W->SpawnActor<APointLight>(FVector::ZeroVector,FRotator::ZeroRotator);
    if(!A)break;
    auto* C=CastChecked<UPointLightComponent>(A->GetLightComponent());
    C->SetMobility(EComponentMobility::Movable);C->SetCastShadows(false);C->SetIntensityUnits(ELightUnits::Candelas);
    C->SetIntensity(0.f);C->SetAttenuationRadius(Directed()?1550.f:Number(Rule,TEXT("reach"),700.f));C->SetSourceRadius(Directed()?100.f:40.f);C->SetSoftSourceRadius(40.f);C->SetSpecularScale(0.f);
    C->SetVolumetricScatteringIntensity(Directed()?.96f:Number(Rule,TEXT("fog"),.5f));C->SetVisibility(false);
    FGlow G;G.Comp=C;Glows.Add(G);
   }
   if(Panes.Num())UE_LOG(LogTemp,Display,TEXT("WindowGlow %s groups=%d lights=%d"),MapName(Map),Panes.Num(),Glows.Num());
  }
  if(Panes.IsEmpty())return;
  const float Dt=FMath::Min(W->GetDeltaSeconds(),.1f),Cd=Number(Rule,TEXT("cd"),6.f)*Level,Cull=Number(Rule,TEXT("cull"),4500.f);
  TArray<TPair<double,int32>,TInlineAllocator<128>> Closest;
  for(int32 I=0;I<Panes.Num();++I)if(const double D=FVector::Dist(Panes[I].At,Camera);D<Cull)Closest.Emplace(D,I);
  Closest.Sort([](const auto& A,const auto& B){return A.Key<B.Key;});
  if(Closest.Num()>Glows.Num())Closest.SetNum(Glows.Num());
  auto Wanted=[&Closest](int32 Pane){return Closest.ContainsByPredicate([Pane](const auto& N){return N.Value==Pane;});};
  for(auto& G:Glows){
   auto* C=G.Comp.Get();if(!C)continue;
   const bool Stay=G.Pane>=0&&Wanted(G.Pane);
   G.Share=FMath::Clamp(G.Share+(Stay?Dt:-Dt)*1.5f,0.f,1.f);
   if(!Stay&&G.Share<=0.f){
    const auto* Next=Closest.FindByPredicate([this](const auto& N){return !Glows.ContainsByPredicate([&N](const FGlow& O){return O.Pane==N.Value;});});
    G.Pane=Next?Next->Value:-1;
    if(Next){const FPane& P=Panes[G.Pane];C->SetWorldLocation(P.At);C->SetLightColor(FLinearColor(P.Colour.X,P.Colour.Y,P.Colour.Z));}
   }
   if(C->IsVisible()!=(G.Pane>=0))C->SetVisibility(G.Pane>=0);
   const float Power=G.Pane>=0?Cd*Panes[G.Pane].Size*G.Share:0.f;
   if(C->Intensity!=Power)C->SetIntensity(Power);
  }
 }

 // Lamps of the map. False: use the older sources of lamps.
 bool Spawn(UWorld* W,int32 Map,TArray<UPointLightComponent*>& Out){
  FMapLib* M=Of(Map);
  if(!M||!W)return false;
  M->Lamps.Reset();
  int32 Off=0,Bad=0;
  for(const auto& Row:List(M->Root,TEXT("lights"))){
   const FObject O=Object(Row);
   bool Dark=false;
   if(O.IsValid()&&O->TryGetBoolField(TEXT("off"),Dark)&&Dark){++Off;continue;}
   FVector At,Colour,Dir;
   const float X=Number(O,TEXT("x"),-1.f);
   const FObject P=O.IsValid()?Pattern(TEXT("lights"),TEXT("default_light"),Text(O,TEXT("w"))):FObject();
   if(!P.IsValid()||X<0.f||!Vector(O,TEXT("p"),At)||!Vector(O,TEXT("c"),Colour)){++Bad;continue;}
   float Low=0.f,High=108.f,Near=300.f,Far=1800.f,Inner=0.f,Outer=0.f;
   Two(P,TEXT("cd"),Low,High);Two(P,TEXT("reach"),Near,Far);
   const bool Spot=Vector(O,TEXT("dir"),Dir)&&Two(O,TEXT("cone"),Inner,Outer);
   ALight* A=Spot?static_cast<ALight*>(W->SpawnActor<ASpotLight>(At,Dir.Rotation())):
    static_cast<ALight*>(W->SpawnActor<APointLight>(At,FRotator::ZeroRotator));
   if(!A)continue;
   FLamp L;
   L.At=At;
   L.Cd=FMath::Clamp(K*FMath::Pow(X,Gamma)*Number(P,TEXT("level"),1.f)*Number(O,TEXT("k"),1.f),Low,High);
   L.Cd*=Number(O,TEXT("fit"),1.f);   // measured against the lightmap (Tools/light_fill.py)
   L.Reach=FMath::Clamp(Number(O,TEXT("r"),Far),Near,Far);
   L.Cull=FMath::Max(Number(P,TEXT("cull"),6000.f),L.Reach);
   L.Flicker=Number(P,TEXT("flicker"),0.f);
   L.Phase=FMath::Frac(FMath::Abs(float(At.X*.0137+At.Y*.0071+At.Z*.0043)))*100.f;
   L.Source=Number(P,TEXT("source"),48.f);L.Soft=Number(P,TEXT("soft"),24.f);
   L.Fog=Number(P,TEXT("fog"),0.f);
   const FString Kind=Text(O,TEXT("w"));
   const bool Fill=Kind==TEXT("wypelnienie");
   const bool Hearth=Kind==TEXT("ognisko")||Kind==TEXT("pozar");
   if(Directed()){
    // Real fire is the key. Reduce the baked fill approximation and overhead lights.
    L.Cd*=Hearth?2.1f:Fill?.28f:Kind==TEXT("pochodnia")?1.12f:Kind==TEXT("swieca")?.65f:.58f;
    if(Hearth)Colour=FMath::Lerp(Colour,FVector(1.,.303,.063),.55); // 238 140 68 in linear light
    if(Kind==TEXT("pochodnia"))Colour=FMath::Lerp(Colour,FVector(1.,.585,.19),.30); // 234 185 111
    if(Fill)Colour=FMath::Lerp(Colour,FVector(.50,.76,1.),.65); // 156 182 201
    L.Fog*=Hearth?2.f:1.25f;
   }
   if(Directed()||Mega())L.Flicker=0.f;
   if(Mega()){
    if(!Fill)L.Fog=FMath::Max(.45f,L.Fog);
   }
   L.Shadow=L.Shaded=(Mega()&&!Fill)||Number(P,TEXT("shadow"),1.f)>0.f;
   auto* C=CastChecked<UPointLightComponent>(A->GetLightComponent());
   C->SetMobility(EComponentMobility::Movable);
   // SpawnActor adds the rotation ASpotLight starts with (straight down), which
   // turned every cone by 90 degrees, often into the wall behind the lamp. Only
   // a movable light can be turned back.
   if(Spot)C->SetWorldRotation(Dir.Rotation());
   C->SetLightColor(FLinearColor(Colour.X,Colour.Y,Colour.Z));
   if(Directed()&&Hearth)C->SetIndirectLightingIntensity(3.2f);
   C->SetIntensityUnits(ELightUnits::Candelas);
   if(auto* S=Cast<USpotLightComponent>(C)){S->SetInnerConeAngle(Inner);S->SetOuterConeAngle(Outer);}
   // "even" (Tools/light_lib.py): the 50% distance of a lamp which keeps its
   // strength up to there and then ends at once. By the inverse square such a
   // lamp burnt the wall it hangs on. Here Cd is the plateau in lux.
   if(const float Half=Number(O,TEXT("even"),0.f);Half>0.f){
    const float Left=1.f-FMath::Square(FMath::Min(Half/L.Reach,.97f));
    L.Cd=2.f*L.Cd/FMath::Max(Number(O,TEXT("fit"),1.f),.1f)/FMath::Square(Half*.01f);
    C->SetUseInverseSquaredFalloff(false);
    C->SetLightFalloffExponent(FMath::Loge(.5f)/FMath::Loge(Left));
   }
   C->SetIntensity(L.Cd);C->SetAttenuationRadius(L.Reach);C->SetCastShadows(L.Shadow);
   C->MaxDrawDistance=L.Cull;C->MaxDistanceFadeRange=L.Cull*.2f;
   C->MarkRenderStateDirty();
   L.Comp=C;
   M->Lamps.Add(L);Out.Add(C);
  }
  UE_LOG(LogTemp,Display,TEXT("LightLib %s class=%s lights=%d off=%d bad=%d"),MapName(Map),*Text(M->Root,TEXT("class")),M->Lamps.Num(),Off,Bad);
  return true;
 }
 // Every lamp of a map, whatever file it came from (called by FLook::Soften).
 // A lamp 20 cm from its wall burns a white spot into it. It keeps its power,
 // so the room stays as bright, and moves away from the wall until the wall
 // gets at most "lux" of patterns.json/"walls"; the bulb never reaches into the
 // wall. Private/LampWalls/<Tag>.json: Tools/lamp_walls.py. RB_LAMP_WALL=0 off,
 // RB_LAMP_WALL_LUX tries another limit.
 void Clear(const TArray<UPointLightComponent*>& Lamps,int32 Map){
  static const bool Off=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_LAMP_WALL"))==TEXT("0");
  const FObject Rule=Child(Patterns,TEXT("walls"));
  if(Off||!Rule.IsValid()||Map<0||Map>=MapCount)return;
  const FObject Root=Read(Base/TEXT("LampWalls")/(FString(MapTag(Map))+TEXT(".json")));
  if(!Root.IsValid()||Text(Root,TEXT("map"))!=MapName(Map))return;
  const FString Try=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_LAMP_WALL_LUX"));
  const float Lux=FMath::Max(Try.IsEmpty()?Number(Rule,TEXT("lux"),250.f):FCString::Atof(*Try),1.f);
  const float Most=Number(Rule,TEXT("shift"),60.f),Bulb=Number(Rule,TEXT("bulb"),.75f),Step=Number(Root,TEXT("step"),10.f);
  int32 Moved=0;
  for(UPointLightComponent* C:Lamps){
   if(!C||C->IsA<USpotLightComponent>())continue;
   const FVector At=C->GetComponentLocation();
   for(const auto& V:List(Root,TEXT("lamps"))){
    const FObject O=Object(V);FVector P,Out;
    if(!Vector(O,TEXT("p"),P)||!P.Equals(At,1.)||!Vector(O,TEXT("out"),Out))continue;
    const FValues& Free=List(O,TEXT("clear"));
    if(Free.IsEmpty())break;
    // "even" lamps do not grow towards the wall: nothing to move.
    const float Need=C->bUseInverseSquaredFalloff?100.f*FMath::Sqrt(C->Intensity/Lux):0.f;
    float Shift=0.f,Now=float(Free[0]->AsNumber());
    for(int32 I=1;I<Free.Num()&&Now<Need&&I*Step<=Most+.1f;++I){
     const float Next=float(Free[I]->AsNumber());
     if(Next<=Now)break;
     const float Part=FMath::Min((Need-Now)/(Next-Now),1.f);
     Shift=(I-1+Part)*Step;Now+=(Next-Now)*Part;
    }
    if(Shift>0.f){C->SetWorldLocation(At+Out*Shift);++Moved;}
    Room.Add(C,Now*Bulb);
    C->SetSourceRadius(FMath::Min(C->SourceRadius,Now*Bulb));
    break;
   }
  }
  UE_LOG(LogTemp,Display,TEXT("LampWall %s moved=%d lux=%.0f"),MapName(Map),Moved,Lux);
 }
 // Censers, cages and chandeliers on chains which no lamp of the map reaches:
 // the original lit them from its light grid, here they were black shapes. Two
 // weak lights without shadows hang on the thing itself and, by lighting
 // channel 1, touch only it (and the hands next to it). They are made while the
 // map loads and get their power once the thing is in its place.
 // patterns.json/"hanging"; RB_HANG_LIGHT=0 off, other numbers scale it.
 void Hanging(const TArray<UPointLightComponent*>& Lamps,int32 Map){
  const FObject Rule=Child(Patterns,TEXT("hanging"));
  const auto* First=Lamps.FindByPredicate([](const UPointLightComponent* C){return C!=nullptr;});
  if(HangLevel()<=0.f||!Rule.IsValid()||!First||Map<0||Map>=MapCount)return;
  FHung& H=Hung[Map];H=FHung();
  FVector Tint(1,1,1);Vector(Rule,TEXT("color"),Tint);
  for(TActorIterator<AStaticMeshActor> It((*First)->GetWorld());It;++It){
   auto* Body=It->GetStaticMeshComponent();
   const UStaticMesh* Mesh=Body?Body->GetStaticMesh():nullptr;
   if(!Mesh||Body->Mobility!=EComponentMobility::Movable)continue;   // the static ones are part of the walls
   const FString Name=Mesh->GetName();
   if(!List(Rule,TEXT("models")).ContainsByPredicate([&Name](const TSharedPtr<FJsonValue>& V){return Name.Contains(V->AsString());}))continue;
   const FBoxSphereBounds Box=Mesh->GetBounds();
   const float R=float(Box.BoxExtent.GetMax());
   if(R<30.f||R>400.f||Body->LightingChannels.bChannel1)continue;
   FThing T;T.Body=Body;T.Centre=Box.Origin;T.R=R;
   Body->SetLightingChannels(true,true,false);
   for(int32 I=0;I<2;++I){
    auto* C=NewObject<UPointLightComponent>(*It);
    C->SetMobility(EComponentMobility::Movable);C->SetupAttachment(Body);
    C->SetRelativeLocation(Box.Origin+FVector(I?-.75:.75,I?-.45:.45,.5)*R*2.);
    C->SetLightingChannels(false,true,false);C->SetCastShadows(false);
    C->SetIntensityUnits(ELightUnits::Candelas);C->SetIntensity(0.f);
    C->SetLightColor(FLinearColor(Tint.X,Tint.Y,Tint.Z));C->SetAttenuationRadius(R*4.f);
    C->SetSourceRadius(R*.6f);C->SetSoftSourceRadius(R*.6f);
    C->SetIndirectLightingIntensity(0.f);C->SetVolumetricScatteringIntensity(0.f);
    C->MaxDrawDistance=6000.f;C->MaxDistanceFadeRange=1500.f;
    C->RegisterComponent();T.Lights[I]=C;
   }
   H.Things.Add(T);
  }
  if(H.Things.Num())for(UPointLightComponent* C:Lamps)if(C&&C->bUseInverseSquaredFalloff)H.Lamps.Add(C);
  UE_LOG(LogTemp,Display,TEXT("Hanging %s things=%d"),MapName(Map),H.Things.Num());
 }
 // Every frame of a shown map; looks twice a second until each thing is done.
 void HangTick(int32 Map){
  if(Map<0||Map>=MapCount||Hung[Map].Things.IsEmpty())return;
  const double Now=FPlatformTime::Seconds();
  if(Now<HangAt)return;
  HangAt=Now+.5;
  const FObject Rule=Child(Patterns,TEXT("hanging"));
  const float Dark=FMath::Max(Number(Rule,TEXT("dark"),8.f),.01f),Lux=Number(Rule,TEXT("lux"),30.f)*HangLevel();
  FHung& H=Hung[Map];
  for(int32 I=H.Things.Num()-1;I>=0;--I){
   const FThing& T=H.Things[I];
   const auto* Body=T.Body.Get();
   if(!Body||!Body->GetOwner()){H.Things.RemoveAtSwap(I);continue;}
   if(Body->GetOwner()->IsHidden()||Body->GetComponentLocation().IsNearlyZero(1.))continue;
   const FVector Centre=Body->GetComponentTransform().TransformPosition(T.Centre);
   float Sum=0.f;
   for(const auto& Weak:H.Lamps)if(const auto* C=Weak.Get()){
    const float D=float(FVector::Dist(C->GetComponentLocation(),Centre)),Reach=FMath::Max(C->AttenuationRadius,1.f);
    if(D<Reach)Sum+=C->Intensity*FMath::Square(1.f-FMath::Pow(D/Reach,4.f))/FMath::Square(FMath::Max(D,30.f)*.01f);
   }
   const float Lack=FMath::Clamp(1.f-Sum/Dark,0.f,1.f);
   for(const auto& Weak:T.Lights)if(auto* C=Weak.Get())C->SetIntensity(Lack*Lux*FMath::Square(T.R*.02f));
   UE_LOG(LogTemp,Display,TEXT("Hanging %s %s lamps=%.1f lx share=%.2f"),MapName(Map),*Body->GetStaticMesh()->GetName(),Sum,Lack);
   H.Things.RemoveAtSwap(I);
  }
 }
 // After FLook::Soften, which gives every lamp the same source and haze.
 void Finish(int32 Map){
  FMapLib* M=Of(Map);
  if(M)for(FLamp& L:M->Lamps)if(auto* C=L.Comp.Get()){
   const float* Free=Room.Find(C);
   C->SetSourceRadius(Free?FMath::Min(L.Source,*Free):L.Source);C->SetSoftSourceRadius(L.Soft);
   C->SetVolumetricScatteringIntensity(L.Fog);
  }
 }
 // After FFire::Tick: at most budget.lights lamps and budget.shadows shadows,
 // the nearest first, and the flicker of the pattern.
 void Tick(float Dt,const FVector& Camera,int32 Map,bool Visible){
  FMapLib* M=Visible?Of(Map):nullptr;
  if(!M||M->Lamps.IsEmpty()){
   Shown=-1;
   if(Crowded){Crowded=false;Rays(false);}
   return;
  }
  Dt=FMath::Clamp(Dt,0.f,.1f);
  Time+=Dt;Wait-=Dt;
  if(Shown!=Map||Wait<=0.f){
   Shown=Map;Wait=.2f;
   struct FNear{float Score;int32 Index;};
   TArray<FNear,TInlineAllocator<512>> Order;
   for(int32 I=0;I<M->Lamps.Num();++I){
    const FLamp& L=M->Lamps[I];
    const float D=float(FVector::Dist(L.At,Camera));
    // Lamps in use stay a little longer, so none blinks at the limit.
    if(D<L.Cull)Order.Add({D-L.Reach-(L.On?200.f:0.f)-(L.On&&L.Shaded?100.f:0.f),I});
   }
   Order.Sort([](const FNear& A,const FNear& B){return A.Score<B.Score;});
   for(FLamp& L:M->Lamps)L.On=false;
   int32 Shadows=0,Around=0;
   for(int32 N=0;N<FMath::Min(Order.Num(),MaxLights);++N){
    FLamp& L=M->Lamps[Order[N].Index];
    L.On=true;
    L.Shaded=L.Shadow&&(Mega()||Shadows<MaxShadows);
    Shadows+=L.Shaded;
    Around+=L.Shaded&&FVector::DistSquared(L.At,Camera)<FMath::Square(double(L.Reach));
    if(auto* C=L.Comp.Get();C&&C->CastShadows!=L.Shaded)C->SetCastShadows(L.Shaded);
   }
   for(FLamp& L:M->Lamps)if(auto* C=L.Comp.Get();C&&C->IsVisible()!=L.On)C->SetVisibility(L.On);
   Crowded=Around>=CrowdFrom-(Crowded?1:0);   // one lamp of slack against switching to and fro
   Rays(Crowded);
  }
  for(const FLamp& L:M->Lamps)
   if(L.On&&L.Flicker>0.f)if(auto* C=L.Comp.Get())C->SetIntensity(L.Cd*(1.f+L.Flicker*Flame(Time+L.Phase)));
 }

 // AshenFire.h: the rows of this map in place of those in Fire/fire.json. Every
 // glow and flame then turns to the camera like the accepted ones.
 void Fire(int32 Map,const FObject& Root){
  FMapLib* M=Of(Map);
  if(!M||!Root.IsValid())return;
  TMap<FString,TSharedPtr<FJsonValue>> Sheets;
  auto Collect=[&Sheets](const FObject& From){
   for(const auto& V:List(From,TEXT("materials"))){
    const FString Key=Text(Object(V),TEXT("key"));
    if(!Key.IsEmpty()&&!Sheets.Contains(Key)&&Exists(Text(Object(V),TEXT("ue_material"))))Sheets.Add(Key,V);
   }
  };
  Collect(Root);
  Collect(Read(Base/(FString(MapTag(Map))+TEXT("Fire/fire.json"))));
  FValues Rows,Materials;
  TSet<FString> Used;Used.Add(TEXT("glow_torch"));   // the halo of campfires
  int32 Lost=0;
  for(const auto& V:List(M->Root,TEXT("fire"))){
   const FObject O=Object(V);
   if(!O.IsValid())continue;
   const FObject P=Pattern(TEXT("fire"),TEXT("default_fire"),Text(O,TEXT("w")));
   FString Sheet;
   for(const auto& S:List(P,TEXT("sheet")))if(Sheets.Contains(S->AsString())){Sheet=S->AsString();break;}
   if(Sheet.IsEmpty()){++Lost;continue;}
   Used.Add(Sheet);
   const FString Kind=Text(P,TEXT("kind"));
   float Size=Number(O,TEXT("size"),1.f)*Number(P,TEXT("size"),1.f);
   // Sizes of glows are for a picture of 64 units.
   if(Kind==TEXT("glow"))Size*=64.f/FMath::Max(Number(Object(Sheets[Sheet]),TEXT("pixels"),64.f),1.f);
   FObject Row=MakeShared<FJsonObject>(*O);
   Row->SetStringField(TEXT("kind"),Kind);Row->SetStringField(TEXT("material"),Sheet);
   Row->SetNumberField(TEXT("size"),Size);
   FVector Colour;
   if(Vector(O,TEXT("color"),Colour)){
    Colour*=FMath::Pow(FMath::Max(Number(P,TEXT("level"),1.f),0.f),1.f/2.2f);
    Row->SetArrayField(TEXT("color"),{MakeShared<FJsonValueNumber>(Colour.X),MakeShared<FJsonValueNumber>(Colour.Y),MakeShared<FJsonValueNumber>(Colour.Z)});
   }
   Rows.Add(MakeShared<FJsonValueObject>(Row));
  }
  for(const auto& S:Sheets)if(Used.Contains(S.Key))Materials.Add(S.Value);
  const FObject Own=MakeShared<FJsonObject>();
  Own->SetNumberField(TEXT("index"),Map);Own->SetArrayField(TEXT("rows"),Rows);
  Root->SetArrayField(TEXT("materials"),Materials);
  Root->SetArrayField(TEXT("maps"),{MakeShared<FJsonValueObject>(Own)});
  UE_LOG(LogTemp,Display,TEXT("LightLib %s fire=%d without picture=%d"),MapName(Map),Rows.Num(),Lost);
 }

 // Permanent fires only. Named fires may be extinguished by the game.
 TArray<FVector> Hearths(int32 Map){
  TArray<FVector> Points;
  if(!Directed()||FPlatformMisc::GetEnvironmentVariable(TEXT("RB_FIRE"))==TEXT("0"))return Points;
  const FObject Root=Read(Base/TEXT("Fire/fire.json"));
  if(!Root.IsValid())return Points;
  Fire(Map,Root);
  for(const auto& Entry:List(Root,TEXT("maps"))){
   const FObject Level=Object(Entry);
   if(Number(Level,TEXT("index"),-1)!=Map)continue;
   for(const auto& Row:List(Level,TEXT("rows"))){
    const FObject O=Object(Row);
    FVector P;bool Enabled=false;
    if(Text(O,TEXT("kind"))!=TEXT("fire")||!Text(O,TEXT("name")).IsEmpty()||
       Number(O,TEXT("size"),0)<32||!O->TryGetBoolField(TEXT("enabled"),Enabled)||!Enabled||
       !Vector(O,TEXT("origin"),P))continue;
    if(!Points.ContainsByPredicate([&](const FVector& Q){return FVector::DistSquared(P,Q)<48.*48.;}))Points.Add(P);
   }
  }
  return Points;
 }

 // AshenSmoke.h: levels of the patterns, a shared material where the map has
 // none, and embers, steam and dust as further emitters. They come last: the
 // SM01 mask of the Bridge counts the emitters of smoke.json.
 bool Smoke(int32 Map,bool Loaded,FObject& Root){
  FMapLib* M=Of(Map);
  if(!M)return Loaded;
  const FValues& Extra=List(M->Root,TEXT("smoke_extra"));
  if(!Loaded){
   if(Extra.IsEmpty())return false;
   Root=MakeShared<FJsonObject>();
  }
  FValues Materials=List(Root,TEXT("materials")),Emitters=List(Root,TEXT("emitters"));
  TMap<FString,FObject> ByKey;TMap<int32,FString> Names;
  for(const auto& V:Materials)if(Object(V).IsValid())ByKey.Add(Text(Object(V),TEXT("key")),Object(V));
  for(const auto& V:List(M->Root,TEXT("smoke")))Names.Add(int32(Number(Object(V),TEXT("i"),-1.f)),Text(Object(V),TEXT("w")));
  // Unlit smoke keeps its colour in the dark: patterns with "sky" get the level
  // of sun and sky of the map, 1 = L01_A. Maps without both stay as they are.
  const FObject Above=Child(M->Root,TEXT("sky"));
  const float Heaven=FMath::Min(Number(Above,TEXT("sky"),1.f)+Number(Above,TEXT("sun"),0.f),1.f);
  auto Apply=[Heaven](const FObject& E,const FObject& P){
   FVector Tint;
   if(Number(P,TEXT("sky"),0.f)>0.f&&Heaven>=0.f&&Vector(E,TEXT("rendercolor"),Tint)){
    Tint*=FMath::Max(Heaven,.02f);
    E->SetArrayField(TEXT("rendercolor"),{MakeShared<FJsonValueNumber>(Tint.X),MakeShared<FJsonValueNumber>(Tint.Y),MakeShared<FJsonValueNumber>(Tint.Z)});
   }
   if(Number(P,TEXT("lit"),0.f)>0.f)E->SetBoolField(TEXT("lit"),true);
   E->SetNumberField(TEXT("renderamt"),Number(E,TEXT("renderamt"),255.f)*Number(P,TEXT("alpha"),1.f));
   Scale(E,TEXT("rate"),Number(P,TEXT("rate"),1.f));
   Scale(E,TEXT("start_size"),Number(P,TEXT("size"),1.f));Scale(E,TEXT("end_size"),Number(P,TEXT("size"),1.f));
   E->SetNumberField(TEXT("max_dist"),FMath::Min(Number(E,TEXT("max_dist"),2000.f),Number(P,TEXT("max_dist"),5080.f)/2.54f));
  };
  int32 Swapped=0;
  for(int32 I=0;I<Emitters.Num();++I){
   const FObject E=Object(Emitters[I]);
   const FString* Name=Names.Find(int32(Number(E,TEXT("index"),float(I))));
   if(!E.IsValid()||!Name)continue;
   const FObject P=Pattern(TEXT("smoke"),TEXT("default_smoke"),*Name);
   if(!P.IsValid())continue;
   Apply(E,P);
   const FObject* Row=ByKey.Find(Text(E,TEXT("material")));
   if(Row&&!Exists(Text(*Row,TEXT("ue_material")))){(*Row)->SetStringField(TEXT("ue_material"),Text(P,TEXT("asset")));++Swapped;}
  }
  for(const auto& V:Extra){
   const FObject O=Object(V);
   if(!O.IsValid())continue;
   const FString Name=Text(O,TEXT("w"));
   const FObject P=Pattern(TEXT("smoke"),TEXT("default_smoke"),Name);
   if(!P.IsValid())continue;
   FObject E=MakeShared<FJsonObject>(*O);
   Apply(E,P);
   FString Key=Text(P,TEXT("key"));
   if(Key.IsEmpty())Key=TEXT("lib_")+Name;
   if(!ByKey.Contains(Key)){
    const FObject Row=MakeShared<FJsonObject>();
    Row->SetStringField(TEXT("key"),Key);Row->SetStringField(TEXT("ue_material"),Text(P,TEXT("asset")));
    ByKey.Add(Key,Row);Materials.Add(MakeShared<FJsonValueObject>(Row));
   }
   E->SetStringField(TEXT("material"),Key);
   Emitters.Add(MakeShared<FJsonValueObject>(E));
  }
  Root->SetArrayField(TEXT("materials"),Materials);Root->SetArrayField(TEXT("emitters"),Emitters);
  UE_LOG(LogTemp,Display,TEXT("LightLib %s smoke=%d added=%d shared material=%d"),MapName(Map),Emitters.Num(),Extra.Num(),Swapped);
  return true;
 }

 // AshenSky.h: sun and sky by the same curve as the lamps, relative to L01_A,
 // and a limit on the brightness of the fog.
 void Sky(int32 Map,const FObject& Info){
  FMapLib* M=Of(Map);
  if(!M||!Info.IsValid())return;
  const FObject Light=Child(Info,TEXT("light")),Level=Child(M->Root,TEXT("sky")),Fog=Child(Info,TEXT("map_fog"));
  FVector V;
  if(Vector(Light,TEXT("travel_ue"),V))M->ToSun=-V.GetSafeNormal();
  const float Sun=Number(Level,TEXT("sun"),-1.f),Fill=Number(Level,TEXT("sky"),-1.f);
  if(Light.IsValid()&&Sun>=0.f)Light->SetNumberField(TEXT("brightness"),1000.f*FMath::Pow(Sun,Gamma)*Number(M->Class,TEXT("sun"),1.f));
  FValues Ambient=List(Light,TEXT("ambient"));
  if(Fill>=0.f&&Ambient.Num()>=3){
   Ambient.SetNum(3);
   Ambient.Add(MakeShared<FJsonValueNumber>(300.f*FMath::Pow(Fill,Gamma)*Number(M->Class,TEXT("sky"),1.f)));
   Light->SetArrayField(TEXT("ambient"),Ambient);
  }
  // Maps with a chasm: the fog below fogstart_height (AshenSky.h, Depths).
  if(Fog.IsValid())Fog->SetNumberField(TEXT("height_fog"),Number(M->Class,TEXT("height_fog"),0.f));
  const float Most=Number(M->Class,TEXT("fog_max"),1.f);
  if(Vector(Fog,TEXT("color"),V)){
   auto Linear=[](double C){return float(FMath::Pow(FMath::Max(C,0.)/255.,2.2));};
   const float Now=FLinearColor(Linear(V.X),Linear(V.Y),Linear(V.Z)).GetLuminance();
   if(Now>Most){
    V*=FMath::Pow(Most/Now,1.f/2.2f);
    Fog->SetArrayField(TEXT("color"),{MakeShared<FJsonValueNumber>(V.X),MakeShared<FJsonValueNumber>(V.Y),MakeShared<FJsonValueNumber>(V.Z)});
   }
  }
 }

 // The actors belong to the map and go with it (UnloadMap).
 void Unload(int32 Map){if(Shown==Map)Shown=-1;if(Map>=0&&Map<MapCount){Libs[Map]=FMapLib();Hung[Map]=FHung();}}
};

}
