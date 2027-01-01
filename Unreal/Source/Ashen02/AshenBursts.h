#pragma once

#include "CoreMinimal.h"
#include "AshenBackdrop.h"
#include "Components/InstancedStaticMeshComponent.h"
#include "Engine/StaticMesh.h"
#include "Engine/World.h"
#include "GameFramework/Actor.h"
#include "HAL/PlatformMisc.h"
#include "Materials/MaterialInterface.h"
#include "Misc/FileHelper.h"
#include "Serialization/JsonSerializer.h"
#include "AshenSmoke.h"
#include "AshenBlood.h"
#include "AshenEntities.h"
#include "AshenMaps.h"
#include "AshenTracks.h"

namespace Ashen {

// One event of the XP01 suffix (Bridge/bursts.py).
struct FBurstEvent {uint32 Number=0;uint16 Row=0;float At[3]={};};

// One-shot effects of the maps after L00: env_explosion, env_ar2explosion,
// env_dustpuff and env_shooter (Tools/l01_bursts.py). Source fires them, this
// only draws: smoke from one fixed particle pool, flash and sparks from
// FBlood, thrown stones and boards from the debris of FEntities. Sizes, counts
// and lifetimes are the map's own; the motion of a cloud is an approximation.
// It also draws the smoke trails of flying shots: AshenSmoke.h keeps an emitter
// where the map put it, these ride on a moving prop. RB_BURSTS=0 switches it off.
class FBursts {
 // UE 5.9 tracks instance transform/custom-data changes itself. Visibility,
 // materials and pool setup keep their normal full render-state updates.
 bool InstanceUpdates=false,Soft=false;
 // A shared, unshadowed flash. A new blast supersedes the old one.
 TWeakObjectPtr<UPointLightComponent> Flash;
 TWeakObjectPtr<UInstancedStaticMeshComponent> Flame;
 TArray<FVector2f> Cells;
 FVector BlastAt=FVector::ZeroVector;
 float BlastSize=0.f,BlastAge=1.f,Fps=30.f;
 enum class EKind:uint8{Blast,Cloud,Puff,Shoot};
 struct FRow {
  EKind Kind=EKind::Puff;
  FVector Dir=FVector::ForwardVector;
  FLinearColor Color=FLinearColor::White;
  float Size=0.f,Radius=0.f,Start=0.f,End=0.f,Life=1.f,Spread=0.f,Fade=.1f,Alpha=1.f,Speed=0.f,Variance=0.f;
  int32 Count=1;
  bool Fire=false,Smoke=false;
  FName Material=TEXT("Stone"),Model;
  FQuat Turn=FQuat::Identity;
 };
 struct FParticle {
  bool Alive=false,Sky=false,Stone=false,BlastSmoke=false;
  FVector Pos=FVector::ZeroVector,Vel=FVector::ZeroVector;
  float Age=0.f,Life=1.f,Size0=10.f,Size1=10.f,Fade=.1f,Alpha=1.f,Roll=0.f,Turn=0.f,Drag=0.f,Rise=0.f,Wide=1.f;
 };
 // env_smokestack on a moving parent; Source turns it on (SM01).
 struct FTrail {
  int32 Emitter=0,Slot=0;
  FLinearColor Color=FLinearColor::Black;
  float Alpha=1.f,Rate=0.f,Spread=0.f,Start=0.f,End=0.f,Life=1.f,Owed=0.f;
  FVector Last=FVector::ZeroVector;
  bool On=false,Placed=false;
  // A shot in the 3D skybox: its smoke fades into the fog of the sky.
  bool Sky=false;FLinearColor Fog=FLinearColor::Black;float FogStart=0.f,FogEnd=0.f;
 };
 static constexpr int32 Capacity=512;
 TArray<FTrail> Trails[MapCount];
 TArray<FRow> Rows[MapCount];
 TArray<FParticle> Particles;
 TWeakObjectPtr<UInstancedStaticMeshComponent> Comp;
 FRandomStream Rand{20261231},Chips{49133};
 float BudgetLog=0.f;
 uint32 Generation=0,Seen=0,Current=0;
 int32 Next=0,Alive=0;
 float Glow=1.f;
 bool Read[MapCount]={};
 // The daylight of the streets reaches opaque surfaces only (AshenSky.h,
 // Streets), so dust stayed dark before lit walls and could not be seen. Same
 // grid, mean of its six sides (square roots, as in the file).
 struct FStreet {FIntVector Size=FIntVector::ZeroValue;float Cell=1.f,Level=0.f;FVector Origin=FVector::ZeroVector;TArray<FColor> Light;};
 FStreet Streets[MapCount];

