#pragma once
// Plays SD01 events from the game's own WAV files: gain, panning, loops and
// channel rules of the Source client (Docs/Oryginal/dzwiek-silnik.md), plus the
// map's soundscapes. Plain C++, so Tools/dev/sound_mix_cpu.cpp can run it offline.
//
// Three threads: Push() from the UDP receiver, Work() on the loader (files,
// soundscapes, log) and Render() on the audio device. Render never waits, reads
// files or frees sound data, so a stalled game or Source cannot cut a sound.
#include "../../../Bridge/sound_wire.h"
#include <algorithm>
#include <atomic>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <functional>
#include <memory>
#include <mutex>
#include <random>
#include <string>
#include <unordered_map>
#include <unordered_set>
#include <vector>

namespace AshenMix {
using AshenSound::Packet;
using AshenSound::Point;

struct Clip {
 std::vector<int16_t> Pcm; // interleaved
 int Rate=0,Channels=0;
 int64_t Frames=0,LoopAt=-1;
};
using ClipRef=std::shared_ptr<const Clip>;

// PCM 8/16 bit and MS ADPCM, mono or stereo: everything the game has.
inline bool Decode(const uint8_t* D,size_t N,Clip& C){
 auto U16=[D](size_t A){return uint32_t(D[A])|uint32_t(D[A+1])<<8;};
 auto U32=[D](size_t A){return uint32_t(D[A])|uint32_t(D[A+1])<<8|uint32_t(D[A+2])<<16|uint32_t(D[A+3])<<24;};
 if(N<44||std::memcmp(D,"RIFF",4)||std::memcmp(D+8,"WAVE",4))return false;
 uint32_t Format=0,Bits=0,Block=0,PerBlock=0,Coefs=0;size_t CoefAt=0,Data=0,Size=0;
 for(size_t A=12;A+8<=N;){
  const size_t B=A+8,Len=std::min<size_t>(U32(A+4),N-B);
  if(!std::memcmp(D+A,"fmt ",4)&&Len>=16){
   Format=U16(B);C.Channels=int(U16(B+2));C.Rate=int(U32(B+4));Block=U16(B+12);Bits=U16(B+14);
   if(Format==2&&Len>=22){PerBlock=U16(B+18);Coefs=U16(B+20);CoefAt=B+22;if(CoefAt+Coefs*4>B+Len)return false;}
  }else if(!std::memcmp(D+A,"data",4)&&!Data){Data=B;Size=Len;}
  else if(!std::memcmp(D+A,"cue ",4)&&Len>=28&&U32(B))C.LoopAt=U32(B+24);
  else if(!std::memcmp(D+A,"smpl",4)&&Len>=48&&U32(B+28))C.LoopAt=U32(B+44);
  A=B+Len+(Len&1);
 }
 const size_t Ch=size_t(C.Channels);
 if(!Data||!Size||Ch<1||Ch>2||C.Rate<4000||C.Rate>192000)return false;
 if(Format==1&&Bits==16){
  C.Frames=int64_t(Size/(2*Ch));C.Pcm.resize(size_t(C.Frames)*Ch);
  std::memcpy(C.Pcm.data(),D+Data,C.Pcm.size()*2);
 }else if(Format==1&&Bits==8){
  C.Frames=int64_t(Size/Ch);C.Pcm.resize(size_t(C.Frames)*Ch);
  for(size_t I=0;I<C.Pcm.size();++I)C.Pcm[I]=int16_t((int(D[Data+I])-128)*256);
 }else if(Format==2&&Block>7*Ch&&Coefs&&PerBlock>=2){
  static const int Adapt[16]={230,230,230,230,307,409,512,614,768,614,512,409,307,230,230,230};
  C.Pcm.reserve((Size/Block+1)*PerBlock*Ch);
  for(size_t A=Data;A+7*Ch<Data+Size;A+=Block){
   const size_t End=std::min(A+Block,Data+Size);
   int K1[2]={},K2[2]={},Delta[2]={},S1[2]={},S2[2]={};
   auto S16=[&U16](size_t At){return int(int16_t(U16(At)));};
   for(size_t I=0;I<Ch;++I){
    const size_t P=std::min<size_t>(D[A+I],Coefs-1);
    K1[I]=S16(CoefAt+P*4);K2[I]=S16(CoefAt+P*4+2);
    Delta[I]=S16(A+Ch+2*I);S1[I]=S16(A+3*Ch+2*I);S2[I]=S16(A+5*Ch+2*I);
   }
   for(size_t I=0;I<Ch;++I)C.Pcm.push_back(int16_t(S2[I]));
   for(size_t I=0;I<Ch;++I)C.Pcm.push_back(int16_t(S1[I]));
   size_t Left=size_t(PerBlock-2)*Ch,I=0;
   for(size_t At=A+7*Ch;At<End&&Left;++At)for(int Half=0;Half<2&&Left;++Half,--Left){
    const int Nib=Half?D[At]&15:D[At]>>4,Signed=Nib>7?Nib-16:Nib;
    const int Out=std::clamp((S1[I]*K1[I]+S2[I]*K2[I])/256+Signed*Delta[I],-32768,32767);
    S2[I]=S1[I];S1[I]=Out;Delta[I]=std::clamp(Adapt[Nib]*Delta[I]/256,16,1<<24);
    C.Pcm.push_back(int16_t(Out));I=(I+1)%Ch;
   }
  }
  C.Frames=int64_t(C.Pcm.size()/Ch);
 }else return false;
 if(C.LoopAt>=C.Frames)C.LoopAt=0;
 return C.Frames>0;
}

// "*#Arkane\x.WAV" -> "arkane/x.wav"
inline std::string Clean(const char* P){
 while(AshenSound::Prefix(*P))++P;
 std::string S;
 for(;*P;++P){
  const char C=*P=='\\'?'/':*P>='A'&&*P<='Z'?char(*P+32):*P;
  if(C!='/'||(!S.empty()&&S.back()!='/'))S+=C;
 }
 while(!S.empty()&&S.back()==' ')S.pop_back();
 return S.rfind("sound/",0)?S:S.substr(6);
}

inline bool ReadAll(const std::string& Path,uint64_t At,int64_t Size,std::vector<uint8_t>& Out){
 FILE* F=std::fopen(Path.c_str(),"rb");
 if(!F)return false;
 bool Ok=true;
 if(Size<0){Ok=!std::fseek(F,0,SEEK_END);Size=Ok?int64_t(std::ftell(F)):0;At=0;}
 Ok=Ok&&Size>0&&Size<512ll*1024*1024&&!std::fseek(F,long(At),SEEK_SET);
 if(Ok){Out.resize(size_t(Size));Ok=std::fread(Out.data(),1,Out.size(),F)==Out.size();}
 std::fclose(F);
 return Ok;
}

inline std::vector<std::string> Split(const std::string& Line){
 std::vector<std::string> Out(1);
 for(char C:Line){if(C=='\t')Out.emplace_back();else if(C!='\r')Out.back()+=C;}
 return Out;
}
template<class Fn> bool Lines(const std::string& Path,Fn&& Each){
 std::vector<uint8_t> B;
 if(!ReadAll(Path,0,-1,B))return false;
 std::string Line;
 for(uint8_t C:B){if(C=='\n'){Each(Split(Line));Line.clear();}else Line+=char(C);}
 if(!Line.empty())Each(Split(Line));
 return true;
}

// Files listed by Tools/sound_export.py. Decoded sounds stay in memory up to a limit.
class Library {
 struct Ref {std::string File;uint64_t At=0;int64_t Size=0;};
 struct Slot {ClipRef Data;uint64_t Used=0;};
 std::unordered_map<std::string,Ref> Index;
 std::unordered_map<std::string,Slot> Cache;
 std::string Game;
 uint64_t Use=0;
 size_t Bytes=0;
public:
 size_t Limit=256u<<20;
 bool Open(const std::string& Folder,const std::string& InGame){
  Game=InGame;
  Lines(Folder+"/index.txt",[this](const std::vector<std::string>& W){
   if(W.size()==4)Index[W[0]]={W[1],std::strtoull(W[2].c_str(),nullptr,10),std::strtoll(W[3].c_str(),nullptr,10)};
  });
  return !Index.empty();
 }
 size_t Count() const{return Index.size();}
 size_t Held() const{return Bytes;}
 ClipRef Get(const std::string& Name){
  if(auto It=Cache.find(Name);It!=Cache.end()){It->second.Used=++Use;return It->second.Data;}
  const auto R=Index.find(Name);
  std::vector<uint8_t> Raw;
  auto New=std::make_shared<Clip>();
  if(R==Index.end()||!ReadAll(Game+"/"+R->second.File,R->second.At,R->second.Size,Raw)||!Decode(Raw.data(),Raw.size(),*New))return nullptr;
  Bytes+=New->Pcm.size()*2;Cache[Name]={New,++Use};
  while(Bytes>Limit){
   auto Old=Cache.end();
   for(auto It=Cache.begin();It!=Cache.end();++It)
    if(It->second.Data.use_count()==1&&(Old==Cache.end()||It->second.Used<Old->second.Used))Old=It;
   if(Old==Cache.end())break;
   Bytes-=Old->second.Data->Pcm.size()*2;Cache.erase(Old);
  }
  return New;
 }
};

inline Point Sub(Point A,Point B){return {A.X-B.X,A.Y-B.Y,A.Z-B.Z};}
inline float Dot(Point A,Point B){return A.X*B.X+A.Y*B.Y+A.Z*B.Z;}
inline float Len(Point A){return std::sqrt(Dot(A,A));}

// SND_GetGain and the soundlevel compatibility mode, at the default cvars.
inline float LevelGain(float D,int L,bool Legacy){
 if(L<=0)return 1.f;
 if(Legacy)return std::clamp(1.f-.001f*D*(L>50?20.f/float(L-50):4.f),0.f,1.f);
 const float K=std::pow(10.f,float(60-L)/20.f)/36.f;
 const float R=D*K*std::pow(10.f,std::min(D*4.f/(1200.f*20.f),30.f));
 float G=1.f/std::max(.1f,R);
 if(G>.5f)G=1.f-.5f*std::pow(.5f/G,2.5f-.034f*float(std::max(0,L-90)));
 if(G<.01f){G=.01f*(2.f-R*.01f);if(G<=0.f)G=.001f;}
 return G;
}
// DirectSound stereo weights. Dir: source minus listener. Spread: 0 point, 1 everywhere.
inline void Ears(Point Dir,Point Right,float Spread,float& L,float& R){
 constexpr float Deg=57.29578f;
 const float Flat=std::hypot(Dir.X,Dir.Y);
 if(Flat+std::fabs(Dir.Z)<.01f)Spread=1.f;
 const float Up=std::atan2(std::fabs(Dir.Z),Flat)*Deg;
 if(Up>45.f)Spread=std::clamp(Spread+(Up-45.f)/45.f,0.f,1.f);
 float A=Deg*std::fabs(std::atan2(Dir.Y*Right.X-Dir.X*Right.Y,Dir.X*Right.X+Dir.Y*Right.Y));
 A=std::clamp(A,0.f,180.f);
 R=1.f-std::pow(A/180.f,1.5f);L=1.f-std::pow((180.f-A)/180.f,1.5f);
 R+=(.9f-R)*Spread;L+=(.9f-L)*Spread;
}

struct Node {Point N;float D;int Kid[2];int Pad;};
struct Emitter {Point At;float Radius;unsigned Off,Mask;Point Place[3];char Scape[60];};
static_assert(sizeof(Node)==28&&sizeof(Emitter)==120);
struct MapData {
 std::string Name;
 std::vector<Emitter> Spots;
 std::vector<Node> Tree;
 bool Load(const std::string& Path){
  std::vector<uint8_t> B;
  if(!ReadAll(Path,0,-1,B)||B.size()<12||std::memcmp(B.data(),"SCP1",4))return false;
  unsigned N[2];std::memcpy(N,B.data()+4,8);
  if(N[0]>4096||N[1]>1000000||B.size()!=12+N[0]*sizeof(Emitter)+N[1]*sizeof(Node))return false;
  Spots.resize(N[0]);Tree.resize(N[1]);
  if(N[0])std::memcpy(Spots.data(),B.data()+12,N[0]*sizeof(Emitter));
  if(N[1])std::memcpy(Tree.data(),B.data()+12+N[0]*sizeof(Emitter),N[1]*sizeof(Node));
  // Children follow their parent, so a damaged file cannot make Clear() loop.
  for(size_t I=0;I<Tree.size();++I)for(int K:Tree[I].Kid)if(K>=int(Tree.size())||K<-2||(K>=0&&size_t(K)<=I))return false;
  for(Emitter& E:Spots)E.Scape[sizeof E.Scape-1]=0;
  return true;
 }
 // No solid world brush between two points.
 bool Clear(Point A,Point B,int At=0) const{
  while(At>=0){
   if(Tree.empty())return true;
   const Node& T=Tree[size_t(At)];
   const float Da=Dot(T.N,A)-T.D,Db=Dot(T.N,B)-T.D;
   if(Da>=0.f&&Db>=0.f){At=T.Kid[0];continue;}
   if(Da<0.f&&Db<0.f){At=T.Kid[1];continue;}
   const float F=Da/(Da-Db);
   const Point M{A.X+(B.X-A.X)*F,A.Y+(B.Y-A.Y)*F,A.Z+(B.Z-A.Z)*F};
   const int Side=Da<0.f;
   if(!Clear(A,M,T.Kid[Side]))return false;
   A=M;At=T.Kid[1-Side];
   // M lies on the plane; continue in the far half with both ends in it.
   if(At<0)break;
  }
  return At!=-2;
 }
};

struct Counters {
 std::atomic<unsigned> Started{0},Ended{0},Stopped{0},Late{0},Missing{0},Resumed{0},Full{0},Most{0},Clipped{0},Blocks{0},Scapes{0},Random{0},Unconfirmed{0};
};

class Mixer {
 using Key=uint64_t;
 static constexpr Key Own=Key(1)<<63;
 static constexpr size_t MaxVoices=160; // 128 engine channels and our soundscapes
 static constexpr double LateLimit=.25,LongSound=2.,Keep=.06,Quiet=10.;
 enum class EDo : uint8_t {Start,Change,Stop,Data,Listen,Fade,Claim};
 struct Cmd {EDo Do=EDo::Start;Key Id=0;Packet P{};double At=0.;ClipRef Data;float To=-1.f,Over=0.f;bool Scape=false;};
 struct Voice {
  Key Id=0;Packet P{};ClipRef Data;
  double At=0.;       // when Source started it, in our clock
  double Pos=0.;
  float L=0.f,R=0.f;
  float Level=1.f,LevelTo=1.f,LevelStep=0.f; // soundscape fades
  float Wall=1.f;
  bool Player=false,Legacy=false,Everywhere=false,Running=false,Fresh=true,Ending=false,Release=false,InPause=false,Blocked=false,Looped=false,Scape=false;
 };
 // Shared with the other threads under Lock.
 std::mutex Lock;
 std::vector<Cmd> Inbox;
 std::vector<std::pair<Key,std::string>> Wanted;
 std::vector<std::string> Heard; // soundscape loops started by Source
 std::shared_ptr<const MapData> NextMap;
 std::string WantedMap;
 std::vector<int16_t> Recorded;
 Point Ear{};bool HaveEar=false;
 double LastPacket=-1e9;
 // Receiver only.
 unsigned Run=0;double Base[2]={1e18,1e18},BaseAt=-1e9;
 // Render only.
 std::vector<Cmd> Batch;
 std::vector<Voice> Voices;
 std::vector<ClipRef> Used;   // handed back to the loader to free
 std::vector<ClipRef> Garbage;
 std::shared_ptr<const MapData> World;
 std::vector<float> Mix;
 std::vector<int16_t> Tape;
 Packet Ears_{};bool Listening=false;
 unsigned RenderRun=0;float Master=0.f;
 // Loader only.
 struct Loop {float V0,V1,P0,P1;std::string Wave;};
 struct Random {float T0,T1,V0,V1,P0,P1;int Level,Place;std::vector<std::string> Waves;};
 struct Nested {float V0,V1;std::string Name;};
 struct Scape {std::vector<Loop> Loops;std::vector<Random> Randoms;std::vector<Nested> Subs;};
 struct Playing {std::string Wave;Key Id;};
 struct Due {const Random* R;float Volume;double Next;Point At;bool Placed;};
 std::unordered_map<std::string,Scape> Defs;
 std::unordered_set<std::string> ScapeWaves; // written before the threads start
 std::shared_ptr<const MapData> Here;
 std::vector<uint8_t> Off;
 std::vector<Playing> Loops;
 std::vector<Due> Dues;
 std::string Active,Before;
 int Spot=-1;
 std::vector<std::pair<double,std::string>> Recent; // heard in the last seconds
 std::vector<std::string> Evidence;double EvidenceAt=0.,Unproven=0.,LastWork=0.,NextLook=0.;
 std::unordered_map<std::string,unsigned> Lost;
 Key NextOwn=Own;
 std::mt19937 Dice{std::random_device{}()};
 std::string Folder;
 FILE* Wav=nullptr;unsigned WavBytes=0;int WavRate=0;
 std::atomic<int> OutRate{0};
 std::atomic<bool> MapReady{false};
public:
 Library Files;
 Counters Count;
 std::atomic<float> Gain{1.f};
 std::atomic<bool> Paused{false};
 bool UseScapes=true,UseWalls=true;
 std::function<void(const std::string&)> Log=[](const std::string&){};

