#pragma once
#include "prop_wire.h"
extern "C" {
__declspec(dllimport) int __stdcall bind(U,const void*,int);
__declspec(dllimport) int __stdcall recvfrom(U,char*,int,int,void*,int*);
}
namespace AshenProp {
// Server callback only, SP RB_HOST. No cached object is ever dereferenced.
// Offsets and public IPhysicsObject slots: Docs/Oryginal/fizyka-{1,2}.
// The two serials are independent (network edict vs full m_RefEHandle).
static bool image(const char* base,U stamp,U size){
 U pe,sig,t,n;
 return field(base,0x3c,pe)&&pe>=64&&pe<=4096&&field(base,pe,sig)&&sig==0x4550&&
  field(base,pe+8,t)&&t==stamp&&field(base,pe+80,n)&&n==size;
}
struct Body {
 Entity* ent;
 void* object;
 U handle,serial,id,model;
};
static struct Link {
 bool enabled,abi;
 U fd,server,physics,seq,lease,run,generation,map,lastIdle;
 U methods[78],update,lastCommand;
 // Static storage: no heap, CRT memcpy or large stack frames in GameFrame.
 struct Track {
  Body body;
  Sample offered;
  U seen,lastAck;
  const Request* pending;
 } tracks[2048];
 States tx;
 Commands rx;
 unsigned char peer[16];
 template<class R,class... Args> R call(int slot,void* self,Args... args)const{
  return reinterpret_cast<R(__thiscall*)(void*,Args...)>(methods[slot])(self,args...);
 }
 bool supported(){
  auto s=GetModuleHandleA("server.dll"),v=GetModuleHandleA("vphysics.dll");
  if(!image(s,0x456c6393,0x94e000)||!image(v,0x44ca7e10,0x138000))return false;
  server=U(s);physics=U(v);
  if(!copyBytes(s+0x6030d4+219*4,&update,4)||update!=server+0x35ea60||
     !copyBytes(v+0xf19d0,methods,sizeof methods))return false;
  static constexpr U slots[][2]={{1,0x1c3a0},{4,0x1bbf0},{6,0x1bd50},
    {8,0x1bc60},{14,0x1ca10},{37,0x1d2e0},{39,0x1f470},{42,0x1e4d0},{43,0x1d0e0},
    {47,0x1d500},{51,0x1be60},{55,0x1c530},{77,0x1d970}};
  for(auto& slot:slots)if(methods[slot[0]]!=physics+slot[1])return false;
  return true;
 }
 void open(){
  char value[4];
  if(GetEnvironmentVariableA("RB_UE_PROPS",value,sizeof value)!=1||*value!='1'||
     GetEnvironmentVariableA("RB_MANUAL_L00",value,sizeof value)!=1||*value!='1')return;
  fd=socket(2,2,17);if(fd==~0u)return;
  unsigned char addr[16]={2,0,SourcePort>>8,SourcePort&255,127,0,0,1};
  U on=1;
  if(ioctlsocket(fd,0x8004667e,&on)||bind(fd,addr,16)){closesocket(fd);return;}
  for(int i=0;i<16;++i)peer[i]=addr[i];
  peer[2]=UEPort>>8;peer[3]=UEPort&255;
  run=GetTickCount()|1u;enabled=true;clear();
 }
 void clear(){
  tx.h.count=0;lastCommand=0;
  for(auto& t:tracks){t.body.ent=nullptr;t.pending=nullptr;}
 }
 void close(){if(enabled){closesocket(fd);enabled=false;clear();}}
 void activate(){
  clear();if(!++generation)++generation;
  abi=supported();
  map=0;while(map<sizeof(levels)/sizeof(*levels)&&levels[map].mark!=frame.magic)++map;
 }
 static bool prop(const char* name){
  return exact(name,"prop_physics")||exact(name,"prop_physics_override")||exact(name,"physics_prop");
 }
 // Only CPhysicsProp. Re-read the edict, both serials, class, model, owner
 // and object before EACH write. Never call through an old cached pointer.
 bool identify(Edict* list,const Item& item,Body& b)const{
  Edict e;U vt;
  if(item.id<2||item.id>=2048||!copyBytes(list+item.id,&e,sizeof e)||(e.flags&6)!=4||
     e.serial!=item.serial||!e.ent||U(e.net)!=U(e.ent)+0x454||
     !copyBytes(e.ent,&vt,4)||vt!=server+0x6030d4||
     !field(e.ent,0x50c,b.object)||!b.object||!copyBytes(b.object,&vt,4)||vt!=physics+0xf19d0||
     call<Entity*>(6,b.object)!=e.ent)return false;
  b.ent=e.ent;b.serial=U(e.serial);b.id=U(item.id);
  return true;
 }
 bool eligible(Body& b)const{
  const char* name;char classname[32];
  U flags,move,parent,effects,solid;unsigned char solidFlags;Entity* owner;
  if(!field(b.ent,0x45c,owner)||owner!=b.ent||!field(b.ent,0x768,b.handle)||(b.handle&4095)!=b.id||
     !field(b.ent,0x11c,name)||!readName(name,classname,sizeof classname)||!prop(classname)||
     !(b.model=modelHash(b.ent,0x278))||!field(b.ent,0x414,solidFlags)||(solidFlags&4)||
     !field(b.ent,0x32c,flags)||(flags&1)||!field(b.ent,0x3e4,parent)||parent!=~0u||
     !field(b.ent,0x2c0,effects)||(effects&0x20)||!field(b.ent,0x4f8,move)||move!=6||
     !field(b.ent,0x410,solid)||!solid)return false;
  // +334 m_iName. Fail closed on named quest/lock/trigger objects.
  const char* target;char label[160];
  if(!field(b.ent,0x334,target))return false;
  if(target){
   if(!readName(target,label,sizeof label))return false;
   for(char* q=label;*q;++q)if(*q>='A'&&*q<='Z')*q+=32;
   for(const char* q=label;*q;++q)
    if(prefix(q,"quest")||prefix(q,"key")||prefix(q,"trap")||prefix(q,"puzzle")||
       prefix(q,"lever")||prefix(q,"lock")||prefix(q,"script"))return false;
  }
  if(call<unsigned short>(8,b.object)&4)return true; // read-only while grabbed
  return !call<void*>(51,b.object)&&call<bool>(55,b.object)&&!call<bool>(77,b.object,false);
 }
 static bool identical(const Body& a,const Body& b){
  return a.ent==b.ent&&a.object==b.object&&a.handle==b.handle&&a.serial==b.serial&&
         a.id==b.id&&a.model==b.model;
 }
 bool live(Edict* list,const Item& item,const Body& b)const{
  Body fresh;
  return identify(list,item,fresh)&&eligible(fresh)&&identical(fresh,b)&&
   !(call<unsigned short>(8,fresh.object)&4)&&!call<bool>(4,fresh.object);
 }
 // Contact/damage stays on the native swept body. Yield before getting
 // close to an NPC, even if the friction list already contains the floor.
 static bool nearNpc(const Item& item,V pos){
  V ext={item.hi.x-item.lo.x,item.hi.y-item.lo.y,item.hi.z-item.lo.z};
  const float pad2=d2(ext,{})*.5f+64.f*64.f;
  for(U i=1;i<frame.count;++i){
   const Item& n=frame.data[i];
   if(!prefix(n.name,"npc_"))continue;
   V delta={pos.x-n.pos.x,pos.y-n.pos.y,pos.z-n.pos.z};
   auto gap=[](float d,float lo,float hi){return d<lo?d-lo:d>hi?d-hi:0.f;};
   V g={gap(delta.x,n.lo.x,n.hi.x),gap(delta.y,n.lo.y,n.hi.y),gap(delta.z,n.lo.z,n.hi.z)};
   if(d2(g,{})<pad2)return true;
  }
  return false;
 }
 U mode(const Body& b,const Item& item,const Sample& s)const{
  // CGrabController alters mass, damping and collision group. Never write
  // while held. Release supplies the actual vf43 kick/throw/TK impulse.
  if(call<unsigned short>(8,b.object)&4)return Held;
  if(call<bool>(4,b.object))return Asleep;
  if(nearNpc(item,s.pos))return Contact;
  V point;void* other=nullptr;
  if(!call<bool>(47,b.object,&point,&other))return Air;
  U vt;
  // Static supports and contacts between independent props are solved
  // in the same Chaos island. A lift, player or mechanism stays native.
  if(!other||!copyBytes(other,&vt,4)||vt!=physics+0xf19d0||!valid(point,65536))return Contact;
  if(!call<bool>(1,other)){
   Entity* e=call<Entity*>(6,other);
   if(!e||!copyBytes(e,&vt,4)||vt!=server+0x6030d4)return Contact;
  }
  return d2(s.velocity,{})<16.f&&d2(s.spin,{})<25.f?Settling:Slide;
 }
 void read(const Body& b,const Item& item,Sample& s)const{
  s.mass=call<float>(14,b.object);
  call<void>(39,b.object,&s.pos,&s.rot);
  call<void>(43,b.object,&s.velocity,&s.spin);
  s.mode=mode(b,item,s);
 }
 bool commit(Edict* list,Item& item,const Body& b,Sample& s,const Target& t)const{
  if(!live(list,item,b))return false;
  if(nearNpc(item,t.pos))return false;
  // vf37(false) leaves collisions enabled. No Sleep, ApplyForce,
  // trigger invocation, damage callback or duplicate collider. Preserve
  // m_bThrownByPlayer until the ordinary native collision or sleep.
  call<void>(37,b.object,&t.pos,&t.rot,false);
  if(!live(list,item,b))return false;
  call<void>(42,b.object,&t.velocity,&t.spin);
  if(!live(list,item,b))return false;
  reinterpret_cast<void(__thiscall*)(Entity*,void*)>(update)(b.ent,b.object);
  Snapshot snap;
  if(!live(list,item,b)||!snapshot(b.ent,snap))return false;
  item.pos=snap.pos;item.rot=snap.rot;
  read(b,item,s);
  return valid(s);
 }
 void receive(U now){
  // At most one reply to the immediately preceding offer. On packet loss
  // the native body simply continues. Never replay a backlog after a stall.
  for(int i=0;i<32;++i){
   unsigned char from[16];int n=16;
   int size=recvfrom(fd,(char*)&rx,sizeof rx,0,from,&n);
   if(size<0)break;
   if(n!=16||!rx.validSize(U(size),Command)||!reply(rx.h,tx.h,now))continue;
   bool local=true;for(int k=0;k<8;++k)if(from[k]!=peer[k])local=false;
   if(!local)continue;
   for(U j=0;j<rx.h.count;++j){
    const Request& r=rx.data[j];
    if(r.key.id>=2048)continue;
    Track& t=tracks[r.key.id];
    if(t.body.ent&&t.seen==seq&&same(t.offered.key,r.key))t.pending=&r;
   }
   break; // pointers valid until the next receive()
  }
 }
 void release(Edict*){clear();} // no persistent changes to motion flags
 void paused(Edict*){
  if(tx.h.count&&expired(GetTickCount(),tx.h.ms))clear();
 }
 void tick(Edict* list){
  if(!abi||!list||!frame.count||frame.data[0].id!=1||!exact(frame.data[0].name,"player")){clear();return;}
  const U now=GetTickCount();
  if(tx.h.count&&expired(now,tx.h.ms))clear();
  // Same executed command_number as PS01 (+259c CUserCmd, +4).
  // sv_alternateticks yields 0,2,0,2 commands on successive callbacks:
  // do not consume the offer, apply a step or start a new one on zero.
  // Thus a whole stack uses the same simulated interval even in slow motion.
  U command;
  if(!list[1].ent||!field(list[1].ent,0x25a0,command)||!command){clear();return;}
  if(command==lastCommand)return;
  const U ticks=command-lastCommand;lastCommand=command;
  receive(now);
  tx.h={State,run,generation,map,++seq,now,0};
  // An occasional read-only sample lets F8 identify the closest resting
  // prop after a save/restore, without waking it or reserving a moving slot.
  Item* nearest=nullptr;float closest=220.f*220.f;
  const Vec& me=frame.data[0].pos;
  for(U i=1;i<frame.count&&tx.h.count<Capacity;++i){
   Item& item=frame.data[i];Body b;
   if(!prop(item.name)||!identify(list,item,b))continue;
   Track& track=tracks[b.id];
   const bool seen=track.body.ent&&track.seen==seq-1;
   if(call<bool>(4,b.object)&&!seen){
    if(now-lastIdle>=250){
     const float d=d2({item.pos.x,item.pos.y,item.pos.z},{me.x,me.y,me.z});
     if(d<closest&&eligible(b)){nearest=&item;closest=d;}
    }
    continue;
   }

   if(!eligible(b))continue;
   Sample& s=tx.data[tx.h.count];
   const bool resume=seen&&identical(b,track.body)&&!expired(now,track.lastAck);
   if(!resume){if(!++lease)++lease;track.lastAck=now;}
   s.key={b.id,b.serial,b.handle,resume?track.offered.key.lease:lease,b.model};
   s.ack=resume?track.offered.ack:0;
   read(b,item,s);
   if(!valid(s))continue;
   const Request* r=track.pending;track.pending=nullptr;
   // A resting body must be allowed to sleep in VPhysics. Setting
   // velocity even to zero every frame prevents it from ever sleeping.
   if(resume&&r&&s.mode!=Settling){
    const Target* t=match(*r,track.offered,s,ticks);
    if(t){
     if(!commit(list,item,b,s,*t)){track.body.ent=nullptr;continue;}
     s.ack=seq-1;track.lastAck=now;
    }
   }
   ++tx.h.count;
   if(s.mode==Asleep){track.body.ent=nullptr;continue;}
   track.seen=seq;track.body=b;
   char* out=(char*)&track.offered;append(out,&s,sizeof s);
  }
  if(nearest&&tx.h.count<Capacity){
   lastIdle=now;
   Body b;
   if(identify(list,*nearest,b)&&eligible(b)&&call<bool>(4,b.object)){
    if(!++lease)++lease;
    Sample& s=tx.data[tx.h.count];
    s.key={b.id,b.serial,b.handle,lease,b.model};s.ack=0;
    read(b,*nearest,s);
    if(valid(s)&&s.mode==Asleep)++tx.h.count;
   }
  }
  if(tx.h.count)sendto(fd,(const char*)&tx,tx.bytes(),0,peer,16);
 }
} link;
}
