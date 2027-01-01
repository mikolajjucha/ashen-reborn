#pragma once

#include "CoreMinimal.h"
#include "Components/StaticMeshComponent.h"
#include "Engine/StaticMesh.h"
#include "Engine/StaticMeshActor.h"
#include "HAL/PlatformMisc.h"
#include "HAL/PlatformTime.h"
#include "Misc/FileHelper.h"
#include "Serialization/JsonSerializer.h"

namespace Ashen {

// info_overlay and infodecal of L01_A and later maps as mesh decals (Tools/l01_decals.py);
// the L00 ones come with LoadExtras. RB_L01_DECALS=0 keeps the old picture.
// The actors join the static list of the map, so scene switching shows and hides them.
// Returns the number of actors added.
template<class TMesh>
int32 LoadDecals(const FString& Base,const TCHAR* Tag,TArray<AStaticMeshActor*>& Static,TMesh&& Mesh){
 if(FPlatformMisc::GetEnvironmentVariable(TEXT("RB_L01_DECALS"))==TEXT("0"))return 0;
 const FString Folder=FString(Tag)+TEXT("Decals"),Dir=Base/Folder;
 const double Start=FPlatformTime::Seconds();
 FString Json;TSharedPtr<FJsonObject> Root;
 if(!FPaths::FileExists(Dir/TEXT("ready.json"))||
    !FFileHelper::LoadFileToString(Json,*(Dir/TEXT("decals.json")))||
    !FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Json),Root)||!Root.IsValid())return 0;
 int32 Count=0;
 const TArray<TSharedPtr<FJsonValue>>* Parts=nullptr;
 if(Root->TryGetArrayField(TEXT("parts"),Parts))for(const auto& Row:*Parts){
  const TSharedPtr<FJsonObject> Part=Row->AsObject();
  // A late one waits for its Activate: a slot of AshenEntities.h draws it.
  if(!Part.IsValid()||Part->HasField(TEXT("late")))continue;
  const FString Name=Part->GetStringField(TEXT("mesh"));
  const FString Path=FString::Printf(TEXT("/Game/%s/Decals/StaticMeshes/%s.%s"),*Folder,*Name,*Name);
  UStaticMesh* M=LoadObject<UStaticMesh>(nullptr,*Path,nullptr,LOAD_NoWarn|LOAD_NoRedirects);
  if(!M)continue;
  // Spawned after the scene was hidden: stays hidden until it is shown.
  AStaticMeshActor* A=Mesh(M,FVector::ZeroVector,FRotator::ZeroRotator,false);
  UStaticMeshComponent* C=A->GetStaticMeshComponent();
  C->SetCastShadow(false);
  // Render order of overlapping overlays, as in the BSP.
  C->SetTranslucentSortPriority(Part->GetIntegerField(TEXT("order")));
  A->SetActorHiddenInGame(true);Static.Add(A);++Count;
 }
 UE_LOG(LogTemp,Display,TEXT("Reborn %s actors=%d load_ms=%.1f"),*Folder,Count,1000.*(FPlatformTime::Seconds()-Start));
 return Count;
}

} // namespace Ashen
