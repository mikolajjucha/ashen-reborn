#pragma once

#include "CoreMinimal.h"
#include "AshenDarkVision.h"
#include "Common/UdpSocketBuilder.h"
#include "Components/DecalComponent.h"
#include "Components/InstancedStaticMeshComponent.h"
#include "Components/PointLightComponent.h"
#include "Components/StaticMeshComponent.h"
#include "Engine/PostProcessVolume.h"
#include "Engine/StaticMesh.h"
#include "Engine/World.h"
#include "GameFramework/Actor.h"
#include "HAL/PlatformMisc.h"
#include "Materials/MaterialInstanceDynamic.h"
#include "Misc/FileHelper.h"
#include "Serialization/JsonSerializer.h"
#include "SocketSubsystem.h"
#include "Sockets.h"

namespace Ashen {

// Visible spells, driven by SF01 (Bridge/bridge.cpp, UDP 28026) and drawn with
// the game's own particle textures (Tools/spell_fx.py). Source decides what
// exists; this class only draws it: a glow in the hand, a missile with a light
// and a trail, and an explosion where the missile entity ends. All sprites are
// rebuilt each frame into two instanced batches with fixed capacity. Without a
// packet for a moment (pause, menu) the whole picture stands still. RB_SPELLS=0
// switches everything off.
class FSpells {
 // UE 5.9 tracks instance transform/custom-data changes itself. Visibility,
 // materials and pool setup keep their normal full render-state updates.
 bool InstanceUpdates=false;
 enum EKind:uint32{Dark=1,Poison,Freeze,Charm,Flame=6,Trap,Ball,Inferno,Stone=11,Ward,Spider,Shrink,Tele=16,Heal,Bolt,Weak,
                   Missile=32,Dot=64,IcePatch=96};
 enum EState:uint32{Cast=1,Hit=2,HasPos=4,HasDir=8,HasAux=16,Body=32};
 enum ESprite:int32{SBullet,SFront,SBack,STrail,SMuzzle,SBall,SCloud,SCloudRed,SEmbers,SSpark,SHalo,STrapHalo,STrapFlame,
                    SVapor,SIceFlash,SIceStar,SRay,SFlake,SBolt,SBlue,SRing,SWeb,SHeal,SHealBig,SPoison,Sprites,SSmoke=Sprites};
 static constexpr int32 MaxItems=24,MaxParticles=420,MaxLights=6,MaxFlashes=4,MaxMarks=8,MaxShots=8,MaxHeld=8;

 struct FItem{int32 Id=0,Serial=0;uint32 Kind=0,State=0;FVector Pos,Dir,Aux;}; // UE space
 struct FHeld{FItem I;bool Used=false,Seen=false,Mine=false;float Age=0.f,CastAge=9.f,AuxAge=9.f,Out=0.f,Emit=0.f;};
 struct FShot{FItem I;bool Used=false,Seen=false;float Age=0.f,Since=0.f;FVector Trail,Shift;float Emit=0.f;};
 struct FParticle{
  FVector Pos,Vel;FLinearColor Tint=FLinearColor::White;
  float Age=0.f,Life=0.f,Size0=1.f,Size1=1.f,Bright=1.f,FadeFrom=.3f,Gravity=0.f,Drag=0.f,Roll=0.f,Spin=0.f,Aspect=1.f;
  int32 Sprite=0;bool Streak=false;
 };
 struct FBatch{
  TWeakObjectPtr<UInstancedStaticMeshComponent> Comp;
  TArray<FTransform> At;TArray<float> Data;
  int32 Count=0,Shown=0;
 };
 struct FFlash{FVector Pos;FLinearColor Tint;float Candela=0.f,Radius=0.f,Age=0.f,Life=0.f;};
 struct FMark{TWeakObjectPtr<UDecalComponent> Comp;TStrongObjectPtr<UMaterialInstanceDynamic> Burnt,Ice;float Age=0.f;bool Used=false,Cold=false;};

 FSocket* Socket=nullptr;
 TArray<FVector4f> Cells[Sprites];
 FBatch Add,Smoke;
 FParticle Particles[MaxParticles];
 int32 NextParticle=0,Alive=0;
 TWeakObjectPtr<UPointLightComponent> Lights[MaxLights];
 int32 LightCount=0;
 FFlash Flashes[MaxFlashes];
 FMark Marks[MaxMarks];
 int32 NextFlash=0,NextMark=0;
 FHeld Held[MaxHeld];
 FShot Shots[MaxShots];
 TArray<FItem> Dots,Patches,RecvItems;
 TWeakObjectPtr<UStaticMeshComponent> Shield;
 TStrongObjectPtr<UMaterialInstanceDynamic> ShieldSkin;
 TWeakObjectPtr<APostProcessVolume> Vision; // only without DarkVision
 FDarkVision DarkVision;
 float Time=0.f,VisionWeight=0.f,ShieldFade=0.f,ShieldRadius=300.f;
 double PacketAt=-10.,CostSum=0.,CostMax=0.;
 int32 CostFrames=0,CostQuads=0;
 uint32 Generation=0;
 bool Loaded=false,Quiet=true;
 FTransform Eye;
 FRandomStream Rand{40961};

 float R(float A,float B){return Rand.FRandRange(A,B);}
 FVector Around(){return Rand.VRand();}
 FVector Cone(const FVector& Axis,float Degrees){return Rand.VRandCone(Axis,FMath::DegreesToRadians(Degrees));}
 static float Ease(float T){T=FMath::Clamp(T,0.f,1.f);return T*T*(3.f-2.f*T);}
 static FVector Game(const FVector& S){return FVector(S.X-1408.,320.-S.Y,S.Z+416.)*2.54;}
 static FVector Turn(const FVector& S){return FVector(S.X,-S.Y,S.Z);}
 static FTransform Gone(){return FTransform(FQuat::Identity,FVector::ZeroVector,FVector::ZeroVector);}

