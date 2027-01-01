#pragma once

#include "CoreMinimal.h"
#include "AshenBackdrop.h"
#include "Components/DecalComponent.h"
#include "Components/StaticMeshComponent.h"
#include "Engine/StaticMesh.h"
#include "Engine/StaticMeshActor.h"
#include "Engine/World.h"
#include "EngineUtils.h"
#include "HAL/PlatformMisc.h"
#include "Materials/MaterialInterface.h"
#include "Misc/FileHelper.h"
#include "Misc/Paths.h"
#include "Serialization/JsonSerializer.h"
#include "StaticMeshResources.h"
#include "UObject/StrongObjectPtr.h"
#include "AshenBlood.h"
#include "AshenEntities.h"
#include "AshenRig.h"

namespace Ashen {

// The player's sword or boot against the level (Tools/l00_impacts.py; every map
// has its own surfaces in Private/<Tag>Impacts, swings and decals are L00's). The
// strike moment comes from the attack animation (event 2186/2102), the surface
// from the game material, the mark from decals_subrect.txt. Source sends no
// such event to us, so UE traces the blow itself; hits on NPCs are left to the
// blood. RB_IMPACTS=0 switches it off.
class FImpacts {
 struct FSwing {float Cycle=.35f,Angle=0.f,Range=254.f;bool Kick=false,Sharp=false;};
 struct FDecal {TStrongObjectPtr<UMaterialInterface> Material;float Size=30.f,Axis=0.f;};
 static constexpr int32 BlockSize=32;
 struct FBlock {FVector3f Low,High;};
 using FCandidates=TArray<UStaticMeshComponent*,TInlineAllocator<256>>;
 struct FTriangle {FVector3f A,B,C,Low,High;uint8 Letter='C';};
 struct FPlay {
  int32 Id=0,Serial=0,Sequence=0,Slot=-1;
  float Cycle=0.f;
  bool Done=false,Seen=false;
 };
 // Two overlapping attacks may use the same sequence. Order changes when
 // another layer ends, while the Source overlay slot stays with the attack.
 FPlay* FindPlay(const AshenAnim::FLayer& Layer,bool Separate){
  FPlay* Nearest=nullptr;
  const int32 Slot=AshenAnim::LayerSlot(Layer.Flags);
  for(FPlay& P:Plays){
   if(P.Id!=Layer.Id||P.Sequence!=Layer.Sequence)continue;
   if(!Separate)return &P;
   if(P.Serial!=Layer.Serial||P.Slot!=Slot)continue;
   if(Slot>=0)return &P;
   // Old recordings have no slots. Match each previous cycle only once.
   if(!P.Seen&&(!Nearest||FMath::Abs(P.Cycle-Layer.Cycle)<FMath::Abs(Nearest->Cycle-Layer.Cycle)))Nearest=&P;
  }
  return Nearest;
 }
 struct FHit {
  FVector At=FVector::ZeroVector,Normal=FVector::UpVector;
  UStaticMeshComponent* On=nullptr; // null: the still level
  FString Mesh;
  double Distance=0.;
 };
 static constexpr int32 MaxMarks=64;
 TMap<FString,FSwing> Swings;
 // Per map: mesh names repeat between maps.
 struct FSurfaces {TMap<FString,uint8> Meshes;TArray<FTriangle> World;TArray<FBlock> Blocks;bool Read=false;} Surfaces[MapCount];
 uint32 Current=MAX_uint32;
 FString Private;
 TMap<uint8,TArray<FDecal>> Decals;
 TArray<FPlay> Plays;
 TArray<TWeakObjectPtr<UDecalComponent>> Marks;
 TWeakObjectPtr<UWorld> Level;
 TWeakObjectPtr<AActor> Root;
 FRandomStream Random{1907};
 int32 Next=0;
 bool Loaded=false,FastTrace=false;

