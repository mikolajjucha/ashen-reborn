// F11: new commands are grouped in one server sample. Shadow compares each
// group independently. Only mode 2 can reply, and only the newest group wins.
#pragma once
#include "AshenWorldCollision.h"
#include "AshenMoveView.h"
#include "Common/UdpSocketBuilder.h"

namespace Ashen {
class FMove {
 using FPacket=AshenMotion::Packet;
 using FState=AshenMotion::State;
 using FVec=AshenMotion::Vec;
 using FNote=TFunctionRef<void(const FString&)>;
 struct FWorst {
  double Value=-1.;
  uint32 Seq=0,Command=0,Flags=0;
  int32 Move=0,Parallel=0;
  AshenMove::V Pos{};
  void Add(const FPacket& P,double Error){
   if(Error>Value)*this={Error,P.seq,P.command,P.before.flags,P.move,P.parallel,P.before.pos};
  }
  FString Describe()const{
   return FString::Printf(TEXT("%.4f seq=%u cmd=%u xyz=%.2f,%.2f,%.2f state=%d/%d flags=%x"),
      Value,Seq,Command,Pos.x,Pos.y,Pos.z,Move,Parallel,Flags);
  }
 };
 struct FStats {
  TArray<float> Distance,Speed,Frame;
  FWorst PositionWorst,SpeedWorst;
  uint32 Excluded=0,Reason=0,Invalid=0,Loading=0,Blocked=0,Entities=0,MapOnly=0,Over=0,Steps=0,Accepted=0;
  uint32 Exact=0,Accel=0,Scans=0,Partial=0,Matched=0,Disabled=0,Npc=0,Fallback=0,Rides=0,Safe=0,Offers=0;
  double Start=0;
  void Add(const FPacket& P,const AshenMotion::Estimate& E){
   Distance.Add(float(E.cm));Speed.Add(float(E.speed));Steps+=P.inputs;
   PositionWorst.Add(P,E.cm);SpeedWorst.Add(P,E.speed);
   Over+=E.cm>5.;Entities+=E.entity;Blocked+=E.blocked;MapOnly+=E.mapOnly;
  }
  void Flush(FNote Note,int SampleMode,const FPacket& P){
   if(!Frame.Num()&&!Distance.Num()&&!Excluded&&!Loading&&!Invalid)return;
   Distance.Sort();Speed.Sort();Frame.Sort();
   auto Q=[](const TArray<float>& A,int PC){return A.Num()?A[(A.Num()*PC+99)/100-1]:-1.f;};
   Note(FString::Printf(TEXT("F11 %s map=%s run=%u gen=%u n=%d steps=%u cm_p50=%.4f cm_p99=%.4f vel_ups_p50=%.3f vel_ups_p99=%.3f over5=%u blocked=%u entity=%u excluded=%u reason=%x loading=%u invalid=%u accepted=%u frame_us_p50=%.2f frame_us_p99=%.2f"),
    SampleMode==1?TEXT("shadow"):TEXT("lead"),MapName(P.map),P.run,P.generation,Distance.Num(),Steps,
    Q(Distance,50),Q(Distance,99),Q(Speed,50),Q(Speed,99),Over,Blocked,Entities,Excluded,Reason,Loading,Invalid,Accepted,Q(Frame,50),Q(Frame,99)));
   Note(FString::Printf(TEXT("F11 objects map=%s exact=%u accel=%u scans=%u partial=%u matched=%u disabled=%u npc=%u boxes=%u rides=%u safe=%u offers=%u ack=%u"),
    MapName(P.map),Exact,Accel,Scans,Partial,Matched,Disabled,Npc,Fallback,Rides,Safe,Offers,Accepted));
   if(MapOnly)Note(FString::Printf(TEXT("F11 shadow map_only=%u (deep spawn overlap)"),MapOnly));
   if(Distance.Num())Note(TEXT("F11 worst_cm=")+PositionWorst.Describe()+TEXT(" worst_vel_ups=")+SpeedWorst.Describe());
   *this=FStats{};
  }
 } Stats;

