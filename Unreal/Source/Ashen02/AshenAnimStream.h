#pragma once

// AN01 (Docs/ANIMACJA.md): live animation state Bridge -> UE, UDP 127.0.0.1:28021.
// The AshenAnim part is plain C++ so it can be host-tested with ASHEN_RIG_HOST.
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <vector>
#include "AshenVitals.h"

namespace AshenAnim {

enum : uint32_t { kViewModel=1u, kCycleReliable=2u, kDead=4u, kHidden=8u, kBody=16u };
enum : uint32_t { kLayerReliable=1u, kLayerLoop=2u, kLayerFinished=4u,
                  kLayerAction=8u, kLayerSlot=16u }; // m_iActiveLayer; bits 8..15: index in m_AnimOverlay
// Slot of a layer, -1 in recordings made before the field existed.
inline int LayerSlot(uint32_t Flags){return Flags&kLayerSlot?int((Flags>>8)&255u):-1;}
// What the player is doing, in the reserved word of the view model record:
// m_PlayerCombatMove, m_PlayerCombatMoveParallel, m_iNumMoulinet. Move<0: not sent.
struct FAction {
 int Move=-1,Parallel=-1,Combo=-1;
 FAction()=default;
 explicit FAction(uint32_t W){
  if(!(W&0x80000000u))return;
  Move=int(W&1023u);Parallel=int((W>>10)&1023u);Combo=int((W>>20)&15u);
 }
 bool Kick() const{return (Move>=271&&Move<=277)||(Parallel>=271&&Parallel<=277);}
 // The heavy finishing blow and the cut head, sword.
 bool Finisher() const{return Move==243||Move==244||Move==279||Move==280;}
};

struct FRecord {
 int32_t Id,Serial;
 uint32_t Model;
 int32_t Sequence;
 float Cycle,Rate;
 uint32_t Flags;
 int32_t Parity;
 float Pos[3],Rot[3];
 uint32_t Weapon,Reserved;
};
static_assert(sizeof(FRecord)==64,"AN01 record");
struct FLayer {
 int32_t Id,Serial,Sequence,Order;
 float Cycle,Weight,Rate;
 uint32_t Flags;
};
struct FParameters {int32_t Id,Serial;float Param[24];};
static_assert(sizeof(FLayer)==32&&sizeof(FParameters)==104,"AL01/AP01 records");

constexpr int kMaxRecords=32;
constexpr int kMaxTracks=64;
constexpr int kMaxProps=16; // PA01: animated L01_A props, a datagram of their own
constexpr int kMaxLayers=128;
constexpr int kMaxRagdolls=16,kMaxRagBones=32;
struct FRagBone {int32_t Bone;float Pos[3],Rot[3];};
struct FRagHeader {int32_t Id,Serial;uint32_t Model;int32_t NpcId,NpcSerial;uint32_t Count;};
struct FRagdoll {FRagHeader H;FRagBone Bones[kMaxRagBones];};
static_assert(sizeof(FRagHeader)==24&&sizeof(FRagBone)==28,"RG01 records");
constexpr int kPacketBytes=16+64*kMaxRecords+8+32*kMaxLayers+8+104*kMaxRecords
                            +8+kMaxRagdolls*(24+28*kMaxRagBones);
static_assert(kPacketBytes==24232 && kPacketBytes<=65507);

// FNV-1a 32 of the lower-cased MDL path with '/' separators.
inline uint32_t HashPath(const char* Path){
 if(!Path)return 0;
 uint32_t H=2166136261u;
 for(;*Path;++Path){
  unsigned char C=static_cast<unsigned char>(*Path);
  if(C=='\\')C='/';
  else if(C>='A'&&C<='Z')C=static_cast<unsigned char>(C+32);
  H^=C;H*=16777619u;
 }
 return H;
}

struct FTrack {
 uint64_t Stamp=0;
 bool Used=false;
 FRecord R{};
 std::vector<FLayer> Layers;
 FParameters Params{};
 bool HasParams=false;
 double SeenAt=0.; // caller's running clock, frozen while the game is paused
};

struct FTable {
 AshenVitals::FState Vitals;
 uint64_t NextStamp=0; // multiple datagrams may share one render clock
 FTrack Tracks[kMaxTracks];
 std::vector<FRagdoll> Ragdolls;
 // AR04 and AN01 have the same Source frame number, but arrive through
 // different sockets. Retain the player history independently of NPC slots.
 static constexpr uint32_t BodyHistory=32;
 struct FBodySample {uint32_t Q=0;FTrack Track;};
 FBodySample Bodies[BodyHistory];
 const FTrack* BodyAt(uint32_t Q,bool* Exact=nullptr) const{
  if(Exact)*Exact=false;
  for(uint32_t Back=0;Back<BodyHistory;++Back){
   const auto& B=Bodies[(Q-Back)%BodyHistory];
   if(B.Track.Used&&B.Q==Q-Back){
    if(Exact)*Exact=Back==0;
    return &B.Track;
   }
  }
  return nullptr;
 }
 bool HasPacket=false;
 uint32_t LastQ=0,LastMs=0;
 uint32_t Rejected=0;
 bool HasProps=false;
 uint32_t PropQ=0,PropMs=0;
 double PropsAt=-1.; // last PA01, also an empty one