 ~Mixer(){CloseTape();}
 // Before any thread runs. InGame: folder with vpks and mm. InFolder: Private/Sound.
 bool Open(const std::string& InFolder,const std::string& InGame,const std::string& Record=""){
  Folder=InFolder;
  Voices.reserve(MaxVoices);Inbox.reserve(1024);Batch.reserve(1024);Used.reserve(1024);Garbage.reserve(1024);
  if(!Files.Open(InFolder,InGame))return false;
  Scape* S=nullptr;
  auto F=[](const std::string& T){return std::strtof(T.c_str(),nullptr);};
  Lines(InFolder+"/scapes.txt",[&](const std::vector<std::string>& W){
   if(W[0]=="S"&&W.size()==2)S=&Defs[W[1]];
   else if(!S)return;
   else if(W[0]=="L"&&W.size()==6){S->Loops.push_back({F(W[1]),F(W[2]),F(W[3]),F(W[4]),W[5]});ScapeWaves.insert(Clean(W[5].c_str()));}
   else if(W[0]=="U"&&W.size()==4)S->Subs.push_back({F(W[1]),F(W[2]),W[3]});
   else if(W[0]=="R"&&W.size()>=10){
    S->Randoms.push_back({F(W[1]),F(W[2]),F(W[3]),F(W[4]),F(W[5]),F(W[6]),std::atoi(W[7].c_str()),std::atoi(W[8].c_str()),{W.begin()+9,W.end()}});
    for(size_t I=9;I<W.size();++I)ScapeWaves.insert(Clean(W[I].c_str()));
   }
  });
  if(!Record.empty())Wav=std::fopen(Record.c_str(),"wb");
  return true;
 }
 size_t ScapeCount() const{return Defs.size();}

