#pragma once

#include "CoreMinimal.h"
#include "Components/DirectionalLightComponent.h"
#include "Components/ExponentialHeightFogComponent.h"
#include "Components/SkyLightComponent.h"
#include "Components/StaticMeshComponent.h"
#include "Dom/JsonObject.h"
#include "Engine/DirectionalLight.h"
#include "Engine/ExponentialHeightFog.h"
#include "Engine/PostProcessVolume.h"
#include "Engine/SkyLight.h"
#include "Engine/StaticMesh.h"
#include "Engine/StaticMeshActor.h"
#include "Engine/Texture2D.h"
#include "Engine/VolumeTexture.h"
#include "Engine/World.h"
#include "EngineUtils.h"
#include "HAL/PlatformMisc.h"
#include "ImageUtils.h"
#include "Materials/MaterialInstanceDynamic.h"
#include "Misc/FileHelper.h"
#include "ProceduralMeshComponent.h"
#include "Serialization/JsonSerializer.h"
#include "AshenGrade.h"
#include "AshenFar.h"
#include "AshenL01Lights.h"
#include "AshenMaps.h"

namespace Ashen {
// Source sky: 2D cube, 3D skybox room, sun from light_environment and fog.
// Data: Private/Sky (Tools/sky_export.py), assets: /Game/Sky. Maps after
// L01_A bring their own Private/<Tag>Sky and /Game/<Tag>Sky (LoadLate).
class FSky {
 // The 3D skybox is drawn this many times farther from the eye. The picture
 // does not change and it can never cover the map.
 static constexpr float Push=50.f;
 // The shared height fog stops here, so it never paints over the sky. Both
 // maps are smaller than this, so nothing inside them changes.
 static constexpr float FogCutoff=40000.f;

 struct FMap {
  TWeakObjectPtr<AActor> Dome,Room,Dark;
  TWeakObjectPtr<ADirectionalLight> Sun;
  TWeakObjectPtr<ASkyLight> Fill;
  TWeakObjectPtr<APostProcessVolume> Street,Depths;
  // The map's own colour_correction entities and their tables.
  struct FPoint{float At[3],Near,Far,Weight;int32 Table;};
  TArray<FPoint> Points;
  TArray<TWeakObjectPtr<APostProcessVolume>> Tables;
  TSharedPtr<FJsonObject> Info;
 };
 FMap Maps[MapCount];
 TSharedPtr<FJsonObject> FirstInfo; // L01_A shares Private/Sky with L00
 TWeakObjectPtr<UExponentialHeightFogComponent> Fog;
 int32 Active=-1;
 FFarLook FarLook; // the original's own fog (AshenFar.h)
 // L00 far background (RB_FAR=0 restores it). Its 3D skybox shows only as
 // loose slabs and beams over a black sky, and the near haze left that sky
 // brighter than the towers, which then stood out as hard cut-outs.
 TWeakObjectPtr<APostProcessVolume> Far;
 bool Quiet=false;
 // Original shared fog, restored for L00: its interiors must not change.
 float Density=0.f,Falloff=0.f,Start=0.f,Opacity=1.f;
 FLinearColor Inscattering=FLinearColor::Black;
 bool Loaded=false;

 static float Setting(const TCHAR* Name,float Default){
  const FString V=FPlatformMisc::GetEnvironmentVariable(Name);
  return V.IsEmpty()?Default:FCString::Atof(*V);
 }
 static bool Numbers(const TSharedPtr<FJsonObject>& O,const TCHAR* Key,TArray<double>& Out,int32 Min){
  const TArray<TSharedPtr<FJsonValue>>* V=nullptr;
  if(!O.IsValid()||!O->TryGetArrayField(Key,V)||V->Num()<Min)return false;
  Out.Reset();
  for(const auto& I:*V){
   double D=0.;if(!I->TryGetNumber(D)||!FMath::IsFinite(D))return false;
   Out.Add(D);
  }
  return true;
 }
 static FLinearColor Srgb(const TArray<double>& C){
  return FLinearColor::FromSRGBColor(FColor(uint8(C[0]),uint8(C[1]),uint8(C[2])));
 }
 static UMaterialInterface* Material(const TCHAR* Name){
  return LoadObject<UMaterialInterface>(nullptr,*FString::Printf(TEXT("/Game/Sky/%s.%s"),Name,Name),nullptr,LOAD_NoWarn);
 }
 static UTexture2D* Texture(const FString& Folder,const FString& Name){
  return LoadObject<UTexture2D>(nullptr,*FString::Printf(TEXT("/Game/%s/%s.%s"),*Folder,*Name,*Name),nullptr,LOAD_NoWarn);
 }
 // The same clouds without the jump from blue to storm between two sides
 // (Tools/sky_even.py). RB_SKY_EVEN=0 or no file: the original picture.
 static UTexture2D* Even(const FString& Base,const FString& Folder,const FString& Name){
  const FString File=Base/TEXT("SkyEven")/Folder/(Name+TEXT(".png"));
  if(Setting(TEXT("RB_SKY_EVEN"),1.f)==0.f||!FPaths::FileExists(File))return nullptr;
  auto* T=FImageUtils::ImportFileAsTexture2D(File);
  if(T){T->SRGB=true;T->AddressX=T->AddressY=TA_Clamp;T->NeverStream=true;T->UpdateResource();}
  return T;
 }

