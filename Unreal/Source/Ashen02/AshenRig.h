#pragma once

// RIG1 skeletons driven by AN01 (Docs/ANIMACJA.md): load, sample, CPU skinning
// and one ProceduralMesh per rendered character. AshenRigCore is plain C++
// (host-testable with ASHEN_RIG_HOST) and works in Source units and axes.
#include "AshenAnimStream.h"
#include <algorithm>
#include <array>
#include <map>
#include <string>
#include <vector>

namespace AshenRigCore {

struct V3 {float X=0.f,Y=0.f,Z=0.f;};
struct Q4 {float X=0.f,Y=0.f,Z=0.f,W=1.f;};
struct M34 {float M[12]={1,0,0,0, 0,1,0,0, 0,0,1,0};};

inline V3 operator+(V3 A,V3 B){return {A.X+B.X,A.Y+B.Y,A.Z+B.Z};}
inline V3 operator-(V3 A,V3 B){return {A.X-B.X,A.Y-B.Y,A.Z-B.Z};}
inline V3 operator*(V3 A,float S){return {A.X*S,A.Y*S,A.Z*S};}
inline float Dot(V3 A,V3 B){return A.X*B.X+A.Y*B.Y+A.Z*B.Z;}
inline V3 Cross(V3 A,V3 B){return {A.Y*B.Z-A.Z*B.Y,A.Z*B.X-A.X*B.Z,A.X*B.Y-A.Y*B.X};}
inline V3 Unit(V3 A){
 const float L=std::sqrt(Dot(A,A));
 return L>1.e-12f?A*(1.f/L):V3{1.f,0.f,0.f};
}
inline V3 MulDir(const M34& T,V3 V){
 return {T.M[0]*V.X+T.M[1]*V.Y+T.M[2]*V.Z,T.M[4]*V.X+T.M[5]*V.Y+T.M[6]*V.Z,T.M[8]*V.X+T.M[9]*V.Y+T.M[10]*V.Z};
}
inline V3 Origin(const M34& T){return {T.M[3],T.M[7],T.M[11]};}
inline V3 MulPoint(const M34& T,V3 V){return MulDir(T,V)+Origin(T);}
inline M34 Mul(const M34& A,const M34& B){
 M34 O;
 for(int R=0;R<3;R++){
  for(int C=0;C<4;C++)
   O.M[R*4+C]=A.M[R*4]*B.M[C]+A.M[R*4+1]*B.M[4+C]+A.M[R*4+2]*B.M[8+C];
  O.M[R*4+3]+=A.M[R*4+3];
 }
 return O;
}
inline M34 FromPose(V3 P,Q4 Q){
 const float X=Q.X,Y=Q.Y,Z=Q.Z,W=Q.W;
 M34 T;
 T.M[0]=1-2*(Y*Y+Z*Z);T.M[1]=2*(X*Y-Z*W);T.M[2]=2*(X*Z+Y*W);T.M[3]=P.X;
 T.M[4]=2*(X*Y+Z*W);T.M[5]=1-2*(X*X+Z*Z);T.M[6]=2*(Y*Z-X*W);T.M[7]=P.Y;
 T.M[8]=2*(X*Z-Y*W);T.M[9]=2*(Y*Z+X*W);T.M[10]=1-2*(X*X+Y*Y);T.M[11]=P.Z;
 return T;
}
inline Q4 Unit(Q4 Q){
 const float L=std::sqrt(Q.X*Q.X+Q.Y*Q.Y+Q.Z*Q.Z+Q.W*Q.W);
 if(!(L>1.e-12f))return Q4{};
 return {Q.X/L,Q.Y/L,Q.Z/L,Q.W/L};
}
inline Q4 Slerp(Q4 A,Q4 B,float T){
 float C=A.X*B.X+A.Y*B.Y+A.Z*B.Z+A.W*B.W;
 if(C<0.f){B={-B.X,-B.Y,-B.Z,-B.W};C=-C;}
 float Wa=1.f-T,Wb=T;
 if(C<.9995f){
  const float Angle=std::acos(C),S=std::sin(Angle);
  Wa=std::sin((1.f-T)*Angle)/S;Wb=std::sin(T*Angle)/S;
 }
 return Unit(Q4{A.X*Wa+B.X*Wb,A.Y*Wa+B.Y*Wb,A.Z*Wa+B.Z*Wb,A.W*Wa+B.W*Wb});
}

struct FBone {std::string Name;int Parent=-1;M34 PoseToBone;};
struct FVertex {V3 Pos,Normal,Tangent;float U=0,V=0;uint8_t Bone[4]={};float Weight[4]={};bool Flip=false,ExtendSleeve=false,BodyArm=false;};
struct FSection {std::string Material;uint32_t First=0,Count=0;bool BodyArm=false;};
struct FPoint {std::string Name;int Bone=0;M34 Local;};
struct FClip {std::string Name;int Anim=0,Source=0,Frames=0;float Fps=30.f;bool Loop=false;std::vector<float> Data;};
struct FPose {std::vector<V3> Pos;std::vector<Q4> Rot;};
enum : uint32_t {Looping=1,Delta=4,Autoplay=8,Post=16,Realtime=256};
struct FParameter {float Start=0,End=1,Loop=0;};
struct FAxis {int Param=-1,Size=1;float Start=0,End=1;std::vector<float> Keys;};
struct FAutoLayer {int Sequence=-1,Flags=0;float Start=0,Peak=0,Tail=1,End=1;};
struct FSequence {
 int Clip=-1;
 uint32_t Flags=0;
 bool Attack=false,Locomotion=false,Finisher=false;
 float FadeIn=.15f,FadeOut=.15f;
 FAxis Axis[2];
 std::vector<int> Grid;
 std::vector<float> Weights;
 std::vector<FAutoLayer> AutoLayers;
};

struct FRig {
 std::vector<FBone> Bones;
 std::vector<FVertex> Vertices;
 std::vector<uint32_t> Indices; // counter-clockwise around the normal, Source axes
 std::vector<FSection> Sections;
 std::vector<FPoint> Points;
 std::vector<FClip> Clips;
 std::vector<float> Distances;
 FPose Bind;
 std::vector<FParameter> Parameters;
 std::vector<FSequence> Sequences;
 std::vector<int> AutoPlay;
 std::vector<int> RightDigits;

 bool Usable(int Index) const{
  return Index>=0&&size_t(Index)<Sequences.size()&&size_t(Sequences[Index].Clip)<Clips.size();
 }

 int FindBone(const char* Name) const{
  for(size_t I=0;I<Bones.size();I++)if(Bones[I].Name==Name)return int(I);
  return -1;
 }
 const FPoint* FindPoint(const char* Name) const{
  for(const FPoint& P:Points)if(P.Name==Name)return &P;
  return nullptr;
 }
};

struct FReader {
 const uint8_t* Data;size_t Size,At=0;
 bool Read(void* Out,size_t N){
  if(N>Size-At)return false;
  std::memcpy(Out,Data+At,N);At+=N;return true;
 }
 bool Name(std::string& Out,size_t N){
  if(N>Size-At)return false;
  const char* P=reinterpret_cast<const char*>(Data+At);
  size_t L=0;while(L<N&&P[L])L++;
  Out.assign(P,L);At+=N;return true;
 }
};

inline bool Finite(const float* F,size_t N){
 for(size_t I=0;I<N;I++)if(!std::isfinite(F[I]))return false;
 return true;
}

// Tangents from the bind-pose UVs, and winding made consistent with normals.
inline void FinishMesh(FRig& Rig){
 std::vector<V3> Bitangent(Rig.Vertices.size());
 for(size_t I=0;I+2<Rig.Indices.size();I+=3){
  uint32_t* Tri=&Rig.Indices[I];
  const FVertex &A=Rig.Vertices[Tri[0]],&B=Rig.Vertices[Tri[1]],&C=Rig.Vertices[Tri[2]];
  const V3 E1=B.Pos-A.Pos,E2=C.Pos-A.Pos;
  const float U1=B.U-A.U,V1=B.V-A.V,U2=C.U-A.U,V2=C.V-A.V;
  const float Det=U1*V2-U2*V1;
  if(std::fabs(Det)>1.e-12f){
   const V3 T=(E1*V2-E2*V1)*(1.f/Det),Bt=(E2*U1-E1*U2)*(1.f/Det);
   for(int K=0;K<3;K++){
    Rig.Vertices[Tri[K]].Tangent=Rig.Vertices[Tri[K]].Tangent+Unit(T);
    Bitangent[Tri[K]]=Bitangent[Tri[K]]+Unit(Bt);
   }
  }
  if(Dot(Cross(E1,E2),A.Normal+B.Normal+C.Normal)<0.f){
   const uint32_t Swap=Tri[1];Tri[1]=Tri[2];Tri[2]=Swap;
  }
 }
 for(size_t I=0;I<Rig.Vertices.size();I++){
  FVertex& V=Rig.Vertices[I];
  const V3 N=Unit(V.Normal);
  V3 T=V.Tangent-N*Dot(N,V.Tangent);
  if(Dot(T,T)<1.e-10f)T=Cross(N,std::fabs(N.Z)<.9f?V3{0,0,1}:V3{0,1,0});
  V.Normal=N;V.Tangent=Unit(T);
  // UE axes mirror Y, which negates this triple product.
  V.Flip=Dot(Cross(N,V.Tangent),Bitangent[I])>0.f;
 }
}

inline bool Parse(const uint8_t* Data,size_t Size,FRig& Rig,const char*& Error){
 Rig=FRig{};
 FReader In{Data,Size};
 char Magic[4];uint32_t H[7];
 Error="header";
 if(!Data||!In.Read(Magic,4)||std::memcmp(Magic,"RIG1",4)!=0||!In.Read(H,sizeof(H))||H[0]!=1)return false;
 const uint32_t Nb=H[1],Nv=H[2],Ni=H[3],Ns=H[4],Np=H[5],Nc=H[6];
 Error="counts";
 if(!Nb||Nb>256||!Nv||Nv>400000||!Ni||Ni%3||Ni>1800000||!Ns||Ns>64||Np>64||Nc>8192)return false;
 if(uint64_t(Nb)*84+uint64_t(Nv)*52+uint64_t(Ni)*4+uint64_t(Ns)*72+uint64_t(Np)*84+uint64_t(Nc)*92>Size-In.At)return false;
 Error="bone";
 Rig.Bones.resize(Nb);
 for(uint32_t I=0;I<Nb;I++){
  FBone& B=Rig.Bones[I];int32_t Parent;
  if(!In.Name(B.Name,32)||!In.Read(&Parent,4)||!In.Read(B.PoseToBone.M,48))return false;
  if(Parent<-1||Parent>=int32_t(I)||!Finite(B.PoseToBone.M,12))return false;
  B.Parent=Parent;
 }
 Error="vertex";
 Rig.Vertices.resize(Nv);
 for(FVertex& V:Rig.Vertices){
  float F[8];
  if(!In.Read(F,32)||!In.Read(V.Bone,4)||!In.Read(V.Weight,16)||!Finite(F,8)||!Finite(V.Weight,4))return false;
  V.Pos={F[0],F[1],F[2]};V.Normal={F[3],F[4],F[5]};V.U=F[6];V.V=F[7];
  float Sum=0.f;
  for(int K=0;K<4;K++){
   if(V.Weight[K]<0.f)return false;
   if(V.Weight[K]==0.f)V.Bone[K]=0;
   else if(V.Bone[K]>=Nb)return false;
   Sum+=V.Weight[K];
  }
  if(Sum<.5f||Sum>1.5f)return false;
  for(float& W:V.Weight)W/=Sum;
 }
 Error="index";
 Rig.Indices.resize(Ni);
 if(!In.Read(Rig.Indices.data(),size_t(Ni)*4))return false;
 for(uint32_t I:Rig.Indices)if(I>=Nv)return false;
 Error="section";
 Rig.Sections.resize(Ns);
 for(FSection& S:Rig.Sections){
  if(!In.Name(S.Material,64)||!In.Read(&S.First,4)||!In.Read(&S.Count,4))return false;
  if(S.Count%3||S.First%3||uint64_t(S.First)+S.Count>Ni)return false;
 }
 Error="point";
 Rig.Points.resize(Np);
 for(FPoint& P:Rig.Points){
  int32_t Bone;
  if(!In.Name(P.Name,32)||!In.Read(&Bone,4)||!In.Read(P.Local.M,48))return false;
  if(Bone<0||Bone>=int32_t(Nb)||!Finite(P.Local.M,12))return false;
  P.Bone=Bone;
 }
 Error="clip";
 Rig.Clips.resize(Nc);
 for(FClip& C:Rig.Clips){
  int32_t Anim;uint32_t Frames,Flags,Source;uint64_t Offset;
  if(!In.Name(C.Name,64)||!In.Read(&Anim,4)||!In.Read(&C.Fps,4)||!In.Read(&Frames,4)||
     !In.Read(&Flags,4)||!In.Read(&Source,4)||!In.Read(&Offset,8))return false;
  const uint64_t Bytes=uint64_t(Frames)*Nb*28;
  if(!Frames||Frames>100000||!std::isfinite(C.Fps)||Offset>Size||Bytes>Size-Offset)return false;
  if(!(C.Fps>0.f))C.Fps=30.f;
  C.Anim=Anim;C.Source=int(Source);C.Frames=int(Frames);C.Loop=(Flags&1u)!=0;
  C.Data.resize(size_t(Bytes/4));
  std::memcpy(C.Data.data(),Data+Offset,size_t(Bytes));
  if(!Finite(C.Data.data(),C.Data.size()))return false;
 }
 FinishMesh(Rig);
 Error=nullptr;
 return true;
}

// Count geometric edges across material and UV splits. After the body mask,
// the upper rim is above the root; the lower edge overlaps the trousers.
// On first_basic extend the cloth itself, replacing the short facing at
// the shoulder. Extending the inside edge would expose its dark lining.
inline int CloseFirstPersonMesh(FRig& Rig,bool Body,bool RopeSleeves=false){
 const char* Material=Body?"player_leather_1":"player_leather_2";
 const auto Section=std::find_if(Rig.Sections.begin(),Rig.Sections.end(),
  [Material](const FSection& S){return S.Material==Material;});
 if(Section==Rig.Sections.end())return 0;
 using FKey=std::array<int,3>;
 std::map<FKey,uint32_t> Canonical;
 std::vector<uint32_t> Weld;
 for(const auto& V:Rig.Vertices){
  FKey K{int(std::round(V.Pos.X*1000)),int(std::round(V.Pos.Y*1000)),int(std::round(V.Pos.Z*1000))};
  Weld.push_back(Canonical.emplace(K,uint32_t(Weld.size())).first->second);
 }
 struct FEdge {uint32_t A=0,B=0,Count=0;};
 std::map<std::pair<uint32_t,uint32_t>,FEdge> Edges;
 for(size_t I=Section->First;I<Section->First+Section->Count;I+=3)for(int J=0;J<3;J++){
  const uint32_t A=Rig.Indices[I+J],B=Rig.Indices[I+(J+1)%3];
  auto& E=Edges[std::minmax(Weld[A],Weld[B])];
  E.A=A;E.B=B;++E.Count;
 }
 std::vector<uint32_t> Extra;
 const int Spine=Rig.FindBone("SK_Spine_2");
 if(Body&&Spine<0)return 0;
 const uint32_t Center=uint32_t(Rig.Vertices.size());
 V3 Sum{};
 auto Extend=[&](uint32_t I){
  FVertex V=Rig.Vertices[I];
  V.ExtendSleeve=true;V.U+=RopeSleeves?1.05f:-.42f;
  Rig.Vertices.push_back(V);
  return uint32_t(Rig.Vertices.size()-1);
 };
 for(const auto& Pair:Edges){
  const FEdge& E=Pair.second;
  if(E.Count!=1)continue;
  const V3 A=Rig.Vertices[E.A].Pos;
  if(Body){
   if(A.Z<45.f)continue;
   Sum=Sum+A;
   Extra.insert(Extra.end(),{E.B,E.A,Center});
  }else{
   // Extend the lip away from the viewer *after* skinning. The original
   // vertices (including all fingers and the weapon attachment) stay put.
   if(std::fabs(A.X)>(RopeSleeves?12.f:10.f))continue; // wrist openings meet the gloves
   const uint32_t C=Extend(E.A),D=Extend(E.B);
   Extra.insert(Extra.end(),{E.B,E.A,C,E.B,C,D});
  }
 }
 if(Extra.empty())return 0;
 if(Body){
  FVertex V;
  V.Pos=Sum*(3.f/float(Extra.size()))+V3{0,0,2};
  V.Bone[0]=uint8_t(Spine);V.Weight[0]=1;
  V.Normal={0,0,1};V.Tangent={1,0,0};V.U=.3f;V.V=.12f;
  Rig.Vertices.push_back(V);
 }
 const uint32_t At=Section->First+Section->Count;
 Rig.Indices.insert(Rig.Indices.begin()+At,Extra.begin(),Extra.end());
 Section->Count+=uint32_t(Extra.size());
 for(auto& Next:Rig.Sections)if(Next.First>=At)Next.First+=uint32_t(Extra.size());
 if(!Body&&!RopeSleeves){
  for(auto& Facing:Rig.Sections)if(Facing.Material=="player_leather_1"){
   Rig.Indices.erase(Rig.Indices.begin()+Facing.First,Rig.Indices.begin()+Facing.First+Facing.Count);
   for(auto& Next:Rig.Sections)if(Next.First>Facing.First)Next.First-=Facing.Count;
   Facing.Count=0;
   break;
  }
 }
 return int(Extra.size()/3);
}

// Inverse of a rotation + translation.
inline M34 InvertRigid(const M34& T){
 M34 O;
 for(int R=0;R<3;R++){
  for(int C=0;C<3;C++)O.M[R*4+C]=T.M[C*4+R];
  O.M[R*4+3]=-(T.M[R]*T.M[3]+T.M[4+R]*T.M[7]+T.M[8+R]*T.M[11]);
 }
 return O;
}

// Local pose at Phase 0..1 (Source maps cycle to frame = cycle*(frames-1)).
inline void Sample(const FRig& Rig,const FClip& Clip,float Phase,FPose& Out){
 const size_t Nb=Rig.Bones.size();
 Out.Pos.resize(Nb);Out.Rot.resize(Nb);
 const float At=std::fmin(std::fmax(Phase,0.f),1.f)*float(Clip.Frames-1);
 const int A=int(At),B=A+1<Clip.Frames?A+1:A;
 const float T=At-float(A);
 for(size_t I=0;I<Nb;I++){
  const float* Fa=&Clip.Data[(size_t(A)*Nb+I)*7];
  const float* Fb=&Clip.Data[(size_t(B)*Nb+I)*7];
  Out.Pos[I]=V3{Fa[0],Fa[1],Fa[2]}*(1.f-T)+V3{Fb[0],Fb[1],Fb[2]}*T;
  Out.Rot[I]=Slerp(Unit(Q4{Fa[3],Fa[4],Fa[5],Fa[6]}),Unit(Q4{Fb[3],Fb[4],Fb[5],Fb[6]}),T);
 }
}

// Target = lerp(From, Target, Alpha), bone local space.
inline void BlendFrom(const FPose& From,FPose& Target,float Alpha){
 if(From.Pos.size()!=Target.Pos.size())return;
 for(size_t I=0;I<Target.Pos.size();I++){
  Target.Pos[I]=From.Pos[I]*(1.f-Alpha)+Target.Pos[I]*Alpha;
  Target.Rot[I]=Slerp(From.Rot[I],Target.Rot[I],Alpha);
 }
}

// World = bone matrices in model space, Skin = World * poseToBone.
inline void BuildMatrices(const FRig& Rig,const FPose& Pose,std::vector<M34>& World,std::vector<M34>& Skin){
 const size_t Nb=Rig.Bones.size();
 World.resize(Nb);Skin.resize(Nb);
 for(size_t I=0;I<Nb;I++){
  const M34 Local=FromPose(Pose.Pos[I],Pose.Rot[I]);
  const int Parent=Rig.Bones[I].Parent;
  World[I]=Parent>=0?Mul(World[size_t(Parent)],Local):Local;
  Skin[I]=Mul(World[I],Rig.Bones[I].PoseToBone);
 }
}

inline void SkinVertex(const FVertex& V,const M34* Skin,V3& Pos,V3& Normal,V3& Tangent){
 M34 T;for(float& F:T.M)F=0.f;
 for(int K=0;K<4;K++){
  const float W=V.Weight[K];
  if(W==0.f)continue;
  const float* S=Skin[V.Bone[K]].M;
  for(int J=0;J<12;J++)T.M[J]+=S[J]*W;
 }
 Pos=MulPoint(T,V.Pos);Normal=MulDir(T,V.Normal);Tangent=MulDir(T,V.Tangent);
}

// Model space -> camera space (X forward, Y left, Z up), as Tools/firstperson.py.
// bone: the camera is SK_Camera_Eyes (bone axes X forward, Y down, Z left).
// delta: the model origin is the camera at rest and the camera then follows
// the bone fully: point = rest * inverse(pose) * point.
struct FView {
 bool Bone=true;
 M34 Eye,Rest;
 // Rotation of the eye pose undone: the direction on the bone's own axes.
 V3 Local(V3 D) const{
  return {Eye.M[0]*D.X+Eye.M[4]*D.Y+Eye.M[8]*D.Z,
          Eye.M[1]*D.X+Eye.M[5]*D.Y+Eye.M[9]*D.Z,
          Eye.M[2]*D.X+Eye.M[6]*D.Y+Eye.M[10]*D.Z};
 }
 V3 Dir(V3 D) const{
  const V3 A=Local(D);
  return Bone?V3{A.X,A.Z,-A.Y}:MulDir(Rest,A);
 }
 V3 Point(V3 P) const{
  const V3 A=Local(P-Origin(Eye));
  return Bone?V3{A.X,A.Z,-A.Y}:MulPoint(Rest,A);
 }
};

// Local animation time, in cycles of the current sequence.
struct FPlayback {
 bool Started=false;
 int Sequence=-1,Parity=0;
 float Phase=0.f,AnchorCycle=0.f;
 double AnchorClock=0.;

