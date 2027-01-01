#pragma once

// Faces of the RIG1 characters: shapes from <model>.flex (FL01, made by
// Tools/flex_export.py) and weights from FW01 (Bridge/face.h, UDP
// 127.0.0.1:28031). RB_FACE=0, no file or no datagram: the still face of the
// .rig. RB_EYES=0: no iris, no gaze, lids for a gaze straight ahead.
// The AshenFace part is plain C++, host-testable with ASHEN_RIG_HOST.
#include <algorithm>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <vector>

namespace AshenFace {

constexpr int kWeights=72,kFaces=8,kEyes=8;
constexpr float kScale=1.f/8192.f;

struct FItem {int32_t Id,Serial;uint32_t Model;float Time,Look[3];uint16_t Count;int8_t Turn[2];int16_t Weight[kWeights];};
static_assert(sizeof(FItem)==176,"FW01 record");
struct FShape {uint32_t Right,Left;float Range[4];uint32_t First,Count;};
struct FRow {uint16_t Vertex;uint8_t Speed,Side;uint16_t Pos[3],Normal[3];};
struct FEye {
 int32_t Bone;float Origin[3],Radius,Up[3],Forward[3],Iris;
 int32_t Raise[3],Lower[3];float RaiseAt[3],LowerAt[3];int32_t Lid[2],Section;
 float Shift;int32_t Flags; // version 2; bit 0: $nolight
};
static_assert(sizeof(FShape)==32&&sizeof(FRow)==16&&sizeof(FEye)==116,"FL01 records");

inline float Half(uint16_t H){
 const int E=(H>>10)&31,M=H&1023;
 const float V=E?std::ldexp(float(M+1024),E-25):std::ldexp(float(M),-24);
 return H&0x8000?-V:V;
}

// Where a character looks. Matrices are three rows of four, in one frame with
// the target; Source axes and units.
struct FGaze {
 float At[3]={},Turn[2]={}; // m_viewtarget; eyes_updown, eyes_rightleft in degrees
 float Rest=1.f;            // 1: straight ahead
};
inline bool Normal(float* V){
 const float L=std::sqrt(V[0]*V[0]+V[1]*V[1]+V[2]*V[2]);
 if(!(L>1.e-6f))return false;
 for(int K=0;K<3;K++)V[K]/=L;
 return true;
}
inline void Cross(const float* A,const float* B,float* O){
 O[0]=A[1]*B[2]-A[2]*B[1];O[1]=A[2]*B[0]-A[0]*B[2];O[2]=A[0]*B[1]-A[1]*B[0];
}
// client.dll 2402a5d0: the target as seen from the "eyes" attachment, at least
// four units away, turned by the two controllers and kept within 30 degrees.
inline void Aim(const float* Eyes,const FGaze& G,float* Out){
 float L[3]={1.f,0.f,0.f},D=100.f;
 if(G.Rest<1.f){
  float V[3],T[3];
  for(int K=0;K<3;K++)V[K]=G.At[K]-Eyes[K*4+3];
  for(int K=0;K<3;K++)T[K]=Eyes[K]*V[0]+Eyes[4+K]*V[1]+Eyes[8+K]*V[2];
  D=std::sqrt(T[0]*T[0]+T[1]*T[1]+T[2]*T[2]);
  if(D>=4.f)for(int K=0;K<3;K++)L[K]=T[K]/D;
  else D=4.f;
  if(G.Turn[0]||G.Turn[1]){
   constexpr float Rad=.017453293f;
   const float P=G.Turn[0]*Rad,Y=G.Turn[1]*Rad,W=L[0]*L[0];
   L[1]+=std::cos(P)*std::sin(Y)*W;L[2]-=std::sin(P)*W;
   if(!Normal(L)){L[0]=1.f;L[1]=L[2]=0.f;}
  }
  if(L[0]<.866f){
   const float Q=L[1]*L[1]+L[2]*L[2],S=Q>0.f?std::sqrt(.250044f/Q):0.f;
   L[0]=Q>0.f?.866f:1.f;L[1]*=S;L[2]*=S;
  }
  L[0]+=(1.f-L[0])*G.Rest;L[1]-=L[1]*G.Rest;L[2]-=L[2]*G.Rest;
  Normal(L);
 }
 for(int K=0;K<3;K++)
  Out[K]=(Eyes[K*4]*L[0]+Eyes[K*4+1]*L[1]+Eyes[K*4+2]*L[2])*D+Eyes[K*4+3];
}
// Texture coordinates of the iris at point P: dot(U,P)+U[3], dot(V,P)+V[3].
struct FIris {float U[4]={},V[4]={},Origin[3]={},Up[3]={};};
// studiorender.dll 2c0311f0. Lid: height of a lid at angle A on a ball of
// radius one is sin(A)*Lid[0]+cos(A)*Lid[1].
inline void Place(const FEye& E,const float* Bone,const float* Target,FIris& O,float* Lid){
 float Up[3],F[3],R[3],Head[3];
 for(int K=0;K<3;K++){
  const float* B=Bone+K*4;
  O.Origin[K]=B[0]*E.Origin[0]+B[1]*E.Origin[1]+B[2]*E.Origin[2]+B[3];
  O.Up[K]=Head[K]=B[0]*E.Up[0]+B[1]*E.Up[1]+B[2]*E.Up[2];
  F[K]=Target[K]-O.Origin[K];
 }
 Normal(F);Cross(F,Head,R);Normal(R);
 for(int K=0;K<3;K++)F[K]+=2.f*E.Shift*R[K];
 Normal(F);Cross(F,Head,R);Normal(R);Cross(R,F,Up);Normal(Up);
 O.U[3]=O.V[3]=.5f;Lid[0]=Lid[1]=0.f;
 for(int K=0;K<3;K++){
  O.U[K]=-E.Iris*R[K];O.V[K]=-E.Iris*Up[K];
  O.U[3]-=O.U[K]*O.Origin[K];O.V[3]-=O.V[K]*O.Origin[K];
  Lid[0]+=Up[K]*Head[K];Lid[1]+=F[K]*Head[K];
 }
}

struct FDelta {float P[3]={},N[3]={};};

// The shapes of one model.
struct FModel {
 struct FMove {uint16_t Slot;float Fast,Left;FDelta D;}; // speed, side: 0..1
 std::vector<FShape> Shapes;
 std::vector<FMove> Moves;
 std::vector<FEye> Eyes;
 std::vector<int32_t> Slot; // rig vertex to its delta, -1: never moves
 std::vector<uint8_t> Used; // weights the shapes and lids read
 int Moving=0;