 // Receiver thread. Now: seconds of one steady clock used by all three calls.
 void Push(const Packet& P,double Now){
  // Smallest transit of the last 10-20 s is the clock offset between the processes.
  const double Transit=Now-double(P.Ms)*.001;
  if(P.Run!=Run||Now-BaseAt>=10.){Base[1]=P.Run!=Run?1e18:Base[0];Base[0]=1e18;BaseAt=Now;Run=P.Run;}
  Base[0]=std::min(Base[0],Transit);
  const double Age=std::max(0.,Transit-std::min(Base[0],Base[1]));
  const Key Id=Key(P.Run&0x7fffffffu)<<32|P.Guid;
  std::lock_guard<std::mutex> Hold(Lock);
  LastPacket=Now;
  if(P.Kind==AshenSound::Listener){Ear=P.Pos;HaveEar=true;}
  Cmd C;C.Id=Id;C.P=P;C.At=Now-Age;
  switch(P.Kind){
  case AshenSound::Listener:C.Do=EDo::Listen;break;
  case AshenSound::Change:C.Do=EDo::Change;break;
  case AshenSound::Stop:C.Do=EDo::Stop;break;
  default:{
   std::string Name=Clean(P.Path);
   // Our own soundscape plays these; Source only tells which one is active.
   C.Scape=UseScapes&&!(P.Attributes&AshenSound::Server)&&ScapeWaves.count(Name);
   if(C.Scape){Heard.push_back(Name);if(MapReady)return;}
   Wanted.emplace_back(Id,std::move(Name));
  }}
  // Nobody renders (no device yet): keep the newest state, not a growing queue.
  if(Inbox.size()>=20000)Inbox.erase(Inbox.begin(),Inbox.begin()+10000);
  Inbox.push_back(std::move(C));
 }
 // Game thread, every frame.
 void SetMap(const std::string& Name){
  std::lock_guard<std::mutex> Hold(Lock);
  if(WantedMap!=Name)WantedMap=Name;
 }