 void Clear(){
  Vitals.Clear();
  HasProps=false;PropQ=PropMs=0;PropsAt=-1.;
  for(FTrack& T:Tracks)T.Used=false;
  for(auto& B:Bodies)B.Track.Used=false;
  Ragdolls.clear();HasPacket=false;LastQ=LastMs=0;
 }
 static bool Valid(const FRecord& R){
  const float F[8]={R.Cycle,R.Rate,R.Pos[0],R.Pos[1],R.Pos[2],R.Rot[0],R.Rot[1],R.Rot[2]};
  for(float V:F)if(!std::isfinite(V)||std::fabs(V)>1.e6f)return false;
  return R.Id>0&&R.Cycle>=-.01f&&R.Cycle<=1.01f&&std::fabs(R.Rate)<=32.f&&R.Sequence>=0;
 }
 // Returns false for a malformed, duplicate or reordered packet.
 bool Push(const uint8_t* Data,int Size,double Clock){
  if(!Data||Size<16||std::memcmp(Data,"AN01",4)!=0){++Rejected;return false;}
  uint32_t Q,Ms,Count;
  std::memcpy(&Q,Data+4,4);std::memcpy(&Ms,Data+8,4);std::memcpy(&Count,Data+12,4);
  if(Count>uint32_t(kMaxRecords)||Size>kPacketBytes){++Rejected;return false;}
  // Validate optional blocks before changing any tracks or packet clocks.
  int At=16+int(Count)*64;
  auto Block=[&](const char* Tag,uint32_t Max,int Stride,int& Start,uint32_t& Rows){
   if(Size-At<4||std::memcmp(Data+At,Tag,4)!=0)return true;
   if(Size-At<8)return false;
   std::memcpy(&Rows,Data+At+4,4);
   if(Rows>Max)return false;
   Start=At+8;At=Start+int(Rows)*Stride;
   return At<=Size;
  };
  int LayersAt=0,ParamsAt=0;uint32_t NL=0,NP=0;
  if(!Block("AL01",kMaxLayers,sizeof(FLayer),LayersAt,NL)||
     !Block("AP01",kMaxRecords,sizeof(FParameters),ParamsAt,NP)){++Rejected;return false;}
  FRagdoll Incoming[kMaxRagdolls]{};
  uint32_t NR=0;
  if(At!=Size){
   auto Read=[&](void* Dest,int N){
    if(Size-At<N)return false;
    std::memcpy(Dest,Data+At,N);At+=N;return true;
   };
   char Tag[4];
   if(!Read(Tag,4)||std::memcmp(Tag,"RG01",4)||!Read(&NR,4)||!NR||NR>kMaxRagdolls){++Rejected;return false;}
   for(uint32_t I=0;I<NR;++I){
    FRagHeader& H=Incoming[I].H;
    if(!Read(&H,sizeof H)||H.Id<=0||!H.Model||H.NpcId<0||(!H.NpcId&&H.NpcSerial)||
       H.Count==0||H.Count>kMaxRagBones){++Rejected;return false;}
    for(uint32_t J=0;J<I;++J)if(Incoming[J].H.Id==H.Id){++Rejected;return false;}
    bool Seen[256]={};
    for(uint32_t J=0;J<H.Count;++J){
     FRagBone& B=Incoming[I].Bones[J];
     if(!Read(&B,sizeof B)||B.Bone<0||B.Bone>=256||Seen[B.Bone]){++Rejected;return false;}
     Seen[B.Bone]=true;
     for(int K=0;K<3;++K)if(!(std::fabs(B.Pos[K])<=1.e6f&&std::fabs(B.Rot[K])<=1.e6f)){
      ++Rejected;return false;
     }
    }
   }
   if(At!=Size){++Rejected;return false;}
  }
  // A restarted sender has a lower q but a later tick count.
  if(HasPacket&&(int32_t(Ms-LastMs)<0||(Ms==LastMs&&int32_t(Q-LastQ)<=0)))return false;
  // q went back: Source restarted, so the old entities no longer exist.
  if(HasPacket&&int32_t(Q-LastQ)<0)Clear();
  HasPacket=true;LastQ=Q;LastMs=Ms;
  Ragdolls.assign(Incoming,Incoming+NR);
  for(uint32_t I=0;I<Count;I++){
   FRecord R;std::memcpy(&R,Data+16+I*64,64);
   if((R.Flags&kBody)&&(R.Id!=1||(R.Flags&kViewModel))){++Rejected;continue;}
   if(!Valid(R)){++Rejected;continue;}
   // Same entity index with a new serial replaces the old one; otherwise
   // reuse its track, then a free one, then the oldest.
   FTrack* Slot=nullptr;
   if(R.Flags&kBody){
    auto& B=Bodies[Q%BodyHistory];B.Q=Q;Slot=&B.Track;
   }else for(FTrack& T:Tracks)if(T.Used&&T.R.Id==R.Id){Slot=&T;break;}
   if(!Slot){
    for(FTrack& T:Tracks){
     if(!T.Used){Slot=&T;break;}
     if(!Slot||T.Stamp<Slot->Stamp)Slot=&T;
    }
   }
   Slot->Stamp=++NextStamp;Slot->Used=true;Slot->R=R;Slot->SeenAt=Clock;
   Slot->Layers.clear();Slot->HasParams=false;
   for(uint32_t J=0;J<NL;++J){
    FLayer L;std::memcpy(&L,Data+LayersAt+J*sizeof(L),sizeof(L));
    if(L.Id!=R.Id||L.Serial!=R.Serial)continue;
    if(L.Sequence<0||L.Order<0||!(L.Cycle>=0&&L.Cycle<=1&&L.Weight>=0&&L.Weight<=1&&
       std::fabs(L.Rate)<=32.f)){++Rejected;continue;}
    auto It=Slot->Layers.end();
    while(It!=Slot->Layers.begin()&&(It-1)->Order>L.Order)--It;
    Slot->Layers.insert(It,L);
   }
   for(uint32_t J=0;J<NP;++J){
    FParameters P;std::memcpy(&P,Data+ParamsAt+J*sizeof(P),sizeof(P));
    if(P.Id!=R.Id||P.Serial!=R.Serial)continue;
    bool Ok=true;
    for(float V:P.Param)if(!(V>=0&&V<=1)){Ok=false;break;}
    if(Ok){Slot->Params=P;Slot->HasParams=true;}else ++Rejected;
    break;
   }
  }
  return true;
 }
 // PA01: header and records as in AN01, without layers and poses.
 bool PushProps(const uint8_t* Data,int Size,double Clock){
  uint32_t Q,Ms,Count;
  if(!Data||Size<16||std::memcmp(Data,"PA01",4)!=0){++Rejected;return false;}
  std::memcpy(&Q,Data+4,4);std::memcpy(&Ms,Data+8,4);std::memcpy(&Count,Data+12,4);
  if(Count>uint32_t(kMaxProps)||Size!=16+int(Count)*64){++Rejected;return false;}
  if(HasProps&&(int32_t(Ms-PropMs)<0||(Ms==PropMs&&int32_t(Q-PropQ)<=0)))return false;
  HasProps=true;PropQ=Q;PropMs=Ms;PropsAt=Clock;
  for(uint32_t I=0;I<Count;I++){
   FRecord R;std::memcpy(&R,Data+16+I*64,64);
   if((R.Flags&(kBody|kViewModel|kDead))||!Valid(R)){++Rejected;continue;}
   FTrack* Slot=nullptr;
   for(FTrack& T:Tracks)if(T.Used&&T.R.Id==R.Id){Slot=&T;break;}
   if(!Slot)for(FTrack& T:Tracks){
    if(!T.Used){Slot=&T;break;}
    if(!Slot||T.Stamp<Slot->Stamp)Slot=&T;
   }
   Slot->Stamp=++NextStamp;Slot->Used=true;Slot->R=R;Slot->SeenAt=Clock;Slot->Layers.clear();Slot->HasParams=false;
  }
  return true;
 }
 const FTrack* Find(int32_t Id,int32_t Serial) const{
  for(const FTrack& T:Tracks)if(T.Used&&T.R.Id==Id&&T.R.Serial==Serial)return &T;
  return nullptr;
 }
};

} // namespace AshenAnim

