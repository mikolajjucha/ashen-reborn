// F11: the player's commands and movement state (Runs/fiz-ruch/KONTRAKT.md).
// RB_MOVE_LOG and plain shadow only read snapshots. RB_MOVE_EXACT=1 in
// manual shadow observes the same callback as 2, without writing any move.
// Only RB_UE_MOVE=2 lets UE correct where
// the next pair of commands starts from. No file I/O here: move_record.py
// receives the same datagrams and writes move.bin.
// server.dll 456c6393, addresses S 2xxxxxxx as in Docs/Oryginal. Included after
// prop_link.h (bind, recvfrom, image).
#pragma once
#include "move_capture.h"
namespace AshenMove {
// States in which the player simply walks, runs, crouches, jumps or falls while
// the hands do something (Docs/Oryginal/tabele/kod-enumy.json). Everything that is
// not listed here belongs to Source: kicks, rushes, falling attacks, fatalities,
// grabs, ladders, ropes, mantling, long falls, scenes, telekinesis flight, Xana.
static bool allowedState(int s){
 static constexpr short rows[][2]={{0,0},
  {87,110},{113,117},{120,124},            // staff: idle, swings, parry
  {142,153},                               // bow
  {161,192},{195,199},                     // daggers
  {224,242},{245,254},{267,268},           // sword, sprint
  {293,316},{322,349},                     // magic, telekinesis without flight, take and throw
  {385,388}};                              // jump
 for(auto& r:rows)if(s>=r[0]&&s<=r[1])return true;
 return false;
}
static constexpr U First=0x200,Last=0x2a00;      // the part of the player that is read
static constexpr U CommandSize=0xbc,ContextSize=0x1618;
struct Globals {float real;int frames;float absolute,now,frame;int clients,tick;float interval;};
static_assert(sizeof(Globals)==0x20);
// CUserCmd, S 2242fd00 (copy) and S 224549d0 (SetupMove).
struct UserCommand {U vt,number,tick;V view;float forward,side,other,up;U buttons;};
static_assert(sizeof(UserCommand)==0x2c);
// CMoveData, S 224549d0 and S 22454de0.
struct MoveData {
 U first,player,impulse;V view,absolute;U buttons,oldButtons;
 V wish;float limit,clientLimit;V velocity;char gap[0x98-0x4c];V pos;
};
static_assert(__builtin_offsetof(MoveData,limit)==0x38&&__builtin_offsetof(MoveData,velocity)==0x40&&
 __builtin_offsetof(MoveData,pos)==0x98);
static V add(V a,V b){return {a.x+b.x,a.y+b.y,a.z+b.z};}
static V sub(V a,V b){return {a.x-b.x,a.y-b.y,a.z-b.z};}
static bool air(U handle){return handle==~0u;}
static struct Link {
 bool enabled,logging,abi,valid;
 U mode,fd,server,run,generation,map,seq,cost;
 const Globals* globals;
 MoveData* data;
 char block[Last-First];
 struct Local {unsigned char follow,lowered,mega,walking;char aim[16];U ladder;} local; // DT_HL2Local +0x14..+0x2c
 static_assert(sizeof(Local)==0x18&&__builtin_offsetof(Local,ladder)==0x14);
 // The previous tick.
 Body prev;
 Entity* player;
 U serial,command,oldButtons,lastReason,jumps,stateBefore;
 UserCommand ring[16];
 Frame packet;
 bool pending,observe,objects;
 U accelCount,observerCycles;
 float accel[MaxInputs];
 // Mode 2.
 struct Table {U rtti,methods[37];} table;
 struct Row {U seq,ms,command,jumps,writes;V pos,velocity,total;} history[8];
 V total;
 Body start;
 U startButtons;
 U writes,ack,order,accepted,quiet,extra;
 bool leading,corrected,fresh,exactStart,hooked,resting,wrote;
 V seeded;
 const Edict* list;
 unsigned char peer[16];