 // True when the pose must be cross-faded (new sequence, restart or a large
 // cycle jump). CyclesPerSecond is the clip rate at playback rate 1.
 bool Advance(int Seq,int NewParity,bool Reliable,float Cycle,float Rate,float CyclesPerSecond,
              bool Loop,double Clock,float Dt,bool Moving=false){
  Cycle=std::fmin(std::fmax(Cycle,0.f),1.f);
  if(!Started||Seq!=Sequence||NewParity!=Parity){
   Started=true;Sequence=Seq;Parity=NewParity;
   Phase=Reliable?Cycle:(Rate<0.f?1.f:0.f);
   AnchorCycle=Cycle;AnchorClock=Clock;
   return true;
  }
  const float Speed=Rate*CyclesPerSecond;
  const float Step=Speed*Dt;
  Phase+=Step;
  if(Reliable){
   if(std::fabs(Cycle-AnchorCycle)>1.e-5f){AnchorCycle=Cycle;AnchorClock=Clock;}
   // Source may refresh the cycle slower than packets arrive: extrapolate
   // from the last change, but not for long.
   const float Age=float(std::fmin(std::fmax(Clock-AnchorClock,0.),.25));
   const float Target=AnchorCycle+Speed*Age;
   float Err=Loop?Target-Phase:std::fmin(std::fmax(Target,0.f),1.f)-std::fmin(std::fmax(Phase,0.f),1.f);
   if(Loop)Err-=std::floor(Err+.5f);
   if(!Moving&&std::fabs(Err)>.3f&&Dt>0.f){
    Phase=Loop?Target-std::floor(Target):std::fmin(std::fmax(Target,0.f),1.f);
    return true;
   }
   float Fix=Err*(1.f-std::exp(-Dt/.12f));
   // A one-shot never runs backwards because of a correction.
   if(Moving)Fix=std::clamp(Fix,-.35f*std::fabs(Step),.35f*std::fabs(Step));
   else if(!Loop&&Step*(Step+Fix)<0.f)Fix=-Step;
   Phase+=Fix;
  }
  Phase=Loop?Phase-std::floor(Phase):std::fmin(std::fmax(Phase,0.f),1.f);
  return false;
 }
};

inline float Saturate(float T){return std::clamp(T,0.f,1.f);}
inline float Smooth(float T){T=Saturate(T);return T*T*(3.f-2.f*T);}
inline Q4 Product(Q4 A,Q4 B){
 const V3 U{A.X,A.Y,A.Z},V{B.X,B.Y,B.Z};
 const V3 X=U*B.W+V*A.W+Cross(U,V);
 return Unit(Q4{X.X,X.Y,X.Z,A.W*B.W-Dot(U,V)});
}

// QAngle in Source axes: yaw around Z, pitch around Y, roll around X.
inline Q4 Angles(float Pitch,float Yaw,float Roll){
 constexpr float Rad=.00872664626f;
 Pitch*=Rad;Yaw*=Rad;Roll*=Rad;
 return Product(Product({0,0,std::sin(Yaw),std::cos(Yaw)},{0,std::sin(Pitch),0,std::cos(Pitch)}),
                {std::sin(Roll),0,0,std::cos(Roll)});
}
inline void PlaceRoot(const FRig& Rig,FPose& Pose,V3 Offset,Q4 Rotation){
 const M34 Loc=FromPose(Offset,Rotation);
 for(size_t I=0;I<Rig.Bones.size();++I)if(Rig.Bones[I].Parent<0){
  Pose.Pos[I]=MulPoint(Loc,Pose.Pos[I]);
  Pose.Rot[I]=Product(Rotation,Pose.Rot[I]);
 }
}

// RG01 is sparse and unordered. Convert its world-space bones into locals
// against the *current* physical parents. Fingers etc. keep the last locals.
inline bool PhysicsPose(const FRig& Rig,const AshenAnim::FRagdoll& R,V3 Anchor,FPose& Pose){
 const AshenAnim::FRagBone* ByBone[256]={};
 if(Rig.Bones.size()>256||Pose.Pos.size()!=Rig.Bones.size())return false;
 for(uint32_t I=0;I<R.H.Count;++I){
  const auto& B=R.Bones[I];
  if(size_t(B.Bone)>=Rig.Bones.size())return false;
  ByBone[B.Bone]=&B;
 }
 M34 Global[256];
 Q4 Rotation[256];
 for(size_t I=0;I<Rig.Bones.size();++I){
  const int Parent=Rig.Bones[I].Parent;
  if(const auto* B=ByBone[I]){
   V3 P=V3{B->Pos[0],B->Pos[1],B->Pos[2]}-Anchor;
   Rotation[I]=Angles(B->Rot[0],B->Rot[1],B->Rot[2]);
   Global[I]=FromPose(P,Rotation[I]);
   if(Parent>=0){
    const Q4 Q=Rotation[Parent];
    Pose.Pos[I]=MulPoint(InvertRigid(Global[Parent]),P);
    Pose.Rot[I]=Product({-Q.X,-Q.Y,-Q.Z,Q.W},Rotation[I]);
   }else{Pose.Pos[I]=P;Pose.Rot[I]=Rotation[I];}
  }else{
   const M34 Local=FromPose(Pose.Pos[I],Pose.Rot[I]);
   Global[I]=Parent>=0?Mul(Global[Parent],Local):Local;
   Rotation[I]=Parent>=0?Product(Rotation[Parent],Pose.Rot[I]):Pose.Rot[I];
  }
 }
 return true;
}

// Pose parameters on the wire are normalized over the *model*, not the
// sequence. Pose keys may be unevenly spaced and in descending order.
inline float Coordinate(const FRig& Rig,const FAxis& A,const float* Params){
 if(A.Size<=1)return 0.f;
 if(!Params||A.Param<0||A.Param>=24||size_t(A.Param)>=Rig.Parameters.size()||A.Start==A.End)
  return float(A.Size/2);
 const FParameter& P=Rig.Parameters[A.Param];
 float Value=P.Start+(P.End-P.Start)*Params[A.Param];
 if(P.Loop>0.f){
  const float Mid=(P.Start+P.End)*.5f;
  Value-=P.Loop*std::floor((Value-Mid)/P.Loop+.5f);
 }
 if(A.Keys.size()==size_t(A.Size)){
  int I=0;
  while(I+2<A.Size&&(Value-A.Keys[I+1])*(A.End-A.Start)>0.f)++I;
  const float Span=A.Keys[I+1]-A.Keys[I];
  if(Span!=0.f)return float(I)+Saturate((Value-A.Keys[I])/Span);
 }
 return Saturate((Value-A.Start)/(A.End-A.Start))*float(A.Size-1);
}

struct FGrid {
 int Clip[4]={};
 float X=0,Y=0;
 FGrid(const FRig& Rig,const FSequence& S,const float* Params){
  Clip[0]=S.Clip;
  const int Nx=S.Axis[0].Size,Ny=S.Axis[1].Size;
  if(!Params||S.Grid.size()<=1||S.Grid.size()!=size_t(Nx)*size_t(Ny))return;
  const float U=Coordinate(Rig,S.Axis[0],Params),V=Coordinate(Rig,S.Axis[1],Params);
  const int I=int(U),J=int(V);
  X=U-I;Y=V-J;
  for(int K=0;K<4;K++){
   const int Col=std::min(I+(K&1),Nx-1),Row=std::min(J+(K>>1),Ny-1);
   Clip[K]=S.Grid[Row*Nx+Col];
  }
 }
 float Speed(const FRig& Rig) const{
  auto Cps=[&](int K){
   const FClip& C=Rig.Clips[Clip[K]];
   return C.Frames>1?C.Fps/float(C.Frames-1):0.f;
  };
  if(X==0&&Y==0)return Cps(0);
  return (Cps(0)*(1-X)+Cps(1)*X)*(1-Y)+(Cps(2)*(1-X)+Cps(3)*X)*Y;
 }
 void Evaluate(const FRig& Rig,float Phase,FPose& Out,FPose& Row,FPose& Temp) const{
  auto ReadRow=[&](int K,FPose& To){
   Sample(Rig,Rig.Clips[Clip[K]],Phase,To);
   if(X>0.f){
    Sample(Rig,Rig.Clips[Clip[K+1]],Phase,Temp);
    BlendFrom(Temp,To,1.f-X);
   }
  };
  ReadRow(0,Out);
  if(Y>0.f){ReadRow(2,Row);BlendFrom(Row,Out,1.f-Y);}
 }
};

inline void Accumulate(FPose& Base,const FPose& Layer,const FSequence& S,float Weight){
 if(!(Weight>0.f))return;
 for(size_t I=0;I<Base.Pos.size();++I){
  const float W=Saturate(Weight*(I<S.Weights.size()?S.Weights[I]:1.f));
  if(W<=0.f)continue;
  if(S.Flags&Delta){
   Base.Pos[I]=Base.Pos[I]+Layer.Pos[I]*W;
   const Q4 D=W==1.f?Layer.Rot[I]:Slerp(Q4{},Layer.Rot[I],W);
   Base.Rot[I]=(S.Flags&Post)?Product(Base.Rot[I],D):Product(D,Base.Rot[I]);
  }else if(W==1.f){
   Base.Pos[I]=Layer.Pos[I];Base.Rot[I]=Layer.Rot[I];
  }else{
   Base.Pos[I]=Base.Pos[I]*(1.f-W)+Layer.Pos[I]*W;
   Base.Rot[I]=Slerp(Base.Rot[I],Layer.Rot[I],W);
  }
 }
}

// One instance per entity/serial. Keep the cross-fade of the base independent
// of the overlays: a new attack uses its transmitted weight on the first frame.
struct FMixer {
 struct FOverlay {
  FPlayback Play;
  int Order=0;
  float Weight=0,FadeAge=0,FadeTime=0;
  float PriorPhase=0,Correction=1;
  bool Present=false;
 };
 FPlayback Play;
 FPose Base,From,Pose,Local,Row,Temp,Prior;
 std::vector<FOverlay> Layers;
 float BlendAt=0,BlendFor=0;