#ifndef ASHEN_RIG_HOST
#include "CoreMinimal.h"
#include "Common/UdpSocketBuilder.h"
#include "Sockets.h"
#include "SocketSubsystem.h"
#include "AshenArrows.h"

// Non-blocking localhost receiver. Game thread only.
class FAshenAnimStream {
 FSocket* Socket=nullptr;
public:
 AshenAnim::FTable Table;
 AshenArrows::FTable Arrows; // AF01

 FAshenAnimStream()=default;
 FAshenAnimStream(const FAshenAnimStream&)=delete;
 FAshenAnimStream& operator=(const FAshenAnimStream&)=delete;
 ~FAshenAnimStream(){Close();}

 bool Open(int32 Port=28021){
  Close();
  Socket=FUdpSocketBuilder(TEXT("Local-AN01")).AsNonBlocking()
   .BoundToEndpoint(FIPv4Endpoint(FIPv4Address::InternalLoopback,Port))
   .WithReceiveBufferSize(262144).Build();
  return Socket!=nullptr;
 }
 bool IsOpen() const{return Socket!=nullptr;}
 // Seconds every datagram is held back. A scene is filmed with the view of the
 // Source client, which shows the world cl_interp behind the server.
 double Delay=0.;
 void Close(){
  Queue.Reset();Since.Reset();Table.Clear();Arrows.Clear();
  if(!Socket)return;
  Socket->Close();
  if(ISocketSubsystem* S=ISocketSubsystem::Get(PLATFORM_SOCKETSUBSYSTEM))S->DestroySocket(Socket);
  Socket=nullptr;
 }
 // Two-step Poll for playback in game time (AshenSlow.h): Receive reports the
 // number of each datagram, Release hands over those up to Due, or all.
 TArray<TArray<uint8>> Queue;
 TArray<double> Since; // caller's clock when Release first saw Queue[I]
 template<class F> void Receive(F&& Arrived){
  if(!Socket)return;
  uint8 Raw[AshenAnim::kPacketBytes+1];
  int32 Size=0;
  for(int32 I=0;I<256&&Socket->Recv(Raw,sizeof(Raw),Size)&&Size>0;I++){
   const bool Props=(Size>=16&&FMemory::Memcmp(Raw,"PA01",4)==0)||AshenArrows::FTable::Is(Raw,Size)||AshenVitals::FState::Is(Raw,Size);
   if(!Props&&(Size<16||FMemory::Memcmp(Raw,"AN01",4)!=0)){++Table.Rejected;continue;}
   if(Queue.Num()>=256){Queue.RemoveAt(0);if(Since.Num())Since.RemoveAt(0);}
   Queue.Emplace(Raw,Size);
   if(!Props)Arrived(QueuedQ(Queue.Last()));
  }
 }
 static uint32 QueuedQ(const TArray<uint8>& Raw){uint32 Q;FMemory::Memcpy(&Q,Raw.GetData()+4,4);return Q;}
 int32 Release(bool All,uint32 Due,double Clock){
  Table.Vitals.BeginFrame();
  int32 Accepted=0,Done=0;
  while(Since.Num()<Queue.Num())Since.Add(Clock);
  for(;Done<Queue.Num()&&(All||int32(QueuedQ(Queue[Done])-Due)<=0)&&Since[Done]+Delay<=Clock;++Done)
   if(Take(Queue[Done].GetData(),Queue[Done].Num(),Clock))Accepted++;
  if(Done){Queue.RemoveAt(0,Done,EAllowShrinking::No);Since.RemoveAt(0,Done,EAllowShrinking::No);}
  return Accepted;
 }
 // True for an accepted AN01; PA01 does not count as a sign of life of the NPCs.
 bool Take(const uint8* Raw,int32 Size,double Clock){
  if(AshenVitals::FState::Is(Raw,Size)){
   if(!Table.HasPacket||!Table.Vitals.Push(Raw,Size,Table.LastQ,Table.LastMs))++Table.Rejected;
   return false;
  }
  if(AshenArrows::FTable::Is(Raw,Size)){Arrows.Push(Raw,Size,Clock);return false;}
  if(Size<16||FMemory::Memcmp(Raw,"PA01",4)!=0)return Table.Push(Raw,Size,Clock);
  Table.PushProps(Raw,Size,Clock);return false;
 }
 // Drains everything queued. Returns the number of accepted packets.
 int32 Poll(double Clock){
  if(Delay>0.||Queue.Num()){Receive([](uint32){});return Release(true,0,Clock);}
  Table.Vitals.BeginFrame();
  if(!Socket)return 0;
  uint8 Raw[AshenAnim::kPacketBytes+1];
  int32 Accepted=0,Size=0;
  for(int32 I=0;I<256&&Socket->Recv(Raw,sizeof(Raw),Size)&&Size>0;I++)
   if(Take(Raw,Size,Clock))Accepted++;
  return Accepted;
 }
 // The next place of a character that still waits in the queue, and when it
 // will be released: what the held back picture is walking towards.
 bool Next(int32 Id,int32 Serial,const AshenAnim::FRecord& Now,AshenAnim::FRecord& Out,double& At) const{
  for(int32 I=0;I<Since.Num()&&I<Queue.Num();++I){
   const TArray<uint8>& D=Queue[I];
   if(D.Num()<16||FMemory::Memcmp(D.GetData(),"AN01",4)!=0)continue;
   uint32 Count;FMemory::Memcpy(&Count,D.GetData()+12,4);
   if(Count>uint32(AshenAnim::kMaxRecords)||D.Num()<16+int32(Count)*64)continue;
   for(uint32 K=0;K<Count;++K){
    FMemory::Memcpy(&Out,D.GetData()+16+K*64,64);
    if(Out.Id!=Id||Out.Serial!=Serial)continue;
    if(!AshenAnim::FTable::Valid(Out)||
       (!FMemory::Memcmp(Out.Pos,Now.Pos,sizeof(Out.Pos))&&!FMemory::Memcmp(Out.Rot,Now.Rot,sizeof(Out.Rot))))break;
    At=Since[I]+Delay;
    return true;
   }
  }
  return false;
 }
 // Drops queued datagrams and every buffered sample (scene change).
 void Flush(){
  if(Socket){
   uint8 Raw[AshenAnim::kPacketBytes+1];int32 Size=0;
   for(int32 I=0;I<1024&&Socket->Recv(Raw,sizeof(Raw),Size)&&Size>0;I++){}
  }
  Queue.Reset();Since.Reset();
  Table.Clear();Arrows.Clear();
 }
};
#endif
