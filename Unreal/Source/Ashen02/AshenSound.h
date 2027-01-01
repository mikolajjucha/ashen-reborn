#pragma once
#include "../../../Bridge/sound_wire.h"
#include <cmath>
#include <initializer_list>
#include <cstdio>
#include <cstring>

// The CSV and loss accounting are independent of UE for offline packet checks.
namespace AshenSound {
struct Log {
 unsigned Run=0,Last=0,Lost=0,Rejected=0,OrderedOut=0,Rows=0,ReadErrors=0,SendErrors=0;
 bool Seen=false;
 static constexpr const char* Header=
  "run,seq,missing,lost_total,read_errors,send_errors,ms,frame,q,time,event,guid,entity,channel,"
  "volume,soundlevel,pitch,flags,delta,attributes,loop,stream,static,server,speaker,delay,dsp_room,dsp_player,dsp_mix,radius,"
  "x,y,z,dx,dy,dz,rx,ry,rz,ux,uy,uz,prefix,file\n";
 static constexpr int Capacity=2048;
 static bool Valid(const Packet& p){
  if(p.Tag!=Magic||p.Kind<Start||p.Kind>Listener||(p.Attributes&~1023u)||(p.Delta&~31u))return false;
  if((p.Kind==Start||p.Kind==Change)&&(!p.Guid||!p.Path[0]))return false;
  if(p.Kind==Listener&&(p.Guid||p.Path[0]))return false;
  if(p.Kind==Stop&&p.Delta!=Stopped)return false;
  if((p.Attributes&Loop)&&!(p.Attributes&LoopKnown))return false;
  if(!std::memchr(p.Path,0,sizeof p.Path))return false;
  for(const char* c=p.Path;*c;++c)if((unsigned char)*c<32)return false;
  for(Point v:{p.Pos,p.Direction,p.Right,p.Up})
   if(!std::isfinite(v.X)||!std::isfinite(v.Y)||!std::isfinite(v.Z))return false;
  return std::isfinite(p.Time)&&std::isfinite(p.Gain)&&std::isfinite(p.Delay)&&std::isfinite(p.DspMix)&&std::isfinite(p.Radius);
 }
 // One ordered sender per live session. Count gaps before the first packet
 // too (UE may have opened late). A new Source process starts a new run.
 int Line(const void* data,int bytes,char (&out)[Capacity]){
  Packet p;
  if(!data||bytes!=sizeof p){++Rejected;return 0;}
  std::memcpy(&p,data,sizeof p);
  if(!Valid(p)){++Rejected;return 0;}
  if(!p.Seq&&(!Seen||p.Run!=Run)){++Rejected;return 0;}
  if(Seen&&((p.Run!=Run&&int(p.Run-Run)<0)||(p.Run==Run&&int(p.Seq-Last)<=0))){++OrderedOut;return 0;}
  const unsigned gap=p.Seq-((Seen&&p.Run==Run)?Last:0u)-1;
  const char* kind=p.Kind==Start?"start":p.Kind==Change?"change":p.Kind==Stop?"stop":"listener";
  const unsigned a=p.Attributes;
  int prefix=0;
  while(Prefix(p.Path[prefix]))++prefix;
  char file[521];int j=0;
  for(int i=prefix;p.Path[i];++i){
   if(p.Path[i]=='"')file[j++]='"';
   file[j++]=p.Path[i];
  }
  file[j]=0;
  int n=std::snprintf(out,Capacity,
   "%u,%u,%u,%u,%u,%u,%u,%u,%u,%.9g,%s,%u,%d,%d,%.9g,%d,%d,%u,%u,%u,%d,%d,%d,%d,%d,%.9g,%d,%d,%.9g,%.9g,"
   "%.9g,%.9g,%.9g,%.9g,%.9g,%.9g,%.9g,%.9g,%.9g,%.9g,%.9g,%.9g,\"%.*s\",\"%s\"\n",
   p.Run,p.Seq,gap,Lost+gap,p.ReadErrors,p.SendErrors,p.Ms,p.Frame,p.ServerQ,p.Time,kind,p.Guid,p.Entity,p.Channel,
   p.Gain,p.Level,p.BasePitch,p.Flags,p.Delta,a,(a&LoopKnown)?int((a&Loop)!=0):-1,int((a&Stream)!=0),
   int((a&Static)!=0),int((a&Server)!=0),p.Speaker,p.Delay,p.Room,p.Dsp,p.DspMix,p.Radius,
   p.Pos.X,p.Pos.Y,p.Pos.Z,p.Direction.X,p.Direction.Y,p.Direction.Z,p.Right.X,p.Right.Y,p.Right.Z,
   p.Up.X,p.Up.Y,p.Up.Z,prefix,p.Path,file);
  if(n<=0||n>=Capacity){++Rejected;return 0;}
  Seen=true;Run=p.Run;Last=p.Seq;Lost+=gap;++Rows;ReadErrors=p.ReadErrors;SendErrors=p.SendErrors;
  return n;
 }
};
}

