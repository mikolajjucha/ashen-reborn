#pragma once

#include "CoreMinimal.h"
#include "Chaos/ContactModification.h"
#include "Chaos/SimCallbackObject.h"
#include "Components/SceneComponent.h"
#include "Engine/World.h"
#include "GameFramework/Actor.h"
#include "GameFramework/WorldSettings.h"
#include "HAL/PlatformMisc.h"
#include "Misc/FileHelper.h"
#include "Misc/Paths.h"
#include "Physics/PhysicsInterfaceCore.h"
#include "PBDRigidsSolver.h"
#include "PhysicalMaterials/PhysicalMaterial.h"
#include "Physics/Experimental/PhysScene_Chaos.h"
#include "PhysicsEngine/PhysicsConstraintComponent.h"
#include "PhysicsEngine/PhysicsSettings.h"
#include "ProceduralMeshComponent.h"
#include "Serialization/MemoryReader.h"
#include "UObject/StrongObjectPtr.h"

// Physics data of the original game (Tools/physics_export.py -> Private/Physics)
// and the Chaos bodies made from it. Units cm, kg, s; Y mirrored like the rest
// of the module. Nothing here runs unless a caller asks; RB_UE_PHYSICS=0 makes
// Load fail, so no caller can build anything.
namespace Ashen {

struct FPhysSolid {
 FName Bone,Surface;
 float Mass=1,Damping=0,RotDamping=0,Volume=0; // Volume in Source in^3
 FVector Inertia=FVector(1),Com=FVector::ZeroVector; // kg*cm^2, cm, body space
 FVector3f Drag=FVector3f::ZeroVector; // dragAxisAreas for later air drag
 FTransform Bind=FTransform::Identity; // bone in model space; identity for props
 TArray<TArray<FVector>> Hulls; // convex parts, body space
};
struct FPhysJoint {int32 Parent=0,Child=0;FVector Min=FVector::ZeroVector,Max=FVector::ZeroVector,Friction=FVector::ZeroVector;}; // degrees about bone X,Y,Z
struct FPhysBreak {FString Model;float Fade=0;bool Debris=false;};
struct FPhysModel {
 FString PropData;bool Concave=false,Ragdoll=false;float TotalMass=0;int32 Health=0;
 TArray<FPhysSolid> Solids;TArray<FPhysJoint> Joints;TArray<FPhysBreak> Breaks;
};
struct FPhysSpawn {AActor* Actor=nullptr;TArray<UProceduralMeshComponent*> Bodies;TArray<UPhysicsConstraintComponent*> Joints;};

// Pair restitution = min(1, a*b). Chaos multiplies (materials) but does not
// clamp, and two surfaces are over 1 (metal_bouncy 1000, quicksand 2).
class FPhysRestitutionClamp : public Chaos::TSimCallbackObject<Chaos::FSimCallbackNoInput,Chaos::FSimCallbackNoOutput,
  Chaos::ESimCallbackOptions::ContactModification> {
 virtual void OnContactModification_Internal(Chaos::FCollisionContactModifier& Modifier) override{
  for(Chaos::FContactPairModifier& Pair:Modifier)if(Pair.GetRestitution()>1)Pair.ModifyRestitution(1);
 }
};

class FPhysData {
public:
 static constexpr double Gravity=-1524.; // sv_gravity 600 u/s^2
 static constexpr float Step=0.015f;     // server tick
 static bool Enabled(){return FPlatformMisc::GetEnvironmentVariable(TEXT("RB_UE_PHYSICS"))!=TEXT("0");}

