#pragma once
// F11: player movement between Source and UE (Runs/fiz-ruch/KONTRAKT.md).
// Localhost datagrams of a fixed size, little-endian, IEEE f32. All lengths and
// speeds are Source units; angles are pitch/yaw/roll in degrees; times are ms or
// seconds as named. Self-contained: no engine headers, no <cstdint>, no CRT.
// The same Step is the record of move.bin (after one LogHeader).
//
// The game runs the player's commands in PAIRS every other server tick (measured:
// 0, 2, 0, 2...), dt each. A Step is sent after ticks that ran commands and carries
// all of them, oldest first: start from `before`, run input[0..count-1], compare
// with result/after. There is no state between the two commands of a pair.
//
// Source owns run, generation (ServerActivate, also a load of the same map),
// map (row of maps.h) and seq. UE answers a Step with its seq and ms.
namespace AshenMove {
constexpr unsigned StepTag=0x3153564du,CommandTag=0x3143564du,LogTag=0x314c564du; // MVS1, MVC1, MVL1
constexpr unsigned SourcePort=28035,UEPort=28036,LogPort=28037; // LogPort: move_record.py writes move.bin
constexpr unsigned TimeoutMs=100;
struct V {float x,y,z;};

// Player buttons in Input::buttons / Step::oldButtons (the Source IN_ bits).
enum : unsigned { Attack=1,Jump=2,Duck=4,Forward=8,Back=0x10,Use=0x20,MoveLeft=0x200,MoveRight=0x400 };
// Body::flags, the game's own m_fFlags.
enum : unsigned { OnGround=1,Ducking=2,WaterJump=4,OnTrain=8,Frozen=0x20,AtControls=0x40 };
// Body::duck
enum : unsigned { Ducked=1,DuckMoving=2,DuckJumping=4 };

// Step::flags
enum : unsigned {
 // Body `before` was read inside the step. Without it `before` is the `after`
 // of the previous sample: the same numbers unless something outside the
 // movement (trigger, teleport, script) changed the player in between.
 ExactBefore=1,
 // `result` was read and belongs to this player's last processed command.
 HasResult=2,
 Sprinting=4,MegaSprinting=8,StoneSkin=0x10,
 Simulating=0x20, // the server advanced the world in this sample
 // The position after the step is not where the movement left the player.
 Displaced=0x40
};
// Step::reason: why UE must not lead. Zero means an allowed state. It is a list
// of allowed states: whatever the plugin does not recognise ends in UnknownState.
enum : unsigned {
 NotAlive=1,UnknownState=2,BadMoveType=4,InWater=8,Held=0x10,           // Held: parent, vehicle, constraint, view entity
 FrozenPlayer=0x20,MovingGround=0x40,Pushed=0x80,Teleported=0x100,      // Pushed: base velocity (trigger_push, conveyor)
 Gap=0x200,Paused=0x400,NoData=0x800,Disabled=0x1000,                   // Gap: commands missing between two samples
 Lost=0x2000,Refused=0x4000,Mismatch=0x8000                             // no answer 100 ms; command out of bounds; the game moved the player elsewhere
};
// Step::mode: who placed the player in this sample.
enum : unsigned { SourceLeads=0,UELeads=1 };
// Command::flags. Exactly one of Lead and Release.
enum : unsigned { Lead=1,Release=2,Grounded=4,Crouched=8 };

struct Body {
 V pos,velocity,base;  // feet; abs velocity; base velocity (moving ground, push)
 V eye;                // view offset from pos
 float friction;       // surface friction (1 on ordinary ground, 0.25 right after leaving it)
 float fall;           // recorded fall speed, positive down
 float duckMs,duckJumpMs,jumpMs; // countdown timers of the game, ms
 unsigned flags,duck,ground,moveType,water; // ground: entity handle, ~0 in the air
};
struct Input {
 unsigned command,tick,buttons;
 V wish;               // requested forward, side, up (raw, before the speed limit)
 V view;               // pitch -180..180, yaw, roll
};
constexpr unsigned MaxInputs=4;
struct Step {
 unsigned tag,size,run,generation,map,seq,ms;
 unsigned count;       // commands run since the previous sample (2 is normal); above MaxInputs or not found: reason Gap
 unsigned command,tick,serial,flags; // last command run, its tick
 float time,dt;        // server clock, length of ONE command, seconds
 unsigned oldButtons;  // buttons before input[0]
 unsigned inputs;      // valid rows of input[], equals count unless Gap
 float limit,clientLimit; // speed limits of the step
 float gravity,lagged; // player's gravity scale (0 means 1), movement time scale
 float stepSize;       // 18 on ordinary ground
 int move,parallel;    // m_PlayerCombatMove (+20f8), ...Parallel (+2100)
 unsigned reason,mode;
 unsigned jumps;       // counter of teleports and other position jumps in this generation
 unsigned ack;         // seq of the last accepted Command, 0 when none
 V resultPos,resultVelocity; // straight from the movement, before triggers
 Body before,after;    // before input[0]; after input[count-1] and the triggers
 Input input[MaxInputs];
 unsigned cycles,clock; // cost of the previous sample in CPU cycles; cycle counter >> 10 (move_log.py turns both into ms)
};
struct Command {
 unsigned tag,size,run,generation,map;
 unsigned seq,ms;      // copied from the newest Step that UE has processed
 unsigned command;     // number of the last player command included in the position
 unsigned order;       // +1 with every datagram of UE; the newest wins
 unsigned jumps;       // copied from the Step: a teleport makes older answers useless
 unsigned flags;
 V pos,velocity;
};
struct LogHeader {unsigned tag,size,step,run;}; // size of this header, size of a Step
static_assert(sizeof(V)==12&&sizeof(Body)==88&&sizeof(Input)==36&&sizeof(Step)==460&&sizeof(Command)==68&&sizeof(LogHeader)==16,"move_wire layout");
static_assert(__builtin_offsetof(Step,limit)==64&&__builtin_offsetof(Step,move)==84&&__builtin_offsetof(Step,resultPos)==108&&
 __builtin_offsetof(Step,before)==132&&__builtin_offsetof(Step,after)==220&&__builtin_offsetof(Step,input)==308,"move_wire offsets");

inline bool newer(unsigned a,unsigned b){return a!=b&&a-b<0x80000000u;}
inline bool expired(unsigned now,unsigned then){return now-then>=TimeoutMs;}
// Integer comparison: also rejects NaN and Inf under fast floating point.
inline bool bounded(float x,float limit){
 return (__builtin_bit_cast(unsigned,x)&0x7fffffffu)<=__builtin_bit_cast(unsigned,limit);
}
inline bool bounded(V v,float limit){return bounded(v.x,limit)&&bounded(v.y,limit)&&bounded(v.z,limit);}
inline float distance2(V a,V b){
 const float x=a.x-b.x,y=a.y-b.y,z=a.z-b.z;
 return x*x+y*y+z*z;
}
inline bool valid(const Body& b){
 return bounded(b.pos,65536)&&bounded(b.velocity,25000)&&bounded(b.base,25000)&&bounded(b.eye,256)&&
  bounded(b.friction,16)&&bounded(b.fall,25000)&&bounded(b.duckMs,1e6f)&&bounded(b.duckJumpMs,1e6f)&&bounded(b.jumpMs,1e6f);
}
inline bool valid(const Step& s){
 if(s.inputs>MaxInputs)return false;
 for(unsigned i=0;i<s.inputs;++i)if(!bounded(s.input[i].wish,10000)||!bounded(s.input[i].view,3600))return false;
 return s.tag==StepTag&&s.size==sizeof(Step)&&s.run&&s.generation&&bounded(s.time,1e7f)&&bounded(s.dt,1)&&bounded(s.limit,10000)&&bounded(s.clientLimit,10000)&&
  bounded(s.gravity,100)&&bounded(s.lagged,100)&&bounded(s.stepSize,256)&&
  bounded(s.resultPos,65536)&&bounded(s.resultVelocity,25000)&&valid(s.before)&&valid(s.after);
}
inline bool valid(const Command& c){
 const unsigned who=c.flags&(Lead|Release);
 return c.tag==CommandTag&&c.size==sizeof(Command)&&c.run&&c.generation&&!(c.flags&~15u)&&
  (who==Lead||who==Release)&&bounded(c.pos,65536)&&bounded(c.velocity,4096);
}
}