 bool Has() const{return Moving>0;}
 bool Parse(const uint8_t* Data,size_t Size,size_t Vertices){
  *this=FModel{};
  uint32_t H[6];
  if(!Data||Size<28||std::memcmp(Data,"FL01",4)!=0)return false;
  std::memcpy(H,Data+4,24);
  const uint32_t Ns=H[3],Nr=H[4],Ne=H[5];
  const size_t EyeSize=H[0]==1?108:sizeof(FEye);
  if(H[0]<1||H[0]>2||H[1]!=Vertices||!Ns||Ns>256||!Nr||Nr>200000||Ne>kEyes||
     Size!=28+size_t(Ns)*32+size_t(Nr)*16+size_t(Ne)*EyeSize)return false;
  std::vector<FShape> S(Ns);std::vector<FRow> R(Nr);std::vector<FEye> E(Ne);
  std::memcpy(S.data(),Data+28,Ns*32);
  std::memcpy(R.data(),Data+28+Ns*32,Nr*16);
  for(uint32_t I=0;I<Ne;I++){
   std::memcpy(&E[I],Data+28+Ns*32+Nr*16+I*EyeSize,EyeSize);
   if(H[0]==1){E[I].Section=-1;E[I].Shift=0.f;E[I].Flags=0;} // its sections may be swapped
  }
  std::vector<uint8_t> Read(kWeights,0);
  auto Use=[&Read](int64_t W){if(W<0||W>=kWeights)return false;Read[size_t(W)]=1;return true;};
  for(const FShape& X:S){
   if(!Use(X.Right)||!Use(X.Left)||X.First>Nr||X.Count>Nr-X.First)return false;
   for(float V:X.Range)if(!std::isfinite(V))return false;
  }
  for(const FEye& X:E){
   if(!(X.Radius>1.e-3f&&X.Radius<1.e3f))return false;
   for(int K=0;K<3;K++)if(!Use(X.Raise[K])||!Use(X.Lower[K])||
     !std::isfinite(X.RaiseAt[K])||!std::isfinite(X.LowerAt[K]))return false;
   for(int32_t L:X.Lid)if(L<0||L>=kWeights)return false;
   for(int K=0;K<3;K++)if(!std::isfinite(X.Origin[K])||!std::isfinite(X.Up[K]))return false;
   if(!std::isfinite(X.Iris)||!std::isfinite(X.Shift))return false;
  }
  for(const FEye& X:E)for(int32_t L:X.Lid)Read[size_t(L)]=0; // worked out here
  std::vector<int32_t> Map(Vertices,-1);std::vector<FMove> M(Nr);int N=0;
  for(uint32_t I=0;I<Nr;I++){
   if(R[I].Vertex>=Vertices)return false;
   int32_t& Own=Map[R[I].Vertex];
   if(Own<0)Own=N++;
   M[I].Slot=uint16_t(Own);M[I].Fast=R[I].Speed/255.f;M[I].Left=R[I].Side/255.f;
   for(int K=0;K<3;K++){
    M[I].D.P[K]=Half(R[I].Pos[K]);M[I].D.N[K]=Half(R[I].Normal[K]);
    if(!std::isfinite(M[I].D.P[K])||!(std::fabs(M[I].D.N[K])<=8.f)||std::fabs(M[I].D.P[K])>64.f)return false;
   }
  }
  Shapes=std::move(S);Moves=std::move(M);Eyes=std::move(E);Slot=std::move(Map);Used=std::move(Read);Moving=N;
  return true;
 }
};

// Height of the lids of each eye for its gaze, see Place.
struct FLids {
 float V[kEyes][2];
 FLids(){for(auto& X:V){X[0]=1.f;X[1]=0.f;}}
};

struct FWeights {
 float V[kWeights]={};
 // R_StudioEyelidFACS: the angle of the raiser, neutral and lowerer weights,
 // then the height on the ball.
 void Lids(const FModel& M,const FLids& Gaze=FLids()){
  for(size_t N=0;N<M.Eyes.size();N++)for(int L=0;L<2;L++){
   const FEye& E=M.Eyes[N];
   const int32_t* From=L?E.Lower:E.Raise;const float* At=L?E.LowerAt:E.RaiseAt;
   float A=0.f;
   for(int K=0;K<3;K++)A+=V[From[K]]*std::asin(std::max(-1.f,std::min(1.f,At[K]/E.Radius)));
   V[E.Lid[L]]=(std::sin(A)*Gaze.V[N][0]+std::cos(A)*Gaze.V[N][1])*E.Radius;
  }
 }
};

// Adds the face to a copy of a .rig vertex. Rigid vertices are skinned
// without another normalisation, so the normal leaves here with length one.
template<class V3> inline void Apply(const FDelta& D,V3& Pos,V3& Normal){
 Pos.X+=D.P[0];Pos.Y+=D.P[1];Pos.Z+=D.P[2];
 const float X=Normal.X+D.N[0],Y=Normal.Y+D.N[1],Z=Normal.Z+D.N[2],L=std::sqrt(X*X+Y*Y+Z*Z);
 if(L>1.e-4f){Normal.X=X/L;Normal.Y=Y/L;Normal.Z=Z/L;}
}

// What one character shows. Live: weights of this moment, Late: the client's
// smoothed ones; each row mixes the two by its speed byte.
struct FFace {
 FWeights Live,Late;
 std::vector<FDelta> Delta; // empty: still face
 bool Stale=false;          // the weights changed after Build
 bool Turned=false;         // the lids must follow the eyes
 FLids Lids;
 int32_t Id=0,Serial=0;uint32_t Model=0;
 void Reset(){Live=Late=FWeights{};Delta.clear();Stale=Turned=false;Lids=FLids{};}
 // A character slot with a new owner starts from the still face.
 void Own(int32_t NewId,int32_t NewSerial,uint32_t NewModel){
  if(Id==NewId&&Serial==NewSerial&&Model==NewModel)return;
  Reset();Id=NewId;Serial=NewSerial;Model=NewModel;
 }
 // Small turns add up until the lids are worth another build.
 void Look(const FLids& New){
  float Gap=0.f;
  for(int E=0;E<kEyes;E++)for(int K=0;K<2;K++)Gap=std::max(Gap,std::fabs(New.V[E][K]-Lids.V[E][K]));
  if(Gap>.004f){Lids=New;Turned=true;}
 }
 // The .rig vertex I, or Copy with the face added.
 template<class TVertex> const TVertex& Vertex(const FModel& M,size_t I,const TVertex& V,TVertex& Copy) const{
  if(Delta.empty()||I>=M.Slot.size())return V;
  const int32_t S=M.Slot[I];
  if(S<0||size_t(S)>=Delta.size())return V;
  Copy=V;Apply(Delta[size_t(S)],Copy.Pos,Copy.Normal);
  return Copy;
 }
 void Refresh(const FModel& M){if(Stale)Build(M);}