#ifndef ASHEN_SOUND_HOST
#include "CoreMinimal.h"
#include "Common/UdpSocketBuilder.h"
#include "Common/UdpSocketReceiver.h"
#include "HAL/FileManager.h"
#include "HAL/PlatformMisc.h"
#include "Serialization/Archive.h"

namespace Ashen {
// Live observation only. The receiver worker owns the file and counters
// between Start and Stop. It never uses the world or touches game objects.
class FSoundTap {
 FSocket* Socket=nullptr;
 TUniquePtr<FUdpSocketReceiver> Worker;
 TUniquePtr<FArchive> File;
 AshenSound::Log Csv;
 double LastFlush=0.;
 void Receive(const FArrayReaderPtr& Data,const FIPv4Endpoint&){
  char Line[AshenSound::Log::Capacity];
  const int32 Size=Csv.Line(Data->GetData(),Data->Num(),Line);
  if(Size&&Sink){AshenSound::Packet P;FMemory::Memcpy(&P,Data->GetData(),sizeof P);Sink(P);}
  if(!Size||File->IsError())return;
  File->Serialize(Line,Size);
  const double Now=FPlatformTime::Seconds();
  if(Now-LastFlush>=1.){File->Flush();LastFlush=Now;}
  if(File->IsError())UE_LOG(LogTemp,Error,TEXT("Reborn SD01 sounds.csv write failed"));
 }
public:
 TFunction<void(const AshenSound::Packet&)> Sink; // receiver thread; set before Open
 void Open(const FString& Out){
  if(Socket||FPlatformMisc::GetEnvironmentVariable(TEXT("RB_SOUND_TAP"))==TEXT("0"))return;
  Socket=FUdpSocketBuilder(TEXT("Local-SD01")).AsNonBlocking()
   .BoundToEndpoint(FIPv4Endpoint(FIPv4Address::InternalLoopback,AshenSound::Port))
   .WithReceiveBufferSize(4*1024*1024).Build();
  if(!Socket){UE_LOG(LogTemp,Warning,TEXT("Reborn SD01 bind failed"));return;}
  File.Reset(IFileManager::Get().CreateFileWriter(*(Out/TEXT("sounds.csv")),FILEWRITE_AllowRead));
  if(!File){UE_LOG(LogTemp,Warning,TEXT("Reborn SD01 cannot open sounds.csv"));Close();return;}
  File->Serialize((void*)Csv.Header,std::strlen(Csv.Header));
  Worker=MakeUnique<FUdpSocketReceiver>(Socket,FTimespan::FromMilliseconds(10),TEXT("AshenSD01"));
  Worker->SetMaxReadBufferSize(sizeof(AshenSound::Packet)+1);
  Worker->OnDataReceived().BindRaw(this,&FSoundTap::Receive);
  Worker->Start();
  UE_LOG(LogTemp,Display,TEXT("Reborn SD01 listening port=%u sounds.csv"),AshenSound::Port);
 }
 void Close(){
  if(Worker){Worker->Stop();Worker.Reset();}
  if(Socket){Socket->Close();if(auto* S=ISocketSubsystem::Get(PLATFORM_SOCKETSUBSYSTEM))S->DestroySocket(Socket);Socket=nullptr;}
  if(File){
   const bool Ok=File->Close()&&!File->IsError();File.Reset();
   UE_LOG(LogTemp,Display,TEXT("Reborn SD01 rows=%u lost=%u invalid=%u reordered=%u read_errors=%u send_errors=%u saved=%d"),
    Csv.Rows,Csv.Lost,Csv.Rejected,Csv.OrderedOut,Csv.ReadErrors,Csv.SendErrors,int32(Ok));
  }
 }
};
}
#endif