 // File: "AS02", sections of (name, vertices of 11 floats, indices).
 static AActor* Mesh(UWorld* W,const FString& Base,const FString& Folder,const FString& File,const TSharedPtr<FJsonObject>& Info){
  TArray<uint8> Bytes;
  if(!FFileHelper::LoadFileToArray(Bytes,*(Base/Folder/File))||Bytes.Num()<8||Bytes.Num()>(32<<20)||
     FMemory::Memcmp(Bytes.GetData(),"AS02",4))return nullptr;
  int64 At=4;
  auto Read=[&](void* To,int64 Size){
   if(Size<0||At+Size>Bytes.Num())return false;
   FMemory::Memcpy(To,Bytes.GetData()+At,Size);At+=Size;return true;
  };
  uint32 Count=0;
  if(!Read(&Count,4)||Count>64)return nullptr;
  auto* A=W->SpawnActor<AActor>();
  if(!A)return nullptr;
  auto* C=NewObject<UProceduralMeshComponent>(A);
  A->SetRootComponent(C);
  C->SetMobility(EComponentMobility::Movable);
  C->SetCollisionEnabled(ECollisionEnabled::NoCollision);
  C->SetCastShadow(false);
  // An unlit sky must not glow into Lumen and brighten the rooms.
  C->bAffectDynamicIndirectLighting=false;
  C->bAffectDistanceFieldLighting=false;
  C->bVisibleInRayTracing=false;
  C->TranslucencySortPriority=-100;
  C->RegisterComponent();

  const FString Lightmap=Info->GetStringField(TEXT("lightmap"));
  TArray<double> Colour;
  const TSharedPtr<FJsonObject>* SkyFog=nullptr;
  FLinearColor FogColour=FLinearColor::Black;
  double FogStart=0.,FogEnd=1.e9;
  if(Info->TryGetObjectField(TEXT("sky_fog"),SkyFog)&&Numbers(*SkyFog,TEXT("color"),Colour,3)){
   FogColour=Srgb(Colour);
   if((*SkyFog)->GetIntegerField(TEXT("enabled"))){
    FogStart=(*SkyFog)->GetNumberField(TEXT("start"));
    FogEnd=(*SkyFog)->GetNumberField(TEXT("end"));
   }
  }
  int32 Section=0;
  for(uint32 S=0;S<Count;S++){
   uint32 Length=0,Vertices=0,IndexCount=0;
   if(!Read(&Length,4)||!Length||Length>200)break;
   TArray<ANSICHAR> Raw;Raw.SetNumZeroed(Length+1);
   if(!Read(Raw.GetData(),Length)||!Read(&Vertices,4)||!Read(&IndexCount,4)||
      Vertices>200000||IndexCount>600000||IndexCount%3)break;
   TArray<float> V;V.SetNumUninitialized(Vertices*11);
   TArray<int32> Indices;Indices.SetNumUninitialized(IndexCount);
   if(!Read(V.GetData(),int64(Vertices)*44)||!Read(Indices.GetData(),int64(IndexCount)*4))break;
   bool Valid=true;
   for(int32 I:Indices)Valid&=I>=0&&uint32(I)<Vertices;
   for(float F:V)Valid&=FMath::IsFinite(F);
   if(!Valid)break;
   FString Kind,Name;
   if(!FString(ANSI_TO_TCHAR(Raw.GetData())).Split(TEXT("|"),&Kind,&Name))break;
   auto* Parent=Material(Kind==TEXT("sky")?TEXT("M_SkyBox"):Kind==TEXT("trans")?TEXT("M_SkyFog"):
     Kind==TEXT("water")?TEXT("M_SkySea"):TEXT("M_SkyRoom"));
   // $alphatest: trees, ships and roofs cut out of a card. The material comes
   // with the sky of the map; without it the whole card is drawn.
   if(Kind==TEXT("mask"))if(auto* Cut=LoadObject<UMaterialInterface>(nullptr,
     *FString::Printf(TEXT("/Game/%s/M_SkyMask.M_SkyMask"),*Folder),nullptr,LOAD_NoWarn))Parent=Cut;
   if(!Parent)continue;
   auto* M=UMaterialInstanceDynamic::Create(Parent,A);
   if(Kind!=TEXT("water")){
    auto* T=Kind==TEXT("sky")?Even(Base,Folder,Name):nullptr;
    if(!T)T=Texture(Folder,Name);
    if(!T)continue;
    M->SetTextureParameterValue(TEXT("Tex"),T);
   }else{
    M->SetVectorParameterValue(TEXT("Deep"),FLinearColor(0.035f,0.06f,0.055f));
    M->SetVectorParameterValue(TEXT("Horizon"),FogColour*1.5f);
    M->SetVectorParameterValue(TEXT("Zenith"),FogColour*0.6f);
   }
   if(Kind!=TEXT("sky")){
    if(auto* T=Texture(Folder,Lightmap))M->SetTextureParameterValue(TEXT("Light"),T);
    M->SetScalarParameterValue(TEXT("Push"),Push);
    M->SetScalarParameterValue(TEXT("FogStart"),FogStart);
    M->SetScalarParameterValue(TEXT("FogEnd"),FogEnd);
    M->SetVectorParameterValue(TEXT("FogColor"),FogColour);
   }
   M->SetScalarParameterValue(TEXT("Gain"),Setting(TEXT("RB_SKY_GAIN"),1.f));
   TArray<FVector> P;TArray<FVector2D> UV,UV2,None;TArray<FLinearColor> Shade;
   for(uint32 I=0;I<Vertices;I++){
    const float* Q=V.GetData()+I*11;
    P.Emplace(Q[0],Q[1],Q[2]);UV.Emplace(Q[3],Q[4]);UV2.Emplace(Q[5],Q[6]);
    Shade.Emplace(Q[7],Q[8],Q[9],Q[10]);
   }
   C->CreateMeshSection_LinearColor(Section,P,Indices,TArray<FVector>(),UV,UV2,None,None,Shade,
     TArray<FProcMeshTangent>(),false,false);
   C->SetMaterial(Section,M);
   Section++;
  }
  A->SetActorHiddenInGame(true);
  return A;
 }