 static float Ramp(const FShape& S,float W){
  const float* R=S.Range;
  if(!(W>R[0]&&W<R[3]))return 0.f;
  return W<R[1]?(W-R[0])/(R[1]-R[0]):W<=R[2]?1.f:(R[3]-W)/(R[3]-R[2]);
 }
 // Adds up the shapes. Returns the number of rows used.
 int Build(const FModel& M){
  Delta.assign(size_t(M.Moving),FDelta{});Stale=false;
  int Rows=0;
  for(const FShape& S:M.Shapes){
   const float R1=Ramp(S,Live.V[S.Right]),R0=Ramp(S,Late.V[S.Right]);
   const float L1=Ramp(S,Live.V[S.Left]),L0=Ramp(S,Late.V[S.Left]);
   if(std::max(std::max(R1,R0),std::max(L1,L0))<1.e-4f)continue;
   Rows+=int(S.Count);
   const FModel::FMove* X=M.Moves.data()+S.First;
   for(uint32_t I=0;I<S.Count;I++,X++){
    const float R=R0+(R1-R0)*X->Fast,L=L0+(L1-L0)*X->Fast,W=R+(L-R)*X->Left;
    FDelta& D=Delta[X->Slot];
    for(int K=0;K<3;K++){D.P[K]+=X->D.P[K]*W;D.N[K]+=X->D.N[K]*W;}
   }
  }
  return Rows;
 }
};

// Samples of one character. The client keeps D = k D + (1-k) W with
// k = 0.8^(dt/0.033) (client.dll 2402c760), so two samples of D give back W.
struct FTrack {
 uint64_t Stamp=0;
 bool Used=false;
 int32_t Id=0,Serial=0;uint32_t Model=0;
 double SeenAt=0.,ChangedAt=0.,Interval=.015;
 float Time=0.f;             // client time of Late
 FWeights Live,Late;         // newest sample
 FWeights ShownLive,ShownLate;
 bool Fresh=true;            // nothing shown yet
 float Rest=0.f;             // 1: back at the still face
 FGaze Gaze,ShownGaze;       // Rest 1: no target

