#pragma once

#include "CoreMinimal.h"
#include "AshenMaps.h"
#include "AshenNewGround.h"
#include "Components/InstancedStaticMeshComponent.h"
#include "Dom/JsonObject.h"
#include "Engine/StaticMesh.h"
#include "Engine/World.h"
#include "GameFramework/Actor.h"
#include "HAL/PlatformMisc.h"
#include "Materials/MaterialInstanceDynamic.h"
#include "Misc/FileHelper.h"
#include "Misc/Paths.h"
#include "Serialization/JsonSerializer.h"

namespace Ashen {

// Grass, undergrowth and weeds of every map: Private/<Tag>Veg (Tools/veg.py, from
// the map's own ground) drawn with the shared plants of /Game/Veg and the settings of
// Unreal/Config/LightLib/veg.json. One instanced component per kind; the GPU picks the
// level and drops far plants one by one, the material shrinks each into the soil before
// its end. No shadow, no collision. A map with data here does not load the older tufts
// of AshenGround.h. RB_VEG=0 brings those back; RB_GRASS=0: no grass at all.
// Stones, twigs, flowers and ferns, bushes and saplings (Tools/veg_wood.py, the second
// atlas) are more layers of the same file: RB_VEG_LITTER=0 leaves out the stones and
// twigs, RB_VEG_BUSH=0 the herbs, bushes and saplings.
// RB_VEG_LOG=1 writes how many plants stand on a square metre near the camera.
class FVeg {
 using FObject=TSharedPtr<FJsonObject>;
 static constexpr int32 Floats=14; // 10-13: grass touch bend/flat/cut (AshenGrass.h)
 struct FRow{float X,Y,Z,Yaw,Scale,Nx,Ny,R,G,B,Rank,Dense;};
 static_assert(sizeof(FRow)==48);
 struct FMapVeg{
  TArray<TWeakObjectPtr<UInstancedStaticMeshComponent>> Plants;
  TArray<TWeakObjectPtr<UMaterialInstanceDynamic>> Looks;
  TArray<FVector4f> Places;              // RB_VEG_LOG only: position, density
  bool Tried=false,Visible=false;
 };
 FMapVeg Maps[MapCount];
 int32 Shown=-1;
 float Time=0.f;
 FVector Logged=FVector(1e9);

 static bool Is(const TCHAR* Name,const TCHAR* Value){return FPlatformMisc::GetEnvironmentVariable(Name)==Value;}
 static FObject Read(const FString& Path){
  FString Text;FObject Root;
  if(!FFileHelper::LoadFileToString(Text,*Path,FFileHelper::EHashOptions::None,FILEREAD_Silent)||
     !FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Text),Root))return nullptr;
  return Root;
 }
 static FObject Child(const FObject& O,const TCHAR* Key){
  const FObject* C=nullptr;
  return O.IsValid()&&O->TryGetObjectField(Key,C)?*C:FObject();
 }
 static float Number(const FObject& O,const TCHAR* Key,float Fallback){
  double V=0.;return O.IsValid()&&O->TryGetNumberField(Key,V)&&FMath::IsFinite(V)?float(V):Fallback;
 }
 static FVector2f Pair(const FObject& O,const TCHAR* Key,FVector2f Fallback){
  const TArray<TSharedPtr<FJsonValue>>* V=nullptr;
  return O.IsValid()&&O->TryGetArrayField(Key,V)&&V->Num()>=2?FVector2f((*V)[0]->AsNumber(),(*V)[1]->AsNumber()):Fallback;
 }
 static bool Wanted(const FString& Layer){
  static const bool Litter=!Is(TEXT("RB_VEG_LITTER"),TEXT("0")),Bush=!Is(TEXT("RB_VEG_BUSH"),TEXT("0"));
  if(Layer==TEXT("stone")||Layer==TEXT("twig"))return Litter;
  return Bush||(Layer!=TEXT("herb")&&Layer!=TEXT("bush")&&Layer!=TEXT("sapling"));
 }
 static void Show(FMapVeg& M,bool On){
  if(M.Visible==On)return;
  M.Visible=On;
  for(const auto& C:M.Plants)if(C.IsValid())C->SetVisibility(On);
 }

 void Report(const FMapVeg& M,const FVector& Camera,int32 Map){
  if(M.Places.IsEmpty()||FVector::DistSquared(Camera,Logged)<200.*200.)return;
  Logged=Camera;
  TMap<FIntPoint,FVector2f> Cells;
  for(const FVector4f& P:M.Places)
   if(FMath::Square(P.X-Camera.X)+FMath::Square(P.Y-Camera.Y)<1000.*1000.&&FMath::Abs(P.Z-Camera.Z)<600.){
    FVector2f& C=Cells.FindOrAdd(FIntPoint(FMath::FloorToInt32(P.X/100.f),FMath::FloorToInt32(P.Y/100.f)));
    C.X+=1.f;C.Y+=P.W;
   }
  int32 Full=0,Plants=0;
  for(const auto& C:Cells)if(C.Value.Y/C.Value.X>.6f){++Full;Plants+=int32(C.Value.X);}
  UE_LOG(LogTemp,Display,TEXT("Veg %s near=%d cells=%d grass_cells=%d per_m2=%.1f"),MapName(Map),
         int32(M.Places.Num()),Cells.Num(),Full,Full?float(Plants)/Full:0.f);
 }