 // The tag may stand anywhere (/Game/Lab/L01Stone/...); the longest one wins.
 // Library meshes carry no tag. Beside L00 only one map is ever loaded.
 static bool Belongs(const FString& Path,int32 Map){
  int32 Best=0,Length=0;
  for(int32 I=1;I<MapCount;I++)if(const int32 N=FCString::Strlen(MapTag(I));N>Length&&Path.Contains(MapTag(I))){Best=I;Length=N;}
  return Best==Map||(Map>0&&Best==0&&Path.StartsWith(TEXT("/Game/Shared")));
 }
 // The sky room also sits at 1:1 inside the map sectors, where it would float
 // in front of the new sky. Scene switching hides actors, so hide components.
 // A sky_camera of scale 1 (L02_A: the square behind the grating) is a place of
 // full size. Its real actors move there, lit, with their own materials and
 // ground; the unlit copy is only for the small rooms. RB_SKY_REAL=0: the copy.
 static bool RealRoom(const TSharedPtr<FJsonObject>& Info,FVector& Move){
  double Scale=0.;
  TArray<double> Eye;
  if(Setting(TEXT("RB_SKY_REAL"),1.f)==0.f||!Info.IsValid()||!Info->TryGetNumberField(TEXT("scale"),Scale)||
     !FMath::IsNearlyEqual(Scale,1.)||!Numbers(Info,TEXT("sky_camera"),Eye,3))return false;
  Move=FVector(-Eye[0],Eye[1],-Eye[2])*2.54;
  return true;
 }

 static int32 HideRoom(UWorld* W,const TSharedPtr<FJsonObject>& Info,int32 Map){
  FVector Move;
  const bool Real=RealRoom(Info,Move);
  static const FName Placed(TEXT("SkyRoom"));
  const TArray<TSharedPtr<FJsonValue>>* Room=nullptr;
  if(!Info->TryGetArrayField(TEXT("room_ue"),Room)||Room->Num()!=2)return 0;
  FVector Corner[2];
  for(int32 I=0;I<2;I++){
   const auto& V=(*Room)[I]->AsArray();
   if(V.Num()!=3)return 0;
   Corner[I]=FVector(V[0]->AsNumber(),V[1]->AsNumber(),V[2]->AsNumber());
  }
  const FBox Box=FBox(Corner[0],Corner[1]).ExpandBy(10.);
  // The box of the leaves may reach over the playable map (L11_C lost 151 props):
  // where the export knows the room itself, only what touches that is hidden.
  FBox Core=Box;
  if(Info->TryGetArrayField(TEXT("room_core_ue"),Room)&&Room->Num()==2){
   const auto &Low=(*Room)[0]->AsArray(),&High=(*Room)[1]->AsArray();
   if(Low.Num()==3&&High.Num()==3)
    Core=FBox(FVector(Low[0]->AsNumber(),Low[1]->AsNumber(),Low[2]->AsNumber()),
              FVector(High[0]->AsNumber(),High[1]->AsNumber(),High[2]->AsNumber())).ExpandBy(10.);
  }
  int32 Hidden=0;
  for(TActorIterator<AStaticMeshActor> It(W);It;++It){
   auto* C=It->GetStaticMeshComponent();
   const UStaticMesh* M=C->GetStaticMesh();
   if(!M||!Belongs(M->GetPathName(),Map))continue;
   const FBox B=It->GetComponentsBoundingBox(true);
   if(B.IsValid&&Box.IsInsideOrOn(B.Min)&&Box.IsInsideOrOn(B.Max)&&Core.Intersect(B)&&!It->ActorHasTag(Placed)){
    Hidden++;
    if(!Real){C->SetVisibility(false);continue;}
    It->Tags.Add(Placed);
    C->SetMobility(EComponentMobility::Movable);
    It->AddActorWorldOffset(Move);
    C->SetCollisionEnabled(ECollisionEnabled::NoCollision);
   }
  }
  return Hidden;
 }