 static float Keep(float Dt){return std::pow(.8f,Dt/.033f);}
 void Push(const FItem& R,double Clock){
  FWeights D;
  for(int I=0;I<kWeights;I++)D.V[I]=I<R.Count?R.Weight[I]*kScale:0.f;
  const float Dt=R.Time-Time;
  const bool New=!Used||Id!=R.Id||Serial!=R.Serial||Model!=R.Model;
  if(New){
   *this=FTrack{};
   Used=true;Id=R.Id;Serial=R.Serial;Model=R.Model;ChangedAt=Clock;
  }
  SeenAt=Clock;
  for(int K=0;K<3;K++)Gaze.At[K]=R.Look[K];
  for(int K=0;K<2;K++)Gaze.Turn[K]=R.Turn[K]*.25f;
  Gaze.Rest=std::isfinite(R.Look[0]+R.Look[1]+R.Look[2])&&(R.Look[0]||R.Look[1]||R.Look[2])?0.f:1.f;
  if(New||Dt<0.f||Dt>.3f){Live=Late=D;Time=R.Time;ChangedAt=Clock;return;} // no usable pair
  if(Dt<1.e-4f)return;       // no client frame since the last sample
  if(std::memcmp(D.V,Late.V,sizeof D.V)==0){
   // Not drawn yet, or at rest. The time stays, so the next pair is whole.
   if(Dt>.1f){Live=Late;Time=R.Time;}
   return;
  }
  const float K=Keep(Dt),S=1.f/(1.f-K);
  // One step of the client can last longer than the time between samples.
  // All weights read here lie in 0..1 after the rules, so bound the noise.
  for(int I=0;I<kWeights;I++)Live.V[I]=std::max(0.f,std::min(1.f,(D.V[I]-K*Late.V[I])*S));
  Late=D;Time=R.Time;
  Interval+=.25*(std::max(.004,std::min(.2,Clock-ChangedAt))-Interval);
  ChangedAt=Clock;
 }
 // Moves the shown weights towards the newest sample; they reach it when the
 // next one is due. A track without news for a second returns to the still face.
 void Advance(double Clock,float Dt){
  Rest=std::max(0.f,std::min(1.f,Rest+(Clock-SeenAt>1.?Dt:-Dt)*4.f));
  if(Fresh){ShownLive=Live;ShownLate=Late;ShownGaze=Gaze;Fresh=false;return;}
  if(Dt<=0.f)return;
  const double Left=ChangedAt+Interval-Clock;
  const float A=Left<=Dt?1.f:float(Dt/Left);
  for(int I=0;I<kWeights;I++){
   ShownLive.V[I]+=(Live.V[I]-ShownLive.V[I])*A;
   ShownLate.V[I]+=(Late.V[I]-ShownLate.V[I])*A;
  }
  // The target changes with the server, not with the weights: 20 ms.
  const float B=1.f-std::exp(-Dt/.02f);
  if(Gaze.Rest<1.f)for(int K=0;K<3;K++)
   ShownGaze.At[K]=ShownGaze.Rest<1.f?ShownGaze.At[K]+(Gaze.At[K]-ShownGaze.At[K])*B:Gaze.At[K];
  for(int K=0;K<2;K++)ShownGaze.Turn[K]+=(Gaze.Turn[K]-ShownGaze.Turn[K])*B;
  const float To=std::max(Gaze.Rest,Rest),Step=Dt*4.f;
  ShownGaze.Rest+=std::max(-Step,std::min(Step,To-ShownGaze.Rest));
 }
 // True when the face changed enough to be built again.
 bool Show(const FModel& M,FFace& Face) const{
  FWeights A=ShownLive,B=ShownLate;
  if(Rest>0.f){
   // At rest only the neutral weight of each lid is set, not all zero.
   FWeights Still;
   for(const FEye& E:M.Eyes)Still.V[E.Raise[1]]=Still.V[E.Lower[1]]=1.f;
   for(int I=0;I<kWeights;I++){A.V[I]+=(Still.V[I]-A.V[I])*Rest;B.V[I]+=(Still.V[I]-B.V[I])*Rest;}
  }
  float Gap=0.f;
  for(int I=0;I<kWeights;I++)if(M.Used[I])
   Gap=std::max(Gap,std::max(std::fabs(A.V[I]-Face.Live.V[I]),std::fabs(B.V[I]-Face.Late.V[I])));
  if(Gap<1.f/1024.f&&!Face.Turned)return false;
  Face.Live=A;Face.Late=B;Face.Turned=false;
  Face.Live.Lids(M,Face.Lids);Face.Late.Lids(M,Face.Lids);Face.Stale=true;
  return true;
 }
};

struct FTable {
 uint64_t NextStamp=0; // multiple datagrams may share one render clock
 FTrack Tracks[2*kFaces];
 bool HasPacket=false;
 uint32_t LastQ=0,LastMs=0;
 void Clear(){for(FTrack& T:Tracks)T=FTrack{};HasPacket=false;LastQ=LastMs=0;}
 bool Push(const uint8_t* Data,size_t Size,double Clock){
  uint32_t H[4];
  if(!Data||Size<16||std::memcmp(Data,"FW01",4)!=0)return false;
  std::memcpy(H,Data,16);
  if(H[3]>kFaces||Size!=16+size_t(H[3])*sizeof(FItem))return false;
  // Old or repeated; a new Source process starts again from a later time.
  if(HasPacket&&(int32_t(H[2]-LastMs)<0||(H[2]==LastMs&&int32_t(H[1]-LastQ)<=0)))return false;
  if(HasPacket&&int32_t(H[1]-LastQ)<0)Clear();
  HasPacket=true;LastQ=H[1];LastMs=H[2];
  for(uint32_t I=0;I<H[3];I++){
   FItem R;std::memcpy(&R,Data+16+I*sizeof(FItem),sizeof R);
   if(R.Id<=0||R.Count>kWeights||!std::isfinite(R.Time)||R.Time<0.f)continue;
   if(!(std::fabs(R.Look[0])<=1.e6f&&std::fabs(R.Look[1])<=1.e6f&&std::fabs(R.Look[2])<=1.e6f))continue;
   FTrack* Slot=nullptr;
   for(FTrack& T:Tracks)if(T.Used&&T.Id==R.Id&&T.Serial==R.Serial){Slot=&T;break;}
   if(!Slot)for(FTrack& T:Tracks){
    if(!T.Used){Slot=&T;break;}
    if(!Slot||T.Stamp<Slot->Stamp)Slot=&T;
   }
   Slot->Push(R,Clock);Slot->Stamp=++NextStamp;
  }
  return true;
 }
 void Advance(double Clock,float Dt){for(FTrack& T:Tracks)if(T.Used)T.Advance(Clock,Dt);}
 const FTrack* Find(int32_t Id,int32_t Serial,uint32_t Model) const{
  for(const FTrack& T:Tracks)if(T.Used&&T.Id==Id&&T.Serial==Serial&&T.Model==Model)return &T;
  return nullptr;
 }
};

} // namespace AshenFace

