#pragma once

#include "AshenDebris.h"
#include "AshenRig.h"
#include "Algo/Sort.h"
#include "Engine/StaticMeshActor.h"
#include "Engine/Texture2D.h"
#include "HAL/PlatformMisc.h"
#include "HAL/PlatformTime.h"
#include "Materials/MaterialInstanceDynamic.h"
#include "TextureResource.h"

// Soft ground that keeps tracks: feet, hooves, fallen bodies, craters, soot and
// blood. Everything is kept as a list of stamps per tile of 3.2 m and drawn here,
// on the processor, into one picture of 25.6 x 25.6 m around the camera that
// repeats over the world. Only the touched rectangle goes to the card.
//  R = height (128 flat, 1 = 3 cm down, 255 = 3 cm up), G = trodden and damp,
//  B = burnt, A = blood.
// The earth of Tools/new_ground.sh reads it through MI_<name>_Soft (relief by
// Nanite displacement, 3 cm at most). Drawing only: Source knows nothing of it.
// RB_TRACKS=0, or materials without a _Soft twin, leave the ground as it was.
namespace Ashen {

class FTracks {
public:
 static FTracks& Get(){static FTracks T;return T;}
 static bool On(){
  static const bool Enabled=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_TRACKS"))!=TEXT("0");
  return Enabled;
 }

 // A new ground mesh: its earth gets the twin material that reads the picture.
 void Wear(UStaticMeshComponent* C){
  if(!On()||!C)return;
  for(int32 I=0;I<C->GetNumMaterials();++I){
   const UMaterialInterface* M=C->GetMaterial(I);
   if(!M)continue;
   const FString Path=M->GetOutermost()->GetName()+TEXT("_Soft");
   TWeakObjectPtr<UMaterialInstanceDynamic>& Own=Looks.FindOrAdd(Path);
   if(!Own.IsValid()){
    auto* Soft=LoadObject<UMaterialInterface>(nullptr,*(Path+TEXT(".")+FPaths::GetBaseFilename(Path)),nullptr,LOAD_NoWarn|LOAD_Quiet);
    if(!Soft||!MakePicture())continue;
    auto* D=UMaterialInstanceDynamic::Create(Soft,GetTransientPackage());
    D->SetTextureParameterValue(TEXT("Tracks"),Picture.Get());
    Own=D;Centred=false;
    FDebris::OnSettled=[](const AStaticMeshActor& A){Get().Dent(A);};
   }
   C->SetMaterial(I,Own.Get());
   ++Worn;
  }
 }

 // ---- what leaves a mark besides feet and bodies, UE world space -----------
 // Lasting: belongs to the map (a fire that always burns there).
 void Scorch(const FVector& At,float Radius,uint32 OfMap=MAX_uint32){
  if(!On())return;
  FStamp S;S.Kind=EKind::Scorch;S.At=FVector2D(At);S.A=FMath::Clamp(Radius,20.f,220.f);S.Map=OfMap;
  Add(S);
 }
 void Blast(const FVector& At,float Size){
  if(!On())return;
  FVector P,N;
  // Only what goes off near the ground digs a hole.
  if(!Ground(At+FVector(0,0,30),170.,P,N))return;
  FStamp S;S.Kind=EKind::Crater;S.At=FVector2D(P);S.A=FMath::Clamp(Size*.42f,45.f,110.f);
  Add(S);
 }
 void Blood(const FVector& At,const FVector& Normal,float Size){
  if(!On()||Normal.Z<.7)return;
  FStamp S;S.Kind=EKind::Blood;S.At=FVector2D(At);S.A=FMath::Clamp(Size*.5f,6.f,110.f);
  Add(S);
 }
 // A thing or a piece of something broken that came to lie here: a row of
 // rounds along its longest side.
 void Dent(const AStaticMeshActor& A){
  const auto* C=A.GetStaticMeshComponent();
  if(!On()||!C||!C->GetStaticMesh())return;
  const FBox Box=C->Bounds.GetBox();
  FVector P,Up;
  if(!Ground(Box.GetCenter(),Box.GetExtent().Z+12.,P,Up))return;
  const FBox Local=C->GetStaticMesh()->GetBoundingBox();
  const FTransform T=C->GetComponentTransform();
  FVector2D Edge[3];
  for(int32 I=0;I<3;++I){FVector E(0);E[I]=Local.GetExtent()[I];Edge[I]=FVector2D(T.TransformVector(E));}
  Algo::Sort(Edge,[](const FVector2D& X,const FVector2D& Y){return X.SizeSquared()>Y.SizeSquared();});
  const float Long=FMath::Min(float(Edge[0].Size()),110.f),Thick=FMath::Clamp(float(Edge[1].Size()),2.5f,45.f);
  if(Long<5.f)return;
  const FVector2D Way=Edge[0].GetSafeNormal();
  FStamp S;S.Kind=EKind::Body;S.At=FVector2D(Box.GetCenter());S.A=FMath::Max(Long,Thick);S.Depth=.55f;
  const float Run=FMath::Max(0.f,Long-Thick);
  const int32 Rounds=FMath::Clamp(FMath::CeilToInt(Run*2.f/Thick)+1,1,12);
  for(int32 I=0;I<Rounds;++I){
   const float F=Rounds>1?FMath::Lerp(-Run,Run,float(I)/(Rounds-1)):0.f;
   S.Points.Add(FVector3f(Way.X*F,Way.Y*F,Thick));
  }
  Add(S);
 }