 // Embedded MDL layers in these models are cycle driven, one level deep.
 // Some parent sequences have a zero mask and delegate the whole pose.
 void Apply(const FRig& Rig,const FSequence& S,const FGrid& Grid,const float* Params,
            FPose& Out,float Phase,float Weight,double Clock,const FOverlay* Overlay=nullptr){
  if(Weight<=0.f)return;
  Grid.Evaluate(Rig,Phase,Local,Row,Temp);
  if(Overlay&&Overlay->Correction<1.f){
   Grid.Evaluate(Rig,Overlay->PriorPhase,Prior,Row,Temp);
   BlendFrom(Prior,Local,Smooth(Overlay->Correction));
  }
  Accumulate(Out,Local,S,Weight);
  for(const FAutoLayer& A:S.AutoLayers){
   if(!Rig.Usable(A.Sequence))continue;
   float T=Phase,W=Weight;
   if(A.Start!=A.End){
    if(T<A.Start||T>=A.End)continue;
    float Scale=1.f;
    if(T<A.Peak)Scale=(T-A.Start)/(A.Peak-A.Start);
    else if(T>A.Tail)Scale=(A.End-T)/(A.End-A.Tail);
    if((A.Flags&0x40)&&T>A.Tail)W=Scale*Weight/(1.f-Weight+Scale*Weight); // XFADE
    else if(A.Flags&0x200)W=Scale; // NOBLEND
    else W*=Scale;
    T=(T-A.Start)/(A.End-A.Start);
   }
   const FSequence& Child=Rig.Sequences[A.Sequence];
   const FGrid ChildGrid(Rig,Child,Params);
   if(Child.Flags&Realtime)T=float(std::fmod(Clock*ChildGrid.Speed(Rig),1.));
   ChildGrid.Evaluate(Rig,T,Local,Row,Temp);
   Accumulate(Out,Local,Child,W);
  }
 }
 void Update(const FRig& Rig,const AshenAnim::FTrack& Track,double Clock,float Dt,
             float BlendSeconds=.15f,float AttackSeconds=.07f,bool UnarmedIdle=false,float Travel=-1.f){
  const AshenAnim::FRecord& R=Track.R;
  const float* Params=Track.HasParams?Track.Params.Param:nullptr;
  const FSequence& S=Rig.Sequences[R.Sequence];
  const FGrid Grid(Rig,S,Params);
  const int Prev=Play.Sequence;
  float Rate=R.Rate,Speed=Grid.Speed(Rig);
  bool Moving=false;
  if(Travel>=0.f&&Dt>0.f&&S.Locomotion&&(S.Flags&Looping)&&Rig.Distances.size()==Rig.Clips.size()){
   auto D=[&](int K){return Rig.Distances[Grid.Clip[K]];};
   const float Stride=((1-Grid.X)*D(0)+Grid.X*D(1))*(1-Grid.Y)+((1-Grid.X)*D(2)+Grid.X*D(3))*Grid.Y;
   if(Stride>5.f){
    Moving=true;
    Rate=R.Rate<0.f?-1.f:1.f;
    Speed=std::min(Travel/(Dt*Stride),4.f);
   }
  }
  if(Play.Advance(R.Sequence,R.Parity,(R.Flags&AshenAnim::kCycleReliable)!=0,R.Cycle,Rate,
                  Speed,(S.Flags&Looping)!=0,Clock,Dt,Moving)&&Prev>=0){
   From=Base;BlendAt=0;
   const float Hint=std::min(S.FadeIn,Rig.Sequences[Prev].FadeOut);
   BlendFor=std::min(S.Attack?std::min(AttackSeconds,.035f):BlendSeconds,std::max(.04f,Hint));
  }
  if(Rig.Bind.Pos.size()==Rig.Bones.size()){
   Base=Rig.Bind;
   Apply(Rig,S,Grid,Params,Base,Play.Phase,1.f,Clock);
   // first_basic idle01 reverses the local axes of the right phalanges.
   // Use neutral digits underneath partial unarmed layers, never on a sword.
   if(UnarmedIdle)for(int I:Rig.RightDigits){
    Base.Pos[I]=Rig.Bind.Pos[I];Base.Rot[I]=Rig.Bind.Rot[I];
   }
  }else Grid.Evaluate(Rig,Play.Phase,Base,Row,Temp); // legacy manifest
  if(BlendAt<BlendFor){
   BlendAt+=Dt;
   if(BlendAt<BlendFor)BlendFrom(From,Base,Smooth(BlendAt/BlendFor));
  }
  Pose=Base;
  for(FOverlay& O:Layers)O.Present=false;
  for(const AshenAnim::FLayer& L:Track.Layers){
   if(!Rig.Usable(L.Sequence))continue;
   // Source can compact orders when another layer is removed.
   FOverlay* Match=nullptr;
   for(FOverlay& O:Layers)if(!O.Present&&O.Play.Sequence==L.Sequence){
    Match=&O;if(O.Order==L.Order)break;
   }
   if(!Match){Layers.emplace_back();Match=&Layers.back();}
   FOverlay& O=*Match;
   O.Present=true;O.Order=L.Order;O.Weight=L.Weight;O.FadeTime=0;
   const FSequence& Seq=Rig.Sequences[L.Sequence];
   const bool Finished=(L.Flags&AshenAnim::kLayerFinished)!=0;
   const bool Loop=!Finished&&((L.Flags&AshenAnim::kLayerLoop)||(Seq.Flags&Looping));
   const float Before=O.Play.Phase;
   const bool Started=O.Play.Started;
   // Ordinary drift (including loop wraps) is corrected by Advance. On a
   // large resync of an existing layer, blend poses across the discontinuity.
   if(O.Play.Advance(L.Sequence,0,(L.Flags&AshenAnim::kLayerReliable)!=0,L.Cycle,Finished?0.f:L.Rate,
                     FGrid(Rig,Seq,Params).Speed(Rig),Loop,Clock,Dt)&&Started){
    O.PriorPhase=Before;O.Correction=0;
   }
   // Match the server contact frame; extrapolate between distinct samples.
   if(Seq.Finisher&&(L.Flags&AshenAnim::kLayerReliable)&&O.Play.AnchorClock==Clock)O.Play.Phase=L.Cycle;
   O.Correction=std::min(1.f,O.Correction+Dt/.035f);
  }
  // Compacting orders must never put an outgoing layer above a new blow.
  std::sort(Layers.begin(),Layers.end(),[](const FOverlay& A,const FOverlay& B){
   return A.Present==B.Present?A.Order<B.Order:A.Present<B.Present;
  });
  for(FOverlay& O:Layers){
   const FSequence& Seq=Rig.Sequences[O.Play.Sequence];
   float W=O.Weight;
   if(!O.Present){
    if(O.FadeTime==0.f){O.FadeAge=0;O.FadeTime=std::clamp(Seq.FadeOut,.04f,.09f);}
    else O.FadeAge+=Dt;
    W*=1.f-Smooth(O.FadeAge/O.FadeTime);
   }
   Apply(Rig,Seq,FGrid(Rig,Seq,Params),Params,Pose,O.Play.Phase,W,Clock,&O);
  }
  Layers.erase(std::remove_if(Layers.begin(),Layers.end(),[](const FOverlay& O){
   return O.Weight<=0||(!O.Present&&O.FadeAge>=O.FadeTime);
  }),Layers.end());
  // AP01 is required for the model's automatic grip/head/body poses.
  if(Params)for(int Index:Rig.AutoPlay){
   const FSequence& Seq=Rig.Sequences[Index];
   const FGrid AutoGrid(Rig,Seq,Params);
   Apply(Rig,Seq,AutoGrid,Params,Pose,float(std::fmod(Clock*AutoGrid.Speed(Rig),1.)),1.f,Clock);
  }
 }
};

} // namespace AshenRigCore

#ifndef ASHEN_RIG_HOST
#include "CoreMinimal.h"
#include "Async/ParallelFor.h"
#include "Dom/JsonObject.h"
#include "Engine/World.h"
#include "GameFramework/Actor.h"
#include "Materials/MaterialInterface.h"
#include "Materials/MaterialInstanceDynamic.h"
#include "Engine/Texture2D.h"
#include "ImageUtils.h"
#include "Misc/FileHelper.h"
#include "Misc/Paths.h"
#include "ProceduralMeshComponent.h"
#include "Serialization/JsonReader.h"
#include "Serialization/JsonSerializer.h"
#include "UObject/StrongObjectPtr.h"

enum class EAshenHandsMode : uint8 {Bone,Delta};

struct FAshenRigOptions {
 EAshenHandsMode HandsMode=EAshenHandsMode::Delta;
 // Source-style FOV (horizontal at 4:3) of the view model (viewmodel_fov);
 // 0 = world FOV.
 float WeaponFovDeg=85.f;
 float BlendSeconds=.15f,AttackBlendSeconds=.07f;
 // Running time without a record before the character falls back.
 float StaleSeconds=.5f;
 // false: a model with an unmapped section material stays inactive.
 bool bAllowDefaultMaterial=false;
};

class FAshenRig {
 struct FModel {
  FString Path;
  uint32 Hash=0,RagBase=0;
  bool Fragment=false;
  AshenRigCore::FRig Rig;
  TArray<FString> Labels;
  int32 Eye=-1;
  AshenRigCore::M34 RestEye;
  TArray<FString> SectionNames;
  int32 Missing=INDEX_NONE; // first section without a mapped material
 };
 struct FSectionBuffer {
  bool Created=false,Visible=false;
  TArray<int32> Source; // rig vertex of each section vertex
  TArray<int32> Triangles;
  TArray<FVector> Positions,Normals;
  TArray<FVector2D> Uv;
  TArray<FProcMeshTangent> Tangents;
 };
 struct FMesh {
  TWeakObjectPtr<AActor> Actor;
  TWeakObjectPtr<UProceduralMeshComponent> Component;
  TArray<FSectionBuffer> Sections;
  int32 Model=-1;
  bool Shown=false;

  void Hide(){
   if(Shown)if(UProceduralMeshComponent* C=Component.Get())C->SetVisibility(false);
   Shown=false;
  }
  void Show(){
   if(!Shown)if(UProceduralMeshComponent* C=Component.Get())C->SetVisibility(true);
   Shown=true;
  }
 };
 struct FNpcState {
  int32 Prop=0,PropSerial=0;
  bool Dead=false,Physics=false,Archer=false;
  double LastRag=-1.,SampleAt=-1.,DeathAt=-1.,LastHit=-1.;
  AshenAnim::FRecord LastLive{};
  FVector DeadFeet=FVector::ZeroVector;
  float ReturnAge=1.f,FallAge=0,SampleDt=0;
  FVector Start=FVector::ZeroVector,Target=FVector::ZeroVector;
  AshenRigCore::Q4 StartRot,TargetRot,Rotation;
  AshenRigCore::V3 Anchor;
  AshenRigCore::FPose Final,From,Rest;
 };
 struct FCharacter {
  bool Used=false,Placed=false,Active=false;
  int32 Id=-1,Serial=-1,Model=-1,LoggedSequence=-1;
  AshenRigCore::FMixer Mixer;
  std::vector<AshenRigCore::M34> World,Skin;
  FVector Location=FVector::ZeroVector;
  FMesh Mesh,Blade,Quiver;
  FNpcState State;
  int32 HitSequence=-1,HitParity=0;float HitCycle=0.f;bool DeathSeen=false;

  void Unbind(){
   HitSequence=-1;DeathSeen=false;
   Used=Placed=Active=false;Id=Serial=LoggedSequence=-1;Mixer=AshenRigCore::FMixer{};
   Mesh.Hide();Blade.Hide();Quiver.Hide();State=FNpcState{};
  }
 };
 static constexpr int32 MaxNpc=AshenAnim::kMaxRecords+AshenAnim::kMaxRagdolls;

 TArray<TUniquePtr<FModel>> Models;
 FString ChapterDir;
 TMap<uint32,FString> ChapterModels;
 TSharedPtr<FJsonObject> ChapterManifest;
 TMap<FString,TStrongObjectPtr<UMaterialInterface>> Materials;
 TFunction<void(const FString&)> Log;
 TSet<uint64> Logged;
 TWeakObjectPtr<UWorld> World;
 FAshenAnimStream Stream;
 FCharacter Npc[MaxNpc];
 FCharacter Hands,Body;
 bool BodyEnabled=false,BodyAttached=false;
 uint32 CameraQ=0;
 FVector BodyFeet=FVector::ZeroVector;
 FTransform BodyView=FTransform::Identity;
 FMesh Sword;
 bool HandsActive=false;
 bool HideLegacy=false,Traversal=false,OnRope=false,Mantling=false;
 float HandReveal=1.f,ArmReveal=0.f;
 FVector LastArmShift=FVector::ZeroVector;
 // Sword state of the campaign, for view models that report no weapon.
 bool SwordDrawn=false;
 bool LoggedWeapon=false,SprintStale=false,HasLastEye=false;
 uint32 LoggedWeaponHash=0;
 float EyeSpeed=0.f;
 FVector LastEye=FVector::ZeroVector;
 AshenAnim::FTrack EmptyHanded;
 uint32 Generation=0;
 double Clock=0.,LastPacketAt=-1.;
 // Why a character stays with the old presentation; one line per cause.
 enum class EWhy : uint8 {NoRecord,Stale,Model,Sequence,Material,Weapon,Dead,Hidden,Slots,Bind};
 EWhy HandsWhy=EWhy::NoRecord;
 bool LoggedHands=false;
 double StatsAt=0.,StatsSeconds=0.;
 int32 StatsFrames=0;
 uint32 StatsPackets=0;