#ifndef ASHEN_RIG_HOST
#include "CoreMinimal.h"
#include "Common/UdpSocketBuilder.h"
#include "HAL/PlatformMisc.h"
#include "Components/MeshComponent.h"
#include "Engine/Texture2D.h"
#include "ImageUtils.h"
#include "Materials/MaterialInstanceDynamic.h"
#include "Misc/FileHelper.h"
#include "Misc/Paths.h"
#include "Sockets.h"
#include "SocketSubsystem.h"

// Pictures of the eyes of one model; empty: its eyes stay as imported.
struct FAshenEyes {TArray<TStrongObjectPtr<UTexture2D>> Ball,Iris;};

// Receiver and loader. Game thread only.
class FAshenFaces {
 FSocket* Socket=nullptr;
 bool On=true,EyesOn=true;
 TStrongObjectPtr<UMaterialInterface> EyeMaterial; // Tools/eyes.ue.py
public:
 AshenFace::FTable Table;

 FAshenFaces()=default;
 FAshenFaces(const FAshenFaces&)=delete;
 FAshenFaces& operator=(const FAshenFaces&)=delete;
 ~FAshenFaces(){Close();}

 // False only for a taken port; the characters then keep still faces.
 bool Open(int32 Port=28031){
  Close();
  On=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_FACE"))!=TEXT("0");
  EyesOn=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_EYES"))!=TEXT("0");
  if(EyesOn)EyeMaterial.Reset(LoadObject<UMaterialInterface>(nullptr,TEXT("/Game/AshenEyes/M_AshenEye.M_AshenEye"),nullptr,LOAD_NoWarn));
  EyesOn=EyeMaterial.IsValid();
  if(!On)return true;
  Socket=FUdpSocketBuilder(TEXT("Local-FW01")).AsNonBlocking()
   .BoundToEndpoint(FIPv4Endpoint(FIPv4Address::InternalLoopback,Port))
   .WithReceiveBufferSize(131072).Build();
  return Socket!=nullptr;
 }
 void Close(){
  Table.Clear();
  if(!Socket)return;
  Socket->Close();
  if(ISocketSubsystem* S=ISocketSubsystem::Get(PLATFORM_SOCKETSUBSYSTEM))S->DestroySocket(Socket);
  Socket=nullptr;
 }
 void Drain(bool Use,double Clock){
  if(!Socket)return;
  uint8 Raw[16+AshenFace::kFaces*sizeof(AshenFace::FItem)+1];
  int32 Size=0;
  for(int32 I=0;I<256&&Socket->Recv(Raw,sizeof(Raw),Size)&&Size>0;I++)
   if(Use)Table.Push(Raw,size_t(Size),Clock);
 }
 void Tick(double Clock,float Dt){
  if(!Socket)return;
  Drain(true,Clock);
  Table.Advance(Clock,Dt);
 }
 void Flush(){Drain(false,0.);Table.Clear();}
 // <model>.flex, or <model>.look.flex for the geometry of L00RigLook.
 bool LoadModel(AshenFace::FModel& M,const FString& Rig,bool Look,int32 Vertices) const{
  if(!On&&!EyesOn)return false;
  const FString File=FPaths::GetBaseFilename(Rig,false)+(Look?TEXT(".look.flex"):TEXT(".flex"));
  TArray<uint8> Bytes;
  return FPaths::FileExists(File)&&FFileHelper::LoadFileToArray(Bytes,*File)&&
   M.Parse(Bytes.GetData(),size_t(Bytes.Num()),size_t(Vertices));
 }
 // All or nothing: a model without one of its pictures keeps the old eyes.
 bool LoadEyes(FAshenEyes& Out,const AshenFace::FModel& M,const FString& Rig) const{
  Out=FAshenEyes{};
  if(!EyesOn)return false;
  for(int32 E=0;E<int32(M.Eyes.size());E++){
   auto Load=[&](const TCHAR* Kind){
    const FString File=FString::Printf(TEXT("%s.%s%d.png"),*FPaths::GetBaseFilename(Rig,false),Kind,E);
    return M.Eyes[E].Section>=0&&FPaths::FileExists(File)?FImageUtils::ImportFileAsTexture2D(File):nullptr;
   };
   UTexture2D *Ball=Load(TEXT("eye")),*Iris=Load(TEXT("iris"));
   if(!Ball||!Iris){Out=FAshenEyes{};return false;}
   Out.Ball.Emplace(Ball);Out.Iris.Emplace(Iris);
  }
  return Out.Ball.Num()>0;
 }
 // World: bones of the drawn pose. Origin: component position in Source units.
 void Look(const AshenFace::FModel& M,int32 Id,int32 Serial,uint32 Hash,const FVector& Origin,
           const float* Head,TFunctionRef<const float*(int32)> Bone,AshenFace::FFace& Face,AshenFace::FIris* Out) const{
  using namespace AshenFace;
  Face.Own(Id,Serial,Hash);
  FGaze G;
  if(Socket)if(const FTrack* T=Table.Find(Id,Serial,Hash))G=T->ShownGaze;
  for(int32 K=0;K<3;K++)G.At[K]=float(double(G.At[K])-Origin[K]);
  float Target[3];FLids Lids;
  Aim(Head,G,Target);
  for(size_t E=0;E<M.Eyes.size();E++)Place(M.Eyes[E],Bone(M.Eyes[E].Bone),Target,Out[E],Lids.V[E]);
  Face.Look(Lids);
 }
 // One material per character and eye; the component drops it with its model.
 void Paint(const AshenFace::FModel& M,const FAshenEyes& Eyes,UMeshComponent& C,const AshenFace::FIris* Set) const{
  auto Axis=[](const float* V){return FLinearColor(V[0]/2.54f,-V[1]/2.54f,V[2]/2.54f,V[3]);};
  for(int32 E=0;E<Eyes.Ball.Num();E++){
   const int32 Section=M.Eyes[E].Section;
   UMaterialInstanceDynamic* Mat=Cast<UMaterialInstanceDynamic>(C.GetMaterial(Section));
   if(!Mat||Mat->Parent!=EyeMaterial.Get()){
    Mat=UMaterialInstanceDynamic::Create(EyeMaterial.Get(),&C);
    Mat->SetTextureParameterValue(TEXT("Ball"),Eyes.Ball[E].Get());
    Mat->SetTextureParameterValue(TEXT("Iris"),Eyes.Iris[E].Get());
    Mat->SetScalarParameterValue(TEXT("Glow"),M.Eyes[E].Flags&1?1.f:0.f);
    C.SetMaterial(Section,Mat);
   }
   const AshenFace::FIris& I=Set[E];
   Mat->SetVectorParameterValue(TEXT("IrisU"),Axis(I.U));
   Mat->SetVectorParameterValue(TEXT("IrisV"),Axis(I.V));
   Mat->SetVectorParameterValue(TEXT("Origin"),FLinearColor(I.Origin[0]*2.54f,-I.Origin[1]*2.54f,I.Origin[2]*2.54f));
   Mat->SetVectorParameterValue(TEXT("Up"),FLinearColor(I.Up[0],-I.Up[1],I.Up[2]));
  }
 }
 // True when the mesh of this character needs another upload.
 bool Show(const AshenFace::FModel& M,int32 Id,int32 Serial,uint32 Hash,AshenFace::FFace& Face) const{
  if(!Socket||!M.Has())return false;
  Face.Own(Id,Serial,Hash);
  const AshenFace::FTrack* T=Table.Find(Id,Serial,Hash);
  return T&&T->Show(M,Face);
 }
};
#endif