 void Tick(const FAshenRig& Rig,UWorld* W,uint32 InMap,uint32 InGeneration,const FVector& Eye,float Dt,bool Playing){
  if(!On()||!Picture.IsValid())return;
  const double Begin=FPlatformTime::Seconds();
  World=W;
  if(InMap!=Map||InGeneration!=Generation){
   // A loaded save starts on clean ground; the fires of the map stay.
   Map=InMap;Generation=InGeneration;
   for(auto& P:Tiles)P.Value.RemoveAll([this](const FStamp& S){return S.Map!=Map;});
   Feet.Reset();Lying.Reset();Shape.Reset();
   for(FIntPoint& H:Held)H=Nowhere;
   Wanted.Reset();Centred=false;
  }
  Centre(Eye);
  Fill();
  if(Playing&&Dt>0.f){
   Clock+=Dt;
   Walk(Rig,Dt);
   Lie(Rig,Dt);
  }
  Send();
  const double Ms=(FPlatformTime::Seconds()-Begin)*1000.;
  Spent+=Ms;Worst=FMath::Max(Worst,Ms);++Frames;
  if(Frames==600){
   UE_LOG(LogTemp,Display,TEXT("Reborn tracks map=%u slots=%d stamps=%d avg_ms=%.3f max_ms=%.3f sent_kb=%.1f"),Map,Worn,Count,Spent/Frames,Worst,Sent/1024./Frames);
   Spent=Worst=Sent=0.;Frames=0;
  }
 }

private:
 static constexpr int32 Side=2048,TilePx=256,Across=Side/TilePx;
 static constexpr double Px=1.25,TileCm=TilePx*Px;
 static constexpr int32 PerTile=700;
 static inline const FIntPoint Nowhere=FIntPoint(MIN_int32,MIN_int32);
 enum class EKind:uint8 {Foot,Hoof,Body,Crater,Scorch,Blood};
 struct FStamp {
  FVector2D At=FVector2D::ZeroVector;
  EKind Kind=EKind::Foot;
  float A=10.f,B=4.f,Cos=1.f,Sin=0.f,Depth=1.f; // foot: half length, half width
  uint32 Map=MAX_uint32,Seed=0;
  TArray<FVector3f> Points; // body: offset and radius of each limb
  double Reach() const{
   switch(Kind){
   case EKind::Foot:case EKind::Hoof:return A+15.;
   case EKind::Crater:return A*2.5;
   case EKind::Scorch:return A*1.35;
   case EKind::Blood:return A*1.3;
   default:{double R=0.;for(const FVector3f& P:Points)R=FMath::Max(R,double(FMath::Sqrt(P.X*P.X+P.Y*P.Y)+P.Z));return R+32.;}
   }
  }
 };
 struct FFoot {FVector Last=FVector::ZeroVector,Mark=FVector(1e9);double Seen=-1.;};
 struct FSole {int32 Toe=-1,Ankle=-1;float Rest=3.f;bool Hoof=false;};
 struct FLying {FVector Centre=FVector::ZeroVector,Mark=FVector(1e9);double Still=0.,Seen=0.;};

