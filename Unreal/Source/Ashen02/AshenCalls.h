#pragma once
// Captions of speech outside scenes: shouts of guards, talk in passing. SD01
// names every voice file Source starts; $RB_BASE/Scenes/[pl/]okrzyki.txt
// (Tools/scenes_export.py) gives its line. Only speakers the player can hear,
// at most three lines. AshenScenes.h shows the text in its caption lane, and
// only while no scene speaks. RB_CALLS=0 disables. The sound itself is untouched.
// Plain C++ up to ASHEN_SOUND_HOST, for Tools/dev/calls_cpu.cpp.
#include "AshenMix.h"
#include <fstream>

namespace AshenCalls {
using AshenSound::Packet;
using AshenSound::Point;
constexpr int Width=72,Rows=3;              // letters in a row of the lane, rows
constexpr double Wait=.15,Linger=.6,Least=1.2;
constexpr float Heard=.06f,Lost=.03f;       // gain to appear, gain to go

inline int Letters(const std::string& S){
 int N=0;for(unsigned char C:S)N+=(C&0xC0)!=0x80;return N;
}
inline int RowsOf(const std::string& S){return std::max(1,(Letters(S)+Width-1)/Width);}

class Board {
 struct Line {float Seconds;std::string Text;};
 struct Call {Packet P;const Line* Said;double Begin,End;bool Shown,Scene;};
 std::unordered_map<std::string,Line> Lines;
 std::vector<Call> Calls;
 Point Head{};
 unsigned Run=0;
 double Now=0.;

 static std::string Key(const char* P){
  while(AshenSound::Prefix(*P))++P;
  std::string S;
  for(;*P;++P)S+=*P=='\\'?'/':char(*P>='A'&&*P<='Z'?*P+32:*P);
  const size_t At=S.find("%language%");
  if(At!=S.npos)S.replace(At,10,"english");
  return S.rfind("sound/",0)==0?S.substr(6):S;
 }
 // As in the mixer, without walls: a voice behind a door is still heard.
 float Gain(const Packet& P) const{
  const bool Legacy=P.Level>=256||(P.Attributes&AshenSound::LegacyLevel);
  const int Level=P.Level>=256?P.Level-256:P.Level;
  const float X=P.Pos.X-Head.X,Y=P.Pos.Y-Head.Y,Z=P.Pos.Z-Head.Z;
  const float D=P.Entity==1?0.f:std::sqrt(X*X+Y*Y+Z*Z);
  return std::clamp(P.Gain,0.f,1.f)*AshenMix::LevelGain(D,Level,Legacy);
 }
 // A long line page by page, in the time its sound takes.
 static std::string Page(const Line& L,double Age){
  const int Count=(RowsOf(L.Text)+Rows-1)/Rows;
  if(Count<2)return L.Text;
  const int Want=std::clamp(int(Age/std::max(1.f,L.Seconds)*float(Count)),0,Count-1);
  size_t From=0;
  for(int I=0;;++I){
   size_t To=L.Text.size();
   if(I<Count-1){
    const size_t Aim=From+(L.Text.size()-From)/size_t(Count-I);
    const size_t Space=L.Text.find(' ',Aim);
    if(Space!=L.Text.npos)To=Space;
   }
   if(I==Want||To==L.Text.size())return L.Text.substr(From,To-From);
   From=To+1;
  }
 }
public:
 size_t Load(const std::string& Path){
  Lines.clear();
  std::ifstream In(Path,std::ios::binary);
  for(std::string S;std::getline(In,S);){
   const size_t A=S.find('\t'),B=A==S.npos?A:S.find('\t',A+1);
   if(B==S.npos||B+1>=S.size())continue;
   Lines[S.substr(0,A)]={std::strtof(S.c_str()+A+1,nullptr),S.substr(B+1)};
  }
  return Lines.size();
 }
 void Clear(){Calls.clear();}
 void Push(const Packet& P){
  if(Run!=P.Run){Run=P.Run;Calls.clear();}
  if(P.Kind==AshenSound::Listener){Head=P.Pos;return;}
  for(Call& C:Calls)if(C.P.Guid==P.Guid&&C.End<0.){
   if(P.Kind==AshenSound::Change)C.P=P;
   else C.End=Now;
  }
  if(P.Kind!=AshenSound::Start||Calls.size()>=64)return;
  const auto It=Lines.find(Key(P.Path));
  if(It!=Lines.end())Calls.push_back({P,&It->second,Now+std::max(0.f,P.Delay),-1.,false,false});
 }
 // Scene: the caption of the running scene; its speakers come by sound as well.
 std::string Show(double Step,const std::string& Scene){
  Now+=std::clamp(Step,0.,.25);
  std::vector<std::pair<float,Call*>> Loud;
  for(size_t I=Calls.size();I-->0;){
   Call& C=Calls[I];
   const double Age=Now-C.Begin,Over=C.End>=0.?C.End+Linger:C.Begin+C.Said->Seconds+Linger+2.;
   if(C.End>=0.&&C.End-C.Begin<.1){Calls.erase(Calls.begin()+I);continue;} // never really started
   if(Now>std::max(Over,C.Begin+Least)){Calls.erase(Calls.begin()+I);continue;}
   if(!Scene.empty()&&Age>=0.&&(Scene.find(C.Said->Text)!=Scene.npos||C.Said->Text.find(Scene)!=Scene.npos))C.Scene=true;
   if(C.Scene||Age<Wait)continue;
   const float G=Gain(C.P);
   C.Shown=G>=(C.Shown?Lost:Heard);
   if(C.Shown)Loud.push_back({G,&C});
  }
  if(!Scene.empty())return {};
  // The loudest first; what does not fit waits. Shown in the order of speaking.
  std::stable_sort(Loud.begin(),Loud.end(),[](const auto& A,const auto& B){return A.first>B.first;});
  std::vector<std::pair<double,std::string>> Out;
  int Left=Rows;
  for(const auto& [G,C]:Loud){
   const std::string Text=Page(*C->Said,Now-C->Begin);
   const int Need=std::min(Rows,RowsOf(Text));
   bool Twice=false;
   for(const auto& O:Out)Twice|=O.second==Text;
   if(Twice||Need>Left)continue;
   Left-=Need;Out.push_back({C->Begin,Text});
  }
  std::stable_sort(Out.begin(),Out.end(),[](const auto& A,const auto& B){return A.first<B.first;});
  std::string All;
  for(const auto& O:Out)All+=(All.empty()?"":"\n")+O.second;
  return All;
 }
};
}

