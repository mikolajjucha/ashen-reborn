#pragma once

#include "CoreMinimal.h"
#include "Components/InstancedStaticMeshComponent.h"
#include "Engine/StaticMesh.h"
#include "Engine/World.h"
#include "GameFramework/Actor.h"
#include "Misc/FileHelper.h"
#include "Misc/Paths.h"
#include "AshenRope.h"

class FAshenChain {
 enum EGroup { Static, Crate, Snapped, Coffin, GroupCount };
 enum EShape { Link, Rope, Cable, ShapeCount };
 TWeakObjectPtr<UInstancedStaticMeshComponent> Meshes[GroupCount][ShapeCount];
 uint32 MapId=MAX_uint32,Generation=0;
 bool HasSignal=false,ChainBroken=false,CoffinRopes=false;

 static FVector AtDistance(const TArray<FVector>& Points,const TArray<double>& Lengths,double Distance){
  for(int32 I=1;I<Points.Num();++I){
   if(Distance<=Lengths[I]){
    const double Span=Lengths[I]-Lengths[I-1];
    return Span>0 ? FMath::Lerp(Points[I-1],Points[I],(Distance-Lengths[I-1])/Span) : Points[I];
   }
  }
  return Points.Last();
 }

 uint32 SceneIndex=0;
 void Show(){
  const bool L00=MapId==SceneIndex&&HasSignal;
  const bool Visible[GroupCount]={L00,L00&&!ChainBroken,L00&&ChainBroken,L00&&CoffinRopes};
  for(int32 Group=0;Group<GroupCount;++Group)
   for(auto& Mesh:Meshes[Group])
    if(auto* Component=Mesh.Get())
     if(Component->IsVisible()!=Visible[Group])Component->SetVisibility(Visible[Group],true);
 }