 static bool Ray(const FVector& A,const FVector& B,const UStaticMeshComponent* C,FVector& Point,FVector& Normal,double& Best){
  const auto* Data=C->GetStaticMesh()->GetRenderData();
  if(!Data||!Data->LODResources.Num())return false;
  const auto& L=Data->LODResources[0];
  const auto& P=L.VertexBuffers.PositionVertexBuffer;
  if(!P.GetVertexData()||!L.IndexBuffer.GetAllowCPUAccess())return false;
  const auto Indices=L.IndexBuffer.GetArrayView();
  if(Indices.Num()>60000)return false;
  const FTransform& X=C->GetComponentTransform();
  const FVector Start=X.InverseTransformPosition(A),End=X.InverseTransformPosition(B);
  bool Found=false;
  for(int32 I=0;I+2<Indices.Num();I+=3){
   FVector Hit,N;
   if(!FMath::SegmentTriangleIntersection(Start,End,FVector(P.VertexPosition(Indices[I])),
      FVector(P.VertexPosition(Indices[I+1])),FVector(P.VertexPosition(Indices[I+2])),Hit,N))continue;
   const FVector At=X.TransformPosition(Hit);
   const double D=FVector::Dist(A,At);
   if(D>=Best)continue;
   Best=D;Point=At;Normal=X.TransformVectorNoScale(N).GetSafeNormal();Found=true;
   if(FVector::DotProduct(Normal,B-A)>0.)Normal=-Normal;
  }
  return Found;
 }
 // Nearest visible surface: the still level by query, props by their triangles.
 bool Trace(const FVector& A,const FVector& B,const AActor* Skip,FHit& Out,FCandidates& Candidates,bool Reuse) const{
  UWorld* W=Level.Get();
  if(!W)return false;
  double Best=FVector::Dist(A,B);
  bool Found=false;
  FCollisionQueryParams Params(SCENE_QUERY_STAT(AshenImpacts),true);
  FHitResult H;
  for(int32 Try=0;Try<4;++Try){
   if(!W->LineTraceSingleByChannel(H,A,B,ECC_Visibility,Params)||!H.bBlockingHit)break;
   const auto* C=Cast<UStaticMeshComponent>(H.GetComponent());
   // Flat overlay quads of the extras export are stains, not surfaces.
   if(C&&C->Mobility!=EComponentMobility::Movable&&H.GetActor()&&!H.GetActor()->IsHidden()&&
      !(C->GetStaticMesh()&&C->GetStaticMesh()->GetName().StartsWith(TEXT("Decal_")))){
    Best=H.Distance;Out.At=H.ImpactPoint;Out.Normal=H.ImpactNormal.GetSafeNormal();
    if(FVector::DotProduct(Out.Normal,B-A)>0.)Out.Normal=-Out.Normal;
    Out.On=nullptr;Out.Mesh=C->GetStaticMesh()?C->GetStaticMesh()->GetName():FString();Found=true;
    break;
   }
   if(!H.GetComponent())break;
   Params.AddIgnoredComponent(H.GetComponent());
  }
  // Keep the iteration order of the first ray, including candidates that
  // missed its box test. No world changes between rays of one strike.
  auto Test=[&](UStaticMeshComponent* C){
   const FBoxSphereBounds& Box=C->Bounds;
   if(!FMath::LineBoxIntersection(Box.GetBox(),A,B,B-A))return;
   const FString Name=C->GetStaticMesh()->GetName();
   if(Name.StartsWith(TEXT("Arms"))||Name.StartsWith(TEXT("Decal_"))||Name==TEXT("Plane")||Name==TEXT("Sphere"))return;
   if(Ray(A,B,C,Out.At,Out.Normal,Best)){Out.On=C;Out.Mesh=Name;Found=true;}
  };
  if(Reuse){
   for(auto* C:Candidates)Test(C);
  }else for(TActorIterator<AStaticMeshActor> It(W);It;++It){
   auto* C=It->GetStaticMeshComponent();
   if(*It==Skip||It->IsHidden()||!C||C->Mobility!=EComponentMobility::Movable||!C->IsVisible()||!C->GetStaticMesh())continue;
   if(C->Bounds.SphereRadius<16.f||C->Bounds.SphereRadius>600.f)continue;
   if(FastTrace)Candidates.Add(C);
   Test(C);
  }
  Out.Distance=Best;
  return Found;
 }
 uint8 Letter(const FHit& Hit,const FVector& Eye) const{
  const FSurfaces& Here=Surfaces[Current<uint32(MapCount)?Current:0];
  if(const uint8* Known=Here.Meshes.Find(Hit.Mesh))return *Known;
  // Break parts keep the material of their family.
  for(const TCHAR* Wood:{TEXT("Barrel"),TEXT("Crate"),TEXT("Plank"),TEXT("Stave"),TEXT("Wood"),TEXT("Long"),TEXT("Skel")})
   if(Hit.Mesh.StartsWith(Wood))return 'W';
  if(Hit.Mesh.StartsWith(TEXT("Metal"))||Hit.Mesh.StartsWith(TEXT("Chain")))return 'M';
  // Merged sector meshes: the BSP face under the same ray.
  const FVector Dir=(Hit.At-Eye).GetSafeNormal();
  const FVector A=Eye,B=Hit.At+Dir*40.;
  const FVector3f Low(A.ComponentMin(B)),High(A.ComponentMax(B));
  double Best=40.;uint8 Found='C';
  // Contiguous blocks keep the original tie-break at shared BSP edges.
  auto Outside=[&](const auto& Box){
   return Box.Low.X>High.X||Box.High.X<Low.X||Box.Low.Y>High.Y||Box.High.Y<Low.Y||Box.Low.Z>High.Z||Box.High.Z<Low.Z;
  };
  for(int32 First=0;First<Here.World.Num();First+=BlockSize){
   if(FastTrace&&Outside(Here.Blocks[First/BlockSize]))continue;
   const int32 End=FMath::Min(First+BlockSize,Here.World.Num());
   for(int32 I=First;I<End;++I){
    const FTriangle& T=Here.World[I];
    if(Outside(T))continue;
    FVector P,N;
    if(!FMath::SegmentTriangleIntersection(A,B,FVector(T.A),FVector(T.B),FVector(T.C),P,N))continue;
    const double D=FVector::Dist(P,Hit.At);
    if(D<Best){Best=D;Found=T.Letter;}
   }
  }
  return Found;
 }
 void Mark(const FHit& Hit,const FDecal& Decal,float Angle,const FQuat& View){
  if(!Root.IsValid())return;
  const FVector N=Hit.Normal;
  FVector Right=View.RotateVector(FVector::RightVector);
  Right=(Right-N*FVector::DotProduct(Right,N)).GetSafeNormal();
  if(Right.IsNearlyZero())return;
  FVector Up=FVector::CrossProduct(Right,-N).GetSafeNormal();
  if(FVector::DotProduct(Up,View.RotateVector(FVector::UpVector))<0.)Up=-Up;
  // Turn the picture so that its gash lies along the blade.
  const float Turn=FMath::DegreesToRadians(Angle-Decal.Axis+Random.FRandRange(-8.f,8.f));
  const FVector U=Right*FMath::Cos(Turn)+Up*FMath::Sin(Turn);
  if(Marks.Num()<MaxMarks)Marks.AddDefaulted();
  const int32 Index=Next;Next=(Next+1)%MaxMarks;
  if(!Marks.IsValidIndex(Index))return;
  if(auto* Old=Marks[Index].Get())Old->DestroyComponent();
  auto* C=NewObject<UDecalComponent>(Root.Get());
  C->SetDecalMaterial(Decal.Material.Get());
  const float Half=Decal.Size*.5f*Random.FRandRange(.9f,1.1f);
  // Thin, so it does not wrap round edges or reach through a plank.
  C->DecalSize=FVector(5.f,Half,Half);
  C->FadeScreenSize=0.f;C->SortOrder=1;
  C->SetWorldLocationAndRotation(Hit.At,FRotationMatrix::MakeFromXZ(-N,U).ToQuat());
  C->RegisterComponent();
  if(Hit.On){C->AttachToComponent(Hit.On,FAttachmentTransformRules::KeepWorldTransform);Hit.On->SetReceivesDecals(true);}
  Marks[Index]=C;
 }
 static double CapsuleDistance(const FVector& A,const FVector& B,const FVector& Feet,FVector& OnRay){
  FVector OnBody;
  FMath::SegmentDistToSegmentSafe(A,B,Feet+FVector(0,0,30.),Feet+FVector(0,0,170.),OnRay,OnBody);
  return FVector::Dist(OnRay,OnBody);
 }
 void Strike(const FSwing& S,const FString& Label,const FTransform& Camera,const FAshenRig& Rig,FBlood& Blood,
             FEntities& Entities,const AActor* Hands){
  const FVector Eye=Camera.GetLocation();
  const FQuat View=Camera.GetRotation();
  const FVector Forward=View.GetForwardVector(),Right=View.GetRightVector(),Up=View.GetUpVector();
  const float Turn=FMath::DegreesToRadians(S.Angle);
  const FVector Along=Right*FMath::Cos(Turn)+Up*FMath::Sin(Turn);
  // Grass needs no hit: a swing through the air cuts it too.
  if(S.Sharp){PendingCutAt=Eye-FVector(0,0,140.f);PendingCutDir=Forward;CutPending=true;}
  const double Began=FPlatformTime::Seconds();
  FHit Hit;bool Found=false;FVector End=Eye+Forward*S.Range;
  // Middle of the view, then both ends of the cut (a boot also aims lower).
  const FVector Aims[3]={Forward,(Forward+(S.Kick?-Up*.45:Along*.25)).GetSafeNormal(),
                         (Forward+(S.Kick?-Up*.9:-Along*.25)).GetSafeNormal()};
  FCandidates Candidates;
  for(int32 I=0;I<3&&!Found;++I){
   End=Eye+Aims[I]*S.Range;
   Found=Trace(Eye,End,Hands,Hit,Candidates,FastTrace&&I>0);
  }
  if(!Found){UE_LOG(LogTemp,Display,TEXT("Mark swing=%s miss"),*Label);return;}
  for(const AshenAnim::FTrack& T:Rig.Table().Tracks){
   if(!T.Used||(T.R.Flags&(AshenAnim::kViewModel|AshenAnim::kBody|AshenAnim::kHidden)))continue;
   const FVector Feet=FVector(T.R.Pos[0]-1408.f,320.f-T.R.Pos[1],T.R.Pos[2]+416.f)*2.54;
   FVector OnRay;
   if(CapsuleDistance(Eye,End,Feet,OnRay)<45.&&FVector::Dist(Eye,OnRay)<Hit.Distance+10.){
    UE_LOG(LogTemp,Display,TEXT("Mark swing=%s on=npc %d"),*Label,T.R.Id);return;
   }
  }
  const uint8 Code=Letter(Hit,Eye);
  const EBloodSurface Surface=Code=='M'?EBloodSurface::Metal:Code=='W'?EBloodSurface::Wood:
                              Code=='D'?EBloodSurface::Dirt:EBloodSurface::Stone;
  Blood.Impact(Hit.At,Hit.Normal,Surface,S.Kick||Code=='D'||Code=='F',1.f);
  int32 Placed=0;
  if(S.Sharp){
   if(const TArray<FDecal>* List=Decals.Find(Code);List&&List->Num()){
    Mark(Hit,(*List)[Random.RandHelper(List->Num())],S.Angle,View);Placed=1;
   }
   if(Code=='W'||Code=='C')Entities.Flecks(Hit.At,Hit.Normal,Code=='C',Code=='W'?5:3);
  }
  UE_LOG(LogTemp,Display,TEXT("Mark swing=%s surface=%c mesh=%s dist=%.0f decal=%d ms=%.2f"),*Label,TCHAR(Code),*Hit.Mesh,Hit.Distance,Placed,1000.*(FPlatformTime::Seconds()-Began));
 }

