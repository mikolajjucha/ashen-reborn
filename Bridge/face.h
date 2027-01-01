// FW01: face weights of the nearest speaking characters, for the faces in UE
// (Docs/ANIMACJA.md). Included by bridge.cpp; only reads. A datagram of its
// own to UE, so AN01, AR04 and SC01 keep every byte. RB_FACE=0: off.
//
// client.dll 2402c760 (SetupWeights) leaves the weights after the rules,
// smoothed, in the array at C_BaseFlex +1ca0: one float per flexdesc. The
// addresses belong to one build, which handLog.ready() checks first. The read
// starts from AN01 records of this sample whose model has face shapes: without
// one there is no read and no datagram.
struct FaceItem{int id,serial;U model;float time;Vec look;unsigned short count;signed char turn[2];short weight[72];};
struct FacePacket{U magic,q,ms,count;FaceItem data[8];};
static_assert(sizeof(FaceItem)==176 && sizeof(FacePacket)==1424);
// face.bin: one row per sample with a face, next to an01.bin. frames: the
// client's own frame counter. wanted: characters with a face in this sample;
// failed, slot, serial: why the last one of them could not be read.
struct FaceRow{U magic,size,q,ms;float real;int frames;float absolute,time,step;U count,wanted,failed,slot;int serial;};
static_assert(sizeof(FaceRow)==56);
static constexpr U faceHash(const char* s){
 U h=2166136261u;
 while(*s)h=(h^(unsigned char)*s++)*16777619u;
 return h;
}
// eyes: number of the flex controller eyes_updown, eyes_rightleft follows; 0: none.
static constexpr struct{U model;int weights,eyes;} faceModels[]={
 {faceHash("models/npc/phenrig/npc_phenrig.mdl"),71,47},
 {faceHash("models/npc/guard/npc_guard.mdl"),71,47},
 {faceHash("models/npc/ghoul/npc_ghoul.mdl"),73,49},
 {faceHash("models/npc/villager_male/npc_villager_male.mdl"),71,47},
 {faceHash("models/npc/villager_female/npc_villager_female.mdl"),71,47},
 {faceHash("models/npc/cyclope_undead/npc_cyclope_undead.mdl"),69,0},
 {faceHash("models/npc/leanna/npc_leanna.mdl"),71,47},
 {faceHash("models/npc/wizard/npc_wizard.mdl"),71,47}};