 // ---- drawing -----------------------------------------------------------
 // Engine plane: 100 cm, normal +Z, u along X, v along Y.
 void Put(int32 Sprite,int32 Frame,const FTransform& At,float Strength,const FLinearColor& Tint){
  FBatch& B=Sprite==SSmoke?Smoke:Add;
  if(B.Count>=B.At.Num()||Strength<=.002f)return;
  FVector4f Cell(0.f,0.f,1.f,1.f);
  if(Sprite!=SSmoke){
   if(Cells[Sprite].IsEmpty())return;
   Cell=Cells[Sprite][FMath::Abs(Frame)%Cells[Sprite].Num()];
  }
  B.At[B.Count]=At;
  float* D=&B.Data[B.Count*8];
  D[0]=Strength;D[1]=Cell.X;D[2]=Cell.Y;D[3]=Cell.Z;D[4]=Cell.W;D[5]=Tint.R;D[6]=Tint.G;D[7]=Tint.B;
  B.Count++;
 }
 int32 Film(int32 Sprite,float Fps,float Offset=0.f) const{
  return Sprite<Sprites&&Cells[Sprite].Num()>1?int32((Time+Offset)*Fps)%Cells[Sprite].Num():0;
 }
 // Faces the eye.
 void Sprite(int32 Key,int32 Frame,const FVector& At,float Width,float Height,float Roll,float Strength,const FLinearColor& Tint){
  const FVector To=(Eye.GetLocation()-At).GetSafeNormal();
  FVector Side=FVector::CrossProduct(To,FVector::UpVector).GetSafeNormal();
  if(Side.IsNearlyZero())Side=FVector::RightVector;
  FQuat Q=FRotationMatrix::MakeFromXZ(Side,To).ToQuat();
  if(Roll!=0.f)Q=FQuat(To,FMath::DegreesToRadians(Roll))*Q;
  Put(Key,Frame,FTransform(Q,At,FVector(Width/100.f,Height/100.f,1.f)),Strength,Tint);
 }
 void Sprite(int32 Key,int32 Frame,const FVector& At,float Size,float Roll,float Strength,const FLinearColor& Tint=FLinearColor::White){
  Sprite(Key,Frame,At,Size,Size,Roll,Strength,Tint);
 }
 // Runs from A to B and turns around that axis towards the eye.
 void Beam(int32 Key,int32 Frame,const FVector& A,const FVector& B,float Width,bool AlongU,float Strength,const FLinearColor& Tint=FLinearColor::White){
  const FVector Axis=B-A,Dir=Axis.GetSafeNormal(),Center=A+Axis*.5;
  const FVector Side=FVector::CrossProduct(Dir,Eye.GetLocation()-Center).GetSafeNormal();
  const float Length=float(Axis.Size());
  if(Side.IsNearlyZero()||Length<.5f)return;
  const FVector Normal=FVector::CrossProduct(Side,Dir);
  const FMatrix M=AlongU?FMatrix(Dir,-Side,Normal,FVector::ZeroVector):FMatrix(Side,Dir,Normal,FVector::ZeroVector);
  Put(Key,Frame,FTransform(M.ToQuat(),Center,AlongU?FVector(Length/100.f,Width/100.f,1.f):FVector(Width/100.f,Length/100.f,1.f)),Strength,Tint);
 }
 // Lies on a surface.
 void Flat(int32 Key,int32 Frame,const FVector& At,const FVector& Normal,float Size,float Roll,float Strength,const FLinearColor& Tint=FLinearColor::White){
  const FQuat Q=FQuat(Normal,FMath::DegreesToRadians(Roll))*FQuat::FindBetweenNormals(FVector::UpVector,Normal);
  Put(Key,Frame,FTransform(Q,At+Normal*1.5,FVector(Size/100.f,Size/100.f,1.f)),Strength,Tint);
 }
 void Light(const FVector& At,const FLinearColor& Tint,float Candela,float Radius){
  if(LightCount>=MaxLights||Candela<.01f)return;
  auto* C=Lights[LightCount].Get();
  if(!C)return;
  LightCount++;
  C->SetWorldLocation(At);C->SetLightColor(Tint);C->SetIntensity(Candela);C->SetAttenuationRadius(Radius);
  if(!C->IsVisible())C->SetVisibility(true);
 }
 FParticle& Emit(int32 Key,const FVector& Pos,const FVector& Vel,float Size0,float Size1,float Life,float Bright,const FLinearColor& Tint=FLinearColor::White){
  FParticle& P=Particles[NextParticle];NextParticle=(NextParticle+1)%MaxParticles;
  P=FParticle();
  P.Sprite=Key;P.Pos=Pos;P.Vel=Vel;P.Size0=Size0;P.Size1=Size1;P.Life=Life;P.Bright=Bright;P.Tint=Tint;P.Roll=R(0.f,360.f);
  return P;
 }
 // Off a surface, mostly sideways: a plain cone towards the eye looks like a dot.
 FVector Splash(const FVector& N){
  const FVector A=Around(),Side=(A-N*FVector::DotProduct(A,N)).GetSafeNormal();
  return Side*R(.45f,1.f)+N*R(.1f,.6f)+FVector(0,0,.18);
 }
 void Sparks(int32 Count,const FVector& At,const FVector& Axis,float Speed,const FLinearColor& Tint){
  for(int32 I=0;I<Count;++I){
   FParticle& P=Emit(SSpark,At,Splash(Axis)*Speed*R(.3f,1.f),R(24.f,44.f),9.f,R(.4f,1.f),9.f,Tint);
   P.Streak=true;P.Aspect=.13f;P.Gravity=620.f;P.Drag=.9f;P.FadeFrom=.5f;
  }
 }
 void Puff(const FVector& At,const FVector& Vel,float Size0,float Size1,float Life,float Alpha,const FLinearColor& Tint){
  FParticle& P=Emit(SSmoke,At,Vel,Size0,Size1,Life,Alpha,Tint);
  P.Drag=1.5f;P.Gravity=-22.f;P.Spin=R(-22.f,22.f);P.FadeFrom=.25f;
 }
 void Flash(const FVector& At,const FLinearColor& Tint,float Candela,float Radius,float Life){
  Flashes[NextFlash]={At,Tint,Candela,Radius,0.f,Life};NextFlash=(NextFlash+1)%MaxFlashes;
 }
 // The level has no query collision, so the mark is a decal box pushed
 // through the surface: it lands on the wall without knowing where it is.
 void Mark(const FVector& At,const FVector& Into,float Size,bool Cold){
  FMark& M=Marks[NextMark];NextMark=(NextMark+1)%MaxMarks;
  auto* C=M.Comp.Get();
  UMaterialInstanceDynamic* Skin=Cold?M.Ice.Get():M.Burnt.Get();
  if(!C||!Skin)return;
  M.Used=true;M.Cold=Cold;M.Age=0.f;
  C->SetDecalMaterial(Skin);
  C->DecalSize=FVector(38.f,Size*.5f,Size*.5f);
  C->SetWorldTransform(FTransform(FQuat(Into,R(0.f,2.f*PI))*Into.ToOrientationQuat(),At));
  C->SetVisibility(true);C->MarkRenderStateDirty();
 }