 // Reads Base/Physics/<Map>.bin (Map as in Bridge/maps.h), replacing the models
 // of the previous map. Materials are read once.
 bool Load(const FString& Base,const TCHAR* Map){
  Models.Reset();
  if(!Enabled())return false;
  const FString Dir=Base/TEXT("Physics");
  if(Surfaces.IsEmpty()&&!LoadMaterials(Dir/TEXT("materials.bin")))return false;
  TArray<uint8> Bytes;
  if(!FFileHelper::LoadFileToArray(Bytes,*(Dir/Map+TEXT(".bin"))))return false;
  FMemoryReader Ar(Bytes);
  if(Get<uint32>(Ar)!=0x31485041u||Get<uint32>(Ar)!=1u)return false; // APH1
  const uint32 Count=Get<uint32>(Ar);
  for(uint32 I=0;I<Count&&!Ar.IsError();++I){
   const FString Name=Str(Ar);
   FPhysModel M;
   M.PropData=Str(Ar);
   const uint8 Flags=Get<uint8>(Ar);M.Concave=(Flags&1)!=0;M.Ragdoll=(Flags&2)!=0;
   M.TotalMass=Get<float>(Ar);M.Health=Get<int32>(Ar);
   const uint16 Solids=Get<uint16>(Ar),Joints=Get<uint16>(Ar),Breaks=Get<uint16>(Ar);
   for(uint16 S=0;S<Solids&&!Ar.IsError();++S)Solid(Ar,M.Solids.AddDefaulted_GetRef());
   for(uint16 J=0;J<Joints;++J){
    FPhysJoint& Out=M.Joints.AddDefaulted_GetRef();
    Out.Parent=Get<int16>(Ar);Out.Child=Get<int16>(Ar);
    Out.Min=Vector(Ar);Out.Max=Vector(Ar);Out.Friction=Vector(Ar);
   }
   for(uint16 B=0;B<Breaks;++B){
    FPhysBreak& Out=M.Breaks.AddDefaulted_GetRef();
    Out.Model=Str(Ar);Out.Fade=Get<float>(Ar);Out.Debris=Get<uint8>(Ar)!=0;
   }
   Models.Add(Name,MoveTemp(M));
  }
  if(Ar.IsError()){Models.Reset();return false;}
  return true;
 }
 void Unload(){Models.Empty();}
 // "models/.../x.mdl" as in the entity lump (case does not matter), "*N" for a brush model.
 const FPhysModel* Find(const FString& Model) const{return Models.Find(Model.ToLower().Replace(TEXT("\\"),TEXT("/")));}
 const TMap<FString,FPhysModel>& All() const{return Models;}
 SIZE_T Bytes() const{
  SIZE_T N=Models.GetAllocatedSize();
  for(const auto& P:Models){
   const FPhysModel& M=P.Value;
   N+=P.Key.GetAllocatedSize()+M.PropData.GetAllocatedSize()+M.Solids.GetAllocatedSize()+M.Joints.GetAllocatedSize()+M.Breaks.GetAllocatedSize();
   for(const FPhysBreak& B:M.Breaks)N+=B.Model.GetAllocatedSize();
   for(const FPhysSolid& S:M.Solids){N+=S.Hulls.GetAllocatedSize();for(const auto& H:S.Hulls)N+=H.GetAllocatedSize();}
  }
  return N;
 }

 // Unknown names are "default", as in the engine of the original.
 UPhysicalMaterial* Material(FName Surface) const{
  const auto* Found=Surfaces.Find(Surface);
  if(!Found)Found=Surfaces.Find(FName(TEXT("default")));
  return Found?Found->Get():nullptr;
 }
 int32 SurfaceCount() const{return Surfaces.Num();}

 // Once per world that holds these bodies: the restitution limit, and with
 // bGravity the gravity of the whole world (so of anything else simulated there).
 static void Setup(UWorld* W,bool bGravity=true){
  if(!Enabled())return;
  if(FPhysScene* Scene=W->GetPhysicsScene())
   Scene->GetSolver()->CreateAndRegisterSimCallbackObject_External<FPhysRestitutionClamp>();
  if(!bGravity)return;
  AWorldSettings* S=W->GetWorldSettings();
  S->bGlobalGravitySet=true;S->GlobalGravityZ=float(Gravity);
 }
 // Fixed 0.015 s steps whatever the frame rate. Only for worlds created after
 // this call (the physics scene reads the settings when it is made). Slow motion
 // must change how many steps run, never the step itself.
 static void FixedStep(){
  UPhysicsSettings* S=UPhysicsSettings::Get();
  S->bTickPhysicsAsync=true;S->AsyncFixedTimeStepSize=Step;
 }

