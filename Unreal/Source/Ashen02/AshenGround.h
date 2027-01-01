#pragma once

#include "CoreMinimal.h"
#include "Components/HierarchicalInstancedStaticMeshComponent.h"
#include "Components/InstancedStaticMeshComponent.h"
#include "Engine/StaticMesh.h"
#include "Engine/StaticMeshActor.h"
#include "Engine/World.h"
#include "GameFramework/Actor.h"
#include "HAL/PlatformMisc.h"
#include "Materials/MaterialInstanceDynamic.h"
#include "Misc/FileHelper.h"
#include "Misc/Paths.h"
#include "Serialization/JsonSerializer.h"
#include "AshenMaps.h"
#include "AshenVeg.h"

namespace Ashen {

// Outdoor life of the chapter maps (Tools/map_grass.sh): the grass the map
// scattered itself (detail props), falling birch leaves and a faint mist and
// dust along the ground. Nothing here collides or casts a shadow; L00 has none.
// RB_GRASS=0: no grass. RB_AIR=0: no leaves, mist or dust.
class FGround {
 // Every DriftEvery-th leaf is one the wind carries along the ground.
 static constexpr int32 LeafKinds=3,LeavesPerKind=100,DriftEvery=5,Mists=64,Dusts=44;
 static constexpr float Cell=300.f,LeafRange=3600.f,MistBox=2800.f,DustBox=1800.f;

 struct FTree{FVector Min,Max;};
 struct FLeaf{FVector Pos;FQuat Turn;FVector Axis;float Floor=0.f,Fall=60.f,Phase=0.f,Spin=1.f,Rest=0.f,Size=10.f;int32 Tree=-1;bool Landed=false,Drifting=false;};
 struct FMap{
  TArray<TWeakObjectPtr<UHierarchicalInstancedStaticMeshComponent>> Grass;
  TArray<TWeakObjectPtr<UMaterialInstanceDynamic>> GrassLook;
  TWeakObjectPtr<UInstancedStaticMeshComponent> Leaves[LeafKinds],Mist,Dust;
  TArray<FTree> Trees;
  TMap<FIntPoint,float> Ground;            // mean grass height per cell
  FVector Wind=FVector(1,0,0);
  float WindSpeed=100.f;
  int32 Count=0;
  bool Loaded=false,Visible=false;
 };
 FMap Maps[MapCount];
 uint32 ShownMap=MAX_uint32;
 TArray<FLeaf> Leaves;
 TArray<FTransform> LeafT[LeafKinds],MistT,DustT;
 FRandomStream Rand{20261};
 uint32 LeafMap=MAX_uint32;
 float Time=0.f;

 static bool RecreateInstances(){
  static const bool Recreate=Off(TEXT("RB_FX_ISM"));
  return Recreate;
 }
 static FTransform Hidden(){return FTransform(FQuat::Identity,FVector::ZeroVector,FVector::ZeroVector);}
 static float Hash(int32 A,int32 B){return FMath::Frac(FMath::Sin(A*127.1f+B*311.7f)*43758.5453f);}
 static bool Off(const TCHAR* Name){return FPlatformMisc::GetEnvironmentVariable(Name)==TEXT("0");}

 template<class T> static T* Pool(UWorld* W,UStaticMesh* Mesh,UMaterialInterface* Material,int32 Data){
  AActor* Actor=W->SpawnActor<AActor>();
  if(!Actor||!Mesh||!Material)return nullptr;
  auto* C=NewObject<T>(Actor);
  Actor->SetRootComponent(C);
  C->SetStaticMesh(Mesh);C->SetMaterial(0,Material);
  C->SetMobility(EComponentMobility::Movable);
  C->SetCollisionEnabled(ECollisionEnabled::NoCollision);
  C->SetCanEverAffectNavigation(false);
  C->SetCastShadow(false);C->SetNumCustomDataFloats(Data);
  C->bAffectDistanceFieldLighting=false;
  C->RegisterComponent();C->SetVisibility(false);
  return C;
 }
 static UMaterialInterface* Material(const FString& Tag,const TCHAR* Name){
  return LoadObject<UMaterialInterface>(nullptr,*FString::Printf(TEXT("/Game/%sGrass/%s.%s"),*Tag,Name,Name),nullptr,LOAD_NoWarn);
 }