 // Without the files of a map every surface there counts as stone.
 void ReadSurfaces(uint32 Map){
  FSurfaces& Out=Surfaces[Map];
  if(Out.Read)return;
  Out.Read=true;
  const FString Dir=Private/(FString(MapTag(Map))+TEXT("Impacts"));
  FString Json;TSharedPtr<FJsonObject> Data;const TSharedPtr<FJsonObject>* Rows=nullptr;
  if(!FFileHelper::LoadFileToString(Json,*(Dir/TEXT("impacts.json")))||
     !FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Json),Data)||!Data.IsValid())return;
  if(Data->TryGetObjectField(TEXT("meshes"),Rows))for(const auto& Pair:(*Rows)->Values){
   const FString Code=Pair.Value->AsString();
   if(!Code.IsEmpty())Out.Meshes.Add(FString(Pair.Key),uint8(Code[0]));
  }
  TArray<uint8> Bytes;
  if(!FFileHelper::LoadFileToArray(Bytes,*(Dir/TEXT("world.bin")))||Bytes.Num()<8||FMemory::Memcmp(Bytes.GetData(),"IMW1",4)!=0)return;
  uint32 Count=0;FMemory::Memcpy(&Count,Bytes.GetData()+4,4);
  if(Count>1000000u||int64(Bytes.Num())<8+int64(Count)*40)return;
  Out.World.SetNum(Count);
  for(uint32 I=0;I<Count;++I){
   const uint8* Row=Bytes.GetData()+8+I*40;
   float V[9];uint32 Code;FMemory::Memcpy(V,Row,36);FMemory::Memcpy(&Code,Row+36,4);
   FTriangle& T=Out.World[I];
   T.A=FVector3f(V[0],V[1],V[2]);T.B=FVector3f(V[3],V[4],V[5]);T.C=FVector3f(V[6],V[7],V[8]);
   T.Low=T.A.ComponentMin(T.B).ComponentMin(T.C)-FVector3f(1.f);T.High=T.A.ComponentMax(T.B).ComponentMax(T.C)+FVector3f(1.f);
   T.Letter=uint8(Code);
   if(FastTrace){
    if(I%BlockSize==0)Out.Blocks.Add(FBlock{T.Low,T.High});
    else{
     FBlock& Box=Out.Blocks.Last();
     Box.Low=Box.Low.ComponentMin(T.Low);Box.High=Box.High.ComponentMax(T.High);
    }
   }
  }
  if(Map)UE_LOG(LogTemp,Display,TEXT("Impacts map=%s meshes=%d triangles=%d"),MapTag(Map),Out.Meshes.Num(),Out.World.Num());
 }

