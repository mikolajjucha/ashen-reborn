// One per-instance observer on CEngineSoundServices in the local SP client.
// Never modify the engine's code or its shared table. No CRT, I/O to files,
// allocation or waiting on the mixer path. All uncertain reads use copyBytes.
#pragma once
#include "sound_wire.h"
extern "C" long _InterlockedCompareExchange(long volatile*,long,long);
extern "C" long _InterlockedIncrement(long volatile*);
extern "C" void* _ReturnAddress();
#pragma intrinsic(_InterlockedCompareExchange,_InterlockedIncrement,_ReturnAddress)
namespace AshenSound {
struct Params {
 unsigned char isStatic,pad0[3];U unused;int entity,channel;const void* sound;
 Point pos,dir;unsigned char follow,pad1[3];float volume;int level;U flags;int pitch;
 unsigned char server,pad2[3];float delay;int speaker;
};
static_assert(sizeof(Params)==0x4c && __builtin_offsetof(Params,volume)==0x30);
struct ChannelState {
 U guid,unused;const void* sound;char gap0[0xa0-0xc];
 int entity,channel,speaker;short volume,pitch;char gap1[0xdc-0xb0];
 Point pos,dir;float distMult,dspMix;char gap2[0x10c-0xfc];float radius;char gap3[0x129-0x110];unsigned char bits,pad[2];
};
static_assert(sizeof(ChannelState)==0x12c && __builtin_offsetof(ChannelState,volume)==0xac &&
 __builtin_offsetof(ChannelState,pos)==0xdc && __builtin_offsetof(ChannelState,radius)==0x10c && __builtin_offsetof(ChannelState,bits)==0x129);
struct Tracked {Packet event;int volume;};
struct Service {U rtti,methods[27];};
static unsigned char dest[16]={2,0,U(Port)>>8,Port&255,127,0,0,1};
static struct Tap {
 const char* base;
 U fd,run,seq,sendErrors,original,object;
 volatile long busy,errors;
 Service service;
 Packet listener,orphan;
 Tracked active[128];
 ChannelState channels[128];
 int count;
 typedef void (__thiscall *Started)(void*,U,const Params*,const char*);
 typedef void (__thiscall *StoppedFn)(void*,U,int,int,const char*);
 typedef float (__thiscall *TimeStep)(void*);
 Started start;
 StoppedFn stop;
 TimeStep step;
 typedef unsigned char (__thiscall *Paused)(void*);
 Paused paused;