 static float Num(const TSharedPtr<FJsonObject>& O,const TCHAR* Key,float Fallback=0.f){
  double V=0.;return O->TryGetNumberField(Key,V)?float(V):Fallback;
 }
 static FVector Vec(const TSharedPtr<FJsonObject>& O,const TCHAR* Key,const FVector& Fallback=FVector::ZeroVector){
  const TArray<TSharedPtr<FJsonValue>>* A=nullptr;
  if(!O->TryGetArrayField(Key,A)||A->Num()!=3)return Fallback;
  return FVector((*A)[0]->AsNumber(),(*A)[1]->AsNumber(),(*A)[2]->AsNumber());
 }
 static float Env(const TCHAR* Name,float Fallback){
  const FString V=FPlatformMisc::GetEnvironmentVariable(Name);return V.IsEmpty()?Fallback:FCString::Atof(*V);
 }
 void LoadStreet(const FString& Path,FStreet& S){
  struct FHead{ANSICHAR Magic[4];int32 Size[3];float Cell,Origin[3],Limit;} Head;
  TArray<uint8> Bytes;
  if(Env(TEXT("RB_STREET"),1.f)==0.f||!FFileHelper::LoadFileToArray(Bytes,*Path,FILEREAD_Silent)||Bytes.Num()<int32(sizeof(Head)))return;
  FMemory::Memcpy(&Head,Bytes.GetData(),sizeof(Head));
  for(int32 N:Head.Size)if(N<1||N>512)return;
  const int64 Count=int64(Head.Size[0])*Head.Size[1]*Head.Size[2];
  if(FMemory::Memcmp(Head.Magic,"AST1",4)||!(Head.Cell>0.f)||Bytes.Num()!=int64(sizeof(Head))+Count*24)return;
  const uint8* From=Bytes.GetData()+sizeof(Head);
  S.Light.SetNumUninitialized(int32(Count));
  for(int64 I=0;I<Count;++I){
   float Sum[3]={};
   for(int32 Side=0;Side<6;++Side)for(int32 K=0;K<3;++K)Sum[K]+=FMath::Square(From[(Side*Count+I)*4+K]/255.f);
   for(float& V:Sum)V=FMath::Sqrt(V/6.f)*255.f+.5f;
   S.Light[int32(I)]=FColor(uint8(Sum[2]),uint8(Sum[1]),uint8(Sum[0]));
  }
  S.Size=FIntVector(Head.Size[0],Head.Size[1],Head.Size[2]);S.Cell=Head.Cell;
  S.Origin=FVector(Head.Origin[0],Head.Origin[1],Head.Origin[2]);S.Level=Head.Limit*Env(TEXT("RB_STREET_LEVEL"),1.f);
 }
 static FLinearColor StreetAt(const FStreet& S,const FVector& Pos){
  if(S.Light.IsEmpty())return FLinearColor::Black;
  const FVector P=(FVector(Pos.X/2.54+1408.,320.-Pos.Y/2.54,Pos.Z/2.54-416.)-S.Origin)/S.Cell-FVector(.5);
  const FIntVector A(FMath::FloorToInt32(P.X),FMath::FloorToInt32(P.Y),FMath::FloorToInt32(P.Z));
  if(A.X<0||A.Y<0||A.Z<0||A.X+1>=S.Size.X||A.Y+1>=S.Size.Y||A.Z+1>=S.Size.Z)return FLinearColor::Black;
  const FVector F=P-FVector(A);
  FLinearColor Out=FLinearColor::Black;
  for(int32 I=0;I<8;++I){
   const int32 X=I&1,Y=I>>1&1,Z=I>>2;
   const FColor& C=S.Light[((A.Z+Z)*S.Size.Y+A.Y+Y)*S.Size.X+A.X+X];
   const float W=float((X?F.X:1.-F.X)*(Y?F.Y:1.-F.Y)*(Z?F.Z:1.-F.Z))*S.Level/65025.f;
   Out+=FLinearColor(FMath::Square(float(C.R)),FMath::Square(float(C.G)),FMath::Square(float(C.B)))*W;
  }
  return Out;
 }
 static FRotator Turn(const FVector& Angles){return FRotator(-Angles.X,-Angles.Y,Angles.Z);}
 float R(float A,float B){return Rand.FRandRange(A,B);}
 void Clear(int32 I){
  auto& P=Particles[I];if(!P.Alive)return;
  P.Alive=false;--Alive;
  if(auto* C=Comp.Get()){
   C->UpdateInstanceTransform(I,FTransform(FQuat::Identity,FVector::ZeroVector,FVector::ZeroVector),false,false);
   C->SetCustomDataValue(I,0,0.f,false);
  }
 }
 // No sheet looks like another: its own turn, mirror, noise and proportions.
 FParticle* Emit(const FVector& At,const FLinearColor& Color,bool Stone=false){
  auto* C=Comp.Get();if(!C)return nullptr;
  const int32 I=Next;Next=(Next+1)%Capacity;
  FParticle& P=Particles[I];
  if(!P.Alive)++Alive;
  FRandomStream& Stream=Stone?Chips:Rand;
  P=FParticle();P.Alive=true;P.Pos=At;P.Stone=Stone;
  P.Roll=Stream.FRandRange(0.f,360.f);P.Turn=Stream.FRandRange(-18.f,18.f);
  const FLinearColor Tint=Color*Glow;
  C->SetCustomDataValue(I,1,Tint.R,false);C->SetCustomDataValue(I,2,Tint.G,false);C->SetCustomDataValue(I,3,Tint.B,false);
  C->SetCustomDataValue(I,4,Stream.FRand(),false);
  P.Wide=Stream.FRandRange(.8f,1.25f)*(Stream.FRand()<.5f?-1.f:1.f);
  return &P;
 }
 void LoadFlash(AActor* Owner,UStaticMesh* Plane,const FString& Base){
  auto* Light=NewObject<UPointLightComponent>(Owner);
  Light->SetMobility(EComponentMobility::Movable);Light->SetCastShadows(false);
  Light->SetIntensityUnits(ELightUnits::Candelas);Light->SetSourceRadius(15.f);
  Light->SetLightColor(FLinearColor(1.f,.39f,.11f));Light->SetIntensity(0.f);
  Light->SetVisibility(false);Light->RegisterComponent();Flash=Light;
  // Read offsets from the original flame flipbook, including its gutters.
  FString Json;TSharedPtr<FJsonObject> Root;const TArray<TSharedPtr<FJsonValue>>* Items=nullptr;
  if(!FFileHelper::LoadFileToString(Json,*(Base/TEXT("Fire/fire.json")))||
     !FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Json),Root)||!Root.IsValid()||
     !Root->TryGetArrayField(TEXT("materials"),Items))return;
  for(const auto& Item:*Items){
   const auto& O=Item->AsObject();
   const TArray<TSharedPtr<FJsonValue>>* Frames=nullptr;
   if(!O||O->GetStringField(TEXT("key"))!=TEXT("fire")||!O->TryGetArrayField(TEXT("cells"),Frames))continue;
   auto* Mat=LoadObject<UMaterialInterface>(nullptr,*O->GetStringField(TEXT("ue_material")),nullptr,LOAD_NoWarn);
   if(!Mat)return;
   for(const auto& Value:*Frames){
    const auto& V=Value->AsArray();
    if(V.Num()==2)Cells.Add(FVector2f(float(V[0]->AsNumber()),float(V[1]->AsNumber())));
   }
   if(Cells.IsEmpty())return;
   Fps=Num(O,TEXT("fps"),30.f);
   auto* C=NewObject<UInstancedStaticMeshComponent>(Owner);
   C->SetMobility(EComponentMobility::Movable);C->SetStaticMesh(Plane);C->SetMaterial(0,Mat);
   C->SetCollisionEnabled(ECollisionEnabled::NoCollision);C->SetCastShadow(false);C->SetNumCustomDataFloats(7);
   C->SetVisibility(false);C->RegisterComponent();
   for(int32 I=0;I<3;++I)C->AddInstance(FTransform(FQuat::Identity,FVector::ZeroVector,FVector::ZeroVector));
   Flame=C;
   return;
  }
 }
 void FlashTick(float Dt,const FVector& Eye,bool Visible){
  if(BlastAge>=.5f)return;
  BlastAge=Visible?BlastAge+Dt:1.f;
  if(auto* Light=Flash.Get()){
   if(BlastAge<.22f){
    Light->SetIntensity(1100.f*FMath::Square(1.f-BlastAge/.22f)*BlastSize/200.f);
    if(!Light->IsVisible())Light->SetVisibility(true);
   }else if(Light->IsVisible())Light->SetVisibility(false);
  }
  auto* C=Flame.Get();if(!C)return;
  if(BlastAge>=.5f){C->SetVisibility(false);return;}
  const float T=BlastAge/.5f;
  FVector Forward=BlastAt-Eye;Forward.Z=0.;
  if(!Forward.Normalize())Forward=FVector::ForwardVector;
  const FVector Right=FVector::CrossProduct(FVector::UpVector,Forward);
  const FQuat Face=FRotationMatrix::MakeFromXY(Right,-FVector::UpVector).ToQuat();
  for(int32 I=0;I<3;++I){
   const float H=BlastSize*(I?.8f:1.15f)*(.62f+.56f*FMath::Sqrt(T));
   const FVector At=BlastAt+FVector::UpVector*(H*(.07f+.5f*T))+Right*((I==1?-1.:I==2?1.:0.)*BlastSize*(.13+.28*T));
   const FVector2f& Cell=Cells[(int32(BlastAge*Fps)+I*Cells.Num()/3)%Cells.Num()];
   const float Data[7]={.84f*FMath::Square(1.f-T),Cell.X,Cell.Y,1.f,.86f,.62f,12.f};
   C->UpdateInstanceTransform(I,FTransform(Face,At,FVector(H*.008,H*.01,1.)),false,false);
   C->SetCustomData(I,MakeArrayView(Data),false);
  }
  if(!C->IsVisible())C->SetVisibility(true);
  else if(!InstanceUpdates)C->MarkRenderStateDirty();
 }
 // Follow the ejected masonry through the breach. Source supplies a
 // separate position and direction per shooter. Do not disturb shard RNG.
 void StoneDust(const FRow& Row,const FVector& At){
  const float Span=FMath::Clamp(Row.Size*2.7f,135.f,320.f);
  for(int32 I=0;I<4;++I){
   const FVector Out=Chips.VRand();
   const float D=Chips.FRandRange(.79f,1.f);
   auto* P=Emit(At+Row.Dir*(Span*.21f)+Out*Span*.18f,FLinearColor(.87f,.80f,.69f)*D,true);
   if(!P)return;
   P->Vel=Row.Dir*Chips.FRandRange(390.f,680.f)+Out*Chips.FRandRange(140.f,340.f)+FVector(0,0,85);
   P->Drag=1.85f;P->Rise=-91.f;P->Turn=Chips.FRandRange(-48.f,48.f);
   P->Size0=Span*.35f;P->Size1=Span*Chips.FRandRange(.95f,1.46f);
   P->Life=Chips.FRandRange(2.65f,4.2f);P->Fade=.13f;P->Alpha=1.12f;
  }
 }
 void Fire(const FRow& Row,const FVector& At,FBlood& Blood,FEntities& Entities){
  switch(Row.Kind){
  case EKind::Cloud:
   // Dust thrown out of a ball of the given radius; it brakes at once and hangs.
   for(int32 I=0;I<FMath::Min(Row.Count,48);++I){
    // Few sheets for a wide ball would hang as separate dots: let them meet.
    const float Meet=2.6f*Row.Radius/FMath::Pow(float(FMath::Clamp(Row.Count,1,48)),1.f/3.f);
    const FVector Out=Rand.VRand();
    FParticle* P=Emit(At+Out*Row.Radius*R(.1f,.7f),Row.Color*R(.82f,1.f));if(!P)return;
    P->Vel=Out*Row.Radius*R(.6f,2.2f);P->Drag=3.2f;P->Rise=-4.f;
    P->Size0=FMath::Max(Row.Start,Meet*.5f);P->Size1=FMath::Max(Row.End,Meet)*R(.7f,1.45f);P->Life=Row.Life+R(0.f,Row.Spread);
    P->Fade=Row.Fade;P->Alpha=Row.Alpha*.42f;
   }
   break;
  case EKind::Puff:
   for(int32 I=0;I<6;++I){
    FParticle* P=Emit(At+Rand.VRand()*Row.Size*.4f,Row.Color*FLinearColor(.72f,.67f,.6f));if(!P)return;
    P->Vel=Row.Dir*R(40.f,150.f)+Rand.VRand()*45.f;P->Drag=2.4f;P->Rise=-25.f;
    P->Size0=Row.Size*.7f;P->Size1=Row.Size*R(1.8f,3.4f);P->Life=R(.7f,1.7f);P->Fade=.05f;P->Alpha=.34f;
   }
   break;
  case EKind::Blast:
   Blood.Blast(At,Row.Size,Row.Fire);
   FTracks::Get().Blast(At,Row.Size);
   if(Soft&&Row.Fire){
    BlastAge=0.f;BlastAt=At;BlastSize=Row.Size;
    if(auto* L=Flash.Get()){
     L->SetWorldLocation(At);L->SetAttenuationRadius(FMath::Clamp(Row.Size*2.35f,150.f,630.f));
    }
   }
   if(Row.Smoke)for(int32 I=0;I<12;++I){
    const FVector Out=Rand.VRand();
    FParticle* P=Emit(At+Out*Row.Size*.2f,FLinearColor(.4f,.37f,.34f)*R(.7f,1.f));if(!P)return;
    P->Vel=Out*Row.Size*R(.6f,1.8f)+FVector(0,0,R(20.f,90.f));P->Drag=2.2f;P->Rise=22.f;
    P->Size0=Row.Size*.35f;P->Size1=Row.Size*R(1.1f,2.1f);P->Life=R(1.4f,3.f);P->Fade=.06f;P->Alpha=.4f;
    if(Soft&&FPlume::Dense()){P->BlastSmoke=true;P->Alpha=.88f;P->Rise=58.f;}
   }
   break;
  case EKind::Shoot:
   if(Soft&&FPlume::Dense()&&Row.Material==TEXT("Stone"))StoneDust(Row,At);
   for(int32 I=0;I<FMath::Clamp(Row.Count,1,8);++I){
    const FVector Way=(Row.Dir+FVector(R(-1.f,1.f),R(-1.f,1.f),R(-1.f,1.f))*Row.Variance).GetSafeNormal();
    Entities.Throw(At,Way*Row.Speed*R(.95f,1.05f),Row.Turn,Row.Material,Row.Size,Row.Life,Row.Model);
   }
   break;
  }
 }