 // ---- spell looks -------------------------------------------------------
 static FLinearColor Glow(uint32 Kind){
  switch(Kind){
   case Dark:return FLinearColor(.25f,.55f,1.f);
   case Poison:return FLinearColor(.3f,1.f,.22f);
   case Freeze:return FLinearColor(.35f,.75f,1.f);
   case Charm:return FLinearColor(1.f,.4f,.7f);
   case Flame:case Trap:case Ball:case Inferno:return FLinearColor(1.f,.42f,.1f);
   case Stone:return FLinearColor(.8f,.6f,.36f);
   case Ward:return FLinearColor(1.f,.78f,.36f);
   case Spider:return FLinearColor(.5f,1.f,.3f);
   case Heal:return FLinearColor(.75f,.9f,1.f);
   case Bolt:return FLinearColor(.45f,.65f,1.f);
   case Weak:return FLinearColor(.65f,.35f,1.f);
   default:return FLinearColor(.45f,.5f,1.f);
  }
 }
 // RightHand_Spell in camera space (forward, right, up; Source units) in the
 // ready and cast clips of first_basic for each spell.
 FVector HandAt(const FHeld& H) const{
  FVector Ready(20.3,6.7,4.6),Out(24.,4.,4.);
  switch(H.I.Kind){
   case Poison:Ready=FVector(20.,7.9,4.6);Out=FVector(22.4,12.,8.);break;
   case Freeze:Ready=FVector(11.,0.,4.);Out=FVector(26.3,1.,1.6);break;
   case Flame:Ready=FVector(19.6,7.1,-.4);Out=FVector(27.2,2.7,3.6);break;
   case Trap:Ready=FVector(23.3,4.,-5.1);Out=FVector(20.,5.,-9.);break;
   case Ball:Ready=FVector(16.6,5.8,2.8);Out=FVector(23.,4.,.3);break;
   case Inferno:Ready=FVector(16.7,2.8,5.3);Out=FVector(24.2,3.4,4.1);break;
   case Shrink:Ready=FVector(11.5,0.,1.4);Out=FVector(19.,-1.,6.);break;
   case Tele:Ready=FVector(19.4,7.8,-3.);Out=FVector(23.5,.5,1.2);break;
   case Bolt:Ready=FVector(18.9,6.2,.5);Out=FVector(20.,7.,4.);break;
   case Weak:Ready=FVector(17.8,8.8,-2.4);Out=FVector(25.,-1.6,4.);break;
   default:break;
  }
  const float Push=Ease(H.CastAge<.1f?H.CastAge/.1f:1.f-(H.CastAge-.45f)/.3f);
  FVector P=FMath::Lerp(Ready,Out,double(Push));
  P=FMath::Lerp(FVector(6.,10.,-22.),P,double(Ease(H.Age/.5f)*(1.f-Ease(H.Out/.3f))));
  return Eye.TransformPosition(P*2.54);
 }
 void Hand(FHeld& H,float Dt){
  const uint32 K=H.I.Kind;
  float In=Ease((H.Age-.15f)/.4f)*(1.f-Ease(H.Out/.22f));
  // The palm is empty just after the throw.
  if(K==Flame||K==Ball||K==Freeze)In*=FMath::Max(1.f-Ease(H.CastAge/.06f),Ease((H.CastAge-.45f)/.5f));
  const FVector P=HandAt(H),Up=Eye.GetUnitAxis(EAxis::Z);
  const FLinearColor C=Glow(K);
  const float Beat=1.f+.12f*FMath::Sin(Time*13.f)+.08f*FMath::Sin(Time*29.f+1.f);
  Sprite(SHalo,0,P,36.f,0.f,.16f*In*Beat,C);
  switch(K){
   case Flame:case Trap:case Ball:case Inferno:{
    const float S=K==Ball?1.35f:1.f;
    if(K==Ball)Sprite(SBall,Film(SBall,24.f),P+Up*2.f,17.f*S,Time*40.f,1.3f*In);
    else Sprite(STrail,0,P,12.f,Time*70.f,1.8f*In*Beat);
    Sprite(SFront,Film(SFront,24.f),P+Up*5.f,25.f*S,28.f*S,0.f,2.6f*In,FLinearColor::White);
    Sprite(SBack,Film(SBack,22.f,.3f),P+Up*6.f,13.f*S,25.f*S,0.f,2.f*In,FLinearColor::White);
    H.Emit+=Dt*9.f*In;
    for(;H.Emit>1.f;H.Emit-=1.f){
     FParticle& E=Emit(SHalo,P+Around()*4.f,Up*R(18.f,42.f)+Around()*10.f,1.1f,.4f,R(.4f,.8f),3.f,FLinearColor(1.f,.35f,.06f));
     E.Drag=.5f;
    }
    break;
   }
   case Freeze:
    Sprite(SVapor,0,P,24.f,Time*22.f,.55f*In);Sprite(SVapor,0,P,17.f,-Time*35.f,.5f*In);
    H.Emit+=Dt*7.f*In;
    for(;H.Emit>1.f;H.Emit-=1.f)Emit(SFlake,P+Around()*5.f,Around()*9.f-Up*12.f,3.f,2.f,.8f,1.6f);
    break;
   case Bolt:
    Sprite(SBlue,Film(SBlue,20.f),P,13.f,0.f,.8f*In);Sprite(SRing,Film(SRing,18.f),P,19.f,R(0.f,360.f),.9f*In);
    break;
   case Heal:
    Sprite(SHealBig,0,P,22.f,Time*45.f,1.2f*In);Sprite(SHeal,0,P,15.f,-Time*70.f,1.f*In);
    break;
   case Poison:
    Sprite(SPoison,Film(SPoison,14.f),P,22.f,Time*20.f,1.f*In);
    break;
   default:
    Sprite(SWeb,Film(SWeb,16.f),P,24.f,Time*18.f,2.2f*In,FMath::Lerp(FLinearColor::White,C,.7f)*1.3f);
  }
  // In front of the palm, so the glove is lit but not burnt out.
  Light(P+Eye.GetUnitAxis(EAxis::X)*28.f+Up*12.f,C,1.6f*In*Beat*(K==Dark?.4f:K==Ball?.6f:1.f),420.f);
 }