 // One convex element per part, mass, centre of mass and inertia from the file.
 // Collides like a physics body; the caller may move it to other channels.
 UProceduralMeshComponent* Body(AActor* Owner,const FPhysSolid& S,const FTransform& At,float MassScale=1,bool Simulate=true) const{
  auto* C=NewObject<UProceduralMeshComponent>(Owner);
  C->bUseComplexAsSimpleCollision=false;
  C->SetCollisionConvexMeshes(S.Hulls);
  C->SetCollisionProfileName(TEXT("PhysicsActor"));
  C->SetGenerateOverlapEvents(false);
  C->SetWorldTransform(At);
  FBodyInstance& B=C->BodyInstance;
  B.SetPhysMaterialOverride(Material(S.Surface));
  B.LinearDamping=S.Damping;B.AngularDamping=S.RotDamping;
  B.SetMassOverride(S.Mass*MassScale,true);
  if(!Owner->GetRootComponent())Owner->SetRootComponent(C);
  C->RegisterComponent();
  if(Simulate){
   C->SetSimulatePhysics(true);
   MassProperties(C,S,MassScale);
  }
  return C;
 }
 // Call again after anything that makes the engine recompute the mass (scale,
 // physical material, welding).
 static void MassProperties(UProceduralMeshComponent* C,const FPhysSolid& S,float MassScale=1){
  FPhysicsCommand::ExecuteWrite(C->BodyInstance.GetPhysicsActorHandle(),[&](const FPhysicsActorHandle& H){
   FPhysicsInterface::SetMass_AssumesLocked(H,S.Mass*MassScale);
   FPhysicsInterface::SetMassSpaceInertiaTensor_AssumesLocked(H,S.Inertia*MassScale);
   FPhysicsInterface::SetComLocalPose_AssumesLocked(H,FTransform(S.Com));
  });
 }

 // At = the entity: model space to world. Ragdolls get one body per bone and the
 // original joint limits, in the bind pose.
 FPhysSpawn Spawn(UWorld* W,const FPhysModel& M,const FTransform& At,float MassScale=1) const{
  return Spawn(W,M,[&](int32 I,FTransform& To){To=M.Solids[I].Bind*At;return true;},MassScale);
 }
 // Any pose: Place gives the world transform of a solid, or false to leave it
 // out. Bodies keep the order of the solids (null = left out), Joints that of
 // the model without those of missing bodies.
 FPhysSpawn Spawn(UWorld* W,const FPhysModel& M,TFunctionRef<bool(int32,FTransform&)> Place,float MassScale=1) const{
  FPhysSpawn Out;
  if(!Enabled()||M.Solids.IsEmpty())return Out;
  Out.Actor=W->SpawnActor<AActor>();
  if(!Out.Actor)return Out;
  for(int32 I=0;I<M.Solids.Num();++I){
   FTransform To;
   Out.Bodies.Add(Place(I,To)?Body(Out.Actor,M.Solids[I],To,MassScale):nullptr);
  }
  for(const FPhysJoint& J:M.Joints){
   if(!Out.Bodies.IsValidIndex(J.Parent)||!Out.Bodies.IsValidIndex(J.Child)||!Out.Bodies[J.Parent]||!Out.Bodies[J.Child])continue;
   Out.Joints.Add(Joint(Out.Actor,J,M.Solids[J.Parent],M.Solids[J.Child],Out.Bodies[J.Parent],Out.Bodies[J.Child],FTransform::Identity));
  }
  return Out;
 }

private:
 TMap<FString,FPhysModel> Models;
 TMap<FName,TStrongObjectPtr<UPhysicalMaterial>> Surfaces;

