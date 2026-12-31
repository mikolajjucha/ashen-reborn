#pragma once

#include "CoreMinimal.h"
#include "Engine/StaticMesh.h"
#include "Engine/StaticMeshActor.h"
#include "Misc/FileHelper.h"
#include "Misc/PackageName.h"
#include "Serialization/JsonSerializer.h"

namespace Ashen {

// Optional L00 chest lid and sword driven by CH01 Source observations.
class FChest {
 struct FPart {
  TWeakObjectPtr<AStaticMeshActor> Actor;
  bool Visible=false;
  void Hide(){if(auto* A=Actor.Get())A->SetActorHiddenInGame(true);Visible=false;}
  void Show(const float* V){
   if(auto* A=Actor.Get()){
    const FVector P=FVector(V[0]-1408.f,320.f-V[1],V[2]+416.f)*2.54f;
    const FRotator R(-V[3],-V[4],V[5]);
    A->SetActorLocationAndRotation(P,R,false,nullptr,ETeleportType::TeleportPhysics);
    A->SetActorHiddenInGame(false);Visible=true;
   }
  }
 } Lid,Sword;
 uint32 ActiveGeneration=0;
 int32 PreviousMask=-1;

 // The sword mask exists only between opening and pickup. While it is
 // sent, lay the sword flat inside the chest: the chest's long axis in
 // Source is 15 degrees (105 is the transverse one), the chest centre is
 // (1408.06, -2221.36, 177.28) and the sword centre sits at Z 182 so it
 // stays visible above the bottom. The measured safe length is 48.7
 // Source units, capped here at 46.
 void ShowSwordInChest(){
  auto* A=Sword.Actor.Get();
  if(!A)return;
  UStaticMesh* Mesh=A->GetStaticMeshComponent()->GetStaticMesh();
  if(!Mesh){Sword.Hide();return;}
  const FBoxSphereBounds Bounds=Mesh->GetBounds();
  const FVector Size=Bounds.BoxExtent*2.f;
  const int32 Axis=Size.X>=Size.Y?(Size.X>=Size.Z?0:2):(Size.Y>=Size.Z?1:2);
  const FVector LocalAxis=Axis==0?FVector::XAxisVector:Axis==1?FVector::YAxisVector:FVector::ZAxisVector;
  const float Longest=Axis==0?Size.X:Axis==1?Size.Y:Size.Z;
  const float Scale=Longest>KINDA_SMALL_NUMBER?FMath::Min(1.f,(46.f*2.54f)/Longest):1.f;
  const float YawRad=FMath::DegreesToRadians(15.f);
  const FVector Along(FMath::Cos(YawRad),-FMath::Sin(YawRad),0.f);
  const FQuat Q=FQuat::FindBetweenNormals(LocalAxis,Along);
  const FVector Centre=FVector(1408.06f-1408.f,320.f-(-2221.36f),182.f+416.f)*2.54f;
  A->SetActorScale3D(FVector::OneVector*Scale);
  A->SetActorLocationAndRotation(Centre-Q.RotateVector(Bounds.Origin*Scale),Q,
   false,nullptr,ETeleportType::TeleportPhysics);
  A->SetActorHiddenInGame(false);Sword.Visible=true;
 }

public:
 int32 ModelCount() const { return int32(Lid.Actor.IsValid())+int32(Sword.Actor.IsValid()); }
 int32 InstanceCount() const { return ModelCount(); }

 template<class TMesh>
 void Load(const FString& Base,TMesh&& Mesh){
  FString Json;TSharedPtr<FJsonObject> Root;
  if(!FFileHelper::LoadFileToString(Json,*(Base/TEXT("L00Chest/chest.json")))||
     !FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Json),Root)||!Root.IsValid())return;
  const TCHAR* Keys[]={TEXT("lid_asset"),TEXT("sword_asset")};FPart* Parts[]={&Lid,&Sword};
  for(int32 I=0;I<2;++I){
   FString Path;if(!Root->TryGetStringField(Keys[I],Path)||!Path.StartsWith(TEXT("/Game/L00Chest/"))||
      Path.Contains(TEXT(".."))||!FPackageName::IsValidObjectPath(Path))continue;
   if(UStaticMesh* Asset=LoadObject<UStaticMesh>(nullptr,*Path,{},LOAD_NoWarn|LOAD_NoRedirects)){
    auto* Actor=Mesh(Asset,FVector::ZeroVector,FRotator::ZeroRotator,true);
    Actor->SetActorHiddenInGame(true);Parts[I]->Actor=Actor;
   }
  }
 }

 void Reset(bool Verify,TFunctionRef<void(const FString&)> Note){
  if(Verify&&PreviousMask>0)Note(TEXT("L00Chest mask=0"));
  Lid.Hide();Sword.Hide();ActiveGeneration=0;PreviousMask=-1;
 }
 void Reset(){Lid.Hide();Sword.Hide();ActiveGeneration=0;PreviousMask=-1;}

 void Apply(uint32 MapId,uint32 Generation,bool Present,uint32 Mask,const float* Source,
            bool Verify,TFunctionRef<void(const FString&)> Note,bool Manual=false){
  if(MapId!=0||!Generation||!Present){Reset(Verify,Note);return;}
  if(ActiveGeneration!=Generation){Reset(Verify,Note);ActiveGeneration=Generation;}
  const bool ShowLid=(Mask&1u)!=0&&Lid.Actor.IsValid();
  const bool ShowSword=(Mask&2u)!=0&&Sword.Actor.IsValid();
  if(ShowLid)Lid.Show(Source);else Lid.Hide();
  if(ShowSword){if(Manual)ShowSwordInChest();else Sword.Show(Source+6);}else Sword.Hide();
  if(Verify&&PreviousMask!=int32(Mask))Note(FString::Printf(TEXT("L00Chest mask=%u"),Mask));
  PreviousMask=int32(Mask);
 }
};

} // namespace Ashen
