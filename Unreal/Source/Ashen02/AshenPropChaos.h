#pragma once
#include "AshenEntities.h"
#include "AshenPhysicsData.h"
#include "AshenWorldCollision.h"
#include "AshenPropMotion.h"
#include "Chaos/Convex.h"
#include "Chaos/ImplicitObjectUnion.h"
#include "Chaos/TriangleMeshImplicitObject.h"
#include "Physics/ImmediatePhysics/ImmediatePhysicsChaos/ImmediatePhysicsActorHandle_Chaos.h"
#include "Physics/ImmediatePhysics/ImmediatePhysicsChaos/ImmediatePhysicsSimulation_Chaos.h"

namespace Ashen {
// An isolated Immediate Chaos scene. Time advances ONLY with an RPS2 sample.
// No collision with the renderer, decorations or player queries. The same
// F10 file works with or without F11's independent movement index.
namespace PropIP=ImmediatePhysics_Chaos;
class FPropChaos {
 using FWorld=FWorldCollision;
 using FActor=PropIP::FActorHandle;
 using FShapePtr=Chaos::FImplicitObjectPtr;
 using FSample=AshenProp::Sample;
 using V=AshenProp::V;
 struct FShape {
  FName Model;
  const FPhysSolid* Solid=nullptr;
  FShapePtr Geometry;
  FBox Box=FBox(ForceInit);
 };
 struct FBody {
  FActor* Handle=nullptr;
  AshenProp::Key Key{};
  float Mass=0;
  bool Wet=false,Floats=false;
  FVector Size=FVector::ZeroVector,Area=FVector::ZeroVector;
  double Level=0;
 };
 struct FWall {
  FBox Box=FBox(ForceInit);
  const FWorld::FBrush* Brush=nullptr;
  const FWorld::FMesh* Mesh=nullptr;
  const FWorld::FEntity* Entity=nullptr;
  FShapePtr Geometry;
  FTransform At=FTransform::Identity;
 };
 TArray<FWall> Walls;
 TMap<FIntPoint,TArray<int32>> Grid;
 TArray<int32> Movers;
 TMap<uint32,FShape> Shapes;
 TMap<uint32,FBody> Bodies;
 TMap<int32,FActor*> Fixed;
 TMap<uint32,FEntities::FPropPose> Poses;
 FPhysData Physics;
 FWorld::FData World;
 TUniquePtr<PropIP::FSimulation> Scene;
 static FVector Vec(V P){return FVector(P.x,P.y,P.z);}
 static V Angles(FQuat Q){const FRotator R=Q.Rotator();return {float(-R.Pitch),float(-R.Yaw),float(R.Roll)};}
 static FVector Source(FVector P){return {P.X/2.54+1408.,320.-P.Y/2.54,P.Z/2.54-416.};}
 static V Pack(FVector P){return {float(P.X),float(P.Y),float(P.Z)};}
 static FVector Axial(FVector P){return {-P.X,P.Y,-P.Z};}
 static FShapePtr Hull(const TArray<FVector>& Verts){
  if(Verts.Num()<4)return {};
  TArray<Chaos::FConvex::FVec3Type> Points;
  Points.Reserve(Verts.Num());
  for(const auto& P:Verts)Points.Emplace(P);
  FShapePtr G=new Chaos::FConvex(Points,0.);
  if(!G->IsValidGeometry())return {};
  return G;
 }
 static FShapePtr Shape(const FPhysSolid& Solid){
  TArray<FShapePtr> Parts;
  for(const auto& H:Solid.Hulls){
   FShapePtr G=Hull(H);if(!G)return {};
   Parts.Add(G);
  }
  if(Parts.Num()<2)return Parts.IsEmpty()?FShapePtr():Parts[0];
  return FShapePtr(new Chaos::FImplicitObjectUnion(MoveTemp(Parts)));
 }
 static FShapePtr Geometry(const FWall& Wall){
  if(Wall.Mesh){
   const auto& M=*Wall.Mesh;
   Chaos::FTriangleMeshImplicitObject::ParticlesType Vertices;
   Vertices.AddParticles(M.Verts.Num());
   for(int32 I=0;I<M.Verts.Num();++I)Vertices.SetX(I,FVector3f(FWorld::Pos(M.Verts[I])-Wall.At.GetLocation()));
   TArray<Chaos::TVec3<int32>> Indices;
   for(int32 I=0;I+2<M.Tris.Num();I+=3)Indices.Emplace(M.Tris[I],M.Tris[I+2],M.Tris[I+1]);
   if(Indices.IsEmpty())return {};
   return FShapePtr(new Chaos::FTriangleMeshImplicitObject(MoveTemp(Vertices),MoveTemp(Indices),TArray<uint16>()));
  }
  TArray<FVector> P;
  for(const auto& X:Wall.Brush->Verts)P.Add(Wall.Entity?FWorld::Local(X):FWorld::Pos(X)-Wall.At.GetLocation());
  return Hull(P);
 }
 FActor* Add(PropIP::FActorSetup& Setup,FName Surface){
  using FMat=Chaos::FChaosPhysicsMaterial;
  Setup.Material=MakeUnique<FMat>();
  if(const auto* M=Physics.Material(Surface)){
   Setup.Material->StaticFriction=Setup.Material->Friction=M->Friction;
   Setup.Material->Restitution=M->Restitution;
   Setup.Material->FrictionCombineMode=Setup.Material->RestitutionCombineMode=FMat::ECombineMode::Multiply;
  }
  FActor* H=Scene->CreateActor(MoveTemp(Setup));
  if(H->CouldBeDynamic())Scene->SetEnabled(H,true);
  Scene->AddToCollidingPairs(H);
  return H;
 }
 static FIntPoint Cell(const FVector& P){return {FMath::FloorToInt(P.X/512.),FMath::FloorToInt(P.Y/512.)};}
 template<typename F> static void Cells(const FBox& Box,F Visit){
  const FIntPoint B=Cell(Box.Max);
  for(FIntPoint P=Cell(Box.Min);P.X<=B.X;++P.X)
   for(P.Y=Cell(Box.Min).Y;P.Y<=B.Y;++P.Y)Visit(P);
 }
 void Index(const FWorld::FBrush* B,const FWorld::FMesh* M,const FWorld::FEntity* E){
  const FBox& Bounds=B?B->Box:M->Box;
  if(!Bounds.IsValid)return;
  const int32 Id=Walls.Num();
  FWall& W=Walls.AddDefaulted_GetRef();W.Brush=B;W.Mesh=M;W.Entity=E;
  if(E){
   W.At=FTransform(FWorld::Rotation(E->Angles),FWorld::Pos(E->Origin));
   W.Box+=FWorld::Local(Bounds.Min);W.Box+=FWorld::Local(Bounds.Max);Movers.Add(Id);
  }else{
   W.At=FTransform(FWorld::Pos(Bounds.GetCenter()));
   W.Box+=FWorld::Pos(Bounds.Min);W.Box+=FWorld::Pos(Bounds.Max);
   Cells(W.Box,[&](FIntPoint P){Grid.FindOrAdd(P).Add(Id);});
  }
 }
 void Environment(const TArray<FBox>& Regions){
  TSet<int32> Needed;
  for(const auto& R:Regions)Cells(R,[&](FIntPoint P){
   if(auto* Entries=Grid.Find(P))for(int32 Id:*Entries)if(Walls[Id].Box.Intersect(R))Needed.Add(Id);
  });
  // EN01 maps a BSP entity number to its live pose. Do not retain the
  // level-start duplicate of a held, moved, broken or simulated object.
  for(int32 Id:Movers){
   FWall& W=Walls[Id];const auto& E=*W.Entity;
   const auto* Pose=Poses.Find(E.Number);
   if(Pose){
    if(!Pose->Visible||Bodies.Contains(Pose->Id&2047))continue;
    W.At=Pose->At;
   }else if(E.Class.StartsWith(TEXT("prop_physics"))||E.Flags&1)continue;
   else W.At=FTransform(FWorld::Rotation(E.Angles),FWorld::Pos(E.Origin));
   const FBox Bounds=W.Box.TransformBy(W.At);
   for(const auto& R:Regions)if(R.Intersect(Bounds)){Needed.Add(Id);break;}
  }
  for(auto It=Fixed.CreateIterator();It;++It)if(!Needed.Contains(It.Key())){
   Scene->DestroyActor(It.Value());It.RemoveCurrent();
  }
  for(int32 Id:Needed){
   FWall& W=Walls[Id];
   if(FActor** H=Fixed.Find(Id)){
    if(W.Entity&&!(*H)->GetWorldTransform().Equals(W.At))(*H)->InitWorldTransform(W.At);
    continue;
   }
   if(!W.Geometry)W.Geometry=Geometry(W);
   if(!W.Geometry)continue;
   int32 Mat=INDEX_NONE;
   if(W.Mesh)Mat=W.Mesh->Surface;
   else{
    double Top=-2.;
    for(const auto& F:W.Brush->Faces)if(F.N.Z>Top){Top=F.N.Z;Mat=F.Surface;}
   }
   PropIP::FActorSetup S;
   S.ActorType=PropIP::EActorType::StaticActor;S.Geometry=W.Geometry;S.Transform=W.At;
   Fixed.Add(Id,Add(S,World.Surfaces.IsValidIndex(Mat)?FName(*World.Surfaces[Mat]):NAME_None));
  }
 }
 bool Water(FVector At,double& Level)const{
  const FVector P=Source(At);
  auto Inside=[&](const FWorld::FBrush& B,FVector Origin){
   const FVector L=P-Origin;
   if(!B.Box.IsInsideOrOn(L))return false;
   double Z=B.Box.Max.Z;
   for(const auto& F:B.Faces){
    if((L|F.N)>F.D+.05)return false;
    if(F.N.Z>.001)Z=FMath::Min(Z,(F.D-L.X*F.N.X-L.Y*F.N.Y)/F.N.Z);
   }
   Level=FWorld::Pos({0,0,Z+Origin.Z}).Z;return true;
  };
  for(const auto& B:World.Water)if(Inside(B,FVector::ZeroVector))return true;
  for(const auto& E:World.Entities)if(E.Class==TEXT("func_water_analog")){
   const auto* Pose=Poses.Find(E.Number);
   if(Pose&&!Pose->Visible)continue;
   for(const auto& B:E.Brushes)if(Inside(B,Pose?Source(Pose->At.GetLocation()):E.Origin))return true;
  }
  return false;
 }
 void Step(){
  constexpr double Dt=.005;
  for(int32 K=0;K<3;++K){
   for(auto& Pair:Bodies){
    const FBody& B=Pair.Value;
    auto* H=B.Handle;
    const auto T=H->GetWorldTransform();
    FVector Speed=H->GetLinearVelocity();
    if(B.Wet){
     if(B.Floats){
      const FVector A=T.GetRotation().UnrotateVector(FVector::UpVector).GetAbs();
      const double Z=T.TransformPosition(H->GetLocalCoMLocation()).Z;
      Speed.Z+=((B.Level-.3*(A|B.Size)-Z)*18.-FPhysData::Gravity)*Dt;
     }
     Speed*=FMath::Exp(-(B.Floats?3.:2.)*Dt);
     H->SetAngularVelocity(H->GetAngularVelocity()*FMath::Exp(-2.5*Dt));
    }else{
     const FVector Local=T.InverseTransformVectorNoScale(Speed).GetAbs();
     Speed*=FMath::Max(0.,1.-Dt*.01*(Local|B.Area)/B.Mass);
    }
    H->SetLinearVelocity(Speed);
   }
   Scene->Simulate(Dt,Dt,1,FVector(0,0,FPhysData::Gravity));
  }
 }
 static AshenProp::Target State(FActor* H){
  const auto T=H->GetWorldTransform();
  const FVector V0=H->GetLinearVelocity()/2.54;
  const FVector Spin=Axial(T.InverseTransformVectorNoScale(H->GetAngularVelocity()))*(180./PI);
  return {Pack(Source(T.GetLocation())),Angles(T.GetRotation()),Pack({V0.X,-V0.Y,V0.Z}),Pack(Spin)};
 }
public:
 static FTransform Pose(const FSample& P){return FTransform(FWorld::Rotation(Vec(P.rot)),FWorld::Pos(Vec(P.pos)));}
 static uint32 Hash(const FString& Path){
  const FTCHARToUTF8 Text(*Path);
  uint32 H=2166136261u;
  for(int32 I=0;I<Text.Length();++I)H=(H^uint8(Text.Get()[I]))*16777619u;
  return H;
 }
 FName Model(uint32 Key)const{auto* S=Shapes.Find(Key);return S?S->Model:NAME_None;}
 void Reset(){
  Scene.Reset();Fixed.Reset();Bodies.Reset();Poses.Reset();
 }
 int32 Load(const FString& Base,uint32 Map){
  Reset();Grid.Reset();Walls.Reset();Movers.Reset();Shapes.Reset();World={};
  TArray<uint8> Bytes;
  if(!MapReady(Map)||!Physics.Load(Base,MapName(Map))||
     !FFileHelper::LoadFileToArray(Bytes,*(Base/TEXT("Collision")/MapName(Map)+TEXT(".bin")))||
     !FWorld::Read(Bytes,World))return 0;
  for(const auto& B:World.Solid)Index(&B,nullptr,nullptr);
  for(const auto& M:World.Meshes)Index(nullptr,&M,nullptr);
  for(const auto& E:World.Entities)if(E.Class!=TEXT("func_water_analog"))
   for(const auto& B:E.Brushes)Index(&B,nullptr,&E);
  TSet<uint32> Ambiguous;
  for(const auto& Pair:Physics.All()){
   const auto& M=Pair.Value;
   if(M.Ragdoll||M.Solids.Num()!=1||!M.Joints.IsEmpty())continue;
   const FPhysSolid& S=M.Solids[0];
   FBox Box(ForceInit);
   for(const auto& H:S.Hulls)for(const auto& P:H)Box+=P;
   if(!Box.IsValid||Box.GetSize().GetMin()<=0.||S.Mass<=0||S.Inertia.GetMin()<=0)continue;
   const uint32 Key=Hash(Pair.Key);
   if(Shapes.Contains(Key))Ambiguous.Add(Key);
   Shapes.Add(Key,FShape{FName(*Pair.Key),&S,{},Box});
  }
  for(uint32 Key:Ambiguous)Shapes.Remove(Key);
  return Shapes.Num();
 }
 // Each complete offer starts at the last accepted endpoint plus any new
 // native impulse. Returning two candidates does NOT advance the next offer.
 void Solve(FEntities& Entities,uint32 Map,const AshenProp::States& In,AshenProp::Commands& Out){
  Out.h=In.h;Out.h.tag=AshenProp::Command;Out.h.count=0;
  TArray<FBox> Regions;TSet<uint32> Alive;
  Entities.PropPoses(Map,Poses);
  for(uint32 I=0;I<In.h.count;++I){
   const FSample& P=In.data[I];const uint32 Id=P.key.id;
   FShape* S=Shapes.Find(P.key.model);
   if(!S||!AshenProp::valid(P)||!AshenProp::moving(P)||Alive.Contains(Id))continue;
   if(!S->Geometry)S->Geometry=Shape(*S->Solid);
   if(!S->Geometry)continue;
   if(!Scene){
    Scene=MakeUnique<PropIP::FSimulation>();
    Scene->SetSolverSettings(.005,2.,220.,-1,8,2,1,1);
   }
   const auto& Solid=*S->Solid;
   const auto At=Pose(P);
   const FBox Box=S->Box.TransformBy(At);
   double Level=0.;bool Floats=false;
   const bool Wet=Water(Box.GetCenter(),Level);
   if(Wet&&!Entities.PropWater(S->Model,Solid.Surface,Floats))continue;
   FBody& B=Bodies.FindOrAdd(Id);
   if(B.Handle&&(!AshenProp::same(B.Key,P.key)||B.Mass!=P.mass)){
    Scene->DestroyActor(B.Handle);B.Handle=nullptr;
   }
   if(!B.Handle){
    PropIP::FActorSetup A;
    A.ActorType=PropIP::EActorType::DynamicActor;A.Geometry=S->Geometry;A.Transform=At;
    A.Mass=P.mass;A.Inertia=Solid.Inertia*(P.mass/Solid.Mass);A.CoMTransform=FTransform(Solid.Com);
    A.LinearDamping=Solid.Damping;A.AngularDamping=Solid.RotDamping;A.bInertiaConditioningEnabled=false;
    B.Key=P.key;B.Mass=P.mass;B.Handle=Add(A,Solid.Surface);
    B.Handle->SetCCDEnabled(true);
    B.Size=S->Box.GetExtent();
    const FVector L=S->Box.GetSize()*.01;
    B.Area={Solid.Drag.X*L.Y*L.Z,Solid.Drag.Z*L.X*L.Z,Solid.Drag.Y*L.X*L.Y};
   }
   B.Wet=Wet;B.Level=Level;B.Floats=Floats;
   B.Handle->InitWorldTransform(At);
   const FVector Velocity=FWorld::Local(Vec(P.velocity));
   B.Handle->SetLinearVelocity(Velocity);
   B.Handle->SetAngularVelocity(At.TransformVectorNoScale(Axial(Vec(P.spin))*(PI/180.)));
   Alive.Add(Id);Out.data[Out.h.count++].key=P.key;
   Regions.Add(Box.ExpandBy(50.+Velocity.Size()*.035+Box.GetExtent().Size()));
  }
  for(auto It=Bodies.CreateIterator();It;++It)if(!Alive.Contains(It.Key())){
   Scene->DestroyActor(It.Value().Handle);It.RemoveCurrent();
  }
  if(!Out.h.count)return;
  Environment(Regions);
  for(int32 J=0;J<2;++J){
   Step();
   for(uint32 I=0;I<Out.h.count;++I){
    auto& R=Out.data[I];R.step[J]=State(Bodies.FindChecked(R.key.id).Handle);
   }
  }
 }
};
}