 TStrongObjectPtr<UTexture2D> Picture;
 TMap<FString,TWeakObjectPtr<UMaterialInstanceDynamic>> Looks;
 TArray<FColor> Pixels;
 TMap<FIntPoint,TArray<FStamp>> Tiles;
 FIntPoint Held[Across*Across];
 FIntRect Dirty[Across*Across];
 TArray<FIntPoint> Wanted;
 TArray<float> Clods; // one tile of crumbs, repeats
 TMap<uint64,FFoot> Feet;
 TMap<uint64,FLying> Lying;
 TMap<const void*,TArray<FSole>> Shape;
 TWeakObjectPtr<UWorld> World;
 FIntPoint Middle=Nowhere;
 uint32 Map=MAX_uint32,Generation=MAX_uint32,Seeds=1;
 double Clock=0.,Spent=0.,Worst=0.,Sent=0.;
 int32 Frames=0,Worn=0,Count=0;
 bool Centred=false;

 bool MakePicture(){
  if(Picture.IsValid())return true;
  UTexture2D* T=UTexture2D::CreateTransient(Side,Side,PF_B8G8R8A8,TEXT("T_AshenTracks"));
  if(!T)return false;
  T->SRGB=false;T->Filter=TF_Bilinear;T->AddressX=T->AddressY=TA_Wrap;
  T->CompressionSettings=TC_VectorDisplacementmap;T->NeverStream=true;
  Pixels.Init(Flat(),Side*Side);
  FTexture2DMipMap& Mip=T->GetPlatformData()->Mips[0];
  FMemory::Memcpy(Mip.BulkData.Lock(LOCK_READ_WRITE),Pixels.GetData(),Pixels.Num()*sizeof(FColor));
  Mip.BulkData.Unlock();
  T->UpdateResource();
  Picture.Reset(T);
  Clods.SetNumUninitialized(TilePx*TilePx);
  for(int32 Y=0;Y<TilePx;++Y)for(int32 X=0;X<TilePx;++X)
   Clods[Y*TilePx+X]=.62f*Lattice(X,Y,64,77u)+.38f*Lattice(X,Y,128,91u);
  for(FIntPoint& H:Held)H=Nowhere;
  for(FIntRect& D:Dirty)D=FIntRect();
  return true;
 }
 static FColor Flat(){return FColor(128,0,0,0);}
 static int32 Wrap(int32 V){return ((V%Across)+Across)%Across;}
 static int32 Slot(const FIntPoint& T){return Wrap(T.Y)*Across+Wrap(T.X);}
 static FIntPoint TileOf(const FVector2D& P){return FIntPoint(FMath::FloorToInt32(P.X/TileCm),FMath::FloorToInt32(P.Y/TileCm));}

 void Centre(const FVector& Eye){
  const FIntPoint M(FMath::RoundToInt32(Eye.X/TileCm),FMath::RoundToInt32(Eye.Y/TileCm));
  if(Centred&&M==Middle)return;
  Centred=true;Middle=M;
  for(int32 Y=-Across/2;Y<Across/2;++Y)for(int32 X=-Across/2;X<Across/2;++X){
   const FIntPoint T=M+FIntPoint(X,Y);
   if(Held[Slot(T)]!=T)Wanted.AddUnique(T);
  }
  for(auto& P:Looks)if(auto* D=P.Value.Get())
   D->SetVectorParameterValue(TEXT("TracksAt"),FLinearColor(float(M.X*TileCm),float(M.Y*TileCm),1.f));
 }
 // New tiles come in at the rim, where the marks have faded: two in a frame do.
 void Fill(){
  for(int32 Left=2;Left>0&&Wanted.Num();){
   int32 Near=0;double Best=1e18;
   for(int32 I=0;I<Wanted.Num();++I){
    const double D=FMath::Square(Wanted[I].X+.5-Middle.X)+FMath::Square(Wanted[I].Y+.5-Middle.Y);
    if(D<Best){Best=D;Near=I;}
   }
   const FIntPoint T=Wanted[Near];
   Wanted.RemoveAtSwap(Near);
   const int32 S=Slot(T);
   if(T.X<Middle.X-Across/2||T.X>=Middle.X+Across/2||T.Y<Middle.Y-Across/2||T.Y>=Middle.Y+Across/2||Held[S]==T)continue;
   Held[S]=T;--Left;
   for(int32 Row=0;Row<TilePx;++Row){
    FColor* To=Line(S,Row);
    for(int32 I=0;I<TilePx;++I)To[I]=Flat();
   }
   Dirty[S]=FIntRect(0,0,TilePx,TilePx);
   if(const auto* List=Tiles.Find(T))for(const FStamp& P:*List)Draw(P,T,S);
  }
 }
 FColor* Line(int32 S,int32 Row){return &Pixels[((S/Across)*TilePx+Row)*Side+(S%Across)*TilePx];}