static unsigned char faceDest[16]={2,0,0x6d,0x7f,127,0,0,1}; // 28031
static struct Faces{
 bool on;void* file;U used,total,last,failed,slotSerial;int wantedSerial;FacePacket p;char data[16*1024];
 void open(){
  char value[4],path[1024];
  on=!(GetEnvironmentVariableA("RB_FACE",value,sizeof value)==1 && value[0]=='0');
  file=nullptr;used=total=0;last=GetTickCount();
  if(!on || GetEnvironmentVariableA("RB_MANUAL_L00",value,sizeof value)!=1 || value[0]!='1')return;
  U n=GetEnvironmentVariableA("RB_CAPTURE",path,sizeof path);
  if(n<8 || n>=sizeof path || !exact(path+n-8,"an01.bin"))return;
  const char* name="face.bin";
  for(int i=0;i<8;i++)path[n-8+i]=name[i];
  file=CreateFileA(path,0x40000000,1,nullptr,1,0x80,nullptr);
  if(file==(void*)-1)file=nullptr;
 }
 // At the end of a level; the file itself ends with the process.
 void flush(){
  U written;
  if(file && used && (!WriteFile(file,data,used,&written,nullptr) || written!=used)){CloseHandle(file);file=nullptr;}
  used=0;last=GetTickCount();
 }
 void close(){flush();if(file)CloseHandle(file);file=nullptr;}
 void add(const void* src,U size){
  for(U i=0;i<size;i++)*(volatile char*)(data+used+i)=((const char*)src)[i];
  used+=size;total+=size;
 }
 bool read(const AnimRecord& r,float time,FaceItem& o,int weights,int eyes){
  struct{const char* entity;U serial;} slot;
  failed=1;wantedSerial=r.serial;slotSerial=0;
  if(r.id<=0 || r.id>=2048 || !handLog.global(0x3f652c+r.id*16,slot) || !slot.entity)return false;
  // The slot must hold the entity of this very edict. The network carries
  // only the low ten bits of a serial number.
  failed=2;slotSerial=slot.serial;
  if((slot.serial^U(r.serial))&1023u)return false;
  failed=3;
  const float* from;float w[72];
  const U n=weights<72?U(weights):72;
  if(!field(slot.entity,0x1ca0,from) || !from || !copyBytes(from,w,n*4) ||
     !field(slot.entity,0x1958,o.look) || !finite(o.look))return false;
  failed=4;
  o.id=r.id;o.serial=r.serial;o.model=r.model;o.time=time;o.count=(unsigned short)n;o.turn[0]=o.turn[1]=0;
  // m_flexWeight of the two controllers, 0..1 over -30..30 degrees, sent in
  // quarters of a degree. Outside that range: no turn.
  float t[2];
  if(eyes && copyBytes(slot.entity+0x1994+eyes*4,t,sizeof t) && t[0]>=0 && t[0]<=1 && t[1]>=0 && t[1]<=1)
   for(U i=0;i<2;i++)((volatile signed char*)o.turn)[i]=(signed char)int((t[i]*60.f-30.f)*4.f+(t[i]<.5f?-.5f:.5f));
  for(U i=0;i<72;i++){
   float x=i<n?w[i]:0;
   if(!(x>=-1e4f && x<=1e4f))return false;
   x*=8192.f;
   ((volatile short*)o.weight)[i]=short(int(x>32767.f?32767.f:x<-32768.f?-32768.f:x+(x<0?-.5f:.5f)));
  }
  failed=0;
  return true;
 }
 void send(U fd,const Vec& centre){
  if(!on)return;
  // Alive and shown: a corpse is another client entity.
  int near[8],kind[8];float gap[8];U n=0;
  for(U i=0;i<anim.header.count && i<32;i++){
   const auto& r=anim.data[i];
   if(r.flags&(1|4|8|16))continue;
   int k=0;
   while(k<8 && faceModels[k].model!=r.model)++k;
   if(k==8)continue;
   const float x=r.pos.x-centre.x,y=r.pos.y-centre.y,z=r.pos.z-centre.z,d=x*x+y*y+z*z;
   U at=n<8?n++:8;
   if(at==8){if(!(d<gap[7]))continue;at=7;}
   for(;at && gap[at-1]>d;--at){near[at]=near[at-1];kind[at]=kind[at-1];gap[at]=gap[at-1];}
   near[at]=int(i);kind[at]=k;gap[at]=d;
  }
  if(!n || !handLog.ready())return;
  // gpGlobals of the client: real time, frame count, absolute frame time,
  // current time, frame time.
  const char* globals;struct{float real;int frames;float absolute,time,step;} g;
  if(!handLog.global(0x3c9c58,globals) || !globals || !copyBytes(globals,&g,sizeof g) ||
     !(g.time>=0 && g.time<1e6f))return;
  p.magic=0x31305746;p.q=anim.header.q;p.ms=anim.header.ms;p.count=0;
  for(U i=0;i<n;i++)
   if(read(anim.data[near[i]],g.time,p.data[p.count],faceModels[kind[i]].weights,faceModels[kind[i]].eyes))++p.count;
  if(p.count)sendto(fd,(const char*)&p,16+p.count*sizeof(FaceItem),0,faceDest,16);
  if(!file || (!p.count && p.ms-last<500))return;
  // The three nearest are enough for the check; about 30 minutes fit.
  FaceRow o={0x31304346,0,p.q,p.ms,g.real,g.frames,g.absolute,g.time,g.step,p.count<3?p.count:3,n,failed,slotSerial,wantedSerial};
  o.size=sizeof o+o.count*sizeof(FaceItem);
  if(total+o.size>64u*1024*1024){close();return;}
  if(used+o.size>sizeof data || p.ms-last>=500)flush();
  if(!file)return;
  add(&o,sizeof o);add(p.data,o.count*sizeof(FaceItem));
 }
} faces;