 void Lights(UWorld* W,const TSharedPtr<FJsonObject>& Info,FMap& Map,bool Late,bool Day){
  const TSharedPtr<FJsonObject>* Light=nullptr;
  TArray<double> Colour,Travel,Fill;
  if(!Info->TryGetObjectField(TEXT("light"),Light)||!Numbers(*Light,TEXT("color"),Colour,3)||
     !Numbers(*Light,TEXT("travel_ue"),Travel,3)||!Numbers(*Light,TEXT("ambient"),Fill,3))return;
  // Levels below were set on L01_A (_light 1000, _ambient 300). Later maps
  // follow the brightness of their own light_environment.
  const float SunScale=Late?(*Light)->GetNumberField(TEXT("brightness"))/1000.:1.f;
  float FillScale=Late&&Fill.Num()>3?Fill[3]/300.:1.f;
  // One contrast of sun and shade for every map: the sky may not drown the sun
  // of the same map (L02_A has _ambient 700) nor leave its shadows black.
  if(SunScale>0.f)FillScale=FMath::Clamp(FillScale,.5f*SunScale,SunScale);
  if(auto* Sun=W->SpawnActor<ADirectionalLight>(FVector::ZeroVector,FVector(Travel[0],Travel[1],Travel[2]).Rotation())){
   auto* C=CastChecked<UDirectionalLightComponent>(Sun->GetLightComponent());
   C->SetMobility(EComponentMobility::Movable);
   // ADirectionalLight contributes a further -46 degrees on spawn. Use the BSP vector as-is.
   if(FLightLib::Directed()&&Day){
    const FVector Ray(Travel[0],Travel[1],Travel[2]);
    UE_LOG(LogTemp,Display,TEXT("Sun travel before=%s source=%s"),*C->GetForwardVector().ToString(),*Ray.ToString());
    C->SetWorldRotation(Ray.Rotation());
   }
   C->SetLightColor(Srgb(Colour));
   C->SetIntensity(Setting(TEXT("RB_SUN"),10.f)*SunScale);
   // A little wider than the real sun (.5): clear shadows without a knife edge.
   C->SetLightSourceAngle(Setting(TEXT("RB_DAY_SOFT"),1.2f));
   C->SetCastShadows(true);
   C->SetVisibility(false);
   Map.Sun=Sun;
  }
  // _ambient: the sky's own light, captured from the new sky and occluded by Lumen.
  if(auto* Sky=W->SpawnActor<ASkyLight>(FVector::ZeroVector,FRotator::ZeroRotator)){
   auto* C=Sky->GetLightComponent();
   C->SetMobility(EComponentMobility::Movable);
   C->SkyDistanceThreshold=30000.f;
   // The captured sky is blue already; _ambient on top of it made every
   // shadow navy. Same brightness, tint that brings the sum to a soft grey.
   FLinearColor Tint=Srgb(Fill);
   if(Day)Tint=FLinearColor(1.f,.97f,.92f)*(Tint.GetLuminance()/FLinearColor(1.f,.97f,.92f).GetLuminance());
   C->SetLightColor(Tint);
   // Use Lumen sky occlusion to open shadows under trees. Direct sun
   // and the exposure stay unchanged.
   const float SkyLevel=FLightLib::Directed()?(Day?3.75f:1.25f):1.8f;
   C->SetIntensity(Setting(TEXT("RB_SKY_LIGHT"),SkyLevel)*FillScale);
   C->SetVisibility(false);
   Map.Fill=Sky;
  }
 }

 // Bounced daylight of the streets, which Lumen leaves out: the map's own
 // lightmaps as a grid with six normals (Tools/l01_street.py), zero wherever
 // no sky is seen. Added to opaque surfaces only, no lamps and no shadows.
 // RB_STREET=0 turns it off, RB_STREET_LEVEL scales it. Maps of AshenLightLib.h
 // take fill.bin (Tools/light_fill.py): the same grid for rooms and nights too.
 void Streets(UWorld* W,const FString& Base,int32 I){
  if(I==0||Setting(TEXT("RB_STREET"),1.f)==0.f)return;
  struct FHead{ANSICHAR Magic[4];int32 Size[3];float Cell,Origin[3],Limit;} Head;
  TArray<uint8> Bytes;
  const FString Folder=Base/(FString(MapTag(I))+TEXT("Lights"));
  auto ReadGrid=[&](const TCHAR* File){
   if(!FFileHelper::LoadFileToArray(Bytes,*(Folder/File),FILEREAD_Silent)||Bytes.Num()<int32(sizeof(Head)))return false;
   FMemory::Memcpy(&Head,Bytes.GetData(),sizeof(Head));
   for(int32 S:Head.Size)if(S<1||S>512)return false;
   for(float V:Head.Origin)if(!FMath::IsFinite(V))return false;
   const int64 Size=int64(Head.Size[0])*Head.Size[1]*Head.Size[2]*24;
   return !FMemory::Memcmp(Head.Magic,"AST1",4)&&Head.Size[2]*6<=2048&&Head.Cell>0.f&&
          FMath::IsFinite(Head.Cell)&&FMath::IsFinite(Head.Limit)&&Bytes.Num()==int64(sizeof(Head))+Size;
  };
  const bool Filled=FLightLib::Get().Fill(I)&&ReadGrid(TEXT("fill.bin"));
  if(!Filled&&!ReadGrid(TEXT("street.bin")))return;
  const int32 Depth=Head.Size[2]*6;
  const int64 Length=Bytes.Num()-sizeof(Head);
  auto* Parent=LoadObject<UMaterialInterface>(nullptr,TEXT("/Game/Street/M_Street.M_Street"),nullptr,LOAD_NoWarn);
  auto* Grid=Parent?UVolumeTexture::CreateTransient(Head.Size[0],Head.Size[1],Depth,PF_B8G8R8A8):nullptr;
  auto* Volume=Grid?W->SpawnActor<APostProcessVolume>():nullptr;
  if(!Volume)return;
  Grid->SRGB=false;Grid->NeverStream=true;Grid->Filter=TF_Bilinear;
  auto& Data=Grid->GetPlatformData()->Mips[0].BulkData;
  const bool Day=DayMap(I);
  const bool Night=!Day&&!FLightLib::Get().Sunless(I);
  if(Filled&&FLightLib::Directed()){
   // fill.bin stores the square root of reflected light in BGRA.
   // At night, leave a cooler half-tone in rooms while the fire remains
   // the warm key. Black samples are never lifted.
   uint8* P=Bytes.GetData()+sizeof(Head);
   for(int64 At=0;At<Length;At+=4){
    const float Warm=FMath::SmoothStep(.04f,.34f,(P[At+2]-P[At])/FMath::Max(float(P[At+2]),1.f));
    for(int32 J=0;J<3;++J){
     const float Lift=Night?(J==0?.86f:J==1?.48f:.33f):1.14f;
     P[At+J]=uint8(FMath::Min(255,FMath::RoundToInt(P[At+J]*(1.f+Lift*Warm))));
    }
   }
  }
  FMemory::Memcpy(Data.Lock(LOCK_READ_WRITE),Bytes.GetData()+sizeof(Head),Length);
  Data.Unlock();
  Grid->UpdateResource();
  auto* M=UMaterialInstanceDynamic::Create(Parent,Volume);
  M->SetTextureParameterValue(TEXT("Grid"),Grid);
  M->SetVectorParameterValue(TEXT("Origin"),FLinearColor(Head.Origin[0],Head.Origin[1],Head.Origin[2]));
  M->SetVectorParameterValue(TEXT("Size"),FLinearColor(Head.Size[0],Head.Size[1],Head.Size[2]));
  M->SetScalarParameterValue(TEXT("Cell"),Head.Cell);
  const float Bounce=FLightLib::Directed()?(Day?.47f:Night?.55f:.28f):(Day?1.15f:1.f);
  M->SetScalarParameterValue(TEXT("Level"),Head.Limit*Setting(TEXT("RB_STREET_LEVEL"),Bounce));
  const TSharedPtr<FJsonObject>* Own=nullptr;
  if(Maps[I].Info.IsValid()&&Maps[I].Info->TryGetObjectField(TEXT("map_fog"),Own)){
   const double Begin=(*Own)->GetNumberField(TEXT("start")),End=(*Own)->GetNumberField(TEXT("end"));
   M->SetScalarParameterValue(TEXT("FogStart"),Begin*2.54);
   M->SetScalarParameterValue(TEXT("FogHalf"),(*Own)->GetIntegerField(TEXT("enabled"))&&End>Begin?(End-Begin)*1.27:1.e9);
  }
  Volume->bUnbound=true;Volume->bEnabled=false;
  Volume->Settings.WeightedBlendables.Array.Add(FWeightedBlendable(1.f,M));
  Maps[I].Street=Volume;
  if(Filled)UE_LOG(LogTemp,Display,TEXT("Fill %s grid=%dx%dx%d cell=%.0f"),MapTag(I),Head.Size[0],Head.Size[1],Head.Size[2],Head.Cell);
 }