 static const TCHAR* WhyText(EWhy Why){
  switch(Why){
   case EWhy::NoRecord:return TEXT("no-AN01-viewmodel");
   case EWhy::Stale:return TEXT("AN01-stale");
   case EWhy::Model:return TEXT("unknown-model");
   case EWhy::Sequence:return TEXT("unknown-sequence");
   case EWhy::Material:return TEXT("missing-material");
   case EWhy::Weapon:return TEXT("unusable-weapon");
   case EWhy::Dead:return TEXT("dead-or-ragdoll");
   case EWhy::Hidden:return TEXT("hidden-in-source");
   case EWhy::Slots:return TEXT("npc-slot-limit");
   default:return TEXT("mesh-bind-failed");
  }
 }
 static FString ModelName(const FString& Path){return FPaths::GetBaseFilename(Path);}
 // The line is only built the first time, so repeated frames do not allocate.
 void NoteOnce(uint32 Kind,uint32 Value,TFunctionRef<FString()> Line){
  const uint64 Key=(uint64(Kind)<<32)|Value;
  if(Logged.Contains(Key)||Logged.Num()>1024)return;
  Logged.Add(Key);
  Note(Line());
 }
 void NoteOff(const AshenAnim::FRecord& R,EWhy Why){
  NoteOnce(100u+uint32(Why),HashCombine(uint32(R.Id),uint32(R.Serial)),[&]{
   return FString::Printf(TEXT("RIG off %s id=%d serial=%d reason=%s model=%08x sequence=%d"),
    (R.Flags&AshenAnim::kBody)?TEXT("body"):(R.Flags&AshenAnim::kViewModel)?TEXT("hands"):TEXT("npc"),R.Id,R.Serial,WhyText(Why),R.Model,R.Sequence);
  });
 }
 // Track membership/order, not continuously changing weights. A burst of
 // changes is coalesced to the latest set, with at most 20 lines per second.
 double NextHandsNote=0.,NextBodyNote=0.;
 TArray<uint64> HandLayers,BodyLayers;
 void NoteSequence(FCharacter& Ch,const AshenAnim::FTrack& Track){
  const int32 Base=Track.R.Sequence;
  const FModel& M=*Models[Ch.Model];
  const bool IsBody=&Ch==&Body;
  const bool View=&Ch==&Hands||IsBody;
  auto& LoggedLayers=IsBody?BodyLayers:HandLayers;
  double& NextNote=IsBody?NextBodyNote:NextHandsNote;
  auto Key=[](const AshenAnim::FLayer& L){return (uint64(uint32(L.Order))<<32)|uint32(L.Sequence);};
  if(View&&Clock<NextNote)return;
  if(Ch.LoggedSequence==Base){
   if(!View)return;
   if(LoggedLayers.Num()==int32(Track.Layers.size())){
    int32 I=0;
    while(I<LoggedLayers.Num()&&LoggedLayers[I]==Key(Track.Layers[I]))++I;
    if(I==LoggedLayers.Num())return;
   }
  }
  Ch.LoggedSequence=Base;
  FString Line=FString::Printf(TEXT("RIG %s id=%d serial=%d model=%s sequence=%d label=%s"),
   IsBody?TEXT("body"):View?TEXT("hands"):TEXT("npc"),Ch.Id,Ch.Serial,*ModelName(M.Path),Base,*M.Labels[Base]);
  if(View){
   NextNote=Clock+.05;
   LoggedLayers.Reset();
   Line+=TEXT(" weight=1 layers=[");
   for(const auto& L:Track.Layers){
    if(LoggedLayers.Num())Line+=TEXT(", ");
    LoggedLayers.Add(Key(L));
    Line+=FString::Printf(TEXT("%d:%d:%s weight=%.3f"),L.Order,L.Sequence,
     M.Rig.Usable(L.Sequence)?*M.Labels[L.Sequence]:TEXT("unmapped"),L.Weight);
   }
   Line+=TEXT("]");
  }
  Note(Line);
 }
 void FindMissingMaterial(FModel& M) const{
  M.Missing=INDEX_NONE;
  for(int32 I=0;I<M.SectionNames.Num()&&M.Missing==INDEX_NONE;I++){
   const TStrongObjectPtr<UMaterialInterface>* Found=Materials.Find(M.SectionNames[I]);
   if(!Found||!Found->IsValid())M.Missing=I;
  }
 }
 int32 FindModel(uint32 Hash) const{
  for(int32 I=0;I<Models.Num();I++)if(Models[I]->Hash==Hash)return I;
  return INDEX_NONE;
 }
 static bool IsAttack(const FString& Label){
  for(const TCHAR* Word:{TEXT("attack"),TEXT("swing"),TEXT("slash"),TEXT("strike"),TEXT("kick"),TEXT("stab"),TEXT("thrust")})
   if(Label.Contains(Word))return true;
  return false;
 }
 // Optional metadata. Old manifests have only clip, label, loop and a flat
 // grid without axes; they continue to sample their selected center clip.
 static void LoadSequences(FModel& M,const FJsonObject& Entry){
  using FValues=TArray<TSharedPtr<FJsonValue>>;
  auto Number=[](const FJsonObject& Obj,const TCHAR* Name,double Fallback=0.){
   double V=Fallback;
   return Obj.TryGetNumberField(Name,V)&&std::isfinite(V)?V:Fallback;
  };
  AshenRigCore::FRig& Rig=M.Rig;
  const FValues* Values=nullptr;
  if(Entry.TryGetArrayField(TEXT("clipDistances"),Values)&&size_t(Values->Num())==Rig.Clips.size())
   for(const auto& V:*Values)Rig.Distances.push_back(float(V->AsNumber()));
  if(Entry.TryGetArrayField(TEXT("bindPose"),Values)&&size_t(Values->Num())==Rig.Bones.size()){
   for(const auto& V:*Values){
    const FValues* B=nullptr;
    if(!V->TryGetArray(B)||B->Num()!=7){Rig.Bind={};break;}
    auto F=[B](int K){return float((*B)[K]->AsNumber());};
    Rig.Bind.Pos.push_back({F(0),F(1),F(2)});
    Rig.Bind.Rot.push_back(AshenRigCore::Unit(AshenRigCore::Q4{F(3),F(4),F(5),F(6)}));
   }
  }
  if(Entry.TryGetArrayField(TEXT("poseParameters"),Values))for(const auto& V:*Values){
   const TSharedPtr<FJsonObject>* P=nullptr;
   auto& Param=Rig.Parameters.emplace_back();
   if(V->TryGetObject(P)){
    Param.Start=float(Number(**P,TEXT("start")));
    Param.End=float(Number(**P,TEXT("end"),1));
    Param.Loop=float(Number(**P,TEXT("loop")));
   }
  }
  const FValues* Sequences=nullptr;
  if(!Entry.TryGetArrayField(TEXT("sequences"),Sequences))return;
  Rig.Sequences.reserve(Sequences->Num());
  for(const auto& Value:*Sequences){
   const TSharedPtr<FJsonObject>* Object=nullptr;
   auto& Seq=Rig.Sequences.emplace_back();
   FString& Label=M.Labels.AddDefaulted_GetRef();
   if(!Value->TryGetObject(Object))continue;
   const FJsonObject& Obj=**Object;
   Obj.TryGetStringField(TEXT("label"),Label);
   Seq.Finisher=Label.Contains(TEXT("ground_impal"))||Label.Contains(TEXT("combo_sword"))||Label.Contains(TEXT("bounce"));
   Seq.Attack=Seq.Finisher||IsAttack(Label.ToLower());
   Seq.Locomotion=Label.Contains(TEXT("walk"))||Label.Contains(TEXT("run"))||Label.StartsWith(TEXT("crawl"));
   const double Ci=Number(Obj,TEXT("clip"),-1);
   if(Ci<0||Ci>=double(Rig.Clips.size()))continue;
   Seq.Clip=int(Ci);
   bool Loop=false;
   Obj.TryGetBoolField(TEXT("loop"),Loop);
   Seq.Flags=uint32(Number(Obj,TEXT("flags"),Loop?1:0));
   if(Seq.Flags&AshenRigCore::Autoplay)Rig.AutoPlay.push_back(M.Labels.Num()-1);
   Seq.FadeIn=float(Number(Obj,TEXT("fadein"),Seq.FadeIn));
   Seq.FadeOut=float(Number(Obj,TEXT("fadeout"),Seq.FadeOut));
   if(Obj.TryGetArrayField(TEXT("weights"),Values)&&size_t(Values->Num())==Rig.Bones.size())
    for(const auto& W:*Values)Seq.Weights.push_back(float(W->AsNumber()));
   if(Obj.TryGetArrayField(TEXT("autolayers"),Values))for(const auto& V:*Values){
    const TSharedPtr<FJsonObject>* L=nullptr;
    if(!V->TryGetObject(L))continue;
    Seq.AutoLayers.push_back({int(Number(**L,TEXT("sequence"),-1)),int(Number(**L,TEXT("flags"))),
     float(Number(**L,TEXT("start"))),float(Number(**L,TEXT("peak"))),
     float(Number(**L,TEXT("tail"))),float(Number(**L,TEXT("end")))});
   }
   const FValues *Sizes=nullptr,*Axes=nullptr,*Grid=nullptr;
   if(!Obj.TryGetArrayField(TEXT("groupsize"),Sizes)||Sizes->Num()!=2||
      !Obj.TryGetArrayField(TEXT("axes"),Axes)||Axes->Num()!=2||
      !Obj.TryGetArrayField(TEXT("grid"),Grid)||Grid->Num()<2)continue;
   for(int K=0;K<2;++K){
    auto& A=Seq.Axis[K];
    const TSharedPtr<FJsonObject>* Axis=nullptr;
    const double N=(*Sizes)[K]->AsNumber();
    if(N<1||N>Grid->Num()||!(*Axes)[K]->TryGetObject(Axis))break;
    A.Size=int(N);
    A.Param=int(Number(**Axis,TEXT("paramindex"),-1));
    A.Start=float(Number(**Axis,TEXT("start")));
    A.End=float(Number(**Axis,TEXT("end")));
    if((*Axis)->TryGetArrayField(TEXT("keys"),Values)&&Values->Num()==A.Size)
     for(const auto& Key:*Values)A.Keys.push_back(float(Key->AsNumber()));
   }
   if(int64(Seq.Axis[0].Size)*Seq.Axis[1].Size!=Grid->Num())continue;
   for(const auto& V:*Grid){
    const double Index=V->AsNumber();
    if(Index<0||Index>=double(Rig.Clips.size())){Seq.Grid.clear();break;}
    Seq.Grid.push_back(int(Index));
   }
  }
 }
 // Optional L00 presentation. Keep the original skeleton, clips and attachments.
 bool LoadLook(FModel& M,const FString& Dir,const FString& File){
  if(FPlatformMisc::GetEnvironmentVariable(TEXT("RB_LOOK_NPC"))==TEXT("0")||
     FPaths::GetCleanFilename(Dir)!=TEXT("L00Rig"))return false;
  const FString Geometry=FPaths::GetPath(Dir)/TEXT("L00RigLook")/File;
  TArray<uint8> Bytes;
  if(!FPaths::FileExists(Geometry)||!FFileHelper::LoadFileToArray(Bytes,*Geometry))return false;
  AshenRigCore::FRig Look;
  const char* Error=nullptr;
  auto& Base=M.Rig;
  if(!AshenRigCore::Parse(Bytes.GetData(),size_t(Bytes.Num()),Look,Error)||
     Look.Bones.size()!=Base.Bones.size()||Look.Sections.size()!=Base.Sections.size())return false;
  for(size_t I=0;I<Base.Bones.size();++I)
   if(Look.Bones[I].Name!=Base.Bones[I].Name||Look.Bones[I].Parent!=Base.Bones[I].Parent)return false;
  for(size_t I=0;I<Base.Sections.size();++I)
   if(Look.Sections[I].Material!=Base.Sections[I].Material)return false;
  Base.Vertices=MoveTemp(Look.Vertices);
  Base.Indices=MoveTemp(Look.Indices);
  Base.Sections=MoveTemp(Look.Sections);
  return true;
 }
 bool LoadModel(const FString& Dir,const FString& Path,const FJsonObject& Entry){
  FString File;
  if(!Entry.TryGetStringField(TEXT("file"),File)||File.IsEmpty()||FPaths::GetCleanFilename(File)!=File){
   Note(FString::Printf(TEXT("RIG1 bad manifest entry model=%s"),*Path));return false;
  }
  TArray<uint8> Bytes;
  if(!FFileHelper::LoadFileToArray(Bytes,*(Dir/File))){
   Note(FString::Printf(TEXT("RIG1 missing file=%s"),*File));return false;
  }
  TUniquePtr<FModel> M=MakeUnique<FModel>();
  const char* Error=nullptr;
  if(!AshenRigCore::Parse(Bytes.GetData(),size_t(Bytes.Num()),M->Rig,Error)){
   Note(FString::Printf(TEXT("RIG1 invalid file=%s at=%s"),*File,UTF8_TO_TCHAR(Error?Error:"?")));return false;
  }
  const bool UseLook=LoadLook(*M,Dir,File);
  M->Path=Path;
  M->Hash=AshenAnim::HashPath(TCHAR_TO_UTF8(*Path));
  FString BasePath;
  if(Entry.TryGetStringField(TEXT("ragdollBase"),BasePath)){
   M->RagBase=AshenAnim::HashPath(TCHAR_TO_UTF8(*BasePath));
   M->Fragment=Path.EndsWith(TEXT("_link.mdl"));
  }
  LoadSequences(*M,Entry);
  if(M->Hash==BodyHash()){
   Note(FString::Printf(TEXT("RIG body torso triangles added=%d"),AshenRigCore::CloseFirstPersonMesh(M->Rig,true)));
   AshenRigCore::CloseFirstPersonMesh(M->Rig,false,true);
   const TArray<TSharedPtr<FJsonValue>>* Sections=nullptr;
   if(Entry.TryGetArrayField(TEXT("armSections"),Sections))for(const auto& Value:*Sections){
    const int32 Id=int32(Value->AsNumber());
    if(Id<0||size_t(Id)>=M->Rig.Sections.size())continue;
    auto& Part=M->Rig.Sections[Id];
    Part.BodyArm=true;
    for(uint32 J=Part.First;J<Part.First+Part.Count;++J)
     M->Rig.Vertices[M->Rig.Indices[J]].BodyArm=true;
   }
  }else{
   SetupCamera(*M,Entry);
   if(M->Eye>=0){
    Note(FString::Printf(TEXT("RIG hands sleeve triangles added=%d"),AshenRigCore::CloseFirstPersonMesh(M->Rig,false)));
    const int Hand=M->Rig.FindBone("SK_R_Hand");
    if(Hand>=0)for(int I=Hand+1;I<int(M->Rig.Bones.size());++I){
     int Parent=M->Rig.Bones[I].Parent;
     while(Parent>Hand)Parent=M->Rig.Bones[Parent].Parent;
     if(Parent==Hand)M->Rig.RightDigits.push_back(I);
    }
   }
  }
  for(const AshenRigCore::FSection& S:M->Rig.Sections)M->SectionNames.Add(UTF8_TO_TCHAR(S.Material.c_str()));
  // Private exports stay outside the UE asset database. Use the engine's
  // lit material and an instance per new texture, shared by all characters.
  const TSharedPtr<FJsonObject>* Textures=nullptr;
  if(Entry.TryGetObjectField(TEXT("textures"),Textures)){
   UMaterialInterface* Parent=LoadObject<UMaterialInterface>(nullptr,TEXT("/InterchangeAssets/gltf/MaterialInstances/MI_Default_Opaque_DS.MI_Default_Opaque_DS"));
   if(Parent)for(const auto& Pair:(*Textures)->Values){
    FString Image;
    if(!Pair.Value->TryGetString(Image)||FPaths::GetCleanFilename(Image)!=Image)continue;
    UMaterialInterface* Surface=Parent;
    if(Image.EndsWith(TEXT(".mask.png"))){
     if(auto* Mask=LoadObject<UMaterialInterface>(nullptr,TEXT("/InterchangeAssets/gltf/MaterialInstances/MI_Default_Mask_DS.MI_Default_Mask_DS")))Surface=Mask;
    }
    if(UTexture2D* Tex=FImageUtils::ImportFileAsTexture2D(Dir/Image)){
     UMaterialInstanceDynamic* Mat=UMaterialInstanceDynamic::Create(Surface,GetTransientPackage());
     Mat->SetTextureParameterValue(TEXT("BaseColorTexture"),Tex);
     Mat->SetScalarParameterValue(TEXT("MetallicFactor"),0.f);
     Mat->SetScalarParameterValue(TEXT("RoughnessFactor"),.7f);
     Materials.Add(FString(Pair.Key),TStrongObjectPtr<UMaterialInterface>(Mat));
    }
   }
  }
  if(UseLook)for(const FString& Name:M->SectionNames){
   // These two lost the original black, gold and steel; kept until redone.
   if(Name==TEXT("necroguard_full"))continue;
   const FString Key=TEXT("MI_")+Name;
   const FString Asset=TEXT("/Game/L00RigLook/")+Key+TEXT(".")+Key;
   if(auto* Mat=LoadObject<UMaterialInterface>(nullptr,*Asset,nullptr,LOAD_NoWarn))
    Materials.Add(Name,TStrongObjectPtr<UMaterialInterface>(Mat));
  }
  FindMissingMaterial(*M);
  Models.Add(MoveTemp(M));
  return true;
 }
 // The chapter contains large animation libraries. Read only the model
 // whose hash first appears on the wire and retain it across save loads.
 void LoadChapterModel(uint32 Hash){
  FString Path;
  if(!ChapterModels.RemoveAndCopyValue(Hash,Path))return;
  if(!ChapterManifest.IsValid()){
   FString Json;
   if(!FFileHelper::LoadFileToString(Json,*(ChapterDir/TEXT("manifest.json")))||
      !FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Json),ChapterManifest)||!ChapterManifest.IsValid()){
    ChapterModels.Reset();Note(TEXT("RIG L01_A no readable manifest"));return;
   }
  }
  const TSharedPtr<FJsonObject> *Table=nullptr,*Entry=nullptr;
  if(ChapterManifest->TryGetObjectField(TEXT("models"),Table)&&(*Table)->TryGetObjectField(Path,Entry)&&
     LoadModel(ChapterDir,Path,**Entry))Note(FString::Printf(TEXT("RIG L01_A loaded model=%s"),*Path));
  if(!ChapterModels.Num())ChapterManifest.Reset();
 }
 // Camera bone and its rest transform for the delta mode: frame 0 of the
 // manifest "restClip", else the bind pose (noted in the log).
 void SetupCamera(FModel& M,const FJsonObject& Entry){
  M.Eye=M.Rig.FindBone("SK_Camera_Eyes");
  if(M.Eye<0)return;
  double Wanted=-1.;
  Entry.TryGetNumberField(TEXT("restClip"),Wanted);
  if(Wanted>=0.&&Wanted<double(M.Rig.Clips.size())){
   const int32 Rest=int32(Wanted);
   AshenRigCore::FPose Pose;
   std::vector<AshenRigCore::M34> WorldPose,SkinPose;
   AshenRigCore::Sample(M.Rig,M.Rig.Clips[Rest],0.f,Pose);
   AshenRigCore::BuildMatrices(M.Rig,Pose,WorldPose,SkinPose);
   M.RestEye=WorldPose[M.Eye];
   Note(FString::Printf(TEXT("RIG1 camera rest model=%s clip=%d name=%s"),*ModelName(M.Path),Rest,
    UTF8_TO_TCHAR(M.Rig.Clips[Rest].Name.c_str())));
  }else{
   M.RestEye=AshenRigCore::InvertRigid(M.Rig.Bones[M.Eye].PoseToBone);
   Note(FString::Printf(TEXT("RIG1 camera rest model=%s from bind pose (manifest has no restClip)"),*ModelName(M.Path)));
  }
 }
 bool MaterialsReady(int32 ModelIndex){
  const FModel& M=*Models[ModelIndex];
  if(Options.bAllowDefaultMaterial||M.Missing==INDEX_NONE)return true;
  NoteOnce(1,M.Hash,[&M]{return FString::Printf(TEXT("RIG1 inactive model=%s missing material=%s"),*M.Path,*M.SectionNames[M.Missing]);});
  return false;
 }
 // Allocates once per (actor, model); frames only rewrite the arrays.
 bool Bind(FMesh& Mesh,int32 ModelIndex,bool Shadows){
  UProceduralMeshComponent* C=Mesh.Component.Get();
  if(!C){
   UWorld* W=World.Get();
   if(!W)return false;
   AActor* A=W->SpawnActor<AActor>();
   if(!A)return false;
   C=NewObject<UProceduralMeshComponent>(A);
   C->SetMobility(EComponentMobility::Movable);
   C->SetCollisionEnabled(ECollisionEnabled::NoCollision);
   C->SetCastShadow(Shadows);
   C->SetVisibleInRayTracing(Shadows);
   // Hands and weapon (no shadows) take the hand light, characters the NPC fill.
   C->SetLightingChannels(true,!Shadows,Shadows); // hands: 1, characters: 2
   C->SetVisibility(false);
   A->SetRootComponent(C);
   C->RegisterComponent();
   Mesh.Actor=A;Mesh.Component=C;Mesh.Model=-1;Mesh.Shown=false;
  }
  if(Mesh.Model==ModelIndex)return true;
  Mesh.Hide();
  C->ClearAllMeshSections();
  C->EmptyOverrideMaterials();
  Mesh.Model=ModelIndex;
  const AshenRigCore::FRig& Rig=Models[ModelIndex]->Rig;
  Mesh.Sections.Reset();
  Mesh.Sections.SetNum(int32(Rig.Sections.size()));
  TArray<int32> Remap;
  for(int32 S=0;S<Mesh.Sections.Num();S++){
   FSectionBuffer& B=Mesh.Sections[S];
   const AshenRigCore::FSection& Part=Rig.Sections[S];
   Remap.Init(INDEX_NONE,int32(Rig.Vertices.size()));
   B.Triangles.Reserve(int32(Part.Count));
   for(uint32 I=Part.First;I<Part.First+Part.Count;I++){
    const int32 V=int32(Rig.Indices[I]);
    if(Remap[V]==INDEX_NONE){
     Remap[V]=B.Source.Add(V);
     B.Uv.Add(FVector2D(Rig.Vertices[V].U,Rig.Vertices[V].V));
    }
    // Indices stay as they are: the Y mirror into UE's left-handed
    // space already turns the Source orientation into UE front faces.
    B.Triangles.Add(Remap[V]);
   }
   B.Positions.SetNumZeroed(B.Source.Num());
   B.Normals.SetNumZeroed(B.Source.Num());
   B.Tangents.SetNum(B.Source.Num());
   for(int32 I=0;I<B.Source.Num();I++)B.Tangents[I].bFlipTangentY=Rig.Vertices[B.Source[I]].Flip;
   if(const TStrongObjectPtr<UMaterialInterface>* Found=Materials.Find(Models[ModelIndex]->SectionNames[S]))
    C->SetMaterial(S,Found->Get());
  }
  return true;
 }
 // Transform(rig vertex, out position, normal, tangent) in component space;
 // it runs on worker threads and must only read shared state.
 template<typename FTransformVertex>
 void Upload(FMesh& Mesh,const FTransformVertex& Transform,bool ShowArms=false){
  UProceduralMeshComponent* C=Mesh.Component.Get();
  if(!C)return;
  const TArray<FVector2D> NoUv;
  const TArray<FColor> NoColor;
  for(int32 S=0;S<Mesh.Sections.Num();S++){
   FSectionBuffer& B=Mesh.Sections[S];
   const int32 Count=B.Source.Num();
   if(!Count)continue;
   if(!ShowArms&&Models[Mesh.Model]->Rig.Sections[S].BodyArm){
    if(B.Visible){C->SetMeshSectionVisible(S,false);B.Visible=false;}
    continue;
   }
   constexpr int32 Chunk=512;
   ParallelFor((Count+Chunk-1)/Chunk,[&](int32 Part){
    for(int32 I=Part*Chunk,End=FMath::Min(Count,I+Chunk);I<End;I++)
     Transform(B.Source[I],B.Positions[I],B.Normals[I],B.Tangents[I].TangentX);
   });
   if(!B.Created){
    C->CreateMeshSection(S,B.Positions,B.Triangles,B.Normals,B.Uv,NoColor,B.Tangents,false);
    B.Created=B.Visible=true;
   }else{
    C->UpdateMeshSection(S,B.Positions,B.Normals,NoUv,NoColor,B.Tangents);
    if(!B.Visible){C->SetMeshSectionVisible(S,true);B.Visible=true;}
   }
  }
 }
 // Same placement as arms_frame/build_guard in Tools/l00_fight.py: raw sword
 // vertices turned (-y, x, z), then the RightHand attachment.
 template<typename FEmit>
 void UploadBlade(FMesh& Mesh,const AshenRigCore::M34& Hand,const FEmit& Emit){
  const AshenRigCore::FRig& Blade=Models[Mesh.Model]->Rig;
  Upload(Mesh,[&](int32 V,FVector& Pos,FVector& Normal,FVector& Tangent){
   const AshenRigCore::FVertex& X=Blade.Vertices[V];
   auto Turn=[](AshenRigCore::V3 A){return AshenRigCore::V3{-A.Y,A.X,A.Z};};
   Emit(AshenRigCore::MulPoint(Hand,Turn(X.Pos)),AshenRigCore::MulDir(Hand,Turn(X.Normal)),
        AshenRigCore::MulDir(Hand,Turn(X.Tangent)),Pos,Normal,Tangent);
  });
 }
 // Skin, eye and both weapon attachments share the final layered pose.
 void Animate(FCharacter& Ch,const AshenAnim::FTrack& Track,float Dt,bool UnarmedIdle=false){
  const AshenRigCore::FRig& Rig=Models[Ch.Model]->Rig;
  // Short ledge grabs in L00 can last just four Source frames.
  const float Blend=(&Ch==&Body&&Mantling)?.035f:Options.BlendSeconds;
  Ch.Mixer.Update(Rig,Track,Clock,Dt,Blend,Options.AttackBlendSeconds,UnarmedIdle);
  AshenRigCore::BuildMatrices(Rig,Ch.Mixer.Pose,Ch.World,Ch.Skin);
  NoteSequence(Ch,Track);
 }
 // Model known, sequence known, materials mapped.
 int32 Usable(const AshenAnim::FRecord& R,EWhy* Reason=nullptr){
  auto Fail=[this,&R,Reason](EWhy Why){
   if(Reason)*Reason=Why;
   NoteOff(R,Why);
   return int32(INDEX_NONE);
  };
  const int32 Index=FindModel(R.Model);
  if(Index==INDEX_NONE)return Fail(EWhy::Model);
  const FModel& M=*Models[Index];
  if(!M.Rig.Usable(R.Sequence))return Fail(EWhy::Sequence);
  if(!MaterialsReady(Index))return Fail(EWhy::Material);
  return Index;
 }
 static FVector ToGame(const float* P){
  return FVector(P[0]-1408.f,320.f-P[1],P[2]+416.f)*2.54f;
 }
 // The game may own several view models; take the newest visible one we can
 // render. Hidden or dead ones leave the decision to the old presentation.
 // Without a weapon Source has no idle layer to replace the last movement
 // layer: a sprint of one second then stays at weight 1 until the next jump.
 // End it with the movement, and drop one-shots that have finished.
 const AshenAnim::FTrack& WithoutStaleLayers(const AshenAnim::FTrack& T,int32 Model){
  if(T.R.Weapon||SwordDrawn)return T;
  SprintStale=EyeSpeed<(SprintStale?235.f:210.f);
  EmptyHanded=T;
  const AshenRigCore::FRig& Rig=Models[Model]->Rig;
  auto& L=EmptyHanded.Layers;
  L.erase(std::remove_if(L.begin(),L.end(),[&](const AshenAnim::FLayer& X){
   if(X.Flags&AshenAnim::kLayerFinished)return true;
   return SprintStale&&Rig.Usable(X.Sequence)&&Models[Model]->Labels.IsValidIndex(X.Sequence)&&
          Models[Model]->Labels[X.Sequence].Contains(TEXT("sprint"));
  }),L.end());
  return EmptyHanded;
 }
 // During the ground stab the left hand closes over the pommel, above
 // RightHand. The view model has no weapon bone. Reverse the blade while
 // overhead and turn the two grips together toward the prone torso.
 void PlaceSword(const FModel& M,AshenRigCore::FView& View,float Scale,
                 const FTransform& Camera,AshenRigCore::M34& Grip){
  using namespace AshenRigCore;
  float Flip=0.f,Aim=0.f,Overhead=0.f,Backswing=0.f;
  for(const auto& L:Hands.Mixer.Layers){
   const FString& Label=M.Labels[L.Play.Sequence];
   const float T=L.Play.Phase;
   const float W=L.Weight*(L.Present?1.f:1.f-Smooth(L.FadeAge/L.FadeTime));
   const bool In=Label.EndsWith(TEXT("_in")),Out=Label.EndsWith(TEXT("_out"));
   // Follow the same order as the pose. A finished layer can still be
   // present at full weight underneath its successor for several ticks.
   const bool Stab=Label.Contains(TEXT("ground_impal_sword"));
   const bool Back=Label.Contains(TEXT("bigslash_sword_noshield_B_"));
   const float Held=In?Smooth((T-.35f)/.65f):Out?1.f-Smooth(T/.22f):1.f;
   Backswing+=W*((Back?Held:0.f)-Backswing);
   const float Reverse=In?Smooth((T-.54f)/.41f):Out?1.f-Smooth((T-.05f)/.47f):1.f;
   Flip+=W*((Stab?Reverse:0.f)-Flip);
   const float Contact=Stab&&!In&&!Out?Smooth((T-.18f)/.13f)*(1.f-Smooth((T-.78f)/.2f)):0.f;
   Aim+=W*(Contact-Aim);
   Overhead+=W*((Stab?1.f:0.f)-Overhead);
  }
  if(!View.Bone){
   // At the held backstroke the animated eye turns ~65 degrees. In
   // delta space the hilt is only 6 units ahead and the wrist covers
   // the reticle. Reframe the entire viewmodel, including the blade.
   // Keep the high grip inside the top edge, leaving the contact
   // pose untouched so the sleeves stay clear of the near plane.
   const V3 P=View.Point(Origin(Grip));
   const float High=Overhead*Smooth((P.Z-3.f)/19.f);
   View.Rest.M[3]+=13.f*Backswing+6.f*High;
   View.Rest.M[7]-=1.5f*Backswing;
   View.Rest.M[11]+=-9.f*Backswing-15.f*High;
  }
  if(Flip<=0.f)return;
  Grip=Mul(Grip,FromPose({},Angles(180.f*Flip,0,0)));
  if(Aim<=0.f)return;
  // Project the rigged chest into weapon FOV; leave AR04 camera and
  // authoritative NPC positions untouched. Fall back to the sight line.
  V3 Target{};
  double Best=.32*.32;
  for(const auto& Ch:Npc)if(Ch.Active&&Ch.Mesh.Component.IsValid()){
   const auto& Victim=*Models[Ch.Model];
   const int Spine=Victim.Rig.FindBone("SK_Spine_2");
   if(Spine<0||size_t(Spine)>=Ch.World.size())continue;
   const V3 P=Origin(Ch.World[Spine]);
   const FVector Pos=Ch.Mesh.Component->GetComponentLocation()+FVector(P.X,-P.Y,P.Z)*2.54;
   const FVector Local=Camera.InverseTransformPosition(Pos);
   if(Local.X<=0||Local.SizeSquared()>FMath::Square(115.*2.54)||Pos.Z>Camera.GetLocation().Z-22.*2.54)continue;
   const double D=(Local.Y*Local.Y+Local.Z*Local.Z)/(Local.X*Local.X);
   if(D<Best){Best=D;Target={1.f,float(-Local.Y/(Local.X*Scale)),float(Local.Z/(Local.X*Scale))};}
  }
  const V3 Pivot=Origin(Grip),P=View.Point(Pivot);
  // 29 Source units from the short sword's grip to the point.
  const float Reach=P.X+27.f;
  const V3 Dir=Unit(V3{Reach,Reach*Target.Y,Reach*Target.Z}-P);
  const V3 X=View.Dir({1,0,0}),Y=View.Dir({0,1,0}),Z=View.Dir({0,0,1});
  const V3 A=MulDir(Grip,{1,0,0}),B{Dot(Dir,X),Dot(Dir,Y),Dot(Dir,Z)},C=Cross(A,B);
  const Q4 Q=Unit(Q4{C.X,C.Y,C.Z,1.f+Dot(A,B)});
  auto Around=[&](float W){
   const M34 Turn=FromPose({},Slerp({},Q,Aim*W));
   return Mul(FromPose(Pivot-MulDir(Turn,Pivot),{}),Turn);
  };
  const M34 Turn=Around(1.f);
  Grip=Mul(Turn,Grip);
  const M34 Forearm=Around(.32f);
  for(bool Left:{false,true}){
   const int Wrist=M.Rig.FindBone(Left?"SK_L_Wrist":"SK_R_Wrist");
   const int Arm=M.Rig.FindBone(Left?"SK_L_Forearm":"SK_R_Forearm");
   if(Arm>=0)Hands.Skin[Arm]=Mul(Forearm,Hands.Skin[Arm]);
   if(Wrist<0)continue;
   for(int I=Wrist;I<int(M.Rig.Bones.size());++I){
    int J=I;
    while(J>Wrist)J=M.Rig.Bones[J].Parent;
    if(J==Wrist)Hands.Skin[I]=Mul(Turn,Hands.Skin[I]);
   }
  }
 }
 void TickHands(float Dt,const FTransform& Camera,float WorldVerticalTan){
  if(Dt>0.f){
   const FVector Eye=Camera.GetLocation();
   // Teleports are not movement.
   const float V=HasLastEye?float(FVector::Dist2D(Eye,LastEye))/2.54f/Dt:0.f;
   if(V<1500.f)EyeSpeed+=(V-EyeSpeed)*(1.f-FMath::Exp(-Dt/.1f));
   LastEye=Eye;HasLastEye=true;
  }
  HandsActive=false;
  HideLegacy=!BodyAttached||Traversal;
  if(HideLegacy){
   Hands.Unbind();Sword.Hide();HandReveal=0.f;
   return;
  }
  const AshenAnim::FTrack* T=nullptr;
  int32 Index=INDEX_NONE;
  EWhy Why=EWhy::NoRecord;
  for(const AshenAnim::FTrack& Track:Stream.Table.Tracks){
   if(!Track.Used||!(Track.R.Flags&AshenAnim::kViewModel))continue;
   if(Clock-Track.SeenAt>Options.StaleSeconds){if(Why==EWhy::NoRecord)Why=EWhy::Stale;continue;}
   if(Track.R.Flags&(AshenAnim::kHidden|AshenAnim::kDead)){
    Why=(Track.R.Flags&AshenAnim::kDead)?EWhy::Dead:EWhy::Hidden;continue;
   }
   const int32 Found=Usable(Track.R,&Why);
   if(Found==INDEX_NONE)continue;
   if(Models[Found]->Eye<0){Why=EWhy::Model;continue;}
   // Same packet: stay with the view model already shown.
   if(!T||Track.SeenAt>T->SeenAt||(Track.SeenAt==T->SeenAt&&Track.R.Id==Hands.Id)){T=&Track;Index=Found;}
  }
  auto Fallback=[this](EWhy Reason){
   HandsWhy=Reason;
   Hands.Unbind();Sword.Hide();
  };
  if(!T){
   HideLegacy=!SwordDrawn&&(!Stream.Table.HasPacket||Stream.Table.BodyAt(CameraQ));
   Fallback(Why);return;
  }
  const AshenAnim::FRecord& R=T->R;
  int32 Weapon=INDEX_NONE;
  const AshenRigCore::FPoint* Grip=nullptr;
  uint32 WeaponHash=R.Weapon;
  if(FindModel(WeaponHash)==INDEX_NONE&&SwordDrawn)
   WeaponHash=AshenAnim::HashPath("models/items/weapons/sword_short/sword_short.mdl");
  if(!LoggedWeapon||LoggedWeaponHash!=R.Weapon){
   LoggedWeapon=true;LoggedWeaponHash=R.Weapon;
   Note(FString::Printf(TEXT("RIG hands weapon source=%08x drawn=%d used=%08x"),R.Weapon,SwordDrawn?1:0,WeaponHash));
  }
  if(WeaponHash){
   // A missing or unattachable weapon falls back: never show empty fists
   // where Source holds a sword.
   Weapon=FindModel(WeaponHash);
   Grip=Models[Index]->Rig.FindPoint("RightHand");
   if(Weapon==INDEX_NONE||!Grip||!MaterialsReady(Weapon)){
    NoteOnce(4,R.Weapon,[&]{return FString::Printf(TEXT("RIG off hands reason=unusable-weapon weapon=%08x model=%s"),R.Weapon,*ModelName(Models[Index]->Path));});
    Fallback(EWhy::Weapon);return;
   }
  }
  if(!Hands.Used||Hands.Id!=R.Id||Hands.Serial!=R.Serial||Hands.Model!=Index){
   Hands.Unbind();
   Hands.Used=true;Hands.Id=R.Id;Hands.Serial=R.Serial;Hands.Model=Index;
  }
  const FModel& M=*Models[Index];
  const auto& Sample=WithoutStaleLayers(*T,Index);
  const bool UnarmedIdle=Weapon==INDEX_NONE&&M.Labels[R.Sequence]==TEXT("idle01");
  const bool Idle=UnarmedIdle&&std::none_of(Sample.Layers.begin(),Sample.Layers.end(),
   [&](const auto& L){return L.Weight>0.f&&M.Rig.Usable(L.Sequence);});
  if(Idle){
   // Lower the last valid pose, not the broken idle fingers. A short gap
   // between jump_in/idle/out reverses this movement without a flash.
   HideLegacy=true;Sword.Hide();
   NoteSequence(Hands,Sample);
   HandReveal=Hands.Mesh.Shown?FMath::Max(0.f,HandReveal-Dt/.065f):0.f;
   if(HandReveal<=0.f||!Hands.Mixer.Play.Started){Hands.Mesh.Hide();return;}
  }else{
   HandReveal=FMath::Min(1.f,HandReveal+Dt/.065f);
   if(!Bind(Hands.Mesh,Index,false)||(Weapon!=INDEX_NONE&&!Bind(Sword,Weapon,false))){Fallback(EWhy::Bind);return;}
   if(!Hands.Mesh.Shown)Hands.Mixer=AshenRigCore::FMixer{};
   Animate(Hands,Sample,Dt,UnarmedIdle);
  }
  HandsActive=true;
  const FTransform Placement=FTransform(FVector(0,0,-55.*(1.-AshenRigCore::Smooth(HandReveal))))*Camera;
  AshenRigCore::FView View;
  View.Bone=Options.HandsMode==EAshenHandsMode::Bone;
  View.Eye=Hands.World[M.Eye];
  View.Rest=M.RestEye;
  float S=1.f;
  if(Options.WeaponFovDeg>1.f&&Options.WeaponFovDeg<179.f&&WorldVerticalTan>0.f)
   S=WorldVerticalTan/(.75f*FMath::Tan(FMath::DegreesToRadians(Options.WeaponFovDeg*.5f)));
  // Camera space (forward, left, up) -> UE camera local (forward, right, up).
  auto Emit=[&View,S](AshenRigCore::V3 P,AshenRigCore::V3 N,AshenRigCore::V3 Tg,FVector& Pos,FVector& Normal,FVector& Tangent){
   const AshenRigCore::V3 Cp=View.Point(P),Cn=View.Dir(N),Ct=View.Dir(Tg);
   Pos=FVector(Cp.X,-Cp.Y*S,Cp.Z*S)*2.54f;
   Normal=FVector(Cn.X,-Cn.Y/S,Cn.Z/S).GetSafeNormal();
   Tangent=FVector(Ct.X,-Ct.Y*S,Ct.Z*S).GetSafeNormal();
  };
  AshenRigCore::M34 WeaponGrip;
  if(Grip){
   WeaponGrip=AshenRigCore::Mul(Hands.World[Grip->Bone],Grip->Local);
   PlaceSword(M,View,S,Placement,WeaponGrip);
  }
  const AshenRigCore::M34* Skin=Hands.Skin.data();
  Upload(Hands.Mesh,[&](int32 V,FVector& Pos,FVector& Normal,FVector& Tangent){
   AshenRigCore::V3 P,N,Tg;
   AshenRigCore::SkinVertex(M.Rig.Vertices[V],Skin,P,N,Tg);
   Emit(P,N,Tg,Pos,Normal,Tangent);
   if(M.Rig.Vertices[V].ExtendSleeve)Pos.X-=12.*2.54;
  });
  if(UProceduralMeshComponent* C=Hands.Mesh.Component.Get())C->SetWorldTransform(Placement);
  Hands.Mesh.Show();
  if(Weapon==INDEX_NONE){Sword.Hide();return;}
  UploadBlade(Sword,WeaponGrip,Emit);
  if(UProceduralMeshComponent* C=Sword.Component.Get())C->SetWorldTransform(Placement);
  Sword.Show();
 }
 static uint32 BodyHash(){return AshenAnim::HashPath("models/npc/player/player_basic.mdl");}
 void SelectArms(float Dt){
  const auto* T=BodyAttached?Stream.Table.BodyAt(CameraQ):nullptr;
  bool UseBody=false;
  OnRope=Mantling=false;
  if(T&&T->R.Model==BodyHash()&&Clock-T->SeenAt<=Options.StaleSeconds&&
     !(T->R.Flags&(AshenAnim::kHidden|AshenAnim::kDead))){
   const int32 Index=FindModel(T->R.Model);
   if(Index!=INDEX_NONE&&Models[Index]->Labels.IsValidIndex(T->R.Sequence)){
    const FString& Label=Models[Index]->Labels[T->R.Sequence];
    OnRope=Label.StartsWith(TEXT("Player_ClimbRope_"));
    Mantling=Label.StartsWith(TEXT("Player_mantling"));
    UseBody=OnRope||Label.StartsWith(TEXT("Player_ladder_"))||
            Label.StartsWith(TEXT("Player_swim_"))||Mantling;
   }
  }
  if(UseBody!=Traversal)Note(UseBody?TEXT("RIG hands owner=player_basic"):TEXT("RIG hands traversal ended"));
  Traversal=UseBody;
  ArmReveal=FMath::Clamp(ArmReveal+(Traversal?Dt:-Dt)/(Mantling?.04f:.09f),0.f,1.f);
  if(!BodyAttached)ArmReveal=0;
 }
 // Reorient the two rigid arm segments around the actual grip and elbow.
 // The elbow stays outboard, while the glove keeps its Source orientation.
 struct FClimbArm {
  AshenRigCore::M34 Upper,Lower;
  AshenRigCore::V3 Extension;
  void Set(const AshenRigCore::FRig& Rig,const std::vector<AshenRigCore::M34>& Bones,bool Left,float Weight){
   using namespace AshenRigCore;
   const int H=Rig.FindBone(Left?"SK_L_Hand":"SK_R_Hand");
   const int E=Rig.FindBone(Left?"SK_L_Elbow":"SK_R_Elbow");
   const int S=Rig.FindBone(Left?"SK_L_Shoulder":"SK_R_Shoulder");
   if(H<0||E<0||S<0)return;
   auto Orient=[Weight](V3 Pivot,V3 Target,V3 Limb,V3 Aim){
    V3 A=Unit(Limb),B=Unit(Aim),C=Cross(A,B);
    Q4 Q=Unit(Q4{C.X,C.Y,C.Z,1.f+Dot(A,B)});
    M34 Rotation=FromPose({},Slerp({},Q,Weight));
    return Mul(FromPose(Target-MulDir(Rotation,Pivot),{}),Rotation);
   };
   const V3 Hand=Origin(Bones[H]),Elbow=Origin(Bones[E]),Shoulder=Origin(Bones[S]);
   const float Side=Left?1.f:-1.f;
   Lower=Orient(Hand,Hand,Elbow-Hand,{-.66f,Side*.69f,.31f});
   Upper=Orient(Elbow,MulPoint(Lower,Elbow),Shoulder-Elbow,{-.87f,-Side*.05f,.50f});
   Extension=Unit(MulDir(Upper,Shoulder-Elbow))*(17.f*Weight);
  }
  void Apply(const AshenRigCore::FVertex& V,AshenRigCore::V3& P,AshenRigCore::V3& N,AshenRigCore::V3& Tg) const{
   using namespace AshenRigCore;
   // Bind-space X runs along the arms. Blend only at the two joints.
   const float X=std::fabs(V.Pos.X);
   const float Wrist=Smooth((X-18.5f)/3.f),Elbow=Smooth((X-14.f)/3.f);
   auto Twist=[&](V3 D,bool Point){
    V3 U=Point?MulPoint(Upper,D):MulDir(Upper,D);
    V3 L=Point?MulPoint(Lower,D):MulDir(Lower,D);
    return (U*(1-Elbow)+L*Elbow)*(1-Wrist)+D*Wrist;
   };
   P=Twist(P,true);N=Twist(N,false);Tg=Twist(Tg,false);
   if(V.ExtendSleeve)P=P+Extension;
  }
 };
 // The two L00 chain axes in AshenChain.h. The rope clips put the grip
 // roughly 14 Source units ahead, while the actual chain can sway relative
 // to the player. Keep both hands on the same axis and preserve their stroke.
 FVector ArmPlacement(const FVector& Feet,const FRotator& Facing,const FVector& Eye,float Pitch){
  FVector Shift=FVector::ZeroVector;
  if(OnRope){
   double Best=42.;
   for(const FVector& Axis:{FVector(549,-2351,0),FVector(1409,2113,0)}){
    const FVector Origin=FVector(Axis.X-1408.,320.-Axis.Y,0.)*2.54;
    const FVector Local=Facing.UnrotateVector(Origin-Feet)/2.54;
    if(Local.Size2D()<Best){
     Best=Local.Size2D();
     Shift.X=Local.X-14.;Shift.Y=Local.Y;
    }
   }
   const double Reach=FMath::Max(4.,14.+Shift.X-Eye.X);
   const double Angle=FMath::DegreesToRadians(FMath::Clamp(double(Pitch)-20.,-65.,36.));
   Shift.Z=FMath::Clamp(Eye.Z+Reach*FMath::Tan(Angle)-57.,0.,27.);
   // Slide along the chain instead of pushing the wrists toward the lens.
   // Preserve the stroke of the clip and keep the high hand inside the view.
   if(Pitch<0.f){
    const double Down=FMath::DegreesToRadians(FMath::Clamp(-double(Pitch)-20.,0.,62.));
    const double Drop=FMath::Clamp(Eye.Z-57.-Reach*FMath::Tan(Down),-19.,0.);
    Shift.Z+=Drop;
   }
  }else if(Mantling){
   // The two AP01 mantle adjustments can fold the forearm across the eye.
   // Keep the hand ahead of the near plane, without changing its rotation.
   Shift.X=FMath::Clamp(Eye.X+6.,6.,15.);
  }
  if(Traversal)LastArmShift=Shift;
  else Shift=LastArmShift*AshenRigCore::Smooth(ArmReveal);
  Shift.Z-=26.*(1.-AshenRigCore::Smooth(ArmReveal));
  return Shift;
 }
 void TickBody(float Dt){
  auto Hide=[&](uint32 Code,const TCHAR* Why){
   Body.Unbind();
   NoteOnce(300,Code,[&]{return FString::Printf(TEXT("RIG body off reason=%s q=%u"),Why,CameraQ);});
  };
  if(!BodyAttached){Hide(0,TEXT("detached-camera"));return;}
  bool Exact=false;
  const AshenAnim::FTrack* T=Stream.Table.BodyAt(CameraQ,&Exact);
  if(!T||Clock-T->SeenAt>Options.StaleSeconds){Hide(1,TEXT("no-current-AN01-body"));return;}
  const auto& R=T->R;
  if(R.Flags&(AshenAnim::kHidden|AshenAnim::kDead)){Hide(2,TEXT("hidden-or-dead"));return;}
  if(R.Model!=BodyHash()){NoteOff(R,EWhy::Model);Hide(3,TEXT("unexpected-model"));return;}
  const int32 Index=Usable(R);
  if(Index==INDEX_NONE){Body.Unbind();return;}
  if(!Body.Used||Body.Serial!=R.Serial||Body.Model!=Index){
   Body.Unbind();Body.Used=true;Body.Id=R.Id;Body.Serial=R.Serial;Body.Model=Index;
  }
  Animate(Body,*T,Dt);
  const FRotator View=BodyView.Rotator();
  const FRotator Facing(0.,View.Yaw,0.);
  // FX01 feet and AR04 camera share Q. If AN01 missed a frame, keep the
  // AR04 origin rather than moving the player back to the older pose.
  const FVector Feet=Exact?ToGame(R.Pos):BodyFeet;
  const FVector Offset=Facing.UnrotateVector(BodyView.GetLocation()-Feet)/2.54;
  // Camera commands can lag moving entities by a few ms. Smooth the small
  // local bob only; world motion and yaw remain locked to the actual camera.
  if(Offset.Z<20.||Offset.Z>92.||Offset.Size2D()>36.){
   Body.Mesh.Hide();Body.Placed=false;return;
  }
  if(!Body.Placed){Body.Location=Offset;Body.Placed=true;}
  else Body.Location=FMath::Lerp(Body.Location,Offset,1.-FMath::Exp(-Dt/.055));
  const FVector Eye=Body.Location;
  const auto& M=*Models[Index];
  auto Kick=[&](int32 Seq){return M.Labels.IsValidIndex(Seq)&&M.Labels[Seq].Contains(TEXT("kick"));};
  bool Kicking=Kick(R.Sequence);
  for(const auto& L:Body.Mixer.Layers)Kicking|=Kick(L.Play.Sequence);
  const bool ShowArms=Traversal||(ArmReveal>0.f&&!HandsActive);
  if(View.Pitch>=-5.&&!Kicking&&!ShowArms){Body.Mesh.Hide();return;}
  if(!Bind(Body.Mesh,Index,false)){Hide(4,TEXT("mesh-bind-failed"));return;}
  const FVector Origin=BodyView.GetLocation()-Facing.RotateVector(Eye*2.54);
  const FVector Shift=ArmPlacement(Origin,Facing,Eye,View.Pitch);
  const float Down=OnRope?AshenRigCore::Smooth((-float(View.Pitch)-5.f)/40.f):0.f;
  FClimbArm Arms[2];
  if(Down>0.f)for(int I=0;I<2;++I)Arms[I].Set(M.Rig,Body.World,I==0,Down);
  Upload(Body.Mesh,[&](int32 V,FVector& Pos,FVector& Normal,FVector& Tangent){
   const auto& Vertex=M.Rig.Vertices[V];
   AshenRigCore::V3 P,N,Tg;
   AshenRigCore::SkinVertex(Vertex,Body.Skin.data(),P,N,Tg);
   // Roll the upper rim toward the viewer's back, out of the downward
   // frustum. The legs, including the raised boot, are never shortened.
   const float Top=AshenRigCore::Smooth((Vertex.Pos.Z-40.f)/9.f);
   if(Vertex.BodyArm){
    const float Reach=AshenRigCore::Smooth((std::fabs(Vertex.Pos.X)-8.f)/10.f);
    if(Down>0.f)Arms[Vertex.Pos.X>0.f?0:1].Apply(Vertex,P,N,Tg);
    const float Follow=Reach+(1.f-Reach)*Down;
    P.X+=float(Shift.X)*Follow;
    P.Y-=float(Shift.Y)*Follow;
    P.Z+=float(Shift.Z)*(.6f+.4f*Follow);
    // The added shoulder ring closes the downward view without pulling
    // individual sleeve vertices back through the camera.
    P.X-=12.f*(1.f-Down)*(1.f-AshenRigCore::Smooth((std::fabs(Vertex.Pos.X)-8.f)/4.f));
   }else if(Top>0.f){
    const float Limit=float(Eye.X)-FMath::Max(6.f,.78f*(float(Eye.Z)-P.Z));
    P.X+=Top*FMath::Min(0.f,Limit-P.X);
    P.Z=FMath::Min(P.Z,float(Eye.Z)-5.f);
   }
   Pos=FVector(P.X,-P.Y,P.Z)*2.54;
   Normal=FVector(N.X,-N.Y,N.Z).GetSafeNormal();
   Tangent=FVector(Tg.X,-Tg.Y,Tg.Z).GetSafeNormal();
  },ShowArms);
  if(auto* C=Body.Mesh.Component.Get())
   C->SetWorldLocationAndRotation(Origin,Facing);
  Body.Mesh.Show();
 }
 // A prop may be temporarily outside Source's four transmitted ragdolls.
 // Keep its last pose and identity until an actor actually needs that slot.
 FCharacter* ReclaimCorpse(){
  FCharacter* Victim=nullptr;
  double Farthest=-1.;
  for(FCharacter& Ch:Npc){
   const auto& S=Ch.State;
   if(!Ch.Used||(!S.Dead&&!S.Physics))continue;
   const auto* T=Stream.Table.Find(Ch.Id,Ch.Serial);
   if(T&&Clock-T->SeenAt<=Options.StaleSeconds+.45)continue;
   bool Current=false;
   for(const auto& R:Stream.Table.Ragdolls)
    if((R.H.Id==S.Prop&&R.H.Serial==S.PropSerial)||
       (Ch.Id>0&&R.H.NpcId==Ch.Id&&R.H.NpcSerial==Ch.Serial)){Current=true;break;}
   if(Current||!Ch.Mesh.Component.IsValid())continue;
   const auto& Bounds=Ch.Mesh.Component->Bounds;
   const FVector Delta=Bounds.Origin-BodyView.GetLocation();
   if(FVector::DotProduct(Delta,BodyView.GetRotation().GetForwardVector())>=-Bounds.SphereRadius)continue;
   const double D=Delta.SizeSquared();
   if(D>Farthest){Farthest=D;Victim=&Ch;}
  }
  if(Victim)Victim->Unbind();
  return Victim;
 }
 FCharacter* NpcSlot(int32 Id,int32 Serial,int32 ModelIndex){
  FCharacter* Free=nullptr;
  for(FCharacter& Ch:Npc){
   if(Id>0&&Ch.Used&&Ch.Id==Id&&Ch.Serial==Serial){
    if(Ch.Model==ModelIndex)return &Ch;
    Ch.Unbind();
   }
   if(!Ch.Used&&(!Free||Ch.Mesh.Model==ModelIndex))Free=&Ch;
  }
  if(!Free)Free=ReclaimCorpse();
  if(!Free||!Bind(Free->Mesh,ModelIndex,true))return nullptr;
  Free->Used=true;Free->Id=Id;Free->Serial=Serial;Free->Model=ModelIndex;
  return Free;
 }
 // A fixed component origin keeps the live pose and RG01 in the same frame.
 // Blend the root along with the other local bones on the way back to AN01.
 static AshenRigCore::V3 SourcePos(const float* P){return {P[0],P[1],P[2]};}
 static void AnchorNpc(FCharacter& Ch,const float* P){
  if(Ch.Placed)return;
  Ch.Placed=true;Ch.State.Anchor=SourcePos(P);
  Ch.Mesh.Component->SetWorldLocation(ToGame(P));
 }
 void DrawNpc(FCharacter& Ch,uint32 Weapon){
  using namespace AshenRigCore;
  const FRig& Rig=Models[Ch.Model]->Rig;
  BuildMatrices(Rig,Ch.State.Final,Ch.World,Ch.Skin);
  auto Emit=[](V3 P,V3 N,V3 Tg,FVector& Pos,FVector& Normal,FVector& Tangent){
   Pos=FVector(P.X,-P.Y,P.Z)*2.54f;
   Normal=FVector(N.X,-N.Y,N.Z).GetSafeNormal();
   Tangent=FVector(Tg.X,-Tg.Y,Tg.Z).GetSafeNormal();
  };
  Upload(Ch.Mesh,[&](int32 V,FVector& Pos,FVector& Normal,FVector& Tangent){
   V3 P,N,Tg;
   SkinVertex(Rig.Vertices[V],Ch.Skin.data(),P,N,Tg);
   Emit(P,N,Tg,Pos,Normal,Tangent);
  });
  Ch.Mesh.Show();Ch.Active=true;
  const bool Bow=Weapon==AshenAnim::HashPath("models/items/weapons/bow_classic/bow_classic.mdl");
  Ch.State.Archer|=Bow;
  auto Attach=[&](FMesh& Mesh,uint32 Hash,const char* Point,bool Turn){
   const FPoint* Grip=Rig.FindPoint(Point);
   const int32 Index=Hash?FindModel(Hash):INDEX_NONE;
   if(!Grip||Index<0||!Models[Index]->Path.StartsWith(TEXT("models/items/weapons/"))||
      !MaterialsReady(Index)||!Bind(Mesh,Index,true)){
    if(Hash)NoteOnce(7,Hash,[&]{return FString::Printf(TEXT("RIG npc missing weapon=%08x"),Hash);});
    Mesh.Hide();return;
   }
   const M34 Hand=Mul(Ch.World[Grip->Bone],Grip->Local);
   if(Turn)UploadBlade(Mesh,Hand,Emit);
   else Upload(Mesh,[&](int32 V,FVector& Pos,FVector& Normal,FVector& Tangent){
    const FVertex& X=Models[Index]->Rig.Vertices[V];
    Emit(MulPoint(Hand,X.Pos),MulDir(Hand,X.Normal),MulDir(Hand,X.Tangent),Pos,Normal,Tangent);
   });
   Mesh.Component->SetWorldLocation(Ch.Mesh.Component->GetComponentLocation());
   Mesh.Show();
  };
  Attach(Ch.Blade,Weapon,Bow?"Lefthand_bow":"RightHand",!Bow);
  Attach(Ch.Quiver,Ch.State.Archer?AshenAnim::HashPath("models/items/weapons/quiver_guard/quiver_guard.mdl"):0,"Quiver",false);
 }
 // When m_hUnragdoll has already cleared, seed only from a nearby, recent
 // death, hit or disappearing actor of the same model. Never use id alone.
 FCharacter* RagSource(const AshenAnim::FRagdoll& R,const FModel& M){
  const auto& H=R.H;
  const uint32 Base=M.RagBase?M.RagBase:M.Hash;
  const float* P=R.Bones[0].Pos;
  for(uint32 I=0;I<H.Count;++I)if(!R.Bones[I].Bone)P=R.Bones[I].Pos;
  FCharacter* Found=nullptr;
  double Best=FMath::Square(72.*2.54);
  for(auto& Ch:Npc){
   if(!Ch.Active||Ch.Id<=0||Models[Ch.Model]->Hash!=Base)continue;
   if(H.NpcId){
    if(Ch.Id==H.NpcId&&Ch.Serial==H.NpcSerial)return &Ch;
    continue;
   }
   const auto& S=Ch.State;
   if(S.Physics){
    if(!M.RagBase||CurrentProp(S)||Clock-S.LastRag>.35)continue;
   }else if(Clock-FMath::Max(S.SampleAt,S.DeathAt)>1.5)continue;
   const auto* T=Stream.Table.Find(Ch.Id,Ch.Serial);
   if(!S.Dead&&T&&T->SeenAt==Clock&&!(T->R.Flags&(AshenAnim::kDead|AshenAnim::kHidden))&&
      (S.LastHit<0||Clock-S.LastHit>.45))continue;
   const double D=FVector::DistSquared(ToGame(P),Ch.Mesh.Component->Bounds.Origin);
   if(D<Best){Best=D;Found=&Ch;}
  }
  return Found;
 }
 // A cut can change both bone indices AND parents. Preserve the last
 // world transforms in the original component's frame, then re-localize.
 static AshenRigCore::FPose TransferPose(const AshenRigCore::FRig& Rig,const AshenRigCore::FRig& Old,const FCharacter& Ch){
  using namespace AshenRigCore;
  FPose Out=Rig.Bind;
  std::vector<Q4> Rot=Ch.State.Final.Rot;
  if(Rot.size()!=Old.Bones.size()||Ch.World.size()!=Rot.size()||Out.Pos.size()!=Rig.Bones.size())return Out;
  for(size_t I=0;I<Rot.size();++I){
   const int P=Old.Bones[I].Parent;
   if(P>=0)Rot[I]=Product(Rot[P],Rot[I]);
  }
  std::vector<int> Map;
  for(const auto& B:Rig.Bones)Map.push_back(Old.FindBone(B.Name.c_str()));
  for(size_t I=0;I<Map.size();++I){
   const int J=Map[I],P=Rig.Bones[I].Parent;
   if(J<0||(P>=0&&Map[P]<0))continue;
   const V3 Pos=Origin(Ch.World[J]);
   if(P<0){Out.Pos[I]=Pos;Out.Rot[I]=Rot[J];continue;}
   const int K=Map[P];
   const Q4 Q=Rot[K];
   Out.Pos[I]=MulPoint(InvertRigid(Ch.World[K]),Pos);
   Out.Rot[I]=Product({-Q.X,-Q.Y,-Q.Z,Q.W},Rot[J]);
  }
  return Out;
 }
 bool CurrentProp(const FNpcState& S) const{
  for(const auto& R:Stream.Table.Ragdolls)
   if(R.H.Id==S.Prop&&R.H.Serial==S.PropSerial)return true;
  return false;
 }
 void TickRagdoll(const AshenAnim::FRagdoll& R,float Dt){
  using namespace AshenRigCore;
  const auto& H=R.H;
  const int32 Index=FindModel(H.Model);
  auto Report=[&](const TCHAR* Why){
   NoteOnce(Why?21u:20u,HashCombine(uint32(H.Id),uint32(H.Serial)),[&]{
    return FString::Printf(TEXT("RIG RG01 prop=%d/%d npc=%d/%d model=%08x bones=%u reason=%s"),
      H.Id,H.Serial,H.NpcId,H.NpcSerial,H.Model,H.Count,Why?Why:TEXT("active"));
   });
  };
  if(Index<0)return Report(TEXT("unknown-model"));
  if(!MaterialsReady(Index))return Report(TEXT("missing-material"));
  const FModel& M=*Models[Index];
  const FRig& Rig=M.Rig;
  for(uint32 I=0;I<H.Count;++I)if(size_t(R.Bones[I].Bone)>=Rig.Bones.size())return Report(TEXT("bone-index"));
  FCharacter* Slot=nullptr;
  for(auto& Ch:Npc)if(Ch.Used&&Ch.State.Prop==H.Id&&Ch.State.PropSerial==H.Serial){
   Slot=&Ch;break;
  }
  // An owner can become known only after the first prop sample.
  if(Slot&&!Slot->Id&&!M.Fragment&&H.NpcId){
   bool Claimed=false;
   for(const auto& Other:Npc)if(Other.Used&&Other.Id==H.NpcId&&Other.Serial==H.NpcSerial)Claimed=true;
   if(!Claimed){Slot->Id=H.NpcId;Slot->Serial=H.NpcSerial;}
  }
  if(!Slot||Slot->Model!=Index){
   FCharacter* Source=Slot?Slot:RagSource(R,M);
   // A previous prop belonging to this NPC may still be in the packet.
   // The detached part gets its own slot, never ownership of the AN01 track.
   bool Separate=M.Fragment;
   if(!Slot&&H.NpcId)for(auto& Ch:Npc)
    if(Ch.Used&&Ch.Id==H.NpcId&&Ch.Serial==H.NpcSerial&&Ch.State.Physics&&CurrentProp(Ch.State))Separate=true;
   const int32 Id=Separate?0:(Source?Source->Id:H.NpcId);
   const int32 Serial=Separate?0:(Source?Source->Serial:H.NpcSerial);
   FPose Seed;
   V3 Anchor;
   if(Source&&Source->Active){
    Seed=Source->Model==Index?Source->State.Final:TransferPose(Rig,Models[Source->Model]->Rig,*Source);
    Anchor=Source->State.Anchor;
   }
   const bool Death=Source&&Source->Active&&!Source->DeathSeen&&M.RagBase&&!Separate&&Id>0;
   const FVector Feet=Death&&Source->State.SampleAt>=0?Source->Location:
    FVector(R.Bones[0].Pos[0],R.Bones[0].Pos[1],R.Bones[0].Pos[2]);
   if(Slot)Slot->Unbind();
   Slot=NpcSlot(Id,Serial,Index);
   if(!Slot)return Report(TEXT("slot-or-bind"));
   if(Death){
    Slot->DeathSeen=true;
    HitEvents.Add({Id,Feet,true});
   }
   if(!Seed.Pos.empty()){
    const float XYZ[]={Anchor.X,Anchor.Y,Anchor.Z};
    AnchorNpc(*Slot,XYZ);
    Slot->State.Final=MoveTemp(Seed);
   }
  }
  FCharacter& Ch=*Slot;
  FNpcState& S=Ch.State;
  AnchorNpc(Ch,R.Bones[0].Pos);
  if(!S.Physics||S.Prop!=H.Id||S.PropSerial!=H.Serial)S.Rest=S.Final.Pos.empty()?Rig.Bind:S.Final;
  S.From=S.Final;S.Final=S.Rest;
  if(!PhysicsPose(Rig,R,S.Anchor,S.Final)){S.Final=S.From;return Report(TEXT("invalid-pose"));}
  S.Prop=H.Id;S.PropSerial=H.Serial;S.LastRag=Clock;S.Physics=true;S.Dead=false;
  if(!S.From.Pos.empty())BlendFrom(S.From,S.Final,1.f-FMath::Exp(-Dt/.035f));
  DrawNpc(Ch,0);
  Report(nullptr);
 }
 void TickCorpse(FCharacter& Ch,const AshenAnim::FRecord& R,float Dt){
  using namespace AshenRigCore;
  FNpcState& S=Ch.State;
  const FModel& M=*Models[Ch.Model];
  const FRig& Rig=M.Rig;
  if(!S.Dead){
   // Use the prone pose only until a physical or live sample arrives.
   const int32 Seq=M.Labels.IndexOfByPredicate([](const FString& L){return L.Equals(TEXT("StandUp_back_firstframe"),ESearchCase::IgnoreCase);});
   if(!Rig.Usable(Seq))return;
   S.From=S.Final;S.Dead=true;S.FallAge=0;S.DeathAt=Clock;S.DeadFeet=ToGame(R.Pos);
   Sample(Rig,Rig.Clips[Rig.Sequences[Seq].Clip],0,S.Rest);
   BuildMatrices(Rig,S.Rest,Ch.World,Ch.Skin);
   float Floor=1.e6f;
   for(const auto& V:Rig.Vertices){
    V3 P,N,Tg;SkinVertex(V,Ch.Skin.data(),P,N,Tg);
    Floor=std::min(Floor,P.Z);
   }
   V3 Offset=SourcePos(R.Pos)-S.Anchor;
   Offset.Z-=Floor;
   PlaceRoot(Rig,S.Rest,Offset,Angles(0,R.Rot[1],0));
  }
  if(S.FallAge>=.32f)return;
  S.FallAge+=Dt;
  S.Final=S.Rest;
  BlendFrom(S.From,S.Final,Smooth(S.FallAge/.32f));
  DrawNpc(Ch,0);
 }
 void TickLive(FCharacter& Ch,const AshenAnim::FTrack& T,float Dt){
  using namespace AshenRigCore;
  FNpcState& S=Ch.State;
  const auto& R=T.R;
  const FRig& Rig=Models[Ch.Model]->Rig;
  const FVector Target(R.Pos[0],R.Pos[1],R.Pos[2]);
  S.LastLive=R;
  const bool Returning=S.Physics||S.Dead;
  if(Returning){
   S.Physics=S.Dead=false;S.LastHit=-1.;S.Prop=0;S.From=S.Final;S.ReturnAge=0;
   Ch.Mixer=FMixer{};
  }
  const FVector Old=Ch.Location;
  const bool Snap=Returning||S.SampleAt<0||FVector::DistSquared(Target,Old)>64.*64.;
  if(S.SampleAt!=T.SeenAt||Snap){
   S.SampleDt=Snap?0.f:FMath::Clamp(float(T.SeenAt-S.SampleAt),.008f,.075f);
   S.SampleAt=T.SeenAt;
   S.Start=Old;S.Target=Target;S.StartRot=S.Rotation;
   S.TargetRot=Angles(R.Rot[0],R.Rot[1],R.Rot[2]);
  }
  const float Alpha=S.SampleDt>0?Saturate(float(Clock-S.SampleAt+Dt)/S.SampleDt):1.f;
  Ch.Location=FMath::Lerp(S.Start,S.Target,double(Alpha));
  S.Rotation=Slerp(S.StartRot,S.TargetRot,Alpha);
  const float Travel=Snap?-1.f:float(FVector::Dist2D(Old,Ch.Location));
  Ch.Mixer.Update(Rig,T,Clock,Dt,Options.BlendSeconds,Options.AttackBlendSeconds,false,Travel);
  NoteSequence(Ch,T);
  S.Final=Ch.Mixer.Pose;
  const V3 Place{float(Ch.Location.X),float(Ch.Location.Y),float(Ch.Location.Z)};
  PlaceRoot(Rig,S.Final,Place-S.Anchor,S.Rotation);
  if(S.ReturnAge<.18f){
   S.ReturnAge+=Dt;BlendFrom(S.From,S.Final,Smooth(S.ReturnAge/.18f));
  }
  DrawNpc(Ch,R.Weapon);
 }
 // Source plays a Hit_* sequence (base or layer) for every blow it accepts.
 void DetectHit(FCharacter& Ch,const AshenAnim::FTrack& T){
  const FModel& M=*Models[Ch.Model];
  auto IsHit=[&M](int32 Seq){
   return M.Labels.IsValidIndex(Seq)&&(M.Labels[Seq].StartsWith(TEXT("Hit_"))||M.Labels[Seq].StartsWith(TEXT("Crawl_Hit_")))&&
          !M.Labels[Seq].Contains(TEXT("electrocuted"));
  };
  int32 Seq=-1,Parity=0;float Cycle=0.f;
  if(IsHit(T.R.Sequence)){Seq=T.R.Sequence;Parity=T.R.Parity;Cycle=T.R.Cycle;}
  else for(const auto& L:T.Layers)if(L.Weight>.05f&&IsHit(L.Sequence)){Seq=L.Sequence;Cycle=L.Cycle;break;}
  if(Seq>=0&&(Seq!=Ch.HitSequence||Parity!=Ch.HitParity||Cycle<Ch.HitCycle-.3f)){
   Ch.State.LastHit=Clock;
   HitEvents.Add({Ch.Id,FVector(T.R.Pos[0],T.R.Pos[1],T.R.Pos[2]),false});
  }
  Ch.HitSequence=Seq;Ch.HitParity=Parity;Ch.HitCycle=Cycle;
 }
 // Only infer a missing death for a nearby combatant immediately after
 // contact. Scripted removals (Phenrig) and a stalled stream do not count.
 void TrackStrike(){
  if(!HandsActive||!Hands.Used)return;
  bool Strike=false;
  for(const auto& L:Hands.Mixer.Layers)if(L.Present&&L.Weight>.3f){
   const auto& Label=Models[Hands.Model]->Labels[L.Play.Sequence];
   if(Label.Contains(TEXT("attack"))||Label.Contains(TEXT("combo_sword_huge"))||
      Label.Contains(TEXT("ground_impal"))||Label.Contains(TEXT("slash"))||
      Label.Contains(TEXT("combo_sword_fall_noshield_out")))Strike=true;
  }
  if(!Strike)return;
  double Best=105.*2.54;
  FCharacter* Target=nullptr;
  for(auto& Ch:Npc)if(Ch.Active&&!Ch.State.Dead&&!Ch.State.Physics&&Clock-Ch.State.SampleAt<.15){
   const FVector Delta=Ch.Mesh.Component->Bounds.Origin-BodyView.GetLocation();
   const double D=Delta.Size();
   if(D<Best&&FVector::DotProduct(Delta,BodyView.GetRotation().GetForwardVector())>D*.76){
    Best=D;Target=&Ch;
   }
  }
  if(Target)Target->State.LastHit=Clock;
 }
 void TickNpc(float Dt){
  if(ChapterModels.Num()){
   for(const auto& T:Stream.Table.Tracks)if(T.Used&&T.SeenAt==Clock)LoadChapterModel(T.R.Model);
   for(const auto& R:Stream.Table.Ragdolls)LoadChapterModel(R.H.Model);
  }
  TrackStrike();
  // Seed the detached part before its companion replaces the live mesh.
  for(bool Parts:{true,false})for(const auto& R:Stream.Table.Ragdolls){
   const int32 I=FindModel(R.H.Model);
   if(Parts==(I>=0&&Models[I]->Fragment))TickRagdoll(R,Dt);
  }
  for(FCharacter& Ch:Npc)if(Ch.Used&&!Ch.State.Physics&&!Ch.State.Dead){
   const auto* T=Stream.Table.Find(Ch.Id,Ch.Serial);
   auto& S=Ch.State;
   const double Age=Clock-S.SampleAt;
   if(Ch.Active&&Age>.2&&Age<1.&&S.LastHit>=S.SampleAt-.55&&S.LastHit>=0&&
      LastPacketAt>S.SampleAt+.15&&(!T||T->SeenAt<=S.SampleAt)&&
      FVector::DistSquared(BodyView.GetLocation(),Ch.Mesh.Component->Bounds.Origin)<FMath::Square(135.*2.54)&&
      (Models[Ch.Model]->Path.EndsWith(TEXT("/npc_undead.mdl"))||Models[Ch.Model]->Path.EndsWith(TEXT("/npc_necroguard.mdl")))){
    auto R=S.LastLive;
    R.Rot[1]=-float((BodyView.GetLocation()-ToGame(R.Pos)).Rotation().Yaw);
    TickCorpse(Ch,R,0.f);
    if(S.Dead){
     if(!Ch.DeathSeen)HitEvents.Add({Ch.Id,Ch.Location,true});
     Ch.DeathSeen=true;
     Note(FString::Printf(TEXT("RIG missing after hit id=%d/%d fallback=fall"),Ch.Id,Ch.Serial));
     continue;
    }
   }
   if((!T&&Age>.25)||(T&&Clock-T->SeenAt>Options.StaleSeconds+.45))Ch.Unbind();
  }
  for(const auto& T:Stream.Table.Tracks){
   const auto& R=T.R;
   if(!T.Used||(R.Flags&AshenAnim::kViewModel)||Clock-T.SeenAt>Options.StaleSeconds+.45)continue;
   const bool Dead=(R.Flags&AshenAnim::kDead)!=0;
   // A stale AN01 must not rebind the source model over its cut variant.
   bool Covered=false;
   for(auto& Old:Npc)if(Old.Used&&Old.Id==R.Id&&Old.Serial==R.Serial){
    const auto& Prev=Old.State;
    if(Prev.Physics&&Dead&&!Old.DeathSeen){
     HitEvents.Add({R.Id,FVector(R.Pos[0],R.Pos[1],R.Pos[2]),true});
     Old.DeathSeen=true;
    }
    Covered=(Prev.Physics&&(Dead||Models[Old.Model]->RagBase||T.SeenAt<=Prev.LastRag||
             Clock-Prev.LastRag<.08||(R.Flags&AshenAnim::kHidden)))||
            (Prev.Dead&&!Dead&&T.SeenAt<=Prev.DeathAt);
    break;
   }
   if(Covered)continue;
   const int32 Index=Dead?FindModel(R.Model):Usable(R);
   if(Index<0||!MaterialsReady(Index))continue;
   FCharacter* Ch=NpcSlot(R.Id,R.Serial,Index);
   if(!Ch){NoteOff(R,EWhy::Slots);continue;}
   FNpcState& S=Ch->State;
   if(Dead){
    if(!Ch->DeathSeen&&Ch->Active)HitEvents.Add({R.Id,FVector(R.Pos[0],R.Pos[1],R.Pos[2]),true});
    Ch->DeathSeen=true;
    if(!S.Dead){AnchorNpc(*Ch,R.Pos);TickCorpse(*Ch,R,0.f);}
    continue;
   }
   if(R.Flags&AshenAnim::kHidden){Ch->Unbind();continue;}
   if(Clock-T.SeenAt>.12&&Ch->Active)continue; // freeze through short AN01 gaps
   AnchorNpc(*Ch,R.Pos);
   DetectHit(*Ch,T);
   TickLive(*Ch,T,Dt);
  }
  // A lifeState record can be the last one for this NPC.
  for(FCharacter& Ch:Npc)if(Ch.Used&&Ch.State.Dead)
   TickCorpse(Ch,AshenAnim::FRecord{},Dt);
 }
 void HideAll(){
  HandsActive=false;
  HideLegacy=true;Traversal=OnRope=Mantling=false;ArmReveal=0;HandReveal=1;
  Hands.Unbind();Body.Unbind();Sword.Hide();
  for(FCharacter& Ch:Npc)if(Ch.Used)Ch.Unbind();
 }