 FSocket* Socket=nullptr;
 TSharedPtr<FInternetAddr> Peer,From;
 int Mode=0;
 uint32 Generation=0,Order=0;
 FPacket Last{};
 FState End{};
 AshenMotion::View View;
 double Seen=0,LastAck=0,Resume=0,Hold=0;
 bool Leading=false,Confirmed=false,Computed=false;
 bool Send(const FState* S){
  const auto C=AshenMotion::reply(Last,++Order,S);
  int32 Sent=0;
  return AshenMove::valid(C)&&Socket->SendTo(reinterpret_cast<const uint8*>(&C),sizeof C,Sent,*Peer)&&Sent==sizeof C;
 }
 void Relinquish(const TCHAR* Why,FNote Note,double Time){
  if(Leading){
   Send(nullptr);
   Note(FString::Printf(TEXT("F11 release %s seq=%u cmd=%u reason=%x xyz=%.2f,%.2f,%.2f state=%d/%d"),Why,
    Last.seq,Last.command,Last.reason,Last.after.pos.x,Last.after.pos.y,Last.after.pos.z,Last.move,Last.parallel));
   Resume=Time+.1;
  }
  View.release(Time);Leading=Confirmed=Computed=false;Hold=0;
 }
 void Process(const FPacket& P,const AshenMove::Objects* Objects,FWorldCollision& World,double Time,bool Active,FNote Note,bool& Offer){
  const bool Same=AshenMotion::identity(P,Last);
  const bool ChainForSupport=AshenMotion::continuous(P,Last);
  const bool Chain=Computed&&ChainForSupport;
  const bool Ack=Leading&&Chain&&P.mode==AshenMove::UELeads&&P.ack&&
   AshenMove::newer(P.ack,Last.ack)&&!AshenMove::newer(P.ack,Last.seq);
  Offer=false;
  if(!Same&&Last.run){
   Relinquish(TEXT("identity"),Note,Time);View={};
   Stats.Flush(Note,Mode,Last);
  }
  if(Last.jumps!=P.jumps)View={};
  Last=P;Seen=Time;
  if(!World.MovementReady(P.map)){++Stats.Loading;Relinquish(TEXT("collision"),Note,Time);return;}
  const auto Motion=World.UpdateObjects(P,Objects);
  const bool Measured=Objects&&(Objects->features&AshenMove::MeasuredAccel);
  Stats.Scans+=Motion.complete;Stats.Partial+=Objects&&bool(Objects->features&AshenMove::Partial);
  Stats.Matched+=Motion.matched;Stats.Disabled+=Motion.disabled;Stats.Npc+=Motion.npcs;Stats.Fallback+=Motion.unknown;
  if(Motion.support){
   ++Stats.Rides;
   Relinquish(TEXT("platform"),Note,Time);
   if(Mode==2&&Active&&Motion.complete&&P.count==P.inputs&&(P.flags&AshenMove::Simulating)&&
      !(P.reason&~(AshenMove::MovingGround|AshenMove::Pushed))&&ChainForSupport)
    View.ride(Motion.ride,Time,double(P.dt)*P.lagged*std::max(1u,P.count));
   return;
  }
  if(!AshenMotion::comparable(P)){
   ++Stats.Excluded;Stats.Reason|=P.reason?P.reason:uint32(AshenMove::NoData);
   Relinquish(TEXT("source"),Note,Time);return;
  }
  Stats.Exact+=bool(P.flags&AshenMove::ExactBefore);Stats.Accel+=Measured;
  if(!Chain)Relinquish(TEXT("gap"),Note,Time);
  if(Ack){LastAck=Time;Confirmed=true;++Stats.Accepted;}
  const bool Carry=Leading&&Confirmed&&Chain;
  if(Carry&&(End.pos-AshenMotion::unpack(P.before.pos)).length()*2.54>5.){
   Relinquish(TEXT("start>5cm"),Note,Time);return;
  }
  const auto E=AshenMotion::simulate(P,Chain?Hold:0.,Carry?&End:nullptr,
   [&World](FVec A,FVec B,AshenMotion::Hull Hull){return World.SweepPlayer(A,B,Hull);},Chain?End.nextAccel:10.,Mode==1&&!Motion.complete,Measured?Objects->accel:nullptr);
  Stats.Add(P,E);End=E.end;Hold=End.jumpLeft;Computed=!E.blocked;
  const char* Why=Motion.complete&&Measured?AshenMotion::unsafe(P,E):"incomplete";
  Stats.Safe+=Chain&&!Why;
  if(Mode!=2||!Active||Time<Resume)return;
  if(Why){
   Relinquish(ANSI_TO_TCHAR(Why),Note,Time);return;
  }
  // Following a load or dropped packet require two consecutive good samples.
  Offer=Chain;
  if(Confirmed)View.take(P,E,Time);
 }
public:
 bool WantsEye()const{return Mode==2&&Socket;}
 void Mouse(int32 DX,int32 DY){if(Confirmed)View.mouse(DX,DY);}
 void Camera(double Time,uint32 Command,const double* Raw,double* V,bool Cut){
  if(Mode!=2)return;
  if(Cut){View={};return;}
  View.show(Time,Command==Last.command,Raw,V);
 }
 void Open(FNote Note){
  Mode=FWorldCollision::MoveMode();
  if(!Mode)return;
  Socket=FUdpSocketBuilder(TEXT("Ashen-F11")).AsNonBlocking()
   .BoundToEndpoint(FIPv4Endpoint(FIPv4Address::InternalLoopback,AshenMove::UEPort)).Build();
  if(!Socket){Note(TEXT("F11 disabled bind failed"));return;}
  Peer=FIPv4Endpoint(FIPv4Address::InternalLoopback,AshenMove::SourcePort).ToInternetAddr();
  From=ISocketSubsystem::Get(PLATFORM_SOCKETSUBSYSTEM)->CreateInternetAddr();
  Note(FString::Printf(TEXT("F11 mode=%d step_bytes=%d world=async"),Mode,int32(sizeof(FPacket))));
 }
 void Close(FNote Note){
  if(!Socket)return;
  Relinquish(TEXT("close"),Note,0);
  Stats.Flush(Note,Mode,Last);
  ISocketSubsystem::Get(PLATFORM_SOCKETSUBSYSTEM)->DestroySocket(Socket);
  Socket=nullptr;
 }
 void Tick(FWorldCollision& World,uint32 Map,uint32 Gen,bool Active,uint64 Ns,FNote Note){
  if(!Socket)return;
  const double Begin=FPlatformTime::Seconds(),Time=double(Ns)*1.e-9;
  if(Generation!=Gen){
   Relinquish(TEXT("generation"),Note,Time);Stats.Flush(Note,Mode,Last);
   Generation=Gen;Seen=0;View={};
  }
  if(!Active){if(Leading)Relinquish(TEXT("inactive"),Note,Time);View={};}
  if((Seen&&Time-Seen>=.1)||(Leading&&Time-LastAck>=.1))Relinquish(TEXT("timeout"),Note,Time);
  bool Offer=false;
  for(int I=0;I<16;++I){
   struct FRead {AshenMove::Frame Packet;uint8 Extra;} Raw;
   int32 N=0;
   if(!Socket->RecvFrom(reinterpret_cast<uint8*>(&Raw),sizeof Raw,N,*From))break;
   if(N<int32(sizeof(FPacket))||!(*Peer==*From)){++Stats.Invalid;continue;}
   const FPacket& P=Raw.Packet.step;
   const AshenMove::Objects* Objects=nullptr;
   if(N!=int32(sizeof(FPacket))){
    if(N<int32(sizeof(FPacket)+AshenMove::ObjectHead)||
       !AshenMove::validObjects(P,Raw.Packet.objects,uint32(N))){++Stats.Invalid;continue;}
    Objects=&Raw.Packet.objects;
   }
   if(!Gen||P.map!=Map||!AshenMotion::newerPacket(P,Last)){++Stats.Invalid;continue;}
   Process(P,Objects,World,Time,Active,Note,Offer);
  }
  if(Offer){
   uint32 Pending=0;
   if(Socket->HasPendingData(Pending)||!Send(&End))Relinquish(TEXT("send"),Note,Time);
   else{++Stats.Offers;if(!Leading){Leading=true;LastAck=Time;}}
  }
  if(!Stats.Start)Stats.Start=Time;
  Stats.Frame.Add(float((FPlatformTime::Seconds()-Begin)*1.e6));
  if(Time-Stats.Start>=10.)Stats.Flush(Note,Mode,Last);
 }
};
} // namespace Ashen