 // Loader thread, every 10-20 ms.
 void Work(double Now){
  std::vector<std::pair<Key,std::string>> Jobs;
  std::vector<std::string> Loud;
  std::vector<int16_t> Save;
  std::string Map;Point At{};bool Have;double Last;
  {
   std::lock_guard<std::mutex> Hold(Lock);
   Jobs.swap(Wanted);Loud.swap(Heard);Garbage.clear();Save.swap(Recorded);
   Map=WantedMap;At=Ear;Have=HaveEar;Last=LastPacket;
  }
  for(auto& J:Jobs)Load(J.first,J.second);
  if(Wav&&!Save.empty())WriteTape(Save);
  if(!UseScapes)return;
  const double Step=LastWork?Now-LastWork:0.;LastWork=Now;
  // Source can start the new map's loops before the game tells us the map.
  Recent.erase(std::remove_if(Recent.begin(),Recent.end(),[Now](const auto& R){return Now-R.first>10.;}),Recent.end());
  for(const std::string& W:Loud)Recent.emplace_back(Now,W);
  if(Map!=(Here?Here->Name:std::string())){
   Enter(Map);
   Loud.clear();for(auto& R:Recent)Loud.push_back(R.second);
  }
  if(!Here)return;
  if(Paused){for(Due& D:Dues)D.Next+=Step;return;}
  if(!Loud.empty()){
   if(Evidence.empty())EvidenceAt=Now;
   Evidence.insert(Evidence.end(),Loud.begin(),Loud.end());
  }
  if(Have&&Now>=NextLook){NextLook=Now+.1;Look(At,Now);}
  if(!Evidence.empty()&&Now-EvidenceAt>=.15){Judge(At,Now);Evidence.clear();}
  // Source runs, but does not start what we chose: that entity is switched off.
  if(Unproven>0.&&Now-Last<.3&&(Unproven-=Step)<=0.){
   Unproven=0.;++Count.Unconfirmed;
   if(Spot>=0)Off[size_t(Spot)]=1;
   Log("soundscape "+Active+" not confirmed by Source, back to "+(Before.empty()?"none":Before));
   Play(Before,-1,Now);
  }
  for(Due& D:Dues)if(Now>=D.Next){
   D.Next=Now+Pick(D.R->T0,D.R->T1);++Count.Random;
   const auto& W=D.R->Waves;
   Emit(W[Dice()%W.size()],D.Volume*Pick(D.R->V0,D.R->V1),Pick(D.R->P0,D.R->P1),D.Placed?D.R->Level:0,D.At,false,Now);
  }
 }
 std::string Report() const{
  char B[400];
  std::snprintf(B,sizeof B,"started=%u ended=%u stopped=%u late=%u resumed=%u missing=%u full=%u most=%u clipped=%u blocks=%u scapes=%u random=%u unconfirmed=%u cache_mb=%u",
   Count.Started.load(),Count.Ended.load(),Count.Stopped.load(),Count.Late.load(),Count.Resumed.load(),Count.Missing.load(),Count.Full.load(),Count.Most.load(),
   Count.Clipped.load(),Count.Blocks.load(),Count.Scapes.load(),Count.Random.load(),Count.Unconfirmed.load(),unsigned(Files.Held()>>20));
  return B;
 }