 void Add(FStamp& S){
  S.Seed=Seeds++*2654435761u;
  ++Count;
  const double R=S.Reach();
  const FIntPoint A=TileOf(S.At-FVector2D(R)),B=TileOf(S.At+FVector2D(R));
  for(int32 Y=A.Y;Y<=B.Y;++Y)for(int32 X=A.X;X<=B.X;++X){
   const FIntPoint T(X,Y);
   auto& List=Tiles.FindOrAdd(T);
   if(List.Num()>=PerTile){
    const int32 Old=List.IndexOfByPredicate([](const FStamp& O){return O.Map==MAX_uint32;});
    if(Old!=INDEX_NONE)List.RemoveAt(Old);
   }
   List.Add(S);
   const int32 K=Slot(T);
   if(Picture.IsValid()&&Held[K]==T)Draw(S,T,K);
  }
 }

 // ---- drawing --------------------------------------------------------------
 static float Hash(int32 X,int32 Y,uint32 Seed){
  uint32 H=uint32(X)*374761393u+uint32(Y)*668265263u+Seed;
  H=(H^(H>>13))*1274126177u;
  return float((H^(H>>16))&0xffffu)/65535.f;
 }
 static float Noise(float X,float Y,uint32 Seed){
  const int32 I=FMath::FloorToInt32(X),J=FMath::FloorToInt32(Y);
  float U=X-I,V=Y-J;U=U*U*(3-2*U);V=V*V*(3-2*V);
  return FMath::Lerp(FMath::Lerp(Hash(I,J,Seed),Hash(I+1,J,Seed),U),FMath::Lerp(Hash(I,J+1,Seed),Hash(I+1,J+1,Seed),U),V);
 }
 // Noise of Cells x Cells that closes on itself at the edge of a tile.
 static float Lattice(int32 X,int32 Y,int32 Cells,uint32 Seed){
  const float Fx=float(X)*Cells/TilePx,Fy=float(Y)*Cells/TilePx;
  const int32 I=int32(Fx),J=int32(Fy),I1=(I+1)%Cells,J1=(J+1)%Cells;
  float U=Fx-I,V=Fy-J;U=U*U*(3-2*U);V=V*V*(3-2*V);
  return FMath::Lerp(FMath::Lerp(Hash(I,J,Seed),Hash(I1,J,Seed),U),FMath::Lerp(Hash(I,J1,Seed),Hash(I1,J1,Seed),U),V);
 }
 static float Step(float A,float B,float X){const float T=FMath::Clamp((X-A)/(B-A),0.f,1.f);return T*T*(3-2*T);}