 // Black faces of the map (Tools/black_faces.py): floors of chasms and backs of
 // openings. The map import leaves out every tools/ material, so the sky showed
 // through them. L00 to L02_B1 keep their accepted look. RB_BLACK=0 turns it off.
 void Black(UWorld* W,const FString& Base,int32 I){
  TArray<uint8> Bytes;
  if(I<=3||Maps[I].Dark.IsValid()||Setting(TEXT("RB_BLACK"),1.f)==0.f||
     !FFileHelper::LoadFileToArray(Bytes,*(Base/(FString(MapTag(I))+TEXT("Lights/black.bin"))),FILEREAD_Silent)||
     Bytes.Num()<40||Bytes.Num()>(4<<20)||FMemory::Memcmp(Bytes.GetData(),"ABK1",4)||(Bytes.Num()-4)%36)return;
  auto* Parent=Material(TEXT("M_SkyBox"));
  TArray<FVector> P;TArray<int32> Indices;
  for(int32 At=4;At<Bytes.Num();At+=12){
   float V[3];FMemory::Memcpy(V,Bytes.GetData()+At,12);
   if(!FMath::IsFinite(V[0])||!FMath::IsFinite(V[1])||!FMath::IsFinite(V[2]))return;
   Indices.Add(P.Num());P.Emplace(V[0],V[1],V[2]);
  }
  auto* A=Parent?W->SpawnActor<AActor>():nullptr;
  if(!A)return;
  auto* C=NewObject<UProceduralMeshComponent>(A);
  A->SetRootComponent(C);
  C->SetCollisionEnabled(ECollisionEnabled::NoCollision);
  C->SetCastShadow(false);
  C->RegisterComponent();
  auto* M=UMaterialInstanceDynamic::Create(Parent,A);
  M->SetScalarParameterValue(TEXT("Gain"),0.f);
  C->CreateMeshSection(0,P,Indices,TArray<FVector>(),TArray<FVector2D>(),TArray<FColor>(),TArray<FProcMeshTangent>(),false);
  C->SetMaterial(0,M);
  A->SetActorHiddenInGame(Active!=I);
  Maps[I].Dark=A;
  UE_LOG(LogTemp,Display,TEXT("Black %s triangles=%d"),MapTag(I),Indices.Num()/3);
 }

