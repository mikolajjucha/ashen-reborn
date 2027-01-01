#pragma once

#include "CoreMinimal.h"
#include "AshenCamp.h"
#include "AshenLightLib.h"
#include "Components/InstancedStaticMeshComponent.h"
#include "Components/PointLightComponent.h"
#include "Engine/StaticMesh.h"
#include "Engine/StaticMeshActor.h"
#include "EngineUtils.h"
#include "Engine/World.h"
#include "GameFramework/Actor.h"
#include "HAL/PlatformMisc.h"
#include "Materials/MaterialInterface.h"
#include "Misc/FileHelper.h"
#include "Serialization/JsonSerializer.h"

namespace Ashen {

// Campfire flames, torch flames and lamp glows of one map, exported by
// Tools/fire_export.py from env_fire, env_torch and env_sprite. One
// InstancedStaticMeshComponent of engine planes per texture and fixed
// instances per fire, so Tick never allocates. Custom data: 0 = brightness,
// 1..2 = flipbook cell, 3..5 = tint,
// 6 = glows: fade distance to the geometry behind, cm. Flames stand upright and turn to the
// camera; glows face it fully. The nearest existing light of every flame
// flickers a little; no light is added.
class FFire {
 static constexpr int32 MaxParts=4;
 struct FSheet {
  TWeakObjectPtr<UInstancedStaticMeshComponent> Comp;
  TArray<FVector2f> Cells;
  float Fps=0.f,Aspect=1.f,Pixels=64.f;
  int32 Count=0;
  bool Dirty=false;
 };
 struct FPart {
  int32 Sheet=-1,Instance=-1;
  FVector Offset=FVector::ZeroVector;
  FLinearColor Tint=FLinearColor::White;
  float Height=0.f,Width=0.f,Phase=0.f,Alpha=1.f,Speed=1.f,Yaw=0.f,Fade=12.f;
  bool Upright=false,Aimed=false;
 };
 struct FItem {
  FString Name;
  FVector Pos=FVector::ZeroVector;
  FPart Parts[MaxParts];
  int32 PartCount=0,Light=-1,RenderMode=0;
  float Phase=0.f;
  bool Enabled=false,Initial=false,Drawn=false;
 };
 struct FLight {
  TWeakObjectPtr<UPointLightComponent> Comp;
  float Base=0.f;
 };
 TArray<FSheet> Sheets;
 TArray<FItem> Items;
 TArray<FLight> Lights;
 float Time=0.f;
 bool Loaded=false,Visible=false;
 // RB_FIRE_ANCHOR=0: flames stand upright and turn freely, as before.
 bool Anchor=true,SoftHalo=false;

 static constexpr float MaxDistCm=7000.f;

 static FVector Game(const FVector& S){return FVector(S.X-1408.,320.-S.Y,S.Z+416.)*2.54;}
 static FVector GetVec(const TSharedPtr<FJsonObject>& O,const TCHAR* Key){
  const TArray<TSharedPtr<FJsonValue>>* A=nullptr;
  if(!O->TryGetArrayField(Key,A)||A->Num()!=3)return FVector::ZeroVector;
  return FVector((*A)[0]->AsNumber(),(*A)[1]->AsNumber(),(*A)[2]->AsNumber());
 }
 static float GetNum(const TSharedPtr<FJsonObject>& O,const TCHAR* Key,float Fallback=0.f){
  double V=0.;return O->TryGetNumberField(Key,V)?float(V):Fallback;
 }
 static FTransform Gone(){return FTransform(FQuat::Identity,FVector::ZeroVector,FVector::ZeroVector);}