 void Draw(const FStamp& S,const FIntPoint& T,int32 K){
  const double R=S.Reach();
  const FVector2D O(T.X*TileCm,T.Y*TileCm);
  const int32 X0=FMath::Max(0,FMath::FloorToInt32((S.At.X-R-O.X)/Px)),X1=FMath::Min(TilePx,FMath::CeilToInt32((S.At.X+R-O.X)/Px)+1);
  const int32 Y0=FMath::Max(0,FMath::FloorToInt32((S.At.Y-R-O.Y)/Px)),Y1=FMath::Min(TilePx,FMath::CeilToInt32((S.At.Y+R-O.Y)/Px)+1);
  if(X0>=X1||Y0>=Y1)return;
  for(int32 Y=Y0;Y<Y1;++Y){
   FColor* To=Line(K,Y);
   for(int32 X=X0;X<X1;++X){
    const float Wx=float(O.X+(X+.5)*Px),Wy=float(O.Y+(Y+.5)*Px);
    const float Dx=float(Wx-S.At.X),Dy=float(Wy-S.At.Y);
    if(Dx*Dx+Dy*Dy>R*R)continue;
    // Clods are anchored in the world, so neighbouring marks share them.
    const float Clod=Clods[Y*TilePx+X];
    float Down=0.f,Rim=0.f,Press=0.f,Burn=0.f,Red=0.f; // Down, Rim in units of 3 cm
    switch(S.Kind){
    case EKind::Foot:{
     const float U=Dx*S.Cos+Dy*S.Sin,V=-Dx*S.Sin+Dy*S.Cos;
     const float Along=FMath::Clamp(U/S.A,-1.f,1.f);
     // Heel, narrow waist, ball of the foot.
     const float Wide=S.B*(Along>0.f?FMath::Lerp(.86f,1.1f,Step(0.f,.5f,Along)):FMath::Lerp(.86f,.92f,1.f-Step(-.6f,0.f,Along)));
     const float Inner=S.A-Wide;
     const float D=FMath::Sqrt(FMath::Square(U-FMath::Clamp(U,-Inner,Inner))+V*V)-Wide+(Clod-.5f)*3.f;
     Press=1.f-Step(-1.8f,1.2f,D);
     Down=Press*S.Depth*(.8f+.2f*FMath::Abs(Along));
     Rim=FMath::Exp(-FMath::Square((D-3.4f)/2.6f))*S.Depth*(.3f+1.15f*Clod)*(U<0.f?1.25f:.85f);
     // The heel kicks crumbs out behind it.
     if(D>4.f&&U<0.f)Rim=FMath::Max(Rim,Step(.6f,.8f,Clod)*(1.f-Step(5.f,13.f,D))*.7f);
     break;
    }
    case EKind::Hoof:{
     const float U=Dx*S.Cos+Dy*S.Sin,V=-Dx*S.Sin+Dy*S.Cos;
     const float L=FMath::Sqrt(U*U+V*V),D=L-S.A+(Clod-.5f)*1.5f;
     Press=1.f-Step(-1.2f,1.f,D);
     // The frog in the middle and the open back stay higher.
     const float Frog=(1.f-Step(S.A*.3f,S.A*.55f,L))*.45f+(U<-S.A*.45f&&FMath::Abs(V)<S.A*.3f?.4f:0.f);
     Down=Press*S.Depth*(1.f-FMath::Min(Frog,.7f));
     Rim=FMath::Exp(-FMath::Square((D-3.f)/2.2f))*S.Depth*(.4f+.9f*Clod);
     break;
    }
    case EKind::Body:{
     float D=1e9f;
     for(const FVector3f& P:S.Points){
      const float E=FMath::Sqrt(FMath::Square(Dx-P.X)+FMath::Square(Dy-P.Y))-P.Z;
      // Smooth union: one hollow, no row of balls.
      const float H=FMath::Clamp(.5f+.5f*(D-E)/9.f,0.f,1.f);
      D=D>1e8f?E:FMath::Lerp(D,E,H)-9.f*H*(1.f-H);
     }
     D+=(Clod-.5f)*7.f;
     Press=1.f-Step(-7.f,3.f,D);
     Down=Press*S.Depth;
     Rim=FMath::Exp(-FMath::Square((D-8.f)/5.5f))*S.Depth*(.3f+1.25f*Clod);
     if(D>10.f)Rim=FMath::Max(Rim,Step(.62f,.82f,Clod)*(1.f-Step(12.f,28.f,D))*S.Depth*.7f);
     break;
    }
    case EKind::Crater:{
     const float L=FMath::Sqrt(Dx*Dx+Dy*Dy),Turn=FMath::Atan2(Dy,Dx);
     const float Ragged=Noise(Turn*3.2f+20.f,1.f,S.Seed)-.5f;
     const float Q=L/S.A*(1.f+.22f*Ragged)+(Clod-.5f)*.12f;
     Down=1.f-Step(.25f,.98f,Q);
     Rim=FMath::Exp(-FMath::Square((Q-1.12f)/.17f))*(.45f+.95f*Clod);
     // Clods thrown further out, along rays.
     const float Ray=Noise(Turn*7.f+50.f,2.f,S.Seed);
     if(Q>1.2f)Rim=FMath::Max(Rim,Step(.62f,.85f,Clod)*Step(.45f,.8f,Ray)*(1.f-Step(1.3f,2.3f,Q))*.8f);
     Press=.55f*(1.f-Step(.7f,1.2f,Q));
     Burn=(1.f-Step(.55f,1.25f+.9f*Ray,Q))*(.75f+.25f*Clod);
     break;
    }
    case EKind::Scorch:{
     const float L=FMath::Sqrt(Dx*Dx+Dy*Dy),Turn=FMath::Atan2(Dy,Dx);
     const float Q=L/S.A*(1.f+.3f*(Noise(Turn*2.6f+20.f,3.f,S.Seed)-.5f));
     Burn=(1.f-Step(.45f,1.15f,Q+(Clod-.5f)*.45f))*.95f;
     break;
    }
    case EKind::Blood:{
     const float L=FMath::Sqrt(Dx*Dx+Dy*Dy),Turn=FMath::Atan2(Dy,Dx);
     const float Q=L/S.A*(1.f+.5f*(Noise(Turn*2.4f+20.f,5.f,S.Seed)-.5f))+(Clod-.5f)*.35f;
     Red=(1.f-Step(.5f,1.05f,Q))*.95f;Press=Red*.5f;
     break;
    }
    }
    FColor& C=To[X];
    float H=(float(C.R)-128.f)/127.f;
    // The ground is pressed down to the mark, and pushed up only where nothing lies.
    if(Press>0.f||Down>0.f)H=FMath::Lerp(H,FMath::Min(H,-Down),FMath::Max(Press,Down>0.f?1.f:0.f));
    if(Rim>.02f)H=FMath::Max(H,FMath::Min(1.f,H+Rim*(1.f-FMath::Clamp(Down*1.6f,0.f,1.f))*(H<-.25f?.25f:.8f)));
    C.R=uint8(FMath::Clamp(FMath::RoundToInt32(128.f+127.f*H),1,255));
    C.G=FMath::Max(C.G,uint8(FMath::Clamp(Press,0.f,1.f)*255.f));
    C.B=FMath::Max(C.B,uint8(FMath::Clamp(Burn,0.f,1.f)*255.f));
    C.A=FMath::Max(C.A,uint8(FMath::Clamp(Red,0.f,1.f)*255.f));
   }
  }
  FIntRect& D=Dirty[K];
  const FIntRect N(X0,Y0,X1,Y1);
  if(D.Area()<=0)D=N;else D.Union(N);
 }
 void Send(){
  UTexture2D* T=Picture.Get();
  if(!T||!T->GetResource())return;
  for(int32 K=0;K<Across*Across;++K){
   FIntRect& D=Dirty[K];
   if(D.Area()<=0)continue;
   const int32 W=D.Width(),H=D.Height();
   FColor* Copy=static_cast<FColor*>(FMemory::Malloc(W*H*sizeof(FColor)));
   for(int32 Y=0;Y<H;++Y)FMemory::Memcpy(Copy+Y*W,Line(K,D.Min.Y+Y)+D.Min.X,W*sizeof(FColor));
   auto* Region=new FUpdateTextureRegion2D((K%Across)*TilePx+D.Min.X,(K/Across)*TilePx+D.Min.Y,0,0,W,H);
   T->UpdateTextureRegions(0,1,Region,W*sizeof(FColor),sizeof(FColor),reinterpret_cast<uint8*>(Copy),
    [](uint8* Data,const FUpdateTextureRegion2D* R){FMemory::Free(Data);delete R;});
   Sent+=W*H*sizeof(FColor);
   D=FIntRect();
  }
 }

