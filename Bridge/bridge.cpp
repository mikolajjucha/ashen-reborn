// Dark Messiah SP / documented VSP001 callbacks; optional sound service observer.
// Interface order: alliedmodders/hl2sdk, darkm 6f0c3d9. Win32 ABI only.
using U=unsigned;
using Factory=void*(*)(const char*,int*);
struct ServerClass;
extern "C" {
__declspec(dllimport) int __stdcall ReadProcessMemory(void*,const void*,void*,U,U*);
__declspec(dllimport) U __stdcall GetTickCount();
__declspec(dllimport) int __stdcall WSAStartup(unsigned short,void*);
__declspec(dllimport) int __stdcall WSACleanup();
__declspec(dllimport) U __stdcall socket(int,int,int);
__declspec(dllimport) int __stdcall closesocket(U);
__declspec(dllimport) int __stdcall sendto(U,const char*,int,int,void*,int);
__declspec(dllimport) int __stdcall ioctlsocket(U,long,U*);
__declspec(dllimport) U __stdcall GetEnvironmentVariableA(const char*,char*,U);
__declspec(dllimport) void* __stdcall CreateFileA(const char*,U,U,void*,U,U,void*);
__declspec(dllimport) int __stdcall WriteFile(void*,const void*,U,U*,void*);
__declspec(dllimport) int __stdcall CloseHandle(void*);
__declspec(dllimport) const char* __stdcall GetModuleHandleA(const char*);
int _fltused=0;
}
struct Vec{float x,y,z;};
struct Entity;
struct Network{
 virtual void handle()=0;virtual void unknown()=0;virtual ServerClass* serverClass()=0;
 virtual void flags()=0;virtual void addFlags()=0;virtual void edict()=0;
 virtual const char* name()=0;
};
struct Edict{int flags,serial;Network* net;Entity* ent;float freeTime;};
struct Item {int id,serial;char name[24];Vec pos,rot,lo,hi;};
struct Packet{U magic,seq,ms,count;Vec view;U hasView;Item data[480];};
static_assert(sizeof(Edict)==20 && sizeof(Item)==80 && sizeof(Packet)==38432);
static Packet frame;
static char ws[512];
static unsigned char dest[16]={2,0,0x6d,0x71,127,0,0,1}; // 28017
static bool prefix(const char* x,const char* key){while(*key)if(*x++!=*key++)return false;return true;}
static bool exact(const char* x,const char* key){while(*x && *x==*key){++x;++key;}return !*x && !*key;}
// Win32 hl2sdk/darkm public/{dt_send,server_class}.h. SendProp has a
// virtual destructor, SendTable does not. Only use the ServerClass prefix.
struct SendTable;
struct SendProp{
 void *vptr,*recv; int type,bits; float low,high;
 void *array,*lengthProxy; int elements,stride; const char *exclude,*name;
 float multiplier; int flags; void *proxy,*tableProxy; SendTable* child;
 int offset; const void* extra;
};
struct SendTable{SendProp* props;int count;const char* name;void* precalc;bool initialized,written;};
struct ServerClass{const char* name;SendTable* table;};
static_assert(sizeof(SendProp)==76 && sizeof(SendTable)==20 && sizeof(ServerClass)==8);
struct ModelInfo{
 virtual ~ModelInfo(){}
 virtual const void* model(int) const=0;
 virtual int index(const char*) const=0;
 virtual const char* name(const void*) const=0;
};
struct AnimHeader{U magic,q,ms,count;};
struct AnimRecord{int id,serial;U model;int sequence;float cycle,rate;U flags;int parity;Vec pos,rot;U weapon,reserved;};
static_assert(sizeof(AnimHeader)==16 && sizeof(AnimRecord)==64);
struct BlockHeader{U magic,count;};
struct Layer{int id,serial,sequence,order;float cycle,weight,rate;U flags;};
struct Pose{int id,serial;float param[24];};
static_assert(sizeof(BlockHeader)==8 && sizeof(Layer)==32 && sizeof(Pose)==104);
struct RagHeader{int id,serial;U model;int npc,npcSerial;U count;};
struct RagBone{int bone;Vec pos,rot;};
struct Rag{RagHeader header;RagBone bones[32];};
static_assert(sizeof(RagHeader)==24 && sizeof(RagBone)==28 && sizeof(Rag)==920);
static constexpr U MaxRags=16;
static U ragLimit=MaxRags;
static Rag ragdolls[MaxRags];
static U ragCount;
static struct AnimPacket{
 AnimHeader header;AnimRecord data[32];
 char extensions[3*sizeof(BlockHeader)+128*sizeof(Layer)+32*sizeof(Pose)+sizeof(ragdolls)];
} anim;
static_assert(sizeof(AnimPacket)==24232 && sizeof(AnimPacket)<=65507);
static unsigned char animDest[16]={2,0,0x6d,0x75,127,0,0,1}; // 28021
static ModelInfo* models;