 void AddSpan(EGroup Group,EShape Shape,double Width,const TArray<FVector>& Points){
  auto* Mesh=Meshes[Group][Shape].Get();
  if(!Mesh||Points.Num()<2||Width<=0)return;
  TArray<double> Lengths{0};
  for(int32 I=1;I<Points.Num();++I)
   Lengths.Add(Lengths.Last()+FVector::Distance(Points[I-1],Points[I]));
  const double Length=Lengths.Last();
  if(Length<=KINDA_SMALL_NUMBER)return;

  if(Shape!=Link&&Mesh->GetStaticMesh()&&Mesh->GetStaticMesh()==Ashen::RopeAsset()){
   // Equal chords along the curve, a few lays each.
   const int32 Pieces=FMath::Clamp(FMath::RoundToInt(Length/(4*Ashen::RopeLay*Width)),1,256);
   TArray<FTransform> Out;
   for(int32 I=0;I<Pieces;++I)
    Ashen::RopeSpan(AtDistance(Points,Lengths,Length*I/Pieces),AtDistance(Points,Lengths,Length*(I+1)/Pieces),Width,Out);
   for(const FTransform& T:Out)Mesh->AddInstance(T);
   return;
  }

  if(Shape!=Link){
   for(int32 I=1;I<Points.Num();++I){
    const FVector Delta=Points[I]-Points[I-1];
    if(Delta.IsNearlyZero())continue;
    Mesh->AddInstance(FTransform(FQuat::FindBetweenNormals(FVector::UpVector,Delta.GetSafeNormal()),
                                 (Points[I]+Points[I-1])*0.5,FVector(Width,Width,Delta.Size()/2.54)));
   }
   return;
  }

  const double Scale=Width/7.0;
  const double HalfLink=FMath::Min(Length*0.5,6.0*Scale*2.54);
  const double Travel=Length-2*HalfLink;
  const int32 Count=FMath::Clamp(FMath::RoundToInt(Travel/(9.25*Scale*2.54))+1,1,4096);
  for(int32 I=0;I<Count;++I){
   const double S=Count==1 ? Length*0.5 : HalfLink+Travel*I/(Count-1);
   const FVector Tangent=(AtDistance(Points,Lengths,S+HalfLink)-AtDistance(Points,Lengths,S-HalfLink)).GetSafeNormal();
   const FQuat Alignment=FQuat::FindBetweenNormals(FVector::UpVector,Tangent);
   const FQuat Turn(FVector::UpVector,(I&1)?HALF_PI:0.f);
   Mesh->AddInstance(FTransform(Alignment*Turn,AtDistance(Points,Lengths,S),
                                FVector(Scale,Scale,HalfLink/(6.0*2.54))));
  }
 }

public:
 void Load(UWorld* World,TFunctionRef<FVector(float,float,float)> Convert,
           const FString& DataSubdir=TEXT("L00Ropes"),
           const FString& AssetFolder=TEXT("/Game/L00Ropes"),uint32 SceneIdx=0){
  if(!World)return;
  SceneIndex=SceneIdx;
  const TCHAR* Names[ShapeCount]={TEXT("ChainLink"),TEXT("RopeTube"),TEXT("CableTube")};
  for(int32 Shape=0;Shape<ShapeCount;++Shape){
   const FString Path=AssetFolder/FString::Printf(TEXT("%s/StaticMeshes/%s.%s"),Names[Shape],Names[Shape],Names[Shape]);
   auto* Asset=LoadObject<UStaticMesh>(nullptr,*Path,{},LOAD_NoWarn);
   // Source's cable.vmt is a 1x1 white picture that the game darkens with its
   // vertex lighting; here it drew a glaring white bar. The twisted rope takes
   // cables too. RB_CABLE=0: the exported tube.
   const bool Strand=Shape==Rope||(Shape==Cable&&FPlatformMisc::GetEnvironmentVariable(TEXT("RB_CABLE"))!=TEXT("0"));
   if(Strand)if(auto* Strands=Ashen::RopeAsset())Asset=Strands;
   if(!Asset)continue;
   for(auto& Group:Meshes){
    auto* Actor=World->SpawnActor<AActor>();
    if(!Actor)continue;
    auto* Mesh=NewObject<UInstancedStaticMeshComponent>(Actor);
    Actor->SetRootComponent(Mesh);
    Mesh->SetStaticMesh(Asset);
    Mesh->SetMobility(EComponentMobility::Movable);
    Mesh->SetCollisionEnabled(ECollisionEnabled::NoCollision);
    Mesh->SetVisibility(false);
    Mesh->RegisterComponent();
    Group[Shape]=Mesh;
   }
  }

  if(DataSubdir==TEXT("L00Ropes")){
   AddSpan(Static,Link,7,{Convert(1409,2113,280),Convert(1409,2113,-373)});
   AddSpan(Snapped,Link,7,{Convert(549,-2351,325),Convert(549,-2351,-85)});
  }
  const FString Base=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_BASE"));
  TArray<FString> Rows;
  if(!FFileHelper::LoadFileToStringArray(Rows,*(Base/(DataSubdir/TEXT("spans.csv"))))){
   UE_LOG(LogTemp,Warning,TEXT("Ropes: missing span export under %s"),*Base);
   return;
  }
  for(const FString& Row:Rows){
   TArray<FString> Cells;
   Row.ParseIntoArray(Cells,TEXT(","),false);
   if(Cells.Num()<9||(Cells.Num()-3)%3!=0)continue;
   const EGroup Group=Cells[0]==TEXT("crate")?Crate:Cells[0]==TEXT("coffin")?Coffin:Static;
   const EShape Shape=Cells[1]==Names[Link]?Link:Cells[1]==Names[Rope]?Rope:Cable;
   TArray<FVector> Points;
   for(int32 I=3;I<Cells.Num();I+=3)
    Points.Add(Convert(FCString::Atof(*Cells[I]),FCString::Atof(*Cells[I+1]),FCString::Atof(*Cells[I+2])));
   AddSpan(Group,Shape,FCString::Atod(*Cells[2]),Points);
  }
  UE_LOG(LogTemp,Display,TEXT("Ropes: loaded %d map spans"),Rows.Num());
 }

 void Reset(uint32 NewMap,uint32 NewGeneration){
  MapId=NewMap;Generation=NewGeneration;HasSignal=false;ChainBroken=false;CoffinRopes=false;
  Show();
 }

 void SetSignal(bool Present){
  HasSignal=Present;
  Show();
 }

 void SetCoffinState(bool Present,uint32 Mask){
  CoffinRopes=Present&&(Mask&2u)!=0;
  Show();
 }

 void Apply(uint32 NewMap,uint32 NewGeneration,uint32 Flags){
  if(NewMap!=MapId||NewGeneration!=Generation)Reset(NewMap,NewGeneration);
  HasSignal=true;
  ChainBroken=(Flags&(1u<<5))!=0;
  Show();
 }
};