 template<class T> const T& at(U offset)const{return *(const T*)(block+offset-First);}
 void open(){
  char v[4];
  logging=!(GetEnvironmentVariableA("RB_MOVE_LOG",v,sizeof v)==1&&*v=='0');
  mode=GetEnvironmentVariableA("RB_UE_MOVE",v,sizeof v)==1&&(*v=='1'||*v=='2')?U(*v-'0'):0;
  const bool manual=GetEnvironmentVariableA("RB_MANUAL_L00",v,sizeof v)==1&&*v=='1';
  objects=mode&&!(GetEnvironmentVariableA("RB_MOVE_OBJECTS",v,sizeof v)==1&&*v=='0');
  const int exactMode=GetEnvironmentVariableA("RB_MOVE_EXACT",v,sizeof v)==1?*v:0;
  if(mode==2&&(!manual||!objects||exactMode=='0'))mode=1;
  observe=manual&&(mode==2||(mode==1&&exactMode=='1'));
  enabled=false;
  if(!logging&&!mode)return;
  fd=socket(2,2,17);if(fd==~0u)return;
  const unsigned char local[16]={2,0,SourcePort>>8,SourcePort&255,127,0,0,1};
  U on=1;
  if(ioctlsocket(fd,0x8004667e,&on)){closesocket(fd);return;}
  for(int i=0;i<16;++i)peer[i]=local[i];
  if(mode&&bind(fd,peer,16))mode=1;             // without the port UE cannot answer
  run=GetTickCount()|1u;generation=seq=cost=0;
  abi=hooked=false;enabled=true;reset();
 }
 void reset(){
  valid=leading=corrected=fresh=exactStart=resting=wrote=pending=false;list=nullptr;
  accelCount=observerCycles=0;captureObjects.clear();
  lastReason=stateBefore=extra=jumps=ack=order=writes=accepted=quiet=0;total={0,0,0};
  for(auto& c:ring)c.number=0;
  for(auto& h:history)h.seq=0;
 }
 template<class T> bool image(U rva,T& out)const{return copyBytes((const char*)server+rva,&out,sizeof out);}
 // The one supported build: image, the movement object behind S 2277bf64, its
 // table and the only place that calls it (S 22455b9b..22455bab).
 bool supported(){
  const char* dll=GetModuleHandleA("server.dll");
  if(!AshenProp::image(dll,0x456c6393,0x94e000))return false;
  server=U(dll);
  U object,vt,method;
  struct __attribute__((packed)) {unsigned short a;U data;unsigned short b;U game;unsigned char rest[7];} site;
  if(!image(0x77bf64,object)||object!=server+0x8128c0||!image(0x8128c0,vt)||
     (vt!=server+0x61bec4&&vt!=U(table.methods))||
     !image(0x61bec8,method)||method!=server+0x3ede90||!image(0x61bee0,method)||method!=server+0x3f5000||
     !image(0x455b9b,site)||site.a!=0x158b||site.data!=server+0x77c020||site.b!=0x0d8b||site.game!=server+0x77bf64||
     site.rest[0]!=0x8b||site.rest[1]!=0x01||site.rest[2]!=0x52||site.rest[3]!=0x56||
     site.rest[4]!=0xff||site.rest[5]!=0x50||site.rest[6]!=0x04)return false;
  return image(0x7e6e9c,globals)&&globals&&image(0x77c020,data)&&data;
 }
 void activate(){
  reset();
  if(!++generation)++generation;
  abi=supported();
  map=0;while(map<sizeof(levels)/sizeof(*levels)&&levels[map].mark!=frame.magic)++map;
  if(observe&&abi)install();
 }
 void close(){
  if(!enabled)return;
  uninstall();closesocket(fd);enabled=false;
 }
 bool read(const Edict& e){
  return copyBytes((const char*)e.ent+First,block,sizeof block)&&copyBytes((const char*)e.ent+0x5814,&local,sizeof local);
 }
 Body body()const{
  Body b;
  const U flags=at<U>(0x32c);
  const bool free=at<U>(0x3e4)==~0u;
  // Dirty absolute values of an unparented entity equal the local ones.
  b.pos=at<V>(free&&(flags&0x800)?0x750:0x6c4);
  b.velocity=at<V>(free&&(flags&0x1000)?0x6d0:0x658);
  b.base=at<V>(0x64c);b.eye=at<V>(0x774);
  b.friction=at<float>(0x29a4);b.fall=at<float>(0x1d24);
  b.duckMs=at<float>(0x1d14);b.duckJumpMs=at<float>(0x1d18);b.jumpMs=at<float>(0x1d1c);
  b.flags=at<U>(0x330);
  b.duck=(at<unsigned char>(0x1d10)?Ducked:0u)|(at<unsigned char>(0x1d11)?DuckMoving:0u)|(at<unsigned char>(0x1d12)?DuckJumping:0u);
  b.ground=at<U>(0x52c);b.moveType=at<U>(0x4f8)&255;b.water=at<U>(0x6a0)&255;
  return b;
 }
 bool still(const Edict* list,U handle)const{
  const U id=handle&4095;
  if(air(handle)||!id)return true;              // air or the world itself
  Edict e;U own,type;V velocity,spin;
  return id<2048&&copyBytes(list+id,&e,sizeof e)&&e.ent&&field(e.ent,0x768,own)&&own==handle&&
   field(e.ent,0x4f8,type)&&((type&255)==0||(type&255)==7)&&field(e.ent,0x658,velocity)&&field(e.ent,0x664,spin)&&
   bounded(velocity,0)&&bounded(spin,0);
 }
 U state(const Edict* list,const Body& b)const{
  U r=0;
  if(at<U>(0x300)||at<unsigned char>(0x1f84))r|=NotAlive;
  if(!allowedState(at<int>(0x20f8))||!allowedState(at<int>(0x2100)))r|=UnknownState;
  if(b.moveType!=2)r|=BadMoveType;
  if(b.water||(b.flags&WaterJump))r|=InWater;
  const U view=at<U>(0x26d0),ladder=local.ladder;
  if(!air(at<U>(0x3e4))||!air(at<U>(0x2270))||!air(at<U>(0x26d4))||!(air(view)||view==at<U>(0x768))||
     !(air(ladder)||!ladder))r|=Held;
  if(b.flags&(Frozen|AtControls))r|=FrozenPlayer;
  if((b.flags&OnTrain)||!still(list,b.ground))r|=MovingGround;
  if(!bounded(b.base,0))r|=Pushed;
  return r;
 }
 void keep(const UserCommand& c){
  // Newest first in memory; the slot is overwritten only by the same or a newer one.
  if(c.number&&c.number<0x7fffffffu)ring[c.number&15]=c;
 }
 void commands(){
  // m_CommandContext: before the tick it holds the commands about to run. The
  // vector keeps its memory (and the plain fields) after S 2242fb50 empties it.
  const char* base=at<const char*>(0x23b0);
  const int room=at<int>(0x23b4),queued=at<int>(0x23bc);
  for(int i=0;i<2&&i<room&&(!i||i<queued)&&base;++i){
   static char rows[4*CommandSize];
   if(!copyBytes(base+i*ContextSize,rows,sizeof rows))return;
   for(int k=3;k>=0;--k){
    const UserCommand& c=*(const UserCommand*)(rows+k*CommandSize);
    // Ignore unrelated numbers: freed memory, an older session.
    if(c.number-command+8<32)keep(c);
   }
  }
 }
 static Input input(const UserCommand& c){
  Input i{c.number,c.tick,c.buttons,{c.forward,c.side,c.up},c.view};
  if(i.view.x>=270&&i.view.x<=360)i.view.x-=360;
  return i;
 }
 void poll(const Edict* list,bool sim){
  const unsigned long long begin=__builtin_ia32_rdtsc();
  sample(list,sim);
  cost=U(__builtin_ia32_rdtsc()-begin);
 }
 void sample(const Edict* world,bool sim){
  list=world;
  if(!abi||!list)return;
  const Edict& e=list[1];
  const char* name=className(e,1);
  if(!name||!exact(name,"player")||!read(e)){valid=leading=false;return;}
  if(e.ent!=player||U(e.serial)!=serial){valid=leading=false;player=e.ent;serial=U(e.serial);}
  const Body now=body();
  const UserCommand last=at<UserCommand>(0x259c);
  if(!AshenMove::valid(now)){valid=leading=false;return;}
  const U own=state(list,now);
  const U count=last.number-command;
  if(!valid||count>1000){                       // first sample, or the numbers started again
   prev=now;command=last.number;oldButtons=last.buttons;stateBefore=own;accelCount=0;
   valid=fresh=true;exactStart=corrected=leading=false;++jumps;commands();
   return;
  }
  keep(last);
  if(count&&count<=MaxInputs)for(U n=command+1;n!=last.number;++n)if(ring[n&15].number!=n){commands();keep(last);break;}
  Globals g;
  if(!copyBytes(globals,&g,sizeof g))return; // the next sample covers this tick too
  Step& s=packet.step;
  s.flags=sim?Simulating:0;
  s.reason=own|stateBefore|extra|(sim?0u:Paused);
  s.inputs=0;
  if(count>MaxInputs)s.reason|=Gap;
  else for(U n=command+1;n!=last.number+1;++n){
   const UserCommand& c=ring[n&15];
   if(c.number!=n){s.reason|=Gap;break;}
   s.input[s.inputs++]=input(c);
  }
  for(U i=s.inputs;i<MaxInputs;++i)s.input[i]={0,0,0,{0,0,0},{0,0,0}};
  s.before=prev;s.after=now;
  s.resultPos=now.pos;s.resultVelocity=now.velocity;s.limit=s.clientLimit=at<float>(0x2664);
  MoveData m;
  if(count&&copyBytes(data,&m,sizeof m)&&m.player==at<U>(0x768)&&bounded(m.pos,65536)&&bounded(m.velocity,25000)&&bounded(m.limit,10000)){
   s.resultPos=m.pos;s.resultVelocity=m.velocity;s.limit=m.limit;s.flags|=HasResult;
  }
  if(count&&exactStart&&count==accelCount){
   s.before=start;s.flags|=ExactBefore;
  }
  // Moved by something else than the movement: between the ticks (no command
  // ran), after the movement (triggers), or too far for the time that passed.
  const float outside=distance2(count?s.resultPos:prev.pos,now.pos);
  if(!bounded(outside,.05f*.05f)){
   s.flags|=Displaced;
   if(!bounded(outside,16.f*16.f)){s.reason|=Teleported;++jumps;}
  }
  if(count){
   const V a=s.before.velocity,b=now.velocity;
   const float fastest=root(a.x*a.x+a.y*a.y+a.z*a.z)+root(b.x*b.x+b.y*b.y+b.z*b.z)+400;
   const float reach=fastest*g.interval*(count<8?count:8)+40;
   if(!bounded(distance2(s.before.pos,now.pos),reach*reach)){s.reason|=Teleported;++jumps;}
  }
  if(at<unsigned char>(0x208c))s.flags|=Sprinting;
  if(local.mega)s.flags|=MegaSprinting;
  if(at<U>(0x218)&0x20)s.flags|=StoneSkin;
  const bool send=count||(s.flags&Displaced)||s.reason!=lastReason;
  if(send){
   const U ms=GetTickCount();
   s.tag=StepTag;s.size=sizeof(Step);s.run=run;s.generation=generation;s.map=map;s.seq=++seq;s.ms=ms;
   s.count=count;s.command=last.number;s.tick=last.tick;s.serial=serial;
   s.time=g.now;s.dt=g.interval;s.oldButtons=(s.flags&ExactBefore)?startButtons:oldButtons;
   s.gravity=at<float>(0x6ac);s.lagged=at<float>(0x2714);s.stepSize=at<float>(0x1d48);
   s.move=at<int>(0x20f8);s.parallel=at<int>(0x2100);
   s.mode=corrected?UELeads:SourceLeads;s.jumps=jumps;s.ack=ack;
   s.cycles=cost;s.clock=U(__builtin_ia32_rdtsc()>>10);
   history[seq&7]={seq,ms,last.number,jumps,writes,now.pos,now.velocity,total};
   if(AshenMove::valid(s)){
    pending=true;
    Objects& o=packet.objects;
    o.tag=ObjectsTag;o.seq=s.seq;o.count=0;o.features=hooked?Observing:0u;
    o.accelCount=0;o.sendCycles=captureObjects.lastSend;o.sampleCycles=captureObjects.previous;
    o.observerCycles=observerCycles;
    for(U i=0;i<MaxInputs;++i)o.accel[i]=0;
    if((s.flags&ExactBefore)&&s.inputs==count&&count<=MaxInputs){
     o.features|=MeasuredAccel;
     for(U i=0;i<count;++i){
      if(!bounded(accel[i],10000)||accel[i]<0){o.features&=~MeasuredAccel;break;}
      o.accel[i]=accel[i];++o.accelCount;
     }
    }
    captureObjects.active=objects&&sim&&s.inputs==count&&(count||(s.flags&Displaced));
   }
   lastReason=s.reason;
   if(count)extra=0;
  }
  if(count){oldButtons=last.buttons;corrected=exactStart=false;accelCount=observerCycles=0;}
  prev=now;command=last.number;stateBefore=own;fresh=true;
  if(at<int>(0x23bc)>0)commands();
 }
 // One send per destination, after RB01's existing scan. The next packet
 // reports this send separately from the sample which actually produced it.
 void flush(bool scanned){
  if(!pending)return;
  pending=false;
  if(captureObjects.active)packet.objects.features|=scanned?Scanned:Partial;
  captureObjects.active=false;
  const U size=mode?bytes(packet.objects):sizeof(Step);
  const unsigned long long begin=__builtin_ia32_rdtsc();
  transmit(UEPort,mode!=0,size);transmit(LogPort,logging,size);
  captureObjects.lastSend=U(__builtin_ia32_rdtsc()-begin);
  captureObjects.previous=cost;
 }
 void transmit(unsigned port,bool on,U size){
  if(!on)return;
  unsigned char to[16]={2,0,(unsigned char)(port>>8),(unsigned char)port,127,0,0,1};
  sendto(fd,(const char*)&packet,size,0,to,16);
 }