public:
 // Rows of one map and, once, the pool. Without data nothing is ever drawn.
 void Load(UWorld* W,const FString& Base,uint32 Map){
  if(!W||!Map||!HasFightFx(Map)||Read[Map]||FPlatformMisc::GetEnvironmentVariable(TEXT("RB_BURSTS"))==TEXT("0"))return;
  InstanceUpdates=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_FX_INSTANCES"))!=TEXT("0");
  Read[Map]=true;
  const FString Tag=MapTag(Map);
  FString Json;TSharedPtr<FJsonObject> Root;const TArray<TSharedPtr<FJsonValue>>* List=nullptr;
  if(!FFileHelper::LoadFileToString(Json,*(Base/(Tag+TEXT("Bursts/bursts.json"))))||
     !FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Json),Root)||!Root.IsValid()||
     !Root->TryGetArrayField(TEXT("bursts"),List))return;
  constexpr float Unit=2.54f;
  for(const auto& Value:*List){
   FRow& Row=Rows[Map].AddDefaulted_GetRef(); // numbering as in the file
   const TSharedPtr<FJsonObject>* Item=nullptr;
   if(!Value.IsValid()||!Value->TryGetObject(Item))continue;
   const auto& O=*Item;
   const FString Kind=O->GetStringField(TEXT("kind"));
   Row.Dir=Turn(Vec(O,TEXT("angles"))).Vector();
   const FVector Tint=Vec(O,TEXT("color"),FVector::OneVector);
   Row.Color=FLinearColor(float(Tint.X),float(Tint.Y),float(Tint.Z));
   Row.Life=Num(O,TEXT("life"),1.f);
   Row.Count=int32(Num(O,TEXT("count"),1.f));
   if(Kind==TEXT("cloud")){
    Row.Kind=EKind::Cloud;Row.Radius=Num(O,TEXT("radius"))*Unit;
    // Source gives half of the sprite's width.
    Row.Start=Num(O,TEXT("start"))*2.f*Unit;Row.End=Num(O,TEXT("end"))*2.f*Unit;
    Row.Spread=Num(O,TEXT("spread"));Row.Fade=Num(O,TEXT("fade"),.25f);Row.Alpha=FMath::Clamp(Num(O,TEXT("alpha"),.3f),0.f,1.f);
   }else if(Kind==TEXT("blast")){
    Row.Kind=EKind::Blast;Row.Size=FMath::Clamp(Num(O,TEXT("size"),100.f),20.f,300.f)*Unit;
    O->TryGetBoolField(TEXT("fire"),Row.Fire);O->TryGetBoolField(TEXT("smoke"),Row.Smoke);
   }else if(Kind==TEXT("shoot")){
    Row.Kind=EKind::Shoot;Row.Size=Num(O,TEXT("size"),20.f)*Unit;Row.Speed=Num(O,TEXT("speed"))*Unit;
    Row.Variance=Num(O,TEXT("variance"));Row.Material=FName(*O->GetStringField(TEXT("material")));
    Row.Model=FName(*O->GetStringField(TEXT("model")));
    Row.Turn=Turn(Vec(O,TEXT("turn"))).Quaternion();
   }else{Row.Kind=EKind::Puff;Row.Size=Num(O,TEXT("size"),8.f)*Unit;}
  }
  UE_LOG(LogTemp,Display,TEXT("Bursts map=%s rows=%d"),*Tag,Rows[Map].Num());
  if(Root->TryGetArrayField(TEXT("trails"),List))for(const auto& Value:*List){
   const TSharedPtr<FJsonObject>* Item=nullptr;
   if(!Value.IsValid()||!Value->TryGetObject(Item))continue;
   const auto& O=*Item;FTrail& T=Trails[Map].AddDefaulted_GetRef();
   T.Emitter=int32(Num(O,TEXT("emitter"),-1.f));T.Slot=int32(Num(O,TEXT("slot"),-1.f));
   const FVector Tint=Vec(O,TEXT("color"));T.Color=FLinearColor(float(Tint.X),float(Tint.Y),float(Tint.Z));
   T.Alpha=Num(O,TEXT("alpha"),1.f);T.Rate=FMath::Min(Num(O,TEXT("rate")),60.f);T.Spread=Num(O,TEXT("spread"))*Unit;
   T.Start=Num(O,TEXT("start"))*Unit;T.End=Num(O,TEXT("end"))*Unit;T.Life=FMath::Clamp(Num(O,TEXT("life"),1.f),.4f,4.f);
   const TSharedPtr<FJsonObject>* Fog=nullptr;
   O->TryGetBoolField(TEXT("sky"),T.Sky);
   // It flies past at four times the speed of the others: closer, thinner puffs.
   if(T.Sky){T.Rate*=3.f;T.Alpha*=.6f;}
   if(T.Sky&&O->TryGetObjectField(TEXT("fog"),Fog)){
    const FVector F=Vec(*Fog,TEXT("color"));T.Fog=FLinearColor(float(F.X),float(F.Y),float(F.Z));
    T.FogStart=Num(*Fog,TEXT("start"))*Unit;T.FogEnd=Num(*Fog,TEXT("end"))*Unit;
   }
  }
  if(!Rows[Map].IsEmpty())LoadStreet(Base/(Tag+TEXT("Lights/street.bin")),Streets[Map]);
  if(Comp.IsValid()||Rows[Map].IsEmpty())return;
  // Lit by the place (Tools/l01_dust.py); the unlit smoke of the emitters is
  // only the fallback, darkened like the dust of FBlood.
  auto* Material=FPlume::Material();Soft=Material!=nullptr;
  if(!Material)Material=LoadObject<UMaterialInterface>(nullptr,TEXT("/Game/L01Bursts/M_BurstDust.M_BurstDust"),nullptr,LOAD_NoWarn|LOAD_NoRedirects);
  Glow=Material?1.f:.35f;
  for(const FString& Name:{Tag,FString(TEXT("L01"))})if(!Material)
   Material=LoadObject<UMaterialInterface>(nullptr,*FString::Printf(TEXT("/Game/%sSmoke/Materials/M_smoke_white_thick.M_smoke_white_thick"),*Name),nullptr,LOAD_NoWarn|LOAD_NoRedirects);
  auto* Plane=LoadObject<UStaticMesh>(nullptr,TEXT("/Engine/BasicShapes/Plane.Plane"),nullptr,LOAD_NoWarn|LOAD_NoRedirects);
  AActor* Actor=Material&&Plane?W->SpawnActor<AActor>():nullptr;
  if(!Actor)return;
  auto* C=NewObject<UInstancedStaticMeshComponent>(Actor);
  Actor->SetRootComponent(C);
  C->SetStaticMesh(Plane);C->SetMaterial(0,Material);C->SetMobility(EComponentMobility::Movable);
  C->SetCollisionEnabled(ECollisionEnabled::NoCollision);C->SetCastShadow(false);C->SetNumCustomDataFloats(Soft?10:9);
  C->RegisterComponent();C->SetVisibility(false);
  const FTransform Zero(FQuat::Identity,FVector::ZeroVector,FVector::ZeroVector);
  for(int32 I=0;I<Capacity;++I){C->AddInstance(Zero);C->SetCustomDataValue(I,0,0.f,false);}
  C->MarkRenderStateDirty();
  Particles.SetNum(Capacity);Comp=C;
  if(Soft)LoadFlash(Actor,Plane,Base);
  BackdropBegan().AddLambda([this](ACameraActor*){Reset();});
 }
 // The map was left. The pool of sheets is shared and stays.
 void Unload(uint32 Map){
  if(!Map||Map>=uint32(MapCount))return;
  Reset();
  Rows[Map].Empty();Trails[Map].Empty();Streets[Map]=FStreet();Read[Map]=false;
  if(Current==Map)Current=0;
 }
 bool Owns(const AActor* A) const{return Comp.IsValid()&&Comp->GetOwner()==A;}
 void Reset(){
  FlashTick(0.f,FVector::ZeroVector,false);
  for(int32 I=0;I<Particles.Num();++I)Clear(I);
  for(auto& List:Trails)for(FTrail& T:List)T.On=T.Placed=false;
  Next=0;
  if(auto* C=Comp.Get()){C->SetVisibility(false);C->MarkRenderStateDirty();}
 }
 // Takes the trails out of the SM01 mask, so AshenSmoke.h does not draw them
 // standing at the place the shot came from.
 void TakeTrails(uint32 Map,TArray<uint8>& Mask){
  if(!Comp.IsValid()||Map>=uint32(MapCount))return;
  for(FTrail& T:Trails[Map]){
   const int32 Byte=T.Emitter/8;const uint8 Bit=uint8(1u<<(T.Emitter%8));
   if(T.Emitter<0||!Mask.IsValidIndex(Byte))continue;
   T.On=(Mask[Byte]&Bit)!=0;Mask[Byte]&=uint8(~Bit);
  }
 }
 // Events are repeated in several packets: each number plays once.
 void Play(uint32 Map,uint32 Gen,const TArray<FBurstEvent>& Events,FBlood& Blood,FEntities& Entities){
  if(Gen!=Generation){Generation=Gen;Seen=0;Reset();}
  if(!Map||Map>=uint32(MapCount))return;
  Current=Map;
  for(const FBurstEvent& E:Events){
   if(E.Number<=Seen)continue;
   Seen=E.Number;
   if(!Rows[Map].IsValidIndex(E.Row))continue;
   const FVector At=FVector(E.At[0]-1408.f,320.f-E.At[1],E.At[2]+416.f)*2.54;
   Fire(Rows[Map][E.Row],At,Blood,Entities);
   UE_LOG(LogTemp,Display,TEXT("Burst map=%s row=%d number=%u at=%s"),MapTag(Map),int32(E.Row),E.Number,*At.ToCompactString());
  }
 }
 void Tick(float Dt,const FVector& Eye,bool Visible,const FEntities& Entities){
  auto* C=Comp.Get();if(!C)return;
  if(Visible&&Dt>0.f&&Current)for(FTrail& T:Trails[Current]){
   FVector At;
   if(!T.On||!Entities.Shown(Current,T.Slot,At)){T.Placed=false;continue;}
   const FVector From=T.Last;const bool Known=T.Placed&&FVector::Dist(From,At)<1500.;
   T.Last=At;T.Placed=true;
   if(!Known){T.Owed=0.f;continue;}
   T.Owed+=T.Rate*FMath::Min(Dt,.1f);
   const int32 Count=int32(T.Owed);T.Owed-=float(Count);
   const float Haze=T.FogEnd>T.FogStart?FMath::Clamp(float((FVector::Dist(Eye,At)-T.FogStart)/(T.FogEnd-T.FogStart)),0.f,1.f):0.f;
   for(int32 I=0;I<Count;++I){
    FParticle* P=Emit(FMath::Lerp(From,At,(I+1.)/Count)+Rand.VRand()*T.Spread*.5f,FMath::Lerp(T.Color,T.Fog,Haze));if(!P)break;
    P->Sky=T.Sky;
    P->Vel=Rand.VRand()*T.Spread*.5f;P->Size0=T.Start;P->Size1=T.End;P->Life=T.Life;P->Fade=.05f;P->Alpha=T.Alpha;
   }
  }
  const bool Show=Visible&&Alive>0;
  if(C->IsVisible()!=Show)C->SetVisibility(Show);
  Dt=FMath::Clamp(Dt,0.f,.1f);
  FlashTick(Dt,Eye,Visible);
  if(!Show||Dt<=0.f)return;
  FPlume::FBudget Budget;
  for(int32 I=0;I<Capacity;++I){
   FParticle& P=Particles[I];
   if(!P.Alive)continue;
   P.Age+=Dt;
   if(P.Age>=P.Life){Clear(I);continue;}
   P.Vel*=FMath::Exp(-P.Drag*Dt);P.Vel.Z+=P.Rise*Dt;
   P.Pos+=P.Vel*Dt;P.Roll+=P.Turn*Dt;
   const float T=P.Age/P.Life;
   const float Growth=P.Stone?.73f*FMath::SmoothStep(0.f,.35f,P.Age)+.27f*FMath::Sqrt(T):FMath::Sqrt(T);
   const float Size=FMath::Lerp(P.Size0,P.Size1,Growth);
   FLinearColor Day=P.Sky||Current>=uint32(MapCount)?FLinearColor::Black:StreetAt(Streets[Current],P.Pos);
   if(P.Stone){
    // A little diffuse bounce on the pale fractured face, never added
    // on top of brighter street lighting.
    Day.R=FMath::Max(Day.R,.115f);Day.G=FMath::Max(Day.G,.077f);Day.B=FMath::Max(Day.B,.048f);
   }
   C->SetCustomDataValue(I,6,Day.R,false);C->SetCustomDataValue(I,7,Day.G,false);C->SetCustomDataValue(I,8,Day.B,false);
   const double Push=P.Sky?FEntities::SkyPush:1.;
   if(Soft){
    const float Decay=P.Stone?1.f-FMath::SmoothStep(.13f,1.f,T):FMath::Square(1.f-T);
    const float Alpha=P.Alpha*FMath::SmoothStep(0.f,FMath::Max(P.Fade,.01f),P.Age)*Decay;
    FPlume::Draw(C,I,Eye,Eye+(P.Pos-Eye)*Push,Size*float(Push),P.Wide,P.Roll,T,Alpha,
                 P.Stone||P.BlastSmoke?&Budget:nullptr);
    continue;
   }
   FVector To=Eye-P.Pos;const double Far=To.Size();
   if(Far<1.)continue;
   To/=Far;
   // A sheet right before the eye would hide everything.
   const float Close=FMath::Clamp(float(Far/FMath::Max(Size*.6f,1.f))-.4f,0.f,1.f);
   const FQuat Face=FQuat(To,FMath::DegreesToRadians(P.Roll))*FQuat::FindBetweenNormals(FVector::UpVector,To);
   // Smoke of the sky keeps its picture but stays behind the whole map.
   const float Wide=Size*float(Push)/100.f;
   C->UpdateInstanceTransform(I,FTransform(Face,Eye+(P.Pos-Eye)*Push,FVector(Wide*P.Wide,Wide/FMath::Abs(P.Wide),1.f)),false,false);
   // Where it meets a wall it thins out over a third of its own width.
   C->SetCustomDataValue(I,5,Size*float(Push)*.35f,false);
   C->SetCustomDataValue(I,0,P.Alpha*FMath::Min(1.f,P.Age/FMath::Max(P.Fade,.01f))*FMath::Square(1.f-T)*Close,false);
  }
  static const bool Trace=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_PLUME_TRACE"))==TEXT("1");
  if(Trace&&Budget.Area>0.f&&(BudgetLog+=Dt)>.2f){
   BudgetLog=0.f;
   UE_LOG(LogTemp,Display,TEXT("Plume blast near=%d area=%.2f"),Budget.Near,Budget.Area);
  }
  if(!InstanceUpdates)C->MarkRenderStateDirty();
 }
};

} // namespace Ashen