 // Audio thread. Adds to Out, interleaved.
 void Render(float* Out,int Frames,int Channels,int Rate,double Now){
  if(Frames<=0||Channels<=0||Rate<=0)return;
  ++Count.Blocks;OutRate=Rate;
  double Last=Now;
  if(Lock.try_lock()){
   Batch.swap(Inbox);World=NextMap;Last=LastPacket;
   for(ClipRef& C:Used)Garbage.push_back(std::move(C));
   Used.clear();
   if(Wav&&Recorded.size()<size_t(Rate)*20){Recorded.insert(Recorded.end(),Tape.begin(),Tape.end());Tape.clear();}
   Lock.unlock();
  }
  for(Cmd& C:Batch)Apply(C,Now);
  Batch.clear();
  const bool Hold=Paused;
  // Source gone for long (loading, crash): silence instead of a stuck battle.
  const float Want=!Hold&&Now-Last>Quiet?0.f:Gain.load();
  Mix.assign(size_t(Frames)*2,0.f);
  for(size_t I=0;I<Voices.size();){
   if(Advance(Voices[I],Frames,Rate,Now,Hold)){++I;continue;}
   Used.push_back(std::move(Voices[I].Data));
   if(I+1<Voices.size())Voices[I]=std::move(Voices.back());
   Voices.pop_back();
  }
  Count.Most=std::max(Count.Most.load(),unsigned(Voices.size()));
  const float Slope=1.f/(.05f*float(Rate));
  for(int F=0;F<Frames;++F){
   Master+=std::clamp(Want-Master,-Slope,Slope);
   float S[2];
   for(size_t E=0;E<2;++E){
    S[E]=Mix[size_t(F)*2+E]*Master;
    if(std::fabs(S[E])>1.f){++Count.Clipped;S[E]=S[E]>0.f?1.f:-1.f;}
   }
   if(Channels==1)Out[F]+=.5f*(S[0]+S[1]);
   else{Out[F*Channels]+=S[0];Out[F*Channels+1]+=S[1];}
   if(Wav)for(float V:S)Tape.push_back(int16_t(std::lrint(V*32767.f)));
  }
 }
private:
 float Pick(float A,float B){return A+(B-A)*std::uniform_real_distribution<float>(0.f,1.f)(Dice);}
 void Post(Cmd&& C){std::lock_guard<std::mutex> Hold(Lock);Inbox.push_back(std::move(C));}
 void Load(Key Id,const std::string& Name){
  Cmd C;C.Do=EDo::Data;C.Id=Id;C.Data=Files.Get(Name);
  if(!C.Data){
   ++Count.Missing;
   if(const unsigned N=++Lost[Name];N==1||N==100)Log("missing "+Name+" count="+std::to_string(N)+" names="+std::to_string(Lost.size()));
  }
  Post(std::move(C)); // without data: drops the waiting voice
 }