 bool LoadGrass(UWorld* W,const FString& Base,const FString& Tag,const TSharedPtr<FJsonObject>& Meta,FMap& M){
  TArray<uint8> Raw;
  if(!FFileHelper::LoadFileToArray(Raw,*(Base/(Tag+TEXT("Grass/grass.bin"))))||Raw.Num()<12||FMemory::Memcmp(Raw.GetData(),"GR01",4)!=0)return false;
  uint32 Kinds=0,Count=0;
  FMemory::Memcpy(&Kinds,Raw.GetData()+4,4);FMemory::Memcpy(&Count,Raw.GetData()+8,4);
  const TArray<TSharedPtr<FJsonValue>>* Sprites=nullptr;
  if(Kinds==0||Kinds>64||int64(Raw.Num())!=12+int64(Count)*32||!Meta->TryGetArrayField(TEXT("sprites"),Sprites)||Sprites->Num()!=int32(Kinds))return false;
  struct FRow{float X,Y,Z,Scale,R,G,B;uint32 Kind;};
  static_assert(sizeof(FRow)==32);
  const FRow* Rows=reinterpret_cast<const FRow*>(Raw.GetData()+12);
  // Height of the ground under outdoor grass, for the mist and the dust.
  TMap<FIntPoint,FVector2f> Sum;
  for(uint32 I=0;I<Count;++I){
   FVector2f& S=Sum.FindOrAdd(FIntPoint(FMath::FloorToInt32(Rows[I].X/Cell),FMath::FloorToInt32(Rows[I].Y/Cell)));
   S.X+=Rows[I].Z;S.Y+=1.f;
  }
  for(const auto& P:Sum)M.Ground.Add(P.Key,P.Value.X/P.Value.Y);
  // A map with Private/<tag>Veg has its grass from AshenVeg.h; the heights above stay in use.
  if(Off(TEXT("RB_GRASS"))||FVeg::Owns(Base,Tag))return true;
  UStaticMesh* Tuft=LoadObject<UStaticMesh>(nullptr,*FString::Printf(TEXT("/Game/%sGrass/SM_Tuft.SM_Tuft"),*Tag),nullptr,LOAD_NoWarn);
  UMaterialInterface* Parent=Material(Tag,TEXT("M_Grass"));
  if(!Tuft||!Parent)return true;
  TArray<double> Tint;
  {const TArray<TSharedPtr<FJsonValue>>* V=nullptr;if(Meta->TryGetArrayField(TEXT("color"),V))for(const auto& E:*V)Tint.Add(E->AsNumber());}
  for(uint32 K=0;K<Kinds;++K){
   const auto S=(*Sprites)[K]->AsObject();
   const TArray<TSharedPtr<FJsonValue>>* Uv=nullptr;
   if(!S.IsValid()||!S->TryGetArrayField(TEXT("uv"),Uv)||Uv->Num()!=4)continue;
   const float Wide=float(S->GetNumberField(TEXT("w")))/100.f,High=float(S->GetNumberField(TEXT("h")))/100.f;
   TArray<FTransform> Transforms;TArray<float> Data;
   for(uint32 I=0;I<Count;++I){
    const FRow& R=Rows[I];
    if(R.Kind!=K)continue;
    Transforms.Emplace(FRotator(0.f,360.f*Hash(I,7),0.f),FVector(R.X,R.Y,R.Z),FVector(Wide,Wide,High)*R.Scale);
    Data.Append({R.R,R.G,R.B,R.X,R.Y,R.Z});
   }
   if(Transforms.IsEmpty())continue;
   auto* MID=UMaterialInstanceDynamic::Create(Parent,W);
   MID->SetVectorParameterValue(TEXT("UVRect"),FLinearColor((*Uv)[0]->AsNumber(),(*Uv)[1]->AsNumber(),(*Uv)[2]->AsNumber(),(*Uv)[3]->AsNumber()));
   MID->SetVectorParameterValue(TEXT("Wind"),FLinearColor(M.Wind.X,M.Wind.Y,0.f,0.f));
   if(Tint.Num()==3)MID->SetVectorParameterValue(TEXT("Tint"),FLinearColor(Tint[0],Tint[1],Tint[2]));
   auto* C=Pool<UHierarchicalInstancedStaticMeshComponent>(W,Tuft,MID,6);
   if(!C)continue;
   // The material sinks a tuft into the ground before the cull takes it.
   C->SetCullDistances(4100,4400);
   C->bAutoRebuildTreeOnInstanceChanges=false;
   C->AddInstances(Transforms,false,true);
   for(int32 I=0;I<Transforms.Num();++I)C->SetCustomData(I,MakeArrayView(&Data[I*6],6),false);
   C->BuildTreeIfOutdated(false,true);
   M.Count+=Transforms.Num();
   M.Grass.Add(C);M.GrassLook.Add(MID);
  }
  return true;
 }

