#pragma once
#include "AshenMaps.h"
#include "AshenPhysicsData.h"
#include "AshenPropChaos.h"
#include "Common/UdpSocketBuilder.h"
#include "GameFramework/PlayerController.h"
#include "InputCoreTypes.h"

namespace Ashen {
// EN01 owns visibility and breakage. No duplicate actors in the rendered world.
class FPropLink {
 FSocket* Socket=nullptr;
 TSharedPtr<FInternetAddr> Peer,From;
 FPropChaos Solver;
 struct FSeen {AshenProp::Header Frame;AshenProp::Sample Value;};
 TMap<uint32,FSeen> Previous;
 AshenProp::Header Last{};
 uint32 Generation=0,LoadedMap=MAX_uint32;
 bool Down=false;
 double LastTime=0.;
 uint32 Sent=0,Committed=0,Native=0,Unknown=0;

 bool Receive(uint32 Map,AshenProp::States& Batch){
  bool Fresh=false;
  for(int32 I=0;I<64;++I){
   uint8 Raw[sizeof(Batch)+1];int32 N=0;
   if(!Socket->RecvFrom(Raw,sizeof Raw,N,*From))break;
   if(N<int32(sizeof(AshenProp::Header))||N>int32(sizeof(Batch))||!(*Peer==*From))continue;
   AshenProp::States P;
   FMemory::Memcpy(&P,Raw,N);
   if(!P.validSize(N,AshenProp::State)||P.h.map!=Map)continue;
   const auto& Prev=Fresh?Batch.h:Last;
   if(Prev.run==P.h.run&&!AshenProp::newer(P.h.seq,Prev.seq))continue;
   FMemory::Memcpy(&Batch,&P,N);Fresh=true;
  }
  return Fresh;
 }
 void Reset(){
  Solver.Reset();Previous.Reset();Last={};LastTime=0.;
  Sent=Committed=Native=Unknown=0;
 }
 static FString Info(const AshenProp::Header& H,const AshenProp::Sample& P){
  return FString::Printf(TEXT("run=%u gen=%u map=%u seq=%u id=%u serial=%u lease=%u model=%08x kg=%.2f mode=%u ack=%u xyz=%.3f,%.3f,%.3f speed_cm_s=%.2f"),
   H.run,H.generation,H.map,H.seq,P.key.id,P.key.serial,P.key.lease,P.key.model,P.mass,P.mode,P.ack,
   P.pos.x,P.pos.y,P.pos.z,2.54*FMath::Sqrt(AshenProp::d2(P.velocity,{})));
 }
public:
 bool IsOn()const{return Socket!=nullptr;}
 void Open(TFunctionRef<void(const FString&)> Note){
  if(FPlatformMisc::GetEnvironmentVariable(TEXT("RB_UE_PROPS"))!=TEXT("1")||!FPhysData::Enabled())return;
  Socket=FUdpSocketBuilder(TEXT("Ashen-F7")).AsNonBlocking().WithReceiveBufferSize(512*1024)
   .BoundToEndpoint(FIPv4Endpoint(FIPv4Address::InternalLoopback,AshenProp::UEPort)).Build();
  if(!Socket){Note(TEXT("F7 disabled bind failed"));return;}
  Peer=FIPv4Endpoint(FIPv4Address::InternalLoopback,AshenProp::SourcePort).ToInternetAddr();
  From=ISocketSubsystem::Get(PLATFORM_SOCKETSUBSYSTEM)->CreateInternetAddr();
  Note(TEXT("F7 enabled F8=report only"));
 }
 void Close(){
  if(Socket)ISocketSubsystem::Get(PLATFORM_SOCKETSUBSYSTEM)->DestroySocket(Socket);
  Socket=nullptr;LoadedMap=MAX_uint32;Reset();
 }
 void Tick(APlayerController* PC,FEntities& Entities,const FString& Base,uint32 Map,uint32 Gen,bool Active,
           TFunctionRef<void(const FString&)> Note){
  if(!Socket)return;
  const double Now=FPlatformTime::Seconds();
  const bool Key=PC&&PC->IsInputKeyDown(EKeys::F8),Pressed=Key&&!Down;
  Down=Key;
  AshenProp::States Batch;
  const bool Fresh=Receive(Map,Batch);
  if(!PC||!Active||Generation!=Gen||!Gen){
   if(LastTime||Generation!=Gen)Reset();
   Generation=Gen;return;
  }
  if(Map!=LoadedMap){
   LoadedMap=Map;
   const int32 Count=Solver.Load(Base,Map);
   Note(FString::Printf(TEXT("F7 Chaos map=%u shapes=%d"),Map,Count));
  }
  if(LastTime&&Now-LastTime>=.001*AshenProp::TimeoutMs){Solver.Reset();Previous.Reset();LastTime=0.;}
  if(Fresh){
   const auto& H=Batch.h;
   if(H.run!=Last.run||H.generation!=Last.generation)Reset();
   LastTime=Now;Last=H;
   // A resting prop may only appear every 250 ms. Keep its own frame
   // number, never label a broken/disappeared object with a newer sequence.
   for(auto It=Previous.CreateIterator();It;++It)
    if(AshenProp::expired(H.ms,It.Value().Frame.ms))It.RemoveCurrent();
   AshenProp::Commands Out;
   Solver.Solve(Entities,Map,Batch,Out);
   for(uint32 I=0;I<H.count;++I){
    const auto& P=Batch.data[I];
    if(!AshenProp::valid(P))continue;
    const auto* Seen=Previous.Find(P.key.id);
    const auto* Old=Seen?&Seen->Value:nullptr;
    const bool Same=Old&&AshenProp::same(Old->key,P.key);
    if(P.ack&&(!Same||Old->ack!=P.ack)){
     ++Committed;
     if(!Same||!Old->ack)Note(TEXT("F7 accepted ")+Info(H,P));
    }
    if(Same&&P.mode!=Old->mode&&!AshenProp::moving(P))Note(TEXT("F7 Source ")+Info(H,P));
    if(P.mode==AshenProp::Held&&(!Same||Old->mode!=P.mode))Note(TEXT("F7 held ")+Info(H,P));
    if((!Same||!AshenProp::moving(*Old))&&AshenProp::moving(P))Note(TEXT("F7 moving ")+Info(H,P));
    const FName Model=Solver.Model(P.key.model);
    if(Model.IsNone())++Unknown;
    else if(P.mode!=AshenProp::Asleep||Same){
     const uint16 Id=uint16(P.key.id|((P.key.serial&7u)<<11));
     const bool Direct=P.mode==AshenProp::Held||(Same&&P.ack&&P.ack!=Old->ack);
     const bool Bound=Entities.PropSample(Map,Gen,Id,Model,FPropChaos::Pose(P),
       FWorldCollision::Local({P.velocity.x,P.velocity.y,P.velocity.z}),Direct);
     if(Direct&&(!Same||Old->mode!=P.mode||(!Old->ack&&P.ack)))
      Note(FString::Printf(TEXT("F7 mesh id=%u bound=%d"),P.key.id,int32(Bound)));
    }
    Previous.Add(P.key.id,FSeen{H,P});
    if(!AshenProp::moving(P))++Native;
   }
   int32 Bytes=0;
   if(Out.h.count&&Socket->SendTo(reinterpret_cast<const uint8*>(&Out),Out.bytes(),Bytes,*Peer)&&
      Bytes==int32(Out.bytes()))Sent+=Out.h.count;
  }
  if(Pressed){
   Note(FString::Printf(TEXT("F7 report generation=%u sent=%u confirmed=%u native=%u unknown=%u"),Gen,Sent,Committed,Native,Unknown));
   for(const auto& Pair:Previous)Note(TEXT("F7 last ")+Info(Pair.Value.Frame,Pair.Value.Value));
  }
 }
};
}