 // ---- who leaves them ------------------------------------------------------
 bool Ground(const FVector& From,double Deep,FVector& At,FVector& N) const{
  const UWorld* W=World.Get();
  return W&&FDebris::Between(W,From,From-FVector(0,0,Deep),At,N)&&N.Z>.7;
 }
 const TArray<FSole>& Soles(const AshenRigCore::FRig& Rig){
  if(const auto* Known=Shape.Find(&Rig))return *Known;
  TArray<FSole> Out;
  for(size_t I=0;I<Rig.Bones.size();++I){
   const FString Name(UTF8_TO_TCHAR(Rig.Bones[I].Name.c_str()));
   const bool Toe=Name.EndsWith(TEXT("_Toe"))||Name.EndsWith(TEXT("_foot"));
   bool Hoof=Name.Contains(TEXT("_leg_"));
   if(Hoof)for(const auto& B:Rig.Bones)if(B.Parent==int(I)&&FString(UTF8_TO_TCHAR(B.Name.c_str())).Contains(TEXT("_leg_")))Hoof=false;
   if((!Toe&&!Hoof)||Rig.Bones[I].Parent<0)continue;
   FSole S;S.Toe=int32(I);S.Ankle=Rig.Bones[I].Parent;S.Hoof=Hoof;
   S.Rest=AshenRigCore::Origin(AshenRigCore::InvertRigid(Rig.Bones[I].PoseToBone)).Z*2.54f;
   Out.Add(S);
  }
  return Shape.Add(&Rig,MoveTemp(Out));
 }
 void Walk(const FAshenRig& Rig,float Dt){
  Rig.EachWalker([&](uint64 Who,const AshenRigCore::FRig& Model,const std::vector<AshenRigCore::M34>& Bones,TFunctionRef<FVector(const AshenRigCore::V3&)> ToWorld){
   int32 Index=0;
   for(const FSole& S:Soles(Model)){
    ++Index;
    if(size_t(S.Toe)>=Bones.size())continue;
    const FVector Toe=ToWorld(AshenRigCore::Origin(Bones[S.Toe])),Ankle=ToWorld(AshenRigCore::Origin(Bones[S.Ankle]));
    FFoot& F=Feet.FindOrAdd(Who*16+Index);
    const double Speed=F.Seen>=0.&&Clock-F.Seen<.2?FVector::Dist2D(Toe,F.Last)/FMath::Max(Dt,.001f):1e9;
    F.Last=Toe;F.Seen=Clock;
    const double Size=FVector::Dist(Toe,Ankle);
    const double Far=FVector::Dist2D(Toe,F.Mark);
    if(Far<Size*.8||!(Speed<70.||(Speed<1500.&&Far>Size*2.5)))continue;
    FVector At,N;
    if(!Ground(Toe+FVector(0,0,35),90.,At,N)||Toe.Z-At.Z>FMath::Max(S.Rest,1.f)+3.5+Size*.08)continue;
    F.Mark=Toe;
    FVector2D Way(Toe-Ankle);
    if(!Way.Normalize())Way=FVector2D(1,0);
    FStamp P;
    P.Cos=float(Way.X);P.Sin=float(Way.Y);
    if(S.Hoof){P.Kind=EKind::Hoof;P.A=7.5f;P.At=FVector2D(Toe);}
    else{
     // A person: 15 cm from the ankle to the ball gives a sole of about 30 cm.
     P.A=FMath::Clamp(float(Size)*.98f,10.f,38.f);P.B=P.A*.36f;
     P.At=FVector2D(Toe)-Way*P.A*.3;
    }
    Add(P);
   }
  });
  if(Feet.Num()>600)for(auto It=Feet.CreateIterator();It;++It)if(Clock-It.Value().Seen>5.)It.RemoveCurrent();
 }
 void Lie(const FAshenRig& Rig,float Dt){
  for(const AshenAnim::FRagdoll& R:Rig.Bodies()){
   const int32 N=FMath::Min(int32(R.H.Count),AshenAnim::kMaxRagBones);
   if(N<1)continue;
   auto Place=[](const float* P){return FVector(P[0]-1408.,320.-P[1],P[2]+416.)*2.54;};
   FVector Mid=FVector::ZeroVector;
   for(int32 I=0;I<N;++I)Mid+=Place(R.Bones[I].Pos)/N;
   FLying& L=Lying.FindOrAdd(uint64(uint32(R.H.Id))<<32|uint32(R.H.Serial));
   const bool Moved=Clock-L.Seen>.5||FVector::Dist(Mid,L.Centre)>FMath::Max(60.*Dt,.4);
   L.Seen=Clock;L.Centre=Mid;
   L.Still=Moved?0.:L.Still+Dt;
   const double Far=FVector::Dist2D(Mid,L.Mark);
   // At rest: the whole shape. Sliding along the ground: a shallower trail.
   const bool Rest=L.Still>.25&&Far>6.;
   if(!Rest&&(Far<14.||L.Still>0.))continue;
   FStamp S;S.Kind=EKind::Body;S.At=FVector2D(Mid);S.Depth=Rest?1.f:.5f;
   for(int32 I=0;I<N;++I){
    const FVector B=Place(R.Bones[I].Pos);
    FVector At,Up;
    if(!Ground(B+FVector(0,0,20),75.,At,Up)||B.Z-At.Z>30.)continue;
    S.Points.Add(FVector3f(float(B.X-Mid.X),float(B.Y-Mid.Y),N<4?13.f:21.f));
   }
   if(S.Points.IsEmpty())continue;
   L.Mark=Mid;
   Add(S);
  }
 }
};

} // namespace Ashen
