// MVS1 adapters and movement policy. No UE globals or network calls.
#pragma once
#include "AshenMoveCore.h"
#include "../../../Bridge/move_objects.h"

namespace AshenMotion {
using Packet=AshenMove::Step;
inline Vec unpack(AshenMove::V p){return {p.x,p.y,p.z};}
inline AshenMove::V pack(Vec p){return {float(p.x),float(p.y),float(p.z)};}
inline bool grounded(const AshenMove::Body& b){return (b.flags&AshenMove::OnGround)!=0;}
inline bool ducked(const AshenMove::Body& b){return (b.flags&AshenMove::Ducking)||(b.duck&AshenMove::Ducked);}
inline bool identity(const Packet& a,const Packet& b){
 return a.run==b.run&&a.generation==b.generation&&a.map==b.map&&a.serial==b.serial;
}
inline bool newerPacket(const Packet& p,const Packet& last){
 if(!AshenMove::valid(p)||p.mode>AshenMove::UELeads||!p.seq)return false;
 if(!last.run)return true;
 if(p.run!=last.run)return AshenMove::newer(p.run,last.run);
 if(p.generation!=last.generation)return AshenMove::newer(p.generation,last.generation);
 if(p.map!=last.map||!AshenMove::newer(p.seq,last.seq)||AshenMove::newer(last.ms,p.ms))return false;
 if(p.serial!=last.serial)return true; // new player, a fresh chain
 if(p.jumps!=last.jumps)return AshenMove::newer(p.jumps,last.jumps);
 return !p.count||!last.command||AshenMove::newer(p.command,last.command);
}
inline bool continuous(const Packet& p,const Packet& last){
 return identity(p,last)&&p.jumps==last.jumps&&p.seq-last.seq==1&&
        p.command-last.command==p.inputs&&p.tick-last.tick==p.inputs&&!AshenMove::expired(p.ms,last.ms);
}
inline bool ordinary(const AshenMove::Body& b){
 using namespace AshenMove;
 return b.moveType==2&&b.water==0&&!(b.flags&(WaterJump|OnTrain|Frozen|AtControls))&&
        !(b.duck&~(Ducked|DuckMoving|DuckJumping))&&b.friction>=0&&
        distance2(b.base,{})==0;
}
// Both ends must agree. State numbers: kod-enumy.json, PlayerCombatMove.
// Only ordinary locomotion, with empty hands, a weapon idle, a regular sword
// swing or bow shot, sprint or jump. No parallel action, finisher or grab.
inline bool comparable(const Packet& p){
 if(p.reason||!(p.flags&AshenMove::Simulating)||!(p.flags&AshenMove::HasResult)||
    (p.flags&AshenMove::Displaced)||!p.inputs||p.inputs!=p.count||p.inputs>AshenMove::MaxInputs||
    p.parallel||!ordinary(p.before)||!ordinary(p.after)||
    p.limit<=0||p.clientLimit<0||p.gravity<0||p.dt<=0||p.lagged<=0||p.dt*p.lagged>.1||
    std::abs(p.stepSize-Rise)>.01)return false;
 const int m=p.move;
 if(!(m==0||m==90||m==164||(m>=142&&m<=153)||(m>=224&&m<=242)||(m>=245&&m<=254)||
      m==267||m==268||(m>=385&&m<=388)))return false;
 for(unsigned i=0;i<p.inputs;++i){
  const auto& c=p.input[i];
  if(!c.command||p.command-c.command!=p.inputs-1-i)return false;
 }
 return true;
}
struct Estimate {
 State end;
 Vec path[AshenMove::MaxInputs+1]{};
 double cm=0,speed=0;
 bool blocked=false,entity=false,overlap=false,mapOnly=false;
};
template<class Sweep>
Estimate simulate(const Packet& p,double jumpLeft,const State* previous,Sweep&& sweep,double nextAccel=10.,bool shadow=false,const float* measured=nullptr){
 Estimate out;
 State& s=out.end;
 s={unpack(p.before.pos),unpack(p.before.velocity),grounded(p.before),ducked(p.before),jumpLeft};
 s.nextAccel=nextAccel;
 // A deep overlap at the measured start invalidates the static snapshot
 // of moving objects. Keep the error against the map, but forbid a reply.
 const Hit start=shadow?sweep(s.pos,s.pos,Hull{s.duck}):Hit{};
 out.mapOnly=start.entity&&start.depth>1.;
 out.entity=out.overlap=out.mapOnly;
 if(previous){
  // The accepted pose was for the preceding command, never replay its input.
  // Bleed a small residual back over several packets, before sweeping.
  s.pos=previous->pos+(s.pos-previous->pos)*.25;
  s.velocity=previous->velocity+(s.velocity-previous->velocity)*.25;
 }
 out.path[0]=s.pos;
 Input c;
 c.dt=double(p.dt)*p.lagged;
 c.gravity=600.*(p.gravity>0?p.gravity:1.);
 c.jumpMod=(p.flags&AshenMove::StoneSkin)?.35:.7;
 c.limit=p.clientLimit>0?std::min(p.limit,p.clientLimit):p.limit;
 c.friction=p.before.friction;
 c.base=unpack(p.before.base);
 c.oldButtons=p.oldButtons;
 for(unsigned i=0;i<p.inputs;++i){
  const auto& row=p.input[i];
  c.verifySupport=!i&&!(p.before.ground&4095u);
  // Crawl released under a ceiling before stepping off a ledge (seq 20037).
  c.standAtFeet=ducked(p.before)&&(p.before.duck&AshenMove::DuckJumping)&&
                p.before.duckMs>0&&!(p.oldButtons&DuckButton);
  // The timer gates a new press, never the active jump hold.
  c.jumpLocked=p.before.jumpMs>1000.*c.dt*(i+1)+.001;
  c.buttons=row.buttons;c.yaw=row.view.y;
  c.forward=row.wish.x;c.side=row.wish.y;c.vertical=row.wish.z;
  // MVO1 carries +0x216c per command. For older MVS1 only, paired commands
  // in the recording give 1.5, 1.8, 2.1, ... at 15 ms (limit 10/s).
  constexpr unsigned moveKeys=AshenMove::Forward|AshenMove::Back|AshenMove::MoveLeft|AshenMove::MoveRight;
  if(s.ground&&s.velocity.xy2()<1.e-6&&!(c.oldButtons&moveKeys))s.nextAccel=1.5;
  if(measured)s.nextAccel=measured[i];
  c.accel=s.nextAccel;
  if(c.forward||c.side||s.velocity.xy2()>=1.e-6)s.nextAccel=std::min(10.,s.nextAccel+20.*c.dt);
  const auto result=step(s,c,[&](Vec from,Vec to,Hull hull){
   hull.worldOnly=out.mapOnly;
   const Hit h=sweep(from,to,hull);
   out.entity|=h.entity; // includes a rejected stair or crouch sweep
   return h;
  });
  out.path[i+1]=s.pos;
  out.blocked|=result.blocked;out.entity|=result.entity;out.overlap|=result.recovered;
  if(out.blocked)break;
  if(result.landed)c.friction=p.after.friction;
  else if(!s.ground&&s.velocity.z>0)c.friction=.25;
  c.oldButtons=c.buttons;c.base.z=0;
 }
 out.cm=(s.pos-unpack(p.resultPos)).length()*2.54;
 out.speed=(s.velocity-unpack(p.resultVelocity)).length();
 return out;
}
inline const char* unsafe(const Packet& p,const Estimate& e){
 if(!(p.flags&AshenMove::ExactBefore))return "no-start";
 if(!AshenMove::leadState(p.move,p.parallel))return "action";
 if((grounded(p.before)&&(p.before.ground&4095u))||(grounded(p.after)&&(p.after.ground&4095u)))return "support";
 for(unsigned i=0;i<p.inputs;++i)if(p.tick-p.input[i].tick!=p.inputs-1-i)return "tick";
 if(e.blocked||e.overlap)return "overlap";
 if(e.cm>5.)return "position>5cm";
 if(e.entity)return "entity";
 if(e.end.ground!=grounded(p.after)||e.end.duck!=ducked(p.after))return "hull";
 if(e.speed>40.)return "velocity";
 return nullptr;
}
inline AshenMove::Command reply(const Packet& p,unsigned order,const State* s){
 using namespace AshenMove;
 Command c{};
 c.tag=CommandTag;c.size=sizeof c;c.run=p.run;c.generation=p.generation;c.map=p.map;
 c.seq=p.seq;c.ms=p.ms;c.command=p.command;c.order=order;c.jumps=p.jumps;
 if(s){
  c.flags=Lead;if(s->ground)c.flags|=Grounded;if(s->duck)c.flags|=Crouched;
  c.pos=pack(s->pos);c.velocity=pack(s->velocity);
 }else c.flags=Release;
 return c;
}
} // namespace AshenMotion