 void Fly(FShot& S,float Dt){
  const uint32 K=S.I.Kind-Missile;
  const FVector Dir=S.I.Dir.GetSafeNormal();
  const float Speed=float(S.I.Dir.Size());
  const FVector P=S.I.Pos+S.I.Dir*FMath::Min(S.Since,.05f)+S.Shift*(1.f-Ease(S.Age/.14f));
  if(K==Trap&&Speed<40.f){Rune(P,S.I.State&HasDir?-Dir:FVector::UpVector,S.Age);return;}
  const float Beat=1.f+.15f*FMath::Sin(Time*41.f)+.1f*FMath::Sin(Time*23.f);
  const float Big=K==Ball?1.9f:1.f;
  const float Step=float(FVector::Dist(S.Trail,P));
  if(K==Freeze){
   Sprite(SVapor,0,P,30.f,Time*160.f,1.2f);Sprite(SIceStar,0,P,24.f,-Time*90.f,1.f);
   Sprite(SBlue,Film(SBlue,20.f),P,16.f,0.f,1.4f);
   Beam(SRay,0,P-Dir*110.f,P,16.f,true,1.f);
   Light(P,Glow(K),16.f*Beat,650.f);
  }else{
   Sprite(SHalo,0,P,64.f*Big,0.f,.24f*Beat,FLinearColor(1.f,.36f,.08f));
   if(K==Ball)Sprite(SBall,Film(SBall,30.f),P,40.f,Time*120.f,2.2f);
   else{
    Sprite(SMuzzle,0,P,36.f*Beat,Time*400.f,2.4f);
    Beam(SBullet,Film(SBullet,30.f),P+Dir*12.f,P-Dir*44.f,27.f,true,4.f);
   }
   Beam(SBack,Film(SBack,30.f),P+Dir*6.f,P-Dir*95.f*Big,26.f*Big,false,2.4f);
   Light(P-Dir*12.f,Glow(K),(K==Ball?46.f:26.f)*Beat,K==Ball?1100.f:850.f);
  }
  // Evenly spaced along the path, so the tail does not depend on the frame rate.
  const float Gap=K==Ball?16.f:11.f;
  int32 Budget=14;
  for(float At=Gap;At<=Step&&Budget-->0;At+=Gap){
   const FVector T=FMath::Lerp(S.Trail,P,double(At/Step));
   if(K==Freeze){
    FParticle& F=Emit(SFlake,T+Around()*4.f,Around()*24.f,5.f,2.f,R(.3f,.7f),1.8f);F.Gravity=70.f;F.Spin=R(-120.f,120.f);
    Emit(SVapor,T,Around()*9.f,13.f,24.f,.35f,.28f);
   }else{
    FParticle& F=Emit(STrail,T+Around()*2.5f*Big,Around()*13.f,22.f*Big,7.f*Big,R(.24f,.42f),1.2f);F.FadeFrom=0.f;F.Spin=R(-160.f,160.f);
    if(Rand.FRand()<.3f){
     FParticle& E=Emit(SHalo,T,Around()*36.f+Dir*Speed*.06f,1.7f,.5f,R(.4f,.9f),3.5f,FLinearColor(1.f,.35f,.06f));E.Gravity=130.f;E.Drag=1.f;
    }
    if(Rand.FRand()<.14f)Puff(T,Around()*7.f+FVector(0,0,14),10.f*Big,34.f*Big,R(.7f,1.2f),.13f,FLinearColor(.16f,.14f,.13f));
   }
  }
  if(Step>=Gap)S.Trail=P;
 }

 void Rune(const FVector& P,const FVector& N,float Age){
  const float In=Ease(Age/.35f),Beat=.8f+.2f*FMath::Sin(Time*3.4f);
  Flat(STrapHalo,0,P,N,95.f*In,Time*14.f,.35f*In*Beat);
  Flat(SMuzzle,0,P+N*.6,N,62.f*In,-Time*22.f,.5f*In*Beat);
  const FVector Up=FMath::Lerp(N,FVector::UpVector,.5).GetSafeNormal();
  Sprite(STrapFlame,Film(STrapFlame,18.f),P+Up*15.f,38.f*In,0.f,.75f*In*Beat);
  Light(P+N*22.f,Glow(Trap),7.f*In*Beat,420.f);
 }

 void Explode(const FShot& S){
  const uint32 K=S.I.Kind-Missile;
  const float Speed=float(S.I.Dir.Size());
  const FVector Dir=Speed>1.f?S.I.Dir/Speed:FVector::DownVector;
  FVector P=S.I.Pos+(Speed>40.f?S.I.Dir*.008:FVector::ZeroVector),N=Speed>40.f?-Dir:FVector::UpVector;
  // The aim dot carries the exact wall point and its normal.
  for(const FItem& D:Dots)
   if(D.Kind==Dot+K&&(D.State&HasDir)&&FVector::Dist(D.Pos,P)<130.&&FVector::DotProduct(D.Dir,Dir)<-.05){
    P=D.Pos;N=D.Dir;break;
   }
  const FVector At=P+N*16.;
  const float Big=K==Ball?1.7f:K==Trap?1.5f:1.f;
  if(K==Freeze){
   Emit(SIceFlash,At+N*8.,FVector::ZeroVector,90.f,230.f,.32f,2.8f);
   Emit(SIceStar,At+N*6.,FVector::ZeroVector,80.f,170.f,.55f,1.8f);
   for(int32 I=0;I<4;++I)Emit(SVapor,At+Around()*14.f,Around()*30.f+N*30.f,40.f,110.f,R(.5f,.9f),.5f).Spin=R(-40.f,40.f);
   for(int32 I=0;I<24;++I){FParticle& F=Emit(SFlake,At,Splash(N)*R(90.f,380.f),R(8.f,16.f),4.f,R(.5f,1.2f),2.2f);F.Gravity=380.f;F.Drag=1.2f;F.Spin=R(-200.f,200.f);}
   for(int32 I=0;I<4;++I)Puff(At,Cone(N,70.f)*R(30.f,90.f),24.f,95.f,R(1.f,1.7f),.24f,FLinearColor(.62f,.76f,.86f));
   Flash(At+N*80.,Glow(K),60.f,900.f,.45f);
   if(!(S.I.State&Body))Mark(P,-N,R(95.f,120.f),true);
   return;
  }
  // Dark smoke first: it lies behind the fire and makes it read on a bright wall.
  for(int32 I=0;I<9;++I){
   Puff(At+Around()*20.f*Big,Splash(N)*R(30.f,110.f)+FVector(0,0,R(14.f,46.f)),55.f*Big,R(130.f,200.f)*Big,R(1.5f,2.8f),R(.5f,.72f),FLinearColor(.1f,.09f,.085f));
  }
  Emit(SMuzzle,At+N*10.,FVector::ZeroVector,110.f*Big,260.f*Big,.18f,3.6f);
  {FParticle& F=Emit(SBall,At+N*14.,N*26.f,85.f*Big,175.f*Big,.5f,2.8f);F.FadeFrom=.45f;}
  for(int32 I=0;I<8;++I){
   FParticle& F=Emit(I&1?SCloudRed:SCloud,At+Around()*18.f*Big,Splash(N)*R(110.f,300.f)*Big,45.f*Big,130.f*Big,R(.4f,.75f),1.7f);
   F.Drag=2.4f;F.Spin=R(-90.f,90.f);F.FadeFrom=.2f;
  }
  Sparks(int32(30*Big),At,N,620.f*Big,FLinearColor(1.f,.62f,.26f));
  for(int32 I=0;I<22;++I){
   FParticle& E=Emit(SHalo,At+Around()*10.f,Splash(N)*R(60.f,300.f),R(2.4f,4.2f),.8f,R(.9f,2.1f),7.f,FLinearColor(1.f,.32f,.05f));
   E.Gravity=I&1?160.f:-24.f;E.Drag=1.3f;E.FadeFrom=.4f;
  }
  // Well off the wall: close to it the light only burns out one white spot.
  Flash(At+N*95.,FLinearColor(1.f,.45f,.13f),110.f*Big,1250.f*Big,.6f);
  if(!(S.I.State&Body))Mark(P,-N,R(105.f,130.f)*Big,false);
 }

