#pragma once

#include "CoreMinimal.h"
#include "Components/StaticMeshComponent.h"
#include "Engine/StaticMesh.h"
#include "Engine/StaticMeshActor.h"
#include "HAL/PlatformMisc.h"
#include "Misc/FileHelper.h"
#include "Serialization/JsonSerializer.h"

namespace Ashen {

// L00 parts no other exporter draws (Tools/l00_extras.py): overlays and
// decals as mesh decals, black/white tools faces, the item_crate, and the
// unlit skin of some spider lamps. RB_EXTRAS=0 keeps the old picture.
// New actors join the scene's static list, so scene switching hides them.
// Returns the number of actors added plus lamps changed.
template<class TMesh>
int32 LoadExtras(const FString& Base,TArray<AStaticMeshActor*>& Static,bool Hidden,TMesh&& Mesh,bool Relief=false){
 if(FPlatformMisc::GetEnvironmentVariable(TEXT("RB_EXTRAS"))==TEXT("0"))return 0;
 const FString Dir=Base/TEXT("L00Extras");
 FString Json;TSharedPtr<FJsonObject> Root;
 if(!FPaths::FileExists(Dir/TEXT("ready.json"))||
    !FFileHelper::LoadFileToString(Json,*(Dir/TEXT("extras.json")))||
    !FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Json),Root)||!Root.IsValid())return 0;
 auto Asset=[Relief](const FString& Name){
  const FString Path=FString::Printf(TEXT("/Game/L00Extras/Extras/StaticMeshes/%s.%s"),*Name,*Name);
  // Overlays cut to the stone relief, only while that relief is drawn.
  if(Relief&&Name.StartsWith(TEXT("Decal_")))
   if(UStaticMesh* M=LoadObject<UStaticMesh>(nullptr,*FString::Printf(TEXT("/Game/L00Walls/%s.%s"),*Name,*Name),nullptr,LOAD_NoWarn|LOAD_Quiet|LOAD_NoRedirects))return M;
  return LoadObject<UStaticMesh>(nullptr,*Path,nullptr,LOAD_NoWarn|LOAD_NoRedirects);
 };
 auto Vector=[](const TArray<TSharedPtr<FJsonValue>>& V){
  return V.Num()==3?FVector(V[0]->AsNumber(),V[1]->AsNumber(),V[2]->AsNumber()):FVector::ZeroVector;
 };
 int32 Count=0;
 const TArray<TSharedPtr<FJsonValue>>* Rows=nullptr;
 if(Root->TryGetArrayField(TEXT("parts"),Rows))for(const auto& Row:*Rows){
  const TSharedPtr<FJsonObject> Part=Row->AsObject();
  if(!Part.IsValid()||Part->GetStringField(TEXT("kind"))==TEXT("prop"))continue;
  if(UStaticMesh* M=Asset(Part->GetStringField(TEXT("mesh")))){
   AStaticMeshActor* A=Mesh(M,FVector::ZeroVector,FRotator::ZeroRotator,false);
   A->GetStaticMeshComponent()->SetCastShadow(false);
   A->SetActorHiddenInGame(Hidden);Static.Add(A);++Count;
  }
 }
 if(Root->TryGetArrayField(TEXT("instances"),Rows))for(const auto& Row:*Rows){
  const TSharedPtr<FJsonObject> Item=Row->AsObject();
  if(!Item.IsValid())continue;
  if(UStaticMesh* M=Asset(Item->GetStringField(TEXT("mesh")))){
   const FVector R=Vector(Item->GetArrayField(TEXT("rot")));
   AStaticMeshActor* A=Mesh(M,Vector(Item->GetArrayField(TEXT("pos"))),FRotator(R.X,R.Y,R.Z),false);
   A->SetActorHiddenInGame(Hidden);Static.Add(A);++Count;
  }
 }
 UStaticMesh* Dark=Asset(TEXT("Lamp_dark"));
 if(Dark&&Root->TryGetArrayField(TEXT("replaced"),Rows))for(const auto& Row:*Rows){
  const auto& V=Row->AsArray();if(V.Num()!=2)continue;
  const FString Name=V[0]->AsString();const FVector At=Vector(V[1]->AsArray());
  for(AStaticMeshActor* A:Static){
   UStaticMesh* M=A->GetStaticMeshComponent()->GetStaticMesh();
   if(M&&M->GetName()==Name&&FVector::Dist(A->GetActorLocation(),At)<5.f){
    A->GetStaticMeshComponent()->SetMaterial(0,Dark->GetMaterial(0));++Count;break;
   }
  }
 }
 return Count;
}

} // namespace Ashen