 // Height fog of env_fog_controller: everything below fogstart_height turns to
 // fogcolor_height, fully at fogend_height. The false floors of the chasms are
 // plain black brushes and rely on it. Only for classes with "height_fog" in
 // patterns.json. RB_HEIGHT_FOG scales it, 0 turns it off.
 void Deep(UWorld* W,int32 I){
  if(FarLook.Ready(I))return;
  const float Level=Setting(TEXT("RB_HEIGHT_FOG"),1.f);
  const TSharedPtr<FJsonObject>* Own=nullptr;
  TArray<double> C;double On=0.,Top=0.,Bottom=0.;
  if(I<2||Level<=0.f||!Maps[I].Info.IsValid()||!Maps[I].Info->TryGetObjectField(TEXT("map_fog"),Own)||
     !(*Own)->TryGetNumberField(TEXT("height_fog"),On)||On<=0.||!Numbers(*Own,TEXT("height_color"),C,3)||
     !(*Own)->TryGetNumberField(TEXT("height_start"),Top)||!(*Own)->TryGetNumberField(TEXT("height_end"),Bottom)||Top<=Bottom)return;
  auto* Parent=LoadObject<UMaterialInterface>(nullptr,TEXT("/Game/SharedMats/M_height_fog.M_height_fog"),nullptr,LOAD_NoWarn);
  auto* Volume=Parent?W->SpawnActor<APostProcessVolume>():nullptr;
  if(!Volume)return;
  auto* M=UMaterialInstanceDynamic::Create(Parent,Volume);
  M->SetScalarParameterValue(TEXT("Top"),(Top+416.)*2.54);
  M->SetScalarParameterValue(TEXT("Bottom"),(Bottom+416.)*2.54);
  M->SetScalarParameterValue(TEXT("Level"),Level*On);
  M->SetScalarParameterValue(TEXT("Cutoff"),FogCutoff);
  M->SetVectorParameterValue(TEXT("Tint"),Srgb(C));
  Volume->bUnbound=true;Volume->bEnabled=false;
  Volume->Settings.WeightedBlendables.Array.Add(FWeightedBlendable(1.f,M));
  Maps[I].Depths=Volume;
 }

 // Colour correction of the original (Tools/l01_lights.py): warm tables for
 // streets and rooms, with the map's weights, blended by distance.
 // RB_DAY_LUT=1 is the original strength on every map.
 void Correction(UWorld* W,const FString& Base,int32 I){
  if(!DayMap(I))return;
  TArray<uint8> Bytes;int32 Count[2]={};
  if(!FFileHelper::LoadFileToArray(Bytes,*(Base/(FString(MapTag(I))+TEXT("Lights/correction.bin"))),FILEREAD_Silent)||
     Bytes.Num()<12||FMemory::Memcmp(Bytes.GetData(),"ACC1",4))return;
  FMemory::Memcpy(Count,Bytes.GetData()+4,8);
  constexpr int32 Side=256*16*4;
  if(Count[0]<1||Count[0]>256||Count[1]<1||Count[1]>4||
     Bytes.Num()!=12+Count[0]*int32(sizeof(FMap::FPoint))+Count[1]*Side)return;
  TArray<FMap::FPoint> Points;Points.SetNumUninitialized(Count[0]);
  FMemory::Memcpy(Points.GetData(),Bytes.GetData()+12,Count[0]*sizeof(FMap::FPoint));
  for(const auto& P:Points)if(P.Table<0||P.Table>=Count[1]||!(P.Far>P.Near))return;
  const uint8* Pixels=Bytes.GetData()+12+Count[0]*sizeof(FMap::FPoint);
  for(int32 T=0;T<Count[1];T++){
   auto* Table=UTexture2D::CreateTransient(256,16,PF_B8G8R8A8);
   auto* Volume=Table?W->SpawnActor<APostProcessVolume>():nullptr;
   if(!Volume)return;
   Table->SRGB=false;Table->NeverStream=true;Table->Filter=TF_Bilinear;
   Table->AddressX=TA_Clamp;Table->AddressY=TA_Clamp;
   auto& Data=Table->GetPlatformData()->Mips[0].BulkData;
   FMemory::Memcpy(Data.Lock(LOCK_READ_WRITE),Pixels+T*Side,Side);
   Data.Unlock();
   Table->UpdateResource();
   Volume->bUnbound=true;Volume->bEnabled=false;Volume->Priority=20.f+T;
   Volume->Settings.bOverride_ColorGradingLUT=true;Volume->Settings.ColorGradingLUT=Table;
   Volume->Settings.bOverride_ColorGradingIntensity=true;Volume->Settings.ColorGradingIntensity=1.f;
   Maps[I].Tables.Add(Volume);
  }
  Maps[I].Points=MoveTemp(Points);
 }
 void Correct(FMap& Map,const FVector& Camera){
  if(Map.Tables.IsEmpty())return;
  const FVector Eye(Camera.X/2.54+1408.,320.-Camera.Y/2.54,Camera.Z/2.54-416.);
  float Weight[4]={};
  for(const auto& P:Map.Points){
   const float D=FVector::Dist(Eye,FVector(P.At[0],P.At[1],P.At[2]));
   Weight[P.Table]=FMath::Max(Weight[P.Table],P.Weight*FMath::Clamp((P.Far-D)/(P.Far-P.Near),0.f,1.f));
  }
  // Our one factor on top of the map's weights (L00, L01_A, L02_A).
  static constexpr float Strength[]={0.f,.3f,1.f};
  static const float Forced=Setting(TEXT("RB_DAY_LUT"),-1.f);
  const float Scale=Forced>=0.f?Forced:Active<int32(UE_ARRAY_COUNT(Strength))?Strength[Active]:1.f;
  for(int32 T=0;T<Map.Tables.Num();T++)if(auto* V=Map.Tables[T].Get()){
   V->BlendWeight=FMath::Clamp(Weight[T]*Scale,0.f,1.f);
   V->bEnabled=V->BlendWeight>0.f;
  }
 }