// Copy untrusted SDK metadata/fields through the OS. A failed read must
// never leave a partially copied value in the packet.
static bool copyBytes(const void* src,void* out,U bytes){
 return src && ReadProcessMemory((void*)-1,src,out,bytes,nullptr);
}
template<class T> static bool field(const void* base,int offset,T& out){
 T value;
 if(!base || offset<=0 || offset>65535 || !copyBytes((const char*)base+offset,&value,sizeof value))return false;
 out=value;return true;
}
static bool readName(const char* src,char* out,int size){
 if(!src)return false;
 for(int i=0;i<size;i+=16){
  int n=size-i<16?size-i:16;
  if(copyBytes(src+i,out+i,n)){
   for(int j=i;j<i+n;j++)if(!out[j])return true;
  }else for(int j=i;j<i+n;j++){ // a short string may end right before an unmapped page
   if(!copyBytes(src+j,out+j,1))return false;
   if(!out[j])return true;
  }
 }
 return false;
}
struct Fields{
 int sequence,cycle,rate,client,parity,model,effects,life,weapon,active,owner,worldModel,control;
 int pose,overlay;
 bool ai,hl2Player;
};
static void keep(int& slot,int offset){if(!slot)slot=offset;}
static void walk(SendTable* source,int base,Fields& f,int depth,int& budget){
 SendTable t;char name[64];
 if(depth>=20 || !copyBytes(source,&t,sizeof t) || !t.props || t.count<1 || t.count>4096)return;
 if(!readName(t.name,name,sizeof name))name[0]=0;
 // Only apply the darkm entity offsets to classes with the matching base.
 bool animating=exact(name,"DT_BaseAnimating");
 if(!base && exact(name,"DT_AI_BaseNPC"))f.ai=true;
 if(!base && exact(name,"DT_HL2_Player"))f.hl2Player=true;
 // Some NPC tables omit lifeState. Both fields belong to the combat base
 // or its ancestors (223cc4ef, 223ab1a1 and 223a6050, 223a6640).
 if(exact(name,"DT_BaseCombatCharacter")){
  keep(f.life,base+0x300);keep(f.active,base+0x18f0);
 }
 if(exact(name,"DT_BaseAnimatingOverlay")){f.overlay=base+0xf78;keep(f.pose,base+0xec8);}
 // Animation layers live in a separate CUtlVector, reached by a proxy; their
 // offsets do not belong to the entity and repeat m_nSequence and m_flCycle.
 if(exact(name,"DT_OverlayVars") || exact(name,"DT_Animationlayer") || prefix(name,"_ST_") || prefix(name,"_LPT_"))return;
 for(int i=0;i<t.count && budget>0;i++){
  --budget;
  SendProp p;
  if(!copyBytes(t.props+i,&p,sizeof p))return;
  if((p.flags&0x140) || p.offset<0 || p.offset>65535-base)continue; // exclude / inside array
  int off=base+p.offset;
  // Dark Messiah's server.dll writes 6 for DPT_DataTable (public SDK: 5).
  // Array3 is a child table in this build. Prefer its actual entity offset.
  if(animating && off && readName(p.name,name,sizeof name) && exact(name,"m_flPoseParameter")){
   f.pose=off;continue;
  }
  if(p.type==6){walk(p.child,off,f,depth+1,budget);continue;}
  if(!off || (p.type!=0 && p.type!=1) || !readName(p.name,name,sizeof name))continue;
  if(p.type==1){
   if(exact(name,"m_flCycle"))keep(f.cycle,off);
   if(exact(name,"m_flPlaybackRate"))keep(f.rate,off);
  }else{
   if(exact(name,"m_nSequence"))keep(f.sequence,off);
   if(exact(name,"m_bClientSideAnimation"))keep(f.client,off);
   if(exact(name,"m_nNewSequenceParity"))keep(f.parity,off);
   if(exact(name,"m_nModelIndex"))keep(f.model,off);
   if(exact(name,"m_fEffects"))keep(f.effects,off);
   if(exact(name,"m_lifeState"))keep(f.life,off);
   if(exact(name,"m_bControlAnimation"))keep(f.control,off);
   if(exact(name,"m_hWeapon"))keep(f.weapon,off);
   if(exact(name,"m_iWorldModelIndex"))keep(f.worldModel,off);
   if(exact(name,"m_hActiveWeapon"))keep(f.active,off);
   if(exact(name,"m_hOwner"))keep(f.owner,off);
  }
 }
}
static struct Layout{ServerClass* key;Fields fields;} layouts[512];
static int used;
static const Fields* lookup(Network* net){
 ServerClass* key=net->serverClass();
 if(!key)return nullptr;
 for(int i=0;i<used;i++)if(layouts[i].key==key)return &layouts[i].fields;
 ServerClass sc;
 if(used==512 || !copyBytes(key,&sc,sizeof sc) || !sc.table)return nullptr;
 auto& entry=layouts[used++];
 entry.key=key;
 auto& f=entry.fields;
 for(U i=0;i<sizeof f;i++)((volatile char*)&f)[i]=0;
 int budget=8192;
 walk(sc.table,0,f,0,budget);
 return &f;
}
// Model indices are level-local. Do not retain pointers or cached failures.
// frame.seq increments halfway through GameFrame and skips some UI callbacks.
static struct ModelHash{U tick,hash;} modelHashes[2048];
static U modelTick;
static bool cacheModels;
static void beginModels(){
 if(!cacheModels || ++modelTick)return;
 // On wrap, invalidate old tags before reusing tick 1.
 for(auto& m:modelHashes)m.tick=0;
 ++modelTick;
}
static U indexHash(int index){
 if(!models || index<=0 || index>=2048)return 0;
 auto& cached=modelHashes[index];
 if(cacheModels && cached.tick==modelTick)return cached.hash;
 const void* m=models->model(index);
 char path[272];
 if(!m || !readName(models->name(m),path,sizeof path) || !path[0])return 0;
 U h=2166136261u;
 for(const unsigned char* s=(const unsigned char*)path;*s;s++){
  U c=*s;
  if(c>='A' && c<='Z')c+=32;
  if(c=='\\')c='/';
  h=(h^c)*16777619u;
 }
 if(cacheModels && h)cached={modelTick,h};
 return h;
}
static U modelHash(const void* base,int offset){
 int index;
 return field(base,offset,index)?indexHash(index):0;
}
// darkm CBaseEntity: GetBaseEntity returns this (22019b90), network
// property at +454 (22019b80), class name at +11c (221d1b60).
// Cache the copied string only for the lifetime of this edict.
static struct ClassName{Entity* ent;int serial;char name[64];
 int spellKind; // -1 until the copied name is classified
} classes[2048];
static const char* className(const Edict& e,int id){
 auto& c=classes[id];
 if((e.flags&6)!=4 || !e.ent || !e.net || (U)e.net!=(U)e.ent+0x454){
  c.ent=nullptr;return nullptr;
 }
 if(c.ent!=e.ent || c.serial!=e.serial){
  c.ent=nullptr;
  const char* p;
  if(!field(e.ent,0x11c,p) || !readName(p,c.name,sizeof c.name) || !*c.name)return nullptr;
  c.serial=e.serial;c.ent=e.ent;c.spellKind=-1;
 }
 return c.name;
}
static U weaponHash(Edict* list,int length,U handle,bool worldOnly=false,U* bodyFlags=nullptr){
 int id=handle&4095; // darkm NUM_ENT_ENTRY_BITS = 12
 if(!id || id>=length)return 0;
 auto& e=list[id];
 U actual;
 const char* name=className(e,id);
 U flags;Entity* owner;
 if(!name || !prefix(name,"weapon_") || !field(e.ent,0x32c,flags) || (flags&1) ||
    !field(e.net,8,owner) || owner!=e.ent || !field(e.ent,0x768,actual) || actual!=handle)return 0; // 22019bf0
 auto f=lookup(e.net);
 if(!f)return 0;
 unsigned char control;
 if(bodyFlags && field(e.ent,f->control,control) && control<=1)
  *bodyFlags|=64u | (control?32u:0u); // 224e0f3b, 224e0300
 int world;
 U hash=field(e.ent,f->worldModel,world)?indexHash(world):0; // 224d96db, 224d6af2
 return (hash || worldOnly)?hash:modelHash(e.ent,f->model);
}
static bool finite(const Vec& v){
 return v.x>=-1e6f&&v.x<=1e6f&&v.y>=-1e6f&&v.y<=1e6f&&v.z>=-1e6f&&v.z<=1e6f;
}
// CRagdollProp: 22343cc6..22343d53 indexes bone matrices by MDL bone
// and fills the two world arrays. Also 22348b7a and 22341d1c..22341d57.
// Keep scratch off the callback stack. Never follow physics object pointers.
static void readRagdoll(Edict* list,int length,int id,const Vec& pos,const Vec& rot){
 if(ragCount>=ragLimit)return;
 const auto& e=list[id];
 // CRagGib derives from CBaseAnimating, not CRagdollProp. It carries
 // one rigid entity transform (2214e515..53b), no ragdoll arrays.
 if(exact(classes[id].name,"raggib")){
  U model=modelHash(e.ent,0x278);
  if(!model)return;
  auto& r=ragdolls[ragCount++];
  r.header={id,e.serial,model,0,0,1};
  r.bones[0]={0,pos,rot};
  return;
 }
 int n;
 if(!field(e.ent,0xff8,n) || n<1 || n>32)return; // 22342b28, 2234448f
 static struct RagState{
  int bone[32];char gap[0x139c-0x1380];Vec pos[32],rot[32];
 } state;
 static_assert(__builtin_offsetof(RagState,rot)==0x151c-0x1300);
 if(!copyBytes((const char*)e.ent+0x1300,&state,sizeof state))return;
 auto& rag=ragdolls[ragCount];
 U count=0;
 for(int i=0;i<n;i++){
  int bone=state.bone[i];
  if(bone<0 || bone>=256 || !finite(state.pos[i]) || !finite(state.rot[i]))continue;
  bool duplicate=false;
  for(U j=0;j<count;j++)if(rag.bones[j].bone==bone)duplicate=true;
  if(duplicate)continue;
  rag.bones[count++]={bone,state.pos[i],state.rot[i]};
 }
 if(!count)return;
 U model=modelHash(e.ent,0x278); // DT_BaseEntity, 223bdd8e / 223bca11
 if(!model)return;
 auto& h=rag.header;
 h={id,e.serial,model,0,0,count};
 U handle;
 if(field(e.ent,0x16a0,handle)){ // m_hUnragdoll, 22340807 / 22340600
  int npc=handle&4095;
  if(npc>0 && npc<length){
   const auto& ref=list[npc];
   const char* name=className(ref,npc);
   U actual;
   if(name && prefix(name,"npc_") && field(ref.ent,0x768,actual) && actual==handle){
    h.npc=npc;h.npcSerial=ref.serial;
   }
  }
 }
 ++ragCount;
}
// Track spawn age even outside the 950-unit reporting radius.
struct RagHistory{int serial;U firstMs,lastQ;bool seen,selected;U moved;Vec pos,rot,root;bool sampled;};
static RagHistory history[2048];
struct RagCandidate{int id;bool moving,fresh;float score;U age;Vec pos,rot;};
static RagCandidate candidates[2048];
static int numCandidates;
static bool changed(Vec a,Vec b){
 float x=a.x-b.x,y=a.y-b.y,z=a.z-b.z;
 return x*x+y*y+z*z>.0025f;
}
static void trackRag(int id,int serial,const Vec& pos,const Vec& rot){
 auto& h=history[id];
 if(!h.seen || h.serial!=serial){
  h.serial=serial;h.firstMs=h.moved=frame.ms;h.lastQ=frame.seq;
  h.seen=true;h.selected=h.sampled=false;h.pos=pos;h.rot=rot;
 }
 if(changed(pos,h.pos)||changed(rot,h.rot)){h.moved=frame.ms;h.pos=pos;h.rot=rot;}
 bool retained=h.selected && h.lastQ==frame.seq;
 h.selected=false;
 if(!frame.count || frame.data[0].id!=1)return;
 Vec p=frame.data[0].pos;
 float x=pos.x-p.x,y=pos.y-p.y,z=pos.z-p.z;
 float d2=x*x+y*y+z*z;
 bool fresh=frame.ms-h.firstMs<5000u;
 bool moving=ragLimit>4 && frame.ms-h.moved<600;
 if(!fresh && !moving && d2>950.f*950.f)return;
 // Spread idle refreshes over eight ticks. Recheck a moving bone even
 // when the edict transform stays fixed.
 if(ragLimit>4 && !moving && ((frame.seq+id)&7))return;
 // A replacement in the same age group must be at least 10% closer.
 candidates[numCandidates++]={id,moving,fresh,d2*(retained?.81f:1.f),frame.seq-h.lastQ,pos,rot};
}
static void selectRags(Edict* list,int length){
 // Stable ties by edict index. Validate only the selected candidates plus any rejects.
 for(int i=0;i<numCandidates && ragCount<ragLimit;i++){
  int best=i;
  for(int j=i+1;j<numCandidates;j++){
   auto& a=candidates[j];auto& b=candidates[best];
   if(a.moving!=b.moving){if(a.moving)best=j;continue;}
   // Reserve one rotating slot every fourth frame to avoid starving parts.
   if(ragCount+1==ragLimit && (frame.seq&3)==0 && a.age!=b.age){
    if(a.age>b.age)best=j;
    continue;
   }
   if(a.fresh!=b.fresh?a.fresh:(a.score<b.score || (a.score==b.score && a.id<b.id)))best=j;
  }
  const auto& pick=candidates[best];
  int id=pick.id;
  U before=ragCount;
  readRagdoll(list,length,id,pick.pos,pick.rot);
  candidates[best]=candidates[i];
  if(ragCount>before){
   auto& h=history[id];h.selected=true;h.lastQ=frame.seq;
   Vec root=ragdolls[before].bones[0].pos;
   if(!h.sampled||changed(root,h.root)){h.root=root;h.sampled=true;h.moved=frame.ms;}
  }
 }
}
// CBasePlayer: what the player does (Docs/ANIMACJA.md, AC01). RB_ACTION=0: not read.
// m_PlayerCombatMove 20f8, ...Parallel 2100, m_iNumMoulinet 2108, m_iActiveLayer 2110.
struct Action{U magic;int move,parallel,combo,layer;};
static_assert(sizeof(Action)==20);
static Action act; // magic 0: unknown
static void readAction(const void* player){
 static int on=-1;
 if(on<0){
  char value[4];
  on=GetEnvironmentVariableA("RB_ACTION",value,sizeof value)==1 && value[0]=='0'?0:1;
 }
 act={0,0,0,0,-1};
 Action a={0x31304341,0,0,0,-1};
 if(!on || !field(player,0x20f8,a.move) || !field(player,0x2100,a.parallel) || !field(player,0x2108,a.combo) ||
    !field(player,0x2110,a.layer) || a.move<0 || a.move>409 || a.parallel<0 || a.parallel>409 ||
    a.combo<0 || a.combo>15 || a.layer<-1 || a.layer>14)return;
 act=a;
}
// Resolve extensions only after late viewmodels have displaced any excess NPCs.
static struct AnimSource{const void* base;const Fields* fields;} sources[32];
static Layer layers[128];
static Pose poses[32];
static bool readPose(const AnimSource& src,const AnimRecord& r,Pose& out){
 int off=src.fields->pose;
 if(off<=0 || off>65535 || !copyBytes((const char*)src.base+off,out.param,sizeof out.param))return false;
 for(float v:out.param)if(!(v>=0 && v<=1))return false;
 out.id=r.id;out.serial=r.serial;return true;
}
// darkm Win32: vector iteration at 223a173e/1750/1996 and 223a2c07/2c2b/2c76.
// Advance (223a0e90) and allocation (223a2c99) use the same layer layout.
struct OverlayVector{const void* data;int capacity,grow,count;};
struct SourceLayer{
 U flags;
 unsigned char finished,looping,pad[2];
 int sequence;
 float cycle,previous,rate,weight;
 U unused[6];
 int order;
 U tail[2];
};
static_assert(sizeof(OverlayVector)==16 && sizeof(SourceLayer)==64);
static_assert(__builtin_offsetof(SourceLayer,order)==0x34 && __builtin_offsetof(SourceLayer,weight)==0x18);
static void readLayers(const AnimSource& src,const AnimRecord& r,U& count){
 OverlayVector v;
 if(count>=128 || !field(src.base,src.fields->overlay,v) || !v.data ||
    v.count<1 || v.count>15 || v.count>v.capacity)return;
 SourceLayer data[15];
 if(!copyBytes(v.data,data,v.count*sizeof(SourceLayer)))return;
 // Build a sorted index before truncating so even the last entity keeps
 // the lowest orders. Empty slots have order 15.
 const bool action=act.magic && (r.flags&1); // the slot and the current action of the hands
 const SourceLayer* sorted[15];
 int n=0;
 for(int i=0;i<v.count;i++){
  const auto& l=data[i];
  if(!(l.flags&1) || l.sequence<0 || l.sequence>65535 || l.order<0 || l.order>=15 ||
     l.looping>1 || l.finished>1 || !(l.cycle>=0 && l.cycle<=1) ||
     !(l.weight>0 && l.weight<=1) || !(l.rate>=-4 && l.rate<=12))continue;
  int j=n++;
  while(j && sorted[j-1]->order>l.order){sorted[j]=sorted[j-1];--j;}
  sorted[j]=&l;
 }
 for(int i=0;i<n && count<128;i++){
  const auto& l=*sorted[i];
  layers[count++]={r.id,r.serial,l.sequence,l.order,l.cycle,l.weight,l.rate,
                   1u | (l.looping?2u:0u) | (l.finished?4u:0u) |
                   (action?16u | U(&l-data)<<8 | (&l-data==act.layer?8u:0u):0u)};
 }
}
static void append(char*& dst,const void* src,U n){
 // Variable-length copies without CRT memcpy.
 for(U i=0;i<n;i++)*(volatile char*)dst++=((const char*)src)[i];
}
#include "frame_timing.h"
// Include the existing hand/face logs and all datagrams in the same counters.
#define WriteFile frameTiming.write
#define sendto frameTiming.send
// Manual sessions only. Write complete length-prefixed datagrams in batches.
// CREATE_NEW protects existing files. A write failure disables recording only.
static struct Capture{
 void* file;
 U total,used,last;
 char data[128*1024];
 void open(){
  char enabled[4],path[1024];
  if(GetEnvironmentVariableA("RB_MANUAL_L00",enabled,sizeof enabled)!=1 || enabled[0]!='1')return;
  U n=GetEnvironmentVariableA("RB_CAPTURE",path,sizeof path);
  if(!n || n>=sizeof path)return;
  file=CreateFileA(path,0x40000000,1,nullptr,1,0x80,nullptr);
  if(file==(void*)-1)file=nullptr;
  total=used=0;last=GetTickCount();
 }
 void flush(){
  if(!file || !used)return;
  U written;
  if(!WriteFile(file,data,used,&written,nullptr) || written!=used){
   CloseHandle(file);file=nullptr;
  }
  used=0;last=frame.ms;
 }
 void close(){
  flush();
  if(file){CloseHandle(file);file=nullptr;}
 }
 void record(const void* packet,U size){
  if(!file || size>sizeof data-4)return;
  if(total+4+size>256u*1024*1024){close();return;}
  if(used+4+size>sizeof data || frame.ms-last>=250)flush();
  if(!file)return;
  char* dst=data+used;
  append(dst,&size,4);append(dst,packet,size);
  used+=4+size;total+=4+size;
 }
} capture;
static void block(char*& dst,U magic,U count,const void* rows,U stride){
 if(!count)return;
 BlockHeader h={magic,count};
 append(dst,&h,sizeof h);append(dst,rows,count*stride);
}
static int finishAnimation(){
 U nl=0,np=0;
 // Prioritize the viewmodel and player under the global layer cap.
 for(int pass=0;pass<2;pass++)for(U i=0;i<anim.header.count;i++){
  const auto& r=anim.data[i];
  if(((r.flags&17)!=0)!=(pass==0))continue;
  if(readPose(sources[i],r,poses[np]))++np;
  readLayers(sources[i],r,nl);
 }
 char* dst=(char*)&anim+sizeof(AnimHeader)+anim.header.count*sizeof(AnimRecord);
 block(dst,0x31304c41,nl,layers,sizeof(Layer));
 block(dst,0x31305041,np,poses,sizeof(Pose));
 if(ragCount){
  BlockHeader h={0x31304752,ragCount};
  append(dst,&h,sizeof h);
  for(U i=0;i<ragCount;i++){
   const auto& rag=ragdolls[i];
   append(dst,&rag,sizeof(RagHeader)+rag.header.count*sizeof(RagBone));
  }
 }
 return int(dst-(char*)&anim);
}
// origin()/angles() can invoke CalcAbsolutePosition and change the game
// (220e8a43, 220e91e5, 223bfbc5). For dirty unparented entities the game
// copies local coordinates verbatim (223bfc17). For parented entities
// use the last world transform until the engine updates it.
// Both snapshot and worldTransform read [0x32c,0x768) of CBaseEntity.
// Includes the network owner used by GetServerClass (221d1880).
struct EntityState{
 U flags,gameFlags;char gap0[0x3e0-0x334];
 signed char attachment;char pad[3];U parent;char gap1[0x3f8-0x3e8];
 Vec lo,hi;U solid;unsigned char solidFlags;char gap2[0x45c-0x415];
 Entity* owner;char gap3[0x6c4-0x460];
 Vec pos;char gap4[0x744-0x6d0];
 Vec rot,localPos,localRot;
};
static_assert(sizeof(EntityState)==0x768-0x32c &&
 __builtin_offsetof(EntityState,gameFlags)==0x330-0x32c &&
 __builtin_offsetof(EntityState,attachment)==0x3e0-0x32c &&
 __builtin_offsetof(EntityState,parent)==0x3e4-0x32c &&
 __builtin_offsetof(EntityState,lo)==0x3f8-0x32c &&
 __builtin_offsetof(EntityState,hi)==0x404-0x32c &&
 __builtin_offsetof(EntityState,solid)==0x410-0x32c &&
 __builtin_offsetof(EntityState,solidFlags)==0x414-0x32c &&
 __builtin_offsetof(EntityState,owner)==0x45c-0x32c &&
 __builtin_offsetof(EntityState,pos)==0x6c4-0x32c &&
 __builtin_offsetof(EntityState,rot)==0x744-0x32c &&
 __builtin_offsetof(EntityState,localPos)==0x750-0x32c &&
 __builtin_offsetof(EntityState,localRot)==0x75c-0x32c);