 void AddPart(FItem& Item,int32 Sheet,FPart Part){
  if(Sheet<0||Item.PartCount>=MaxParts)return;
  auto* C=Sheets[Sheet].Comp.Get();
  if(!C)return;
  Part.Sheet=Sheet;
  Part.Instance=C->AddInstance(Gone());
  C->SetCustomDataValue(Part.Instance,0,0.f,false);
  Sheets[Sheet].Count++;
  Item.Parts[Item.PartCount++]=Part;
 }
 // Two campfire props were placed beside the sloped floor, up to 11 cm in the
 // air on one side. Lay them on it (floor normals measured from the BSP).
 static void Seat(UWorld* W){
  static const struct{float X,Y,Z,NX,NY,NZ,Drop;} Beds[]={
   {920.7f,-2759.f,339.f,-.244f,.174f,.954f,1.4f},
   {1951.9f,1238.8f,-409.f,-.097f,-.036f,.995f,1.f}};
  for(TActorIterator<AStaticMeshActor> It(W);It;++It){
   auto* C=It->GetStaticMeshComponent();
   if(!C||!C->GetStaticMesh()||C->GetStaticMesh()->GetName()!=TEXT("Detail001"))continue;
   for(const auto& Bed:Beds){
    const FVector At=Game(FVector(Bed.X,Bed.Y,Bed.Z));
    if(!It->GetActorLocation().Equals(At,10.))continue;
    const auto Old=C->Mobility;C->SetMobility(EComponentMobility::Movable);
    const FQuat Now=It->GetActorQuat();
    const FVector Normal=FVector(Bed.NX,-Bed.NY,Bed.NZ).GetSafeNormal();
    It->SetActorLocationAndRotation(At-FVector(0,0,Bed.Drop*2.54),
     FQuat::FindBetweenNormals(Now.GetUpVector(),Normal)*Now);
    C->SetMobility(Old);
    break;
   }
  }
 }
 void Hide(FItem& Item){
  if(!Item.Drawn)return;
  for(int32 I=0;I<Item.PartCount;++I){
   FSheet& S=Sheets[Item.Parts[I].Sheet];
   if(auto* C=S.Comp.Get()){
    C->UpdateInstanceTransform(Item.Parts[I].Instance,Gone(),false,false);
    C->SetCustomDataValue(Item.Parts[I].Instance,0,0.f,false);
    S.Dirty=true;
   }
  }
  Item.Drawn=false;
 }
 void Flush(){
  static const bool Recreate=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_FX_ISM"))==TEXT("0");
  for(FSheet& S:Sheets){
   if(!S.Dirty)continue;
   if(Recreate)if(auto* C=S.Comp.Get())C->MarkRenderStateDirty();
   S.Dirty=false;
  }
 }
 void RestoreLights(){
  for(FLight& L:Lights)if(auto* C=L.Comp.Get())C->SetIntensity(L.Base);
 }
 int32 ClaimLight(const FVector& Pos,const TArray<UPointLightComponent*>& Scene){
  UPointLightComponent* Best=nullptr;
  double BestDist=FMath::Square(400.);
  for(UPointLightComponent* C:Scene){
   if(!C)continue;
   const double D=FVector::DistSquared(C->GetComponentLocation(),Pos);
   if(D<BestDist){BestDist=D;Best=C;}
  }
  if(!Best)return -1;
  for(int32 I=0;I<Lights.Num();++I)if(Lights[I].Comp.Get()==Best)return I;
  Lights.Add({Best,Best->Intensity});
  return Lights.Num()-1;
 }

public:
 bool IsLoaded() const{return Loaded;}
 int32 FireCount() const{return Items.Num();}
 int32 EnabledCount() const{int32 N=0;for(const FItem& I:Items)N+=I.Enabled?1:0;return N;}
 int32 LightCount() const{return Lights.Num();}