 // L00 keeps the shared fog. L01_A: env_fog_controller 81 102 123, linear
 // from 1000 to 8000 units, approximated by an exponential with half
 // transmission near the middle of that range.
 void ApplyFog(int32 Map){
  auto* F=Fog.Get();
  if(!F||FarLook.Show(Map,F,FogCutoff,Maps[Map].Street.Get()))return;
  const bool Outside=Map!=0;
  float Thick=0.11f,From=2540.f;
  FLinearColor Colour(0.084f,0.133f,0.198f);
  // Later maps: the same approximation of their own env_fog_controller.
  const TSharedPtr<FJsonObject>* Own=nullptr;
  TArray<double> C;
  if(Map>1&&Maps[Map].Info.IsValid()&&Maps[Map].Info->TryGetObjectField(TEXT("map_fog"),Own)&&Numbers(*Own,TEXT("color"),C,3)){
   const double Begin=(*Own)->GetNumberField(TEXT("start")),End=(*Own)->GetNumberField(TEXT("end"));
   Colour=Srgb(C);From=Begin*2.54;
   Thick=(*Own)->GetIntegerField(TEXT("enabled"))&&End>Begin?0.11*7000./(End-Begin):0.;
  }
  if(DayMap(Map)&&Setting(TEXT("RB_DAY_FOG"),1.f)!=0.f){
   // Autumn haze: greyer than the fog colour of the map, and it begins
   // nearer, so distance reads as air instead of black. RB_DAY_FOG=0: the map's own fog.
   Colour=FMath::Lerp(Colour,FLinearColor(1.f,.93f,.82f)*Colour.GetLuminance(),.55f);
   From*=.8f;
  }
  F->SetFogDensity(Outside?Thick:Density);
  F->SetFogHeightFalloff(Outside?0.01f:Falloff);
  F->SetStartDistance(Outside?From:Start);
  F->SetFogMaxOpacity(Outside?0.9f:Opacity);
  // L00: this flat colour shows only past the 30 m haze volume. The first
  // blue one painted the tower tops as flat cut-outs on the black sky
  // (RB_FARFOG=0 returns to it); a trace of stone grey lets them go dark.
  const bool Neutral=Setting(TEXT("RB_FARFOG"),1.f)!=0.f;
  F->SetFogInscatteringColor(Outside?Colour:
   Neutral?FLinearColor(.36f,.36f,.31f)*Setting(TEXT("RB_FARFOG_LEVEL"),.03f):Inscattering);
  F->SetFogCutoffDistance(FogCutoff);
 }

 static const TArray<TSharedPtr<FJsonValue>>* ReadMaps(const FString& Path,TSharedPtr<FJsonObject>& Root,int32 Count){
  FString Text;const TArray<TSharedPtr<FJsonValue>>* List=nullptr;
  return FFileHelper::LoadFileToString(Text,*Path)&&
   FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Text),Root)&&Root.IsValid()&&
   Root->TryGetArrayField(TEXT("maps"),List)&&List->Num()==Count?List:nullptr;
 }
 void LoadMap(UWorld* W,const FString& Base,const FString& Folder,int32 I,const TSharedPtr<FJsonObject>& Info){
  {
   const TSharedPtr<FJsonObject>* Own=nullptr;
   FLightLib::Get().Sun(I,Info->TryGetObjectField(TEXT("light"),Own)?float((*Own)->GetNumberField(TEXT("brightness"))):0.f);
  }
  FLightLib::Get().Sky(I,Info);
  const FString Tag=MapTag(I);
  Maps[I].Dome=Mesh(W,Base,Folder,Tag+TEXT("_sky.bin"),Info);
  FVector Move;
  const bool Real=RealRoom(Info,Move);
  if(!Real)Maps[I].Room=Mesh(W,Base,Folder,Tag+TEXT("_room.bin"),Info);
  if(auto* Room=Maps[I].Room.Get())Room->SetActorScale3D(FVector(Push));
  FFarLook::Horizon(Maps[I].Room.Get(),Info);
  Maps[I].Info=Info;
  const int32 Hidden=Real||Maps[I].Room.IsValid()?HideRoom(W,Info,I):0;
  Lights(W,Info,Maps[I],I>1,DayMap(I));
  Streets(W,Base,I);
  Deep(W,I);
  Correction(W,Base,I);
  UE_LOG(LogTemp,Display,TEXT("Sky %s dome=%d room=%d real=%d hidden=%d sun=%d street=%d depths=%d"),*Tag,
    Maps[I].Dome.IsValid(),Maps[I].Room.IsValid(),Real,Hidden,Maps[I].Sun.IsValid(),Maps[I].Street.IsValid(),Maps[I].Depths.IsValid());
 }