 void Chain(const FVector& A,const FVector& B,float Strength){
  const FVector Axis=B-A;
  const float Length=float(Axis.Size());
  if(Length<10.f)return;
  FRandomStream Local(int32(Time*22.f)*7919);
  for(int32 Strand=0;Strand<2;++Strand){
   const int32 Parts=FMath::Clamp(int32(Length/85.f),3,12);
   FVector From=A;
   for(int32 I=1;I<=Parts;++I){
    FVector To=A+Axis*(double(I)/Parts);
    if(I<Parts)To+=Local.VRand()*FMath::Min(Length*.045f,20.f)*(Strand?1.6f:1.f);
    Beam(SBolt,0,From,To,Strand?13.f:24.f,false,Strength*(Strand?1.1f:2.2f),FLinearColor(.6f,.78f,1.f));
    From=To;
   }
  }
  Sprite(SRing,Film(SRing,24.f),B,62.f,Local.FRandRange(0.f,360.f),1.4f*Strength);
  Sprite(SBlue,Film(SBlue,24.f),B,34.f,0.f,1.2f*Strength);
  Light(B-Axis*(18./Length),Glow(Bolt),40.f*Strength*Local.FRandRange(.6f,1.f),900.f);
  Light(A+Axis*(40./Length),Glow(Bolt),7.f*Strength*Local.FRandRange(.6f,1.f),600.f);
 }

 void Act(FHeld& H,float Dt){
  const uint32 K=H.I.Kind;
  const bool Casting=(H.I.State&Cast)!=0,Rising=H.CastAge==0.f;
  const FVector Forward=Eye.GetUnitAxis(EAxis::X),Head=Eye.GetLocation();
  const FVector From=H.Mine?HandAt(H):H.I.Pos;
  switch(K){
   case Inferno:if(Casting){
    float Reach=460.f;
    for(const FItem& D:Dots)if(D.Kind==Dot+K)Reach=FMath::Min(Reach,float(FVector::Dist(From,D.Pos)));
    H.Emit+=Dt*110.f;
    for(;H.Emit>1.f;H.Emit-=1.f){
     const float V=R(780.f,1000.f);
     FParticle& F=Emit(Rand.FRand()<.5f?SCloud:SBall,From+Forward*R(4.f,18.f),Cone(Forward,6.f)*V,9.f,R(60.f,100.f),FMath::Max(.08f,Reach/V),.8f);
     F.Spin=R(-200.f,200.f);F.FadeFrom=.55f;
    }
    Light(From+Forward*FMath::Min(Reach*.6f,190.f),Glow(K),38.f*R(.85f,1.1f),1100.f);
   }break;
   case Freeze:if(H.CastAge<.45f&&(H.I.State&(HasPos|HasAux))==(HasPos|HasAux)){
    const float F=1.f-Ease(H.CastAge/.45f);
    Beam(SRay,0,From,H.I.Aux,34.f,true,2.2f*F);Beam(SRay,0,From,H.I.Aux,14.f,true,3.f*F);
    Light(H.I.Aux+(From-H.I.Aux).GetSafeNormal()*25.,Glow(K),30.f*F,800.f);
   }break;
   case Bolt:if((H.I.State&HasAux)&&(H.CastAge<.6f||(Casting&&H.AuxAge<.3f)))
     Chain(H.Mine||!(H.I.State&HasPos)?From:H.I.Pos,H.I.Aux,Casting?1.f:1.f-Ease(H.CastAge/.6f));
    break;
   case Heal:
    if(H.CastAge<.9f&&Casting){
     H.Emit+=Dt*70.f;
     for(;H.Emit>1.f;H.Emit-=1.f){
      const FVector Out=FRotator(0.,Eye.Rotator().Yaw+R(-62.f,62.f),0.).Vector();
      FParticle& F=Emit(Rand.FRand()<.6f?SHeal:SHealBig,Head+Out*R(70.f,130.f)+FVector(0,0,R(-95.f,-35.f)),FVector(0,0,R(55.f,115.f)),R(14.f,30.f),5.f,R(.8f,1.4f),4.f,FLinearColor(.75f,1.f,.7f));
      F.Spin=R(-90.f,90.f);
     }
    }
    if(H.CastAge<1.2f)Light(Head+Forward*70.f-FVector(0,0,45),FLinearColor(.75f,1.f,.7f),5.f*(1.f-Ease(H.CastAge/1.2f)),600.f);
    break;
   case Stone:
    for(int32 I=0;Rising&&I<22;++I){
     const FVector Out=FRotator(0.,Eye.Rotator().Yaw+R(-75.f,75.f),0.).Vector();
     Puff(Head+Out*R(60.f,110.f)-FVector(0,0,R(10.f,110.f)),Out*18.f+FVector(0,0,R(10.f,50.f)),14.f,62.f,R(.8f,1.6f),.26f,FLinearColor(.4f,.32f,.24f));
    }
    break;
   case Trap:if(Casting&&(H.I.State&HasPos)&&!HasShot(Missile+Trap))
     Rune(H.I.Pos,H.I.State&HasDir?H.I.Dir:FVector::UpVector,H.CastAge);
    break;
   case Poison:if(Casting&&(H.I.State&HasPos)&&H.CastAge<8.f){
    H.Emit+=Dt*8.f;
    for(;H.Emit>1.f;H.Emit-=1.f){
     Puff(H.I.Pos+Around()*55.f,Around()*16.f,45.f,130.f,R(1.4f,2.2f),.28f,FLinearColor(.16f,.42f,.08f));
     Emit(SPoison,H.I.Pos+Around()*70.f,FVector(0,0,20),18.f,8.f,.9f,1.2f);
    }
    Light(H.I.Pos+FVector(0,0,30),Glow(K),6.f,500.f);
   }break;
   case Charm:case Weak:case Spider:case Shrink:if(Casting&&(H.I.State&HasPos)&&H.CastAge<2.f){
    const float F=1.f-Ease((H.CastAge-1.2f)/.8f);
    Sprite(SWeb,Film(SWeb,16.f),H.I.Pos,95.f,Time*30.f,1.4f*F,Glow(K)*1.5f);
    Sprite(SHalo,0,H.I.Pos,130.f,0.f,.12f*F,Glow(K));
    Light(H.I.Pos+(Head-H.I.Pos).GetSafeNormal()*35.,Glow(K),9.f*F,550.f);
   }break;
   default:break;
  }
 }