 // Birches and the yellowing shrubs of the map drop the leaves.
 static void FindTrees(const FString& Base,uint32 Map,const TArray<AStaticMeshActor*>& Actors,TArray<FTree>& Out){
  FString Text;TSharedPtr<FJsonObject> Root;const TSharedPtr<FJsonObject>* Paths=nullptr;
  if(!FFileHelper::LoadFileToString(Text,*(Base/FString(MapName(Map))/TEXT("props.json")))||
     !FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Text),Root)||!Root.IsValid()||
     !Root->TryGetObjectField(TEXT("paths"),Paths))return;
  TSet<FString> Names;
  for(const auto& Pair:(*Paths)->Values){
   const FString Model(Pair.Key);
   if(Model.Contains(TEXT("bouleau"))||Model.Contains(TEXT("tree_red"))||Model.Contains(TEXT("bush05lighter"))||Model.Contains(TEXT("busheslighter")))
    Names.Add(Pair.Value->AsString());
  }
  for(AStaticMeshActor* A:Actors){
   if(!A)continue;
   auto* C=A->GetStaticMeshComponent();
   if(!C->GetStaticMesh())continue;
   if(!Names.Contains(C->GetStaticMesh()->GetName()))continue;
   const FBox B=C->Bounds.GetBox();
   if(B.Max.Z-B.Min.Z>100.)Out.Add({B.Min,B.Max});
  }
 }

 void LoadAir(UWorld* W,const FString& Tag,FMap& M){
  UStaticMesh* Plane=LoadObject<UStaticMesh>(nullptr,TEXT("/Engine/BasicShapes/Plane.Plane"));
  UMaterialInterface* Leaf=Material(Tag,TEXT("M_Leaf"));
  UMaterialInterface* Puff=Material(Tag,TEXT("M_Mist"));
  if(!Plane||!Leaf||!Puff)return;
  // Single leaves of bouleau_leaves01 (512 texels).
  static const float Rect[LeafKinds][4]={{4,14,63,104},{65,50,126,108},{129,40,183,105}};
  for(int32 K=0;K<LeafKinds;++K){
   auto* MID=UMaterialInstanceDynamic::Create(Leaf,W);
   MID->SetVectorParameterValue(TEXT("UVRect"),FLinearColor(Rect[K][0]/512.f,Rect[K][1]/512.f,Rect[K][2]/512.f,Rect[K][3]/512.f));
   MID->SetVectorParameterValue(TEXT("Tint"),FLinearColor(1.f,.9f,.7f));
   M.Leaves[K]=Pool<UInstancedStaticMeshComponent>(W,Plane,MID,0);
   if(auto* C=M.Leaves[K].Get())for(int32 I=0;I<LeavesPerKind;++I)C->AddInstance(Hidden(),true);
  }
  auto Puffs=[&](const FLinearColor& Colour,int32 Count){
   auto* MID=UMaterialInstanceDynamic::Create(Puff,W);
   MID->SetVectorParameterValue(TEXT("Colour"),Colour);
   auto* C=Pool<UInstancedStaticMeshComponent>(W,Plane,MID,1);
   if(C){C->TranslucencySortPriority=1;for(int32 I=0;I<Count;++I)C->AddInstance(Hidden(),true);}
   return C;
  };
  const float Day=Tag==TEXT("L02")?.5f:1.f;
  M.Mist=Puffs(FLinearColor(.15f,.175f,.21f)*Day,Mists);
  M.Dust=Puffs(FLinearColor(.19f,.155f,.11f)*Day,Dusts);
 }

 bool GroundAt(const FMap& M,const FVector& P,float& Z)const{
  const FIntPoint C(FMath::FloorToInt32(P.X/Cell),FMath::FloorToInt32(P.Y/Cell));
  if(const float* H=M.Ground.Find(C)){Z=*H;return true;}
  // One cell aside: the road between two verges.
  static const FIntPoint Near[4]={{1,0},{-1,0},{0,1},{0,-1}};
  for(const FIntPoint& N:Near)if(const float* H=M.Ground.Find(C+N)){Z=*H;return true;}
  return false;
 }

 void Spawn(const FMap& M,FLeaf& L,const TArray<int32>& Near,bool Anywhere){
  L.Tree=-1;
  if(Near.IsEmpty())return;
  L.Tree=Near[Rand.RandHelper(Near.Num())];
  const FTree& T=M.Trees[L.Tree];
  const FVector Mid=(T.Min+T.Max)*.5,Half=(T.Max-T.Min)*.5;
  const float High=float(T.Max.Z-T.Min.Z);
  L.Floor=float(T.Min.Z)+2.f;
  float Ground=0.f;
  L.Pos=FVector(Mid.X+Half.X*Rand.FRandRange(-.9f,.9f),Mid.Y+Half.Y*Rand.FRandRange(-.9f,.9f),
                T.Min.Z+High*Rand.FRandRange(.45f,.95f));
  if(GroundAt(M,L.Pos,Ground)&&FMath::Abs(Ground-L.Floor)<200.f)L.Floor=Ground+2.f;
  if(Anywhere)L.Pos.Z=FMath::Lerp(L.Floor,float(L.Pos.Z),Rand.FRand());
  L.Fall=Rand.FRandRange(35.f,75.f);L.Phase=Rand.FRandRange(0.f,2.f*PI);
  L.Spin=Rand.FRandRange(1.2f,3.6f)*(Rand.FRand()<.5f?-1.f:1.f);
  L.Axis=Rand.VRand();L.Turn=FQuat(Rand.VRand(),Rand.FRandRange(0.f,2.f*PI));
  L.Size=Rand.FRandRange(10.f,16.f);L.Rest=0.f;L.Landed=false;L.Drifting=false;
 }

 // A leaf skipping along the ground, somewhere upwind of the camera.
 bool SpawnDrift(const FMap& M,FLeaf& L,const FVector& Camera){
  for(int32 Try=0;Try<4;++Try){
   const FVector P=Camera-M.Wind*Rand.FRandRange(-300.f,900.f)+
                   FVector(Rand.FRandRange(-1100.f,1100.f),Rand.FRandRange(-1100.f,1100.f),0.f);
   float Ground=0.f;
   if(!GroundAt(M,P,Ground)||Camera.Z-Ground<40.||Camera.Z-Ground>700.)continue;
   L.Tree=0;L.Drifting=true;L.Landed=false;L.Floor=Ground+3.f;
   L.Pos=FVector(P.X,P.Y,L.Floor);L.Rest=Rand.FRandRange(5.f,11.f);
   L.Phase=Rand.FRandRange(0.f,2.f*PI);L.Spin=Rand.FRandRange(3.f,7.f);
   L.Axis=Rand.VRand();L.Turn=FQuat(Rand.VRand(),Rand.FRandRange(0.f,2.f*PI));
   L.Size=Rand.FRandRange(9.f,14.f);L.Fall=Rand.FRandRange(.7f,1.4f);
   return true;
  }
  L.Tree=-1;
  return false;
 }

 void TickLeaves(float Dt,const FVector& Camera,uint32 MapId,FMap& M){
  if(!M.Leaves[0].IsValid())return;
  TArray<int32> Near;
  for(int32 I=0;I<M.Trees.Num();++I)
   if(FVector::DistSquared2D((M.Trees[I].Min+M.Trees[I].Max)*.5,Camera)<double(LeafRange)*LeafRange)Near.Add(I);
  const int32 Total=LeafKinds*LeavesPerKind;
  if(LeafMap!=MapId||Leaves.Num()!=Total){
   LeafMap=MapId;Leaves.SetNum(Total);
   for(int32 I=0;I<Total;++I){Leaves[I]=FLeaf();if(I%DriftEvery)Spawn(M,Leaves[I],Near,true);}
  }
  // A few trees do not get the whole pool.
  const int32 Used=FMath::Min(Total,Near.Num()*40);
  for(int32 K=0;K<LeafKinds;++K)LeafT[K].Init(Hidden(),LeavesPerKind);
  const float Gust=.75f+.35f*FMath::Sin(Time*.31f)+.2f*FMath::Sin(Time*.83f);
  for(int32 I=0;I<Total;++I){
   FLeaf& L=Leaves[I];
   if(I%DriftEvery==0){
    const bool Far=L.Tree<0||!L.Drifting||FVector::DistSquared2D(L.Pos,Camera)>1600.*1600.;
    if(Far&&!SpawnDrift(M,L,Camera))continue;
    float Ground=0.f;
    if(Dt>0.f){
     // Tumbles in small hops, faster in a gust.
     const float Blow=Gust*Gust*L.Fall;
     FVector Next=L.Pos+M.Wind*(M.WindSpeed*1.7f*Blow*Dt)+
                  FVector(-M.Wind.Y,M.Wind.X,0.)*(FMath::Sin(Time*1.9f+L.Phase)*40.f*Dt);
     L.Rest-=Dt;
     if(L.Rest<=0.f||!GroundAt(M,Next,Ground)){SpawnDrift(M,L,Camera);continue;}
     const float Hop=FMath::Max(0.f,FMath::Sin(Time*3.1f*L.Fall+L.Phase))*FMath::Clamp(Blow-.45f,0.f,1.f)*38.f;
     L.Floor=FMath::FInterpTo(L.Floor,Ground+3.f,Dt,5.f);
     Next.Z=L.Floor+Hop;L.Pos=Next;
     if(Hop>1.f)L.Turn=(FQuat(L.Axis,L.Spin*Dt)*L.Turn).GetNormalized();
    }
    LeafT[I%LeafKinds][I/LeafKinds]=FTransform(L.Turn,L.Pos,FVector(L.Size*.0075f,L.Size*.01f,1.f)*FMath::Clamp(L.Rest,0.f,1.f));
    continue;
   }
   if(I>=Used||Near.IsEmpty())continue;
   if(L.Drifting)L.Tree=-1;
   const bool Lost=L.Tree<0||!M.Trees.IsValidIndex(L.Tree)||FVector::DistSquared2D(L.Pos,Camera)>double(LeafRange+900.f)*(LeafRange+900.f);
   if(Lost)Spawn(M,L,Near,true);
   if(L.Tree<0)continue;
   float Scale=1.f;
   if(L.Landed){
    L.Rest-=Dt;
    Scale=FMath::Clamp(L.Rest,0.f,1.f);
    if(L.Rest<=0.f){Spawn(M,L,Near,false);Scale=1.f;}
   }else if(Dt>0.f){
    const float Sway=FMath::Sin(Time*2.3f+L.Phase);
    const FVector Side(-M.Wind.Y,M.Wind.X,0.);
    FVector V=M.Wind*(M.WindSpeed*Gust*(.45f+.4f*Hash(I,3)))+Side*(Sway*45.f);
    V.Z=-L.Fall*(1.f+.45f*FMath::Cos(Time*4.6f+2.f*L.Phase));
    L.Pos+=V*Dt;
    L.Turn=(FQuat(L.Axis,L.Spin*Dt)*L.Turn).GetNormalized();
    if(L.Pos.Z<=L.Floor){
     L.Pos.Z=L.Floor;L.Landed=true;L.Rest=Rand.FRandRange(4.f,9.f);
     L.Turn=FRotator(Rand.FRandRange(-8.f,8.f),Rand.FRandRange(0.f,360.f),Rand.FRandRange(-8.f,8.f)).Quaternion();
    }
   }
   LeafT[I%LeafKinds][I/LeafKinds]=FTransform(L.Turn,L.Pos,FVector(L.Size*.0075f,L.Size*.01f,1.f)*Scale);
  }
  for(int32 K=0;K<LeafKinds;++K)if(auto* C=M.Leaves[K].Get())C->BatchUpdateInstancesTransforms(0,LeafT[K],true,RecreateInstances(),true);
 }

 // World-fixed puffs that repeat around the camera and drift with the wind.
 void TickPuffs(const FVector& Camera,const FMap& M,UInstancedStaticMeshComponent* C,TArray<FTransform>& Out,
                int32 Count,float Box,float Speed,float Wide,float Tall,float Strength,int32 Seed){
  if(!C)return;
  Out.Init(Hidden(),Count);
  const float Gust=.5f+.5f*FMath::Sin(Time*.31f+Seed);
  for(int32 I=0;I<Count;++I){
   FVector P(Hash(I,Seed)*Box+M.Wind.X*Speed*Time,Hash(I,Seed+1)*Box+M.Wind.Y*Speed*Time,0.);
   for(int32 K=0;K<2;++K){double R=P[K]-(Camera[K]-Box*.5);R-=FMath::FloorToDouble(R/Box)*Box;P[K]=Camera[K]-Box*.5+R;}
   float Ground=0.f,Alpha=0.f;
   const float Size=Wide*(.7f+.6f*Hash(I,Seed+2));
   if(GroundAt(M,P,Ground)&&Camera.Z-Ground>40.&&Camera.Z-Ground<700.){
    P.Z=Ground+Size*Tall*(.25f+.3f*Hash(I,Seed+3));
    const float D=float(FVector::Dist2D(P,Camera));
    Alpha=Strength*FMath::Clamp((D-120.f)/260.f,0.f,1.f)*FMath::Clamp((Box*.5f-D)/300.f,0.f,1.f)*(.55f+.45f*Hash(I,Seed+4));
    if(Seed>40)Alpha*=.35f+.65f*Gust;
   }
   const FVector To=(Camera-P).GetSafeNormal();
   const FVector Side=FVector::CrossProduct(FVector::UpVector,To).GetSafeNormal();
   if(Alpha>.01f&&!Side.IsNearlyZero())
    Out[I]=FTransform(FRotationMatrix::MakeFromXZ(Side,To).ToQuat(),P,FVector(Size/100.f,Size*Tall/100.f,1.f));
   C->SetCustomDataValue(I,0,Alpha,false);
  }
  C->BatchUpdateInstancesTransforms(0,Out,true,RecreateInstances(),true);
 }

 static void Show(FMap& M,bool On){
  if(M.Visible==On)return;
  M.Visible=On;
  for(const auto& C:M.Grass)if(C.IsValid())C->SetVisibility(On);
  for(const auto& C:M.Leaves)if(C.IsValid())C->SetVisibility(On);
  if(M.Mist.IsValid())M.Mist->SetVisibility(On);
  if(M.Dust.IsValid())M.Dust->SetVisibility(On);
 }