 template<class T> static T Get(FArchive& Ar){T V{};Ar.Serialize(&V,sizeof(T));return V;}
 static FString Str(FArchive& Ar){
  const uint16 N=Get<uint16>(Ar);
  TArray<ANSICHAR> Raw;Raw.SetNumUninitialized(N);
  if(N)Ar.Serialize(Raw.GetData(),N);
  return FString(FUTF8ToTCHAR(Raw.GetData(),N));
 }
 static FVector Vector(FArchive& Ar){const float X=Get<float>(Ar),Y=Get<float>(Ar),Z=Get<float>(Ar);return FVector(X,Y,Z);}
 static void Solid(FArchive& Ar,FPhysSolid& S){
  S.Bone=FName(*Str(Ar));S.Surface=FName(*Str(Ar));
  S.Mass=Get<float>(Ar);S.Inertia=Vector(Ar);S.Com=Vector(Ar);
  S.Damping=Get<float>(Ar);S.RotDamping=Get<float>(Ar);
  S.Drag=FVector3f(Vector(Ar));S.Volume=Get<float>(Ar);
  const float X=Get<float>(Ar),Y=Get<float>(Ar),Z=Get<float>(Ar),Wq=Get<float>(Ar);
  const FVector T=Vector(Ar);
  S.Bind=FTransform(FQuat(X,Y,Z,Wq).GetNormalized(),T);
  const uint16 Parts=Get<uint16>(Ar);
  for(uint16 P=0;P<Parts&&!Ar.IsError();++P){
   TArray<FVector>& Hull=S.Hulls.AddDefaulted_GetRef();
   const uint16 N=Get<uint16>(Ar);Hull.Reserve(N);
   for(uint16 I=0;I<N;++I)Hull.Add(Vector(Ar));
  }
 }
 bool LoadMaterials(const FString& Path){
  TArray<uint8> Bytes;
  if(!FFileHelper::LoadFileToArray(Bytes,*Path))return false;
  FMemoryReader Ar(Bytes);
  if(Get<uint32>(Ar)!=0x314D5041u||Get<uint32>(Ar)!=1u)return false; // APM1
  Get<float>(Ar);Get<float>(Ar); // gravity and step, the constants above
  const uint32 Count=Get<uint32>(Ar);
  for(uint32 I=0;I<Count&&!Ar.IsError();++I){
   const FName Name(*Str(Ar));
   const float Friction=Get<float>(Ar),Elasticity=Get<float>(Ar),Density=Get<float>(Ar);
   Get<float>(Ar);Get<float>(Ar);Get<float>(Ar); // dampening, thickness, jumpfactor
   auto* M=NewObject<UPhysicalMaterial>(GetTransientPackage());
   M->Friction=Friction;M->StaticFriction=0;M->Density=Density/1000.f;
   M->bOverrideFrictionCombineMode=true;M->FrictionCombineMode=EFrictionCombineMode::Multiply;
   M->Restitution=Elasticity; // raw; FPhysRestitutionClamp limits the pair
   M->bOverrideRestitutionCombineMode=true;M->RestitutionCombineMode=EFrictionCombineMode::Multiply;
   Surfaces.Add(Name,TStrongObjectPtr<UPhysicalMaterial>(M));
  }
  return !Ar.IsError()&&Surfaces.Num()>0;
 }
 // The joint space of the original is the child bone. Its limits are not
 // symmetric, Chaos limits are: the parent frame is turned to the middle.
 static UPhysicsConstraintComponent* Joint(AActor* Owner,const FPhysJoint& J,const FPhysSolid& Parent,const FPhysSolid& Child,
   UPrimitiveComponent* ParentBody,UPrimitiveComponent* ChildBody,const FTransform& At){
  const FVector Mid=(J.Min+J.Max)*0.5,Half=(J.Max-J.Min)*0.5;
  const FQuat Turn=FQuat(FVector::XAxisVector,FMath::DegreesToRadians(Mid.X))*
    FQuat(FVector::YAxisVector,FMath::DegreesToRadians(Mid.Y))*FQuat(FVector::ZAxisVector,FMath::DegreesToRadians(Mid.Z));
  const FTransform ChildAt=Child.Bind*At,ParentAt=Parent.Bind*At;
  auto* C=NewObject<UPhysicsConstraintComponent>(Owner);
  C->SetWorldTransform(FTransform(ChildAt.GetRotation(),ChildAt.GetLocation()));
  auto Motion=[](double H){return H<0.5?ACM_Locked:H>179.?ACM_Free:ACM_Limited;};
  FConstraintInstance& I=C->ConstraintInstance;
  I.SetLinearXMotion(LCM_Locked);I.SetLinearYMotion(LCM_Locked);I.SetLinearZMotion(LCM_Locked);
  I.SetAngularTwistLimit(Motion(Half.X),float(Half.X));
  I.SetAngularSwing2Limit(Motion(Half.Y),float(Half.Y));
  I.SetAngularSwing1Limit(Motion(Half.Z),float(Half.Z));
  I.ProfileInstance.TwistLimit.bSoftConstraint=false;
  I.ProfileInstance.ConeLimit.bSoftConstraint=false;
  I.SetDisableCollision(true);
  C->RegisterComponent();
  C->SetConstrainedComponents(ChildBody,NAME_None,ParentBody,NAME_None);
  I.SetRefFrame(EConstraintFrame::Frame1,FTransform::Identity);
  I.SetRefFrame(EConstraintFrame::Frame2,FTransform(ParentAt.GetRotation().Inverse()*ChildAt.GetRotation()*Turn,
    ParentAt.InverseTransformPosition(ChildAt.GetLocation())));
  return C;
 }
};

}
