#pragma once

// RIG1 skeletons driven by AN01 (Docs/ANIMACJA.md): load, sample, CPU skinning
// and one ProceduralMesh per rendered character. AshenRigCore is plain C++
// (host-testable with ASHEN_RIG_HOST) and works in Source units and axes.
#include "AshenAnimStream.h"
#include "AshenFace.h"
#include "AshenSlow.h"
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
  // Pack non-zero weights first so W1==0 guarantees a single rigid bone.
  for(int I=0;I<4;I++)
   for(int J=I+1;J<4;J++)
    if(V.Weight[J]>V.Weight[I]){std::swap(V.Weight[I],V.Weight[J]);std::swap(V.Bone[I],V.Bone[J]);}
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
 const size_t ClipStart=In.At+size_t(Nc)*92;
 size_t Remaining=Size-ClipStart; // exporter stores each clip once, after the directory
 Rig.Clips.resize(Nc);
 for(FClip& C:Rig.Clips){
  int32_t Anim;uint32_t Frames,Flags,Source;uint64_t Offset;
  if(!In.Name(C.Name,64)||!In.Read(&Anim,4)||!In.Read(&C.Fps,4)||!In.Read(&Frames,4)||
     !In.Read(&Flags,4)||!In.Read(&Source,4)||!In.Read(&Offset,8))return false;
  const uint64_t Bytes=uint64_t(Frames)*Nb*28;
  if(!Frames||Frames>100000||!std::isfinite(C.Fps)||Offset<ClipStart||Offset>Size||Bytes>Size-Offset||Bytes>Remaining)return false;
  Remaining-=size_t(Bytes);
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

// Closes the shoulder end of both sleeves of player_basic with a shallow cap.
// Their torso is pulled out of the downward view, so the hole would show.
inline void CapSleeves(FRig& Rig){
 const auto Section=std::find_if(Rig.Sections.begin(),Rig.Sections.end(),
  [](const FSection& S){return S.Material=="player_leather_2";});
 if(Section==Rig.Sections.end())return;
 std::map<std::array<int,3>,uint32_t> Canonical;
 std::vector<uint32_t> Weld;
 for(const auto& V:Rig.Vertices)
  Weld.push_back(Canonical.emplace(std::array<int,3>{int(std::round(V.Pos.X*1000)),int(std::round(V.Pos.Y*1000)),
   int(std::round(V.Pos.Z*1000))},uint32_t(Weld.size())).first->second);
 std::map<std::pair<uint32_t,uint32_t>,std::array<uint32_t,3>> Edges;
 for(size_t I=Section->First;I<Section->First+Section->Count;I+=3)for(int J=0;J<3;J++){
  const uint32_t A=Rig.Indices[I+J],B=Rig.Indices[I+(J+1)%3];
  auto& E=Edges[std::minmax(Weld[A],Weld[B])];
  E[0]=A;E[1]=B;++E[2];
 }
 std::vector<uint32_t> Extra;
 for(const float Side:{1.f,-1.f}){
  std::vector<std::array<uint32_t,3>> Rim;
  V3 Sum{};
  for(const auto& Pair:Edges)if(Pair.second[2]==1){
   const V3 P=Rig.Vertices[Pair.second[0]].Pos;
   if(P.X*Side<=0.f||P.X*Side>12.f)continue;
   Rim.push_back(Pair.second);Sum=Sum+P;
  }
  if(Rim.size()<3)continue;
  Sum=Sum*(1.f/float(Rim.size()));
  // Cloth from the middle of the upper arm; the rim itself touches the
  // border of the texture islands.
  const FVertex* Cloth=nullptr;
  for(size_t I=Section->First;I<Section->First+Section->Count;I++){
   const FVertex& V=Rig.Vertices[Rig.Indices[I]];
   if(V.Pos.X*Side>0.f&&V.Normal.Z>.5f&&(!Cloth||std::fabs(std::fabs(V.Pos.X)-11.f)<std::fabs(std::fabs(Cloth->Pos.X)-11.f)))Cloth=&V;
  }
  if(!Cloth)continue;
  const float U=Cloth->U,W=Cloth->V;
  auto Add=[&](FVertex V){
   const V3 Out=V.Pos-Sum;
   V.Normal=Unit(V3{-Side*3.f,Out.Y,Out.Z});V.Tangent=Unit(Cross(V.Normal,{0,0,1}));
   V.U=U+Out.Y*.008f;V.V=W+Out.Z*.008f;
   Rig.Vertices.push_back(V);
   return uint32_t(Rig.Vertices.size()-1);
  };
  FVertex Mid=Rig.Vertices[Rim[0][0]];
  Mid.Pos=Sum-V3{1.5f*Side,0,0};
  const uint32_t Center=Add(Mid);
  for(const auto& E:Rim){
   const uint32_t A=Add(Rig.Vertices[E[0]]),B=Add(Rig.Vertices[E[1]]);
   Extra.insert(Extra.end(),{B,A,Center});
  }
 }
 const uint32_t At=Section->First+Section->Count;
 Rig.Indices.insert(Rig.Indices.begin()+At,Extra.begin(),Extra.end());
 Section->Count+=uint32_t(Extra.size());
 for(auto& Next:Rig.Sections)if(Next.First>=At&&&Next!=&*Section)Next.First+=uint32_t(Extra.size());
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
 const float W0=V.Weight[0],W1=V.Weight[1];
 if(W1==0.f){
  const M34& S0=Skin[V.Bone[0]];
  Pos=MulPoint(S0,V.Pos);Normal=MulDir(S0,V.Normal);Tangent=MulDir(S0,V.Tangent);
  return;
 }
 const float W2=V.Weight[2],W3=V.Weight[3];
 const float* S0=Skin[V.Bone[0]].M;
 const float* S1=Skin[V.Bone[1]].M;
 M34 T;
 if(W2==0.f){
  for(int J=0;J<12;J++)T.M[J]=S0[J]*W0+S1[J]*W1;
 }else if(W3==0.f){
  const float* S2=Skin[V.Bone[2]].M;
  for(int J=0;J<12;J++)T.M[J]=S0[J]*W0+S1[J]*W1+S2[J]*W2;
 }else{
  const float* S2=Skin[V.Bone[2]].M;
  const float* S3=Skin[V.Bone[3]].M;
  for(int J=0;J<12;J++)T.M[J]=S0[J]*W0+S1[J]*W1+S2[J]*W2+S3[J]*W3;
 }
 Pos=MulPoint(T,V.Pos);Normal=MulDir(T,V.Normal);Tangent=MulDir(T,V.Tangent);
}

// Model space -> camera space (X forward, Y left, Z up), as Tools/firstperson.py.
// bone: the camera is SK_Camera_Eyes (bone axes X forward, Y down, Z left).
// delta: the model origin is the camera at rest and the camera then follows
// the bone fully: point = rest * inverse(pose) * point.
// game: C_BaseViewModel::CalcViewModelView (client.dll 242044e0). The model
// keeps a constant offset from the eye (CameraAdd in the spawn pose, server.dll
// 223dd286) and follows only part of the view angles. The animated camera
// bone is never used.
struct FView {
 bool Bone=true,Game=false;
 M34 Eye,Rest;
 M34 Turn; // view model axes on the axes of the view
 V3 Add;   // the eye in view model space
 // Rotation of the eye pose undone: the direction on the bone's own axes.
 V3 Local(V3 D) const{
  return {Eye.M[0]*D.X+Eye.M[4]*D.Y+Eye.M[8]*D.Z,
          Eye.M[1]*D.X+Eye.M[5]*D.Y+Eye.M[9]*D.Z,
          Eye.M[2]*D.X+Eye.M[6]*D.Y+Eye.M[10]*D.Z};
 }
 V3 Dir(V3 D) const{
  if(Game)return MulDir(Turn,D);
  const V3 A=Local(D);
  return Bone?V3{A.X,A.Z,-A.Y}:MulDir(Rest,A);
 }
 V3 Point(V3 P) const{
  if(Game)return MulDir(Turn,P)-Add;
  const V3 A=Local(P-Origin(Eye));
  return Bone?V3{A.X,A.Z,-A.Y}:MulPoint(Rest,A);
 }
 M34 Matrix() const{
  if(Game){
   M34 M=Turn;
   M.M[3]-=Add.X;M.M[7]-=Add.Y;M.M[11]-=Add.Z;
   return M;
  }
  const M34 Inv=InvertRigid(Eye);
  if(!Bone)return Mul(Rest,Inv);
  M34 M;
  for(int C=0;C<4;++C){
   M.M[0+C]=Inv.M[0+C];
   M.M[4+C]=Inv.M[8+C];
   M.M[8+C]=-Inv.M[4+C];
  }
  return M;
 }
};

// Local animation time, in cycles of the current sequence.
struct FPlayback {
 bool Started=false;
 int Sequence=-1,Parity=0;
 float Phase=0.f,AnchorCycle=0.f;
 double AnchorClock=0.;

 // The first-person clock can slow down tenfold during an execution,
 // while AL01 still reports rate=1. A distinct cycle, not each UDP
 // packet, is a new animation sample. Predict at most one sample ahead.
 float SampleStep=0.f,SamplePeriod=0.f;
 void FollowShot(int Seq,float Cycle,float Speed,bool Finished,double Clock){
  const float Sign=Speed<0.f?-1.f:1.f;
  const float Delta=(Cycle-AnchorCycle)*Sign;
  if(!Started||Finished||Delta<-.3f){
   Started=true;Sequence=Seq;AnchorCycle=Phase=Cycle;AnchorClock=Clock;
   SampleStep=SamplePeriod=0.f;
   return;
  }
  if(Delta>0.f){
   SampleStep=Delta;SamplePeriod=float(Clock-AnchorClock);
   AnchorCycle=Cycle;AnchorClock=Clock;
  }
  const float Rate=SamplePeriod>0.f?std::min(std::fabs(Speed),SampleStep/SamplePeriod):0.f;
  // Do not turn a missed burst into permission to predict a long swing.
  const float Limit=std::min(SampleStep,std::fabs(Speed)*.03f);
  const float Lead=std::min(Limit,float(Clock-AnchorClock)*Rate);
  // Never replay the impact when the next packet catches up with us.
  const float Target=std::clamp(AnchorCycle+Sign*Lead,0.f,1.f);
  Phase=Sign>0.f?std::max(Phase,Target):std::min(Phase,Target);
 }

 // The same shot on a steady clock: run at the clip's own speed and let the
 // samples (every second tick, arriving in bursts) only steer it. Never
 // backwards, never more than one sample ahead of Source.
 void SteerShot(int Seq,float Cycle,float Speed,double Clock,float Dt){
  const float Sign=Speed<0.f?-1.f:1.f,Delta=(Cycle-AnchorCycle)*Sign;
  if(!Started||Seq!=Sequence||Delta<-.3f){
   Started=true;Sequence=Seq;AnchorCycle=Phase=Cycle;AnchorClock=Clock;
   SampleStep=SamplePeriod=0.f;
   return;
  }
  if(Delta>0.f){
   SampleStep=Delta;SamplePeriod=float(Clock-AnchorClock);
   AnchorCycle=Cycle;AnchorClock=Clock;
  }
  float Rate=std::fabs(Speed);
  if(SamplePeriod>.06f)Rate=std::min(Rate,SampleStep/SamplePeriod); // slow motion without AshenSlow.h
  const float Lead=Rate*std::min(float(Clock-AnchorClock),.03f);
  const float Step=Rate*Dt,Error=(AnchorCycle+Sign*Lead-Phase)*Sign-Step;
  const float Move=std::max(0.f,Step+Error*(1.f-std::exp(-Dt/.09f)));
  const float Most=std::max(0.f,(AnchorCycle-Phase)*Sign+Rate*.03f);
  Phase=std::clamp(Phase+Sign*std::min(Move,Most),0.f,1.f);
 }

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

// A physical bone in the world: sparse and unordered. Convert them into locals
// against the *current* physical parents. Fingers etc. keep the last locals.
struct FWorldBone {int Bone=0;V3 Pos;Q4 Rot;};
inline bool PhysicsPose(const FRig& Rig,const FWorldBone* Bones,size_t Count,V3 Anchor,FPose& Pose){
 const FWorldBone* ByBone[256]={};
 if(Rig.Bones.size()>256||Pose.Pos.size()!=Rig.Bones.size())return false;
 for(size_t I=0;I<Count;++I){
  const auto& B=Bones[I];
  if(size_t(B.Bone)>=Rig.Bones.size())return false;
  ByBone[B.Bone]=&B;
 }
 M34 Global[256];
 Q4 Rotation[256];
 for(size_t I=0;I<Rig.Bones.size();++I){
  const int Parent=Rig.Bones[I].Parent;
  if(const auto* B=ByBone[I]){
   V3 P=B->Pos-Anchor;
   Rotation[I]=B->Rot;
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

// RG01
inline bool PhysicsPose(const FRig& Rig,const AshenAnim::FRagdoll& R,V3 Anchor,FPose& Pose){
 FWorldBone Bones[AshenAnim::kMaxRagBones];
 const size_t Count=std::min(size_t(R.H.Count),size_t(AshenAnim::kMaxRagBones));
 for(size_t I=0;I<Count;++I){
  const auto& B=R.Bones[I];
  Bones[I]={B.Bone,V3{B.Pos[0],B.Pos[1],B.Pos[2]},Angles(B.Rot[0],B.Rot[1],B.Rot[2])};
 }
 return PhysicsPose(Rig,Bones,Count,Anchor,Pose);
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

// Slowed playback: layer weights change once per server tick, which would be
// a visible step several times a second.
inline bool GlideWeights=false;
// Source blends a new layer in over 1/15 s and an old one out over 0.3 s, but
// its weights arrive every second tick (0.22, 0.68, 1): the client draws the
// line between them. RB_SWING_SMOOTH=0: the raw steps.
inline bool SmoothShots=true;
// Use the action state and layer slots of the plugin. RB_ACTION=0: by name.
inline bool UseAction=true;
inline constexpr float BlendInRate=15.f,BlendOutRate=1.f/.3f;
// One instance per entity/serial. Keep the cross-fade of the base independent
// of the overlays: a new attack uses its transmitted weight on the first frame.
struct FMixer {
 struct FOverlay {
  FPlayback Play;
  int Order=0,Slot=-1;
  float Weight=0,FadeAge=0,FadeTime=0;
  float PriorPhase=0,Correction=1;
  float Sent=0;double SentAt=0.; // last weight from Source
  bool Present=false,Rising=false;
  float Start=0,Target=0,Shown=0,Age=0,Speed=0; // Glide only
 };
 FPlayback Play;
 FPose Base,From,Pose,Local,Row,Temp,Prior;
 std::vector<FOverlay> Layers;
 float BlendAt=0,BlendFor=0;

 // Cache only the sampled layer. Its contribution still depends on the
 // current pose and all preceding layers, so Accumulate must run every time.
 struct FAutoStats {uint32_t Hits=0,Misses=0;};
 struct FAutoPose {
  const FRig* Model=nullptr;
  int Sequence=-1,Clips[4]={};
  float X=0,Y=0;
  FPose Value;
 };
 std::vector<FAutoPose> AutoPoses;

 // Characters only, set before Update: seconds one server step takes on
 // screen. The game client interpolates layer weights and pose parameters
 // between two server samples, and an outgoing base sequence keeps playing
 // while it fades. 0 applies every step at once (hands, body).
 float Glide=0.f;
 struct FPast {int Sequence;float Phase,Speed,Age,Time;};
 std::vector<FPast> Past;
 float LastSpeed=0.f,ParamAge=0.f,ParamNow[24]={},ParamFrom[24]={},ParamTo[24]={};
 bool HasParam=false;
 const float* GlideParameters(const FRig& Rig,const float* To,float Dt){
  if(!HasParam){
   HasParam=true;ParamAge=Glide;
   for(int I=0;I<24;++I)ParamNow[I]=ParamFrom[I]=ParamTo[I]=To[I];
  }else if(std::memcmp(To,ParamTo,sizeof ParamTo)!=0){
   ParamAge=0.f;
   std::memcpy(ParamFrom,ParamNow,sizeof ParamNow);std::memcpy(ParamTo,To,sizeof ParamTo);
  }
  ParamAge+=Dt;
  const float A=std::min(ParamAge/Glide,1.f);
  for(int I=0;I<24;++I){
   float D=ParamTo[I]-ParamFrom[I];
   // An angle such as move_yaw takes the short way round.
   const bool Turn=size_t(I)<Rig.Parameters.size()&&Rig.Parameters[I].Loop>0.f&&
    std::fabs(std::fabs(Rig.Parameters[I].End-Rig.Parameters[I].Start)-Rig.Parameters[I].Loop)<1.f;
   if(Turn)D-=std::floor(D+.5f);
   float V=A<1.f?ParamFrom[I]+D*A:ParamTo[I];
   if(Turn&&A<1.f)V-=std::floor(V);
   ParamNow[I]=V;
  }
  return ParamNow;
 }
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
             float BlendSeconds=.15f,float AttackSeconds=.07f,bool UnarmedIdle=false,float Travel=-1.f,bool PlayerClock=false,
             FAutoStats* AutoStats=nullptr){
  const AshenAnim::FRecord& R=Track.R;
  const bool Gliding=Glide>0.f&&Rig.Bind.Pos.size()==Rig.Bones.size();
  const float* Params=Track.HasParams?Track.Params.Param:nullptr;
  if(Gliding&&Params)Params=GlideParameters(Rig,Params,Dt);
  const FSequence& S=Rig.Sequences[R.Sequence];
  const FGrid Grid(Rig,S,Params);
  const int Prev=Play.Sequence;
  const float PrevPhase=Play.Phase;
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
   const float Hint=std::min(S.FadeIn,Rig.Sequences[Prev].FadeOut);
   if(Gliding){
    if(Past.size()>=3)Past.pop_back();
    if(Hint>0.f)Past.insert(Past.begin(),{Prev,PrevPhase,LastSpeed,0.f,Hint});
   }else{
   From=Base;BlendAt=0;
   BlendFor=std::min(S.Attack?std::min(AttackSeconds,.035f):BlendSeconds,std::max(.04f,Hint));
   }
  }
  LastSpeed=Rate*Speed;
  if(Rig.Bind.Pos.size()==Rig.Bones.size()){
   Base=Rig.Bind;
   Apply(Rig,S,Grid,Params,Base,Play.Phase,1.f,Clock);
   // first_basic idle01 reverses the local axes of the right phalanges.
   // Use neutral digits underneath partial unarmed layers, never on a sword.
   if(UnarmedIdle)for(int I:Rig.RightDigits){
    Base.Pos[I]=Rig.Bind.Pos[I];Base.Rot[I]=Rig.Bind.Rot[I];
   }
  }else Grid.Evaluate(Rig,Play.Phase,Base,Row,Temp); // legacy manifest
  // The newest outgoing sequence first, the oldest on top, as in the client.
  for(FPast& P:Past){
   const FSequence& Old=Rig.Sequences[P.Sequence];
   P.Age+=Dt;P.Phase+=P.Speed*Dt;
   P.Phase=(Old.Flags&Looping)?P.Phase-std::floor(P.Phase):Saturate(P.Phase);
   Apply(Rig,Old,FGrid(Rig,Old,Params),Params,Base,P.Phase,1.f-Smooth(P.Age/P.Time),Clock);
  }
  while(!Past.empty()&&Past.back().Age>=Past.back().Time)Past.pop_back();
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
   const int Slot=PlayerClock&&UseAction?AshenAnim::LayerSlot(L.Flags):-1;
   if(Slot>=0){
    // The place in m_AnimOverlay names a layer for as long as it lives, also
    // when the same blow is repeated over its own fading predecessor.
    for(FOverlay& O:Layers)if(!O.Present&&O.Slot==Slot&&O.Play.Sequence==L.Sequence){Match=&O;break;}
   }else
   for(FOverlay& O:Layers)if(!O.Present&&O.Play.Sequence==L.Sequence){
    Match=&O;
    // Orders only move down. Both lists are sorted, so of two copies of a
    // repeated blow the older one takes the older layer.
    if(O.Order==L.Order||(PlayerClock&&SmoothShots&&O.Order>L.Order))break;
   }
   if(!Match){Layers.emplace_back();Match=&Layers.back();}
   FOverlay& O=*Match;
   O.Present=true;O.Order=L.Order;O.Slot=Slot;O.FadeTime=0;
   if(PlayerClock&&SmoothShots){
    // A little faster than Source, so a late sample is caught up.
    const float Up=O.Weight+Dt*BlendInRate*1.5f,Down=O.Weight-Dt*BlendOutRate*1.5f;
    if(L.Weight!=O.Sent){O.Rising=L.Weight>O.Sent;O.Sent=L.Weight;O.SentAt=Clock;}
    const float Ahead=O.Rising?BlendInRate*std::min(float(Clock-O.SentAt),.03f):0.f;
    O.Weight=std::clamp(std::min(1.f,L.Weight+Ahead),Down,Up);
   }else
   O.Weight=GlideWeights?O.Weight+(L.Weight-O.Weight)*(1.f-std::exp(-Dt/.02f)):L.Weight;
   if(Gliding){
    // The first sample of a character is shown as it is.
    if(Prev<0)O.Start=O.Target=L.Weight;
    else if(O.Target!=L.Weight){O.Start=O.Shown;O.Target=L.Weight;O.Age=0;}
    O.Age+=Dt;
    O.Weight=O.Shown=O.Start+(O.Target-O.Start)*std::min(O.Age/Glide,1.f);
    O.Speed=L.Rate*FGrid(Rig,Rig.Sequences[L.Sequence],Params).Speed(Rig);
   }
   const FSequence& Seq=Rig.Sequences[L.Sequence];
   const bool Finished=(L.Flags&AshenAnim::kLayerFinished)!=0;
   const bool Loop=!Finished&&((L.Flags&AshenAnim::kLayerLoop)||(Seq.Flags&Looping));
   if(PlayerClock&&(L.Flags&AshenAnim::kLayerReliable)&&
      !(L.Flags&AshenAnim::kLayerLoop)&&!(Seq.Flags&Looping)){
    const float ShotSpeed=L.Rate*FGrid(Rig,Seq,Params).Speed(Rig);
    if(SmoothShots)O.Play.SteerShot(L.Sequence,L.Cycle,ShotSpeed,Clock,Dt);
    else O.Play.FollowShot(L.Sequence,L.Cycle,ShotSpeed,Finished,Clock);
    O.Correction=1.f;
    continue;
   }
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
   O.Correction=std::min(1.f,O.Correction+Dt/(Gliding?Glide:.035f));
  }
  // Compacting orders must never put an outgoing layer above a new blow.
  if(Gliding){
   // An outgoing layer keeps its place: dropping a full-weight reaction under
   // the attack it covered would be a step of its own. New ones start on top.
   for(size_t I=1;I<Layers.size();++I)if(Layers[I].Present)
    for(size_t J=I,K=I;K-->0;)if(Layers[K].Present){
     if(Layers[K].Order<=Layers[J].Order)break;
     std::swap(Layers[K],Layers[J]);J=K;
    }
  }else std::sort(Layers.begin(),Layers.end(),[](const FOverlay& A,const FOverlay& B){
   return A.Present==B.Present?A.Order<B.Order:A.Present<B.Present;
  });
  for(FOverlay& O:Layers){
   const FSequence& Seq=Rig.Sequences[O.Play.Sequence];
   float W=O.Weight;
   if(!O.Present&&Gliding){
    // Gone from the server: down to zero over the next step, still moving.
    if(O.FadeTime==0.f){O.FadeAge=0;O.FadeTime=Glide;}
    O.FadeAge+=Dt;O.Play.Phase+=O.Speed*Dt;
    O.Play.Phase=(Seq.Flags&Looping)?O.Play.Phase-std::floor(O.Play.Phase):Saturate(O.Play.Phase);
    O.Shown=W*=1.f-Saturate(O.FadeAge/O.FadeTime);
   }else if(!O.Present){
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
  if(Params)for(size_t I=0;I<Rig.AutoPlay.size();++I){
   const int Index=Rig.AutoPlay[I];
   const FSequence& Seq=Rig.Sequences[Index];
   const FGrid AutoGrid(Rig,Seq,Params);
   // The grid uses the glided parameters. Only a one-frame grid with no
   // child layers is independent of Clock (its sampling phase is zero).
   if(AutoStats&&Seq.AutoLayers.empty()&&std::all_of(std::begin(AutoGrid.Clip),std::end(AutoGrid.Clip),
      [&](int C){return Rig.Clips[C].Frames==1;})){
    if(AutoPoses.size()!=Rig.AutoPlay.size())AutoPoses.resize(Rig.AutoPlay.size());
    FAutoPose& Saved=AutoPoses[I];
    if(Saved.Model==&Rig&&Saved.Sequence==Index&&Saved.X==AutoGrid.X&&Saved.Y==AutoGrid.Y&&
       std::memcmp(Saved.Clips,AutoGrid.Clip,sizeof Saved.Clips)==0){
     ++AutoStats->Hits;
    }else{
     ++AutoStats->Misses;
     Saved.Model=&Rig;Saved.Sequence=Index;Saved.X=AutoGrid.X;Saved.Y=AutoGrid.Y;
     std::memcpy(Saved.Clips,AutoGrid.Clip,sizeof Saved.Clips);
     AutoGrid.Evaluate(Rig,0.f,Saved.Value,Row,Temp);
    }
    Accumulate(Pose,Saved.Value,Seq,1.f);
    continue;
   }
   Apply(Rig,Seq,AutoGrid,Params,Pose,float(std::fmod(Clock*AutoGrid.Speed(Rig),1.)),1.f,Clock);
  }
 }
};

} // namespace AshenRigCore

#ifndef ASHEN_RIG_HOST
#include "CoreMinimal.h"
#include "Async/ParallelFor.h"
#include "Async/Async.h"
#include "ImageCore.h"
#include "Engine/Texture2DDynamic.h"
#include "TextureResource.h"
#include "RenderingThread.h"
#include "RHICommandList.h"
#include "Dom/JsonObject.h"
#include "Engine/World.h"
#include "Engine/StaticMeshActor.h"
#include "Components/StaticMeshComponent.h"
#include "Components/DirectionalLightComponent.h"
#include "Components/LocalLightComponent.h"
#include "UObject/UObjectIterator.h"
#include "EngineUtils.h"
#include "StaticMeshResources.h"
#include "GameFramework/Actor.h"
#include "Materials/MaterialInterface.h"
#include "Materials/MaterialInstanceDynamic.h"
#include "Engine/Texture2D.h"
#include "ImageUtils.h"
#include "Misc/FileHelper.h"
#include "Misc/Paths.h"
#include "AshenRigMesh.h"
#include "AshenStance.h"
#include "AshenMaps.h"
#include "AshenLookMats.h"
#include "ProceduralMeshComponent.h"
#include "Serialization/JsonReader.h"
#include "Serialization/JsonSerializer.h"
#include "UObject/StrongObjectPtr.h"
#include "AshenRagdoll.h"

enum class EAshenHandsMode : uint8 {Bone,Delta,Game};

// m_eResetFirstToView and the share of the view angles the view model takes
// (server.dll 224394b0, client.dll 242048a9). Yaw matters only for a body
// turned away from the view, so the shares below are for pitch.
struct FAshenHandAngles {
 float Pitch=.4f,Yaw=0.f;
 bool Placed=false;
 // -1: the action leaves the previous state alone.
 static float Share(const FString& Label,float Phase){
  auto Has=[&Label](const TCHAR* S){return Label.Contains(S);};
  if(Phase>=.999f&&(Label.EndsWith(TEXT("_out"))||Label.EndsWith(TEXT("_end"))))return .4f;
  if(Has(TEXT("bowattack"))&&AshenArrows::BowOn())return Has(TEXT("fatalitie_idle"))?.8f:1.f; // hand.bin
  if(Has(TEXT("parry"))&&!Has(TEXT("breaked")))return .8f;
  if(Has(TEXT("fastattack"))&&Label.EndsWith(TEXT("_end")))return .4f;
  for(const TCHAR* S:{TEXT("bigslash"),TEXT("fastattack"),TEXT("combo_"),TEXT("impal"),TEXT("bounce"),TEXT("behead"),
                      TEXT("versus"),TEXT("breaked"),TEXT("backstab"),TEXT("frozen"),TEXT("spellcasting_cast")})if(Has(S))return 1.f;
  for(const TCHAR* S:{TEXT("walk"),TEXT("run"),TEXT("kick"),TEXT("jump"),TEXT("transition"),TEXT("reference")})if(Has(S))return -1.f;
  return .4f;
 }
 // The same from m_PlayerCombatMove: values seen with every state in hand.bin.
 static float Share(const AshenAnim::FAction& A){
  if(A.Kick())return -1.f; // keeps what the blow before it left
  if(A.Move>=250&&A.Move<=254)return .8f;
  if((A.Move>=228&&A.Move<=248&&A.Move!=246)||(A.Move>=278&&A.Move<=292))return 1.f;
  return A.Move>=224&&A.Move<=289?.4f:-2.f; // not a sword state: go by the names
 }
 // In state 3 (stab at a prone body) the view model keeps the raw view
 // angles while PlayerHeadMvt nods the eye: pitch of player_head_mvt.mdl,
 // same layer name, degrees down, evenly spaced over the clip.
 static float Nod(const FString& Label,float Phase){
  static const float Hold[]={-8.f,-4.f,32.f,45.f,48.f,48.f,47.f,20.f},Leave[]={12.f,-5.f,-16.f,-18.f,-15.f,-8.f,-3.f,0.f};
  if(!Label.Contains(TEXT("ground_impal")))return 0.f;
  const float* Key=Label.EndsWith(TEXT("_idle"))?Hold:Label.EndsWith(TEXT("_out"))?Leave:nullptr;
  if(!Key)return 0.f;
  const float T=FMath::Clamp(Phase,0.f,1.f)*7.f;
  const int32 I=FMath::Min(int32(T),6);
  return FMath::Lerp(Key[I],Key[I+1],T-float(I));
 }
 void Tick(float Dt,float Target,float ViewYaw){
  const float Turn=FMath::FindDeltaAngleDegrees(Yaw,ViewYaw);
  if(!Placed||FMath::Abs(Turn)>60.f){
   Yaw=ViewYaw;
   if(!Placed&&Target>=0.f)Pitch=Target;
   Placed=true;
  }else Yaw+=Turn*FMath::Min(1.f,20.f*Dt);             // player_interp_FirstInterp
  if(Target>=0.f)Pitch=FMath::FInterpConstantTo(Pitch,Target,Dt,4.f); // player_interp_speedlock_first_pitch
 }
};

struct FAshenRigOptions {
 EAshenHandsMode HandsMode=EAshenHandsMode::Game;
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
  uint32 Hash=0,RagBase=0,QuiverHash=0;
  bool Fragment=false;
  bool Relief=false; // geometry and materials of Tools/rig_relief.py
  int32 Cut=-1; // fragment: its first weighted bone, where it left the body
  AshenRigCore::FRig Rig;
  AshenFace::FModel Face;
  FAshenEyes Eyes;
  TArray<FString> Labels;
  int32 Eye=-1;
  AshenRigCore::M34 RestEye;
  AshenRigCore::V3 CameraAdd; // C_BaseViewModel::m_vAddCameraOffsetLocal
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
  TWeakObjectPtr<UMeshComponent> Component;
  TArray<FSectionBuffer> Sections;
  int32 Model=-1;
  bool Shown=false,StaticUploaded=false,StaticTurned=false;

  UAshenRigMeshComponent* FastComp() const{return Cast<UAshenRigMeshComponent>(Component.Get());}
  UProceduralMeshComponent* ProcComp() const{return Cast<UProceduralMeshComponent>(Component.Get());}
  void Hide(){
   if(Shown)if(UMeshComponent* C=Component.Get())C->SetVisibility(false);
   Shown=false;
  }
  void Show(){
   if(!Shown)if(UMeshComponent* C=Component.Get())C->SetVisibility(true);
   Shown=true;
  }
 };
 struct FNpcState {
  int32 Prop=0,PropSerial=0;
  bool Dead=false,Physics=false,Archer=false;
  FVector RagPoint=FVector::ZeroVector;
  uint32 RagQ=0;
  double RagMotion=-1.,DropLeft=0.,DropSpeed=0.;
  bool DropChecked=false;
  double RagSince=-1.; // first sample of the current ragdoll entity
  double LastRag=-1.,SampleAt=-1.,DeathAt=-1.,LastHit=-1.;
  AshenAnim::FRecord LastLive{};
  FVector DeadFeet=FVector::ZeroVector;
  float ReturnAge=1.f,FallAge=0,SampleDt=0;
  double MoveAt=-1.;float MovePeriod=.12f;
  FVector Start=FVector::ZeroVector,Target=FVector::ZeroVector;
  AshenStance::FLead Lead;AshenStance::FFeet Feet;
  double PlaceAt=-1.;float Place[6]={}; // when the server place last changed
  FVector ProbeAt=FVector::ZeroVector;double ProbeNext=-1.;float Want=0.f;
  AshenRigCore::Q4 StartRot,TargetRot,Rotation;
  AshenRigCore::V3 Anchor;
  AshenRigCore::FPose Final,From,Rest;
  // Corpse calculated here (AshenRagdoll.h)
  enum EDoll:uint8 {DollNone,DollLive,DollDone,DollRefused};
  uint8 Doll=DollNone;
  Ashen::FRagTrail Trail;
  TArray<FTransform> DollAt; // per bone of the trail, UE world
  double DollSince=0.;
  bool DollAgain=false;      // Source still has the body: DollHome is where
  FVector DollHome=FVector::ZeroVector;
  FVector DollLay=FVector::ZeroVector; // and since when it has not moved there
  double DollLayAt=0.;
  uint64 DollKey() const{return uint64(uint32(Prop))<<32|uint32(PropSerial);}
 };
 struct FCharacter {
  bool Used=false,Placed=false,Active=false,NeedsUpload=false;
  // Out of sight: the skin upload waits (RB_NPC_CULL), Seen is where it is now.
  bool Deferred=false,Skipped=false;
  FSphere Uploaded=FSphere(ForceInit),Seen=FSphere(ForceInit);
  int32 Id=-1,Serial=-1,Model=-1,LoggedSequence=-1;
  AshenFace::FFace Face;
  AshenFace::FIris Iris[AshenFace::kEyes],Painted[AshenFace::kEyes];
  int32 EyesModel=-1; // whose eyes Painted belongs to
  AshenRigCore::FMixer Mixer;
  std::vector<AshenRigCore::M34> World,Skin,LastSkin;
  FVector Location=FVector::ZeroVector;
  FMesh Mesh,Blade,Quiver,Helmet,Shield,Arrow;
  bool Near=false;  // something of it is cut at the lens
  uint32 Gear=0; // AN01 reserved: helmet and shield (Bridge/bridge.cpp noteGear)
  FNpcState State;
  int32 HitSequence=-1,HitParity=0;float HitCycle=0.f;bool DeathSeen=false;

  void Unbind(){
   HitSequence=-1;DeathSeen=false;
   Used=Placed=Active=NeedsUpload=Deferred=Skipped=false;Uploaded=Seen=FSphere(ForceInit);Id=Serial=LoggedSequence=-1;Mixer=AshenRigCore::FMixer{};
   LastSkin.clear();Gear=0;Face.Reset();EyesModel=-1;
   Mesh.Hide();Blade.Hide();Quiver.Hide();Helmet.Hide();Shield.Hide();Arrow.Hide();State=FNpcState{};
  }
 };
 FAshenFaces Faces;
 Ashen::FRagdolls Dolls;
 TArray<AshenAnim::FRagdoll> DollList;
 static constexpr int32 MaxNpc=AshenAnim::kMaxRecords+AshenAnim::kMaxRagdolls+AshenAnim::kMaxProps;

 TArray<TUniquePtr<FModel>> Models;
 // Characters of the later maps, each in Private/<Tag>Rig: model hash to
 // (map number of AshenMaps.h, path). A model shared by maps has one entry.
 FString ChapterRoot;
 TMap<uint32,TPair<uint32,FString>> ChapterModels;
 TSharedPtr<FJsonObject> ChapterManifest[Ashen::MapCount];
 // Animated props of L01_A and npc_furniture (Tools/l01_entities.py): model
 // hash to manifest entry, taken out when loaded. PropModels keeps the usable.
 TMap<uint32,TPair<FString,TSharedPtr<FJsonObject>>> PropFiles;
 TSet<uint32> PropModels;
 FString PropDir;
 void ListProps(const FString& Base){
  PropDir=Base/TEXT("L01Entities/Rig");PropFiles.Reset();PropModels.Reset();
  FString Json;TSharedPtr<FJsonObject> Root;const TSharedPtr<FJsonObject>* Table=nullptr;
  if(FPlatformMisc::GetEnvironmentVariable(TEXT("RB_L01_MECH"))==TEXT("0")||
     !FFileHelper::LoadFileToString(Json,*(PropDir/TEXT("manifest.json")))||
     !FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Json),Root)||!Root.IsValid()||
     !Root->TryGetObjectField(TEXT("models"),Table))return;
  for(const auto& Pair:(*Table)->Values){
   const TSharedPtr<FJsonObject>* Entry=nullptr;
   if(!Pair.Value.IsValid()||!Pair.Value->TryGetObject(Entry))continue;
   const FString Path(Pair.Key);
   const uint32 Hash=AshenAnim::HashPath(TCHAR_TO_UTF8(*Path));
   PropFiles.Add(Hash,{Path,*Entry});PropModels.Add(Hash);
  }
 }
 void LoadProp(uint32 Hash){
  TPair<FString,TSharedPtr<FJsonObject>> File;
  if(!PropFiles.RemoveAndCopyValue(Hash,File))return;
  if(LoadModel(PropDir,File.Key,*File.Value)&&MaterialsReady(Models.Num()-1))
   Note(FString::Printf(TEXT("RIG L01_A loaded prop=%s"),*File.Key));
  else{PropModels.Remove(Hash);Note(FString::Printf(TEXT("RIG L01_A prop stays static=%s"),*File.Key));}
 }
 TMap<FString,TStrongObjectPtr<UMaterialInterface>> Materials;
 TFunction<void(const FString&)> Log;
 TSet<uint64> Logged;
 TWeakObjectPtr<UWorld> World;
 FAshenAnimStream Stream;
 FCharacter Npc[MaxNpc];
 FCharacter Hands,Body;
 bool BodyEnabled=false,BodyAttached=false,PlayerClock=true;
 uint32 CameraQ=0;
 FVector BodyFeet=FVector::ZeroVector;
 FTransform BodyView=FTransform::Identity;
 FMesh Sword;
 bool HandsActive=false;
 bool HideLegacy=false,Traversal=false,OnRope=false,Mantling=false;
 float HandReveal=1.f,ArmReveal=0.f;
 FAshenHandAngles HandAngles;
 bool BodyArms=false; // unarmed: the arms of player_basic
 double RopeAhead=0.;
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
 bool SkipHiddenSlots=true,CacheNpcAuto=true;
 AshenRigCore::FMixer::FAutoStats AutoStats;
 uint32 HiddenModelChanges=0,RagDrops=0;
 double WorstRagDrop=0.;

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
  // Hidden and without a model: an AI target (npc_bullseye). Nothing to draw.
  if(!R.Model&&(R.Flags&AshenAnim::kHidden))return;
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
  if(!Hash)return INDEX_NONE;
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
 // Optional refined presentation (Tools/rig_look.py): a "<Dir>Look" sibling
 // of any rig folder (L00RigLook, L01RigLook, ...) with the same file name.
 // Keep the original skeleton, clips and attachments.
 // RB_SKIN_FINE=0: the characters without relief, pores and wet flesh.
 static bool SkinFine(){
  static const bool On=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_SKIN_FINE"))!=TEXT("0");
  return On;
 }
 bool LoadLook(FModel& M,const FString& Dir,const FString& File,bool Plain=false){
  if(FPlatformMisc::GetEnvironmentVariable(TEXT("RB_LOOK_NPC"))==TEXT("0"))return false;
  const FString RigDir=FPaths::GetCleanFilename(Dir);
  if(!RigDir.EndsWith(TEXT("Rig")))return false;
  FString Geometry=FPaths::GetPath(Dir)/(RigDir+TEXT("Look"))/File;
  // Denser skin lifted by its own relief (Tools/rig_relief.py), if it was made.
  if(SkinFine()&&!Plain){
   const FString Relief=FPaths::GetBaseFilename(Geometry,false)+TEXT("_fine.rig");
   if(FPaths::FileExists(Relief)){Geometry=Relief;M.Relief=true;}
  }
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
 void ConfigureView(FModel& M,const FJsonObject& Entry){
   SetupCamera(M,Entry);
   if(M.Eye>=0){
    // In the game's own frame the open sleeve ends stay outside the view.
    if(!GameView())Note(FString::Printf(TEXT("RIG hands sleeve triangles added=%d"),AshenRigCore::CloseFirstPersonMesh(M.Rig,false)));
    const int Hand=M.Rig.FindBone("SK_R_Hand");
    if(Hand>=0)for(int I=Hand+1;I<int(M.Rig.Bones.size());++I){
     int Parent=M.Rig.Bones[I].Parent;
     while(Parent>Hand)Parent=M.Rig.Bones[Parent].Parent;
     if(Parent==Hand)M.Rig.RightDigits.push_back(I);
    }
   }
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
  bool UseLook=LoadLook(*M,Dir,File);
  if(M->Relief&&!UseLook){M->Relief=false;UseLook=LoadLook(*M,Dir,File,true);}
  if(M->Relief)Note(FString::Printf(TEXT("RIG relief file=%s verts=%d triangles=%d"),*File,int32(M->Rig.Vertices.size()),int32(M->Rig.Indices.size()/3)));
  if(Faces.LoadModel(M->Face,Dir/File,M->Relief?TEXT(".fine.flex"):UseLook?TEXT(".look.flex"):TEXT(".flex"),int32(M->Rig.Vertices.size())))
   Note(FString::Printf(TEXT("FACE file=%s shapes=%d moving=%d"),*File,int32(M->Face.Shapes.size()),M->Face.Moving));
  const bool EyeLinks=M->Rig.FindPoint("eyes")&&std::all_of(M->Face.Eyes.begin(),M->Face.Eyes.end(),
   [&](const auto& E){return size_t(E.Bone)<M->Rig.Bones.size()&&size_t(E.Section)<M->Rig.Sections.size();});
  if(EyeLinks&&Faces.LoadEyes(M->Eyes,M->Face,Dir/File))Note(FString::Printf(TEXT("EYES file=%s count=%d"),*File,M->Eyes.Ball.Num()));
  M->Path=Path;
  M->Hash=AshenAnim::HashPath(TCHAR_TO_UTF8(*Path));
  FString BasePath;
  if(Entry.TryGetStringField(TEXT("quiver"),BasePath))M->QuiverHash=AshenAnim::HashPath(TCHAR_TO_UTF8(*BasePath));
  if(Entry.TryGetStringField(TEXT("ragdollBase"),BasePath)){
   M->RagBase=AshenAnim::HashPath(TCHAR_TO_UTF8(*BasePath));
   M->Fragment=Path.EndsWith(TEXT("_link.mdl"));
   if(M->Fragment)for(const auto& V:M->Rig.Vertices)for(int K=0;K<4;++K)
    if(V.Weight[K]>.5f&&(M->Cut<0||V.Bone[K]<M->Cut))M->Cut=V.Bone[K];
  }
  LoadSequences(*M,Entry);
  if(M->Hash==BodyHash()){
   Note(FString::Printf(TEXT("RIG body torso triangles added=%d"),AshenRigCore::CloseFirstPersonMesh(M->Rig,true)));
   if(GameView())AshenRigCore::CapSleeves(M->Rig);
   else AshenRigCore::CloseFirstPersonMesh(M->Rig,false,true);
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
   ConfigureView(*M,Entry);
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
  // Props share the imported materials of /Game/L01Entities.
  if(Entry.TryGetObjectField(TEXT("assets"),Textures))for(const auto& Pair:(*Textures)->Values){
   FString Asset;
   if(Pair.Value->TryGetString(Asset)&&Asset.StartsWith(TEXT("/Game/L01Entities/")))
    if(auto* Mat=LoadObject<UMaterialInterface>(nullptr,*Asset,nullptr,LOAD_NoWarn)){
     if(auto* Look=Ashen::FObjectLook::Get().Find(Mat,true))Mat=Look;
     Materials.Add(FString(Pair.Key),TStrongObjectPtr<UMaterialInterface>(Mat));
    }
  }
  if(UseLook)for(const FString& Name:M->SectionNames){
   // These two lost the original black, gold and steel; kept until redone.
   if(Name==TEXT("necroguard_full"))continue;
   const FString Key=TEXT("MI_")+Name;
   const FString LookRoot=TEXT("/Game/")+FPaths::GetCleanFilename(Dir)+TEXT("Look/");
   const FString Asset=LookRoot+Key+TEXT(".")+Key;
   // Phenrig and the player's body: twice the texels, real roughness. RB_RIG_FINE=0: as before.
   static const bool Fine=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_RIG_FINE"))!=TEXT("0");
   UMaterialInterface* Mat=M->Relief||(Fine&&(Name==TEXT("phenrig")||Name.StartsWith(TEXT("player_"))))?
    LoadObject<UMaterialInterface>(nullptr,*(LookRoot+Key+TEXT("_fine.")+Key+TEXT("_fine")),nullptr,LOAD_NoWarn|LOAD_Quiet):nullptr;
   if(!Mat)Mat=LoadObject<UMaterialInterface>(nullptr,*Asset,nullptr,LOAD_NoWarn);
   if(Mat)
    Materials.Add(Name,TStrongObjectPtr<UMaterialInterface>(Mat));
  }
  FindMissingMaterial(*M);
  Models.Add(MoveTemp(M));
  return true;
 }
 // SharedRig is indexed once. Keep meshes and PNGs on disk until a record
 // actually names them. Rules also cover equipment already in the base sets.
 struct FWeaponRule {
  FString Kind;
  std::string Grip,Second;
  uint32 Other=0,Arrow=0;
  AshenRigCore::M34 Offset;
 };
 FString SharedDir;
 TMap<uint32,TPair<FString,TSharedPtr<FJsonObject>>> SharedFiles;
 TMap<uint32,FWeaponRule> Weapons;
 TMap<FString,uint32> Defaults;
 TMap<uint32,uint32> Shields;
 // SharedRig owns only loose RIG1 files and PNGs. The worker never sees
 // the world, UObjects, meshes, or this rig. One decoded asset at a time.
 struct FSharedImage {FString Key;bool Mask=false;FImage Image;};
 struct FPreparedRig {
  TUniquePtr<FModel> Model;
  TArray<FSharedImage> Images;
  double WorkMs=0.;
 };
 using FPreparedPtr=TSharedPtr<FPreparedRig,ESPMode::ThreadSafe>;
 using FJsonPtr=TSharedPtr<FJsonObject>;
 TFuture<FJsonPtr> SharedIndex;
 TFuture<FPreparedPtr> SharedJob;
 FPreparedPtr Prepared;
 TStrongObjectPtr<UMaterialInterface> SharedOpaque,SharedMask;
 TMap<uint32,TArray<uint32>> Preloads;
 TArray<uint32> Requests;
 TSet<uint32> SharedWanted,FailedShared,Resident;
 uint32 LastWeaponUsed=0,Loading=0,WarmMap=MAX_uint32,LastUi=MAX_uint32;
 bool SharedAsync=false,SharedTrace=false;
 int32 NextImage=0;
 double SharedFrame=0.;
 static FJsonPtr ReadIndex(const FString& Dir){
  FString Json;FJsonPtr Root;
  if(!FFileHelper::LoadFileToString(Json,*(Dir/TEXT("manifest.json")))||
     !FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Json),Root))return {};
  return Root;
 }
 static FPreparedPtr ReadShared(const FString& Dir,const FString& Path,const FJsonPtr& Entry){
  const double Begin=FPlatformTime::Seconds();
  FString File;
  if(!Entry->TryGetStringField(TEXT("file"),File)||File.IsEmpty()||FPaths::GetCleanFilename(File)!=File)return {};
  auto R=MakeShared<FPreparedRig,ESPMode::ThreadSafe>();
  R->Model=MakeUnique<FModel>();
  auto& M=*R->Model;
  M.Path=Path;M.Hash=AshenAnim::HashPath(TCHAR_TO_UTF8(*Path));
  {
   TArray<uint8> Bytes;
   const char* Error=nullptr;
   if(!FFileHelper::LoadFileToArray(Bytes,*(Dir/File))||
      !AshenRigCore::Parse(Bytes.GetData(),size_t(Bytes.Num()),M.Rig,Error))return {};
  }
  LoadSequences(M,*Entry);
  FString Quiver;
  if(Entry->TryGetStringField(TEXT("quiver"),Quiver))M.QuiverHash=AshenAnim::HashPath(TCHAR_TO_UTF8(*Quiver));
  for(const auto& S:M.Rig.Sections)M.SectionNames.Add(UTF8_TO_TCHAR(S.Material.c_str()));
  const FJsonPtr* Textures=nullptr;
  if(!Entry->TryGetObjectField(TEXT("textures"),Textures))return {};
  for(const auto& Pair:(*Textures)->Values){
   FString Name;
   if(!Pair.Value->TryGetString(Name)||FPaths::GetCleanFilename(Name)!=Name)return {};
   TArray<uint8> Bytes;
   auto& Slot=R->Images.AddDefaulted_GetRef();
   Slot.Key=FString(Pair.Key);Slot.Mask=Name.EndsWith(TEXT(".mask.png"));
   if(!FFileHelper::LoadFileToArray(Bytes,*(Dir/Name))||
      !FImageUtils::DecompressImage(Bytes.GetData(),Bytes.Num(),Slot.Image))return {};
   Slot.Image.ChangeFormat(ERawImageFormat::BGRA8,EGammaSpace::sRGB);
  }
  R->WorkMs=1000.*(FPlatformTime::Seconds()-Begin);
  return R;
 }
 void ListShared(const FString& Dir){
  if(FPlatformMisc::GetEnvironmentVariable(TEXT("RB_SHARED_WEAPONS"))==TEXT("0"))return;
  SharedDir=Dir;
  SharedTrace=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_SHARED_WEAPONS_TRACE"))==TEXT("1");
  SharedAsync=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_SHARED_WEAPONS_ASYNC"))!=TEXT("0");
  if(!SharedAsync){InstallIndex(ReadIndex(Dir));return;}
  SharedIndex=Async(EAsyncExecution::ThreadPool,[Dir]{return ReadIndex(Dir);});
  // Resolve the two engine assets at startup, never on a draw request.
  SharedOpaque.Reset(LoadObject<UMaterialInterface>(nullptr,TEXT("/InterchangeAssets/gltf/MaterialInstances/MI_Default_Opaque_DS.MI_Default_Opaque_DS")));
  SharedMask.Reset(LoadObject<UMaterialInterface>(nullptr,TEXT("/InterchangeAssets/gltf/MaterialInstances/MI_Default_Mask_DS.MI_Default_Mask_DS")));
 }
 void InstallIndex(const FJsonPtr& Root){
  const FJsonPtr *Files=nullptr,*Rules=nullptr,*Kinds=nullptr;
  if(!Root.IsValid()||!Root->TryGetObjectField(TEXT("models"),Files)||!Root->TryGetObjectField(TEXT("weapons"),Rules)||
     !Root->TryGetObjectField(TEXT("defaults"),Kinds)){Note(TEXT("RIG no SharedRig equipment manifest"));return;}
  auto Hash=[](const FString& Path){return Path.IsEmpty()?0u:AshenAnim::HashPath(TCHAR_TO_UTF8(*Path));};
  const FJsonPtr* Maps=nullptr;
  if(Root->TryGetObjectField(TEXT("preload"),Maps))for(const auto& Pair:(*Maps)->Values){
   const int32 Map=Ashen::MapNumber(FString(Pair.Key));
   const TArray<TSharedPtr<FJsonValue>>* Paths=nullptr;
   if(Map<0||!Pair.Value->TryGetArray(Paths))continue;
   auto& List=Preloads.FindOrAdd(uint32(Map));
   for(const auto& V:*Paths){FString P;if(V->TryGetString(P))List.Add(Hash(P));}
  }
  for(const auto& Pair:(*Files)->Values){
   const TSharedPtr<FJsonObject>* Entry=nullptr;
   const FString Path(Pair.Key);
   if(Pair.Value.IsValid()&&Pair.Value->TryGetObject(Entry))SharedFiles.Add(Hash(Path),{Path,*Entry});
  }
  for(const auto& Pair:(*Kinds)->Values){
   FString Path;
   if(Pair.Value.IsValid()&&Pair.Value->TryGetString(Path))Defaults.Add(FString(Pair.Key),Hash(Path));
  }
  for(const auto& Pair:(*Rules)->Values){
   const TSharedPtr<FJsonObject>* Entry=nullptr;
   const TArray<TSharedPtr<FJsonValue>>* Values=nullptr;
   FWeaponRule Rule;
   FString Grip,Second,Other,Arrow;
   if(!Pair.Value.IsValid()||!Pair.Value->TryGetObject(Entry)||
      !(*Entry)->TryGetStringField(TEXT("kind"),Rule.Kind)||!(*Entry)->TryGetStringField(TEXT("grip"),Grip)||
      !(*Entry)->TryGetArrayField(TEXT("transform"),Values)||Values->Num()!=12)continue;
   (*Entry)->TryGetStringField(TEXT("second"),Second);
   (*Entry)->TryGetStringField(TEXT("other"),Other);
   (*Entry)->TryGetStringField(TEXT("arrow"),Arrow);
   Rule.Grip=TCHAR_TO_UTF8(*Grip);Rule.Second=TCHAR_TO_UTF8(*Second);
   Rule.Other=Hash(Other);Rule.Arrow=Hash(Arrow);
   for(int32 I=0;I<12;++I)Rule.Offset.M[I]=float((*Values)[I]->AsNumber());
   const uint32 Key=Hash(FString(Pair.Key));
   if(Rule.Kind==TEXT("shield"))Shields.Add(Key>>16,Key);
   Weapons.Add(Key,MoveTemp(Rule));
  }
  Note(FString::Printf(TEXT("RIG SharedRig files=%d weapons=%d shields=%d"),SharedFiles.Num(),Weapons.Num(),Shields.Num()));
 }
 void RequestShared(uint32 Hash,bool Priority){
  if(!Hash||!SharedFiles.Contains(Hash)||FailedShared.Contains(Hash))return;
  const bool Known=SharedWanted.Contains(Hash);
  if(!Known)SharedWanted.Add(Hash);
  if(Loading==Hash||Resident.Contains(Hash))return;
  if(Known){
   if(!Priority||Requests.IsEmpty()||Requests[0]==Hash)return;
   Requests.RemoveSingle(Hash);
  }
  if(Priority)Requests.Insert(Hash,0);else Requests.Add(Hash);
 }
 void RequestFamily(uint32 Hash){
  const auto* Rule=Weapons.Find(Hash);
  if(!Rule)return;
  RequestShared(Hash,false);
  RequestShared(Defaults.FindRef(Rule->Kind),false);
  RequestShared(Rule->Other,false);RequestShared(Rule->Arrow,false);
 }
 // Recycle at most one old map asset per tick. Model indices cannot move:
 // slots, ragdolls and rigid components keep them between frames.
 TArray<int32> FreeShared;
 bool ReleaseShared(){
  for(auto It=Resident.CreateIterator();It;++It){
   const uint32 Hash=*It;
   if(SharedWanted.Contains(Hash))continue;
   const int32 I=FindModel(Hash);
   if(I<0)continue;
   bool Used=Hands.Model==I&&Hands.Used;
   for(const auto& Ch:Npc)Used|=Ch.Used&&Ch.Model==I;
   if(Used)continue;
   auto Forget=[I](FMesh& Mesh){
    if(Mesh.Model!=I)return;
    Mesh.Hide();Mesh.Model=INDEX_NONE;
    if(auto* C=Mesh.Component.Get())C->EmptyOverrideMaterials();
   };
   Forget(Hands.Mesh);Forget(Hands.Shield);Forget(Sword);Forget(HandArrow);
   for(auto& Ch:Npc){Forget(Ch.Mesh);Forget(Ch.Blade);Forget(Ch.Quiver);Forget(Ch.Shield);Forget(Ch.Arrow);}
   for(const auto& Key:Models[I]->SectionNames)Materials.Remove(Key);
   Models[I]=MakeUnique<FModel>();FreeShared.Add(I);
   It.RemoveCurrent();return true;
  }
  return false;
 }
 bool CreateSharedTexture(FSharedImage& Slot){
  auto& Img=Slot.Image;
  auto* Parent=Slot.Mask&&SharedMask.IsValid()?SharedMask.Get():SharedOpaque.Get();
  if(!Parent)return false;
  // Dynamic textures avoid allocating and initializing a second CPU mip
  // on the game thread. The upload follows InitRHI on the render queue.
  auto* Tex=UTexture2DDynamic::Create(Img.SizeX,Img.SizeY);
  if(!Tex||!Tex->GetResource())return false;
  auto* Resource=static_cast<FTexture2DDynamicResource*>(Tex->GetResource());
  ENQUEUE_RENDER_COMMAND(AshenSharedUpload)(
   [Resource,Pixels=MoveTemp(Img.RawData),W=Img.SizeX,H=Img.SizeY](FRHICommandListImmediate& Cmd){
    Cmd.UpdateTexture2D(Resource->GetTexture2DRHI(),0,FUpdateTextureRegion2D(0,0,0,0,W,H),W*4,Pixels.GetData());
   });
  auto* Mat=UMaterialInstanceDynamic::Create(Parent,GetTransientPackage());
  if(!Mat)return false;
  Mat->SetTextureParameterValue(TEXT("BaseColorTexture"),Tex);
  Mat->SetScalarParameterValue(TEXT("MetallicFactor"),0.f);
  Mat->SetScalarParameterValue(TEXT("RoughnessFactor"),.7f);
  Materials.Add(Slot.Key,TStrongObjectPtr<UMaterialInterface>(Mat));
  return true;
 }
 void FinishShared(bool Ok){
  if(!Ok){
   FailedShared.Add(Loading);
   Note(FString::Printf(TEXT("RIG SharedRig failed hash=%08x"),Loading));
  }
  if(!Ok||!SharedWanted.Contains(Loading)){
   if(Prepared)for(const auto& Slot:Prepared->Images)Materials.Remove(Slot.Key);
  }else{
   auto& M=*Prepared->Model;
   ConfigureView(M,*SharedFiles.FindChecked(Loading).Value);
   FindMissingMaterial(M);
   if(FreeShared.Num())Models[FreeShared.Pop()]=MoveTemp(Prepared->Model);
   else Models.Add(MoveTemp(Prepared->Model));
   Resident.Add(Loading);
   Note(FString::Printf(TEXT("RIG SharedRig loaded %s worker_ms=%.3f resident=%d"),*M.Path,Prepared->WorkMs,Resident.Num()));
  }
  Prepared.Reset();Loading=0;NextImage=0;
 }
 void PumpShared(){
  if(Loading){
   if(!Prepared){
    if(!SharedJob.IsReady())return;
    Prepared=SharedJob.Get();SharedJob=TFuture<FPreparedPtr>();
    if(!Prepared){FinishShared(false);return;}
   }
   if(!SharedWanted.Contains(Loading)){FinishShared(true);return;}
   if(Prepared->Images.IsValidIndex(NextImage)){
    if(!CreateSharedTexture(Prepared->Images[NextImage++]))FinishShared(false);
    return;
   }
   FinishShared(true);return;
  }
  if(ReleaseShared()||Requests.IsEmpty())return;
  Loading=Requests[0];Requests.RemoveAt(0,1,EAllowShrinking::No);
  const auto& File=SharedFiles.FindChecked(Loading);
  SharedJob=Async(EAsyncExecution::ThreadPool,[Dir=SharedDir,Path=File.Key,Entry=File.Value]{
   return ReadShared(Dir,Path,Entry);
  });
 }
 void LoadShared(uint32 Hash){
  if(SharedAsync){RequestShared(Hash,true);return;}
  TPair<FString,TSharedPtr<FJsonObject>> File;
  if(!SharedFiles.RemoveAndCopyValue(Hash,File)||FindModel(Hash)!=INDEX_NONE)return;
  const double Begin=FPlatformTime::Seconds();
  if(LoadModel(SharedDir,File.Key,*File.Value))Note(FString::Printf(TEXT("RIG SharedRig loaded %s"),*File.Key));
  SharedFrame+=FPlatformTime::Seconds()-Begin;
 }
 bool WeaponReady(uint32 Hash){
  if(!Hash)return false;
  LoadShared(Hash);
  const int32 Index=FindModel(Hash);
  return Index!=INDEX_NONE&&MaterialsReady(Index);
 }
 // Unknown hashes carry no path. Prefer the animation family (longest
 // match, so throw_Daggers selects daggers), then the base sword.
 uint32 ResolveWeapon(uint32 Hash,const FString* Label){
  if(!Weapons.Num())return Hash;
  const FWeaponRule* Rule=Weapons.Find(Hash);
  if(Rule&&WeaponReady(Hash))return Hash;
  FString Kind;
  if(Rule)Kind=Rule->Kind;
  else if(Label)for(const auto& Pair:Defaults)if(Pair.Key.Len()>Kind.Len()&&Label->Contains(Pair.Key))
   Kind=Pair.Key;
  uint32 Used=Defaults.FindRef(Kind);
  if(!WeaponReady(Used)){Kind=TEXT("sword");Used=Defaults.FindRef(Kind);}
  if(SharedAsync&&SharedFiles.Contains(Hash)&&!FailedShared.Contains(Hash))return Used;
  NoteOnce(9,Hash,[&]{return FString::Printf(TEXT("RIG weapon fallback source=%08x kind=%s used=%08x"),Hash,*Kind,Used);});
  return Used;
 }
 static const AshenRigCore::FPoint* WeaponPoint(const AshenRigCore::FRig& Rig,const char* Point,const char* Fallback){
  if(const auto* P=Rig.FindPoint(Point))return P;
  // Leftshield / LeftShield and Lefthand_bow / LeftHand_Bow.
  for(const auto& P:Rig.Points)if(!FCStringAnsi::Stricmp(P.Name.c_str(),Point))return &P;
  if(const auto* P=Rig.FindPoint(Fallback))return P;
  for(const auto& P:Rig.Points)if(!FCStringAnsi::Stricmp(P.Name.c_str(),Fallback))return &P;
  return nullptr;
 }
 // Helmets and shields (Tools/l01_npcgear.py): small rigid meshes, vertices
 // already in the attachment's frame. RB_NPC_GEAR=0: off.
 bool GearOn=true;
 void LoadGear(const FString& Dir){
  GearOn=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_NPC_GEAR"))!=TEXT("0");
  if(!GearOn)return;
  FString Json;TSharedPtr<FJsonObject> Root;const TSharedPtr<FJsonObject>* Table=nullptr;
  if(!FFileHelper::LoadFileToString(Json,*(Dir/TEXT("manifest.json")))||
     !FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Json),Root)||!Root.IsValid()||
     !Root->TryGetObjectField(TEXT("models"),Table)){Note(TEXT("RIG npc gear: no L01Gear manifest"));return;}
  for(const auto& Pair:(*Table)->Values){
   const TSharedPtr<FJsonObject>* Entry=nullptr;
   if(Pair.Value.IsValid()&&Pair.Value->TryGetObject(Entry))LoadModel(Dir,FString(Pair.Key),**Entry);
  }
 }
 // Top is the high half of the model path hash; 0 means the NPC wears none.
 uint32 GearHash(uint32 Top,bool Shield=false){
  if(!Top||!GearOn)return 0;
  for(const TUniquePtr<FModel>& M:Models)
   if((M->Hash>>16)==Top&&M->Path.StartsWith(TEXT("models/items/armors/")))return M->Hash;
  if(Shield&&Shields.Num()){
   uint32 H=Shields.FindRef(Top);
   if(WeaponReady(H))return H;
   H=Defaults.FindRef(TEXT("shield"));
   NoteOnce(11,Top,[&]{return FString::Printf(TEXT("RIG npc shield fallback gear=%04x used=%08x"),Top,H);});
   if(WeaponReady(H))return H;
  }
  NoteOnce(8,Top,[&]{return FString::Printf(TEXT("RIG npc missing gear=%04x"),Top);});
  return 0;
 }
 // The chapter contains large animation libraries. Read only the model
 // whose hash first appears on the wire and retain it across save loads.
 void LoadChapterModel(uint32 Hash){
  TPair<uint32,FString> Wanted;
  if(!ChapterModels.RemoveAndCopyValue(Hash,Wanted))return;
  const FString& Path=Wanted.Value;
  const FString Dir=ChapterRoot/(FString(Ashen::MapTag(Wanted.Key))+TEXT("Rig"));
  TSharedPtr<FJsonObject>& Manifest=ChapterManifest[Wanted.Key];
  if(!Manifest.IsValid()){
   FString Json;
   if(!FFileHelper::LoadFileToString(Json,*(Dir/TEXT("manifest.json")))||
      !FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Json),Manifest)||!Manifest.IsValid()){
    Manifest.Reset();Note(FString::Printf(TEXT("RIG %s no readable manifest"),Ashen::MapName(Wanted.Key)));return;
   }
  }
  const TSharedPtr<FJsonObject> *Table=nullptr,*Entry=nullptr;
  if(Manifest->TryGetObjectField(TEXT("models"),Table)&&(*Table)->TryGetObjectField(Path,Entry)&&
     LoadModel(Dir,Path,**Entry))Note(FString::Printf(TEXT("RIG %s loaded model=%s"),Ashen::MapName(Wanted.Key),*Path));
  if(!ChapterModels.Num())for(auto& Read:ChapterManifest)Read.Reset();
 }
 // Camera bone and its rest transform for the delta mode: frame 0 of the
 // manifest "restClip", else the bind pose (noted in the log).
 bool GameView() const{return Options.HandsMode==EAshenHandsMode::Game;}
 void SetupCamera(FModel& M,const FJsonObject& Entry){
  M.Eye=M.Rig.FindBone("SK_Camera_Eyes");
  if(M.Eye<0||M.Rig.Clips.empty()){M.Eye=-1;return;}
  double Wanted=-1.;
  Entry.TryGetNumberField(TEXT("restClip"),Wanted);
  if(const AshenRigCore::FPoint* Point=M.Rig.FindPoint("CameraAdd")){
   // The entity spawns in sequence 0; the server reads the attachment once.
   AshenRigCore::FPose Pose;
   std::vector<AshenRigCore::M34> WorldPose,SkinPose;
   AshenRigCore::Sample(M.Rig,M.Rig.Clips[M.Rig.Usable(0)?M.Rig.Sequences[0].Clip:0],0.f,Pose);
   AshenRigCore::BuildMatrices(M.Rig,Pose,WorldPose,SkinPose);
   M.CameraAdd=AshenRigCore::Origin(AshenRigCore::Mul(WorldPose[Point->Bone],Point->Local));
   Note(FString::Printf(TEXT("RIG1 CameraAdd model=%s at %.2f %.2f %.2f"),*ModelName(M.Path),M.CameraAdd.X,M.CameraAdd.Y,M.CameraAdd.Z));
  }else if(GameView()){
   Options.HandsMode=EAshenHandsMode::Delta;
   Note(TEXT("RIG1 no CameraAdd point: hands use the delta camera"));
  }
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
 static bool FastMeshOn(){
  static const bool On=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_RIG_FAST_MESH"))!=TEXT("0");
  return On;
 }
 static FAshenPackedTangent PackTangent(const FVector3f& Tg,const FVector3f& N,bool Flip){
  FAshenPackedTangent Out;
  Out.TangentX=FPackedNormal(Tg);
  Out.TangentZ=FPackedNormal(N);
  Out.TangentZ.Vector.W=Flip?-127:127;
  return Out;
 }
 static FVector3f FastUnit3f(float X,float Y,float Z){
  const float Sq=X*X+Y*Y+Z*Z;
  if(Sq<1.e-8f)return FVector3f::ZeroVector;
  const float Inv=FMath::InvSqrt(Sq);
  return FVector3f(X*Inv,Y*Inv,Z*Inv);
 }
 // Allocates once per (actor, model); frames only rewrite the arrays.
 bool Bind(FMesh& Mesh,int32 ModelIndex,bool Shadows){
  UMeshComponent* C=Mesh.Component.Get();
  if(!C){
   UWorld* W=World.Get();
   if(!W)return false;
   AActor* A=W->SpawnActor<AActor>();
   if(!A)return false;
   if(FastMeshOn())C=NewObject<UAshenRigMeshComponent>(A);
   else C=NewObject<UProceduralMeshComponent>(A);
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
  if(auto* FC=Mesh.FastComp())FC->ClearAllSections();
  else if(auto* PC=Mesh.ProcComp())PC->ClearAllMeshSections();
  C->EmptyOverrideMaterials();
  Mesh.Model=ModelIndex;Mesh.StaticUploaded=false;Mesh.StaticTurned=false;
  const AshenRigCore::FRig& Rig=Models[ModelIndex]->Rig;
  Mesh.Sections.Reset();
  Mesh.Sections.SetNum(int32(Rig.Sections.size()));
  TArray<int32> Remap;
  auto* FC=Mesh.FastComp();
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
   if(FC){
    FAshenRigSection& Sec=FC->EnsureSection(S);
    Sec.Positions.SetNumZeroed(B.Source.Num());
    Sec.Tangents.SetNumZeroed(B.Source.Num());
    Sec.Uvs.SetNumUninitialized(B.Source.Num());
    for(int32 I=0;I<B.Source.Num();I++)Sec.Uvs[I]=FVector2f(float(B.Uv[I].X),float(B.Uv[I].Y));
    Sec.Indices.SetNumUninitialized(B.Triangles.Num());
    for(int32 I=0;I<B.Triangles.Num();I++)Sec.Indices[I]=uint32(B.Triangles[I]);
   }else{
    B.Positions.SetNumZeroed(B.Source.Num());
    B.Normals.SetNumZeroed(B.Source.Num());
    B.Tangents.SetNum(B.Source.Num());
    for(int32 I=0;I<B.Source.Num();I++)B.Tangents[I].bFlipTangentY=Rig.Vertices[B.Source[I]].Flip;
   }
   if(const TStrongObjectPtr<UMaterialInterface>* Found=Materials.Find(Models[ModelIndex]->SectionNames[S]))
    C->SetMaterial(S,Found->Get());
  }
  return true;
 }
 // Transform(rig vertex, out position, normal, tangent) in component space;
 // it runs on worker threads and must only read shared state.
 template<typename FTransformVertex>
 void Upload(FMesh& Mesh,const FTransformVertex& Transform,bool ShowArms=false){
  if(UAshenRigMeshComponent* FC=Mesh.FastComp()){
   const auto& Rig=Models[Mesh.Model]->Rig;
   TArray<int32,TInlineAllocator<16>> Dirty;
   for(int32 S=0;S<Mesh.Sections.Num();S++){
    FSectionBuffer& B=Mesh.Sections[S];
    const int32 Count=B.Source.Num();
    if(!Count)continue;
    if(!ShowArms&&Rig.Sections[S].BodyArm){
     if(B.Visible){FC->SetSectionVisible(S,false);B.Visible=false;}
     continue;
    }
    FAshenRigSection& Sec=FC->EnsureSection(S);
    constexpr int32 Chunk=512;
    auto Run=[&](int32 Begin,int32 End){
     for(int32 I=Begin;I<End;I++){
      FVector P,N,Tg;
      const int32 V=B.Source[I];
      Transform(V,P,N,Tg);
      Sec.Positions[I]=FVector3f(P);
      Sec.Tangents[I]=PackTangent(FVector3f(Tg),FVector3f(N),Rig.Vertices[V].Flip);
     }
    };
    if(Count>1024){
     ParallelFor((Count+Chunk-1)/Chunk,[&](int32 Part){
      Run(Part*Chunk,FMath::Min(Count,(Part+1)*Chunk));
     });
    }else Run(0,Count);
    FBox Box(ForceInit);
    for(int32 I=0;I<Count;I++)Box+=FVector(Sec.Positions[I]);
    Sec.LocalBox=Box;
    if(!B.Created){
     FC->FinalizeCreatedSection(S);
     B.Created=B.Visible=true;
    }else{
     Dirty.Add(S);
     if(!B.Visible){FC->SetSectionVisible(S,true);B.Visible=true;}
    }
   }
   if(!Dirty.IsEmpty())FC->CommitUpdates(Dirty);
   return;
  }
  UProceduralMeshComponent* C=Mesh.ProcComp();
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
   if(Count>1024){
    ParallelFor((Count+Chunk-1)/Chunk,[&](int32 Part){
     for(int32 I=Part*Chunk,End=FMath::Min(Count,I+Chunk);I<End;I++)
      Transform(B.Source[I],B.Positions[I],B.Normals[I],B.Tangents[I].TangentX);
    });
   }else{
    for(int32 I=0;I<Count;I++)
     Transform(B.Source[I],B.Positions[I],B.Normals[I],B.Tangents[I].TangentX);
   }
   if(!B.Created){
    C->CreateMeshSection(S,B.Positions,B.Triangles,B.Normals,B.Uv,NoColor,B.Tangents,false);
    B.Created=B.Visible=true;
   }else{
    C->UpdateMeshSection(S,B.Positions,B.Normals,NoUv,NoColor,B.Tangents);
    if(!B.Visible){C->SetMeshSectionVisible(S,true);B.Visible=true;}
   }
  }
 }
 // Transform from weapon bind space through the final hand attachment.
 template<typename FEmit>
 void UploadBlade(FMesh& Mesh,const AshenRigCore::M34& Hand,const FEmit& Emit){
  const AshenRigCore::FRig& Blade=Models[Mesh.Model]->Rig;
  Upload(Mesh,[&](int32 V,FVector& Pos,FVector& Normal,FVector& Tangent){
   const AshenRigCore::FVertex& X=Blade.Vertices[V];
   Emit(AshenRigCore::MulPoint(Hand,X.Pos),AshenRigCore::MulDir(Hand,X.Normal),
        AshenRigCore::MulDir(Hand,X.Tangent),Pos,Normal,Tangent);
  });
 }
 // Skin, eye and both weapon attachments share the final layered pose.
 void Animate(FCharacter& Ch,const AshenAnim::FTrack& Track,float Dt,bool UnarmedIdle=false){
  const AshenRigCore::FRig& Rig=Models[Ch.Model]->Rig;
  // Short ledge grabs in L00 can last just four Source frames.
  const float Blend=(&Ch==&Body&&Mantling)?.035f:Options.BlendSeconds;
  Ch.Mixer.Update(Rig,Track,Clock,Dt,Blend,Options.AttackBlendSeconds,UnarmedIdle,-1.f,PlayerClock);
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
  int32 Index=FindModel(R.Model);
  if(Index==INDEX_NONE&&SharedAsync&&(SharedIndex.IsValid()||SharedFiles.Contains(R.Model))){
   if(R.Flags&AshenAnim::kViewModel){
    for(int32 I=0;I<Models.Num();++I)if(Models[I]->Eye>=0&&Models[I]->Rig.Usable(R.Sequence)){Index=I;break;}
   }else if(!FailedShared.Contains(R.Model))return INDEX_NONE;
  }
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
  float Flip=0.f,Aim=0.f,Overhead=0.f,Backswing=0.f,Swing=0.f;
  for(const auto& L:Hands.Mixer.Layers){
   const FString& Label=M.Labels[L.Play.Sequence];
   const float T=L.Play.Phase;
   const float W=L.Weight*(L.Present?1.f:1.f-Smooth(L.FadeAge/L.FadeTime));
   const bool In=Label.EndsWith(TEXT("_in")),Out=Label.EndsWith(TEXT("_out"));
   // Follow the same order as the pose. A finished layer can still be
   // present at full weight underneath its successor for several ticks.
   const bool Stab=Label.Contains(TEXT("ground_impal_sword"));
   const bool Back=Label.Contains(TEXT("bigslash_sword_noshield_B_"));
   // Keep the relative pose of both arms and the attachment intact.
   // Ramp in during wind-up and leave the neutral pose unchanged.
   const bool Arc=PlayerClock&&!Back&&(Label.Contains(TEXT("bigslash_sword_noshield_"))||
                                    Label.Contains(TEXT("combo_sword_huge_noshield")));
   const float Envelope=(Out?1.f:Smooth(T/.3f))*(In?1.f:1.f-Smooth((T-.73f)/.27f));
   const float Frame=Label.EndsWith(TEXT("_idle"))?1.f:Envelope;
   Swing+=W*((Arc?Frame:0.f)-Swing);
   const float Held=In?Smooth((T-.35f)/.65f):Out?1.f-Smooth(T/.22f):1.f;
   Backswing+=W*((Back?Held:0.f)-Backswing);
   const float Reverse=In?Smooth((T-.54f)/.41f):Out?1.f-Smooth((T-.05f)/.47f):1.f;
   Flip+=W*((Stab?Reverse:0.f)-Flip);
   const float Contact=Stab&&!In&&!Out?Smooth((T-.18f)/.13f)*(1.f-Smooth((T-.78f)/.2f)):0.f;
   Aim+=W*(Contact-Aim);
   Overhead+=W*((Stab?1.f:0.f)-Overhead);
  }
  if(!View.Bone&&!View.Game){
   // At the held backstroke the animated eye turns ~65 degrees. In
   // delta space the hilt is only 6 units ahead and the wrist covers
   // the reticle. Reframe the entire viewmodel, including the blade.
   // Keep the high grip inside the top edge, leaving the contact
   // pose untouched so the sleeves stay clear of the near plane.
   const V3 P=View.Point(Origin(Grip));
   if(Swing>0.f){
    // In delta space a raised grip can sit 20 units above the eye
    // but only 10 ahead. Ease the whole model back into the frustum
    // near the top. A wide follow-through must be free to leave the
    // screen, or the open ends of the sleeves enter the frustum.
    const float Rise=Smooth((P.Z-4.f)/14.f);
    const float Wide=Smooth((std::fabs(P.Y)-.78f*P.X)/10.f);
    View.Rest.M[3]+=Swing*(3.f+5.f*Rise)*(1.f-Wide);
    View.Rest.M[11]-=Swing*6.f*Rise;
   }
   const float High=Overhead*Smooth((P.Z-3.f)/19.f);
   View.Rest.M[3]+=13.f*Backswing+6.f*High;
   View.Rest.M[7]-=1.5f*Backswing;
   View.Rest.M[11]+=-9.f*Backswing-15.f*High;
  }
  if(Flip<=0.f)return;
  Grip=Mul(Grip,FromPose({},Angles(180.f*Flip,0,0)));
  if(Aim<=0.f||View.Game)return;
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
 // The bow hangs on the left hand and bends with its own clips, whose root
 // holds the quarter turn PlaceSword's caller applies to the sword.
 FMesh HandArrow,FlightMesh[AshenArrows::MaxItems];
 bool HandArrowDrawn=false;
 AshenArrows::FBend BowBend;
 AshenRigCore::FPose BowPose,BowRest;
 std::vector<AshenRigCore::M34> BowWorld,BowSkin;
 static bool SampleLabel(const FModel& M,const TCHAR* Label,float Phase,AshenRigCore::FPose& Out){
  const int32 Seq=M.Labels.IndexOfByKey(Label);
  if(!M.Rig.Usable(Seq))return false;
  AshenRigCore::Sample(M.Rig,M.Rig.Clips[M.Rig.Sequences[Seq].Clip],Phase,Out);
  return true;
 }
 // The two draw clips end in opposite grips. The throw clip moves the
 // right dagger from its handle to the tip. Only a single bone moves.
 AshenRigCore::FPose ItemPose;
 AshenRigCore::M34 ItemOffset(const FWeaponRule& Rule,const FModel& Item,const FModel& View,bool Left){
  using namespace AshenRigCore;
  if(Rule.Kind!=TEXT("daggers")||Item.Rig.Bones.size()!=1)return Rule.Offset;
  const TCHAR* Clip=Left?TEXT("left_draw"):TEXT("right_draw");
  float Phase=1.f;
  for(const auto& L:Hands.Mixer.Layers)if(L.Present&&L.Weight>.05f&&View.Labels.IsValidIndex(L.Play.Sequence)){
   const FString& Name=View.Labels[L.Play.Sequence];
   if(Name.Contains(TEXT("daggers_draw"))||Name.Contains(TEXT("daggers_quickdraw")))Phase=L.Play.Phase;
   else if(Name.Contains(TEXT("daggers_undraw")))Phase=1.f-L.Play.Phase;
   else if(!Left&&Name.Contains(TEXT("throw_daggers"))){
    const bool End=Name.Contains(TEXT("_out"))||Name.Contains(TEXT("_cancel"));
    Clip=End?TEXT("right_throw_aim"):TEXT("right_aim_throw");
    Phase=Name.EndsWith(TEXT("_idle"))?1.f:L.Play.Phase;
   }
  }
  if(!SampleLabel(Item,Clip,Phase,ItemPose))return Rule.Offset;
  return Mul(FromPose(ItemPose.Pos[0],ItemPose.Rot[0]),Item.Rig.Bones[0].PoseToBone);
 }
 template<typename FEmit>
 void DrawBow(const FModel& M,float Dt,const AshenRigCore::M34& Grip,const FEmit& Emit,const FTransform& Placement,uint32 ArrowHash){
  using namespace AshenRigCore;
  AshenArrows::FAction Action;
  for(const auto& L:Hands.Mixer.Layers)if(L.Present&&M.Labels.IsValidIndex(L.Play.Sequence)){
   const auto Mine=AshenArrows::PlayerAction(M.Labels[L.Play.Sequence],L.Play.Phase);
   if(Mine.Known)Action=Mine; // sorted: the newest decides
  }
  const FModel& B=*Models[Sword.Model];
  const auto Clip=BowBend.Tick(Action,Dt);
  if(!SampleLabel(B,Clip.Name,Clip.Phase,BowPose))BowPose=B.Rig.Bind; // data without the clips
  else if(Clip.Weight<1.f&&SampleLabel(B,TEXT("idle"),0.f,BowRest))BlendFrom(BowRest,BowPose,Clip.Weight);
  if(BowPose.Pos.size()==B.Rig.Bones.size()&&BowPose.Rot.size()==B.Rig.Bones.size()){
   BuildMatrices(B.Rig,BowPose,BowWorld,BowSkin);
   for(M34& X:BowSkin)X=Mul(Grip,X);
  }else BowSkin.assign(B.Rig.Bones.size(),Grip); // legacy manifest without bindPose: rigid bind vertices
  Upload(Sword,[&](int32 V,FVector& Pos,FVector& Normal,FVector& Tangent){
   V3 P,N,Tg;
   SkinVertex(B.Rig.Vertices[V],BowSkin.data(),P,N,Tg);
   Emit(P,N,Tg,Pos,Normal,Tangent);
  });
  if(auto* C=Sword.Component.Get())C->SetWorldTransform(Placement);
  Sword.Show();
  M34 At;
  const int32 Index=AshenArrows::ArrowsOn()&&WeaponReady(ArrowHash)?FindModel(ArrowHash):ArrowModel();
  if(Index==INDEX_NONE||!PlaceArrow(M.Rig,Hands.World,Action.Held,At)||!Bind(HandArrow,Index,false))return;
  const FRig& Shaft=Models[Index]->Rig;
  Upload(HandArrow,[&](int32 V,FVector& Pos,FVector& Normal,FVector& Tangent){
   const FVertex& X=Shaft.Vertices[V];
   Emit(MulPoint(At,X.Pos),MulDir(At,X.Normal),MulDir(At,X.Tangent),Pos,Normal,Tangent);
  });
  if(auto* C=HandArrow.Component.Get())C->SetWorldTransform(Placement);
  HandArrow.Show();HandArrowDrawn=true;
 }
 int32 ArrowModel(){
  static const uint32 Hash=AshenAnim::HashPath(AshenArrows::ArrowPath);
  if(!AshenArrows::ArrowsOn())return INDEX_NONE;
  const int32 Index=FindModel(Hash);
  return Index!=INDEX_NONE&&MaterialsReady(Index)?Index:INDEX_NONE;
 }
 // 224ef260: in the hand the arrow takes the attachment, on the string it
 // starts there and points at Arrows_Aim without roll.
 static bool PlaceArrow(const AshenRigCore::FRig& Rig,const std::vector<AshenRigCore::M34>& Bones,
                        AshenArrows::EHeld Held,AshenRigCore::M34& Out){
  using namespace AshenRigCore;
  if(Held==AshenArrows::EHeld::None)return false;
  const FPoint *Hand=Rig.FindPoint("RightHand_Arrows"),*Aim=Rig.FindPoint("Arrows_Aim");
  if(!Hand||!Aim)return false;
  Out=Mul(Bones[Hand->Bone],Hand->Local);
  if(Held==AshenArrows::EHeld::Hand)return true;
  const V3 P=Origin(Out),X=Unit(Origin(Mul(Bones[Aim->Bone],Aim->Local))-P);
  const V3 Y=Unit(Cross({0.f,0.f,1.f},X)),Z=Cross(X,Y);
  Out=M34{{X.X,Y.X,Z.X,P.X, X.Y,Y.Y,Z.Y,P.Y, X.Z,Y.Z,Z.Z,P.Z}};
  return true;
 }
 int32 BoltModel(){
  static const uint32 Hash=AshenAnim::HashPath(AshenArrows::BoltPath);
  if(!AshenArrows::ArrowsOn())return INDEX_NONE;
  const int32 Found=FindModel(Hash);
  return Found!=INDEX_NONE&&MaterialsReady(Found)?Found:INDEX_NONE;
 }
 // Free arrows, one small mesh each: uploaded once, then only moved.
 void TickArrows(float Dt){
  auto& Table=Stream.Arrows;
  const int32 Arrow=ArrowModel(),Bolt=BoltModel();
  if(Table.HasPacket&&LastPacketAt-Table.SeenAt>.5)for(auto& F:Table.Flights)F.Listed=false;
  Table.Tick(Dt);
  for(int32 I=0;I<AshenArrows::MaxItems;++I){
   auto& F=Table.Flights[I];
   FMesh& Mesh=FlightMesh[I];
   // Data without the bolt model keeps drawing the bow arrow.
   const int32 Index=(F.Item.Flags&AshenArrows::Bolt)&&Bolt!=INDEX_NONE?Bolt:Arrow;
   if(!F.Used||Index==INDEX_NONE||!Bind(Mesh,Index,true)){Mesh.Hide();continue;}
   if(!Mesh.StaticUploaded){UploadPosed(Mesh);Mesh.StaticUploaded=true;}
   UMeshComponent* C=Mesh.Component.Get();
   const bool New=!Mesh.Shown;
   C->SetWorldTransform(HandToUeTransform(AshenRigCore::FromPose({},AshenRigCore::Angles(F.Item.Rot[0],F.Item.Rot[1],F.Item.Rot[2])),ToGame(F.At)));
   // No motion vector from where this mesh drew its previous arrow.
   if(New||F.ResetMotion)C->ResetSceneVelocity();
   F.ResetMotion=false;
   Mesh.Show();
  }
 }
 // The first frame of the first clip: the ballista bolt lies a quarter turn off
 // in its bind pose, the bow arrow's pose is the identity.
 void UploadPosed(FMesh& Mesh){
  using namespace AshenRigCore;
  const FRig& Rig=Models[Mesh.Model]->Rig;
  if(Rig.Clips.empty()){UploadRigid(Mesh);return;}
  FPose Pose;std::vector<M34> Bones,Skin;
  Sample(Rig,Rig.Clips[0],0.f,Pose);
  BuildMatrices(Rig,Pose,Bones,Skin);
  Upload(Mesh,[&](int32 V,FVector& Pos,FVector& Normal,FVector& Tangent){
   V3 P,N,Tg;
   SkinVertex(Rig.Vertices[V],Skin.data(),P,N,Tg);
   Pos=FVector(P.X,-P.Y,P.Z)*2.54;
   Normal=FastUnitUe(N.X,-N.Y,N.Z);
   Tangent=FastUnitUe(Tg.X,-Tg.Y,Tg.Z);
  });
 }
 void UploadRigid(FMesh& Mesh){
  const AshenRigCore::FRig& Rig=Models[Mesh.Model]->Rig;
  Upload(Mesh,[&Rig](int32 V,FVector& Pos,FVector& Normal,FVector& Tangent){
   const AshenRigCore::FVertex& X=Rig.Vertices[V];
   Pos=FVector(X.Pos.X,-X.Pos.Y,X.Pos.Z)*2.54;
   Normal=FastUnitUe(X.Normal.X,-X.Normal.Y,X.Normal.Z);
   Tangent=FastUnitUe(X.Tangent.X,-X.Tangent.Y,X.Tangent.Z);
  });
 }
 void TickHands(float Dt,const FTransform& Camera,float WorldVerticalTan){
  if(Dt>0.f){
   const FVector Eye=Camera.GetLocation();
   // Teleports are not movement.
   const float V=HasLastEye?float(FVector::Dist2D(Eye,LastEye))/2.54f/Dt:0.f;
   if(V<1500.f)EyeSpeed+=(V-EyeSpeed)*(1.f-FMath::Exp(-Dt/.1f));
   LastEye=Eye;HasLastEye=true;
  }
  HandsActive=BodyArms=false;
  HideLegacy=!BodyAttached||Traversal;
  if(HideLegacy){
   Hands.Unbind();Sword.Hide();HandReveal=0.f;HandAngles.Placed=false;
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
   Hands.Unbind();Sword.Hide();HandAngles.Placed=false;
  };
  if(!T){
   HideLegacy=!SwordDrawn&&(!Stream.Table.HasPacket||Stream.Table.BodyAt(CameraQ));
   Fallback(Why);return;
  }
  const AshenAnim::FRecord& R=T->R;
  int32 Weapon=INDEX_NONE;
  const AshenRigCore::FPoint* Grip=nullptr;
  bool Bow=false;
  const FModel& M=*Models[Index];
  const auto& Sample=WithoutStaleLayers(*T,Index);
  uint32 WeaponHash=R.Weapon,Other=0;
  const char* OtherPoint="LeftShield";
  const FString* Label=&M.Labels[R.Sequence];
  bool HasShield=Label->Contains(TEXT("_shield"));
  if(Weapons.Num()){
   float Weight=0.f,ShieldWeight=0.f;
   for(const auto& L:Sample.Layers)if(L.Weight>.05f&&M.Labels.IsValidIndex(L.Sequence)){
    const FString& Name=M.Labels[L.Sequence];
    if(L.Weight>=ShieldWeight&&(Name.Contains(TEXT("_shield"))||Name.Contains(TEXT("_noshield")))){
     HasShield=Name.Contains(TEXT("_shield"));ShieldWeight=L.Weight;
    }
    if(L.Weight>=Weight){Label=&Name;Weight=L.Weight;}
   }
   // Unarmed kick and jump reuse sword_-named layers, so without a weapon
   // from Source only the pickup/draw layers may guess the sword (Source
   // sends the weapon ~0.7 s into the draw). RB_SWORD_DRAW_GUESS=0: never.
   const bool SwordGuess=Label->Contains(TEXT("sword_"))&&
    (Label->EndsWith(TEXT("_draw"))||Label->EndsWith(TEXT("quickdraw")))&&
    FPlatformMisc::GetEnvironmentVariable(TEXT("RB_SWORD_DRAW_GUESS"))!=TEXT("0");
   if(WeaponHash||SwordDrawn||Label->Contains(TEXT("daggers"))||Label->Contains(TEXT("staff"))||
      Label->Contains(TEXT("bow_"))||SwordGuess||Label->Contains(TEXT("lockpick")))
    WeaponHash=ResolveWeapon(WeaponHash,Label);
  }else if(FindModel(WeaponHash)==INDEX_NONE&&(SwordDrawn||(SharedAsync&&WeaponHash)))
   WeaponHash=AshenAnim::HashPath("models/items/weapons/sword_short/sword_short.mdl");
  const auto* Rule=Weapons.Find(WeaponHash);
  if(Rule){
   if(Rule->Other){Other=Rule->Other;OtherPoint=Rule->Second.c_str();}
   else if(Rule->Kind==TEXT("sword")||Rule->Kind==TEXT("axe")||Rule->Kind==TEXT("club")||Rule->Kind==TEXT("hammer")){
    static const bool UseShield=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_PLAYER_SHIELD"))!=TEXT("0");
    const auto* Player=UseShield?Stream.Table.Vitals.Player(Stream.Table.LastQ):nullptr;
    if(Player){
     const auto* Item=Weapons.Find(Player->Shield);
     if(Player->Shield)Other=Item&&Item->Kind==TEXT("shield")?Player->Shield:Defaults.FindRef(TEXT("shield"));
     NoteOnce(12,Player->Shield,[&]{return FString::Printf(TEXT("RIG VS01 shield source=%08x used=%08x"),Player->Shield,Other);});
    }else if(Rule->Kind==TEXT("sword")&&HasShield){
     Other=Defaults.FindRef(TEXT("shield"));
     NoteOnce(10,Other,[&]{return FString::Printf(TEXT("RIG shield inferred from layer used=%08x"),Other);});
    }
   }
   if(Other&&!WeaponReady(Other))Other=0;
  }
  if(!LoggedWeapon||LoggedWeaponHash!=R.Weapon||LastWeaponUsed!=WeaponHash){
   LastWeaponUsed=WeaponHash;
   LoggedWeapon=true;LoggedWeaponHash=R.Weapon;
   Note(FString::Printf(TEXT("RIG hands weapon source=%08x drawn=%d used=%08x"),R.Weapon,SwordDrawn?1:0,WeaponHash));
  }
  if(WeaponHash){
   Weapon=FindModel(WeaponHash);
   Bow=AshenArrows::BowOn()&&(Rule?Rule->Kind==TEXT("bow"):WeaponHash==AshenAnim::HashPath(AshenArrows::BowPath));
   Grip=Rule?WeaponPoint(M.Rig,Rule->Grip.c_str(),Bow?"LeftHand":"RightHand"):M.Rig.FindPoint(Bow?"LeftHand_Bow":"RightHand");
   if(Weapon==INDEX_NONE||!Grip||!MaterialsReady(Weapon)){
    NoteOnce(4,R.Weapon,[&]{return FString::Printf(TEXT("RIG off hands reason=unusable-weapon weapon=%08x model=%s"),R.Weapon,*ModelName(M.Path));});
    Fallback(EWhy::Weapon);return;
   }
  }
  if(!Hands.Used||Hands.Id!=R.Id||Hands.Serial!=R.Serial||Hands.Model!=Index){
   Hands.Unbind();
   Hands.Used=true;Hands.Id=R.Id;Hands.Serial=R.Serial;Hands.Model=Index;
  }
  const bool UnarmedIdle=Weapon==INDEX_NONE&&M.Labels[R.Sequence]==TEXT("idle01");
  const bool Rest=UnarmedIdle||(GameView()&&Weapon==INDEX_NONE&&M.Labels[R.Sequence]==TEXT("anm_reference"));
  const bool Idle=Rest&&std::none_of(Sample.Layers.begin(),Sample.Layers.end(),
   [&](const auto& L){return L.Weight>0.f&&M.Rig.Usable(L.Sequence);});
  // Unarmed, the game draws the arms of the body instead (LOD 2 of
  // player_basic, client.dll 241f4dcf).
  if(Idle&&GameView()){
   HideLegacy=BodyArms=true;Sword.Hide();Hands.Shield.Hide();NoteSequence(Hands,Sample);Hands.Mesh.Hide();
   // Unseen hands keep following the view, or they would swing in later.
   HandAngles.Tick(Dt,FAshenHandAngles::Share(M.Labels[R.Sequence],0.f),float(Camera.Rotator().Yaw));
   return;
  }
  if(Idle){
   // Lower the last valid pose, not the broken idle fingers. A short gap
   // between jump_in/idle/out reverses this movement without a flash.
   HideLegacy=true;Sword.Hide();Hands.Shield.Hide();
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
  const FTransform Placement=FTransform(FVector(0,0,GameView()?0.:-55.*(1.-AshenRigCore::Smooth(HandReveal))))*Camera;
  AshenRigCore::FView View;
  View.Bone=Options.HandsMode==EAshenHandsMode::Bone;
  View.Eye=Hands.World[M.Eye];
  View.Rest=M.RestEye;
  if(GameView()){
   using namespace AshenRigCore;
   const FRotator Look=Camera.Rotator();
   float Share=-1.f,Nod=0.f;
   for(const auto& L:Hands.Mixer.Layers)if(L.Present&&L.Weight>.05f&&M.Labels.IsValidIndex(L.Play.Sequence)){
    const float Mine=FAshenHandAngles::Share(M.Labels[L.Play.Sequence],L.Play.Phase);
    if(Mine>=0.f)Share=Mine; // layers are sorted: the top one decides
    Nod+=L.Weight*(FAshenHandAngles::Nod(M.Labels[L.Play.Sequence],L.Play.Phase)-Nod);
   }
   if(AshenRigCore::UseAction&&Weapon!=INDEX_NONE){
    const float Known=FAshenHandAngles::Share(AshenAnim::FAction(R.Reserved));
    if(Known>-2.f)Share=Known;
   }
   HandAngles.Tick(Dt,Share,float(Look.Yaw));
   // UE pitch and yaw are the negative Source ones.
   const float Lag=-FMath::FindDeltaAngleDegrees(float(Look.Yaw),HandAngles.Yaw);
   float Pitch=-float(Look.Pitch);const float Roll=float(Look.Roll);
   auto Fade=[](float P){return 1.f-FMath::Clamp((FMath::Abs(P)-45.f)/44.f,0.f,1.f);}; // mm_player_pitch_attenuate_hm
   static const bool HeadView=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_HEAD"))!=TEXT("0");
   if(HeadView&&Nod!=0.f){
    // The camera already nods (bridge.cpp headView): find the pitch without it.
    const float Seen=Pitch;
    for(int I=0;I<12;++I)Pitch+=.5f*(Seen-Nod*Fade(Pitch)-Pitch);
   }
   Nod*=Fade(Pitch);
   View.Game=true;View.Bone=false;
   View.Add=M.CameraAdd;
   View.Turn=Mul(InvertRigid(FromPose({},Angles(Pitch+Nod,0.f,Roll))),FromPose({},Angles(Pitch*HandAngles.Pitch,Lag,Roll)));
  }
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
   if(!Bow&&(!Rule||Rule->Kind==TEXT("sword")))PlaceSword(M,View,S,Placement,WeaponGrip);
   if(Rule&&Rule->Kind==TEXT("staff")){
    // Both animated grips are ~20 inches apart. When the left hand
    // releases the shaft in a swing, keep the right wrist's orientation.
    using namespace AshenRigCore;
    if(const auto* Left=M.Rig.FindPoint("LeftHand_Staff")){
     const V3 D=Origin(Mul(Hands.World[Left->Bone],Left->Local))-Origin(WeaponGrip);
     const V3 Axis=MulDir(WeaponGrip,{1,0,0}),Aim=Unit(D),C=Cross(Axis,Aim);
     const float Along=Dot(Axis,Aim);
     const float Blend=Saturate((Along-.75f)*5.f)*Saturate((9.f-std::abs(std::sqrt(Dot(D,D))-20.f))*.25f);
     if(Blend>0.f){
      const M34 Rot=FromPose({},Slerp({},Unit(Q4{C.X,C.Y,C.Z,1.f+Along}),Blend));
      const V3 At=Origin(WeaponGrip);
      WeaponGrip=Mul(Mul(FromPose(At-MulDir(Rot,At),{}),Rot),WeaponGrip);
     }
    }
   }
  }
  static const bool HandsCache=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_RIG_HANDS_CACHE"))!=TEXT("0");
  static const bool RigidSword=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_RIG_RIGID_SWORD"))!=TEXT("0");
  const AshenRigCore::M34* Skin=Hands.Skin.data();
  const AshenRigCore::M34 ViewMat=View.Matrix();
  const bool HandsSame=HandsCache&&Hands.Mesh.Shown&&Hands.LastSkin.size()==Hands.Skin.size()&&
   !Hands.Skin.empty()&&FMemory::Memcmp(Hands.LastSkin.data(),Hands.Skin.data(),Hands.Skin.size()*sizeof(AshenRigCore::M34))==0&&
   FMemory::Memcmp(&LastHandsViewMat,&ViewMat,sizeof(ViewMat))==0&&LastHandsS==S;
  if(!HandsSame){
   Upload(Hands.Mesh,[&](int32 V,FVector& Pos,FVector& Normal,FVector& Tangent){
    AshenRigCore::V3 P,N,Tg;
    AshenRigCore::SkinVertex(M.Rig.Vertices[V],Skin,P,N,Tg);
    Emit(P,N,Tg,Pos,Normal,Tangent);
    if(M.Rig.Vertices[V].ExtendSleeve)Pos.X-=12.*2.54;
   });
   Hands.LastSkin=Hands.Skin;LastHandsViewMat=ViewMat;LastHandsS=S;
  }
  if(auto* C=Hands.Mesh.Component.Get())C->SetWorldTransform(Placement);
  Hands.Mesh.Show();
  if(Weapon==INDEX_NONE){Sword.Hide();Hands.Shield.Hide();return;}
  if(Bow){
   Hands.Shield.Hide();
   DrawBow(M,Dt,WeaponGrip,Emit,Placement,Rule?Rule->Arrow:0);return;
  }
  auto Rigid=[&](FMesh& Mesh,const AshenRigCore::M34& At,const FWeaponRule* Item){
   using namespace AshenRigCore;
   const M34 Legacy{{0,-1,0,0, 1,0,0,0, 0,0,1,0}};
   const M34 Hand=Mul(At,Item?ItemOffset(*Item,*Models[Mesh.Model],M,&Mesh==&Hands.Shield):Legacy);
   if(RigidSword&&FMath::Abs(S-1.f)<1.e-3f){
    if(!Mesh.StaticUploaded){UploadRigid(Mesh);Mesh.StaticUploaded=true;}
    if(auto* C=Mesh.Component.Get())C->SetWorldTransform(HandToUeTransform(Mul(ViewMat,Hand),FVector::ZeroVector)*Placement);
   }else{
    UploadBlade(Mesh,Hand,Emit);
    Mesh.StaticUploaded=false;
    if(auto* C=Mesh.Component.Get())C->SetWorldTransform(Placement);
   }
   Mesh.Show();
  };
  Rigid(Sword,WeaponGrip,Rule);
  const auto* Left=Other?WeaponPoint(M.Rig,OtherPoint,"LeftHand"):nullptr;
  if(Left&&Bind(Hands.Shield,FindModel(Other),false))
   Rigid(Hands.Shield,AshenRigCore::Mul(Hands.World[Left->Bone],Left->Local),Weapons.Find(Other));
  else Hands.Shield.Hide();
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
  if(GameView())ArmReveal=Traversal?1.f:0.f;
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
 // Yaw from the feet to the nearer chain; RopeAhead is the distance.
 double RopeYaw(const FVector& Feet,double Fallback){
  double Best=42.;
  RopeAhead=0.;
  for(const FVector& Axis:{FVector(549,-2351,0),FVector(1409,2113,0)}){
   const FVector To=FVector(Axis.X-1408.,320.-Axis.Y,0.)-Feet/2.54;
   const double D=To.Size2D();
   if(D<Best&&D>1.){Best=RopeAhead=D;Fallback=FMath::RadiansToDegrees(FMath::Atan2(To.Y,To.X));}
  }
  return Fallback;
 }
 FVector ArmPlacement(const FVector& Feet,const FRotator& Facing,const FVector& Eye,float Pitch){
  FVector Shift=FVector::ZeroVector;
  if(OnRope&&GameView()){
   // The clip grips 14 units ahead of the feet and the body faces the
   // chain; follow only the remaining sway of the chain.
   if(RopeAhead>0.)Shift.X=FMath::Clamp(RopeAhead-14.,-5.,8.);
   return Shift;
  }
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
  // FX01 feet and AR04 camera share Q. If AN01 missed a frame, keep the
  // AR04 origin rather than moving the player back to the older pose.
  const FVector Feet=Exact?ToGame(R.Pos):BodyFeet;
  const FRotator Facing(0.,OnRope&&GameView()?RopeYaw(Feet,View.Yaw):View.Yaw,0.);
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
  const bool ShowArms=Traversal||BodyArms||(ArmReveal>0.f&&!HandsActive);
  if(View.Pitch>=-5.&&!Kicking&&!ShowArms){Body.Mesh.Hide();return;}
  if(!Bind(Body.Mesh,Index,false)){Hide(4,TEXT("mesh-bind-failed"));return;}
  const FVector Origin=BodyView.GetLocation()-Facing.RotateVector(Eye*2.54);
  const FVector Shift=ArmPlacement(Origin,Facing,Eye,View.Pitch);
  const bool RawArms=GameView();
  static const bool TuckSleeves=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_TUCK_SLEEVES"))!=TEXT("0");
  const bool Tuck=TuckSleeves&&BodyArms&&!Traversal;
  const float Down=OnRope&&!RawArms?AshenRigCore::Smooth((-float(View.Pitch)-5.f)/40.f):0.f;
  FClimbArm Arms[2];
  if(Down>0.f)for(int I=0;I<2;++I)Arms[I].Set(M.Rig,Body.World,I==0,Down);
  Upload(Body.Mesh,[&](int32 V,FVector& Pos,FVector& Normal,FVector& Tangent){
   const auto& Vertex=M.Rig.Vertices[V];
   AshenRigCore::V3 P,N,Tg;
   AshenRigCore::SkinVertex(Vertex,Body.Skin.data(),P,N,Tg);
   // Roll the upper rim toward the viewer's back, out of the downward
   // frustum. The legs, including the raised boot, are never shortened.
   const float Top=AshenRigCore::Smooth((Vertex.Pos.Z-40.f)/9.f);
   if(Vertex.BodyArm&&RawArms){
    P.X+=float(Shift.X);
    // The torso is rolled behind the eye, but its detached sleeve caps
    // sit in the frustum. Tuck only the shoulder rim (bind |X| 7.4..8.4)
    // back with the torso. Stop before the elbow weights begin at 14.
    if(Tuck)P.X-=12.f*(1.f-AshenRigCore::Smooth((std::fabs(Vertex.Pos.X)-8.5f)/5.5f));
   }else if(Vertex.BodyArm){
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
   const FVector Delta=NpcCentre(Ch)-BodyView.GetLocation();
   if(FVector::DotProduct(Delta,BodyView.GetRotation().GetForwardVector())>=-Bounds.SphereRadius)continue;
   const double D=Delta.SizeSquared();
   if(D>Farthest){Farthest=D;Victim=&Ch;}
  }
  if(Victim)Victim->Unbind();
  return Victim;
 }
 FCharacter* NpcSlot(int32 Id,int32 Serial,int32 ModelIndex,bool Hidden=false){
  FCharacter* Free=nullptr;
  for(FCharacter& Ch:Npc){
   if(Id>0&&Ch.Used&&Ch.Id==Id&&Ch.Serial==Serial){
    if(Ch.Model==ModelIndex)return &Ch;
    Ch.Unbind();
   }
   if(!Ch.Used&&(!Free||Ch.Mesh.Model==ModelIndex))Free=&Ch;
  }
  if(!Free)Free=ReclaimCorpse();
  if(!Free)return nullptr;
  const int32 Previous=Free->Mesh.Model;
  if(!Bind(Free->Mesh,ModelIndex,true))return nullptr;
  if(Hidden&&Previous!=ModelIndex)++HiddenModelChanges;
  Free->Used=true;Free->Id=Id;Free->Serial=Serial;Free->Model=ModelIndex;
  return Free;
 }
 // A fixed component origin keeps the live pose and RG01 in the same frame.
 // Blend the root along with the other local bones on the way back to AN01.
 static AshenRigCore::V3 SourcePos(const float* P){return {P[0],P[1],P[2]};}
 static void AnchorNpc(FCharacter& Ch,const float* P){
  if(Ch.Placed)return;
  Ch.Placed=true;Ch.State.Anchor=SourcePos(P);
  if(UMeshComponent* C=Ch.Mesh.Component.Get())C->SetWorldLocation(ToGame(P));
 }
 static FVector FastUnitUe(float X,float Y,float Z){
  const float Sq=X*X+Y*Y+Z*Z;
  if(Sq<1.e-8f)return FVector::ZeroVector;
  const float Inv=FMath::InvSqrt(Sq);
  return FVector(double(X*Inv),double(Y*Inv),double(Z*Inv));
 }
 static FTransform HandToUeTransform(const AshenRigCore::M34& Hand,const FVector& AnchorWorld){
  const float* M=Hand.M;
  const FMatrix R(
   FPlane(double(M[0]),double(-M[4]),double(M[8]),0.),
   FPlane(double(-M[1]),double(M[5]),double(-M[9]),0.),
   FPlane(double(M[2]),double(-M[6]),double(M[10]),0.),
   FPlane(0.,0.,0.,1.));
  const FVector Loc=AnchorWorld+FVector(double(M[3]*2.54f),double(-M[7]*2.54f),double(M[11]*2.54f));
  return FTransform(R.ToQuat(),Loc);
 }
 static void SkinAndEmitNpc(const AshenRigCore::FVertex& V,const AshenRigCore::M34* Skin,
                            FVector& Pos,FVector& Normal,FVector& Tangent){
  using namespace AshenRigCore;
  if(V.Weight[1]==0.f){
   // Single rigid bone: orthonormal rotation preserves unit length of Normal and Tangent.
   const M34& S=Skin[V.Bone[0]];
   const V3 P=MulPoint(S,V.Pos),N=MulDir(S,V.Normal),Tg=MulDir(S,V.Tangent);
   Pos=FVector(double(P.X*2.54f),double(-P.Y*2.54f),double(P.Z*2.54f));
   Normal=FVector(double(N.X),double(-N.Y),double(N.Z));
   Tangent=FVector(double(Tg.X),double(-Tg.Y),double(Tg.Z));
   return;
  }
  V3 P,N,Tg;
  SkinVertex(V,Skin,P,N,Tg);
  Pos=FVector(double(P.X*2.54f),double(-P.Y*2.54f),double(P.Z*2.54f));
  Normal=FastUnitUe(N.X,-N.Y,N.Z);
  Tangent=FastUnitUe(Tg.X,-Tg.Y,Tg.Z);
 }
 static void SkinAndEmitNpcFast(const AshenRigCore::FVertex& V,const AshenRigCore::M34* Skin,
                                FVector3f& Pos,FAshenPackedTangent& Tan){
  using namespace AshenRigCore;
  if(V.Weight[1]==0.f){
   const M34& S=Skin[V.Bone[0]];
   const V3 P=MulPoint(S,V.Pos),N=MulDir(S,V.Normal),Tg=MulDir(S,V.Tangent);
   Pos=FVector3f(P.X*2.54f,-P.Y*2.54f,P.Z*2.54f);
   Tan=PackTangent(FVector3f(Tg.X,-Tg.Y,Tg.Z),FVector3f(N.X,-N.Y,N.Z),V.Flip);
   return;
  }
  V3 P,N,Tg;
  SkinVertex(V,Skin,P,N,Tg);
  Pos=FVector3f(P.X*2.54f,-P.Y*2.54f,P.Z*2.54f);
  Tan=PackTangent(FastUnit3f(Tg.X,-Tg.Y,Tg.Z),FastUnit3f(N.X,-N.Y,N.Z),V.Flip);
 }
 // Bounds of the current pose from its bones, in the world: no vertex is skinned.
 FSphere PoseSphere(const FCharacter& Ch) const{
  const UMeshComponent* C=Ch.Mesh.Component.Get();
  if(!C||Ch.World.empty())return FSphere(ForceInit);
  FBox Box(ForceInit);
  for(const AshenRigCore::M34& M:Ch.World){
   const AshenRigCore::V3 P=AshenRigCore::Origin(M);
   Box+=FVector(P.X*2.54,-P.Y*2.54,P.Z*2.54);
  }
  // Flesh, armour and horns reach beyond the bones.
  const double Radius=Box.GetExtent().Size();
  return FSphere(C->GetComponentLocation()+Box.GetCenter(),Radius+FMath::Max(50.,Radius*.35));
 }
 FVector NpcCentre(const FCharacter& Ch) const{
  return Ch.Deferred?Ch.Seen.Center:Ch.Mesh.Component->Bounds.Origin;
 }
 // Camera-space test of the hull of two spheres (B may be A): false only when
 // both lie beyond the same side of a widened view.
 static bool HullInView(const FTransform& View,double TanH,double TanV,const FSphere& A,const FSphere& B){
  const FVector P=View.InverseTransformPositionNoScale(A.Center),Q=View.InverseTransformPositionNoScale(B.Center);
  auto Out=[&](double X,double Y,double Z){
   const double Len=FMath::Sqrt(X*X+Y*Y+Z*Z);
   return (P.X*X+P.Y*Y+P.Z*Z)/Len>A.W&&(Q.X*X+Q.Y*Y+Q.Z*Z)/Len>B.W;
  };
  return !(Out(-1,0,0)||Out(-TanH,1,0)||Out(-TanH,-1,0)||Out(-TanV,0,1)||Out(-TanV,0,-1));
 }
 struct FCaster {FVector At;double Reach;bool Sun;};
 TArray<FCaster> Casters;
 void GatherCasters(){
  Casters.Reset();
  const UWorld* W=World.Get();
  for(TObjectIterator<ULightComponent> It;It;++It){
   const ULightComponent* L=*It;
   if(L->GetWorld()!=W||!L->IsRegistered()||!L->IsVisible()||!L->CastShadows||!L->CastDynamicShadows||L->Intensity<=0.f)continue;
   if(const ULocalLightComponent* Local=Cast<ULocalLightComponent>(L))
    Casters.Add({L->GetComponentLocation(),Local->AttenuationRadius,false});
   else if(Cast<UDirectionalLightComponent>(L))Casters.Add({L->GetForwardVector(),4000.,true});
  }
 }
 // The character itself, or any shadow it can throw, may be on screen.
 bool MayShow(const FTransform& View,double TanH,double TanV,const FSphere& S) const{
  for(const FCaster& L:Casters){
   if(L.Sun){
    if(HullInView(View,TanH,TanV,S,FSphere(S.Center+L.At*L.Reach,S.W)))return true;
    continue;
   }
   const FVector Delta=S.Center-L.At;
   const double D=Delta.Size();
   if(D>L.Reach+S.W)continue;
   if(D<=S.W*1.25)return true;
   if(HullInView(View,TanH,TanV,S,FSphere(L.At+Delta*(FMath::Max(L.Reach,D)/D),S.W*FMath::Max(L.Reach,D)/D)))return true;
  }
  return false;
 }
 // Characters that nobody can see keep their last upload; NeedsUpload stays set,
 // so the first frame that can show them skins the current pose.
 void DeferUnseen(){
  static const bool On=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_NPC_CULL"))!=TEXT("0");
  bool Gathered=false;
  // Wider than the game camera: knockback, ultrawide and 16:10 pictures.
  const double TanV=ViewTanV*1.45,TanH=ViewTanV*(16./9.)*1.3;
  for(FCharacter& Ch:Npc){
   Ch.Deferred=false;
   if(!On||!Ch.Active||!Ch.Mesh.Component.IsValid()||!Ch.Mesh.Shown)continue;
   if(!Ch.NeedsUpload)continue;
   const FSphere Now=PoseSphere(Ch);
   Ch.Seen=Now;
   // Either sphere in view already forces the upload, regardless of lights.
   if(Now.W<=0.||Ch.Uploaded.W<=0.||HullInView(ViewNow,TanH,TanV,Now,Now)||
      HullInView(ViewNow,TanH,TanV,Ch.Uploaded,Ch.Uploaded))continue;
   if(!Gathered){Gathered=true;GatherCasters();}
   Ch.Deferred=!MayShow(ViewNow,TanH,TanV,Now)&&!MayShow(ViewNow,TanH,TanV,Ch.Uploaded);
   Ch.Skipped|=Ch.Deferred;
  }
  int32 Skipped=0;
  for(const FCharacter& Ch:Npc)if(Ch.Deferred)Skipped++;
  NpcSkipped=Skipped;
 }
 // The iris belongs to the pose that is uploaded in the same frame.
 void PaintEyes(){
  for(FCharacter& Ch:Npc){
   if(!Ch.Active||Ch.Deferred)continue;
   const FModel& M=*Models[Ch.Model];
   UMeshComponent* C=Ch.Mesh.Component.Get();
   if(!C||!M.Eyes.Ball.Num())continue;
   const SIZE_T Size=M.Eyes.Ball.Num()*sizeof(AshenFace::FIris);
   if(Ch.EyesModel==Ch.Model&&!FMemory::Memcmp(Ch.Iris,Ch.Painted,Size))continue;
   Faces.Paint(M.Face,M.Eyes,*C,Ch.Iris);
   FMemory::Memcpy(Ch.Painted,Ch.Iris,Size);Ch.EyesModel=Ch.Model;
  }
 }
 void LookNpc(FCharacter& Ch,const FVector& AnchorWorld){
  const FModel& M=*Models[Ch.Model];
  const AshenRigCore::FPoint* Eyes=M.Eyes.Ball.Num()?M.Rig.FindPoint("eyes"):nullptr;
  if(!Eyes)return;
  for(const auto& E:M.Face.Eyes)if(size_t(E.Bone)>=Ch.World.size())return;
  const AshenRigCore::M34 Head=AshenRigCore::Mul(Ch.World[Eyes->Bone],Eyes->Local);
  // The inverse of ToGame.
  const FVector Origin(AnchorWorld.X/2.54+1408.,320.-AnchorWorld.Y/2.54,AnchorWorld.Z/2.54-416.);
  Faces.Look(M.Face,Ch.Id,Ch.Serial,M.Hash,Origin,Head.M,[&Ch](int32 B){return Ch.World[size_t(B)].M;},Ch.Face,Ch.Iris);
 }
 void FlushNpcMeshes(){
  DeferUnseen();
  PaintEyes();
  struct FJob{FCharacter* Ch;int32 Section,Begin,End;FBox Bounds;};
  TArray<FJob,TInlineAllocator<128>> Jobs;
  constexpr int32 Chunk=1024;
  for(FCharacter& Ch:Npc){
   if(!Ch.NeedsUpload||Ch.Deferred)continue;
   if(!Ch.Active||!Ch.Mesh.Component.IsValid()){Ch.NeedsUpload=false;continue;}
   Ch.Face.Refresh(Models[Ch.Model]->Face);
   for(int32 S=0;S<Ch.Mesh.Sections.Num();++S){
    const int32 Count=Ch.Mesh.Sections[S].Source.Num();
    for(int32 I=0;I<Count;I+=Chunk)Jobs.Add({&Ch,S,I,FMath::Min(Count,I+Chunk),FBox(ForceInit)});
   }
  }
  if(Jobs.IsEmpty())return;
  const bool Fast=FastMeshOn();
  auto Run=[this,&Jobs,Fast](int32 J){
   FJob& Job=Jobs[J];
   FCharacter& Ch=*Job.Ch;
   const AshenRigCore::FRig& Rig=Models[Ch.Model]->Rig;
   const AshenRigCore::M34* Skin=Ch.Skin.data();
   FSectionBuffer& B=Ch.Mesh.Sections[Job.Section];
   const AshenFace::FModel& Face=Models[Ch.Model]->Face;
   AshenRigCore::FVertex Moved;
   if(Fast){
    if(UAshenRigMeshComponent* FC=Ch.Mesh.FastComp()){
     FAshenRigSection& Sec=FC->Sections[Job.Section];
     for(int32 I=Job.Begin;I<Job.End;++I){
      SkinAndEmitNpcFast(Ch.Face.Vertex(Face,B.Source[I],Rig.Vertices[B.Source[I]],Moved),Skin,Sec.Positions[I],Sec.Tangents[I]);
      Job.Bounds+=FVector(Sec.Positions[I]);
     }
    }
   }else{
    for(int32 I=Job.Begin;I<Job.End;++I)
     SkinAndEmitNpc(Ch.Face.Vertex(Face,B.Source[I],Rig.Vertices[B.Source[I]],Moved),Skin,B.Positions[I],B.Normals[I],B.Tangents[I].TangentX);
   }
  };
  if(Jobs.Num()>1)ParallelFor(Jobs.Num(),Run);
  else Run(0);
  if(Fast){
   for(const FJob& Job:Jobs){
    if(auto* FC=Job.Ch->Mesh.FastComp()){
     FBox& Bounds=FC->Sections[Job.Section].LocalBox;
     if(Job.Begin==0)Bounds=Job.Bounds;
     else Bounds+=Job.Bounds;
    }
   }
   for(FCharacter& Ch:Npc){
    if(!Ch.NeedsUpload||Ch.Deferred)continue;
    Ch.NeedsUpload=false;Ch.Uploaded=PoseSphere(Ch);
    UAshenRigMeshComponent* FC=Ch.Mesh.FastComp();
    if(!FC)continue;
    TArray<int32,TInlineAllocator<16>> Dirty;
    for(int32 S=0;S<Ch.Mesh.Sections.Num();++S){
     FSectionBuffer& B=Ch.Mesh.Sections[S];
     if(!B.Source.Num())continue;
     if(!B.Created){
      FC->FinalizeCreatedSection(S);
      B.Created=B.Visible=true;
     }else{
      Dirty.Add(S);
      // Back after skipped uploads: hiding drops the old pose, so it gives no motion.
      if(Ch.Skipped&&B.Visible){FC->SetSectionVisible(S,false);B.Visible=false;}
      if(!B.Visible){FC->SetSectionVisible(S,true);B.Visible=true;}
     }
    }
    Ch.Skipped=false;
    if(!Dirty.IsEmpty())FC->CommitUpdates(Dirty);
    Ch.Mesh.Show();
   }
   return;
  }
  const TArray<FVector2D> NoUv;
  const TArray<FColor> NoColor;
  for(FCharacter& Ch:Npc){
   if(!Ch.NeedsUpload||Ch.Deferred)continue;
   Ch.NeedsUpload=false;Ch.Uploaded=PoseSphere(Ch);
   UProceduralMeshComponent* C=Ch.Mesh.ProcComp();
   if(!C)continue;
   for(int32 S=0;S<Ch.Mesh.Sections.Num();++S){
    FSectionBuffer& B=Ch.Mesh.Sections[S];
    if(!B.Source.Num())continue;
    if(!B.Created){
     C->CreateMeshSection(S,B.Positions,B.Triangles,B.Normals,B.Uv,NoColor,B.Tangents,false);
     B.Created=B.Visible=true;
    }else{
     C->UpdateMeshSection(S,B.Positions,B.Normals,NoUv,NoColor,B.Tangents);
     if(!B.Visible){C->SetMeshSectionVisible(S,true);B.Visible=true;}
    }
   }
   Ch.Mesh.Show();
  }
 }
 void DrawGuardArrow(FCharacter& Ch,bool Bow,const FVector& AnchorWorld){
  using AshenArrows::EHeld;
  const FModel& M=*Models[Ch.Model];
  EHeld Held=EHeld::None;
  if(Bow&&!Ch.State.Dead&&!Ch.State.Physics){
   auto Look=[&](const AshenRigCore::FPlayback& P){
    if(!M.Labels.IsValidIndex(P.Sequence))return;
    const EHeld Mine=AshenArrows::GuardArrow(M.Labels[P.Sequence],P.Phase);
    if(Mine!=EHeld::None)Held=Mine;
   };
   Look(Ch.Mixer.Play);
   for(const auto& L:Ch.Mixer.Layers)if(L.Present)Look(L.Play);
  }
  AshenRigCore::M34 At;
  const int32 Index=Held==EHeld::None?INDEX_NONE:ArrowModel();
  if(Index==INDEX_NONE||!PlaceArrow(M.Rig,Ch.World,Held,At)||!Bind(Ch.Arrow,Index,true)){Ch.Arrow.Hide();return;}
  if(!Ch.Arrow.StaticUploaded){UploadRigid(Ch.Arrow);Ch.Arrow.StaticUploaded=true;}
  if(auto* C=Ch.Arrow.Component.Get())C->SetWorldTransform(HandToUeTransform(At,AnchorWorld));
  Ch.Arrow.Show();
 }
 void DrawNpc(FCharacter& Ch,uint32 Weapon){
  using namespace AshenRigCore;
  const FRig& Rig=Models[Ch.Model]->Rig;
  BuildMatrices(Rig,Ch.State.Final,Ch.World,Ch.Skin);
  auto Emit=[](V3 P,V3 N,V3 Tg,FVector& Pos,FVector& Normal,FVector& Tangent){
   Pos=FVector(double(P.X*2.54f),double(-P.Y*2.54f),double(P.Z*2.54f));
   Normal=FastUnitUe(N.X,-N.Y,N.Z);
   Tangent=FastUnitUe(Tg.X,-Tg.Y,Tg.Z);
  };
  const bool SkinSame=Ch.Mesh.Shown&&Ch.LastSkin.size()==Ch.Skin.size()&&
   !Ch.Skin.empty()&&FMemory::Memcmp(Ch.LastSkin.data(),Ch.Skin.data(),Ch.Skin.size()*sizeof(M34))==0;
  if(!SkinSame){
   Ch.NeedsUpload=true;
   Ch.LastSkin=Ch.Skin;
  }
  if(const UMeshComponent* C=Ch.Mesh.Component.Get())LookNpc(Ch,C->GetComponentLocation());
  if(Faces.Show(Models[Ch.Model]->Face,Ch.Id,Ch.Serial,Models[Ch.Model]->Hash,Ch.Face))Ch.NeedsUpload=true;
  Ch.Active=true;
  const FModel& Character=*Models[Ch.Model];
  const int32 Seq=Ch.Mixer.Play.Sequence;
  if(Weapon){
   const FString* Label=Character.Labels.IsValidIndex(Seq)?&Character.Labels[Seq]:nullptr;
   if(Weapons.Num()&&!Weapons.Contains(Weapon))for(const auto& L:Ch.Mixer.Layers)
    if(L.Present&&L.Weight>.5f&&Character.Labels.IsValidIndex(L.Play.Sequence))Label=&Character.Labels[L.Play.Sequence];
   Weapon=ResolveWeapon(Weapon,Label);
  }
  const FWeaponRule* Rule=Weapons.Find(Weapon);
  const bool Bow=Rule?Rule->Kind==TEXT("bow"):Weapon==AshenAnim::HashPath(AshenArrows::BowPath);
  Ch.State.Archer|=Bow;
  UMeshComponent* BodyComp=Ch.Mesh.Component.Get();
  if(!BodyComp)return;
  const FVector AnchorWorld=BodyComp->GetComponentLocation();
  auto Attach=[&](FMesh& Mesh,uint32 Hash,const char* Point,bool Turn){
   const FWeaponRule* Item=Weapons.Find(Hash);
   const FPoint* Grip=Item?WeaponPoint(Rig,Point,&Mesh==&Ch.Shield||Bow?"LeftHand":"RightHand"):Rig.FindPoint(Point);
   if(Item){LoadShared(Hash);Turn=false;}
   const int32 Index=Hash?FindModel(Hash):INDEX_NONE;
   if(!Grip||Index<0||!Models[Index]->Path.StartsWith(TEXT("models/items/"))||
      !MaterialsReady(Index)||!Bind(Mesh,Index,true)){
    if(Hash)NoteOnce(7,Hash,[&]{return FString::Printf(TEXT("RIG npc missing weapon=%08x"),Hash);});
    Mesh.Hide();return;
   }
   // Rigid attachment: upload mesh sections once in local weapon space, then
   // move the component transform instead of re-skinning every vertex per frame.
   if(!Mesh.StaticUploaded||Mesh.StaticTurned!=Turn){
    const FRig& Wpn=Models[Index]->Rig;
    Upload(Mesh,[&](int32 V,FVector& Pos,FVector& Normal,FVector& Tangent){
     const FVertex& X=Wpn.Vertices[V];
     auto Rot=[Turn](V3 A){return Turn?V3{-A.Y,A.X,A.Z}:A;};
     Emit(Rot(X.Pos),Rot(X.Normal),Rot(X.Tangent),Pos,Normal,Tangent);
    });
    Mesh.StaticUploaded=true;Mesh.StaticTurned=Turn;
   }
   M34 Hand=Mul(Ch.World[Grip->Bone],Grip->Local);
   if(Item)Hand=Mul(Hand,Item->Offset);
   if(UMeshComponent* C=Mesh.Component.Get())
    C->SetWorldTransform(HandToUeTransform(Hand,AnchorWorld));
   Mesh.Show();
  };
  // The bow needs the sword's quarter turn too: without it the string stands
  // sideways instead of facing the drawing hand.
  Attach(Ch.Blade,Weapon,Rule?Rule->Grip.c_str():Bow?"Lefthand_bow":"RightHand",!Bow||AshenArrows::BowOn());
  DrawGuardArrow(Ch,Bow,AnchorWorld);
  const uint32 Quiver=Character.QuiverHash?Character.QuiverHash:AshenAnim::HashPath("models/items/weapons/quiver_guard/quiver_guard.mdl");
  Attach(Ch.Quiver,Ch.State.Archer?Quiver:0,"Quiver",false);
  const bool Whole=!Models[Ch.Model]->Fragment; // a cut-off limb wears nothing
  Attach(Ch.Helmet,Whole?GearHash(Ch.Gear&0xffffu):0,"Helmet",false);
  if(Whole&&Rule&&Rule->Other)Attach(Ch.Shield,Rule->Other,Rule->Second.c_str(),false);
  else Attach(Ch.Shield,Whole?GearHash(Ch.Gear>>16,true):0,"LeftShield",false);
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
   if(!Ch.Mesh.Component.IsValid())continue;
   const double D=FVector::DistSquared(ToGame(P),NpcCentre(Ch));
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
 // The imported world disables collision. Intersect the visible static
 // triangles once on loss, in UE centimetres. Never invent a floor.
 double RagDrop(const FCharacter& Ch) const{
  using namespace AshenRigCore;
  if(!World.IsValid()||!Ch.Mesh.Component.IsValid())return 0.;
  const FVector OriginCm=Ch.Mesh.Component->GetComponentLocation();
  FVector Foot=FVector::ZeroVector;
  double Lowest=1.e30;
  for(const auto& V:Models[Ch.Model]->Rig.Vertices){
   V3 P,N,T;SkinVertex(V,Ch.Skin.data(),P,N,T);
   if(P.Z<Lowest){Lowest=P.Z;Foot=OriginCm+FVector(P.X,-P.Y,P.Z)*2.54;}
  }
  if(Lowest==1.e30)return 0.;
  const FVector A=Foot+FVector(0,0,3),B=Foot-FVector(0,0,2048);
  double Floor=B.Z;
  for(TActorIterator<AStaticMeshActor> It(World.Get());It;++It){
   const auto* C=It->GetStaticMeshComponent();
   if(It->IsHidden()||!C||!C->IsVisible()||C->Mobility!=EComponentMobility::Static)continue;
   const auto Box=C->Bounds.GetBox();
   if(!Box.IsInsideOrOnXY(Foot)||Box.Max.Z<Floor||Box.Min.Z>A.Z)continue;
   const UStaticMesh* Mesh=C->GetStaticMesh();
   const auto* Data=Mesh?Mesh->GetRenderData():nullptr;
   if(!Data||!Data->LODResources.Num())continue;
   const auto& L=Data->LODResources[0];
   const auto& P=L.VertexBuffers.PositionVertexBuffer;
   if(!P.GetVertexData()||!L.IndexBuffer.GetAllowCPUAccess())continue;
   const auto Indices=L.IndexBuffer.GetArrayView();
   const auto& X=C->GetComponentTransform();
   const FVector Start=X.InverseTransformPosition(A),End=X.InverseTransformPosition(B);
   const bool Vertical=Start.X==End.X&&Start.Y==End.Y;
   for(int32 I=0;I+2<Indices.Num();I+=3){
    const FVector U(P.VertexPosition(Indices[I])),V(P.VertexPosition(Indices[I+1])),W(P.VertexPosition(Indices[I+2]));
    if(Vertical&&(Start.X<FMath::Min3(U.X,V.X,W.X)||Start.X>FMath::Max3(U.X,V.X,W.X)||
                  Start.Y<FMath::Min3(U.Y,V.Y,W.Y)||Start.Y>FMath::Max3(U.Y,V.Y,W.Y)))continue;
    FVector Hit,Normal;
    if(FMath::SegmentTriangleIntersection(Start,End,U,V,W,Hit,Normal)&&
       FMath::Abs(X.TransformVectorNoScale(Normal).Z)>.55)
     Floor=FMath::Max(Floor,X.TransformPosition(Hit).Z);
   }
  }
  return Floor>B.Z?FMath::Max(0.,Foot.Z-Floor):0.;
 }
 static FTransform BoneToUe(const AshenAnim::FRagBone& B){
  const auto Q=AshenRigCore::Angles(B.Rot[0],B.Rot[1],B.Rot[2]);
  return FTransform(FQuat(-Q.X,Q.Y,-Q.Z,Q.W),ToGame(B.Pos)); // Y is mirrored
 }
 static AshenRigCore::FWorldBone BoneFromUe(int32 Bone,const FTransform& T){
  const FVector P=T.GetLocation()/2.54;const FQuat Q=T.GetRotation();
  return {Bone,{float(P.X+1408.),float(320.-P.Y),float(P.Z-416.)},{float(-Q.X),float(Q.Y),float(-Q.Z),float(Q.W)}};
 }
 void RememberRag(FNpcState& S,const AshenAnim::FRagdoll& R){
  if(!Dolls.IsReady())return;
  TArray<int32> Bones;TArray<FTransform> At;
  for(uint32 I=0;I<R.H.Count;++I){Bones.Add(R.Bones[I].Bone);At.Add(BoneToUe(R.Bones[I]));}
  S.Trail.Add(Stream.Table.LastMs,Bones,MoveTemp(At));
 }
 bool TakeDoll(FCharacter& Ch,const TCHAR* Why,bool Still=false){
  FNpcState& S=Ch.State;
  const FModel& M=*Models[Ch.Model];
  const bool Ok=Dolls.Take(S.DollKey(),M.Path,[&M](int32 B){
   return size_t(B)<M.Rig.Bones.size()?FName(UTF8_TO_TCHAR(M.Rig.Bones[B].Name.c_str())):FName();
  },S.Trail,Still);
  S.DollSince=Clock;S.DollAgain=false;
  S.Doll=Ok?FNpcState::DollLive:FNpcState::DollRefused;
  if(Ok)S.DollAt=S.Trail.Shots.Last().At;
  Note(FString::Printf(TEXT("RIG body %s (%s) prop=%d/%d model=%s live=%d ms=%.1f"),Ok?TEXT("taken"):TEXT("refused"),Why,
   S.Prop,S.PropSerial,*FPaths::GetBaseFilename(M.Path),Dolls.Live(),Dolls.Stats.TakeMs));
  Dolls.Stats.TakeMs=0.;
  return Ok;
 }
 // A dissolving body is gone after two seconds. If Source still has this one
 // later and it lies still or is moved there (carried, kicked), it was not
 // dissolving and Source is right again: it may hold things to pick up.
 bool SourceMoves(FNpcState& S,const AshenAnim::FRagdoll& R){
  if(Clock-S.DollSince<(Ashen::FRagdolls::Mode()==2?6.:2.5))return false;
  const FVector At=ToGame(R.Bones[0].Pos);
  if(!S.DollAgain){S.DollAgain=true;S.DollHome=S.DollLay=At;S.DollLayAt=Clock;return false;}
  if(FVector::DistSquared(At,S.DollLay)>2.*2.){S.DollLay=At;S.DollLayAt=Clock;}
  const bool Lies=Ashen::FRagdolls::Mode()==1&&S.RagQ!=Stream.Table.LastQ&&Clock-S.DollLayAt>.5;
  if(!Lies&&FVector::DistSquared(At,S.DollHome)<75.*75.)return false;
  Note(FString::Printf(TEXT("RIG body returned (%s) prop=%d/%d off=%.0f"),Lies?TEXT("lies"):TEXT("moved"),S.Prop,S.PropSerial,
   S.DollAt.Num()?FVector::Dist(At,S.DollAt[0].GetLocation()):-1.));
  return true;
 }
 void LeaveDoll(FNpcState& S){
  if(S.Doll==FNpcState::DollLive)Dolls.Drop(S.DollKey());
  S.Doll=FNpcState::DollNone;S.Trail=Ashen::FRagTrail();S.DollAt.Reset();
 }
 // Bodies under our own physics: one that Source dropped in mid-air, or
 // (RB_UE_RAGDOLL=2) every one from its death.
 void TickDolls(float Dt){
  using namespace AshenRigCore;
  if(!Dolls.IsReady())return;
  TSet<uint64> Owned;
  for(auto& Ch:Npc)if(Ch.Used&&Ch.State.Physics&&Ch.State.Doll==FNpcState::DollLive)Owned.Add(Ch.State.DollKey());
  Dolls.Keep(Owned);
  Dolls.Tick(Dt);
  if(Dt<=0.f)return;
  for(auto& Ch:Npc){
   FNpcState& S=Ch.State;
   if(!Ch.Active||!S.Physics)continue;
   if(S.Doll==FNpcState::DollNone&&LastPacketAt>S.LastRag&&Clock-S.LastRag>.05&&!CurrentProp(S)&&!Rising(Ch)&&S.Trail.Moving())TakeDoll(Ch,TEXT("gone"));
   if(S.Doll!=FNpcState::DollLive||!Dolls.Pose(S.DollKey(),S.DollAt))continue;
   FWorldBone Bones[AshenAnim::kMaxRagBones];
   const int32 Count=FMath::Min(S.DollAt.Num(),AshenAnim::kMaxRagBones);
   for(int32 I=0;I<Count;++I)Bones[I]=BoneFromUe(S.Trail.Bones[I],S.DollAt[I]);
   S.From=S.Final;
   if(!PhysicsPose(Models[Ch.Model]->Rig,Bones,Count,S.Anchor,S.Final)){S.Final=S.From;LeaveDoll(S);S.Doll=FNpcState::DollRefused;continue;}
   BlendFrom(S.From,S.Final,1.f-FMath::Exp(-Dt/.035f));
   DrawNpc(Ch,0);
   const auto End=Dolls.Settle(S.DollKey());
   if(End==Ashen::FRagdolls::EEnd::Live)continue;
   S.Doll=FNpcState::DollDone;
   Note(FString::Printf(TEXT("RIG body %s prop=%d/%d after=%.1f caught=%u"),
    End==Ashen::FRagdolls::EEnd::Rest?TEXT("rest"):TEXT("lost"),S.Prop,S.PropSerial,Dolls.Stats.RestAt,Dolls.Stats.Caught));
  }
 }
 // The owner is on its feet again: nothing to take over.
 bool Rising(const FCharacter& Ch) const{
  const auto* T=Ch.Id>0?Stream.Table.Find(Ch.Id,Ch.Serial):nullptr;
  return T&&!(T->R.Flags&(AshenAnim::kDead|AshenAnim::kHidden))&&T->SeenAt>Ch.State.LastRag;
 }
 // What the fire and the blood see: the bodies as they are drawn.
 void ListDolls(){
  DollList.Reset();
  for(const auto& R:Stream.Table.Ragdolls)DollList.Add(R);
  for(const auto& Ch:Npc){
   const auto& S=Ch.State;
   if(!Ch.Active||!S.Physics||S.DollAt.IsEmpty()||(S.Doll!=FNpcState::DollLive&&S.Doll!=FNpcState::DollDone))continue;
   int32 I=DollList.IndexOfByPredicate([&S](const AshenAnim::FRagdoll& R){return R.H.Id==S.Prop&&R.H.Serial==S.PropSerial;});
   if(I==INDEX_NONE){
    I=DollList.AddZeroed();
    DollList[I].H={S.Prop,S.PropSerial,Models[Ch.Model]->Hash,0,0,0};
   }
   auto& R=DollList[I];
   R.H.Count=uint32(FMath::Min(S.DollAt.Num(),AshenAnim::kMaxRagBones));
   for(uint32 K=0;K<R.H.Count;++K){ // positions only: nobody reads the angles
    const auto B=BoneFromUe(S.Trail.Bones[K],S.DollAt[K]);
    R.Bones[K]={B.Bone,{B.Pos.X,B.Pos.Y,B.Pos.Z},{0,0,0}};
   }
  }
 }
 void TickRagdollLoss(float Dt){
  static const bool Enabled=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_RAG_FALL"))!=TEXT("0");
  if(!Enabled||Dt<=0||Clock-LastPacketAt>.15)return;
  for(auto& Ch:Npc){
   auto& S=Ch.State;
   if(!Ch.Active||!S.Physics||S.Doll==FNpcState::DollLive||S.Doll==FNpcState::DollDone||S.RagMotion<0.||S.LastRag-S.RagMotion>.15||
      Clock-S.LastRag<.35||CurrentProp(S))continue;
   if(!S.DropChecked){
    S.DropChecked=true;
    const double Begin=FPlatformTime::Seconds();
    S.DropLeft=RagDrop(Ch);
    WorstRagDrop=FMath::Max(WorstRagDrop,FPlatformTime::Seconds()-Begin);
    ++RagDrops;
   }
   if(S.DropLeft<=0.)continue;
   S.DropSpeed=FMath::Min(1800.,S.DropSpeed+1524.*Dt);
   const double Step=FMath::Min(S.DropLeft,S.DropSpeed*Dt);
   S.DropLeft-=Step;
   const auto& Rig=Models[Ch.Model]->Rig;
   for(size_t I=0;I<Rig.Bones.size();++I)
    if(Rig.Bones[I].Parent<0)S.Final.Pos[I].Z-=float(Step/2.54);
   DrawNpc(Ch,0);
  }
 }
 // Source removes a severed part 10 s of game time after the cut (222cb770);
 // the body stays. A part merely left out of the packet, being far away or
 // over the limit, is kept until then.
 void TickSeveredParts(){
  static const bool Enabled=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_NPC_PARTS"))!=TEXT("0");
  if(!Enabled||Clock-LastPacketAt>.15)return;
  for(auto& Ch:Npc){
   const auto& S=Ch.State;
   if(Ch.Used&&S.Physics&&S.RagSince>=0.&&Models[Ch.Model]->Fragment&&Clock-S.RagSince>=10.&&
      Clock-S.LastRag>1.5&&!CurrentProp(S))Ch.Unbind();
  }
 }
 // A severed part is a new fragment prop seeded from a live actor. Remember
 // where it was attached, in the frame of the bone that stays on the body.
 struct FCut {
  uint32 Key=0,Base=0;
  int32 Id=0,Serial=0,Prop=0,PropSerial=0,PartBone=0;
  std::vector<std::string> Stay; // remaining bone and its parents
  AshenRigCore::V3 Local;
  double At=0.;
  bool Undead=false,Body=false;
 };
 TArray<FCut> Cuts;
 TSet<uint32> CutSeen;
 static FVector BoneWorld(const FCharacter& Ch,const AshenRigCore::V3& P){
  return Ch.Mesh.Component->GetComponentLocation()+FVector(P.X,-P.Y,P.Z)*2.54;
 }
 void NoteCut(const FModel& M,const AshenAnim::FRagdoll& R,const FCharacter& Source){
  using namespace AshenRigCore;
  const uint32 Key=HashCombine(uint32(R.H.Id),uint32(R.H.Serial));
  if(M.Cut<0||Source.Id<=0||CutSeen.Contains(Key))return;
  const FModel& From=*Models[Source.Model];
  if(From.Fragment)return;
  const int J=From.Rig.FindBone(M.Rig.Bones[M.Cut].Name.c_str());
  if(J<0||size_t(J)>=Source.World.size())return;
  const int P=From.Rig.Bones[J].Parent;
  if(P<0)return;
  CutSeen.Add(Key);
  FCut C;
  C.Key=Key;C.Base=M.RagBase;C.Id=Source.Id;C.Serial=Source.Serial;
  C.Prop=R.H.Id;C.PropSerial=R.H.Serial;C.PartBone=M.Cut;C.At=Clock;
  C.Undead=From.Path.Contains(TEXT("/undead/"));
  for(int B=P;B>=0;B=From.Rig.Bones[B].Parent)C.Stay.push_back(From.Rig.Bones[B].Name);
  C.Local=MulPoint(InvertRigid(Source.World[P]),Origin(Source.World[J]));
  Cuts.Add(MoveTemp(C));
 }
 void TickSevers(){
  using namespace AshenRigCore;
  Severs.Reset();
  for(int32 I=Cuts.Num()-1;I>=0;--I){
   FCut& C=Cuts[I];
   const float Age=float(Clock-C.At);
   if(Age>6.f||(!C.Body&&Age>1.f)){Cuts.RemoveAtSwap(I);continue;}
   const FCharacter* Torso=nullptr;
   const FCharacter* Part=nullptr;
   for(const auto& Ch:Npc){
    if(!Ch.Used||!Ch.Active||!Ch.State.Physics||!Ch.Mesh.Component.IsValid())continue;
    if(Ch.State.Prop==C.Prop&&Ch.State.PropSerial==C.PropSerial)Part=&Ch;
    else if(Ch.Id==C.Id&&Ch.Serial==C.Serial&&Models[Ch.Model]->RagBase==C.Base&&!Models[Ch.Model]->Fragment)Torso=&Ch;
   }
   if(!Torso)continue;
   int J=-1;
   for(const auto& Name:C.Stay)if((J=Models[Torso->Model]->Rig.FindBone(Name.c_str()))>=0)break;
   if(J<0||size_t(J)>=Torso->World.size())continue;
   C.Body=true;
   FSever S;
   S.Key=C.Key;S.Undead=C.Undead;S.Age=Age;
   S.Stump=BoneWorld(*Torso,MulPoint(Torso->World[J],C.Local));
   S.Out=(S.Stump-BoneWorld(*Torso,Origin(Torso->World[J]))).GetSafeNormal();
   if(Part&&size_t(C.PartBone)<Part->World.size()){
    S.Part=BoneWorld(*Part,Origin(Part->World[C.PartBone]));S.PartValid=true;
   }
   Severs.Add(S);
  }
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
  if(Index<0&&SharedAsync&&!FailedShared.Contains(H.Model)&&(SharedIndex.IsValid()||SharedFiles.Contains(H.Model)))return;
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
   const uint32 Worn=Separate||!Source?0:Source->Gear;
   if(M.Fragment&&!Slot&&Source&&Source->Active)NoteCut(M,R,*Source);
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
   Slot->Gear=Worn;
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
  const bool Same=S.Physics&&S.Prop==H.Id&&S.PropSerial==H.Serial;
  if(Same&&(S.Doll==FNpcState::DollLive||S.Doll==FNpcState::DollDone)&&!SourceMoves(S,R)){
   S.LastRag=Clock;S.RagQ=Stream.Table.LastQ;return;
  }
  if(!Same||S.Doll==FNpcState::DollLive||S.Doll==FNpcState::DollDone)LeaveDoll(S);
  AnchorNpc(Ch,R.Bones[0].Pos);
  if(!S.Physics||S.Prop!=H.Id||S.PropSerial!=H.Serial)S.Rest=S.Final.Pos.empty()?Rig.Bind:S.Final;
  S.From=S.Final;S.Final=S.Rest;
  if(!PhysicsPose(Rig,R,S.Anchor,S.Final)){S.Final=S.From;return Report(TEXT("invalid-pose"));}
  // TickNpc may run many times on a single packet.
  const FVector Point=ToGame(R.Bones[0].Pos);
  if(!S.Physics||S.Prop!=H.Id||S.PropSerial!=H.Serial){
   S.RagPoint=Point;S.RagMotion=-1.;S.LastRag=S.RagSince=Clock;
  }else if(S.RagQ!=Stream.Table.LastQ&&FVector::DistSquared(Point,S.RagPoint)>.25){
   S.RagMotion=Clock;S.RagPoint=Point;
  }
  if(S.RagQ!=Stream.Table.LastQ){S.LastRag=Clock;RememberRag(S,R);}
  S.RagQ=Stream.Table.LastQ;S.DropChecked=false;S.DropLeft=S.DropSpeed=0.;
  S.Prop=H.Id;S.PropSerial=H.Serial;S.Physics=true;S.Dead=false;
  if(!S.From.Pos.empty())BlendFrom(S.From,S.Final,1.f-FMath::Exp(-Dt/.035f));
  DrawNpc(Ch,0);
  Report(nullptr);
  // A knocked down character gets up where Source has it, so only the dead.
  if(S.Doll!=FNpcState::DollNone||H.NpcId||Dt<=0.f)return;
  if(S.Trail.Floating())TakeDoll(Ch,TEXT("dissolve"),true);
  else if(Ashen::FRagdolls::Mode()==2&&Clock-S.RagSince<.5&&S.Trail.Shots.Num()>=3&&S.Trail.Moving())TakeDoll(Ch,TEXT("death"));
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
 // A held back scene: between the released place and the next one, as the
 // Source client interpolates them, instead of walking after the newest one.
 void ClientPlace(FCharacter& Ch,const AshenAnim::FRecord& R){
  using namespace AshenRigCore;
  FNpcState& S=Ch.State;
  if(S.PlaceAt<0.||FMemory::Memcmp(S.Place,R.Pos,12)||FMemory::Memcmp(S.Place+3,R.Rot,12)){
   S.PlaceAt=Clock;FMemory::Memcpy(S.Place,R.Pos,12);FMemory::Memcpy(S.Place+3,R.Rot,12);
  }
  Ch.Location=FVector(R.Pos[0],R.Pos[1],R.Pos[2]);
  S.Rotation=Angles(R.Rot[0],R.Rot[1],R.Rot[2]);
  AshenAnim::FRecord Next{};double At=0.;
  if(!Stream.Next(R.Id,R.Serial,R,Next,At))return;
  const double Span=At-S.PlaceAt;
  const FVector To(Next.Pos[0],Next.Pos[1],Next.Pos[2]);
  if(Span<=0.||Span>.3||FVector::DistSquared(To,Ch.Location)>64.*64.)return;
  const float Part=Saturate(float((Clock-S.PlaceAt)/Span));
  Ch.Location=FMath::Lerp(Ch.Location,To,double(Part));
  S.Rotation=Slerp(S.Rotation,Angles(Next.Rot[0],Next.Rot[1],Next.Rot[2]),Part);
 }
 // Where the picture puts a live character (AshenStance.h), in Source units.
 FVector Stance(FCharacter& Ch,const AshenAnim::FRecord& R,float Dt){
  static const bool LeadOn=AshenStance::Enabled(TEXT("RB_SCENE_LEAD")),FeetOn=AshenStance::Enabled(TEXT("RB_NPC_FEET"));
  FNpcState& S=Ch.State;
  const FModel& M=*Models[Ch.Model];
  FVector At=Ch.Location;
  const auto Label=StringCast<ANSICHAR>(M.Labels.IsValidIndex(R.Sequence)?*M.Labels[R.Sequence]:TEXT(""));
  if(S.Lead.Has&&Stream.Delay<=0.){ // a held back picture is in step already
   float P[3];
   S.Lead.Show(float(Clock-S.MoveAt),S.MovePeriod,Dt,P);
   const float Share=LeadOn&&AshenStance::SceneClip(Label.Get())?
    AshenStance::LeadShare(float(FVector::Dist2D(ToGame(R.Pos),ViewNow.GetLocation())/2.54)):0.f;
   At=FMath::Lerp(At,FVector(P[0],P[1],P[2]),double(Share));
  }
  if(!FeetOn||!M.Path.StartsWith(TEXT("models/npc/")))return At;
  if(FVector::DistSquared2D(At,S.ProbeAt)>1.||FMath::Abs(At.Z-S.ProbeAt.Z)>.25||Clock>=S.ProbeNext){
   S.ProbeAt=At;S.ProbeNext=Clock+.5;S.Want=0.f;
   const float XYZ[]={float(At.X),float(At.Y),float(At.Z)};
   const FVector Origin=ToGame(XYZ);
   double Gap=0.;
   if(!AshenStance::Airborne(Label.Get())&&AshenStance::Support(World.Get(),Origin,9.*2.54,Gap))
    S.Want=AshenStance::FFeet::Want(float(Gap/2.54));
  }
  At.Z+=S.Feet.Tick(S.Want,Dt);
  return At;
 }
 // Nothing of a character is drawn inside the lens. In a held back scene the
 // body is where the camera of Source expects it: cutting triangles there only
 // opens sleeves and shows the inside of the model.
 void CutNearNpc(){
  static const bool On=AshenStance::Enabled(TEXT("RB_NPC_NEAR"));
  if(!On)return;
  const FVector Eye=ViewNow.GetLocation();
  for(FCharacter& Ch:Npc){
   if(!Ch.Active||Ch.Deferred)continue;
   const auto* T=Stream.Table.Find(Ch.Id,Ch.Serial);
   const FModel& M=*Models[Ch.Model];
   const bool Scene=T&&M.Labels.IsValidIndex(T->R.Sequence)&&AshenStance::SceneClip(StringCast<ANSICHAR>(*M.Labels[T->R.Sequence]).Get());
   const bool Synced=Stream.Delay>0.;
   const double Radius=(Synced?0.:Scene?10.:6.)*2.54,Worn=Synced?6.*2.54:Radius; // whole items
   const bool Close=Ch.Uploaded.W>0.&&FVector::DistSquared(Ch.Uploaded.Center,Eye)<FMath::Square(Ch.Uploaded.W+FMath::Max(Radius,Worn));
   if(!Close&&!Ch.Near)continue;
   if(auto* C=Ch.Mesh.FastComp())Ch.Near=AshenStance::CutNear(*C,Eye,Radius);
   for(FMesh* Item:{&Ch.Blade,&Ch.Quiver,&Ch.Helmet,&Ch.Shield,&Ch.Arrow})if(UMeshComponent* C=Item->Component.Get()){
    const FBox Box=C->CalcBounds(FTransform::Identity).GetBox();
    const bool Hide=Item->Shown&&Box.ComputeSquaredDistanceToPoint(C->GetComponentTransform().InverseTransformPosition(Eye))<Worn*Worn;
    if(Hide!=bool(C->bHiddenInGame))C->SetHiddenInGame(Hide);
    Ch.Near|=Hide;
   }
  }
 }
 void TickLive(FCharacter& Ch,const AshenAnim::FTrack& T,float Dt){
  using namespace AshenRigCore;
  FNpcState& S=Ch.State;
  const auto& R=T.R;
  const FRig& Rig=Models[Ch.Model]->Rig;
  const FVector Target(R.Pos[0],R.Pos[1],R.Pos[2]);
  // The server refreshes characters about 8 times a second and repeats the same
  // values in between: only a changed record is a new sample to walk towards.
  static const bool Smooth8=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_NPC_SMOOTH"))!=TEXT("0");
  const auto& L=S.LastLive;
  const bool Fresh=!Smooth8||R.Cycle!=L.Cycle||R.Sequence!=L.Sequence||R.Parity!=L.Parity||
   FMemory::Memcmp(R.Pos,L.Pos,sizeof(R.Pos))||FMemory::Memcmp(R.Rot,L.Rot,sizeof(R.Rot));
  const bool Returning=S.Physics||S.Dead;
  if(Returning){
   LeaveDoll(S);S.Physics=S.Dead=false;S.LastHit=-1.;S.Prop=0;S.From=S.Final;S.ReturnAge=0;
   Ch.Mixer=FMixer{};
  }
  const FVector Old=Ch.Location;
  const bool Snap=Returning||S.SampleAt<0||FVector::DistSquared(Target,Old)>64.*64.;
  const bool Packet=S.SampleAt!=T.SeenAt;
  // A record not walked towards yet must stay "changed".
  if(Packet||Snap)S.LastLive=R;
  if((Packet&&Fresh)||Snap){
   if(Smooth8){
    // Spread the step over one server period, a little longer than measured,
    // so that a late sample does not stop the character.
    const float Gap=float(T.SeenAt-S.MoveAt);
    if(!Snap&&S.MoveAt>=0&&Gap>.01f&&Gap<.25f)S.MovePeriod+=(Gap-S.MovePeriod)*.25f;
    S.SampleDt=Snap?0.f:FMath::Clamp(S.MovePeriod*1.15f,.015f,.17f);
   }else S.SampleDt=Snap?0.f:FMath::Clamp(float(T.SeenAt-S.SampleAt),.008f,.075f);
   S.MoveAt=T.SeenAt;
   S.Start=Old;S.Target=Target;S.StartRot=S.Rotation;
   S.Lead.Sample(R.Pos,S.MovePeriod,Snap);
   S.TargetRot=Angles(R.Rot[0],R.Rot[1],R.Rot[2]);
  }
  const float Alpha=S.SampleDt>0?Saturate(float(Clock-S.MoveAt+Dt)/S.SampleDt):1.f;
  S.SampleAt=T.SeenAt;
  Ch.Location=FMath::Lerp(S.Start,S.Target,double(Alpha));
  S.Rotation=Slerp(S.StartRot,S.TargetRot,Alpha);
  if(Stream.Delay>0.)ClientPlace(Ch,R);
  const float Travel=Snap?-1.f:float(FVector::Dist2D(Old,Ch.Location));
  static const bool Layers=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_NPC_LAYERS"))!=TEXT("0");
  Ch.Mixer.Glide=Layers?FMath::Clamp(S.MovePeriod*1.15f,.03f,.17f):0.f;
  Ch.Mixer.Update(Rig,T,Clock,Dt,Options.BlendSeconds,Options.AttackBlendSeconds,false,Travel,false,
                  CacheNpcAuto?&AutoStats:nullptr);
  NoteSequence(Ch,T);
  S.Final=Ch.Mixer.Pose;
  const FVector At=Stance(Ch,R,Dt);
  const V3 Place{float(At.X),float(At.Y),float(At.Z)};
  PlaceRoot(Rig,S.Final,Place-S.Anchor,S.Rotation);
  // mm_ai_ragdoll_blending_time
  static const float Rise=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_NPC_RISE"))==TEXT("0")?.18f:.4f;
  if(S.ReturnAge<Rise){
   S.ReturnAge+=Dt;BlendFrom(S.From,S.Final,Smooth(S.ReturnAge/Rise));
  }
  DrawNpc(Ch,R.Weapon);
 }
 // Source plays a Hit_* sequence (base or layer) for every blow it accepts.
 void DetectHit(FCharacter& Ch,const AshenAnim::FTrack& T){
  const FModel& M=*Models[Ch.Model];
  auto IsHit=[&M](int32 Seq){
   return M.Labels.IsValidIndex(Seq)&&(M.Labels[Seq].StartsWith(TEXT("Hit_"))||M.Labels[Seq].StartsWith(TEXT("Crawl_Hit_")))&&
          !M.Labels[Seq].Contains(TEXT("electrocuted"))&&
          // Blows that only met a shield or a parry draw no blood.
          !M.Labels[Seq].Contains(TEXT("shield"))&&!M.Labels[Seq].Contains(TEXT("disarmed"))&&
          !M.Labels[Seq].Contains(TEXT("stunned"));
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
  for(auto& Ch:Npc)if(Ch.Active&&!Ch.State.Dead&&!Ch.State.Physics&&!PropModels.Contains(Models[Ch.Model]->Hash)&&
     !Models[Ch.Model]->Path.StartsWith(TEXT("models/items/"))&&Clock-Ch.State.SampleAt<.15&&Ch.Mesh.Component.IsValid()){
   const FVector Delta=NpcCentre(Ch)-BodyView.GetLocation();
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
  if(PropFiles.Num())for(const auto& T:Stream.Table.Tracks)if(T.Used&&T.SeenAt==Clock)LoadProp(T.R.Model);
  TrackStrike();
  TickDolls(Dt);
  TickRagdollLoss(Dt);
  TickSeveredParts();
  // Seed the detached part before its companion replaces the live mesh.
  for(bool Parts:{true,false})for(const auto& R:Stream.Table.Ragdolls){
   const int32 I=FindModel(R.H.Model);
   if(Parts==(I>=0&&Models[I]->Fragment))TickRagdoll(R,Dt);
  }
  TickSevers();
  for(FCharacter& Ch:Npc)if(Ch.Used&&!Ch.State.Physics&&!Ch.State.Dead){
   const auto* T=Stream.Table.Find(Ch.Id,Ch.Serial);
   auto& S=Ch.State;
   const double Age=Clock-S.SampleAt;
   if(Ch.Active&&Ch.Mesh.Component.IsValid()&&Age>.2&&Age<1.&&S.LastHit>=S.SampleAt-.55&&S.LastHit>=0&&
      LastPacketAt>S.SampleAt+.15&&(!T||T->SeenAt<=S.SampleAt)&&
      FVector::DistSquared(BodyView.GetLocation(),NpcCentre(Ch))<FMath::Square(135.*2.54)&&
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
   FCharacter* Existing=nullptr;
   for(auto& Old:Npc)if(Old.Used&&Old.Id==R.Id&&Old.Serial==R.Serial){
    Existing=&Old;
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
   // A hidden live track may retire its own live slot. Never acquire a new
   // slot, replace a corpse or evict another character just to hide it.
   const bool Hidden=!Dead&&(R.Flags&AshenAnim::kHidden);
   if(Hidden&&SkipHiddenSlots){
    if(Existing&&!Existing->State.Dead&&!Existing->State.Physics)Existing->Unbind();
    continue;
   }
   FCharacter* Ch=NpcSlot(R.Id,R.Serial,Index,Hidden);
   if(!Ch){NoteOff(R,EWhy::Slots);continue;}
   FNpcState& S=Ch->State;
   if(!Dead||R.Reserved)Ch->Gear=R.Reserved;
   if(Dead){
    if(!Ch->DeathSeen&&Ch->Active)HitEvents.Add({R.Id,FVector(R.Pos[0],R.Pos[1],R.Pos[2]),true});
    Ch->DeathSeen=true;
    if(!S.Dead){AnchorNpc(*Ch,R.Pos);TickCorpse(*Ch,R,0.f);}
    continue;
   }
   if(Hidden){Ch->Unbind();continue;}
   if(Clock-T.SeenAt>.12&&Ch->Active)continue; // freeze through short AN01 gaps
   AnchorNpc(*Ch,R.Pos);
   DetectHit(*Ch,T);
   TickLive(*Ch,T,Dt);
  }
  // A lifeState record can be the last one for this NPC.
  for(FCharacter& Ch:Npc)if(Ch.Used&&Ch.State.Dead)
   TickCorpse(Ch,AshenAnim::FRecord{},Dt);
  ListDolls();
  FlushNpcMeshes();
  CutNearNpc();
 }
 void HideAll(){
  Dolls.Clear();DollList.Reset();
  HandsActive=false;
  HideLegacy=true;Traversal=OnRope=Mantling=false;ArmReveal=0;HandReveal=1;
  Hands.Unbind();Body.Unbind();Sword.Hide();HandAngles.Placed=false;BowBend={};
  HandArrow.Hide();for(FMesh& Mesh:FlightMesh)Mesh.Hide();
  for(FCharacter& Ch:Npc)if(Ch.Used)Ch.Unbind();
 }

 FTransform ViewNow=FTransform::Identity;
 double ViewTanV=.6873;
 int32 NpcSkipped=0;
 AshenRigCore::M34 LastHandsViewMat{};
 float LastHandsS=0.f;

public:
 FAshenRigOptions Options;
 // The camera is the view of the Source client (a scene): show the characters
 // as late as that client does, cl_interp = 0.1 s. RB_SCENE_SYNC=0: off.
 void SetClientView(bool On){
  static const bool Sync=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_SCENE_SYNC"))!=TEXT("0");
  Stream.Delay=On&&Sync?.1:0.;
 }
 // Set by the caller to play the samples back in game time.
 const AshenSlow::FClock* Playback=nullptr;
 void Receive(AshenSlow::FClock& Clk){Stream.Receive([&Clk](uint32 Q){Clk.Arrive(Q);});}
 // A finishing blow is on screen: the only moments the game slows down.
 bool IsFinishing() const{
  for(const AshenAnim::FTrack& T:Stream.Table.Tracks){
   if(!T.Used||!(T.R.Flags&AshenAnim::kViewModel)||Clock-T.SeenAt>Options.StaleSeconds)continue;
   const int32 Index=FindModel(T.R.Model);
   if(Index<0)continue;
   const AshenAnim::FAction Action(T.R.Reserved);
   if(AshenRigCore::UseAction&&Action.Move>=0){
    if(!Action.Finisher())continue; // over, or cut short: whatever still fades out
    for(const auto& L:T.Layers)
     if((L.Flags&AshenAnim::kLayerAction)&&!(L.Flags&AshenAnim::kLayerLoop)&&L.Cycle<.995f)return true;
   }
   for(const auto& L:T.Layers)if(L.Weight>.05f&&L.Cycle<.995f&&Models[Index]->Labels.IsValidIndex(L.Sequence)&&
      Models[Index]->Labels[L.Sequence].Contains(TEXT("combo_sword")))return true;
  }
  return false;
 }
 // Read by AshenImpacts.h: the player's attack layers and where the NPCs are.
 const AshenAnim::FTable& Table()const{return Stream.Table;}
 FString LabelOf(uint32 Model,int32 Sequence)const{
  const int32 Index=FindModel(Model);
  return Index>=0&&Models[Index]->Labels.IsValidIndex(Sequence)?Models[Index]->Labels[Sequence]:FString();
 }
 struct FHitEvent {int32 Id;FVector SourceFeet;bool Death;};
 TArray<FHitEvent> HitEvents; // filled by Tick, emptied by the caller
 // Cuts of the last few seconds, refreshed every tick: the stump follows the
 // body's bone, Part is the cut end of the flying piece. UE world cm.
 struct FSever {
  uint32 Key=0;bool Undead=false,PartValid=false;float Age=0.f;
  FVector Stump=FVector::ZeroVector,Out=FVector::UpVector,Part=FVector::ZeroVector;
 };
 TArray<FSever> Severs;

 void Note(const FString& Line) const{
  if(Log)Log(Line);
  else UE_LOG(LogTemp,Display,TEXT("%s"),*Line);
 }
 bool IsLoaded() const{return Models.Num()>0&&Stream.IsOpen();}
 // Everybody on their legs as posed in this frame, the player included:
 // key, rig, bones in model space, and the way from there to the world.
 void EachWalker(TFunctionRef<void(uint64,const AshenRigCore::FRig&,const std::vector<AshenRigCore::M34>&,TFunctionRef<FVector(const AshenRigCore::V3&)>)> Do) const{
  for(const FCharacter& Ch:Npc){
   const auto* C=Ch.Mesh.Component.Get();
   if(!Ch.Active||!C||Ch.State.Physics||Ch.State.Dead||Ch.World.empty()||!Models.IsValidIndex(Ch.Model))continue;
   const FVector At=C->GetComponentLocation();
   Do(uint64(uint32(Ch.Id))<<20|uint32(Ch.Serial),Models[Ch.Model]->Rig,Ch.World,[&At](const AshenRigCore::V3& P){return At+FVector(P.X,-P.Y,P.Z)*2.54;});
  }
  if(!Body.Used||!Body.Placed||Body.World.empty()||!Models.IsValidIndex(Body.Model))return;
  const FRotator Facing(0.,BodyView.Rotator().Yaw,0.);
  const FVector At=BodyView.GetLocation()-Facing.RotateVector(Body.Location*2.54);
  Do(1,Models[Body.Model]->Rig,Body.World,[&](const AshenRigCore::V3& P){return At+Facing.RotateVector(FVector(P.X,-P.Y,P.Z)*2.54);});
 }

 // Reads Dir/manifest.json and its RIG1 files and opens the AN01 socket.
 // Any failure leaves the module inactive.
 bool Load(UWorld* InWorld,const FString& Dir,const TMap<FString,UMaterialInterface*>& InMaterials,
           TFunction<void(const FString&)> InLog,int32 Port=28021){
  Shutdown();
  Log=MoveTemp(InLog);
  if(GameView()&&FPlatformMisc::GetEnvironmentVariable(TEXT("RB_HANDS_CAM"))==TEXT("0"))Options.HandsMode=EAshenHandsMode::Delta;
  Note(FString::Printf(TEXT("RIG hands camera=%s"),GameView()?TEXT("game"):TEXT("old")));
  // RB_BODY=1 still explicitly selects the legacy baked actor in AshenFight.
  AshenRigCore::SmoothShots=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_SWING_SMOOTH"))!=TEXT("0");
  AshenRigCore::UseAction=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_ACTION"))!=TEXT("0");
  PlayerClock=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_SWINGS"))!=TEXT("0");
  SkipHiddenSlots=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_NPC_SKIP_HIDDEN"))!=TEXT("0");
  CacheNpcAuto=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_NPC_AUTO_CACHE"))!=TEXT("0");
  const FString Mode=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_BODY"));
  BodyEnabled=Mode!=TEXT("0")&&Mode!=TEXT("1");
  if(!BodyEnabled)Note(Mode==TEXT("1")?TEXT("RIG body off legacy RB_BODY=1"):TEXT("RIG body off RB_BODY=0"));
  World=InWorld;
  ChapterRoot=FPaths::GetPath(Dir);
  ListProps(ChapterRoot);
  Dolls.Load(InWorld,ChapterRoot);
  Note(FString::Printf(TEXT("RIG bodies mode=%d ready=%d"),Ashen::FRagdolls::Mode(),Dolls.IsReady()?1:0));
  static const struct{uint32 Map;const char* Path;} Later[]={
   {1,"models/npc/guard/npc_guard.mdl"},{1,"models/npc/ghoul/npc_ghoul.mdl"},
   {1,"models/npc/villager_male/npc_villager_male.mdl"},{1,"models/npc/villager_female/npc_villager_female.mdl"},
   {1,"models/npc/cyclope_undead/npc_cyclope_undead.mdl"},{1,"models/npc/horse/horse.mdl"},
   {1,"models/npc/pig/pig.mdl"},{1,"models/npc/crow/npc_crow.mdl"},
   {2,"models/npc/leanna/npc_leanna.mdl"},{2,"models/npc/wizard/npc_wizard.mdl"}};
  for(const auto& C:Later)ChapterModels.Add(AshenAnim::HashPath(C.Path),{C.Map,FString(UTF8_TO_TCHAR(C.Path))});
  for(const TPair<FString,UMaterialInterface*>& Pair:InMaterials)SetMaterial(Pair.Key,Pair.Value);
  if(!Faces.Open())Note(TEXT("FACE off: FW01 port 28031 unavailable"));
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
  LoadGear(FPaths::GetPath(Dir)/TEXT("L01Gear"));
  ListShared(FPaths::GetPath(Dir)/TEXT("SharedRig"));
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
 // Map and inventory arrive via AR04 and UI01. A repeated generation of
 // the same map keeps its queue and resident equipment.
 template<class TUi> void WarmShared(uint32 Map,const TUi* Ui){
  if(!SharedAsync)return;
  const double Begin=FPlatformTime::Seconds();
  if(SharedIndex.IsValid()){
   if(!SharedIndex.IsReady())return;
   InstallIndex(SharedIndex.Get());SharedIndex=TFuture<FJsonPtr>();
  }
  if(Map!=WarmMap){
   Requests.Reset();SharedWanted.Reset();
   WarmMap=Map;LastUi=MAX_uint32;
   if(const auto* List=Preloads.Find(Map))for(uint32 H:*List)RequestShared(H,false);
   Note(FString::Printf(TEXT("RIG warm map=%s queued=%d"),Ashen::MapName(Map),Requests.Num()));
  }
  if(Ui&&LastUi!=Ui->Seq){
   LastUi=Ui->Seq;
   RequestFamily(Ui->ActiveModel);
   for(const auto& Item:Ui->Items)RequestFamily(Item.Model);
  }
  SharedFrame+=FPlatformTime::Seconds()-Begin;
 }
 // Once per frame. Camera is the world camera; Dt=0 while Source is paused
 // (freezes poses and staleness). Allowed=false hides everything.
 void Tick(float Dt,const FTransform& Camera,float WorldVerticalTan=.6873f,bool Allowed=true){
  if(!IsLoaded())return;
  Dt=FMath::Clamp(Dt,0.f,.1f);
  Clock+=Dt;
  Faces.Tick(Clock,Dt);
  AshenRigCore::GlideWeights=Playback&&Playback->Active;
  const int32 Received=Playback?Stream.Release(!Playback->Active,Playback->Due(),Clock):Stream.Poll(Clock);
  StatsPackets+=uint32(Received);
  if(Received>0)LastPacketAt=Clock;
  const uint32 SharedAtStart=Loading;
  if(SharedAsync){
   const double At=FPlatformTime::Seconds();
   PumpShared();
   SharedFrame+=FPlatformTime::Seconds()-At;
  }
  if(!Allowed){HideAll();SharedFrame=0.;return;}
  ViewNow=Camera;ViewTanV=WorldVerticalTan;
  const double Begin=FPlatformTime::Seconds();
  const bool Had=HandsActive;
  if(SharedFiles.Num()){
   for(const auto& T:Stream.Table.Tracks)if(T.Used&&T.SeenAt==Clock){
    LoadShared(T.R.Model);
    if(SharedAsync&&(T.R.Flags&AshenAnim::kViewModel))RequestFamily(T.R.Weapon);
   }
   for(const auto& R:Stream.Table.Ragdolls)LoadShared(R.H.Model);
  }
  SelectArms(Dt);
  HandArrowDrawn=false;
  TickHands(Dt,Camera,WorldVerticalTan);
  if(!HandArrowDrawn)HandArrow.Hide();
  if(BodyEnabled)TickBody(Dt);
  TickNpc(Dt);
  TickArrows(Dt);
  const double End=FPlatformTime::Seconds();
  if(SharedTrace&&(SharedFrame>.00005||SharedAtStart||Loading))
   Note(FString::Printf(TEXT("RIG loadgt async=%d frame=%llu hash=%08x gt_ms=%.4f rig_ms=%.4f queue=%d"),
    SharedAsync?1:0,(unsigned long long)GFrameCounter,SharedAtStart?SharedAtStart:Loading,
    1000.*SharedFrame,1000.*(End-Begin+(SharedAsync?SharedFrame:0.)),Requests.Num()));
  SharedFrame=0.;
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
   Note(FString::Printf(TEXT("RIG stats an01_packets=%u hands=%d npc=%d skipped=%d skin_ms=%.2f hidden_model_changes=%u auto_hits=%u auto_misses=%u rag_drop_count=%u rag_drop_max_ms=%.3f"),
    StatsPackets,HandsActive?1:0,Shown,NpcSkipped,1000.*StatsSeconds/FMath::Max(StatsFrames,1),
    HiddenModelChanges,AutoStats.Hits,AutoStats.Misses,RagDrops,WorstRagDrop*1000.));
   HiddenModelChanges=RagDrops=0;WorstRagDrop=0.;AutoStats={};
   StatsAt=End;StatsSeconds=0.;StatsFrames=0;StatsPackets=0;
  }
 }
 const TArray<AshenAnim::FRagdoll>& Bodies() const{return DollList;}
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
 // Every such prop comes with PA01, so one that is missing there is hidden or
 // gone in Source as well: its static copy must not be drawn.
 bool DrawsProp(uint32 Model) const{
  const double At=Stream.Table.PropsAt;
  return At>=0.&&Clock-At<=Options.StaleSeconds+.45&&PropModels.Contains(Model);
 }
 // New scene generation: forget samples and bindings. Same value: no-op.
 void Reset(uint32 NewGeneration){
  if(NewGeneration==Generation)return;
  Generation=NewGeneration;
  Stream.Flush();Faces.Flush();LastPacketAt=-1.;
  HideAll();Cuts.Reset();CutSeen.Reset();Severs.Reset();
  NextHandsNote=NextBodyNote=0.;HandLayers.Reset();BodyLayers.Reset();BodyAttached=false;
  HasLastEye=false;EyeSpeed=0.f;SprintStale=false;LastArmShift=FVector::ZeroVector;
  Logged.Reset();LoggedHands=false;HandsWhy=EWhy::NoRecord;
 }
 void Shutdown(){
  HideAll();Dolls.Clear();
  Stream.Close();Faces.Close();
  auto Drop=[](FMesh& Mesh){
   if(!IsEngineExitRequested())if(AActor* A=Mesh.Actor.Get())A->Destroy();
   Mesh=FMesh();
  };
  Drop(Hands.Shield);Drop(Hands.Mesh);Drop(Body.Mesh);Drop(Sword);Drop(HandArrow);
  for(FMesh& Mesh:FlightMesh)Drop(Mesh);
  for(FCharacter& Ch:Npc){Drop(Ch.Mesh);Drop(Ch.Blade);Drop(Ch.Quiver);Drop(Ch.Helmet);Drop(Ch.Shield);Drop(Ch.Arrow);}
  ChapterModels.Reset();for(auto& Read:ChapterManifest)Read.Reset();
  PropFiles.Reset();PropModels.Reset();
  // Only shutdown joins the worker. Map changes never wait for disk I/O.
  if(SharedIndex.IsValid())SharedIndex.Wait();
  if(SharedJob.IsValid())SharedJob.Wait();
  SharedIndex=TFuture<FJsonPtr>();SharedJob=TFuture<FPreparedPtr>();Prepared.Reset();
  SharedMask.Reset();SharedOpaque.Reset();Requests.Reset();Preloads.Reset();
  SharedWanted.Reset();Resident.Reset();FailedShared.Reset();FreeShared.Reset();
  WarmMap=LastUi=MAX_uint32;Loading=LastWeaponUsed=0;NextImage=0;SharedFrame=0.;SharedAsync=false;
  SharedFiles.Reset();Weapons.Reset();Defaults.Reset();Shields.Reset();
  Cuts.Reset();CutSeen.Reset();Severs.Reset();
  Models.Reset();Materials.Reset();Logged.Reset();
  NextHandsNote=NextBodyNote=0.;HandLayers.Reset();BodyLayers.Reset();BodyAttached=false;
  Clock=0.;LastPacketAt=-1.;Generation=0;LoggedHands=false;HandsWhy=EWhy::NoRecord;
  StatsAt=StatsSeconds=0.;StatsFrames=0;StatsPackets=0;
  HiddenModelChanges=RagDrops=0;WorstRagDrop=0.;AutoStats={};
 }
};
#endif