 // ---- soundscapes (loader thread) ----
 Key Emit(const std::string& Wave,float Volume,float Pitch,int Level,Point At,bool Looping,double Now,float From=-1.f){
  Cmd C;C.Id=++NextOwn;C.At=Now;
  C.P.Gain=Volume;C.P.BasePitch=int(Pitch);C.P.Level=Level;C.P.Pos=At;
  C.P.Attributes=AshenSound::Static|AshenSound::Stream|AshenSound::LoopKnown|(Looping?unsigned(AshenSound::Loop):0u);
  std::snprintf(C.P.Path,sizeof C.P.Path,"%s",Wave.c_str());
  C.To=From;
  const Key Id=C.Id;
  Post(std::move(C));Load(Id,Clean(Wave.c_str()));
  return Id;
 }
 void FadeTo(Key Id,float To,float Over){Cmd C;C.Do=EDo::Fade;C.Id=Id;C.To=To;C.Over=Over;Post(std::move(C));}
 void Enter(const std::string& Map){
  for(Playing& L:Loops)FadeTo(L.Id,0.f,1.f);
  Loops.clear();Dues.clear();Active.clear();Before.clear();Evidence.clear();Spot=-1;Unproven=0.;
  auto New=std::make_shared<MapData>();
  const bool Ok=!Map.empty()&&New->Load(Folder+"/"+Map+".scp");
  if(!Ok){New->Spots.clear();New->Tree.clear();if(!Map.empty())Log("no soundscape data for "+Map+", Source events are used");}
  New->Name=Map;Off.clear();
  for(const Emitter& E:New->Spots)Off.push_back(uint8_t(E.Off));
  MapReady=Ok&&!New->Spots.empty();
  Here=New;
  std::lock_guard<std::mutex> Hold(Lock);
  NextMap=New;
  if(MapReady){Cmd C;C.Do=EDo::Claim;Inbox.push_back(std::move(C));}
 }
 void Collect(const std::string& Name,float Volume,std::vector<std::pair<const Loop*,float>>& L,std::vector<std::pair<const Random*,float>>& R,int Depth=0){
  const auto It=Defs.find(Name);
  if(It==Defs.end()||Depth>8)return;
  for(const Loop& X:It->second.Loops)L.emplace_back(&X,Volume*Pick(X.V0,X.V1));
  for(const Random& X:It->second.Randoms)R.emplace_back(&X,Volume);
  for(const Nested& X:It->second.Subs)Collect(X.Name,Volume*Pick(X.V0,X.V1),L,R,Depth+1);
 }
 std::unordered_set<std::string> WavesOf(const std::string& Name,bool RandomToo){
  std::vector<std::pair<const Loop*,float>> L;std::vector<std::pair<const Random*,float>> R;
  Collect(Name,1.f,L,R);
  std::unordered_set<std::string> Out;
  for(auto& X:L)Out.insert(Clean(X.first->Wave.c_str()));
  if(RandomToo)for(auto& X:R)for(auto& W:X.first->Waves)Out.insert(Clean(W.c_str()));
  return Out;
 }
 // Cross-fade to a definition; loops common to both keep running.
 void Play(const std::string Name,int InSpot,double Now){ // by value: callers pass Before
  constexpr float Fade=3.f; // soundscape_fadetime
  Spot=InSpot;Unproven=0.;
  if(Name==Active){Place();return;}
  std::vector<std::pair<const Loop*,float>> L;std::vector<std::pair<const Random*,float>> R;
  Collect(Name,1.f,L,R);
  std::vector<Playing> Next;
  for(auto& X:L){
   auto Old=std::find_if(Loops.begin(),Loops.end(),[&](const Playing& P){return P.Wave==X.first->Wave;});
   if(Old!=Loops.end()){FadeTo(Old->Id,X.second,Fade);Next.push_back(*Old);Loops.erase(Old);continue;}
   const Key Id=Emit(X.first->Wave,1.f,Pick(X.first->P0,X.first->P1),0,{},true,Now,0.f);
   FadeTo(Id,X.second,Fade);Next.push_back({X.first->Wave,Id});
  }
  for(Playing& P:Loops)FadeTo(P.Id,0.f,Fade);
  Loops=std::move(Next);
  Dues.clear();
  for(auto& X:R)Dues.push_back({X.first,X.second,Now+.5*double(Pick(X.first->T0,X.first->T1)),{},false});
  Before=Active;Active=Name;++Count.Scapes;
  Place();
  Log("soundscape "+(Name.empty()?std::string("none"):Name)+" loops="+std::to_string(Loops.size())+" random="+std::to_string(Dues.size()));
 }
 // Random sounds with a position use the points of the current entity.
 void Place(){
  for(Due& D:Dues){
   const int I=D.R->Place;
   D.Placed=I>=0&&I<3&&Spot>=0&&(Here->Spots[size_t(Spot)].Mask>>I&1);
   if(D.Placed)D.At=Here->Spots[size_t(Spot)].Place[I];
  }
 }
 // The engine's rule: the nearest enabled entity in range and in sight; none keeps the last.
 void Look(Point At,double Now){
  int Best=-1;float Near=1e18f;
  for(size_t I=0;I<Here->Spots.size();++I){
   const Emitter& E=Here->Spots[I];
   const float D=Len(Sub(E.At,At));
   if(Off[I]||D>=Near||(E.Radius>=0.f&&D>E.Radius)||!Here->Clear(E.At,At))continue;
   Best=int(I);Near=D;
  }
  if(Best<0||Best==Spot||Best==Refused)return;
  Refused=-1;
  const std::string Name=Here->Spots[size_t(Best)].Scape,Old=Active;
  const auto Had=WavesOf(Old,false),Has=WavesOf(Name,false);
  Play(Name,Best,Now);
  const bool Tells=std::any_of(Has.begin(),Has.end(),[&](const std::string& W){return !Had.count(W);});
  if(Name!=Old&&Tells&&!Confirms(Has,Had))Unproven=1.5;
 }
 bool Confirms(const std::unordered_set<std::string>& Has,const std::unordered_set<std::string>& Had) const{
  return std::any_of(Evidence.begin(),Evidence.end(),[&](const std::string& W){return Has.count(W)&&!Had.count(W);});
 }
 // Loops that Source has just started name its soundscape (scripts can force one).
 void Judge(Point At,double Now){
  const auto Mine=WavesOf(Active,true);
  std::vector<std::string> Odd;
  for(const std::string& W:Evidence)if(!Mine.count(W))Odd.push_back(W);
  if(Odd.empty()){
   const auto Mandatory=WavesOf(Active,false);
   if(std::any_of(Evidence.begin(),Evidence.end(),[&](const std::string& W){return Mandatory.count(W)>0;}))Unproven=0.;
   return;
  }
  auto Fits=[&](const std::string& Name){
   const auto Has=WavesOf(Name,false);
   return std::all_of(Odd.begin(),Odd.end(),[&](const std::string& W){return Has.count(W)>0;});
  };
  int Best=-1;float Near=1e18f;
  for(size_t I=0;I<Here->Spots.size();++I){
   const float D=Len(Sub(Here->Spots[I].At,At));
   if(D<Near&&Fits(Here->Spots[I].Scape)){Best=int(I);Near=D;}
  }
  std::string Name;
  if(Best>=0){Name=Here->Spots[size_t(Best)].Scape;Off[size_t(Best)]=0;}
  else{
   size_t Least=~size_t(0);
   for(const auto& D:Defs)if(Fits(D.first))if(const size_t N=WavesOf(D.first,false).size();N<Least){Least=N;Name=D.first;}
   if(Name.empty())return; // a random sound of the previous soundscape
  }
  // Keep it until the player reaches another entity than the one that would win now.
  const int Was=Spot;
  Play(Name,Best,Now);
  Refused=Best==Was?-1:Was;
 }
 int Refused=-1;