public:
 // After the static actors of the map stand; maps without Private/<tag>Grass get nothing.
 void Load(UWorld* W,const FString& Base,uint32 MapId,const TArray<AStaticMeshActor*>& Actors){
  if(!W||MapId==0||MapId>=uint32(MapCount)||Maps[MapId].Loaded)return;
  if(Off(TEXT("RB_GRASS"))&&Off(TEXT("RB_AIR")))return;
  FMap& M=Maps[MapId];
  M.Loaded=true;
  const double T0=FPlatformTime::Seconds();
  const FString Tag=MapTag(MapId);
  FString Text;TSharedPtr<FJsonObject> Meta;
  if(!FFileHelper::LoadFileToString(Text,*(Base/(Tag+TEXT("Grass/meta.json"))))||
     !FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Text),Meta)||!Meta.IsValid())return;
  const TArray<TSharedPtr<FJsonValue>>* Wind=nullptr;
  if(Meta->TryGetArrayField(TEXT("wind"),Wind)&&Wind->Num()==2)M.Wind=FVector((*Wind)[0]->AsNumber(),(*Wind)[1]->AsNumber(),0.).GetSafeNormal();
  double Speed=0.;if(Meta->TryGetNumberField(TEXT("wind_speed"),Speed))M.WindSpeed=float(Speed);
  if(!LoadGrass(W,Base,Tag,Meta,M))return;
  if(!Off(TEXT("RB_AIR"))){FindTrees(Base,MapId,Actors,M.Trees);LoadAir(W,Tag,M);}
  UE_LOG(LogTemp,Display,TEXT("Ground %s grass=%d/%d trees=%d cells=%d load_ms=%.1f"),*Tag,M.Count,
         int32(Meta->GetNumberField(TEXT("count"))),M.Trees.Num(),M.Ground.Num(),1000.*(FPlatformTime::Seconds()-T0));
 }

 void Hide(){if(ShownMap<uint32(MapCount))Show(Maps[ShownMap],false);ShownMap=MAX_uint32;}
 // The map was left and its actors are gone.
 void Unload(uint32 MapId){
  if(MapId>=uint32(MapCount))return;
  if(ShownMap==MapId)ShownMap=MAX_uint32;
  Maps[MapId]=FMap();
  if(LeafMap==MapId)LeafMap=MAX_uint32;
 }

 // Dt is zero while the game is paused: everything holds its place.
 void Tick(float Dt,const FVector& Camera,uint32 MapId,bool Visible){
  if(!Visible||MapId>=uint32(MapCount)){Hide();return;}
  if(ShownMap!=MapId){Hide();ShownMap=MapId;}
  Show(Maps[MapId],true);
  FMap& M=Maps[MapId];
  if(!M.Loaded)return;
  Dt=FMath::Clamp(Dt,0.f,.1f);Time+=Dt;
  for(const auto& L:M.GrassLook)if(L.IsValid())L->SetScalarParameterValue(TEXT("SwayTime"),Time);
  TickLeaves(Dt,Camera,MapId,M);
  TickPuffs(Camera,M,M.Mist.Get(),MistT,Mists,MistBox,18.f,460.f,.34f,.95f,11);
  TickPuffs(Camera,M,M.Dust.Get(),DustT,Dusts,DustBox,M.WindSpeed*1.3f,220.f,.3f,.8f,47);
 }
};

} // namespace Ashen