 // ---- SF01 --------------------------------------------------------------
 static uint32 U32(const uint8* P){return uint32(P[0])|(uint32(P[1])<<8)|(uint32(P[2])<<16)|(uint32(P[3])<<24);}
 static bool Vec(const uint8* P,FVector& Out){
  float V[3];
  for(int32 I=0;I<3;++I){const uint32 B=U32(P+4*I);FMemory::Memcpy(&V[I],&B,4);if(!FMath::IsFinite(V[I])||FMath::Abs(V[I])>65536.f)return false;}
  Out=FVector(V[0],V[1],V[2]);return true;
 }
 static bool Decode(const uint8* Raw,int32 N,TArray<FItem>& Out,int32& Current){
  if(N<24||FMemory::Memcmp(Raw,"SF01",4)!=0)return false;
  const uint32 Count=U32(Raw+16);
  Current=int32(U32(Raw+12));
  if(Count>uint32(MaxItems)||N!=24+int32(Count)*52||Current<0||Current>32)return false;
  Out.Reset();
  for(uint32 I=0;I<Count;++I){
   const uint8* P=Raw+24+I*52;
   FItem X;FVector Pos,Dir,Aux;
   X.Id=int32(U32(P));X.Serial=int32(U32(P+4));X.Kind=U32(P+8);X.State=U32(P+12);
   const uint32 K=X.Kind&31u;
   if(X.Id<1||X.Id>2047||X.Kind>IcePatch||(X.Kind<IcePatch&&(K<1||K>19))||!Vec(P+16,Pos)||!Vec(P+28,Dir)||!Vec(P+40,Aux))return false;
   X.Pos=Game(Pos);X.Dir=Turn(Dir);
   X.Aux=X.Kind==Ward?Aux:Game(Aux);
   if(X.Kind>=Missile&&X.Kind<Dot)X.Dir*=2.54;
   Out.Add(X);
  }
  return true;
 }
 bool HasShot(uint32 Kind) const{for(const FShot& S:Shots)if(S.Used&&S.I.Kind==Kind)return true;return false;}
 void Accept(const TArray<FItem>& Items,int32 Current){
  for(FHeld& H:Held)H.Seen=false;
  for(FShot& S:Shots)S.Seen=false;
  TArray<FItem,TInlineAllocator<MaxItems>> NewDots;
  Patches.Reset();
  for(const FItem& X:Items){
   if(X.Kind<Missile){
    FHeld* H=nullptr;
    for(FHeld& A:Held)if(A.Used&&A.I.Id==X.Id&&A.I.Serial==X.Serial&&A.I.Kind==X.Kind){H=&A;break;}
    if(!H){
     for(FHeld& A:Held)if(!A.Used){H=&A;break;}
     if(!H)continue;
     *H=FHeld();H->Used=true;H->I=X;
     // A spell already under way when we join is not cast again.
     if(X.State&Cast)H->CastAge=5.f;
    }else{
     if((X.State&Cast)&&!(H->I.State&Cast))H->CastAge=0.f;
     if(!X.Aux.Equals(H->I.Aux,1.))H->AuxAge=0.f;
     H->I=X;
    }
    // The hand glow belongs to the player's active spell only.
    H->Seen=true;H->Out=0.f;H->Mine=Current==0||uint32(Current)==X.Kind;
   }else if(X.Kind<Dot){
    FShot* S=nullptr;
    for(FShot& A:Shots)if(A.Used&&A.I.Id==X.Id&&A.I.Serial==X.Serial&&A.I.Kind==X.Kind){S=&A;break;}
    if(!S){
     for(FShot& A:Shots)if(!A.Used){S=&A;break;}
     if(!S)continue;
     *S=FShot();S->Used=true;S->I=X;S->Trail=X.Pos;S->Shift=FVector::ZeroVector;
     // Source starts the missile near the eye; ours leaves the palm.
     for(FHeld& H:Held)if(H.Used&&H.Mine&&Missile+H.I.Kind==X.Kind&&FVector::Dist(X.Pos,Eye.GetLocation())<400.){
      const FVector D=X.Dir.GetSafeNormal(),Off=HandAt(H)-X.Pos;
      S->Shift=Off-D*FVector::DotProduct(Off,D);S->Trail=X.Pos+S->Shift;
      H.CastAge=0.f;
     }
    }else{
     const uint32 Near=S->I.State&Body;
     S->I=X;S->I.State|=X.Dir.Size()>40.?Near:0u;
     S->Since=0.f;
    }
    S->Seen=true;
   }else if(X.Kind<IcePatch)NewDots.Add(X);
   else Patches.Add(X);
  }
  // A missile entity that is gone has hit something (or burnt out). Explode
  // uses the dots of the packet before, when the dot was still there.
  if(NewDots.Num())Dots=NewDots;
  for(FShot& S:Shots)if(S.Used&&!S.Seen){Explode(S);S.Used=false;}
  Dots=NewDots;
 }

 void Flush(FBatch& B){
  auto* C=B.Comp.Get();
  if(!C)return;
  for(int32 I=B.Count;I<B.Shown;++I)B.At[I]=Gone();
  const int32 Touched=FMath::Max(B.Count,B.Shown);
  if(Touched){
   for(int32 I=0;I<B.Count;++I)C->SetCustomData(I,MakeArrayView(&B.Data[I*8],8),false);
   C->BatchUpdateInstancesTransforms(0,MakeArrayView(B.At.GetData(),Touched),true,!InstanceUpdates,true);
  }
  if((B.Count>0)!=C->IsVisible())C->SetVisibility(B.Count>0);
  B.Shown=B.Count;
 }
 bool Batch(UWorld* W,FBatch& B,const TCHAR* Name,int32 Capacity){
  auto* Plane=LoadObject<UStaticMesh>(nullptr,TEXT("/Engine/BasicShapes/Plane.Plane"));
  auto* Material=LoadObject<UMaterialInterface>(nullptr,*FString::Printf(TEXT("/Game/SpellFx/%s.%s"),Name,Name),nullptr,LOAD_NoWarn);
  AActor* Actor=Plane&&Material?W->SpawnActor<AActor>():nullptr;
  if(!Actor)return false;
  auto* C=NewObject<UInstancedStaticMeshComponent>(Actor);
  Actor->SetRootComponent(C);
  C->SetStaticMesh(Plane);C->SetMaterial(0,Material);
  C->SetMobility(EComponentMobility::Movable);
  C->SetCollisionEnabled(ECollisionEnabled::NoCollision);
  C->SetCastShadow(false);C->SetNumCustomDataFloats(8);
  C->SetTranslucentSortPriority(&B==&Add?1:0);
  C->RegisterComponent();C->SetVisibility(false);
  B.At.Init(Gone(),Capacity);B.Data.Init(0.f,Capacity*8);
  C->AddInstances(B.At,false,true);
  B.Comp=C;return true;
 }

public:
 bool IsLoaded() const{return Loaded;}

