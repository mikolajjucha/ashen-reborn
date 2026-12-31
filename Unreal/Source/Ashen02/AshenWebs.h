#pragma once

#include "CoreMinimal.h"
#include "Components/StaticMeshComponent.h"
#include "Engine/StaticMeshActor.h"
#include "Materials/MaterialInstanceDynamic.h"
#include "Misc/FileHelper.h"
#include "Serialization/JsonSerializer.h"

namespace Ashen {

// The game's cobwebs are $translucent $additive: faint lit silk, not the
// solid masked sheets of the generic import. Materials and their brightness
// come from Tools/l00_break.sh; RB_WEBS=0 or a missing cache changes nothing.
class FWebs {
 TArray<TWeakObjectPtr<UMaterialInstanceDynamic>> Made;
 float Time=0.f;
public:
 int32 Load(const FString& Base,const TArray<AStaticMeshActor*>& Actors){
  if(FPlatformMisc::GetEnvironmentVariable(TEXT("RB_WEBS"))==TEXT("0"))return 0;
  FString Text;TSharedPtr<FJsonObject> Root;const TSharedPtr<FJsonObject>* Webs=nullptr;
  if(!FFileHelper::LoadFileToString(Text,*(Base/TEXT("L00Break/break.json")))||
     !FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Text),Root)||!Root.IsValid()||
     !Root->TryGetObjectField(TEXT("webs"),Webs))return 0;
  auto* Parent=LoadObject<UMaterialInterface>(nullptr,TEXT("/Game/L00Break/M_Web.M_Web"),nullptr,LOAD_NoWarn);
  if(!Parent)return 0;
  TMap<FString,UMaterialInstanceDynamic*> Cache;
  int32 Count=0;
  for(AStaticMeshActor* A:Actors){
   auto* C=A->GetStaticMeshComponent();
   int32 Silk=0;
   for(int32 I=0;I<C->GetNumMaterials();++I){
    const UMaterialInterface* Old=C->GetMaterial(I);
    if(!Old||!Old->GetPathName().StartsWith(TEXT("/Game/L00")))continue;
    const FString Name=Old->GetName();
    double Mean=0.;
    if(!(*Webs)->TryGetNumberField(Name,Mean))continue;
    UMaterialInstanceDynamic* MID=Cache.FindRef(Name);
    if(!MID){
     FString Short=Name;Short.RemoveFromStart(TEXT("M_"));
     const FString Path=FString::Printf(TEXT("/Game/L00Materials/Details/Details/Textures/%s_D.%s_D"),*Short,*Short);
     auto* D=LoadObject<UTexture>(nullptr,*Path,nullptr,LOAD_NoWarn);
     if(!D)continue;
     MID=UMaterialInstanceDynamic::Create(Parent,C);
     MID->SetTextureParameterValue(TEXT("D"),D);
     MID->SetScalarParameterValue(TEXT("Mean"),float(Mean));
     Cache.Add(Name,MID);Made.Add(MID);
    }
    if(!Silk)C->SetForceDisableNanite(true);
    C->SetMaterial(I,MID);++Silk;
   }
   if(!Silk)continue;
   // Translucent slots cannot be drawn by Nanite. Pure webs cast no shadow;
   // the tomb with webs keeps the shadow of its stone.
   if(Silk==C->GetNumMaterials())C->SetCastShadow(false);
   Count+=Silk;
  }
  return Count;
 }
 // Dt is zero while paused.
 void Tick(float Dt){
  if(Dt<=0.f)return;
  Time+=FMath::Min(Dt,.1f);
  for(auto& M:Made)if(M.IsValid())M->SetScalarParameterValue(TEXT("SwayTime"),Time);
 }
};

} // namespace Ashen