 // SceneLights are the map's own lights; call after their intensity is set.
 void Load(UWorld* W,const FString& Base,int32 MapIndex,const TArray<UPointLightComponent*>& SceneLights){
  if(Loaded||!W)return;
  Anchor=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_FIRE_ANCHOR"))!=TEXT("0");
  if(MapIndex==0&&!FAshenCamp::Build(W)&&Anchor)Seat(W);
  FString Json;TSharedPtr<FJsonObject> Root;
  if(!FFileHelper::LoadFileToString(Json,*(Base/TEXT("Fire/fire.json")))||
     !FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Json),Root)||!Root.IsValid())return;
  FLightLib::Get().Fire(MapIndex,Root);
  const TArray<TSharedPtr<FJsonValue>>* MatRows=nullptr;
  const TArray<TSharedPtr<FJsonValue>>* Maps=nullptr;
  if(!Root->TryGetArrayField(TEXT("materials"),MatRows)||!Root->TryGetArrayField(TEXT("maps"),Maps))return;
  const TArray<TSharedPtr<FJsonValue>>* Rows=nullptr;
  for(const auto& Map:*Maps){
   if(!Map.IsValid()||Map->Type!=EJson::Object||int32(GetNum(Map->AsObject(),TEXT("index"),-1.f))!=MapIndex)continue;
   Map->AsObject()->TryGetArrayField(TEXT("rows"),Rows);
  }
  if(!Rows)return;
  UStaticMesh* Plane=LoadObject<UStaticMesh>(nullptr,TEXT("/Engine/BasicShapes/Plane.Plane"),nullptr,LOAD_NoWarn|LOAD_NoRedirects);
  if(!Plane)return;
  auto* HaloMat=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_FIRE_SOFT"))==TEXT("0")?nullptr:
   LoadObject<UMaterialInterface>(nullptr,TEXT("/Game/SharedMats/M_FireHalo.M_FireHalo"),nullptr,LOAD_NoWarn|LOAD_NoRedirects);
  SoftHalo=HaloMat!=nullptr;
  TMap<FString,int32> ByKey;
  for(const auto& Row:*MatRows){
   if(!Row.IsValid()||Row->Type!=EJson::Object)continue;
   const auto O=Row->AsObject();FString Key,Asset;
   if(!O->TryGetStringField(TEXT("key"),Key)||!O->TryGetStringField(TEXT("ue_material"),Asset))continue;
   auto* Material=SoftHalo&&Key==TEXT("glow_torch")?HaloMat:
    LoadObject<UMaterialInterface>(nullptr,*Asset,nullptr,LOAD_NoWarn|LOAD_NoRedirects);
   if(!Material)continue;
   FSheet S;
   const TArray<TSharedPtr<FJsonValue>>* Cells=nullptr;
   if(O->TryGetArrayField(TEXT("cells"),Cells))
    for(const auto& Cell:*Cells){
     const auto& V=Cell->AsArray();
     if(V.Num()==2)S.Cells.Add(FVector2f(float(V[0]->AsNumber()),float(V[1]->AsNumber())));
    }
   if(S.Cells.IsEmpty())continue;
   S.Fps=GetNum(O,TEXT("fps"));
   S.Aspect=FMath::Max(GetNum(O,TEXT("aspect"),1.f),.05f);
   S.Pixels=FMath::Max(GetNum(O,TEXT("pixels"),64.f),1.f);
   AActor* Actor=W->SpawnActor<AActor>();
   if(!Actor)continue;
   auto* Comp=NewObject<UInstancedStaticMeshComponent>(Actor);
   Actor->SetRootComponent(Comp);
   Comp->SetStaticMesh(Plane);Comp->SetMaterial(0,Material);
   Comp->SetMobility(EComponentMobility::Movable);
   Comp->SetCollisionEnabled(ECollisionEnabled::NoCollision);
   Comp->SetCastShadow(false);Comp->SetNumCustomDataFloats(7);
   Comp->RegisterComponent();Comp->SetVisibility(false);
   S.Comp=Comp;
   ByKey.Add(Key,Sheets.Add(MoveTemp(S)));
  }
  auto Find=[&ByKey](const TCHAR* Key){const int32* I=ByKey.Find(Key);return I?*I:-1;};
  const int32 Halo=Find(TEXT("glow_torch"));
  FRandomStream Rand(9157+MapIndex);
  Items.Reserve(Rows->Num());
  for(const auto& Row:*Rows){
   if(!Row.IsValid()||Row->Type!=EJson::Object)continue;
   const auto O=Row->AsObject();FString Kind,Material;
   O->TryGetStringField(TEXT("kind"),Kind);O->TryGetStringField(TEXT("material"),Material);
   const int32 Sheet=Find(*Material);
   if(Sheet<0)continue;
   FItem Item;
   O->TryGetStringField(TEXT("name"),Item.Name);
   O->TryGetBoolField(TEXT("enabled"),Item.Enabled);
   Item.Initial=Item.Enabled;
   Item.Pos=Game(GetVec(O,TEXT("origin")));
   Item.Phase=Rand.FRandRange(0.f,100.f);
   const float Size=GetNum(O,TEXT("size"),40.f);
   const float Aspect=Sheets[Sheet].Aspect;
   if(Kind==TEXT("glow")){
    FPart P;
    Item.RenderMode=int32(GetNum(O,TEXT("rendermode")));
    P.Height=P.Width=Sheets[Sheet].Pixels*Size*2.54f;
    const FVector C=GetVec(O,TEXT("color"))/255.;
    P.Tint=FLinearColor(FMath::Pow(float(C.X),2.2f),FMath::Pow(float(C.Y),2.2f),FMath::Pow(float(C.Z),2.2f));
    AddPart(Item,Sheet,P);
   }else{
    // firesize is in Source units; the flame art is cropped to its
    // lit box, so Height is the visible flame and its base the origin.
    const bool Campfire=Kind==TEXT("fire");
    const float Height=Size*2.54f*(Campfire?1.05f:.65f);
    // Anchored campfires start inside the logs, not above them.
    const float Drop=Campfire?(Anchor?-11.f:-6.f)*2.54f:-3.f*2.54f;
    const int32 Layers=Campfire?3:1;
    for(int32 L=0;L<Layers;++L){
     FPart P;P.Upright=true;
     const float Angle=Item.Phase+L*2.f*PI/3.f;
     const float Radius=L?Size*2.54f*.22f:0.f;
     P.Offset=FVector(FMath::Cos(Angle)*Radius,FMath::Sin(Angle)*Radius,Drop);
     P.Height=Height*(L?.68f:1.f);
     P.Width=P.Height*Aspect*(Campfire?1.3f:1.f);
     P.Phase=Rand.FRandRange(0.f,100.f);
     P.Speed=L?1.15f:1.f;
     P.Alpha=L?.7f:1.f;
     AddPart(Item,Sheet,P);
    }
    if(Campfire&&Halo>=0){
     FPart P;
     P.Offset=FVector(0.,0.,Height*.25f);
     P.Height=P.Width=Size*2.54f*2.6f;
     // The halo is metres wide: without a soft edge a wall or floor cuts
     // it along a straight line and it paints the stone flat orange.
     P.Alpha=SoftHalo?.095f:.14f;P.Tint=FLinearColor(1.f,.55f,.25f);P.Fade=P.Width*.5f;
     AddPart(Item,Halo,P);
    }
    if(!FLightLib::Directed()&&!FLightLib::Mega())Item.Light=ClaimLight(Item.Pos,SceneLights);
   }
   if(Item.PartCount)Items.Add(MoveTemp(Item));
  }
  Loaded=Items.Num()>0;
 }

 void Show(bool NewVisible){
  if(Visible==NewVisible)return;
  Visible=NewVisible;
  for(FSheet& S:Sheets)if(auto* C=S.Comp.Get())C->SetVisibility(Visible);
  if(!Visible)RestoreLights();
 }

 // A new save or map load: back to the BSP state.
 void Reset(){
  Time=0.f;
  for(FItem& Item:Items){Item.Enabled=Item.Initial;if(!Item.Enabled)Hide(Item);}
  Flush();RestoreLights();
 }

 // Script-started fires (flames without "start on"); names may repeat.
 void SetEnabled(const FString& Name,bool Enabled){
  if(Name.IsEmpty())return;
  for(FItem& Item:Items)
   if(Item.Name.Equals(Name,ESearchCase::IgnoreCase)){Item.Enabled=Enabled;if(!Enabled)Hide(Item);}
 }

 void Tick(float Dt,const FVector& CameraPos){
  if(!Loaded||!Visible)return;
  Time+=FMath::Clamp(Dt,0.f,.1f);
  for(FItem& Item:Items){
   const double Dist=FVector::Dist(Item.Pos,CameraPos);
   if(!Item.Enabled||Dist>MaxDistCm){Hide(Item);continue;}
   const float T=Time+Item.Phase;
   const float Flicker=FLightLib::Directed()||FLightLib::Mega()?0.f:.55f*FMath::Sin(T*11.3f)+.3f*FMath::Sin(T*23.9f+1.7f)+.35f*FMath::Sin(T*5.1f+.6f);
   if(Lights.IsValidIndex(Item.Light)){
    FLight& L=Lights[Item.Light];
    if(auto* C=L.Comp.Get())C->SetIntensity(L.Base*(1.f+.09f*Flicker));
   }
   for(int32 I=0;I<Item.PartCount;++I){
    FPart& P=Item.Parts[I];
    FSheet& S=Sheets[P.Sheet];
    auto* C=S.Comp.Get();
    if(!C)continue;
    FVector Pos=Item.Pos+P.Offset;
    float Height=P.Height,Width=P.Width;
    FVector Forward=Pos-CameraPos,Right,Down;
    if(P.Upright){
     const FVector Root=Pos;
     Forward.Z=0.;
     const double Level=Forward.Size();
     if(!Forward.Normalize())Forward=FVector::ForwardVector;
     float Lean=0.f;
     if(Anchor){
      // Above the fire the turn to the camera becomes a spin: hold the yaw.
      const float Aim=FMath::RadiansToDegrees(FMath::Atan2(float(Forward.Y),float(Forward.X)));
      const float Weight=FMath::Square(FMath::Clamp(float(Level)/150.f,0.f,1.f));
      P.Yaw=P.Aimed?P.Yaw+FMath::FindDeltaAngleDegrees(P.Yaw,Aim)*Weight:Aim;
      P.Aimed=true;
      Forward=FRotator(0.f,P.Yaw,0.f).Vector();
      // Seen from above the flame leans back from its base and gets lower,
      // so it stays on the logs instead of turning into a hovering sheet.
      const float Above=FMath::Clamp(FMath::Atan2(float(CameraPos.Z-Root.Z)-Height*.5f,FMath::Max(float(Level),1.f))/1.2f,0.f,1.f);
      Lean=.55f*Above;
      Height*=1.f-.3f*Above;Width*=1.f-.1f*Above;
     }
     const FVector Up=FVector::UpVector*FMath::Cos(Lean)+Forward*FMath::Sin(Lean);
     Right=FVector::CrossProduct(FVector::UpVector,Forward);
     Down=-Up;
     Pos=Root+Up*(Height*.5f);
    }else{
     const double Range=Forward.Size();
     if(!Forward.Normalize())Forward=FVector::ForwardVector;
     Right=FVector::CrossProduct(FVector::UpVector,Forward);
     if(!Right.Normalize())Right=FVector::RightVector;
     Down=FVector::CrossProduct(Right,Forward);
     // Source "glow" sprites (mode 3) keep their size on screen.
     if(Item.RenderMode==3){
      const float Scale=FMath::Clamp(float(Range/(200.*2.54)),.5f,1.6f);
      Height*=Scale;Width*=Scale;
     }
     // Pulled towards the eye, so the lamp body does not cut the glow.
     // A campfire's halo must stay at the flame. Pulling it a third of
     // its width towards us can place the sheet in front of a solid wall.
     const double Pull=SoftHalo&&P.Fade>12.f?FMath::Min(Height*.035,10.):double(Height)*.3;
     Pos-=Forward*FMath::Min(Pull,Range*.5);
    }
    const FQuat Rotation=FRotationMatrix::MakeFromXY(Right,Down).ToQuat();
    C->UpdateInstanceTransform(P.Instance,FTransform(Rotation,Pos,FVector(Width/100.f,Height/100.f,1.f)),false,false);
    const int32 Frame=int32((Time*P.Speed+P.Phase)*S.Fps)%S.Cells.Num();
    C->SetCustomDataValue(P.Instance,0,P.Alpha*(1.f+.07f*Flicker),false);
    C->SetCustomDataValue(P.Instance,1,S.Cells[Frame].X,false);
    C->SetCustomDataValue(P.Instance,2,S.Cells[Frame].Y,false);
    C->SetCustomDataValue(P.Instance,3,P.Tint.R,false);
    C->SetCustomDataValue(P.Instance,4,P.Tint.G,false);
    C->SetCustomDataValue(P.Instance,5,P.Tint.B,false);
    C->SetCustomDataValue(P.Instance,6,P.Fade,false);
    S.Dirty=true;
   }
   Item.Drawn=true;
  }
  Flush();
 }
};

} // namespace Ashen