 // Mode 2. Source keeps running its own step, so ground, landing, footsteps,
 // triggers and fall damage happen exactly once. UE only corrects the start of
 // the next pair, in CMoveData, before ProcessMovement reads it. No answer, or
 // any doubt: nothing is written and the game goes on from its own position.
 static void __fastcall onMove(void*,void*,Entity*,MoveData*);
 void install(){
  // A private table for this one object (as sound_tap.h); the game's own stays.
  if(hooked||!image(0x61bec0,table))return;
  const U vt=server+0x61bec4;
  for(U m:table.methods)if(m-server<0x1000||m-server>=0x5671ca)return;
  table.methods[1]=U(onMove);
  hooked=U(_InterlockedCompareExchange((volatile long*)(server+0x8128c0),long(table.methods),long(vt)))==vt;
 }
 void uninstall(){
  if(hooked&&U(GetModuleHandleA("server.dll"))==server)
   _InterlockedCompareExchange((volatile long*)(server+0x8128c0),long(server+0x61bec4),long(table.methods));
  hooked=leading=false;
 }
 bool receive(Command& best){
  bool found=false;
  for(int i=0;i<32;++i){
   unsigned char from[16];int n=16;Command c;
   const int size=recvfrom(fd,(char*)&c,sizeof c,0,from,&n);
   if(size<0)break;
   bool local=size==int(sizeof c)&&n==16&&from[2]==(UEPort>>8)&&from[3]==(UEPort&255);
   for(int k=4;local&&k<8;++k)local=from[k]==peer[k];
   if(!local||!AshenMove::valid(c)||c.run!=run||c.generation!=generation||c.map!=map||c.jumps!=jumps||
      (order&&!newer(c.order,order)))continue;
   const Row& h=history[c.seq&7];
   if(h.seq!=c.seq||h.ms!=c.ms||h.command!=c.command||h.jumps!=c.jumps)continue;
   order=c.order;best=c;found=true;
  }
  return found;
 }
 void stop(U why,U now){leading=false;extra|=why;resting=true;quiet=now;}
 void lead(Entity* who,MoveData* m){
  wrote=false;
  if(!valid||!abi||who!=player||m!=data||m->player!=at<U>(0x768))return;
  // Observe both commands independently. The body and timers belong to
  // the first command, while +216c can change even within a pair.
  const unsigned index=accelCount++;
  if(index>=MaxInputs)return;
  accel[index]=-1;
  if(!list||list[1].ent!=who||U(list[1].serial)!=serial||!read(list[1])){
   exactStart=leading=false;return;
  }
  const float a=at<float>(0x216c);
  if(bounded(a,10000)&&a>=0)accel[index]=at<unsigned char>(0x2220)?10000.f:(a>10?10:a);
  const Body nowBody=body();
  const U why=state(list,nowBody);
  stateBefore|=why;
  if(!fresh||index!=0)return;
  fresh=false;
  start=nowBody;start.pos=m->pos;start.velocity=m->velocity;startButtons=m->oldButtons;
  exactStart=AshenMove::valid(start);
  if(!exactStart){leading=false;return;}
  if(mode!=2)return; // manual shadow never consumes a reply or changes the player
  const U now=GetTickCount();
  Command c;
  const bool got=receive(c);
  if(!got||expired(now,c.ms)){
   if(leading&&expired(now,accepted)){leading=false;extra|=Lost;}
   return;
  }
  if(c.flags&Release){leading=false;return;}
  if(resting){
   if(now-quiet<500){extra|=Refused;return;}
   resting=false;
  }
  // Recheck the state at the actual point of transfer.
  if(stateBefore||!leadState(at<int>(0x20f8),at<int>(0x2100))||
     (!air(at<U>(0x52c))&&(at<U>(0x52c)&4095u))){leading=false;return;}
  if(!bounded(distance2(m->pos,prev.pos),.05f*.05f))return stop(Mismatch,now);
  const Row& h=history[c.seq&7];
  // What UE asks for, less the corrections made after that sample.
  const V d=sub(sub(c.pos,h.pos),sub(total,h.total));
  const V dv=h.command==command&&h.writes==writes?sub(c.velocity,h.velocity):V{0,0,0};
  constexpr float limit=5.f/2.54f;
  if(!bounded(distance2(d,{}),limit*limit)||!bounded(distance2(dv,{}),40.f*40.f))return stop(Refused,now);
  const V pos=add(m->pos,d),velocity=add(m->velocity,dv);
  if(!bounded(pos,65536)||!bounded(velocity,4096))return stop(Refused,now);
  // Equal within the collision margin of both engines: leave the game's own numbers.
  if(!bounded(distance2(d,{0,0,0}),.1f*.1f)){m->pos=pos;total=add(total,d);++writes;wrote=true;}
  if(!bounded(distance2(dv,{0,0,0}),1)){m->velocity=velocity;++writes;}
  start.pos=m->pos;start.velocity=m->velocity; // actual input, including a confirmed correction
  seeded=m->pos;accepted=now;ack=c.seq;leading=corrected=true;
 }
 void check(const MoveData* m){
  // A corrected start inside a wall: CheckStuck ends the step where it began.
  if(wrote&&(m->wish.x||m->wish.y)&&bounded(distance2(m->pos,seeded),0))stop(Mismatch,GetTickCount());
  wrote=false;
 }
} link;
void __fastcall Link::onMove(void* self,void*,Entity* who,MoveData* m){
 const unsigned long long begin=__builtin_ia32_rdtsc();
 link.lead(who,m);
 link.observerCycles+=U(__builtin_ia32_rdtsc()-begin);
 typedef void (__thiscall *Original)(void*,Entity*,MoveData*);
 Original(link.server+0x3ede90)(self,who,m);
 link.check(m);
}
}