public:
 static bool Enabled(){
  static const bool On=!Is(TEXT("RB_VEG"),TEXT("0"));
  return On;
 }
 // True when this system draws the grass of a map, so that the older tufts stay out.
 static bool Owns(const FString& Base,const FString& Tag){
  return Enabled()&&FPaths::FileExists(Base/(Tag+TEXT("Veg/ready")))&&
   LoadObject<UMaterialInterface>(nullptr,TEXT("/Game/Veg/M_Veg.M_Veg"),nullptr,LOAD_NoWarn|LOAD_Quiet);
 }

 // While the map loads.
 void Load(UWorld* W,const FString& Base,int32 Map){
  if(!W||Map<0||Map>=MapCount||Maps[Map].Tried)return;
  FMapVeg& M=Maps[Map];
  M.Tried=true;
  const FString Tag=MapTag(Map);
  if(Is(TEXT("RB_GRASS"),TEXT("0"))||!Owns(Base,Tag))return;
  const double T0=FPlatformTime::Seconds();
  const FString Folder=Base/(Tag+TEXT("Veg"));
  const FObject Meta=Read(Folder/TEXT("meta.json"));
  FObject Config=Read(FPaths::ProjectConfigDir()/TEXT("LightLib/veg.json"));
  const FObject Own=Child(Child(Config,TEXT("maps")),MapName(Map));
  const TArray<TSharedPtr<FJsonValue>>* Kinds=nullptr;
  TArray<uint8> Raw;
  if(!Meta.IsValid()||!Config.IsValid()||!Meta->TryGetArrayField(TEXT("kinds"),Kinds)||
     !FFileHelper::LoadFileToArray(Raw,*NewGroundPlants(Base,Map,Folder/TEXT("veg.bin")))||Raw.Num()<12||FMemory::Memcmp(Raw.GetData(),"VG01",4)!=0)return;
  uint32 Count=0,Total=0;
  FMemory::Memcpy(&Count,Raw.GetData()+4,4);FMemory::Memcpy(&Total,Raw.GetData()+8,4);
  const int64 Head=12+int64(Count)*8;
  if(Count==0||Count>64||Kinds->Num()!=int32(Count)||Raw.Num()!=Head+int64(Total)*sizeof(FRow))return;
  auto* Parent=LoadObject<UMaterialInterface>(nullptr,TEXT("/Game/Veg/M_Veg.M_Veg"),nullptr,LOAD_NoWarn);
  const FObject Draw=Child(Config,TEXT("draw")),OwnDraw=Child(Own,TEXT("draw")),Look=Child(Config,TEXT("look"));
  const FObject Layers=Child(Config,TEXT("layers"));
  const FVector2f Wind=Pair(Meta,TEXT("wind"),FVector2f(1.f,0.f));
  const FRow* Rows=reinterpret_cast<const FRow*>(Raw.GetData()+Head);
  TMap<FString,UMaterialInstanceDynamic*> Shared;
  const bool Log=Is(TEXT("RB_VEG_LOG"),TEXT("1"));
  int32 Placed=0;
  for(uint32 K=0;K<Count;++K){
   uint32 Range[2];
   FMemory::Memcpy(Range,Raw.GetData()+12+K*8,8);
   if(Range[1]==0||uint64(Range[0])+Range[1]>Total)continue;
   const FString Kind=(*Kinds)[K]->AsString();
   // "under_a" belongs to the layer "under"; green_* and dry_* are the tufts.
   FString Layer=Kind;int32 Cut=0;
   if(Kind.FindChar(TEXT('_'),Cut))Layer=Kind.Left(Cut);
   if(!Child(Draw,*Layer).IsValid())Layer=TEXT("tuft");
   if(!Wanted(Layer))continue;
   auto* Mesh=LoadObject<UStaticMesh>(nullptr,*FString::Printf(TEXT("/Game/Veg/SM_%s.SM_%s"),*Kind,*Kind),nullptr,LOAD_NoWarn);
   AActor* Actor=Mesh?W->SpawnActor<AActor>():nullptr;
   if(!Actor)continue;
   const FVector2f Fade=Pair(Child(OwnDraw,*Layer),TEXT("fade"),Pair(Child(Draw,*Layer),TEXT("fade"),FVector2f(2500.f,4200.f)));
   UMaterialInstanceDynamic*& MID=Shared.FindOrAdd(Layer);
   if(!MID){
    MID=UMaterialInstanceDynamic::Create(Parent,W);
    MID->SetVectorParameterValue(TEXT("Wind"),FLinearColor(Wind.X,Wind.Y,0.f,0.f));
    MID->SetScalarParameterValue(TEXT("FadeStart"),Fade.X);MID->SetScalarParameterValue(TEXT("FadeEnd"),Fade.Y);
    // A layer may have its own look and atlas.
    const FObject Mine=Child(Draw,*Layer);
    auto Value=[&](const TCHAR* Key,float Fallback){return Number(Mine,Key,Number(Look,Key,Fallback));};
    MID->SetScalarParameterValue(TEXT("Root"),Value(TEXT("root"),.42f));
    MID->SetScalarParameterValue(TEXT("Tip"),Value(TEXT("tip"),1.18f));
    MID->SetScalarParameterValue(TEXT("Through"),Value(TEXT("through"),.3f));
    MID->SetScalarParameterValue(TEXT("SwayAmp"),Value(TEXT("sway"),6.f));
    MID->SetScalarParameterValue(TEXT("Solid"),Number(Mine,TEXT("solid"),0.f));
    FString Atlas;
    if(Mine.IsValid()&&Mine->TryGetStringField(TEXT("atlas"),Atlas))
     if(auto* T=LoadObject<UTexture>(nullptr,*FString::Printf(TEXT("/Game/Veg/%s.%s"),*Atlas,*Atlas),nullptr,LOAD_NoWarn))MID->SetTextureParameterValue(TEXT("Atlas"),T);
    MID->SetScalarParameterValue(TEXT("SwayEnd"),Number(Look,TEXT("sway_end"),2000.f));
    M.Looks.Add(MID);
   }
   const float Align=Number(Child(Layers,*Layer),TEXT("align"),.3f);
   TArray<FTransform> Where;TArray<float> Data;
   Where.Reserve(Range[1]);Data.Reserve(int32(Range[1])*Floats);
   for(uint32 I=Range[0];I<Range[0]+Range[1];++I){
    const FRow& R=Rows[I];
    const FVector Normal(R.Nx,R.Ny,FMath::Sqrt(FMath::Max(0.,1.-double(R.Nx)*R.Nx-double(R.Ny)*R.Ny)));
    const FVector Axis=FMath::Lerp(FVector::UpVector,Normal,double(Align)).GetSafeNormal();
    Where.Emplace(FQuat::FindBetweenNormals(FVector::UpVector,Axis)*FQuat(FVector::UpVector,R.Yaw),FVector(R.X,R.Y,R.Z),FVector(R.Scale));
    Data.Append({R.R,R.G,R.B,R.X,R.Y,R.Z,R.Rank,R.Dense,R.Nx,R.Ny,0.f,0.f,0.f,0.f});
    if(Log)M.Places.Emplace(R.X,R.Y,R.Z,R.Dense);
   }
   auto* C=NewObject<UInstancedStaticMeshComponent>(Actor);
   Actor->SetRootComponent(C);
   C->SetStaticMesh(Mesh);C->SetMaterial(0,MID);
   C->SetMobility(EComponentMobility::Movable);
   C->SetCollisionEnabled(ECollisionEnabled::NoCollision);
   C->SetCanEverAffectNavigation(false);
   // Only the few big plants: without a shadow they would float over the ground.
   C->SetCastShadow(Number(Child(Draw,*Layer),TEXT("shadow"),0.f)>0.f);
   C->ShadowCacheInvalidationBehavior=EShadowCacheInvalidationBehavior::Rigid;
   C->bAffectDistanceFieldLighting=false;C->bAffectDynamicIndirectLighting=false;
   C->bVisibleInRayTracing=false;C->bReceivesDecals=false;
   C->SetCullDistances(int32(Fade.Y),int32(Fade.Y)+60);
   C->SetNumCustomDataFloats(Floats);
   C->AddInstances(Where,false,true,false);
   C->SetCustomData(0,Where.Num()-1,Data,false);
   C->RegisterComponent();C->SetVisibility(false);
   M.Plants.Add(C);
   Placed+=Where.Num();
  }
  UE_LOG(LogTemp,Display,TEXT("Veg %s count=%d/%d kinds=%d load_ms=%.1f"),MapName(Map),Placed,int32(Total),M.Plants.Num(),1000.*(FPlatformTime::Seconds()-T0));
 }

 void Hide(){if(Shown>=0)Show(Maps[Shown],false);Shown=-1;}
 // The map was left and its actors are gone.
 void Unload(int32 Map){
  if(Map<0||Map>=MapCount)return;
  if(Shown==Map)Shown=-1;
  Maps[Map]=FMapVeg();
 }

 // Dt is zero while the game is paused: the grass stands still.
 void Tick(float Dt,const FVector& Camera,int32 Map,bool Visible){
  const int32 Want=Visible&&Map>=0&&Map<MapCount&&Maps[Map].Plants.Num()?Map:-1;
  if(Shown!=Want){Hide();Shown=Want;if(Want>=0)Show(Maps[Want],true);}
  if(Want<0)return;
  Time+=FMath::Clamp(Dt,0.f,.1f);
  for(const auto& L:Maps[Want].Looks)if(L.IsValid())L->SetScalarParameterValue(TEXT("SwayTime"),Time);
  Report(Maps[Want],Camera,Want);
 }
};

} // namespace Ashen