public:
 FAshenRigOptions Options;
 struct FHitEvent {int32 Id;FVector SourceFeet;bool Death;};
 TArray<FHitEvent> HitEvents; // filled by Tick, emptied by the caller

 void Note(const FString& Line) const{
  if(Log)Log(Line);
  else UE_LOG(LogTemp,Display,TEXT("%s"),*Line);
 }
 bool IsLoaded() const{return Models.Num()>0&&Stream.IsOpen();}

 // Reads Dir/manifest.json and its RIG1 files and opens the AN01 socket.
 // Any failure leaves the module inactive.
 bool Load(UWorld* InWorld,const FString& Dir,const TMap<FString,UMaterialInterface*>& InMaterials,
           TFunction<void(const FString&)> InLog,int32 Port=28021){
  Shutdown();
  Log=MoveTemp(InLog);
  // RB_BODY=1 still explicitly selects the legacy baked actor in AshenFight.
  const FString Mode=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_BODY"));
  BodyEnabled=Mode!=TEXT("0")&&Mode!=TEXT("1");
  if(!BodyEnabled)Note(Mode==TEXT("1")?TEXT("RIG body off legacy RB_BODY=1"):TEXT("RIG body off RB_BODY=0"));
  World=InWorld;
  ChapterDir=FPaths::GetPath(Dir)/TEXT("L01Rig");
  for(const char* Path:{"models/npc/guard/npc_guard.mdl","models/npc/ghoul/npc_ghoul.mdl",
                        "models/npc/villager_male/npc_villager_male.mdl","models/npc/villager_female/npc_villager_female.mdl",
                        "models/npc/cyclope_undead/npc_cyclope_undead.mdl","models/npc/horse/horse.mdl",
                        "models/npc/pig/pig.mdl","models/npc/crow/npc_crow.mdl"})
   ChapterModels.Add(AshenAnim::HashPath(Path),FString(UTF8_TO_TCHAR(Path)));
  for(const TPair<FString,UMaterialInterface*>& Pair:InMaterials)SetMaterial(Pair.Key,Pair.Value);
  FString Text;
  TSharedPtr<FJsonObject> Root;
  if(!FFileHelper::LoadFileToString(Text,*(Dir/TEXT("manifest.json")))||
     !FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Text),Root)||!Root.IsValid()){
   Note(TEXT("RIG1 inactive: no readable manifest"));return false;
  }
  const TSharedPtr<FJsonObject>* Table=nullptr;
  if(!Root->TryGetObjectField(TEXT("models"),Table)){Note(TEXT("RIG1 inactive: manifest without models"));return false;}
  for(const auto& Pair:(*Table)->Values){
   const TSharedPtr<FJsonObject>* Entry=nullptr;
   if(Pair.Value.IsValid()&&Pair.Value->TryGetObject(Entry))LoadModel(Dir,FString(Pair.Key),**Entry);
  }
  if(!Models.Num()){Note(TEXT("RIG1 inactive: no usable model"));return false;}
  if(!Stream.Open(Port)){Note(FString::Printf(TEXT("RIG1 inactive: AN01 port %d unavailable"),Port));return false;}
  Note(FString::Printf(TEXT("RIG1 loaded models=%d AN01 port=%d"),Models.Num(),Port));
  return true;
 }
 // Only request sections not already supplied by private texture exports.
 TArray<FString> MaterialNames() const{
  TArray<FString> Out;
  for(const TUniquePtr<FModel>& M:Models)
   for(const FString& Name:M->SectionNames)if(!Materials.Contains(Name))Out.AddUnique(Name);
  return Out;
 }
 // Call before the model is first shown (applied when its mesh is bound).
 void SetMaterial(const FString& Name,UMaterialInterface* Material){
  if(Material)Materials.Add(Name,TStrongObjectPtr<UMaterialInterface>(Material));
  else Materials.Remove(Name);
  for(const TUniquePtr<FModel>& M:Models)FindMissingMaterial(*M);
 }
 // Once per frame. Camera is the world camera; Dt=0 while Source is paused
 // (freezes poses and staleness). Allowed=false hides everything.
 void Tick(float Dt,const FTransform& Camera,float WorldVerticalTan=.6873f,bool Allowed=true){
  if(!IsLoaded())return;
  Dt=FMath::Clamp(Dt,0.f,.1f);
  Clock+=Dt;
  const int32 Received=Stream.Poll(Clock);
  StatsPackets+=uint32(Received);
  if(Received>0)LastPacketAt=Clock;
  if(!Allowed){HideAll();return;}
  const double Begin=FPlatformTime::Seconds();
  const bool Had=HandsActive;
  SelectArms(Dt);
  TickHands(Dt,Camera,WorldVerticalTan);
  if(BodyEnabled)TickBody(Dt);
  TickNpc(Dt);
  const double End=FPlatformTime::Seconds();
  // One line whenever the hands change owner.
  if(!LoggedHands||Had!=HandsActive){
   LoggedHands=true;
   Note(HandsActive?FString(TEXT("RIG hands ACTIVE skeleton drives the view model"))
                   :HideLegacy?FString(TEXT("RIG hands viewmodel hidden"))
                   :FString::Printf(TEXT("RIG hands old-path reason=%s"),WhyText(HandsWhy)));
  }
  StatsSeconds+=End-Begin;StatsFrames++;
  if(StatsAt==0.)StatsAt=End;
  else if(End-StatsAt>=5.){
   int32 Shown=0;
   for(const FCharacter& Ch:Npc)if(Ch.Active)Shown++;
   Note(FString::Printf(TEXT("RIG stats an01_packets=%u hands=%d npc=%d skin_ms=%.2f"),
    StatsPackets,HandsActive?1:0,Shown,1000.*StatsSeconds/FMath::Max(StatsFrames,1)));
   StatsAt=End;StatsSeconds=0.;StatsFrames=0;StatsPackets=0;
  }
 }
 // Compatibility for callers built before RG01. Falls stay on the rig.
 void Yield(int32,int32){}
 // Suppress baked hands even while the skeleton intentionally shows none.
 bool IsHandsActive() const{return HandsActive||HideLegacy;}
 void SetBodyCamera(uint32 Q,const FTransform& Camera,const FVector& SourceFeet,bool Attached){
  CameraQ=Q;BodyView=Camera;BodyAttached=Attached;
  BodyFeet=FVector(SourceFeet.X-1408.,320.-SourceFeet.Y,SourceFeet.Z+416.)*2.54;
 }
 void SetSwordDrawn(bool Value){SwordDrawn=Value;}
 // True: this module renders that NPC; the caller hides its own actor.
 bool IsActive(int32 Id,int32 Serial) const{
  if(Id<=0)return false;
  for(const FCharacter& Ch:Npc)if(Ch.Active&&((Ch.Id==Id&&Ch.Serial==Serial)||
     (Ch.State.Prop==Id&&Ch.State.PropSerial==Serial)))return true;
  return false;
 }
 // New scene generation: forget samples and bindings. Same value: no-op.
 void Reset(uint32 NewGeneration){
  if(NewGeneration==Generation)return;
  Generation=NewGeneration;
  Stream.Flush();LastPacketAt=-1.;
  HideAll();
  NextHandsNote=NextBodyNote=0.;HandLayers.Reset();BodyLayers.Reset();BodyAttached=false;
  Logged.Reset();LoggedHands=false;HandsWhy=EWhy::NoRecord;
 }
 void Shutdown(){
  HideAll();
  Stream.Close();
  auto Drop=[](FMesh& Mesh){
   if(!IsEngineExitRequested())if(AActor* A=Mesh.Actor.Get())A->Destroy();
   Mesh=FMesh();
  };
  Drop(Hands.Mesh);Drop(Body.Mesh);Drop(Sword);
  for(FCharacter& Ch:Npc){Drop(Ch.Mesh);Drop(Ch.Blade);Drop(Ch.Quiver);}
  ChapterModels.Reset();ChapterManifest.Reset();
  Models.Reset();Materials.Reset();Logged.Reset();
  NextHandsNote=NextBodyNote=0.;HandLayers.Reset();BodyLayers.Reset();BodyAttached=false;
  Clock=0.;LastPacketAt=-1.;Generation=0;LoggedHands=false;HandsWhy=EWhy::NoRecord;
  StatsAt=StatsSeconds=0.;StatsFrames=0;StatsPackets=0;
 }
};
#endif