 // ---- voices (audio thread) ----
 Voice* Find(Key Id){for(Voice& V:Voices)if(V.Id==Id)return &V;return nullptr;}
 void Apply(Cmd& C,double Now){
  switch(C.Do){
  case EDo::Listen:
   Ears_=C.P;Listening=true;
   if(C.P.Run!=RenderRun)NewRun(C.P.Run);
   return;
  case EDo::Start:{
   if(!(C.Id&Own)&&C.P.Run!=RenderRun)NewRun(C.P.Run);
   if(Voice* Old=Find(C.Id))Old->Id=0,Old->Ending=true;
   if(Voices.size()>=MaxVoices){++Count.Full;return;}
   Voices.emplace_back();Voice& V=Voices.back();
   V.Id=C.Id;V.P=C.P;V.At=C.At;V.InPause=Paused&&!(C.Id&Own);
   V.Player=!(C.Id&Own)&&C.P.Entity==1;
   V.Legacy=C.P.Level>=256||(C.P.Attributes&AshenSound::LegacyLevel);
   if(V.P.Level>=256)V.P.Level-=256;
   for(const char* P=C.P.Path;AshenSound::Prefix(*P);++P)V.Everywhere|=*P=='@';
   if(C.To>=0.f)V.Level=V.LevelTo=C.To;
   V.Scape=C.Scape;
   return;
  }
  case EDo::Data:{
   Voice* V=Find(C.Id);
   if(!V){if(C.Data)Used.push_back(std::move(C.Data));return;}
   if(!C.Data){V->Ending=true;V->Running=false;V->Data=nullptr;V->Release=true;return;}
   V->Data=std::move(C.Data);
   V->Looped=V->P.Attributes&AshenSound::LoopKnown?(V->P.Attributes&AshenSound::Loop)!=0:V->Data->LoopAt>=0;
   return;
  }
  case EDo::Change:
   if(Voice* V=Find(C.Id)){
    const Packet& P=C.P;
    V->P.Gain=P.Gain;V->P.BasePitch=P.BasePitch;V->P.Pos=P.Pos;V->P.Direction=P.Direction;V->P.Radius=P.Radius;
   }
   return;
  case EDo::Stop:
   if(Voice* V=Find(C.Id)){
    // Source mixes ahead and frees a finished channel before it is heard. Let the tail out.
    const bool Natural=V->Running&&!V->Looped&&Remaining(*V)<.35;
    ++Count.Stopped;
    if(!Natural)V->Ending=true;
    if(!V->Running)V->Release=true;
    V->Id=0;
   }
   return;
  case EDo::Fade:
   if(Voice* V=Find(C.Id)){
    V->LevelTo=C.To;V->LevelStep=std::fabs(C.To-V->Level)/std::max(C.Over,.01f);
    if(C.To<=0.f)V->Id=0;
   }
   return;
  case EDo::Claim: // our soundscape takes over what Source events had started
   for(Voice& V:Voices)if(V.Scape){V.LevelTo=0.f;V.LevelStep=1.f/3.f;V.Id=0;}
   return;
  }
  (void)Now;
 }
 void NewRun(unsigned R){
  RenderRun=R;
  for(Voice& V:Voices)if(V.Id&&!(V.Id&Own)){V.Id=0;V.Ending=true;if(!V.Running)V.Release=true;}
 }
 static double Speed(const Voice& V){return double(V.Data->Rate)*double(std::clamp(V.P.BasePitch,1,255))*.01;}
 static double Remaining(const Voice& V){return (double(V.Data->Frames)-V.Pos)/Speed(V);}

