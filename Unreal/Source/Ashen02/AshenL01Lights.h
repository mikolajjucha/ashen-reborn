#pragma once

#include "CoreMinimal.h"
#include "Components/PointLightComponent.h"
#include "Components/SpotLightComponent.h"
#include "Dom/JsonObject.h"
#include "Engine/PointLight.h"
#include "Engine/SpotLight.h"
#include "Engine/World.h"
#include "HAL/PlatformMisc.h"
#include "Misc/FileHelper.h"
#include "Misc/Paths.h"
#include "Serialization/JsonSerializer.h"
#include "AshenLightLib.h"

namespace Ashen {

// Maps with "day" in Bridge/maps.h have the overcast autumn day (AshenSky,
// AshenGrade), and so do maps whose AshenLightLib.h class is a day; RB_DAY=0
// is the older blue picture.
inline bool DayMap(int32 Map){
 return Map>0&&Map<MapCount&&(MapRow(Map).Day||FLightLib::Get().Day(Map))&&FPlatformMisc::GetEnvironmentVariable(TEXT("RB_DAY"))!=TEXT("0");
}

// Lamps of L01_A and later maps from the map itself (Tools/l01_lights.py): colours, ranges,
// spot cones and bounce fills. False keeps the old scene.json lamps:
// RB_L01_LIGHTS=0, or no usable file. Rows with "off" (dark until a map
// script lights them) are skipped: UE gets no light events for L01_A.
inline bool L01Lights(UWorld* W,const FString& Base,const TCHAR* Tag,TArray<UPointLightComponent*>& Out){
 if(FPlatformMisc::GetEnvironmentVariable(TEXT("RB_L01_LIGHTS"))==TEXT("0"))return false;
 FString Text;TArray<TSharedPtr<FJsonValue>> Rows;
 if(!FFileHelper::LoadFileToString(Text,*(Base/(FString(Tag)+TEXT("Lights/lights.json"))))||
    !FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Text),Rows)||Rows.IsEmpty())return false;
 auto Triple=[](const TSharedPtr<FJsonObject>& O,const TCHAR* Key,FVector& V){
  const TArray<TSharedPtr<FJsonValue>>* A=nullptr;
  if(!O->TryGetArrayField(Key,A)||A->Num()!=3)return false;
  V=FVector((*A)[0]->AsNumber(),(*A)[1]->AsNumber(),(*A)[2]->AsNumber());
  return !V.ContainsNaN();
 };
 const bool Grid=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_STREET"))!=TEXT("0")&&
  FPaths::FileExists(Base/(FString(Tag)+TEXT("Lights/street.bin")));
 // Check everything first: a bad row must not leave half a set of lamps.
 struct FLamp{FVector At,Colour,Dir;double Cd,Reach,Inner,Outer;bool Shadow,Spot;};
 TArray<FLamp> Lamps;
 for(const auto& Row:Rows){
  if(!Row.IsValid()||Row->Type!=EJson::Object)return false;
  const auto O=Row->AsObject();
  bool Off=false;
  if(O->TryGetBoolField(TEXT("off"),Off)&&Off)continue;
  // Cold shadowless fills along the road: the street grid of AshenSky replaces them.
  bool Street=false;
  if(O->TryGetBoolField(TEXT("street"),Street)&&Street&&Grid)continue;
  FLamp L{};double Shadow=0;
  if(!Triple(O,TEXT("p"),L.At)||!Triple(O,TEXT("c"),L.Colour)||!O->TryGetNumberField(TEXT("cd"),L.Cd)||
     !O->TryGetNumberField(TEXT("r"),L.Reach)||!O->TryGetNumberField(TEXT("s"),Shadow))return false;
  L.Shadow=Shadow>0;
  const TArray<TSharedPtr<FJsonValue>>* Cone=nullptr;
  L.Spot=Triple(O,TEXT("dir"),L.Dir)&&O->TryGetArrayField(TEXT("cone"),Cone)&&Cone->Num()==2;
  if(L.Spot){L.Inner=(*Cone)[0]->AsNumber();L.Outer=(*Cone)[1]->AsNumber();}
  Lamps.Add(L);
 }
 for(const FLamp& L:Lamps){
  ALight* A=L.Spot?static_cast<ALight*>(W->SpawnActor<ASpotLight>(L.At,L.Dir.Rotation())):
   static_cast<ALight*>(W->SpawnActor<APointLight>(L.At,FRotator::ZeroRotator));
  if(!A)continue;
  auto* C=CastChecked<UPointLightComponent>(A->GetLightComponent());
  C->SetMobility(EComponentMobility::Movable);
  // SpawnActor adds the start rotation of ASpotLight, so these cones pointed 90
  // degrees away from the map's direction: the narrow "sunbeam" spots under the
  // roofs of L02_A lit the boards above them. RB_SPOTFIX=0: as before.
  if(L.Spot&&FPlatformMisc::GetEnvironmentVariable(TEXT("RB_SPOTFIX"))!=TEXT("0"))C->SetWorldRotation(L.Dir.Rotation());
  C->SetLightColor(FLinearColor(L.Colour.X,L.Colour.Y,L.Colour.Z));
  C->SetIntensityUnits(ELightUnits::Candelas);
  if(auto* S=Cast<USpotLightComponent>(C)){S->SetInnerConeAngle(L.Inner);S->SetOuterConeAngle(L.Outer);}
  C->SetIntensity(L.Cd);C->SetAttenuationRadius(L.Reach);C->SetSourceRadius(32);C->SetCastShadows(L.Shadow);
  Out.Add(C);
 }
 return true;
}

}