 template<class T> bool read(int rva,T& value)const{
  return copyBytes(base+rva,&value,sizeof value);
 }
 bool bytes(int rva,const char* pattern,int size)const{
  char data[16];
  if(size>16||!copyBytes(base+rva,data,size))return false;
  for(int i=0;i<size;++i)if(data[i]!=pattern[i])return false;
  return true;
 }
 bool supported(){
  U pe,stamp,image,signature,ptr;unsigned short dos,cpu,magic;
  if(!base||!read(0,dos)||dos!=0x5a4d||!read(0x3c,pe)||pe<64||pe>4096||
     !read(pe,signature)||signature!=0x4550||!read(pe+4,cpu)||cpu!=0x14c||
     !read(pe+8,stamp)||stamp!=0x456c6273||!read(pe+24,magic)||magic!=0x10b||
     !read(pe+80,image)||image!=0x78c000)return false;
  const U b=U(base);
  if(!read(0x390668,ptr)||ptr!=b+0x390674||!read(0x390674,original)||original!=b+0x32befc||
     !read(0x32bef8,service)||service.methods[24]!=b+0x1a0960||
     service.methods[25]!=b+0x1a0b30||service.methods[6]!=b+0x1a0720||service.methods[14]!=b+0x1a07e0)return false;
  for(U method:service.methods)if(method-b<0x1000||method-b>=0x2f4092)return false;
  return bytes(0x1c6b3c,"\xff\x52\x60\x8b\x06\x5f",6)&&bytes(0x1c7192,"\xff\x52\x60\x85\xdb",5)&&
   bytes(0x1cdcf7,"\xff\x56\x64\x8b\x4f\x0c",6)&&bytes(0x1c74c8,"\xff\x52\x18\x8b\x44\x24\x14",7)&&
   bytes(0x1ce263,"\xff\x50\x38\x8b\x2f\x83\xed\x01",8)&&
   bytes(0x1a0b29,"\xc2\x0c\x00",3)&&bytes(0x1a0bf5,"\xc2\x10\x00",3)&&bytes(0x1a0726,"\xc3",1);
 }
 static void __fastcall onStart(void*,void*,U,const Params*,const char*);
 static void __fastcall onStop(void*,void*,U,int,int,const char*);
 static float __fastcall onStep(void*,void*);
 static unsigned char __fastcall onMix(void*,void*);
 void open(){
  char value[4];
  if(object||(GetEnvironmentVariableA("RB_SOUND_TAP",value,sizeof value)==1&&value[0]=='0'))return;
  base=GetModuleHandleA("engine.dll");
  if(!supported())return;
  fd=socket(2,2,17);U on=1;
  if(fd==~0u)return;
  if(ioctlsocket(fd,0x8004667e,&on)){closesocket(fd);return;}
  start=Started(service.methods[24]);stop=StoppedFn(service.methods[25]);step=TimeStep(service.methods[6]);
  service.methods[24]=U(onStart);service.methods[25]=U(onStop);service.methods[6]=U(onStep);
  paused=Paused(service.methods[14]);service.methods[14]=U(onMix);
  seq=sendErrors=0;run=GetTickCount();errors=0;count=0;
  listener.Room=cvar(0x688f28);listener.Dsp=cvar(0x688ca0);
  for(auto& t:active)t.event.Guid=0;
  U addr=U(base)+0x390674;
  if(U(_InterlockedCompareExchange((volatile long*)addr,long(service.methods),long(original)))==original)object=addr;
  else closesocket(fd);
 }
 void close(){
  if(!object)return;
  _InterlockedCompareExchange((volatile long*)object,long(original),long(service.methods));
  object=0;closesocket(fd);
 }
 bool enter(){
  if(!_InterlockedCompareExchange(&busy,1,0))return true;
  _InterlockedIncrement(&errors);return false;
 }
 void leave(){_InterlockedCompareExchange(&busy,0,1);}
 void fail(){_InterlockedIncrement(&errors);}
 static void reset(Packet& p){
  for(U i=0;i<sizeof p;++i)((volatile char*)&p)[i]=0;
 }
 bool name(Packet& p,const char* text){
  char buf[260];
  // The start callback gets a 260-byte stack copy. Stop may use a
  // shorter string near a page boundary. Never send bytes past the NUL.
  bool full=copyBytes(text,buf,sizeof buf);
  for(int i=0;i<260;++i){
   if(!full&&(!text||!copyBytes(text+i,buf+i,1)))return false;
   if(!buf[i])return i!=0;
   if(i==259)return false;
   p.Path[i]=buf[i];
  }
  return false;
 }
 int cvar(int offset){
  const void* parent;int result;
  return read(offset,parent)&&field(parent,0x2c,result)?result:-1;
 }
 void send(Packet& p,U kind,U delta){
  p.Tag=Magic;p.Kind=kind;p.Delta=delta;p.Run=run;p.Seq=++seq;p.Ms=GetTickCount();
  p.ServerQ=frame.seq;
  if(!read(0x532090,p.Time)||!read(0x532024,p.Frame)){fail();return;}
  p.Room=listener.Room;p.Dsp=listener.Dsp;
  p.ReadErrors=U(errors);p.SendErrors=sendErrors;
  if(sendto(fd,(const char*)&p,sizeof p,0,dest,16)!=sizeof p)++sendErrors;
 }
 void sourceInfo(Packet& p,const void* sound){
  if(p.Channel==5)p.Attributes|=Stream;
  for(int i=0;i<259&&Prefix(p.Path[i]);++i){
   if(p.Path[i]=='*')p.Attributes|=Stream;
   if(p.Path[i]=='#')p.Attributes|=Dry;
  }
  const void* source;U table;
  if(!field(sound,8,source)){fail();return;}
  if(!source)return;
  if(!copyBytes(source,&table,4)){fail();return;}
  // Same decision as IAudioSource::IsLooped (+2c), without calling any
  // engine virtual from the tap. Unknown implementations stay unknown.
  switch(table-U(base)){
  case 0x3372f4:p.Attributes|=Stream;[[fallthrough]];
  case 0x337264:case 0x337014:{
    int loopStart;
    if(field(source,0x18,loopStart))p.Attributes|=LoopKnown|(loopStart>=0?Loop:0u);
    else fail();
    break;
   }
  case 0x3367f4:p.Attributes|=Stream;[[fallthrough]];
  case 0x3366d4:case 0x33675c:case 0x337bc4:p.Attributes|=LoopKnown;break;
  }
 }
 bool snapshot(){
  int n;
  if(!read(0x6dda68,n)||n<0||n>128||(n&&!copyBytes(base+0x6e0908,channels,U(n)*sizeof(ChannelState)))){fail();return false;}
  count=n;return true;
 }
 const ChannelState* find(U guid)const{
  for(int i=0;i<count;++i)if(channels[i].guid==guid&&channels[i].sound)return channels+i;
  return nullptr;
 }
 void begin(U guid,const Params* raw,const char* text){
  Params s;
  if(!guid||!copyBytes(raw,&s,sizeof s)){fail();return;}
  Tracked* slot=nullptr;
  for(auto& t:active)if(!t.event.Guid){slot=&t;break;}
  if(!slot){fail();return;}
  Packet& p=slot->event;reset(p);
  if(!name(p,text)){fail();return;}
  p.Guid=guid;p.Entity=s.entity;p.Channel=s.channel;p.Level=s.level;p.BasePitch=s.pitch;
  p.Speaker=s.speaker;p.Gain=s.volume;p.Delay=s.delay;p.Pos=s.pos;p.Direction=s.dir;p.Flags=s.flags;
  p.Attributes=(s.isStatic?Static:0u)|(s.server?Server:0u)|(s.follow?Follow:0u);
  sourceInfo(p,s.sound);
  slot->volume=-1;
  if(snapshot())if(const auto* c=find(guid)){
   slot->volume=c->volume;p.DspMix=c->dspMix;p.Radius=c->radius;p.Attributes|=HasMix;
   if(c->bits&8)p.Attributes|=LegacyLevel;
  }
  send(p,Start,0);
 }
 static bool moved(Point a,Point b){return a.X!=b.X||a.Y!=b.Y||a.Z!=b.Z;}
 void update(Tracked& t,const ChannelState& c){
  Packet& p=t.event;U delta=0;
  if(t.volume!=c.volume){t.volume=c.volume;p.Gain=c.volume/255.f;delta|=Volume;}
  if(p.BasePitch!=c.pitch){p.BasePitch=c.pitch;delta|=Pitch;}
  if(moved(p.Pos,c.pos)||moved(p.Direction,c.dir)){p.Pos=c.pos;p.Direction=c.dir;delta|=Moved;}
  if(p.DspMix!=c.dspMix||p.Radius!=c.radius)delta|=MixChanged;
  p.DspMix=c.dspMix;p.Radius=c.radius;p.Attributes|=HasMix;
  if(delta)send(p,Change,delta);
 }
 void end(U guid,int entity,int channel,const char* text){
  for(auto& t:active)if(guid&&t.event.Guid==guid){
   if(snapshot())if(const auto* c=find(guid))update(t,*c);
   send(t.event,Stop,Stopped);t.event.Guid=0;return;
  }
  // S_FreeChannel also reports discarded voices before a successful start.
  reset(orphan);orphan.Attributes=Unmatched;orphan.Guid=guid;orphan.Entity=entity;orphan.Channel=channel;
  if(!name(orphan,text))fail();
  send(orphan,Stop,Stopped);
 }
 void tick(){
  listener.Room=cvar(0x688f28);listener.Dsp=cvar(0x688ca0);
  if(read(0x6ea28c,listener.Pos)&&read(0x6f2d14,listener.Direction)&&
     read(0x6f34b0,listener.Right)&&read(0x6f354c,listener.Up))send(listener,Listener,0);
  else fail();
 }
 void changes(){
  if(!snapshot())return;
  for(auto& t:active)if(t.event.Guid){
   if(const auto* c=find(t.event.Guid))update(t,*c);
   else {send(t.event,Stop,Stopped);t.event.Guid=0;}
  }
 }
} tap;
// x86 thiscall: ECX is the unmodified instance, stack arguments are callee-popped.
// The dummy EDX lets a static fastcall wrapper preserve that ABI.
void __fastcall Tap::onStart(void* self,void*,U guid,const Params* p,const char* text){
 if(tap.enter()){tap.begin(guid,p,text);tap.leave();}
 tap.start(self,guid,p,text);
}
void __fastcall Tap::onStop(void* self,void*,U guid,int entity,int channel,const char* text){
 if(tap.enter()){tap.end(guid,entity,channel,text);tap.leave();}
 tap.stop(self,guid,entity,channel,text);
}
unsigned char __fastcall Tap::onMix(void* self,void*){
 // MIX_PaintChannels builds its list here once per mix, including S_ExtraUpdate.
 // Ignore the per-channel pause checks elsewhere in the mixer.
 if(_ReturnAddress()==tap.base+0x1ce266&&tap.enter()){tap.changes();tap.leave();}
 return tap.paused(self);
}
float __fastcall Tap::onStep(void* self,void*){
 // Only the call after listener update and spatialization, once per S_Update.
 if(_ReturnAddress()==tap.base+0x1c74cb&&tap.enter()){tap.tick();tap.leave();}
 return tap.step(self);
}
}