 // First block with data. False: nothing left to play.
 bool Begin(Voice& V,double Now){
  const Clip& C=*V.Data;
  const double Late=Now-V.At-double(V.P.Delay);
  if(Late<0.)return true; // delayed start, still waiting
  const double Length=double(C.Frames)/Speed(V);
  const double Since=std::max(0.,Now-V.At-std::max(0.f,V.P.Delay)); // how late we are
  const double Skip=std::max(0.,-double(V.P.Delay));                 // what Source skipped
  const bool Long=V.Looped||(V.P.Attributes&AshenSound::Stream)||V.P.Channel==2||Length>=LongSound;
  if(!Long&&Since>LateLimit){++Count.Late;return false;}
  double From=Skip;
  if(Long&&Since>Keep&&!(V.Id&Own)){From+=Since;++Count.Resumed;}
  V.Pos=From*Speed(V);
  if(V.Pos>=double(C.Frames)){
   if(!V.Looped){++Count.Late;return false;}
   Wrap(V);
  }
  V.Running=true;V.Fresh=V.Pos<1.;
  ++Count.Started;
  return true;
 }
 static void Wrap(Voice& V){
  const double At=double(std::max<int64_t>(0,V.Data->LoopAt)),End=double(V.Data->Frames);
  V.Pos=At+std::fmod(V.Pos-At,std::max(1.,End-At));
 }
 void Target(Voice& V,float& L,float& R){
  const Point Head=Ears_.Pos,Right=Listening?Ears_.Right:Point{0.f,-1.f,0.f};
  // The player's own sounds come from 12 units in front of the head.
  const Point Dir=V.Player?Point{-Right.Y*12.f,Right.X*12.f,0.f}:Sub(V.P.Pos,Head);
  const bool Flat=V.P.Level<=0;
  const float D=Flat?0.f:Len(Dir),Half=V.P.Radius*.5f;
  float G=LevelGain(D,V.P.Level,V.Legacy);
  if(V.Player&&V.P.Channel==1)G*=1.2589254f;
  float Spread=Flat||V.Everywhere?1.f:Half>0.f&&D<V.P.Radius?1.f-std::max(0.f,D-Half)/Half:0.f;
  if(!Flat&&!V.Player&&!V.Everywhere&&UseWalls&&Listening&&World){
   // snd_obscured_gain_dB -2.7, decided once for a short sound as in the engine.
   if(V.Fresh||V.Looped||(V.P.Attributes&AshenSound::Stream))V.Blocked=!World->Clear(V.P.Pos,Head);
   if(V.Blocked)G*=.7328245f;
  }
  Ears(Flat?Point{}:Dir,Right,Spread,L,R);
  const float A=std::clamp(V.P.Gain,0.f,1.f)*G;
  L=std::min(1.f,L*A);R=std::min(1.f,R*A);
 }
 // Adds one voice to Mix. False: finished.
 bool Advance(Voice& V,int Frames,int Rate,double Now,bool Hold){
  if(V.Release||(!V.Id&&!V.Running))return false;
  if(Hold&&!V.InPause&&!V.Running){V.At+=double(Frames)/double(Rate);return true;}
  if(!V.Data){
   // The loader always answers; a voice without an answer must not stay forever.
   return Now-V.At<30.;
  }
  if(!V.Running){
   if(!Begin(V,Now))return false;
   if(!V.Running)return true;
   Target(V,V.L,V.R);
   if(!V.Fresh)V.L=V.R=0.f;
  }
  const bool Held=Hold&&!V.InPause,Silent=Held||V.Ending;
  if(Held&&!V.Ending&&V.L==0.f&&V.R==0.f)return true;
  float L=0.f,R=0.f;
  if(!Silent){Target(V,L,R);V.Fresh=false;}
  const Clip& C=*V.Data;
  const double Step=Speed(V)/double(Rate);
  const int Ramp=std::min(Frames,std::max(1,Rate/100));
  const float Dl=(L-V.L)/float(Ramp),Dr=(R-V.R)/float(Ramp),Dv=V.LevelStep/float(Rate);
  const int16_t* S=C.Pcm.data();
  const int64_t N=C.Frames,Back=V.Looped?std::max<int64_t>(0,C.LoopAt):-1;
  const size_t Ch=size_t(C.Channels);
  constexpr float Unit=1.f/32768.f;
  for(int F=0;F<Frames;++F){
   if(F<Ramp){V.L+=Dl;V.R+=Dr;}
   else if(F==Ramp){V.L=L;V.R=R;if(Silent)break;}
   if(V.Level!=V.LevelTo)V.Level=V.Level<V.LevelTo?std::min(V.LevelTo,V.Level+Dv):std::max(V.LevelTo,V.Level-Dv);
   const int64_t I=int64_t(V.Pos);
   const float T=float(V.Pos-double(I));
   auto At=[&](int64_t K,size_t E)->float{
    if(K<0)K=0;
    if(K>=N)K=Back>=0?Back+(K-N)%std::max<int64_t>(1,N-Back):N-1;
    return float(S[size_t(K)*Ch+E]);
   };
   float O[2]={};
   for(size_t E=0;E<Ch;++E){
    const float A=At(I-1,E),B=At(I,E),D=At(I+1,E),G=At(I+2,E);
    O[E]=B+.5f*T*(D-A+T*(2.f*A-5.f*B+4.f*D-G+T*(3.f*(B-D)+G-A)));
   }
   if(Ch==1)O[1]=O[0];
   Mix[size_t(F)*2]+=O[0]*Unit*V.L*V.Level;
   Mix[size_t(F)*2+1]+=O[1]*Unit*V.R*V.Level;
   V.Pos+=Step;
   if(V.Pos>=double(N)){
    if(Back<0){++Count.Ended;return false;}
    Wrap(V);
   }
  }
  if(Ramp>=Frames||Silent){V.L=L;V.R=R;}
  if(V.Ending)return false;
  // A faded-out soundscape loop.
  return !(V.LevelTo<=0.f&&V.Level<=0.f&&!V.Id);
 }

 // ---- recording for tests ----
 void WriteTape(const std::vector<int16_t>& S){
  if(!WavBytes){WavRate=OutRate;Header();}
  WavBytes+=unsigned(std::fwrite(S.data(),1,S.size()*2,Wav));
 }
 void Header(){
  const unsigned R=unsigned(WavRate),H[11]={0x46464952,36+WavBytes,0x45564157,0x20746d66,16,0x20001,R,R*4,0x100004,0x61746164,WavBytes};
  std::rewind(Wav);std::fwrite(H,1,sizeof H,Wav);std::fseek(Wav,0,SEEK_END);
 }
public:
 // After the other threads stopped.
 void CloseTape(){
  if(!Wav)return;
  Recorded.insert(Recorded.end(),Tape.begin(),Tape.end());Tape.clear();
  if(!Recorded.empty())WriteTape(Recorded);
  if(WavBytes)Header();
  std::fclose(Wav);Wav=nullptr;
 }
};
}