public:
 void Load(UWorld* W,const FString& Base){
  // RB_SKY=0 keeps the old picture (for comparisons).
  if(!W||Loaded||Setting(TEXT("RB_SKY"),1.f)==0.f)return;
  TSharedPtr<FJsonObject> Root;
  const auto* List=ReadMaps(Base/TEXT("Sky/sky.json"),Root,2);
  if(!List||!Material(TEXT("M_SkyBox")))return;
  for(TActorIterator<AExponentialHeightFog> It(W);It;++It){
   auto* F=It->GetComponent();
   Fog=F;
   Density=F->FogDensity;Falloff=F->FogHeightFalloff;Start=F->StartDistance;
   Opacity=F->FogMaxOpacity;Inscattering=F->FogInscatteringLuminance;
   break;
  }
  for(int32 I=0;I<2;I++){
   const auto Info=(*List)[I]->AsObject();
   if(Info.IsValid())LoadMap(W,Base,TEXT("Sky"),I,Info);
   if(I==1)FirstInfo=Info;
  }
  Quiet=Setting(TEXT("RB_FAR"),1.f)!=0.f;
  if(Quiet){
   auto* Dim=LoadObject<UMaterialInterface>(nullptr,TEXT("/Game/L00Far/M_Far.M_Far"),nullptr,LOAD_NoWarn);
   auto* Volume=Dim?W->SpawnActor<APostProcessVolume>():nullptr;
   if(Volume){
    Volume->bUnbound=true;Volume->bEnabled=false;
    auto* M=UMaterialInstanceDynamic::Create(Dim,Volume);
    M->SetScalarParameterValue(TEXT("Start"),Setting(TEXT("RB_FAR_START"),1500.f));
    M->SetScalarParameterValue(TEXT("End"),Setting(TEXT("RB_FAR_END"),3200.f));
    M->SetScalarParameterValue(TEXT("Keep"),Setting(TEXT("RB_FAR_KEEP"),.35f));
    Volume->Settings.WeightedBlendables.Array.Add(FWeightedBlendable(1.f,M));
    Far=Volume;
   }
   UE_LOG(LogTemp,Display,TEXT("Far dark=%d"),Far.IsValid());
  }
  Loaded=true;
 }

 // The scene of this map was spawned after Load (RB_DEFER_L01). Maps after
 // L01_A get their whole sky here.
 int32 HideLate(UWorld* W,const FString& Base,int32 Map){
  if(Loaded&&W&&Map==1&&!Maps[1].Info.IsValid()&&FirstInfo.IsValid())LoadMap(W,Base,TEXT("Sky"),1,FirstInfo);
  if(Loaded&&W&&Map>1&&!Maps[Map].Info.IsValid()){
   const FString Folder=FString(MapTag(Map))+TEXT("Sky");
   TSharedPtr<FJsonObject> Root;
   if(const auto* List=ReadMaps(Base/Folder/TEXT("sky.json"),Root,1))if((*List)[0]->Type==EJson::Object)
    LoadMap(W,Base,Folder,Map,(*List)[0]->AsObject());
   // Caves and crypts without a sky still have their bounced light.
   if(!Maps[Map].Info.IsValid()&&!Maps[Map].Street.IsValid())Streets(W,Base,Map);
  }
  if(Loaded&&W)Black(W,Base,Map);
  if(Loaded)FarLook.Cull(W,Map,[Map](const FString& Path){return Belongs(Path,Map);});
  FVector Move;
  return Loaded&&W&&Maps[Map].Info.IsValid()&&(Maps[Map].Room.IsValid()||RealRoom(Maps[Map].Info,Move))?HideRoom(W,Maps[Map].Info,Map):0;
 }

 // The map was left; HideLate brings its sky back.
 void Unload(int32 Map){
  FMap& M=Maps[Map];
  auto Drop=[](AActor* A){if(A)A->Destroy();};
  Drop(M.Dome.Get());Drop(M.Room.Get());Drop(M.Dark.Get());Drop(M.Sun.Get());Drop(M.Fill.Get());Drop(M.Street.Get());Drop(M.Depths.Get());
  for(auto& T:M.Tables)Drop(T.Get());
  M=FMap();
  if(Active==Map)Active=-1;
 }

 // Cheap to call every frame; works only on a change.
 void Show(int32 MapIndex,bool Visible){
  const int32 Wanted=Loaded&&Visible&&MapIndex>=0&&MapIndex<MapCount?MapIndex:-1;
  if(Wanted==Active)return;
  Active=Wanted;
  for(int32 I=0;I<MapCount;I++){
   const bool On=I==Active;
   if(auto* A=Maps[I].Dome.Get())A->SetActorHiddenInGame(!On);
   if(auto* A=Maps[I].Room.Get())A->SetActorHiddenInGame(!On||(Quiet&&I==0));
   if(auto* A=Maps[I].Dark.Get())A->SetActorHiddenInGame(!On);
   if(auto* A=Maps[I].Sun.Get())A->GetLightComponent()->SetVisibility(On);
   if(auto* A=Maps[I].Fill.Get())A->GetLightComponent()->SetVisibility(On);
   if(auto* A=Maps[I].Street.Get())A->bEnabled=On;
   if(auto* A=Maps[I].Depths.Get())A->bEnabled=On;
   for(auto& T:Maps[I].Tables)if(auto* A=T.Get())A->bEnabled=false;   // Tick turns them on
  }
  if(auto* V=Far.Get())V->bEnabled=Active==0;
  if(Active<0)return;
  ApplyFog(Active);
  Recapture();
 }
 void Recapture(){
  if(Active<0)return;
  if(auto* A=Maps[Active].Fill.Get())A->GetLightComponent()->RecaptureSky();
 }

 // FG01 of a sample (AshenFar.h), null without one.
 void GameFog(int32 Map,uint32 Gen,const uint8* Bytes){FarLook.Receive(Map,Gen,Bytes);}

 void Tick(const FVector& Camera){
  if(Active<0)return;
  FarLook.Tick();
  Correct(Maps[Active],Camera);
  if(auto* A=Maps[Active].Dome.Get())A->SetActorLocation(Camera);
  // Vertices are at the apparent size: world = eye + Push*(vertex - eye).
  if(auto* A=Maps[Active].Room.Get())A->SetActorLocation(Camera*(1.-Push));
 }
};
}