#ifndef ASHEN_SOUND_HOST
#include "CoreMinimal.h"
#include "HAL/PlatformMisc.h"
#include "Misc/Paths.h"

namespace Ashen {
class FCalls {
 AshenCalls::Board Board;
 FCriticalSection Lock;
 TArray<AshenSound::Packet> Waiting,Batch;
 double Last=0.;
 bool On=false;
public:
 static bool Polish(){return FPlatformMisc::GetEnvironmentVariable(TEXT("RB_LANG"))!=TEXT("en");}
 // Before the SD01 receiver starts.
 bool Open(const FString& Base){
  if(FPlatformMisc::GetEnvironmentVariable(TEXT("RB_CALLS"))==TEXT("0"))return false;
  const FString Dir=Base/TEXT("Scenes");
  FString File=Dir/TEXT("pl/okrzyki.txt");
  if(!Polish()||!FPaths::FileExists(File))File=Dir/TEXT("okrzyki.txt");
  const size_t Count=Board.Load(TCHAR_TO_UTF8(*File));
  UE_LOG(LogTemp,Display,TEXT("Reborn CALLS lines=%d file=%s"),int32(Count),*File);
  return On=Count>0;
 }
 // Receiver thread.
 void Push(const AshenSound::Packet& P){
  if(!On)return;
  const FScopeLock Guard(&Lock);
  if(Waiting.Num()<4096)Waiting.Add(P);
 }
 // Game thread. A paused game stands still: the text stays as it was.
 FString Tick(bool Playing,bool Paused,const FString& Scene){
  if(!On)return FString();
  {const FScopeLock Guard(&Lock);Swap(Waiting,Batch);}
  for(const auto& P:Batch)Board.Push(P);
  Batch.Reset();
  const double T=FPlatformTime::Seconds(),Step=Paused?0.:T-Last;
  Last=T;
  if(!Playing){Board.Clear();return FString();}
  return UTF8_TO_TCHAR(Board.Show(Step,TCHAR_TO_UTF8(*Scene)).c_str());
 }
};
}
#endif
