// Dark Messiah SP / documented VSP001 callbacks; only reads game state.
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
static Rag ragdolls[4];
static U ragCount;
static struct AnimPacket{
 AnimHeader header;AnimRecord data[32];
 char extensions[3*sizeof(BlockHeader)+128*sizeof(Layer)+32*sizeof(Pose)+sizeof(ragdolls)];
} anim;
static_assert(sizeof(AnimPacket)==13192);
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
};
static void keep(int& slot,int offset){if(!slot)slot=offset;}
static void walk(SendTable* source,int base,Fields& f,int depth,int& budget){
 SendTable t;char name[64];
 if(depth>=20 || !copyBytes(source,&t,sizeof t) || !t.props || t.count<1 || t.count>4096)return;
 if(!readName(t.name,name,sizeof name))name[0]=0;
 // Only apply the darkm entity offsets to classes with the matching base.
 bool animating=exact(name,"DT_BaseAnimating");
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
static U indexHash(int index){
 if(!models || index<=0 || index>=2048)return 0;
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
 return h;
}
static U modelHash(const void* base,int offset){
 int index;
 return field(base,offset,index)?indexHash(index):0;
}
// darkm CBaseEntity: GetBaseEntity returns this (22019b90), network
// property at +454 (22019b80), class name at +11c (221d1b60).
// Cache the copied string only for the lifetime of this edict.
static struct ClassName{Entity* ent;int serial;char name[64];} classes[2048];
static const char* className(const Edict& e,int id){
 auto& c=classes[id];
 if((e.flags&6)!=4 || !e.ent || !e.net || (U)e.net!=(U)e.ent+0x454){
  c.ent=nullptr;return nullptr;
 }
 if(c.ent!=e.ent || c.serial!=e.serial){
  c.ent=nullptr;
  const char* p;
  if(!field(e.ent,0x11c,p) || !readName(p,c.name,sizeof c.name) || !*c.name)return nullptr;
  c.serial=e.serial;c.ent=e.ent;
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
 if(ragCount>=4)return;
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
struct RagHistory{int serial;U firstMs,lastQ;bool seen,selected;};
static RagHistory history[2048];
struct RagCandidate{int id;bool fresh;float score;U age;Vec pos,rot;};
static RagCandidate candidates[2048];
static int numCandidates;
static void trackRag(int id,int serial,const Vec& pos,const Vec& rot){
 auto& h=history[id];
 if(!h.seen || h.serial!=serial)h={serial,frame.ms,frame.seq,true,false};
 bool retained=h.selected && h.lastQ==frame.seq;
 h.selected=false;
 if(!frame.count || frame.data[0].id!=1)return;
 Vec p=frame.data[0].pos;
 float x=pos.x-p.x,y=pos.y-p.y,z=pos.z-p.z;
 float d2=x*x+y*y+z*z;
 bool fresh=frame.ms-h.firstMs<5000u;
 if(!fresh && d2>950.f*950.f)return;
 // A replacement in the same age group must be at least 10% closer.
 candidates[numCandidates++]={id,fresh,d2*(retained?.81f:1.f),frame.seq-h.lastQ,pos,rot};
}
static void selectRags(Edict* list,int length){
 // Stable ties by edict index. Validate only the best four plus any rejects.
 for(int i=0;i<numCandidates && ragCount<4;i++){
  int best=i;
  for(int j=i+1;j<numCandidates;j++){
   auto& a=candidates[j];auto& b=candidates[best];
   // Reserve one rotating slot every fourth frame to avoid starving parts.
   if(ragCount==3 && (frame.seq&3)==0 && a.age!=b.age){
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
  if(ragCount>before){history[id].selected=true;history[id].lastQ=frame.seq;}
 }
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
                   1u | (l.looping?2u:0u) | (l.finished?4u:0u)};
 }
}
static void append(char*& dst,const void* src,U n){
 // Variable-length copies without CRT memcpy.
 for(U i=0;i<n;i++)*(volatile char*)dst++=((const char*)src)[i];
}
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
struct Snapshot{Vec pos,rot,lo,hi,modelRot;};
static bool snapshot(const void* base,Snapshot& s,bool rigid=false){
 // One ReadProcessMemory per candidate, including the network owner
 // used by GetServerClass (221d1880). All offsets relative to CBaseEntity.
 struct State{
  U flags;char gap0[0x3e4-0x330];
  U parent;char gap1[0x3f8-0x3e8];
  Vec lo,hi;U solid;unsigned char solidFlags;char gap2[0x45c-0x415];
  Entity* owner;char gap3[0x6c4-0x460];
  Vec pos;char gap4[0x744-0x6d0];
  Vec rot,localPos,localRot;
 } b;
 static_assert(sizeof(State)==0x768-0x32c && __builtin_offsetof(State,pos)==0x6c4-0x32c);
 if(!copyBytes((const char*)base+0x32c,&b,sizeof b) || b.owner!=base || (b.flags&1))return false;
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
static void animation(Edict* list,int length,int id,bool view,const Snapshot& snap){
 auto& e=list[id];
 if(!view && anim.header.count==32)return;
 auto f=lookup(e.net);
 if(!f || !f->sequence)return;
 const void* base=e.ent;
 U owner;
 if(view && field(base,f->owner,owner) && (owner&4095)!=1)return;
 int seq;
 if(!field(base,f->sequence,seq) || seq<0 || seq>65535)return;
 // At capacity keep a late viewmodel in preference to the last NPC.
 U slot=anim.header.count;
 if(slot==32){
  while(slot && (anim.data[slot-1].flags&17))--slot;
  if(!slot)return;
  --slot;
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
 int effects;
 if(field(base,f->effects,effects) && (effects&32))r.flags|=8;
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
 r.pos=snap.pos;r.rot=(!view && id!=1 && finite(snap.modelRot))?snap.modelRot:snap.rot;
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
static void npcState(const Edict& e,const Item& b){
 // Only the four L00 classes verified by RTTI to derive from CMM_NPC_BaseBiped.
 if(ps.npc.count>=32 || (!exact(b.name,"npc_undead") && !exact(b.name,"npc_Phenrig") &&
    !exact(b.name,"npc_necro_guard") && !exact(b.name,"npc_necro_guard_bow")))return;
 struct Times{float any,player;} times;
 float health;
 unsigned char layer;
 // CAI_BaseNPC 222a3e05/66, 2229cbd2/cc00. BaseBiped 222aa76c, 222a9371.
 if(!field(e.ent,0x310,health) || !field(e.ent,0x1c98,times) || !field(e.ent,0x3af4,layer) ||
    layer>1 || !finite({health,times.any,times.player}))return;
 ps.data[ps.npc.count++]={b.id,b.serial,health,times.any,times.player,layer};
}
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
 if(alive && attached && field(base,0x774,offset) && field(base,0x1f88,angles) &&
    finite(offset) && finite(angles) && offset.x*offset.x+offset.y*offset.y+offset.z*offset.z<=110.f*110.f &&
    angles.x>=-180 && angles.x<=180 && angles.y>=-3600 && angles.y<=3600 && angles.z>=-360 && angles.z<=360){
  Vec eye={pos.x+offset.x,pos.y+offset.y,pos.z+offset.z};
  if(finite(eye)){p.eye=eye;p.angles=angles;p.flags|=1;}
 }
 int size=sizeof p;
 if(ps.npc.count)size+=sizeof(BlockHeader)+ps.npc.count*sizeof(NpcState);
 sendto(fd,(const char*)&ps,size,0,playerDest,16);
 capture.record(&ps,size);
}
struct Stream{
 U fd;Edict* list;int length;bool active;
 virtual bool Load(Factory engine,Factory){
  if(WSAStartup(0x202,ws))return false;
  fd=socket(2,2,17);U on=1;
  if(fd==~0u || ioctlsocket(fd,0x8004667e,&on)){if(fd!=~0u)closesocket(fd);WSACleanup();return false;}

#if ASHEN_ANIM
  models=engine?(ModelInfo*)engine("VModelInfoServer001",nullptr):nullptr;
#endif
  capture.open();frame.magic=0x31304252;return true;
 }
 virtual void Unload(){capture.close();list=nullptr;length=0;used=0;active=false;models=nullptr;closesocket(fd);WSACleanup();}
 virtual void Pause(){} virtual void UnPause(){}
 virtual const char* GetPluginDescription(){return "Ashen Reborn L00 0.2.0-beta.1";}
 virtual void LevelInit(const char* map){
  bool l00=map && (map[0]=='l'||map[0]=='L') && map[1]=='0' && map[2]=='0' && !map[3];
  bool l01a=map && (map[0]=='l'||map[0]=='L') && map[1]=='0' && map[2]=='1' && map[3]=='_' && (map[4]=='a'||map[4]=='A') && (!map[5]||map[5]=='/'||map[5]=='\\'||map[5]=='.');
  used=0;active=l00||l01a;
  frame.magic=l01a?0x41314252:0x31304252; // RB1A marks L01_A; the archive normalizes it to RB01.
  list=nullptr;
 }
 virtual void ServerActivate(Edict* e,int n,int maxPlayers){
  used=0;list=nullptr;length=0;
  for(auto& c:classes)c.ent=nullptr;
#if ASHEN_ANIM
  for(auto& h:history)h.seen=false;
#endif
  // n is only the edict count at map load. The view model, weapons and late
  // enemies get higher slots; engine.dll always allocates 0x800 zeroed edicts.
  if(e&&n>1&&n<=2048&&maxPlayers==1){list=e;length=2048;}
 }
 virtual void GameFrame(bool sim){
  if(!active || !list || (!sim && frame.magic!=0x41314252))return;
  frame.ms=GetTickCount();frame.count=0;frame.hasView=0;
  ps.npc={0x3130504e,0};
#if ASHEN_ANIM
  anim.header={0x31304e41,frame.seq+1,frame.ms,0};
  playerWeapon=0;ragCount=0;numCandidates=0;
#endif
  for(int i=1;i<length;i++){
   const auto& e=list[i];
   const char* n=className(e,i);
   if(!n)continue;
   bool actor=i==1 || prefix(n,"npc_");
   bool rb=frame.count<480 && (actor || prefix(n,"prop_") || prefix(n,"func_") ||
            prefix(n,"phys_") || prefix(n,"player") || exact(n,"weapon_arxsword"));
#if ASHEN_ANIM
   bool view=exact(n,"viewmodel") || exact(n,"predicted_viewmodel"); // 2240be0d
   bool rag=exact(n,"prop_ragdoll") || exact(n,"prop_ragdoll_attached") ||
            exact(n,"prop_ragdoll_puppet") || exact(n,"raggib");
   if(!rb && !actor && !view && !rag)continue;
#else
   if(!rb)continue;
#endif
   Snapshot snap;
   if(!snapshot(e.ent,snap,exact(n,"raggib")))continue;
#if ASHEN_ANIM
   if(actor || view)animation(list,length,i,view,snap);
   if(rag)trackRag(i,e.serial,snap.pos,snap.rot);
   if(!rb)continue;
#endif
   const Vec& v=snap.pos;
   if(i!=1 && !prefix(n,"npc_")){
    if(!frame.count)continue;
    Vec p=frame.data[0].pos;
    float x=v.x-p.x,y=v.y-p.y,z=v.z-p.z;
    if(x*x+y*y+z*z>950.0f*950.0f)continue;
   }
   auto& b=frame.data[frame.count++];b.id=i;b.serial=e.serial;
   int j=0;for(;j<23 && n[j];j++)b.name[j]=n[j];for(;j<24;j++)((volatile char*)b.name)[j]=0;
   b.pos=v;b.rot=snap.rot;b.lo=snap.lo;b.hi=snap.hi;
   if(i!=1 && actor)npcState(e,b);
  }
  ++frame.seq;
  if(frame.count && frame.data[0].id==1 && exact(frame.data[0].name,"player"))
   sendPlayer(fd,list[1],frame.data[0].pos);
  sendto(fd,(const char*)&frame,32+80*frame.count,0,dest,16);
#if ASHEN_ANIM
  selectRags(list,length);
  int size=finishAnimation();
  sendto(fd,(const char*)&anim,size,0,animDest,16);
  capture.record(&anim,size);
#endif
 }
 virtual void LevelShutdown(){capture.flush();list=nullptr;length=0;used=0;active=false;}
 virtual void ClientActive(void*){} virtual void ClientDisconnect(void*){}
 virtual void ClientPutInServer(void*,const char*){} virtual void SetCommandClient(int){}
 virtual void ClientSettingsChanged(void*){}
 virtual int ClientConnect(bool*,void*,const char*,const char*,char*,int){return 0;}
 virtual int ClientCommand(void*){return 0;}
 virtual int NetworkIDValidated(const char*,const char*){return 0;}
};
static Stream stream;
extern "C" __declspec(dllexport) void* CreateInterface(const char* type,int* result){
 const char* id="ISERVERPLUGINCALLBACKS001";while(*type && *type==*id){++type;++id;}
 bool ok=!*type && !*id;if(result)*result=ok?0:1;return ok?&stream:nullptr;
}