public:
 // Last sharp strike for AshenGrass.h (sword cuts grass in its arc).
 FVector PendingCutAt=FVector::ZeroVector,PendingCutDir=FVector::ForwardVector;
 bool CutPending=false;
 bool ConsumeCut(FVector& At,FVector& Dir){if(!CutPending)return false;CutPending=false;At=PendingCutAt;Dir=PendingCutDir;return true;}
 bool IsLoaded() const{return Loaded;}
 void Load(UWorld* W,const FString& Base){
  if(Loaded||!W||FPlatformMisc::GetEnvironmentVariable(TEXT("RB_IMPACTS"))==TEXT("0"))return;
  const FString Dir=Base/TEXT("L00Impacts");
  FString Json;TSharedPtr<FJsonObject> Data;
  if(!FPaths::FileExists(Dir/TEXT("ready.json"))||!FFileHelper::LoadFileToString(Json,*(Dir/TEXT("impacts.json")))||
     !FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Json),Data)||!Data.IsValid())return;
  const TSharedPtr<FJsonObject>* Rows=nullptr;
  if(Data->TryGetObjectField(TEXT("swings"),Rows))for(const auto& Pair:(*Rows)->Values){
   const auto O=Pair.Value->AsObject();if(!O.IsValid())continue;
   FSwing S;
   S.Cycle=float(O->GetNumberField(TEXT("cycle")));S.Angle=float(O->GetNumberField(TEXT("angle")));
   S.Range=float(O->GetNumberField(TEXT("range")));
   O->TryGetBoolField(TEXT("kick"),S.Kick);O->TryGetBoolField(TEXT("sharp"),S.Sharp);
   Swings.Add(FString(Pair.Key),S);
  }
  if(Data->TryGetObjectField(TEXT("decals"),Rows))for(const auto& Pair:(*Rows)->Values){
   const FString Code(Pair.Key);
   for(const auto& Value:Pair.Value->AsArray()){
    const auto O=Value->AsObject();if(!O.IsValid()||Code.IsEmpty())continue;
    const FString Name=O->GetStringField(TEXT("texture"));
    auto* M=LoadObject<UMaterialInterface>(nullptr,*FString::Printf(TEXT("/Game/L00Impacts/M_%s.M_%s"),*Name,*Name),nullptr,LOAD_NoWarn);
    if(!M)continue;
    FDecal& D=Decals.FindOrAdd(uint8(Code[0])).AddDefaulted_GetRef();
    D.Material.Reset(M);D.Size=float(O->GetNumberField(TEXT("size")));D.Axis=float(O->GetNumberField(TEXT("axis")));
   }
  }
  FastTrace=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_IMPACT_TRACE"))!=TEXT("0");
  Private=Base;ReadSurfaces(0);
  auto* A=W->SpawnActor<AActor>();
  if(!A)return;
  auto* Scene=NewObject<USceneComponent>(A);A->SetRootComponent(Scene);Scene->RegisterComponent();
  Root=A;Level=W;
  Loaded=Swings.Num()>0;
  if(Loaded)BackdropBegan().AddLambda([this](ACameraActor*){Reset();});
  UE_LOG(LogTemp,Display,TEXT("Impacts swings=%d meshes=%d decals=%d triangles=%d"),Swings.Num(),Surfaces[0].Meshes.Num(),Decals.Num(),Surfaces[0].World.Num());
 }
 // The map was left; ReadSurfaces brings its triangles back.
 void Unload(uint32 Map){
  if(Map>=uint32(MapCount))return;
  Surfaces[Map]=FSurfaces();
  if(Current==Map){Reset();Current=MAX_uint32;}
 }
 void Reset(){
  Plays.Reset();
  for(auto& M:Marks)if(auto* C=M.Get())C->DestroyComponent();
  Marks.Reset();Next=0;
 }
 // Every live frame, after FBlood::Tick. Dt is zero while paused.
 void Tick(float Dt,uint32 Map,const FTransform& Camera,const FAshenRig& Rig,FBlood& Blood,FEntities& Entities,
           const AActor* Hands){
  if(!Loaded)return;
  if(!HasFightFx(Map)){if(Marks.Num())Reset();return;}
  if(Map!=Current){Reset();Current=Map;ReadSurfaces(Map);}
  // FBlood strips decals from moving props it did not stain itself.
  for(auto& M:Marks)if(auto* C=M.Get())
   if(auto* On=Cast<UPrimitiveComponent>(C->GetAttachParent())){
    if(On!=C->GetOwner()->GetRootComponent()){
     if(!On->bReceivesDecals)On->SetReceivesDecals(true);
     C->SetVisibility(!On->GetOwner()->IsHidden());
    }
   }
  if(Dt<=0.f)return;
  static const bool Separate=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_IMPACT_LAYERS"))!=TEXT("0");
  for(FPlay& P:Plays)P.Seen=false;
  for(const AshenAnim::FTrack& T:Rig.Table().Tracks){
   if(!T.Used||!(T.R.Flags&AshenAnim::kViewModel))continue;
   for(const auto& L:T.Layers){
    const FString Label=Rig.LabelOf(T.R.Model,L.Sequence);
    const FSwing* S=Swings.Find(Label);
    if(!S)continue;
    FPlay* Play=FindPlay(L,Separate);
    if(!Play){
     Play=&Plays.AddDefaulted_GetRef();Play->Id=L.Id;Play->Serial=L.Serial;Play->Sequence=L.Sequence;
     Play->Slot=AshenAnim::LayerSlot(L.Flags);
     // Joined long after the blow (a loaded save): nothing to strike.
     Play->Done=L.Cycle>S->Cycle+.3f;
    }else if(L.Cycle<Play->Cycle-.15f)Play->Done=false;
    Play->Cycle=L.Cycle;Play->Seen=true;
    if(!Play->Done&&L.Weight>.3f&&L.Cycle>=S->Cycle){
     Play->Done=true;
     Strike(*S,Label,Camera,Rig,Blood,Entities,Hands);
    }
   }
  }
  Plays.RemoveAll([](const FPlay& P){return !P.Seen;});
 }
};

} // namespace Ashen
