// MVO1 is an optional suffix of MVS1. One datagram binds one complete local
// snapshot to its command group. move.bin stays byte-compatible with MVS1.
#pragma once
#include "move_wire.h"
namespace AshenMove {
constexpr unsigned ObjectsTag=0x314f564du,MaxObjects=96;
enum : unsigned { Observing=1,Scanned=2,Partial=4,MeasuredAccel=8 };
enum : unsigned { Solid=1,Npc=2,Moving=4,AxisAligned=8 };
// Shared policy for the UE offer and the last check immediately before a
// correction. Unsupported attacks can inject velocity between the commands.
inline bool leadState(int m,int parallel){
 return !parallel&&(m==0||m==90||m==164||(m>=142&&m<=145)||(m>=224&&m<=227)||
                   m==267||m==268||(m>=385&&m<=388));
}
struct Object {
 unsigned id,serial,model,kind,flags; // model and class: lower-case FNV-1a, incl. *N
 V pos,angles,lo,hi;                  // RB01 pose and local collision bounds
};
struct Objects {
 unsigned tag,seq,count,features,accelCount,sendCycles,sampleCycles,observerCycles;
 float accel[MaxInputs];
 Object rows[MaxObjects];
};
struct Frame {Step step;Objects objects;};
constexpr unsigned ObjectHead=__builtin_offsetof(Objects,rows);
static_assert(sizeof(Object)==68&&ObjectHead==48&&sizeof(Frame)==sizeof(Step)+sizeof(Objects));
inline unsigned bytes(const Objects& o){return sizeof(Step)+ObjectHead+sizeof(Object)*o.count;}
inline bool validObjects(const Step& s,const Objects& o,unsigned n){
 if(o.tag!=ObjectsTag||o.seq!=s.seq||o.count>MaxObjects||bytes(o)!=n||
    o.accelCount>MaxInputs||(o.features&~15u)||
    ((o.features&MeasuredAccel)&&(!(s.flags&ExactBefore)||!s.inputs||o.accelCount!=s.inputs)))return false;
 for(unsigned i=0;i<o.accelCount;++i)
  if(!bounded(o.accel[i],10000)||o.accel[i]<0)return false;
 unsigned prev=1;
 for(unsigned i=0;i<o.count;++i){
  const auto& a=o.rows[i];
  if(a.id<=prev||a.id>=2048||a.flags&~15u||!bounded(a.pos,65536)||!bounded(a.angles,36000)||
     !bounded(a.lo,65536)||!bounded(a.hi,65536)||a.lo.x>a.hi.x||a.lo.y>a.hi.y||a.lo.z>a.hi.z)return false;
  prev=a.id;
 }
 return true;
}
} // namespace AshenMove