 // Quietly stays off without Private/SpellFx or /Game/SpellFx.
 void Load(UWorld* W,const FString& Base){
  if(Loaded||!W||FPlatformMisc::GetEnvironmentVariable(TEXT("RB_SPELLS"))==TEXT("0"))return;
  InstanceUpdates=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_FX_INSTANCES"))!=TEXT("0");
  static const TCHAR* Names[Sprites]={TEXT("bullet"),TEXT("front"),TEXT("back"),TEXT("trail"),TEXT("muzzle"),TEXT("ball"),
   TEXT("cloud"),TEXT("cloud_red"),TEXT("embers"),TEXT("spark"),TEXT("halo"),TEXT("trap_halo"),TEXT("trap_flame"),TEXT("vapor"),
   TEXT("ice_flash"),TEXT("ice_star"),TEXT("ray"),TEXT("flake"),TEXT("bolt"),TEXT("blue"),TEXT("ring"),TEXT("web"),TEXT("heal"),
   TEXT("heal_big"),TEXT("poison")};
  FString Json;TSharedPtr<FJsonObject> Root;const TSharedPtr<FJsonObject>* Table=nullptr;
  if(!FFileHelper::LoadFileToString(Json,*(Base/TEXT("SpellFx/spells.json")))||
     !FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Json),Root)||!Root.IsValid()||
     !Root->TryGetObjectField(TEXT("sprites"),Table))return;
  for(int32 I=0;I<Sprites;++I){
   const TArray<TSharedPtr<FJsonValue>>* Rows=nullptr;
   if(!(*Table)->TryGetArrayField(Names[I],Rows))continue;
   for(const auto& Row:*Rows){
    const TArray<TSharedPtr<FJsonValue>>* V=nullptr;
    if(Row.IsValid()&&Row->TryGetArray(V)&&V->Num()==4)
     Cells[I].Add(FVector4f(float((*V)[0]->AsNumber()),float((*V)[1]->AsNumber()),float((*V)[2]->AsNumber()),float((*V)[3]->AsNumber())));
   }
  }
  if(!Batch(W,Add,TEXT("M_Add"),MaxParticles+64)||!Batch(W,Smoke,TEXT("M_Smoke"),96))return;
  Socket=FUdpSocketBuilder(TEXT("Local-Spells")).AsNonBlocking()
   .BoundToEndpoint(FIPv4Endpoint(FIPv4Address::InternalLoopback,28026)).WithReceiveBufferSize(131072).Build();
  if(!Socket){UE_LOG(LogTemp,Warning,TEXT("Reborn spells: port 28026 busy, effects off"));return;}
  AActor* Owner=W->SpawnActor<AActor>();
  if(!Owner)return;
  auto* Root0=NewObject<USceneComponent>(Owner);
  Root0->SetMobility(EComponentMobility::Movable);
  Owner->SetRootComponent(Root0);Root0->RegisterComponent();
  for(auto& L:Lights){
   auto* C=NewObject<UPointLightComponent>(Owner);
   C->SetMobility(EComponentMobility::Movable);C->SetupAttachment(Root0);
   C->SetIntensityUnits(ELightUnits::Candelas);C->SetIntensity(0.f);
   C->SetSourceRadius(9.f);C->SetCastShadows(false);C->SetVisibility(false);
   C->RegisterComponent();L=C;
  }
  auto* Burnt=LoadObject<UMaterialInterface>(nullptr,TEXT("/Game/SpellFx/M_Burnt.M_Burnt"),nullptr,LOAD_NoWarn);
  auto* Ice=LoadObject<UMaterialInterface>(nullptr,TEXT("/Game/SpellFx/M_Ice.M_Ice"),nullptr,LOAD_NoWarn);
  if(Burnt&&Ice)for(FMark& M:Marks){
   M.Burnt=TStrongObjectPtr<UMaterialInstanceDynamic>(UMaterialInstanceDynamic::Create(Burnt,Owner));
   M.Ice=TStrongObjectPtr<UMaterialInstanceDynamic>(UMaterialInstanceDynamic::Create(Ice,Owner));
   auto* C=NewObject<UDecalComponent>(Owner);
   C->SetMobility(EComponentMobility::Movable);C->SetupAttachment(Root0);
   C->SetFadeScreenSize(.002f);C->SetVisibility(false);C->SetDecalMaterial(M.Burnt.Get());
   C->RegisterComponent();M.Comp=C;
  }
  auto* Sphere=LoadObject<UStaticMesh>(nullptr,TEXT("/Engine/BasicShapes/Sphere.Sphere"));
  auto* Skin=LoadObject<UMaterialInterface>(nullptr,TEXT("/Game/SpellFx/M_Shield.M_Shield"),nullptr,LOAD_NoWarn);
  if(Sphere&&Skin){
   ShieldSkin=TStrongObjectPtr<UMaterialInstanceDynamic>(UMaterialInstanceDynamic::Create(Skin,Owner));
   auto* C=NewObject<UStaticMeshComponent>(Owner);
   C->SetMobility(EComponentMobility::Movable);C->SetupAttachment(Root0);
   C->SetStaticMesh(Sphere);C->SetMaterial(0,ShieldSkin.Get());
   C->SetCollisionEnabled(ECollisionEnabled::NoCollision);C->SetCastShadow(false);
   C->SetVisibility(false);C->RegisterComponent();Shield=C;
  }
  if(!DarkVision.Load(W,Base))if(auto* V=W->SpawnActor<APostProcessVolume>()){
   // Dark vision, plain: lift the shadows, drain the colour, tint cold.
   V->bUnbound=true;V->Priority=20.f;V->BlendWeight=0.f;V->bEnabled=false;
   FPostProcessSettings& S=V->Settings;
   S.bOverride_ColorSaturation=true;S.ColorSaturation=FVector4(.4,.4,.4,1.);
   S.bOverride_ColorGain=true;S.ColorGain=FVector4(.88,1.,1.12,1.15);
   S.bOverride_ColorContrast=true;S.ColorContrast=FVector4(1.,1.,1.,1.2);
   S.bOverride_ColorGammaShadows=true;S.ColorGammaShadows=FVector4(1.,1.03,1.08,1.35);
   S.bOverride_VignetteIntensity=true;S.VignetteIntensity=.85f;
   Vision=V;
  }
  Loaded=true;
  UE_LOG(LogTemp,Display,TEXT("Reborn spells: ready port=28026"));
 }

 void Reset(){
  if(!Loaded)return;
  for(FHeld& H:Held)H=FHeld();
  for(FShot& S:Shots)S=FShot();
  for(FParticle& P:Particles)P=FParticle();
  for(FFlash& F:Flashes)F=FFlash();
  for(FMark& M:Marks){M.Used=false;if(auto* C=M.Comp.Get())C->SetVisibility(false);}
  for(auto& L:Lights)if(auto* C=L.Get())C->SetVisibility(false);
  Dots.Reset();Patches.Reset();
  if(auto* C=Shield.Get())C->SetVisibility(false);
  if(auto* V=Vision.Get()){V->BlendWeight=0.f;V->bEnabled=false;}
  VisionWeight=ShieldFade=0.f;DarkVision.Reset();
  Add.Count=Smoke.Count=0;Flush(Add);Flush(Smoke);
  Quiet=true;
 }
 void Destroy(){
  if(Socket){Socket->Close();ISocketSubsystem::Get(PLATFORM_SOCKETSUBSYSTEM)->DestroySocket(Socket);}
  Socket=nullptr;Loaded=false;
  for(FMark& M:Marks){M.Burnt.Reset();M.Ice.Reset();}
  ShieldSkin.Reset();DarkVision.Destroy();
 }

 // Once per frame with the final camera. Dt is zero while the game is paused;
 // Allowed is false when no game picture is shown.
 void Tick(float Dt,const FTransform& Camera,uint32 InGeneration,bool Allowed){
  if(!Loaded)return;
  const double Begin=FPlatformTime::Seconds();
  Eye=FTransform(Camera.GetRotation(),Camera.GetLocation());
  if(InGeneration!=Generation||!Allowed){if(!Quiet)Reset();Generation=InGeneration;}
  uint8 Raw[2048];int32 N=0;
  int32 Current=0;
  while(Socket->Recv(Raw,sizeof Raw,N)&&N>0){
   if(!Allowed||!Decode(Raw,N,RecvItems,Current))continue;
   PacketAt=Begin;DarkVision.Accept(U32(Raw+20));
   if(RecvItems.Num()||DarkVision.Busy())Quiet=false;
   if(!Quiet)Accept(RecvItems,Current);
  }
  // Source stands still: keep the last picture, light and all.
  if(Quiet||Dt<=0.f||Begin-PacketAt>.35)return;
  Dt=FMath::Min(Dt,.1f);Time+=Dt;
  Add.Count=Smoke.Count=0;LightCount=0;
  bool Busy=false;

  float Bubble=0.f,See=0.f;
  for(FHeld& H:Held){
   if(!H.Used)continue;
   Busy=true;
   if(!H.Seen){H.Out+=Dt;if(H.Out>.35f){H.Used=false;continue;}}
   if(H.Mine)Hand(H,Dt);
   if(H.Seen)Act(H,Dt);
   if(H.Seen&&(H.I.State&(Cast|Hit))==Cast){
    if(H.I.Kind==Dark)See=1.f;
    if(H.I.Kind==Ward){Bubble=1.f;if(H.I.State&HasAux)ShieldRadius=FMath::Clamp(float(H.I.Aux.X)*2.54f,120.f,900.f);}
   }
   H.Age+=Dt;H.CastAge+=Dt;H.AuxAge+=Dt;
  }
  // Lights go to the brightest needs first: explosions, then missiles.
  for(FFlash& F:Flashes)if(F.Life>0.f){
   Busy=true;F.Age+=Dt;
   const float T=F.Age/F.Life;
   if(T>=1.f){F.Life=0.f;continue;}
   Light(F.Pos,F.Tint,F.Candela*FMath::Square(1.f-T)*(1.f+.15f*FMath::Sin(F.Age*70.f)),F.Radius);
  }
  for(FShot& S:Shots)if(S.Used){Busy=true;Fly(S,Dt);S.Age+=Dt;S.Since+=Dt;}
  for(const FItem& P:Patches){
   Busy=true;
   const FVector Up=P.State&HasDir?P.Dir:FVector::UpVector;
   Flat(SIceStar,0,P.Pos,Up,150.f,float(P.Id*37%360),.32f);Flat(SVapor,0,P.Pos+Up*2.,Up,125.f,Time*5.f,.14f);
  }

  Alive=0;
  for(FParticle& P:Particles){
   if(P.Life<=0.f)continue;
   P.Age+=Dt;
   if(P.Age>=P.Life){P.Life=0.f;continue;}
   ++Alive;
   const float T=P.Age/P.Life;
   P.Vel.Z-=P.Gravity*Dt;P.Vel*=FMath::Max(0.f,1.f-P.Drag*Dt);P.Pos+=P.Vel*Dt;P.Roll+=P.Spin*Dt;
   const bool Smoky=P.Sprite==SSmoke;
   const float Fade=1.f-FMath::Clamp((T-P.FadeFrom)/(1.f-P.FadeFrom),0.f,1.f);
   const float Size=FMath::Lerp(P.Size0,P.Size1,Smoky?1.f-FMath::Square(1.f-T):T);
   const float Strength=P.Bright*Fade*(Smoky?FMath::Min(P.Age/.07f,1.f):1.f);
   if(P.Streak){
    const FVector Along=P.Vel.GetSafeNormal()*Size;
    Beam(P.Sprite,0,P.Pos-Along,P.Pos,Size*P.Aspect*2.f,false,Strength,P.Tint);
   }else Sprite(P.Sprite,Smoky?0:int32(T*Cells[P.Sprite].Num()),P.Pos,Size,P.Roll,Strength,P.Tint);
  }
  Busy|=Alive>0;

  for(FMark& M:Marks)if(M.Used){
   Busy=true;M.Age+=Dt;
   constexpr float Stay=16.f,End=22.f;
   auto* C=M.Comp.Get();
   if(!C||M.Age>End){M.Used=false;if(C)C->SetVisibility(false);continue;}
   if(auto* Skin=M.Cold?M.Ice.Get():M.Burnt.Get()){
    Skin->SetScalarParameterValue(TEXT("Fade"),(M.Cold?.75f:1.6f)*FMath::Min(M.Age/.08f,1.f)*(1.f-Ease((M.Age-Stay)/(End-Stay))));
    if(!M.Cold)Skin->SetScalarParameterValue(TEXT("Heat"),5.f*FMath::Exp(-M.Age*.9f));
   }
  }

  ShieldFade=FMath::FInterpConstantTo(ShieldFade,Bubble,Dt,2.5f);
  if(auto* C=Shield.Get()){
   if(ShieldFade>0.f){
    Busy=true;
    C->SetWorldTransform(FTransform(FQuat::Identity,Eye.GetLocation()-FVector(0,0,70),FVector(ShieldRadius/50.f)));
    ShieldSkin->SetScalarParameterValue(TEXT("Fade"),2.f*ShieldFade);
    Light(Eye.GetLocation()+Eye.GetUnitAxis(EAxis::X)*90.f+FVector(0,0,40),Glow(Ward),4.f*ShieldFade,700.f);
   }
   if((ShieldFade>0.f)!=C->IsVisible())C->SetVisibility(ShieldFade>0.f);
  }
  VisionWeight=FMath::FInterpConstantTo(VisionWeight,See,Dt,1.6f);
  if(auto* V=Vision.Get()){V->BlendWeight=Ease(VisionWeight);V->bEnabled=VisionWeight>0.f;Busy|=VisionWeight>0.f;}
  DarkVision.Tick(Dt);Busy|=DarkVision.Busy();

  for(int32 I=LightCount;I<MaxLights;++I)if(auto* C=Lights[I].Get())if(C->IsVisible())C->SetVisibility(false);
  Flush(Add);Flush(Smoke);
  if(!Busy)Quiet=true;

  const double Cost=(FPlatformTime::Seconds()-Begin)*1000.;
  CostSum+=Cost;CostMax=FMath::Max(CostMax,Cost);CostQuads=FMath::Max(CostQuads,Add.Count+Smoke.Count);
  if(++CostFrames==300){
   UE_LOG(LogTemp,Display,TEXT("Reborn spells: cpu_ms=%.3f max=%.3f quads=%d"),CostSum/CostFrames,CostMax,CostQuads);
   CostSum=CostMax=0.;CostFrames=CostQuads=0;
  }
 }
};

} // namespace Ashen