struct Snapshot{Vec pos,rot,lo,hi,modelRot;};
// Include health in the same protected read only for actors requesting it.
struct RawSnapshot{float health;char gap[0x32c-0x314];EntityState state;};
static_assert(__builtin_offsetof(RawSnapshot,state)==0x32c-0x310 && sizeof(RawSnapshot)==0x768-0x310);
static bool snapshot(const void* base,Snapshot& s,RawSnapshot& raw,bool rigid,bool withHealth=false){
 EntityState& b=raw.state;
 if(!withHealth || !copyBytes((const char*)base+0x310,&raw,sizeof raw)){
  raw.health=1e7f; // invalid HP must not suppress the original pose
  if(!copyBytes((const char*)base+0x32c,&b,sizeof b))return false;
 }
 if(b.owner!=base || (b.flags&1))return false;
 bool local=(b.flags&0x800) && b.parent==~0u;
 s.pos=local?b.localPos:b.pos;
 s.lo=b.lo;s.hi=b.hi;
 // SOLID_BBOX and FSOLID_FORCE_WORLD_ALIGNED constrain the hull only.
 // Preserve entity angles for AN01 even when RB01 needs an axis-aligned box.
 s.modelRot=local?b.localRot:b.rot;
 if(!rigid && ((b.solidFlags&0x40) || b.solid==2 || !b.solid))s.rot={0,0,0};
 else s.rot=s.modelRot;
 return finite(s.pos)&&finite(s.rot)&&finite(s.lo)&&finite(s.hi);
}
static bool snapshot(const void* base,Snapshot& s){
 RawSnapshot b;
 return snapshot(base,s,b,false);
}
// L01_A mechanisms (RB_L01_MECH=0: off). A door grid, crank or lever hangs on
// an invisible brush. Source leaves the world transform of such a child dirty
// until someone asks for it, so compose it here as CalcAbsolutePosition does
// (223bfb90): parent to world, times the local transform.
static bool mechanisms,reuseMechanismState;
// maps.h: the mark replaces RB01 in the sample header; the archive normalizes
// it back. Everything after L00 shares the mechanisms, the samples while paused
// and PA01. A map that is not ready sends nothing.
static constexpr U fourcc(const char* s){return U((unsigned char)s[0])|U((unsigned char)s[1])<<8|U((unsigned char)s[2])<<16|U((unsigned char)s[3])<<24;}
static constexpr U FirstMap=0x31304252; // RB01
// people: NP01 also carries the living (the L00 and L01_A datagrams stay as they were).
static constexpr struct Level{const char* name;U mark;bool ready,people;} levels[]={
#define ASHEN_MAP(Name,Tag,Mark,Folder,Ready,Living,Day) {Name,fourcc(Mark),Ready!=0,Living!=0},
#include "maps.h"
#undef ASHEN_MAP
};
static_assert(levels[0].mark==FirstMap,"maps.h starts with L00");
static bool levelPeople;
static bool laterMap(){return frame.magic!=FirstMap;}
static bool levelNamed(const char* map,const char* name,bool path){
 if(!map)return false;
 auto lower=[](char c){return c>='A'&&c<='Z'?char(c+32):c;};
 for(;*name;++name,++map)if(lower(*map)!=lower(*name))return false;
 return !*map || (path && (*map=='/'||*map=='\\'||*map=='.'));
}
static float sine(float d,float& c){
 double s,k;
 __asm__ __volatile__("fsincos":"=t"(k),"=u"(s):"0"(double(d)*0.017453292519943295));
 c=float(k);return float(s);
}
static float degrees(float y,float x){
 double a;
 __asm__ __volatile__("fpatan":"=t"(a):"0"(double(x)),"u"(double(y)):"st(1)");
 return float(a*57.29577951308232);
}
static float root(float v){
 double r;
 __asm__ __volatile__("fsqrt":"=t"(r):"0"(double(v)));
 return float(r);
}
struct Basis{float m[3][3];};
static Basis basis(const Vec& a){ // AngleMatrix: pitch, yaw, roll
 float cp,cy,cr,sp=sine(a.x,cp),sy=sine(a.y,cy),sr=sine(a.z,cr);
 return {{{cp*cy,sr*sp*cy-cr*sy,cr*sp*cy+sr*sy},{cp*sy,sr*sp*sy+cr*cy,cr*sp*sy-sr*cy},{-sp,sr*cp,cr*cp}}};
}
static bool worldTransform(Edict* list,int length,const void* base,Vec& pos,Vec& rot,int depth=0);
static bool composeTransform(Edict* list,int length,const EntityState& b,Vec& pos,Vec& rot,int depth){
 if(!(b.flags&0x800)){pos=b.pos;rot=b.rot;}
 else if(b.parent==~0u){pos=b.localPos;rot=b.localRot;}
 else{
  int id=b.parent&4095;U actual;Vec at,turn;
  if(b.attachment || !id || id>=length || !className(list[id],id) || !field(list[id].ent,0x768,actual) ||
     actual!=b.parent || !worldTransform(list,length,list[id].ent,at,turn,depth+1))return false;
  Basis p=basis(turn),l=basis(b.localRot),w;
  const Vec& o=b.localPos;
  float moved[3];
  for(int i=0;i<3;i++){
   moved[i]=p.m[i][0]*o.x+p.m[i][1]*o.y+p.m[i][2]*o.z;
   for(int j=0;j<3;j++)w.m[i][j]=p.m[i][0]*l.m[0][j]+p.m[i][1]*l.m[1][j]+p.m[i][2]*l.m[2][j];
  }
  pos={at.x+moved[0],at.y+moved[1],at.z+moved[2]};
  float flat=root(w.m[0][0]*w.m[0][0]+w.m[1][0]*w.m[1][0]); // MatrixAngles
  rot.x=degrees(-w.m[2][0],flat);
  if(flat>.001f){rot.y=degrees(w.m[1][0],w.m[0][0]);rot.z=degrees(w.m[2][1],w.m[2][2]);}
  else{rot.y=degrees(-w.m[0][1],w.m[1][1]);rot.z=0;}
 }
 return finite(pos)&&finite(rot);
}
static bool worldTransform(Edict* list,int length,const void* base,Vec& pos,Vec& rot,int depth){
 EntityState b;
 if(depth>6 || !copyBytes((const char*)base+0x32c,&b,sizeof b))return false;
 return composeTransform(list,length,b,pos,rot,depth);
}
static void mechanism(Edict* list,int length,const void* base,bool prop,Snapshot& s,const EntityState& state){
 Vec pos,rot;
 bool turned=prop || s.rot.x || s.rot.y || s.rot.z;
 bool ok=reuseMechanismState?composeTransform(list,length,state,pos,rot,0):worldTransform(list,length,base,pos,rot);
 if(ok){s.pos=pos;s.modelRot=rot;}
 if(!turned)return;
 s.rot=s.modelRot;
 // Props without collision used to report no angles, and entities.py takes
 // three zeros for "unknown": a door that ends at yaw 0 must not look so.
 if(prop && !s.rot.x && !s.rot.y && !s.rot.z)s.rot.y=360;
}
// DT_BasePlayer::m_vAngleCombo, 2242632b. XY angles, Z scalar
// (2244e25c, 2244e461..4b0). Reserved word on body only.
static U combo(const void* base){
 Vec v;
 if(!field(base,0x1f60,v) || !finite(v) || !(v.z>=0 && v.z<=1))return 0;
 int pitch=int(v.x*(4096.f/360.f)),yaw=int(v.y*(4096.f/360.f));
 U blend=U(v.z*255.f+.5f);
 return (U(pitch)&4095u) | ((U(yaw)&4095u)<<12) | (blend<<24);
}
static U playerWeapon;
// L01_A has more NPCs than records: a higher rank gives way first. Hidden and
// modelless ones (bullseyes) go before any visible body, then the farthest.
// RB_ANIM_NEAR=0 keeps the old choice by entity number.
static bool animNear=true;
static float animRank(U model,bool hidden,const Vec& at){
 const Vec& p=anim.data[0].pos; // the player is entity 1, always the first record
 float x=at.x-p.x,y=at.y-p.y,z=at.z-p.z;
 return x*x+y*y+z*z+(!model || hidden?1e12f:0.f);
}
// The record to overwrite, or 32 when all of them matter more than `rank`.
static U replaceable(float rank){
 if(!animNear){
  if(rank>=0)return 32;
  for(U i=32;i--;)if(!(anim.data[i].flags&17))return i;
  return 32;
 }
 U worst=32;
 for(U i=0;i<32;i++){
  const auto& r=anim.data[i];
  if(r.flags&17)continue;
  float other=animRank(r.model,(r.flags&8)!=0,r.pos);
  if(other>rank){rank=other;worst=i;}
 }
 return worst;
}
static void animation(Edict* list,int length,int id,bool view,const Snapshot& snap,const Fields* f){
 auto& e=list[id];
 if(!f || !f->sequence)return;
 const void* base=e.ent;
 U owner;
 if(view && field(base,f->owner,owner) && (owner&4095)!=1)return;
 int seq;
 if(!field(base,f->sequence,seq) || seq<0 || seq>65535)return;
 // At capacity keep the player, a late viewmodel and the nearest visible NPCs.
 int effects;
 bool hidden=field(base,f->effects,effects) && (effects&32);
 U slot=anim.header.count;
 if(slot==32){
  slot=replaceable(view?-1.f:animRank(modelHash(base,f->model),hidden,snap.pos));
  if(slot==32)return;
 }else ++anim.header.count;
 sources[slot]={base,f};
 auto& r=anim.data[slot];
 r.id=id;r.serial=e.serial;r.model=modelHash(base,f->model);r.sequence=seq;
 r.flags=view?1:(id==1?16:0);r.cycle=0;r.rate=1;r.parity=0;r.weapon=0;r.reserved=id==1?combo(base):0;
 float value;
 if(field(base,f->rate,value) && value>=-4 && value<=12)r.rate=value;
 field(base,f->parity,r.parity);
 unsigned char client;int life;
 if(!view && field(base,f->client,client) && !client && field(base,f->cycle,value) && value>=0 && value<=1){
  r.cycle=value;r.flags|=2;
 }
 if(!view && field(base,f->life,life) && (life==1 || life==2))r.flags|=4;
 if(hidden)r.flags|=8;
 U handle;
 if(!view && field(base,f->active,handle)){
  if(id==1)playerWeapon=weaponHash(list,length,handle,false,&r.flags);
  else r.weapon=weaponHash(list,length,handle,true);
 }
 if(view){
  if(field(base,f->weapon,handle))r.weapon=weaponHash(list,length,handle);
  if(!r.weapon)r.weapon=playerWeapon;
  if(!r.weapon && field(base,f->active,handle))r.weapon=weaponHash(list,length,handle);
 }
 if(view && act.magic)r.reserved=0x80000000u | U(act.move) | U(act.parallel)<<10 | U(act.combo)<<20;
 r.pos=snap.pos;r.rot=(!view && id!=1 && finite(snap.modelRot))?snap.modelRot:snap.rot;
}
// A guard that dies or is disarmed leaves the weapon on the ground as an
// entity of its own: no parent, not hidden, world coordinates (seen in the
// saves). Sent as an ordinary record, at most eight. RB_DROPPED=0: off.
static bool droppedWeapons=true;
static U droppedCount;
static void dropped(Edict* list,int length,int id,const char* n,const Snapshot& snap){
 U parent;int effects;
 if(!droppedWeapons || droppedCount>=8 || anim.header.count<1 || anim.header.count>=32 ||
    !(exact(n,"weapon_arx_short_sword") || exact(n,"weapon_arxcrossbow")) ||
    !field(list[id].ent,0x3e4,parent) || parent!=~0u)return;
 auto f=lookup(list[id].net);
 if(!f || !f->model || !field(list[id].ent,f->effects,effects) || (effects&32) ||
    animRank(1,false,snap.pos)>1400.f*1400.f)return;
 U before=anim.header.count;
 animation(list,length,id,false,snap,f);
 droppedCount+=anim.header.count-before;
}
// Helmets and shields are weapon_mm_* entities of their own, parented to the
// NPC (attachments Helmet and LeftShield; seen in the L01_A save). Their model
// goes into the unused `reserved` word of the NPC's record: high 16 bits of
// the helmet hash in the low half, of the shield hash in the high half.
// RB_NPC_GEAR=0: off.
static bool npcGear=true;
static struct Gear{int npc,serial;U bits;} gear[64];
static U gearCount;
static void noteGear(Edict* list,int length,int id,const char* n){
 bool helmet=prefix(n,"weapon_mm_helmet");
 U parent,actual;int effects;
 if(!npcGear || gearCount>=64 || !(helmet || prefix(n,"weapon_mm_shield")) ||
    !field(list[id].ent,0x3e4,parent) || parent==~0u)return;
 int npc=parent&4095;
 if(!npc || npc>=length)return;
 const char* owner=className(list[npc],npc);
 auto f=lookup(list[id].net);
 if(!owner || !prefix(owner,"npc_") || !field(list[npc].ent,0x768,actual) || actual!=parent ||
    !f || !f->model || !field(list[id].ent,f->effects,effects) || (effects&32))return;
 int world;
 U h=field(list[id].ent,f->worldModel,world)?indexHash(world):0;
 if(!h)h=modelHash(list[id].ent,f->model);
 if(h)gear[gearCount++]={npc,list[npc].serial,helmet?h>>16:h&0xffff0000u};
}
static void applyGear(){
 for(U g=0;g<gearCount;g++)for(U i=0;i<anim.header.count;i++){
  auto& r=anim.data[i];
  if(r.id==gear[g].npc && r.serial==gear[g].serial && r.id>1 && !(r.flags&1))r.reserved|=gear[g].bits;
 }
}
// PA01: the same records for the L01_A props whose motion is an animation, at
// any distance (the wall falls 1200 units away). To the AN01 port; UE builds
// without it ignore the datagram. The list is Tools/l01_entities.py RIGS.
static struct PropPacket{AnimHeader header;AnimRecord data[16];} props;
static constexpr U pathHash(const char* s){
 U h=2166136261u;
 for(;*s;s++)h=(h^(unsigned char)*s)*16777619u;
 return h;
}
static struct KnownProp{Entity* ent;int serial;U model;} knownProps[2048]; // a model never changes
static bool propRecord(const Edict& e,int id,const char* n,const Snapshot& snap){
 static constexpr U models[]={
  pathHash("models/props/furnitures/doors/door_tw01_anim.mdl"),
  pathHash("models/props/archi/kr/kr_drawbridge/kr_drawbridge.mdl"),
  pathHash("models/props/archi/kr/kr_doors/kr_door_baricade.mdl"),
  pathHash("models/props/archi/l01/l01_brk_wall/l01_brk_wall.mdl"),
  pathHash("models/props/archi/kr/l11_dragonstatue1.mdl"),
  pathHash("models/props/tools/humans/balistanose.mdl"),
  pathHash("models/props/tools/humans/balista.mdl"),
  pathHash("models/props/archi/l01/l01_chimney_animated.mdl")};
 if(!mechanisms || !laterMap() || !(exact(n,"npc_furniture") || prefix(n,"prop_dynamic") || exact(n,"prop_physics")))return false;
 auto& k=knownProps[id];
 auto f=lookup(e.net);
 if(!f || !f->sequence)return false;
 if(k.ent!=e.ent || k.serial!=e.serial){
  U h=modelHash(e.ent,f->model);
  if(!h)return false;
  k={e.ent,e.serial,0};
  for(U m:models)if(m==h)k.model=h;
 }
 int seq,effects;
 if(!k.model || props.header.count>=16 || !field(e.ent,f->sequence,seq) || seq<0 || seq>65535)return false;
 auto& r=props.data[props.header.count++];
 r.id=id;r.serial=e.serial;r.model=k.model;r.sequence=seq;
 r.flags=0;r.cycle=0;r.rate=1;r.parity=0;r.weapon=r.reserved=0;
 float value;unsigned char client;
 if(field(e.ent,f->rate,value) && value>=-4 && value<=12)r.rate=value;
 field(e.ent,f->parity,r.parity);
 if(field(e.ent,f->client,client) && !client && field(e.ent,f->cycle,value) && value>=0 && value<=1){r.cycle=value;r.flags|=2;}
 if(field(e.ent,f->effects,effects) && (effects&32))r.flags|=8;
 r.pos=snap.pos;r.rot=snap.modelRot;
 return true;
}
// Separate datagram: old RB01 readers require an exact length.
static unsigned char playerDest[16]={2,0,0x6d,0x76,127,0,0,1}; // 28022
struct Resource{float current,maximum;};
struct PlayerState{
 U magic,q,ms;int serial;U flags;int command,tick;
 Vec eye,angles;Resource health,mana,stamina,adrenaline;U hpFlags;
};
static_assert(sizeof(PlayerState)==88);
static bool resource(const void* base,int current,int maximum,Resource& out){
 float v,m;
 if(!field(base,current,v) || !field(base,maximum,m) ||
    !(v>=-1e6f && v<=1e6f && m>0 && m<=1e6f))return false;
 out={v<0?0:v,m};return true;
}
struct NpcState{int id,serial;float health,damageTime,playerDamageTime;U blockLayer;};
static_assert(sizeof(NpcState)==24);
static struct PlayerPacket{PlayerState player;BlockHeader npc;NpcState data[32];} ps;
static_assert(sizeof(PlayerPacket)==864);
static char psOut[sizeof(PlayerPacket)+sizeof(Action)];
struct DamageTimes{float any,player;};
#if ASHEN_ANIM
// VS01 shares the AN01 clock and socket, but has its own actor list. NP01
// keeps its original class filter and the biped-only block layer.
struct Vital{int id,serial;U flags;float health;DamageTimes times;U shield;Vec pos;};
static_assert(sizeof(Vital)==40);
static struct Vitals{
 AnimHeader header;Vital data[512];
} vitals;
static_assert(sizeof(Vitals)<=sizeof(AnimPacket));
static bool sendHealth,sendFire,sendShield;
static void vitalState(Edict* list,int length,int id,const Fields& f,const Vec& pos,const RawSnapshot& raw){
 const bool player=id==1;
 if((!player && !f.ai) || vitals.header.count>=512)return;
 const auto& e=list[id];
 Vital& v=vitals.data[vitals.header.count];
 v.id=id;v.serial=e.serial;v.pos=pos;v.flags=v.shield=0;v.health=0;v.times={0,0};
 // 223cc618: CBaseEntity::m_fHealth. 222a3e05/66: CAI_BaseNPC times.
 // On a player +1c98 is m_StuckLast, CHL2_Player uses +5948 (223f7352).
 if(sendHealth){
  if(raw.health>=-1e6f && raw.health<=1e6f){v.health=raw.health;v.flags|=1;}
  DamageTimes t={0,0};
  if((player?(f.hl2Player && field(e.ent,0x5948,t.any)):field(e.ent,0x1c98,t)) &&
     finite({t.any,t.player,0})){v.times=t;v.flags|=2;}
 }
 // 2239f7c6 checks bit 27 before casting m_hEffectEntity to CEntityFlame.
 // 2239ef0d sets it via 223d6b80. Already in the protected snapshot.
 if(sendFire)v.flags|=4u|((raw.state.gameFlags&0x08000000u)?8u:0u);
 if(player && sendShield){
  U h;
  if(field(e.ent,0x18f4,h)){ // m_hActiveShield, 223a606d
   if(h==~0u)v.flags|=16; // explicitly unequipped, unlike a failed lookup
   else{
    int item=int(h&4095);
    const char* n=item && item<length?className(list[item],item):nullptr;
    if(n && (prefix(n,"weapon_mm_shield") || exact(n,"weapon_arxshield"))){
     v.shield=weaponHash(list,length,h); // includes the complete handle check
     if(v.shield)v.flags|=16;
    }
   }
  }
 }
 if(v.flags)++vitals.header.count;
}
#endif
static void npcState(const Edict& e,const Item& b){
 // Only classes verified by RTTI to derive from CMM_NPC_BaseBiped; CNPC_Crow is
 // a plain CAI_BaseNPC and ends before the block layer.
 static constexpr const char* people[]={"npc_human_guard","npc_human_guard_bow","npc_villager_male",
  "npc_villager_female","npc_Leanna","npc_wizard"};
 bool crow=levelPeople && exact(b.name,"npc_crow");
 bool known=crow || exact(b.name,"npc_undead") || exact(b.name,"npc_Phenrig") ||
            exact(b.name,"npc_necro_guard") || exact(b.name,"npc_necro_guard_bow");
 if(levelPeople)for(auto* n:people)known=known || exact(b.name,n);
 if(!known || ps.npc.count>=32)return;
 DamageTimes times;
 float health;
 unsigned char layer=0;
 // CAI_BaseNPC 222a3e05/66, 2229cbd2/cc00. BaseBiped 222aa76c, 222a9371.
#if ASHEN_ANIM
 const Vital* v=vitals.header.count?&vitals.data[vitals.header.count-1]:nullptr;
 if(v && v->id==b.id && (v->flags&3)==3){health=v->health;times=v->times;}
 else
#endif
 if(!field(e.ent,0x310,health) || !field(e.ent,0x1c98,times))return;
 if((!crow && !field(e.ent,0x3af4,layer)) ||
    layer>1 || !finite({health,times.any,times.player}))return;
 // player_state.py drops the whole sample, camera included, over such a value.
 const float sent[]={health,times.any,times.player};
 if(levelPeople)for(float v:sent)if(v>1e6f || v<-1e6f)return;
 ps.data[ps.npc.count++]={b.id,b.serial,health,times.any,times.player,layer};
}
static void headView(const Vec& offset,Vec& eye,Vec& angles);
static void sendPlayer(U fd,const Edict& e,const Vec& pos){
 const void* base=e.ent;
 auto& p=ps.player;
 for(U i=0;i<sizeof p;i++)((volatile char*)&p)[i]=0;
 p.magic=0x31305350;p.q=frame.seq;p.ms=frame.ms;p.serial=e.serial;
 // Player SendTable 22425c0f..22425e1d. Health is float in darkm.
 if(resource(base,0x310,0x30c,p.health))p.hpFlags|=1;
 if(resource(base,0x29bc,0x29b0,p.mana))p.hpFlags|=2;
 if(resource(base,0x29c4,0x29c0,p.stamina))p.hpFlags|=4;
 if(resource(base,0x29d8,0x29d4,p.adrenaline))p.flags|=64;
 int life=-1,parry;
 bool alive=field(base,0x300,life) && life==0; // 2242614a
 if(!alive && (life==1 || life==2))p.hpFlags|=8;
 if(field(base,0x1c78,parry) && parry>=0 && parry<=2)
  p.flags|=8u | (U(parry)<<4); // 2240610c, 2241db23: stance, NOT a hit
 // Run commands newest last, then copy cmd[0] into +259c (22430248..28c).
 // command_number and tick_count: 2242fd10..19, 2245e9b1/ea07.
 struct Command{int number,tick;} cmd;
 if(field(base,0x25a0,cmd) && cmd.number>0 && cmd.tick>=0){
  p.command=cmd.number;p.tick=cmd.tick;p.flags|=4;
 }
 U view,self;
 bool attached=field(base,0x26d0,view) && (view==~0u ||
                (field(base,0x768,self) && self==view)); // 22407a82..22407b3b
 if(!attached)p.flags|=2;
 Vec offset,angles;
 // EyePosition 223d3b88, pl.v_angle 2241a12a + 8, 22455ac3..22455b27.
 // User commands carry angles as 0..360: looking up arrives as 271..360.
 bool turned=field(base,0x1f88,angles);
 if(turned && angles.x>=270 && angles.x<=360)angles.x-=360;
 if(alive && attached && field(base,0x774,offset) && turned &&
    finite(offset) && finite(angles) && offset.x*offset.x+offset.y*offset.y+offset.z*offset.z<=110.f*110.f &&
    angles.x>=-180 && angles.x<=180 && angles.y>=-3600 && angles.y<=3600 && angles.z>=-360 && angles.z<=360){
  Vec eye={pos.x+offset.x,pos.y+offset.y,pos.z+offset.z};
  if(finite(eye)){headView(offset,eye,angles);p.eye=eye;p.angles=angles;p.flags|=1;}
 }
 int size=sizeof p;
 if(ps.npc.count)size+=sizeof(BlockHeader)+ps.npc.count*sizeof(NpcState);
 const char* out=(const char*)&ps;
 if(act.magic){ // last, so the blocks before it stay where they were
  char* dst=psOut;
  append(dst,&ps,size);append(dst,&act,sizeof act);
  out=psOut;size+=sizeof act;
 }
 sendto(fd,out,size,0,playerDest,16);
 capture.record(out,size);
}
// UI01: inventory, active spell and open game panels for the UE interface.
// A datagram of its own, straight to UE; RB_UI=0 switches all of this off.
static unsigned char uiDest[16]={2,0,0x6d,0x78,127,0,0,1}; // 28024
struct UiItem{int id,slot;U model;int count,spell;U flags;}; // flags: 1 active weapon, 2 spell
struct UiPacket{
 U magic,seq,ms,flags;int mainSpell,curSpell,active;U activeModel;int skillPoints,health;U blocked,count;
 UiItem data[50];
};
static_assert(sizeof(UiItem)==24 && sizeof(UiPacket)==48+50*24);
enum:U{uiInventory=1,uiSheet=2,uiBook=4,uiTutorial=8,uiClient=16,uiStopped=32,uiSpell=64,uiDead=128,uiPanels=256,
 uiBelt=512}; // held open by the wheel; bits 16..19: the cell it points at
