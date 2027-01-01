#pragma once

#include "CoreMinimal.h"
#include "Dom/JsonObject.h"
#include "Engine/StaticMesh.h"
#include "HAL/PlatformMisc.h"
#include "Misc/FileHelper.h"
#include "Misc/Paths.h"
#include "Serialization/JsonReader.h"
#include "Serialization/JsonSerializer.h"
#include "UObject/UObjectGlobals.h"

namespace Ashen {

// Rocks carved anew inside the old shapes (Tools/new_rocks.sh, Nanite meshes of
// /Game/NewRocks with their own materials). Private/NewRocks/table.json says
// which mesh of the maps is which rock; the collision stays that of Source.
// RB_NEW_ROCKS=0, no table or no mesh: the old rock.
class FNewRocks {
 TMap<FString,FString> Names;  // package of the old mesh -> new mesh
 int32 Swapped=0;
 double Spent=0.;
public:
 FNewRocks(){
  if(FPlatformMisc::GetEnvironmentVariable(TEXT("RB_NEW_ROCKS"))==TEXT("0"))return;
  FString Text;TSharedPtr<FJsonObject> Root;const TSharedPtr<FJsonObject>* Rows=nullptr;
  const FString Base=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_BASE"));
  if(!FFileHelper::LoadFileToString(Text,*(Base/TEXT("NewRocks/table.json")),FFileHelper::EHashOptions::None,FILEREAD_Silent)||
     !FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Text),Root)||!Root.IsValid()||
     !Root->TryGetObjectField(TEXT("meshes"),Rows))return;
  for(const auto& Row:(*Rows)->Values)Names.Add(FString(Row.Key),Row.Value->AsString());
 }
 // The mesh to draw instead of this one; itself when it is no rock of ours.
 UStaticMesh* Find(UStaticMesh* Old){
  const FString* Name=Old&&Names.Num()?Names.Find(Old->GetOutermost()->GetName()):nullptr;
  if(!Name)return Old;
  const double T0=FPlatformTime::Seconds();
  UStaticMesh* New=LoadObject<UStaticMesh>(nullptr,*FString::Printf(TEXT("/Game/NewRocks/%s.%s"),**Name,**Name),nullptr,LOAD_NoWarn|LOAD_Quiet);
  Spent+=FPlatformTime::Seconds()-T0;
  if(!New)return Old;
  ++Swapped;
  return New;
 }
 // For the log, once a map is made; starts a new count.
 FString Summary(){
  const FString Text=FString::Printf(TEXT("NewRocks swapped=%d known=%d load_ms=%.1f"),Swapped,Names.Num(),1000.*Spent);
  Swapped=0;Spent=0.;
  return Text;
 }
};

} // namespace Ashen
