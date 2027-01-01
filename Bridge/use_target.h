// TG01: what the game itself would use now, for the prompt in UE and the aim
// help of controls.py. Included by bridge.cpp; only reads. RB_USE_TARGET=0: off.
// A datagram of its own, so an older UE or controls.py ignores it.
//
// server.dll, FUN_22466a80: m_iTargetPossibleAction (+577c) 0 nothing, 1 holds
// an object, 2 can be picked up, 3 usable, 5 goes to the inventory;
// m_hTargetPossibleAction (+5780), m_hCurHighlighted (+5784).
// A key does not go in through +use. CHudCombine (client 2422c380, 241eabf0)
// wants a thin ray through the socket while E is down, but +use also accepts a
// 7 unit hull: "E" then reaches the lock and nothing happens. A socket fits an
// item when it is combinable (+7a4) and its name is one of the item's active
// targets (22469980: names 90c + 44*k, active bb1 + k).
static struct UseTarget{
 enum:U{known=1,dead=2,away=4,eyeOk=8,boxOk=16,socketOk=32,rayHit=64,hullHit=128,stealthOk=256};
 struct Data{
  U magic,seq,ms,flags;int action,id,serial;U model;int highlighted;float stealth;
  Vec eye,angles,lo,hi;             // world box of the target
  int socket;U key;Vec slo,shi;     // the socket and the model of the item for it
  char type[24],name[32];
 } p;
 static_assert(sizeof(Data)==176);
 struct Wanted{U name,model;} wanted[16];
 struct Found{int id,serial;U name,model;} found[4];
 int wants,cursor;bool on;U sentAt,bagAt;
 void open(){
  char value[4];
  on=!(GetEnvironmentVariableA("RB_USE_TARGET",value,sizeof value)==1 && value[0]=='0');
 }
 void reset(){
  wants=0;cursor=2;sentAt=bagAt=0;
  for(auto& f:found)f.id=0;
 }
 static U hash(const char* s){ // names compare without case (22525ad9)
  U h=2166136261u;
  for(;*s;s++){char c=*s;if(c>='A'&&c<='Z')c+=32;h=(h^(unsigned char)c)*16777619u;}
  return h;
 }
 static const Edict* resolve(Edict* list,int length,U handle){
  int id=handle&4095;U actual;
  if(handle==~0u || id<2 || id>=length || !className(list[id],id))return nullptr;
  return field(list[id].ent,0x768,actual) && actual==handle?&list[id]:nullptr;
 }
 static bool worldBox(const void* ent,Vec& lo,Vec& hi){
  Snapshot s;
  if(!snapshot(ent,s))return false;
  Basis b=basis(s.rot);
  const float *l=&s.lo.x,*h=&s.hi.x,*o=&s.pos.x;float *a=&lo.x,*z=&hi.x;
  for(int i=0;i<3;i++){
   a[i]=z[i]=o[i];
   for(int j=0;j<3;j++){
    float x=b.m[i][j]*l[j],y=b.m[i][j]*h[j];
    a[i]+=x<y?x:y;z[i]+=x<y?y:x;
   }
  }
  return finite(lo)&&finite(hi);
 }
 // Distance along the view ray to a box grown by `grow`, or -1.
 static float ray(const Vec& eye,const Vec& angles,const Vec& lo,const Vec& hi,float grow){
  Basis b=basis(angles);
  const float *e=&eye.x,*l=&lo.x,*h=&hi.x;float from=0,to=130; // PlayerTakeDist
  for(int i=0;i<3;i++){
   float d=b.m[i][0],a=l[i]-grow-e[i],z=h[i]+grow-e[i];
   if(d<1e-6f && d>-1e-6f){if(a>0||z<0)return -1;continue;}
   a/=d;z/=d;if(a>z){float t=a;a=z;z=t;}
   if(a>from)from=a;if(z<to)to=z;
  }
  return from<=to?from:-1;
 }
 void bag(Edict* list,int length){
  static U item[50];U handle;
  wants=0;
  if(!field(list[1].ent,0x2328,handle))return; // the inventory, as in UI01
  const Edict* e=resolve(list,length,handle);
  if(!e || !exact(className(*e,int(handle&4095)),"mm_inventory") || !copyBytes((const char*)e->ent+0xbc8,item,sizeof item))return;
  for(U one:item){
   const Edict* i=resolve(list,length,one);
   unsigned char active[10];char name[64];
   if(!i || !copyBytes((const char*)i->ent+0xbb1,active,sizeof active))continue;
   for(int k=0;k<10 && wants<16;k++)
    if(active[k]==1 && readName((const char*)i->ent+0x90c+0x44*k,name,sizeof name) && *name)
     wanted[wants++]={hash(name),modelHash(i->ent,0x278)};
  }
 }
 bool fits(const Edict& e,int id,U& name,U& model){
  const char* text;char copy[64];unsigned char combinable;
  if(!className(e,id) || !field(e.ent,0x7a4,combinable) || combinable!=1 ||
     !field(e.ent,0x334,text) || !readName(text,copy,sizeof copy) || !*copy)return false;
  name=hash(copy);
  for(int i=0;i<wants;i++)if(wanted[i].name==name){model=wanted[i].model;return true;}
  return false;
 }
 // A part of the entity list per frame; what was found is checked again each time.
 void sockets(Edict* list,int length){
  U name,model;
  for(auto& f:found)if(f.id){
   if(!wants || list[f.id].serial!=f.serial || !fits(list[f.id],f.id,name,model))f.id=0;
   else{f.name=name;f.model=model;}
  }
  if(!wants)return;
  for(int n=0;n<128;n++){
   if(++cursor>=length)cursor=2;
   if(!fits(list[cursor],cursor,name,model))continue;
   Found* slot=nullptr;
   for(auto& f:found){
    if(f.id==cursor){slot=nullptr;break;}
    if(!f.id && !slot)slot=&f;
   }
   if(slot)*slot={cursor,list[cursor].serial,name,model};
  }
 }
 void send(U fd,Edict* list,int length){
  if(!on)return;
  const char* type=className(list[1],1);
  if(!type || !exact(type,"player"))return;
  U now=GetTickCount();
  if(sentAt && now-sentAt<8)return;
  sentAt=now;
  U seq=p.seq;
  for(U i=0;i<sizeof p;i++)((volatile char*)&p)[i]=0;
  p.magic=0x31304754;p.seq=seq+1;p.ms=now;
  const void* base=list[1].ent;
  int life;U view,self,target,lit;Vec offset;unsigned char enabled;Snapshot me;
  if(!field(base,0x300,life) || life)p.flags|=dead;
  if(!field(base,0x26d0,view) || (view!=~0u && !(field(base,0x768,self) && self==view)))p.flags|=away;
  if(field(base,0x1bb5,enabled) && enabled==1 && field(base,0x29dc,p.stealth) && p.stealth>=0 && p.stealth<=1)p.flags|=stealthOk;
  else p.stealth=0;
  if(field(base,0x577c,p.action) && field(base,0x5780,target) && field(base,0x5784,lit)){
   p.flags|=known;
   if(resolve(list,length,lit))p.highlighted=int(lit&4095);
   const Edict* e=p.action?resolve(list,length,target):nullptr;
   if(e){
    p.id=int(target&4095);p.serial=e->serial;p.model=modelHash(e->ent,0x278);
    type=className(*e,p.id);
    for(int i=0;i<23 && type[i];i++)p.type[i]=type[i];
    if(!readName((const char*)e->ent+0x8a8,p.name,sizeof p.name))
     for(U i=0;i<sizeof p.name;i++)((volatile char*)p.name)[i]=0;
    if(worldBox(e->ent,p.lo,p.hi))p.flags|=boxOk;
   }
  }
  if(!(p.flags&(dead|away)) && field(base,0x774,offset) && field(base,0x1f88,p.angles) && snapshot(base,me) &&
     finite(offset) && finite(p.angles)){
   p.eye={me.pos.x+offset.x,me.pos.y+offset.y,me.pos.z+offset.z};p.flags|=eyeOk;
   if(!bagAt || now-bagAt>=250){bag(list,length);bagAt=now;}
   sockets(list,length);
   float best=1e9f;
   for(auto& f:found){
    Vec lo,hi;
    if(!f.id || !worldBox(list[f.id].ent,lo,hi))continue;
    float hull=ray(p.eye,p.angles,lo,hi,7),thin=ray(p.eye,p.angles,lo,hi,0);
    // Close by but not aimed at: named without hullHit, only for the prompt.
    float score=hull;
    if(hull<0){
     Vec c={(lo.x+hi.x)*.5f-p.eye.x,(lo.y+hi.y)*.5f-p.eye.y,(lo.z+hi.z)*.5f-p.eye.z};
     float d=root(c.x*c.x+c.y*c.y+c.z*c.z);Basis b=basis(p.angles);
     if(d>72 || c.x*b.m[0][0]+c.y*b.m[1][0]+c.z*b.m[2][0]<d*.7f)continue;
     score=1000+d;
    }
    if(score>=best)continue;
    best=score;p.socket=f.id;p.key=f.model;p.slo=lo;p.shi=hi;
    p.flags=(p.flags&~U(rayHit|hullHit))|socketOk|(hull>=0?U(hullHit):0u)|(thin>=0?U(rayHit):0u);
   }
  }
  sendto(fd,(const char*)&p,sizeof p,0,uiDest,16);
  static unsigned char inputDest[16]={2,0,0x6d,0x74,127,0,0,1}; // 28020
  sendto(fd,(const char*)&p,sizeof p,0,inputDest,16);
 }
} useTarget;
