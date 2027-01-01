#pragma once
// Local little-endian UDP. A complete batch replaces the last batch. One
// server clock and ticket, independent identity/ownership for every body.
// No pointers, no UE/AR04 clock assumptions. Version 1 fails closed.
namespace AshenProp {
constexpr unsigned State=0x32535052u,Command=0x32435052u; // RPS2, RPC2
constexpr unsigned SourcePort=28033,UEPort=28034,Capacity=32;
constexpr unsigned TimeoutMs=400,CommandMs=80;
enum : unsigned { Air=1,Slide=2,Contact=3,Asleep=4,Held=5,Settling=6 };
struct V {float x,y,z;};
struct Header {unsigned tag,run,generation,map,seq,ms,count;};
struct Key {unsigned id,serial,handle,lease,model;};
struct Sample {
 Key key;
 unsigned ack,mode;
 float mass; // vf14 after release, includes massScale
 V pos,rot,velocity,spin; // Source origin, pitch/yaw/roll, units/s, local degrees/s
};
struct Target {V pos,rot,velocity,spin;};
struct Request {
 Key key;
 Target step[2]; // one or two server substeps (sv_alternateticks), NEVER additive
};
template<class T> struct Batch {
 Header h;
 T data[Capacity];
 unsigned bytes()const{return sizeof h+h.count*sizeof(T);}
 bool validSize(unsigned size,unsigned tag)const{
  return size>=sizeof h&&h.tag==tag&&h.run&&h.generation&&h.count&&h.count<=Capacity&&size==bytes();
 }
};
using States=Batch<Sample>;
using Commands=Batch<Request>;
static_assert(sizeof(Header)==28&&sizeof(Sample)==80&&sizeof(Request)==116);
static_assert(sizeof(States)==2588&&sizeof(Commands)==3740);
inline bool newer(unsigned a,unsigned b){return a!=b&&a-b<0x80000000u;}
inline bool expired(unsigned now,unsigned then){return now-then>=TimeoutMs;}
inline bool same(const Key& a,const Key& b){
 return a.id==b.id&&a.serial==b.serial&&a.handle==b.handle&&a.lease==b.lease&&a.model==b.model;
}
inline bool reply(const Header& cmd,const Header& issued,unsigned now){
 return issued.count&&cmd.tag==Command&&cmd.run==issued.run&&cmd.generation==issued.generation&&
  cmd.map==issued.map&&cmd.seq==issued.seq&&cmd.ms==issued.ms&&now-issued.ms<CommandMs;
}
inline bool bounded(float x,float limit){
 // Reject NaN/Inf even in the UE build with fast floating-point optimisations.
 return (__builtin_bit_cast(unsigned,x)&0x7fffffffu)<=__builtin_bit_cast(unsigned,limit);
}
inline bool valid(V v,float limit){return bounded(v.x,limit)&&bounded(v.y,limit)&&bounded(v.z,limit);}
inline float d2(V a,V b){
 const float x=a.x-b.x,y=a.y-b.y,z=a.z-b.z;
 return x*x+y*y+z*z;
}
inline bool valid(const Sample& p){
 return p.key.lease&&p.key.model&&p.key.id>1&&p.key.id<2048&&(p.key.handle&4095)==p.key.id&&
  p.mode>=Air&&p.mode<=Settling&&bounded(p.mass,50000)&&p.mass>=.1f&&
  valid(p.pos,65536)&&valid(p.rot,720)&&valid(p.velocity,4096)&&valid(p.spin,4096);
}
inline bool moving(const Sample& p){return p.mode==Air||p.mode==Slide||p.mode==Settling;}
// The server has swept this interval with collisions enabled. Source owns
// pickup, character hits, scripted impulses, sleep and all break callbacks.
// Choose the Chaos endpoint for its one or two 15 ms ticks, never add a
// second impulse. A stale prediction must not undo a new kick or a stop.
inline bool withinTurn(float a,float b,float limit){
 const float d=a-b;
 return bounded(d,limit)||bounded(d+360,limit)||bounded(d-360,limit);
}
inline const Target* match(const Request& r,const Sample& start,const Sample& actual,unsigned ticks){
 if(ticks<1||ticks>2||!same(r.key,start.key)||!same(r.key,actual.key)||!moving(start)||
    !moving(actual)||actual.mode==Settling||!valid(start)||!valid(actual)||start.mass!=actual.mass)return nullptr;
 const float before=d2(start.velocity,{}),after=d2(actual.velocity,{});
 if(after>before*1.35f+60*60||d2(actual.spin,{})>d2(start.spin,{})*1.6f+260*260)return nullptr;
 const auto& t=r.step[ticks-1];
 if(!valid(t.pos,65536)||!valid(t.rot,720)||!valid(t.velocity,4096)||!valid(t.spin,4096))return nullptr;
 const float err=d2(t.pos,actual.pos),dv=d2(t.velocity,actual.velocity);
 // A bounded correction, including pitch/roll and sliding. Permit a
 // resolved rebound, but never reverse a native impact or restart sleep.
 if(err>8*8||d2(t.pos,start.pos)>.0016f*before+10*10||
    d2(t.velocity,{})>before*1.6f+90*90||d2(t.spin,{})>d2(start.spin,{})*2+450*450||
    (after>35*35&&dv>after+d2(t.velocity,{})+35*35)||
    (before>60*60&&after<9*9&&d2(t.velocity,{})>25*25)||
    (actual.mode==Slide&&bounded(actual.velocity.z,2.f)&&t.pos.z<actual.pos.z-1.f))return nullptr;
 // Avoid an abrupt turn; also accept the equivalent Euler representation
 // of a rolling barrel crossing the pitch singularity.
 const V a=actual.rot,b=t.rot;
 const bool close=withinTurn(a.x,b.x,35)&&withinTurn(a.y,b.y,35)&&withinTurn(a.z,b.z,35);
 const bool flipped=withinTurn(180-a.x,b.x,35)&&withinTurn(a.y+180,b.y,35)&&withinTurn(a.z+180,b.z,35);
 return close||flipped?&t:nullptr;
}
}