static struct Interface{
 bool on,sheetIndices;UiPacket p;U readAt,sentAt,scanAt,last;
 const char *client,*sheet,*book,*tutorial,*belt;
 void open(){
  char value[4];
  on=!(GetEnvironmentVariableA("RB_UI",value,sizeof value)==1 && value[0]=='0');
 }
 void reset(){
  U seq=p.seq;
  for(U i=0;i<sizeof p;i++)((volatile char*)&p)[i]=0;
  p.seq=seq;
  readAt=sentAt=scanAt=last=0;client=sheet=book=tutorial=belt=nullptr;
 }
 // CHudElement::GetName is "mov eax, literal; ret" in slot 8 of the vtable.
 static bool named(const char* element,const char* key){
  const char *table,*code,*text;char name[24];
  struct __attribute__((packed)){unsigned char op;const char* text;unsigned char ret;} body;
  static_assert(sizeof body==6);
  return copyBytes(element,&table,4) && copyBytes(table+0x20,&code,4) && copyBytes(code,&body,sizeof body) &&
   body.op==0xb8 && body.ret==0xc3 && (text=body.text)!=nullptr && readName(text,name,sizeof name) && exact(name,key);
 }
 // The addresses belong to one build of client.dll, so the code around each
 // of them is checked first. A mismatch leaves only the panels unavailable.
 void scan(){
  sheet=book=tutorial=belt=nullptr;
  client=GetModuleHandleA("client.dll");
  if(!client)return;
  // 241fd270: sub esp,0c; cmp byte ptr [sheet open],0
  struct __attribute__((packed)){unsigned char code[5];const char* flag;unsigned char zero;} gate;
  static_assert(sizeof gate==10);
  static const unsigned char want[5]={0x83,0xec,0x0c,0x80,0x3d};
  bool same=copyBytes(client+0x1fd270,&gate,sizeof gate) && !gate.zero && gate.flag==client+0x52dbd8;
  for(int i=0;i<5;i++)same=same && gate.code[i]==want[i];
  if(!same)return;
  sheet=gate.flag;
  // gHUD (24534400) + 20: CUtlVector of registered HUD elements.
  struct{const char* const* data;int allocated,grow,size;} v;
  if(!copyBytes(client+0x534420,&v,sizeof v) || !v.data || v.size<1 || v.size>256)return;
  for(int i=0;i<v.size && !(book && tutorial && belt);i++){
   const char* element;
   if(!copyBytes(v.data+i,&element,4) || !element)continue;
   if(!book && named(element,"CHudBook"))book=element;
   else if(!tutorial && named(element,"CHudTutorial"))tutorial=element;
   else if(!belt && named(element,"CHudBelt"))belt=element;
  }
 }
 static bool shown(const char* at,U bit,U& flags){
  unsigned char value;
  if(!at || !copyBytes(at,&value,1) || value>1)return false;
  if(value)flags|=bit;
  return true;
 }
 U panels(){
  U flags=0;
  if(!shown(sheet,uiSheet,flags))return 0;
  flags|=uiClient;
  bool both=shown(book?book+0x135:nullptr,uiBook,flags);
  both=shown(tutorial?tutorial+0x105:nullptr,uiTutorial,flags) && both;
  if(both)flags|=uiPanels;
  // CHudBelt: 24228820 opens it (e7) and steps the cell (128); 24229770 uses it.
  unsigned char held;int cell;
  if(belt && copyBytes(belt+0xe7,&held,1) && held==1 && copyBytes(belt+0x128,&cell,4) && cell>=0 && cell<9)
   flags|=uiBelt|U(cell)<<16;
  return flags;
 }
 static const Edict* resolve(Edict* list,int length,U handle,const char*& name){
  int id=handle&4095;U actual;
  if(handle==~0u || !id || id>=length)return nullptr;
  const auto& e=list[id];
  name=className(e,id);
  return name && field(e.ent,0x768,actual) && actual==handle?&e:nullptr;
 }
 bool holds(int id)const{
  for(U i=0;i<p.count;i++)if(p.data[i].id==id)return true;
  return false;
 }
 void inventory(Edict* list,int length){
  U flags=0;
  p.count=0;p.mainSpell=p.curSpell=p.active=p.skillPoints=p.health=0;p.activeModel=p.blocked=0;
  const char* name=className(list[1],1);
  if(name && exact(name,"player")){
   const void* base=list[1].ent;
   int life;float hp;
   if(field(base,0x300,life) && life)flags|=uiDead;
   if(field(base,0x310,hp) && hp>0 && hp<1e6f)p.health=int(hp);
   struct{int current,main;} spell; // m_iARXMagicCurSpell, m_iMM_MainSpell
   if(field(base,0x197c,spell) && spell.current>=-1 && spell.current<=32 && spell.main>=-1 && spell.main<=32){
    p.curSpell=spell.current;p.mainSpell=spell.main;flags|=uiSpell;
   }
   if(!field(base,0x2b3c,p.skillPoints) || p.skillPoints<0 || p.skillPoints>100000)p.skillPoints=0;
   field(base,0x5770,p.blocked);
   U active=~0u,handle;
   const char* type;
   if(field(base,0x18f0,active) && resolve(list,length,active,type)){
    p.active=int(active&4095);p.activeModel=weaponHash(list,length,active);
   }
   static struct{U item[50];int count[50],slot[50];} bag; // mm_inventory + bc8, c90, d58
   const Edict* e;
   if(field(base,0x2328,handle) && (e=resolve(list,length,handle,type)) && exact(type,"mm_inventory") &&
      copyBytes((const char*)e->ent+0xbc8,&bag,sizeof bag)){
    flags|=uiInventory;
    for(int i=0;i<50;i++){
     const Edict* item=resolve(list,length,bag.item[i],type);
     if(!item || bag.slot[i]<0 || bag.slot[i]>255 || bag.count[i]<0 || bag.count[i]>100000)continue;
     UiItem& out=p.data[p.count++];
     out={int(bag.item[i]&4095),bag.slot[i],0,bag.count[i],0,0};
     if(sheetIndices)out.flags|=U(i+1)<<8; // UI01 rows skip empty bag entries
     if(bag.item[i]==active)out.flags|=1;
     int shortcut;
     if(exact(type,"mm_spellshortcut")){
      if(field(item->ent,0xbc0,shortcut) && shortcut>0 && shortcut<=32){out.spell=shortcut;out.flags|=2;}
     }else{
      out.model=weaponHash(list,length,bag.item[i]);
      if(!out.model)out.model=modelHash(item->ent,0x278);
     }
    }
   }
  }
  p.flags=flags;
 }
 void send(U fd,Edict* list,int length,bool sim){
  if(!on)return;
  U now=GetTickCount();
  if(!scanAt || now-scanAt>=(sheet && book && tutorial?5000u:1000u)){scan();scanAt=now;}
  U open=panels()|(sim?0:U(uiStopped));
  if(open==last && now-sentAt<50)return;
  if(!readAt || now-readAt>=50){inventory(list,length);readAt=now;}
  U known=p.flags;
  p.magic=0x31304955;++p.seq;p.ms=now;p.flags=known|open;
  sendto(fd,(const char*)&p,48+p.count*sizeof(UiItem),0,uiDest,16);
  p.flags=known;last=open;sentAt=now;
 }
} ui;
#include "use_target.h"
#include "notices.h"
// HV01: what client.dll really used for the eye and the first-person model,
// written next to an01.bin as hand.bin (fixed-size rows, Docs/ANIMACJA.md).
// Read-only; RB_HANDS_LOG=0 switches it off, any mismatch or failed write
// ends only this log. Addresses belong to one build: the timestamp and both
// vtables are checked first.
struct HandRow{
 U magic,size,seq,ms;
 int state,activity;              // m_eResetFirstToView, ideal activity
 Vec view,headPos,headAngles;     // v_angle, PlayerHeadMvt bone
 Vec origin,angles;               // player, absolute
 Vec eye,eyeAngles;               // MainViewOrigin / MainViewAngles
 float fov,viewFov;               // CViewSetup, after the aspect correction
 U drawn;Vec modelPos,modelAngles;// view model 0; drawn: entity found
 Vec addWorld,addLocal,last;float yawShare,pitchShare;U rope;
};
static struct HandLog{
 void* file;U used,total,last,seq;const char* client;bool checked;
 char data[16*1024];
 void open(){
  char value[4],path[1024];
  if(GetEnvironmentVariableA("RB_HANDS_LOG",value,sizeof value)==1 && value[0]=='0')return;
  if(GetEnvironmentVariableA("RB_MANUAL_L00",value,sizeof value)!=1 || value[0]!='1')return;
  U n=GetEnvironmentVariableA("RB_CAPTURE",path,sizeof path);
  if(n<8 || n>=sizeof path || !exact(path+n-8,"an01.bin"))return;
  const char* name="hand.bin";
  for(int i=0;i<8;i++)path[n-8+i]=name[i];
  file=CreateFileA(path,0x40000000,1,nullptr,1,0x80,nullptr);
  if(file==(void*)-1)file=nullptr;
  used=total=seq=0;last=GetTickCount();
 }
 void flush(){
  U written;
  if(file && used && (!WriteFile(file,data,used,&written,nullptr) || written!=used)){CloseHandle(file);file=nullptr;}
  used=0;last=GetTickCount();
 }
 void close(){flush();if(file)CloseHandle(file);file=nullptr;}
 bool ready(){
  if(!checked){
   int pe;U stamp;
   client=GetModuleHandleA("client.dll");
   if(!client)return false;
   checked=true;
   if(!field(client,0x3c,pe) || pe<0 || pe>4096 || !field(client,pe+8,stamp) || stamp!=0x456c62bb)client=nullptr;
  }
  return client!=nullptr;
 }
 // Module globals lie beyond the 64 KB limit of field().
 template<class T> bool global(int offset,T& out){return copyBytes(client+offset,&out,sizeof out);}
 void record(){
  if(!file || !ready())return;
  HandRow o;
  for(U i=0;i<sizeof o;i++)((volatile char*)&o)[i]=0;
  const char *player,*table;
  if(!global(0x5294fc,player) || !player || !copyBytes(player,&table,sizeof table) || table!=client+0x37fff4)return;
  o.magic=0x31305648;o.size=sizeof o;o.seq=frame.seq;o.ms=frame.ms;
  field(player,0x2194,o.state);field(player,0x2c14,o.activity);field(player,0x232c,o.view);
  field(player,0x240c,o.headPos);field(player,0x2418,o.headAngles);
  field(player,0x440,o.origin);field(player,0x458,o.angles);field(player,0x243c,o.rope);
  global(0x42e9c8,o.eye);global(0x42e9d4,o.eyeAngles);
  global(0x42e654,o.fov);global(0x42e658,o.viewFov);
  U handle;struct{const char* entity;U serial;} slot;
  if(field(player,0x2a4c,handle) && handle!=~0u && global(0x3f652c+int(handle&4095)*16,slot) &&
     slot.entity && slot.serial==handle>>12 && copyBytes(slot.entity,&table,sizeof table) && table==client+0x384bdc){
   const char* m=slot.entity;
   o.drawn=1;
   field(m,0x440,o.modelPos);field(m,0x458,o.modelAngles);field(m,0x203c,o.addWorld);field(m,0x2048,o.addLocal);
   field(m,0x2054,o.last);field(m,0x2060,o.yawShare);field(m,0x2064,o.pitchShare);
  }
  if(total+sizeof o>32u*1024*1024){close();return;}
  if(used+sizeof o>sizeof data || frame.ms-last>=500)flush();
  if(!file)return;
  for(U i=0;i<sizeof o;i++)*(volatile char*)(data+used+i)=((const char*)&o)[i];
  used+=sizeof o;total+=sizeof o;
 }
} handLog;
#if ASHEN_ANIM
#include "face.h"
#endif
// The view really drawn is not the bare server eye: the client adds the offset
// of the eye in the head (CameraAdd, 9 units) and the head motion of the
// current action (PlayerHeadMvt). Add both to the fresh server sample. Same
// checks as HV01; anything unusual keeps the server eye. RB_HEAD=0: off.
static float turnBy(float to,float from){
 float d=to-from;
 return d-360.f*float(int((d+(d<0?-180.f:180.f))/360.f));
}
static void headView(const Vec& offset,Vec& eye,Vec& angles){
 static int on=-1;
 if(on<0){
  char value[4];
  on=GetEnvironmentVariableA("RB_HEAD",value,sizeof value)==1 && value[0]=='0'?0:1;
 }
 if(!on || !handLog.ready())return;
 const char *client=handLog.client,*player,*table;
 if(!handLog.global(0x5294fc,player) || !player || !copyBytes(player,&table,sizeof table) || table!=client+0x37fff4)return;
 Vec view,base,main,seen;int action;U handle;struct{const char* entity;U serial;} slot;
 if(!field(player,0x232c,view) || !field(player,0x440,base) || !field(player,0x2c14,action) ||
    !handLog.global(0x42e9c8,main) || !handLog.global(0x42e9d4,seen))return;
 base={base.x+offset.x,base.y+offset.y,base.z+offset.z};
 Vec model;
 if(field(player,0x2a4c,handle) && handle!=~0u && handLog.global(0x3f652c+int(handle&4095)*16,slot) &&
    slot.entity && slot.serial==handle>>12 && copyBytes(slot.entity,&table,sizeof table) && table==client+0x384bdc &&
    field(slot.entity,0x440,model))base=model;
 if(!finite(view) || !finite(base) || !finite(main) || !finite(seen))return;
 Vec d={main.x-base.x,main.y-base.y,main.z-base.z};
 if(!(d.x*d.x+d.y*d.y+d.z*d.z<=400.f))return;
 float big=7200.f;
 if(!(seen.x>-big && seen.x<big && seen.y>-big && seen.y<big && view.x>-big && view.x<big && view.y>-big && view.y<big))return;
 float pitch=turnBy(seen.x,view.x),yaw=turnBy(seen.y,view.y),roll=turnBy(seen.z,0);
 if(!(pitch>=-75 && pitch<=75 && yaw>=-60 && yaw<=60 && roll>=-60 && roll<=60))return;
 // A finishing blow (activity 244) turns the view by itself: take it as drawn.
 Vec a={angles.x+pitch,angles.y+yaw,roll};
 if(action==244){a.x=turnBy(seen.x,0);a.y=turnBy(seen.y,0);}
 if(!(a.x>=-90 && a.x<=90))return;
 eye={eye.x+d.x,eye.y+d.y,eye.z+d.z};angles=a;
}

// Optional client absolute transforms for L00 movers. Use the same verified
// client build and entity list as HandLog. Never call client virtual methods.
static bool clientMovers;
static void moverPose(Item& out,const Edict& e,const char* name){
 if(!clientMovers)return;
 const Vec& p=out.pos;
 const bool key=exact(name,"prop_physics")&&p.x>-653&&p.x<-641&&p.y>-4107&&p.y<-4094&&p.z>226&&p.z<238;
 const bool lever=exact(name,"prop_dynamic")&&p.x>-775&&p.x<-773&&p.y>-3494&&p.y<-3492&&p.z>275&&p.z<277;
 const bool rotating=exact(name,"func_door_rotating")||exact(name,"func_rot_button");
 if(!(key||lever||rotating||exact(name,"func_door")||exact(name,"func_button"))||!handLog.ready())return;
 struct Slot{const char* entity;U serial;} slot;
 U handle;
 if(!field(e.ent,0x768,handle)||(handle&4095u)!=U(out.id)||
    !handLog.global(0x3f652c+out.id*16,slot)||!slot.entity||slot.serial!=(handle>>12))return;
 // client.dll 2421f0d8, 2421f0fe. Refuse stale/out-of-range client poses.
 struct Transform {Vec position,gap,angles;} t;
 if(!field(slot.entity,0x440,t)||!finite(t.position)||!finite(t.angles))return;
 const float x=p.x-t.position.x,y=p.y-t.position.y,z=p.z-t.position.z;
 if(x*x+y*y+z*z>(key||lever?1.f:1024.f))return;
 if(key||lever||rotating){
  if(t.angles.x<-720||t.angles.x>720||t.angles.y<-720||t.angles.y>720||t.angles.z<-720||t.angles.z>720)return;
  out.rot=t.angles;
 }else out.pos=t.position;
}
// SF01: spells in hand, spell missiles, aim dots and ice patches for the UE
// effects. A datagram of its own, straight to UE; RB_SPELLS=0 switches all of
// this off. Offsets come from the datamaps of this server.dll build; a value
// out of range leaves only its own bit of that item unset.
static unsigned char spellDest[16]={2,0,0x6d,0x7a,127,0,0,1}; // 28026
struct FxItem{int id,serial;U kind,state;Vec pos,dir,aux;};
// kind: 1..19 spell as in UI01, 32+spell missile, 64+spell aim dot, 96 ice patch.
enum:U{fxCast=1,fxHit=2,fxPos=4,fxDir=8,fxAux=16,fxBody=32}; // bits 8..: stage+1
struct FxPacket{U magic,seq,ms;int current;U count,vision;FxItem data[24];};
static_assert(sizeof(FxItem)==52 && sizeof(FxPacket)==24+24*52);
static struct Spells{
 bool on,sight;FxPacket p;U sentAt,quiet;
 struct Name{const char* name;U kind;};
 struct Layout{short cast,hit,stage,pos,dir,aux;};
 void open(){
  char value[4];
  on=!(GetEnvironmentVariableA("RB_SPELLS",value,sizeof value)==1 && value[0]=='0');
  sight=!(GetEnvironmentVariableA("RB_DARK_VISION",value,sizeof value)==1 && value[0]=='0');
 }
 // Dark Vision of the player: fade 0..255, whole seconds left << 8, on << 16,
 // known << 17. 22493726 / 22493d90 switch it, 224a5eb6 counts and fades.
 U seeing(const void* player){
  float left,fade;unsigned char enabled;int life;
  if(!sight || !field(player,0x300,life) || life || !field(player,0x1b30,enabled) || enabled>1 ||
     !field(player,0x1b44,fade) || !(fade>=0 && fade<=1.01f) ||
     !field(player,0x1b24,left) || !(left>=-1 && left<=600))return 0;
  U f=U(fade*255),s=left>0?U(left):0;
  return (f>255?255:f)|(s>255?255:s)<<8|U(enabled)<<16|1u<<17;
 }
 void reset(){
  for(U i=0;i<sizeof p;i++)((volatile char*)&p)[i]=0;
  sentAt=quiet=0;
 }
 static bool same(const char* a,const char* b){ // b is lower case; Source mixes both
  for(;;a++,b++){
   char c=*a;if(c>='A' && c<='Z')c+=32;
   if(c!=*b)return false;
   if(!c)return true;
  }
 }
 static U kindOf(const char* n){
  static const Name names[]={
   {"spell_water_1",1},{"spell_water_2",2},{"spell_water_3",3},{"spell_water_4",4},
   {"spell_fire_1",6},{"spell_fire_2",7},{"spell_fire_3",8},{"spell_fire_4",9},
   {"spell_earth_1",11},{"spell_earth_2",12},{"spell_earth_3",13},{"spell_earth_4",14},
   {"spell_air_1",16},{"spell_air_2",17},{"spell_air_3",18},{"spell_air_4",19},
   {"arxspellmissileshot",32+6},{"spell_fire1_missile",32+6},{"arxspellmissileshot_7",32+7},
   {"arxspellmissileshot_2",32+8},{"spell_missileshot_5",32+3},
   {"env_arxspelllaserdot",64+6},{"env_arxspelllaserdot_2",64+7},
   {"env_arxspelllaserdot_9",64+8},{"env_arxspelllaserdot_4",64+9},
   {"mm_icepatchentity",96}};
  char c=n[0]|32;
  if(c!='s' && c!='a' && c!='e' && c!='m')return 0;
  for(auto& x:names)if(same(n,x.name))return x.kind;
  return 0;
 }
 static bool flag(const void* base,int offset){
  unsigned char v;
  return offset && field(base,offset,v) && v==1;
 }
 static bool place(const void* base,int offset,Vec& out){
  Vec v;
  if(!offset || !field(base,offset,v) || !finite(v) || (!v.x && !v.y && !v.z))return false;
  out=v;return true;
 }
 static bool normal(const void* base,int offset,Vec& out){
  Vec v;
  if(!place(base,offset,v))return false;
  float l=v.x*v.x+v.y*v.y+v.z*v.z;
  if(!(l>.9f && l<1.1f))return false;
  out=v;return true;
 }
 static bool read(const Edict& e,FxItem& o){
  static const Layout spells[20]={{},
   {0x127d,0x1298},{0x127c,0,0,0x1280},{0x130c,0x127c,0x1280,0x12d0,0x12c4,0x12dc},{0x127c,0,0,0x12a8},{},
   {0x1294,0,0x1284},{0x127c,0,0x12bc,0x12b0,0x128c},{0x127c,0,0x1298},{0x1289,0,0x12b0,0x127c},{},
   {0x127c},{0x127c,0x1298},{0x127c,0,0,0x1294},{0x127c},{},
   {0x127c},{0x127c},{0x127c,0x12c4,0,0x12a0,0x12c8,0x12d4},{0x127c,0,0,0x12b4}};
  Snapshot snap;
  if(o.kind<32){
   const Layout& l=spells[o.kind];
   int stage;
   if(flag(e.ent,l.cast))o.state|=fxCast;
   if(flag(e.ent,l.hit))o.state|=fxHit;
   if(l.stage && field(e.ent,l.stage,stage) && stage>=-1 && stage<=16)o.state|=U(stage+1)<<8;
   if(place(e.ent,l.pos,o.pos))o.state|=fxPos;
   if(normal(e.ent,l.dir,o.dir))o.state|=fxDir;
   if(place(e.ent,l.aux,o.aux))o.state|=fxAux;
   float radius;
   if(o.kind==12 && field(e.ent,0x1294,radius) && radius>=1 && radius<=1000){o.aux={radius,0,0};o.state|=fxAux;}
   return true;
  }
  if(!snapshot(e.ent,snap))return false;
  o.pos=snap.pos;o.state|=fxPos;
  if(o.kind<64){
   if(place(e.ent,0x658,o.dir))o.state|=fxDir; // m_vecAbsVelocity
  }else if(normal(e.ent,o.kind==96?0xbd4:0xbc4,o.dir))o.state|=fxDir;
  if(o.kind==96){
   if(!flag(e.ent,0xbc0))return false;
   if(place(e.ent,0xbc4,o.aux))o.pos=o.aux;
   o.aux={0,0,0};
  }
  return true;
 }
 // A missile that ends beside a living body must not scorch the air there.
 void bodies(Edict* list,int length){
  for(int i=2;i<length;i++){
   const auto& e=list[i];
   const char* n=className(e,i);
   int life;Snapshot snap;
   if(!n || !prefix(n,"npc_") || !field(e.ent,0x300,life) || life || !snapshot(e.ent,snap))continue;
   for(U k=0;k<p.count;k++){
    FxItem& o=p.data[k];
    if(o.kind<32 || o.kind>=64)continue;
    float x=o.pos.x-snap.pos.x,y=o.pos.y-snap.pos.y,z=o.pos.z-snap.pos.z;
    if(x*x+y*y<56.f*56.f && z>-16 && z<96)o.state|=fxBody;
   }
  }
 }
 void send(U fd,Edict* list,int length){
  if(!on)return;
  bool flying=false;
  p.count=0;
  for(int i=1;i<length && p.count<24;i++){
   const auto& e=list[i];
   const char* n=className(e,i);
   if(!n)continue;
   int& cached=classes[i].spellKind;
   if(cached<0)cached=int(kindOf(n));
   U kind=U(cached);
   if(!kind)continue;
   FxItem& o=p.data[p.count];
   o={i,e.serial,kind,0,{0,0,0},{0,0,0},{0,0,0}};
   if(!read(e,o))continue;
   p.count++;flying=flying || (kind>=32 && kind<64);
  }
  if(flying)bodies(list,length);
  // Empty packets end the effects; afterwards a slow heartbeat is enough.
  U now=GetTickCount();
  const char* name=className(list[1],1);
  bool player=name && exact(name,"player");
  p.vision=player?seeing(list[1].ent):0;
  if(p.count || p.vision&0x100ff)quiet=0;else if(quiet<4)quiet++;else if(now-sentAt<100)return;
  int current; // m_iARXMagicCurSpell
  p.current=player && field(list[1].ent,0x197c,current) && current>=0 && current<=32?current:0;
  p.magic=0x31304653;++p.seq;p.ms=now;sentAt=now;
  sendto(fd,(const char*)&p,24+p.count*sizeof(FxItem),0,spellDest,16);
 }
} spellFx;
#if ASHEN_ANIM
// AF01 (Docs/ANIMACJA.md): arrows that left the bow, flying or stuck. A datagram
// of its own next to AN01, sent only while there are any and a few times after
// the last one. An arrow still in a hand (m_eArrowState 0, 1) follows from the
// animation and is drawn by UE itself. RB_ARROWS=0: off.
// An env_shooter_arrow never sets m_eArrowState, and the bolt of a player's
// ballista (Arrow_Type 3) is EF_NODRAW from the moment it is loaded (224ed9e3,
// 224ee0e4): the original never draws it. RB_BOLT=0: as the original.
static constexpr U boltModel=pathHash("models/items/weapons/arrows/arrow_bal_exp.mdl");
static constexpr U boltFlag=0x10000000u; // UE draws arrow_bal_exp instead of the bow arrow
struct ArrowItem{int id,serial;U kind,flags;Vec pos,rot,velocity;};
static_assert(sizeof(ArrowItem)==52);
static struct Arrows{
 struct Out{AnimHeader header;ArrowItem data[32];} p;
 bool on,bolts;U quiet;
 void open(){
  char value[4];
  on=!(GetEnvironmentVariableA("RB_ARROWS",value,sizeof value)==1 && value[0]=='0');
  bolts=!(GetEnvironmentVariableA("RB_BOLT",value,sizeof value)==1 && value[0]=='0');
 }
 void reset(){p.header.count=0;quiet=4;}
 static float away(const Vec& a,const Vec& b){
  float x=a.x-b.x,y=a.y-b.y,z=a.z-b.z;
  return x*x+y*y+z*z;
 }
 // The bolt on the bed of a func_tank ballista, drawn where its shooter is:
 // that one turns with the aim, the hidden arrow does not before the first shot.
 static bool loaded(Edict* list,int length,int id,ArrowItem& out){
  const char* name=className(list[id],id);
  const char* type;U handle;int kind;
  if(!name || !exact(name,"func_tank"))return false;
  const void* tank=list[id].ent;
  const Edict* gun;const Edict* bolt;
  if(!field(tank,0xe38,handle) || !(gun=ui.resolve(list,length,handle,type)) || // m_hAssociatedEnvShooter
     !exact(type,"env_shooter_arrow") || !field(gun->ent,0xbc0,kind) || kind!=3 || // at_ArrowType
     !field(gun->ent,0xbc4,handle) || !(bolt=ui.resolve(list,length,handle,type)) || // m_hArrow
     !exact(type,"arrowshot"))return false;
  int boltId=int(handle&4095);
  // Not while the nose still shows the shot or winds the string back.
  U nose;const Edict* e;
  if(field(tank,0xe30,nose) && (e=ui.resolve(list,length,nose,type))){ // m_hAssociatedModel
   auto f=lookup(e->net);
   int sequence;float cycle;
   if(f && f->sequence && modelHash(e->ent,f->model)==pathHash("models/props/tools/humans/balistanose.mdl") &&
      field(e->ent,f->sequence,sequence)){
    if(sequence==3)return false; // Shoot
    if(sequence==1 && field(e->ent,f->cycle,cycle) && cycle<.5f)return false; // Reload
   }
  }
  Vec pos,rot;
  if(!worldTransform(list,length,gun->ent,pos,rot))return false;
  // Left and turned away, Source shows the unturned static balista instead.
  U controller;
  if(!field(tank,0xc44,controller) || !ui.resolve(list,length,controller,type)){ // m_hController
   float yaw,pitch; // m_yawCenterWorld, m_pitchCenterWorld
   if(!field(tank,0xc5c,yaw) || !field(tank,0xc70,pitch) || !finite({yaw,pitch,0}))return false;
   float turned=rot.y-yaw,tipped=rot.x-pitch;
   for(int i=0;i<4 && turned>180;i++)turned-=360;
   for(int i=0;i<4 && turned<-180;i++)turned+=360;
   if(turned>2 || turned<-2 || tipped>2 || tipped<-2)return false;
  }
  out={boltId,bolt->serial,3,boltFlag,pos,rot,{0,0,0}};
  return true;
 }
 void add(const ArrowItem& a,bool near,const Vec& me){
  U& n=p.header.count;
  if(n<32){p.data[n++]=a;return;}
  if(!near)return;
  U far=0;
  for(U k=1;k<n;k++)if(away(p.data[k].pos,me)>away(p.data[far].pos,me))far=k;
  if(away(a.pos,me)<away(p.data[far].pos,me))p.data[far]=a;
 }
 void send(U fd,Edict* list,int length){
  if(!on)return;
  Snapshot me,snap;
  U& n=p.header.count;n=0;
  bool near=className(list[1],1) && snapshot(list[1].ent,me);
  for(int i=2;i<length;i++){
   const auto& e=list[i];
   ArrowItem a;
   if(bolts && loaded(list,length,i,a)){add(a,near,me.pos);continue;}
   const char* name=className(e,i);
   int state;U kind,flags;
   if(!name || !exact(name,"arrowshot") || !field(e.ent,0xf88,state) || // m_eArrowState
      !field(e.ent,0xf8c,flags) || !field(e.ent,0x1060,kind))continue; // m_iArrowFlag, m_eArrowType
   // -1: an env_shooter_arrow's; flags 4 fired, 2 stuck.
   if(state!=2 && !(bolts && state==-1))continue;
   auto f=lookup(e.net);
   int effects;
   if(!f || !field(e.ent,f->effects,effects) || !snapshot(e.ent,snap))continue;
   bool bolt=bolts && modelHash(e.ent,f->model)==boltModel;
   bool shot=state==-1 && (flags&6),unseen=(effects&32)!=0;
   // Not fired yet: only a ballista's visible bolt (NPC-only shooters, L04_B).
   if(state==-1 && !shot && !bolt)continue;
   if(unseen && !(bolt && shot))continue;
   a={i,e.serial,kind,flags|(bolt?boltFlag:0),snap.pos,snap.modelRot,{0,0,0}};
   Vec v,turn;
   // Stuck in a door or a body: the engine updates the child's own world
   // transform only when asked.
   if((flags&2) && worldTransform(list,length,e.ent,v,turn)){a.pos=v;a.rot=turn;}
   if(!(flags&2) && field(e.ent,0x658,v) && finite(v))a.velocity=v; // m_vecAbsVelocity
   // Hidden like every bolt, but stopped and not stuck: it went off.
   if(unseen && !(flags&2) && !a.velocity.x && !a.velocity.y && !a.velocity.z)continue;
   add(a,near,me.pos);
  }
  if(n)quiet=0;else if(quiet>=4)return;else quiet++;
  p.header.magic=0x31304641;p.header.q=frame.seq;p.header.ms=frame.ms;
  sendto(fd,(const char*)&p,sizeof(AnimHeader)+n*sizeof(ArrowItem),0,animDest,16);
 }
} arrows;
#endif
// item_crate and items lying in the world. What the player carries stays an
// edict too: hidden (EF_NODRAW), attached to him or listed in his inventory.
static bool looseItem(const Edict& e,int id,const char* n){
 if(!prefix(n,"item_"))return false;
 if(exact(n,"item_crate"))return true;
 auto f=lookup(e.net);
 int effects;U parent; // m_hMoveParent, as in snapshot()
 return f && f->effects && field(e.ent,f->effects,effects) && !(effects&32) &&
  field(e.ent,0x3e4,parent) && parent==~0u && !ui.holds(id);
}
// VW01: the field of view client.dll really used for the last frame (scripted
// zooms). To Bridge/scenes.py; RB_SCENES=0 switches it and sceneCamera() off.
static unsigned char viewDest[16]={2,0,0x6d,0x7e,127,0,0,1}; // 28030
static bool scenesOn;
static void sendView(U fd){
 struct{U magic,seq,ms;float fov;} o={0x31305756,frame.seq,frame.ms,0};
 if(scenesOn && handLog.ready() && handLog.global(0x42e654,o.fov))sendto(fd,(const char*)&o,sizeof o,0,viewDest,16);
}
// Where a scene looks from: the player may stand in another room meanwhile.
static bool sceneCamera(Edict* list,int length,Vec& out){
 U view,self;
 if(!scenesOn || !className(list[1],1) || !field(list[1].ent,0x26d0,view) || view==~0u)return false; // as sendPlayer
 int id=view&4095;
 Snapshot snap;
 if(id<2 || id>=length || !className(list[id],id) || !field(list[id].ent,0x768,self) || self!=view ||
    !snapshot(list[id].ent,snap))return false;
 out=snap.pos;return true;
}
// FG01: the fog the game draws right now, for Bridge/record.py. Only reads.
// RB_FOG_STATE=0: off. An older record.py drops the datagram (wrong length).
//
// CFogController has no edict. Every frame server.dll copies its state to the
// player's m_Local.m_fog (221322b0), so it is read there: +1dc8, the same in
// the datamap, in DT_Local and in that copy. Its own vtable guards the offset.
static struct FogState{
#pragma pack(push,1)
 struct Raw{ // fogparams_t
  const char* table;unsigned char on,blend,pad[2];Vec dir;unsigned char color[4],second[4];
  float start,end,farz;char other[20];int type;unsigned char height,low[4],pad2[3];float top,bottom;
 };
 struct Data{
  U magic,map,seq;unsigned char on,blend,type,height;
  float start,end,top,bottom;unsigned char color[4],second[4],low[4];
 };
#pragma pack(pop)
 static_assert(sizeof(Raw)==0x50 && sizeof(Data)==44);
 static_assert(__builtin_offsetof(Raw,start)==0x1c && __builtin_offsetof(Raw,type)==0x3c &&
               __builtin_offsetof(Raw,low)==0x41 && __builtin_offsetof(Raw,top)==0x48);
 bool on;const char* server;void* file;
 U lines,last,loggedAt;int seen; // seen: 0 nothing, 1 rejected, 2 valid on this map
 char text[400];U n;
 void open(){
  char value[4],path[1024];
  file=nullptr;server=nullptr;lines=0;
  on=!(GetEnvironmentVariableA("RB_FOG_STATE",value,sizeof value)==1 && value[0]=='0');
  if(!on || GetEnvironmentVariableA("RB_MANUAL_L00",value,sizeof value)!=1 || value[0]!='1')return;
  U size=GetEnvironmentVariableA("RB_CAPTURE",path,sizeof path);
  if(size<8 || size>=sizeof path || !exact(path+size-8,"an01.bin"))return;
  const char* name="fog.log";
  for(int i=0;i<8;i++)path[size-8+i]=name[i]; // one shorter, with its zero
  file=CreateFileA(path,0x40000000,1,nullptr,1,0x80,nullptr);
  if(file==(void*)-1)file=nullptr;
 }
 void close(){if(file)CloseHandle(file);file=nullptr;}
 void reset(){seen=0;last=loggedAt=0;}
 void put(char c){if(n<sizeof text)text[n++]=c;}
 void word(const char* s){while(*s)put(*s++);}
 void number(U v){char d[10];int i=0;do d[i++]=char('0'+v%10);while(v/=10);while(i)put(d[--i]);}
 void real(float v){
  if(!(v>=-1.0e6f && v<=1.0e6f))return word("bad");
  if(v<0){put('-');v=-v;}
  U whole=(U)(int)v,part=(U)(int)((v-(float)(int)whole)*100.0f);
  number(whole);put('.');put(char('0'+part/10));put(char('0'+part%10));
 }
 void rgb(const unsigned char* c){for(int i=0;i<3;i++){if(i)put(',');number(c[i]);}}
 void log(const Raw& r,bool good){
  if(!file || lines>=400)return;
  ++lines;loggedAt=frame.ms|1;n=0;
  word("map=");for(int i=0;i<4;i++)put(char(frame.magic>>(8*i)));
  word(" seq=");number(frame.seq+1);word(good?" ok":" REJECTED");
  word(" on=");number(r.on);word(" blend=");number(r.blend);
  word(" start=");real(r.start);word(" end=");real(r.end);word(" farz=");real(r.farz);
  word(" color=");rgb(r.color);word(" color2=");rgb(r.second);
  word(" type=");number((U)r.type);word(" height=");number(r.height);
  word(" top=");real(r.top);word(" bottom=");real(r.bottom);word(" low=");rgb(r.low);put('\n');
  U written;
  if(!WriteFile(file,text,n,&written,nullptr) || written!=n)close();
 }
 static bool sane(float v){return v>=-131072.0f && v<=131072.0f;} // false for NaN
 void send(U fd,Edict* list){
  if(!on)return;
  const char* type=className(list[1],1);
  if(!type || !exact(type,"player"))return;
  if(!server && !(server=GetModuleHandleA("server.dll")))return;
  Raw r;
  if(!copyBytes((const char*)list[1].ent+0x1dc8,&r,sizeof r) || r.table!=server+0x6b970c)return;
  bool good=r.on<=1 && r.blend<=1 && r.height<=1 && r.type>=0 && r.type<=3 &&
   sane(r.start) && sane(r.end) && r.end>r.start && sane(r.top) && sane(r.bottom);
  U h=2166136261u;
  for(U i=4;i<sizeof r;i++)h=(h^((const unsigned char*)&r)[i])*16777619u;
  // The first state of a map (also a rejected one), then changes, one a second.
  if(seen<(good?2:1) || (h!=last && frame.ms-loggedAt>=1000)){
   log(r,good);last=h;
   if(seen<(good?2:1))seen=good?2:1;
  }
  if(!good)return;
  Data o;
  o.magic=0x31304746;o.map=frame.magic;o.seq=frame.seq+1;
  o.on=r.on;o.blend=r.blend;o.type=(unsigned char)r.type;o.height=r.height;
  o.start=r.start;o.end=r.end;o.top=r.top;o.bottom=r.bottom;
  for(int i=0;i<4;i++){o.color[i]=r.color[i];o.second[i]=r.second[i];o.low[i]=r.low[i];}
  sendto(fd,(const char*)&o,sizeof o,0,dest,16);
 }
} fogState;
#include "sound_tap.h"
#include "console_batch.h"
// "developer 2" is needed for the entity input lines in console.log, and tier0
// keeps that level by itself. server.dll and client.dll also read the ConVar to
// draw test lines (kick rays, the ground under the feet) and stealth numbers into
// the picture of the character sheet. Their own ConVar objects get the value 1
// and stop following the engine. One build of each: name, parent and stamp checked.
static struct CleanPicture{
 bool on,server,client;
 void open(){
  char value[4];
  on=!(GetEnvironmentVariableA("RB_UI_CLEAN",value,sizeof value)==1 && value[0]=='0');
  server=client=false;apply();
 }
 static bool developer(const char* at,const char*& parent){
  const char* text;char name[12];
  return field(at,0x0c,text) && text && readName(text,name,sizeof name) && exact(name,"developer") &&
   field(at,0x18,parent) && parent;
 }
 static bool detach(const char* module,U stamp,int offset){
  const char* dll=GetModuleHandleA(module);
  int pe;U found;const char *parent,*above;
  if(!dll || !field(dll,0x3c,pe) || pe<0 || pe>4096 || !field(dll,pe+8,found) || found!=stamp)return false;
  const char* own=dll+offset;
  if(!developer(own,parent))return false;
  if(parent==own)return true;
  if(!developer(parent,above))return false;
  *(volatile float*)(own+0x28)=1.0f;*(volatile int*)(own+0x2c)=1;
  *(const char* volatile*)(own+0x18)=own;
  return true;
 }
 void apply(){
  if(!on)return;
  if(!server)server=detach("server.dll",0x456c6393,0x8045e0);
  if(!client)client=detach("client.dll",0x456c62bb,0x42ce10);
 }
} cleanPicture;
#include "prop_link.h"
#include "move_link.h"
#include "sheet_link.h"
struct Stream{
 U fd;Edict* list;int length;bool active;
 virtual bool Load(Factory engine,Factory){
  if(WSAStartup(0x202,ws))return false;
  fd=socket(2,2,17);U on=1;
  if(fd==~0u || ioctlsocket(fd,0x8004667e,&on)){if(fd!=~0u)closesocket(fd);WSACleanup();return false;}

  models=engine?(ModelInfo*)engine("VModelInfoServer001",nullptr):nullptr;
  char mode[4];
  animNear=!(GetEnvironmentVariableA("RB_ANIM_NEAR",mode,sizeof mode)==1 && mode[0]=='0');
  droppedWeapons=!(GetEnvironmentVariableA("RB_DROPPED",mode,sizeof mode)==1 && mode[0]=='0');
  npcGear=!(GetEnvironmentVariableA("RB_NPC_GEAR",mode,sizeof mode)==1 && mode[0]=='0');
  mechanisms=!(GetEnvironmentVariableA("RB_L01_MECH",mode,sizeof mode)==1 && mode[0]=='0');
  reuseMechanismState=!(GetEnvironmentVariableA("RB_MECH_READ",mode,sizeof mode)==1 && mode[0]=='0');
  cacheModels=!(GetEnvironmentVariableA("RB_MODEL_HASH",mode,sizeof mode)==1 && mode[0]=='0');
  clientMovers=GetEnvironmentVariableA("RB_CLIENT_MOVERS",mode,sizeof mode)==1 && mode[0]=='1';
  ragLimit=GetEnvironmentVariableA("RB_RAG_FALL",mode,sizeof mode)==1 && mode[0]=='0'?4:MaxRags;
  scenesOn=!(GetEnvironmentVariableA("RB_SCENES",mode,sizeof mode)==1 && mode[0]=='0');
#if ASHEN_ANIM
  sendHealth=!(GetEnvironmentVariableA("RB_ACTOR_HEALTH",mode,sizeof mode)==1 && mode[0]=='0');
  sendFire=!(GetEnvironmentVariableA("RB_ACTOR_FIRE",mode,sizeof mode)==1 && mode[0]=='0');
  sendShield=!(GetEnvironmentVariableA("RB_PLAYER_SHIELD",mode,sizeof mode)==1 && mode[0]=='0');
  faces.open();
#endif
  ui.open();ui.reset();
  useTarget.open();notices.open();useTarget.reset();notices.reset();
  spellFx.open();spellFx.reset();
#if ASHEN_ANIM
  arrows.open();arrows.reset();
#endif
  frameTiming.open();
  AshenSound::tap.open();
  AshenProp::link.open();
  AshenMove::link.open();
  AshenSheet::link.open();
  fogState.open();fogState.reset();cleanPicture.open();
  capture.open();handLog.open();frame.magic=0x31304252;return true;
 }
 virtual void Unload(){
  if(AshenProp::link.enabled){AshenProp::link.release(list);AshenProp::link.close();}
  AshenSheet::link.close();
  AshenMove::link.close();
  AshenSound::tap.close();
  frameTiming.close();
  AshenConsole::close();
#if ASHEN_ANIM
  faces.close();
#endif
  capture.close();handLog.close();fogState.close();list=nullptr;length=0;used=0;active=false;models=nullptr;closesocket(fd);WSACleanup();}
 virtual void Pause(){} virtual void UnPause(){}
 virtual const char* GetPluginDescription(){return "The Second Coming 0.4.0-beta.1";}
 virtual void LevelInit(const char* map){
  cleanPicture.apply();
  if(AshenProp::link.enabled)AshenProp::link.clear();
  used=0;active=levelPeople=false;frame.magic=FirstMap;
  for(const auto& row:levels)if(row.ready&&levelNamed(map,row.name,row.mark!=FirstMap)){active=true;levelPeople=row.people;frame.magic=row.mark;}
  list=nullptr;ui.reset();spellFx.reset();useTarget.reset();notices.reset();fogState.reset();
 }
 virtual void ServerActivate(Edict* e,int n,int maxPlayers){
  if(active && maxPlayers==1)AshenConsole::open();
  ui.reset();spellFx.reset();useTarget.reset();notices.reset();fogState.reset();
  used=0;list=nullptr;length=0;
  for(auto& c:classes)c.ent=nullptr;
#if ASHEN_ANIM
  for(auto& h:history)h.seen=false;
  for(auto& k:knownProps)k.ent=nullptr;
  arrows.reset();
#endif
  // n is only the edict count at map load. The view model, weapons and late
  // enemies get higher slots; engine.dll always allocates 0x800 zeroed edicts.
  if(e&&n>1&&n<=2048&&maxPlayers==1){list=e;length=2048;}
  if(AshenProp::link.enabled)AshenProp::link.activate();
  if(AshenMove::link.enabled)AshenMove::link.activate();
  AshenSheet::link.activate();
 }
 virtual void GameFrame(bool sim){
  frameTiming.begin(sim);
  if(AshenProp::link.enabled&&!sim)AshenProp::link.paused(list);
  AshenConsole::tick(frame.seq+1);
  if(AshenMove::link.enabled&&active)AshenMove::link.poll(list,sim);
  beginModels();
  // The character sheet and books may stop the simulation: UI01 goes out first.
  if(active && list)ui.send(fd,list,length,sim);
  if(active && list && ui.sheetIndices)AshenSheet::link.tick(list,length,sim);
  if(active && list && sim)spellFx.send(fd,list,length);
  if(active && list && sim){useTarget.send(fd,list,length);notices.send(fd,list);}
  if(!active || !list || (!sim && !laterMap())){AshenMove::link.flush(false);return frameTiming.skip();}
  frame.ms=GetTickCount();frame.count=0;frame.hasView=0;
  ps.npc={0x3130504e,0};
#if ASHEN_ANIM
  anim.header={0x31304e41,frame.seq+1,frame.ms,0};
  vitals.header={0x31305356,frame.seq+1,frame.ms,0};
  props.header={0x31304150,frame.seq+1,frame.ms,0};
  playerWeapon=0;ragCount=0;numCandidates=0;droppedCount=0;gearCount=0;
#endif
  const char* first=className(list[1],1);
  if(first && exact(first,"player"))readAction(list[1].ent);else act.magic=0;
  Vec eye={0,0,0};bool away=sceneCamera(list,length,eye);
  for(int i=1;i<length;i++){
   const auto& e=list[i];
   const char* n=className(e,i);
   if(!n)continue;
#if ASHEN_ANIM
   if(prefix(n,"weapon_mm_"))noteGear(list,length,i,n);
#endif
   bool actor=i==1 || prefix(n,"npc_");
   bool rb=frame.count<480 && (actor || prefix(n,"prop_") || prefix(n,"func_") ||
            prefix(n,"phys_") || (AshenProp::link.enabled && exact(n,"physics_prop")) || prefix(n,"player") || exact(n,"weapon_arxsword") ||
            looseItem(e,i,n));
   if(AshenMove::captureObjects.active&&!rb&&(exact(n,"momentary_rot_button")||exact(n,"physics_prop")))
    AshenMove::captureObjects.extra(AshenMove::link.packet,list,length,e,i,n);
#if ASHEN_ANIM
   bool view=exact(n,"viewmodel") || exact(n,"predicted_viewmodel"); // 2240be0d
   bool rag=exact(n,"prop_ragdoll") || exact(n,"prop_ragdoll_attached") ||
            exact(n,"prop_ragdoll_puppet") || exact(n,"raggib");
   bool arm=prefix(n,"weapon_arx");
   if(!rb && !actor && !view && !rag && !arm)continue;
#else
   if(!rb)continue;
#endif
   Snapshot snap;RawSnapshot raw;
   bool withHealth=false;
#if ASHEN_ANIM
   withHealth=actor&&sendHealth;
#endif
   if(!snapshot(e.ent,snap,raw,exact(n,"raggib"),withHealth))continue;
   if(mechanisms && laterMap() && !actor && (prefix(n,"prop_") || prefix(n,"func_")))
    mechanism(list,length,e.ent,prefix(n,"prop_"),snap,raw.state);
   if(AshenMove::captureObjects.active)AshenMove::captureObjects.collect(AshenMove::link.packet,list,length,e,i,n,snap,raw.state);
#if ASHEN_ANIM
   if(!propRecord(e,i,n,snap) && (actor || view)){
    const Fields* f=lookup(e.net);
    animation(list,length,i,view,snap,f);
    if(f && actor && (sendHealth || sendFire || (i==1 && sendShield)) && (i!=1 || exact(n,"player")))
     vitalState(list,length,i,*f,snap.pos,raw);
   }
   if(arm)dropped(list,length,i,n,snap);
   if(rag)trackRag(i,e.serial,snap.pos,snap.rot);
   if(!rb)continue;
#endif
   const Vec& v=snap.pos;
   if(i!=1 && !prefix(n,"npc_")){
    if(!frame.count)continue;
    Vec p=frame.data[0].pos;
    float x=v.x-p.x,y=v.y-p.y,z=v.z-p.z;
    float a=v.x-eye.x,b=v.y-eye.y,c=v.z-eye.z;
    if(x*x+y*y+z*z>950.0f*950.0f && !(away && a*a+b*b+c*c<=950.0f*950.0f))continue;
   }
   auto& b=frame.data[frame.count++];b.id=i;b.serial=e.serial;
   int j=0;for(;j<23 && n[j];j++)b.name[j]=n[j];for(;j<24;j++)((volatile char*)b.name)[j]=0;
   b.pos=v;b.rot=snap.rot;b.lo=snap.lo;b.hi=snap.hi;
   if(!actor&&frame.magic==0x31304252)moverPose(b,e,n);
   if(i!=1 && actor)npcState(e,b);
  }
  if(AshenProp::link.enabled&&sim)AshenProp::link.tick(list);
  frameTiming.scanDone();
  AshenMove::link.flush(frame.count<480);
  fogState.send(fd,list); // numbered as the sample that follows
  ++frame.seq;
  handLog.record();
  sendView(fd);
  if(frame.count && frame.data[0].id==1 && exact(frame.data[0].name,"player"))
   sendPlayer(fd,list[1],frame.data[0].pos);
  sendto(fd,(const char*)&frame,32+80*frame.count,0,dest,16);
#if ASHEN_ANIM
  selectRags(list,length);
  applyGear();
  int size=finishAnimation();
  sendto(fd,(const char*)&anim,size,0,animDest,16);
  if(vitals.header.count)
   sendto(fd,(const char*)&vitals,sizeof(AnimHeader)+vitals.header.count*sizeof(Vital),0,animDest,16);
  capture.record(&anim,size);
  arrows.send(fd,list,length);
  // Also when empty: UE then knows that the removed ones are gone.
  if(mechanisms && laterMap())
   sendto(fd,(const char*)&props,sizeof(AnimHeader)+props.header.count*sizeof(AnimRecord),0,animDest,16);
  faces.send(fd,away || !frame.count?eye:frame.data[0].pos);
#endif
  frameTiming.finish(frame.seq,frame.ms,sim);
 }
 virtual void LevelShutdown(){
  if(AshenProp::link.enabled)AshenProp::link.clear();
  AshenSheet::link.finish();
  if(AshenMove::link.enabled)AshenMove::link.reset();
  frameTiming.reset();
#if ASHEN_ANIM
  faces.flush();
#endif
  AshenConsole::close();
  capture.flush();handLog.flush();list=nullptr;length=0;used=0;active=false;}
 virtual void ClientActive(void*){} virtual void ClientDisconnect(void*){}
 virtual void ClientPutInServer(void*,const char*){} virtual void SetCommandClient(int){}
 virtual void ClientSettingsChanged(void*){}
 virtual int ClientConnect(bool*,void*,const char*,const char*,char*,int){return 0;}
 virtual int ClientCommand(void*){return 0;}
 virtual int NetworkIDValidated(const char*,const char*){return 0;}
};
#undef sendto
#undef WriteFile
static Stream stream;
extern "C" __declspec(dllexport) void* CreateInterface(const char* type,int* result){
 const char* id="ISERVERPLUGINCALLBACKS001";while(*type && *type==*id){++type;++id;}
 bool ok=!*type && !*id;if(result)*result=ok?0:1;return ok?&stream:nullptr;
}
