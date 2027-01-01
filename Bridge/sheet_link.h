#pragma once
#include "sheet_wire.h"

// Included after prop_link.h (image, bind, recvfrom). Runs only on the game's
// main thread. The addresses below are RVAs in the SP version of client.dll.
namespace AshenSheet {
using Ptr=const char*;
using Byte=unsigned char;
static bool equalBytes(const void* a,const void* b,U size){
 for(U i=0;i<size;++i)if(((const Byte*)a)[i]!=((const Byte*)b)[i])return false;
 return true;
}
static bool pointsTo(Ptr address,Ptr expected){
 Ptr value;return copyBytes(address,&value,4)&&value==expected;
}
struct Log {
 void* file;
 void open(){
  char path[1056];
  U n=GetEnvironmentVariableA("RB_FRAME_PATH",path,1024);
  if(!n||n>=1024)n=GetEnvironmentVariableA("RB_CAPTURE",path,1024);
  if(n>=1024)n=0;
  while(n&&path[n-1]!='/'&&path[n-1]!='\\')--n;
  const char name[]="sheet.log";
  for(U i=0;i<sizeof name;i++)path[n+i]=name[i];
  file=CreateFileA(path,4,1,nullptr,4,0x80,nullptr); // append, even after a plugin reload
  if(file==(void*)-1)file=nullptr;
 }
 void close(){if(file)CloseHandle(file);file=nullptr;}
 static void number(char*& p,U n){
  char buf[10];int i=0;
  do{buf[i++]=char('0'+n%10);n/=10;}while(n);
  while(i)*p++=buf[--i];
 }
 static void put(char*& p,const char* s){while(*s)*p++=*s++;}
 static void integer(char*& p,int n){if(n<0)*p++='-';number(p,n<0?0u-U(n):U(n));}
 void line(const char* tag,const Command* c=nullptr,int code=0,int before=-1,int after=-1){
  if(!file)return;
  char buf[220],*p=buf;
  number(p,GetTickCount());put(p," SH01 ");put(p,tag);
  if(c){
   put(p," session=");number(p,c->session);put(p," seq=");number(p,c->seq);
   put(p," kind=");number(p,c->kind);
   put(p,c->kind==Buy?" buy":c->kind==Use?" use":c->kind==Move?" move":c->kind==Drop?" drop":" unknown");
   put(p," arg=");number(p,c->arg);
   put(p," arg2=");number(p,c->arg2);put(p," result=");integer(p,code);
   put(p," points=");integer(p,before);put(p,"->");integer(p,after);
  }
  *p++='\n';U written;WriteFile(file,buf,U(p-buf),&written,nullptr);
 }
};

// The 31 cells of the UI map to 26 *pointers*, not integers passed to the
// purchase API. 1fba53 sets EAX=cell before 1f9cd0. Its switch (1f9d84)
// loads the following entries of 3d8d9c. 1e5990 compares pointer identity.
static constexpr signed char keys[SkillCount]={
 0,1,5,3,7,2,13,4,6,11,12,9,8,10,-1,14,15,-1,16,21,-1,-1,17,23,22,18,19,24,20,-1,25
};
struct Vector {Ptr data;int capacity,grow,count;Ptr debug;};
struct Info {int maximum;Vector requirements,levels;};
static_assert(sizeof(Info)==44);
struct Bag {U handles[ItemCount];int counts[ItemCount],cells[ItemCount];};
static_assert(sizeof(Bag)==600);
struct Client {
 Ptr base,engine,input,player,bag,panel;
 Ptr key[26];
 Info info[26];
 Bag items;
 template<typename R,typename... A> R call(U rva,Ptr self,A... args)const{
  return reinterpret_cast<R(__thiscall*)(Ptr,A...)>(U(base)+rva)(self,args...);
 }
 bool supported(){
  if(!AshenProp::image(base,0x456c62bb,0x5b5000)||
     !AshenProp::image(engine,0x456c6273,0x78c000)||
     !AshenProp::image(GetModuleHandleA("server.dll"),0x456c6393,0x94e000))return false;
  // This includes all four CHLInput setters and the branches of the original
  // right-click handler. Compare relocated absolute operands separately.
  static constexpr U signatures[][3]={
   {0x1e64b0,0x29a4818b,0xccc30000},{0x1c5e40,0x2c0cc181,0x55e90000},
   {0x17e250,0x0424448b,0xf18b5056},{0x1eaf20,0x5308ec83,0x24748b56},
   {0x1e5990,0x04244c8b,0x0c39c033},{0x0eac70,0x5668ec83,0x247c8b57},
   {0x1e7470,0xe8f18b56,0xffe98378},{0x1fb1a0,0x0424448b,0x88818c8d},
   {0x1fd600,0x83ec8b55,0xec81f8e4},{0x1fc290,0xf9e85651,0x8bffff29},
   {0x17e280,0x5c8b5351,0xdb851024},{0x23cec0,0x0824448b,0x5553c085},
   {0x203470,0x0204ec81,0x55530000},{0x203700,0x0200ec81,0x8b550000},
   {0x203300,0x245c8b53,0x33575608},{0x2033b0,0x245c8b53,0x8b575608},
   {0x2037f0,0xfeb49be8,0x0fc085ff},{0x203b40,0xe8e98b55,0xfffeb148},
   {0x225820,0x8d575653,0xcf8b2079},{0x2466d0,0x0424448b,0xf18b5056},
   {0x2466a0,0x0424448b,0x0824548a},{0x2466f0,0x0424448b,0x0824548b},
   {0x2472b0,0x0424448b,0x50f18b56},{0x1f3c10,0xe8f18b56,0xffffb078},
   {0x11660,0x1fd4c181,0x35e90000},{0x11670,0x1fd8c181,0x25e90000},
   {0x11680,0x1fdcc181,0x15e90000},{0x10730,0xccc3c033,0xcccccccc},
   {0x119870,0xccc3c18b,0xcccccccc}
  };
  U code[2];
  for(auto& sig:signatures)
   if(!copyBytes(base+sig[0],code,8)||code[0]!=sig[1]||code[1]!=sig[2])return false;
  Byte local[6],armor[7],demo[6];
  if(!copyBytes(base+0x1eec90,local,6)||local[0]!=0xa1||local[5]!=0xc3||
     !pointsTo(base+0x1eec91,base+0x5294fc)||
     !copyBytes(base+0x1e7970,armor,7)||armor[0]!=0x6a||armor[1]||armor[2]!=0x68||
     !pointsTo(base+0x1e7973,base+0x3d8e04)||
     !copyBytes(engine+0x244e0,demo,6)||demo[0]!=0xb9||demo[5]!=0xe9||
     !pointsTo(engine+0x244e1,engine+0x3b7220)||
     !copyBytes(engine+0x23c20,code,8)||code[0]!=0x3d83c033||code[1]!=U(engine+0x3b7348)||
     !copyBytes(engine+0x254d0,code,8)||code[0]!=0x14d99be9)return false;
  input=base+0x513f68;
  Ptr vt=base+0x33d3c4,ev=engine+0x2fb0c4;
  return pointsTo(base+0x3d0540,input)&&pointsTo(input,vt)&&
   pointsTo(vt+0x24,base+0x2472b0)&&pointsTo(vt+0x34,base+0x2466f0)&&
   pointsTo(vt+0x5c,base+0x2466a0)&&pointsTo(vt+0x64,base+0x2466d0)&&
   pointsTo(base+0x3f5c94,engine+0x389220)&&pointsTo(engine+0x389220,ev)&&
   pointsTo(ev,engine+0x254d0)&&pointsTo(ev+0x74,engine+0x23c20)&&pointsTo(ev+0x14c,engine+0x244e0)&&
   copyBytes(base+0x3d8d9c,key,sizeof key);
 }
 // 1fd270 checks InGame and demo state before opening the sheet. No setter
 // requires the Source panel to be visible. Never cache entities across ticks.
 int acquire(){
  Ptr api=engine+0x389220;
  if(!reinterpret_cast<bool(__thiscall*)(Ptr)>(U(engine)+0x23c20)(api)||
      reinterpret_cast<bool(__thiscall*)(Ptr)>(U(engine)+0x244e0)(api))return IsPaused;
  player=reinterpret_cast<Ptr(__cdecl*)()>(U(base)+0x1eec90)();
  Ptr entities;
  if(!player||!pointsTo(player,base+0x37fff4)||
     !copyBytes(base+0x3c9e6c,&entities,4)||!entities)return NoPlayer;
  Byte life,waiting;int blocked,move;
  if(!field(player,0x1c4,life)||!field(player,0x2058,blocked)||
     !field(player,0x2060,waiting)||!field(player,0x394,move))return NoPlayer;
  if(life)return IsDead;
  bag=call<Ptr>(0x1c5e40,player);
  if(!bag||!pointsTo(bag,base+0x384704)||!copyBytes(bag+0x1388,&items,sizeof items))return NoPlayer;
  Ptr hud=call<Ptr>(0x225820,base+0x534400,base+0x382e30);
  if(!hud||!pointsTo(hud,base+0x382ffc)||!pointsTo(hud-0xd0,base+0x38303c))return Unavailable;
  panel=hud-0xd0;
  if(blocked||waiting||move==9||move==10||call<bool>(0x1e7470,player))return IsFrozen;
  return 0;
 }
 bool skills(State& s){
  Vector levels,definitions;int values[26];Ptr names[26];
  if(!field(player,0x24ec,levels)||!field(player,0x2508,definitions)||
     levels.count<26||definitions.count<26||
     !copyBytes(levels.data,values,sizeof values)||!copyBytes(definitions.data,info,sizeof info)||
     !copyBytes(base+0x5292d8,names,sizeof names))return false;
  bool missing[26];
  for(int i=0;i<26;i++){
   const Info& def=info[i];
   if(!key[i]||names[i]!=key[i]||values[i]<0||values[i]>254||
      def.maximum<0||def.maximum>254||def.levels.count<=def.maximum||
      def.requirements.count<0||def.requirements.count>26)return false;
   // 1eafba..1eb095: any one fully learned prerequisite suffices.
   missing[i]=def.requirements.count!=0;
   Ptr deps[26];
   if(def.requirements.count&&!copyBytes(def.requirements.data,deps,4*def.requirements.count))return false;
   for(int j=0;j<def.requirements.count;j++){
    int k=0;while(k<26&&deps[j]!=names[k])++k;
    if(k==26)return false; // 1e94f0 indexes the level vector without testing -1
    if(values[k]==info[k].maximum)missing[i]=false;
   }
  }
  for(int i=0;i<SkillCount;i++){
   int id=keys[i];if(id<0)continue;
   const Info& def=info[id];Skill& out=s.skill[i];
   out.level=Byte(values[id]);out.max=Byte(def.maximum);out.state=Exists;
   if(out.level>=out.max){out.state|=AtMax;continue;}
   int cost;
   if(!def.levels.data||!copyBytes(def.levels.data+24*(out.level+1),&cost,4)||cost<0||cost>=255)return false;
   out.cost=Byte(cost);
   if(call<bool>(0x1eaf20,player,key[id],-1))out.state|=CanBuy;
   else {
    if(cost>s.points)out.state|=NeedsPoints;
    if(missing[id]||cost<=s.points)out.state|=NeedsSkill;
   }
  }
  return true;
 }
 // Reject an item while the two halves of the local game disagree on its
 // identity or cell. Source transmits 11 index bits and 10 serial bits, then
 // 0d9d90/05c110 repack the serial above bit 11 in the client handle.
 bool present(int i,const Bag& server)const{
  U h=items.handles[i];
  return h!=~0u&&server.handles[i]!=~0u&&!(h&0x800)&&
   (h&0xfff)&&!((server.handles[i]^h)&0x3fffff)&&
   U(items.cells[i])<CellCount&&server.cells[i]==items.cells[i];
 }
 int index(int cell)const{
  return call<int>(0x203300,bag,cell);
 }
 void equipment(State& s){
  // Same conversions as 1fb943..1fb9dc. A held weapon need not be the same
  // entity as the bag entry. 203700 maps it back to its cell by name/model.
  static constexpr U getters[6]={0x1f3c10,0x11660,0x1e7970,0x11680,0,0x11670};
  for(int j=0;j<6;j++){
   if(!getters[j])continue;
   Ptr ent=call<Ptr>(getters[j],player);if(!ent)continue;
   int cell=call<int>(0x203700,bag,ent);
   if(U(cell)>=CellCount)continue;
   int i=index(cell);if(U(i)>=ItemCount)continue;
   s.equipped[j]=i;s.usable[i]|=Equipped;
  }
 }
 int checkItem(Ptr ent,bool equipped)const{
  Ptr vt,asWeapon;
  if(!ent||!copyBytes(ent,&vt,4)||U(vt)-U(base)>=0x5b5000||!field(vt,0x48,asWeapon))return MissingItem;
  // All entity vtables in this build use one of the two AsWeapon methods.
  bool weapon=asWeapon==base+0x119870;
  if(!weapon&&asWeapon!=base+0x10730)return Unavailable;
  if(weapon&&!call<Ptr>(0x203470,bag,ent))return Unavailable;
  if(!equipped&&(weapon||vt==base+0x38f494)){
   bool other=false;
   if(!call<bool>(weapon?0x17e280:0x23cec0,ent,player,&other))return other?Refused:Requirement;
  }
  return 0;
 }
 int dispatch(const Command& c,const State& s,const Bag& server,Edict* list,int length){
  int i=int(c.arg);
  if(c.kind==Buy){
   if(c.arg-FirstSkill>=SkillCount||keys[i-FirstSkill]<0||c.arg2)return BadArgument;
   const auto& skill=s.skill[i-FirstSkill];
   if(skill.state&AtMax)return MaxLevel;
   if(skill.state&NeedsPoints)return TooExpensive;
   Ptr name=key[keys[i-FirstSkill]];
   if(!(skill.state&CanBuy)||!call<bool>(0x1eaf20,player,name,-1))return Requirement;
   int pending;if(!field(input,0x128,pending)||pending!=-1)return Refused;
   call<void>(0xeac70,player,base+0x3837d4,0,0); // Upgrade_skill, as at 1fd95c
   call<void>(0x2466d0,input,name);
   return field(input,0x128,pending)&&pending==keys[i-FirstSkill]?Sent:Refused;
  }
  if(c.kind==Move){
   if(c.arg>=CellCount||c.arg2>=CellCount||c.arg==c.arg2)return BadArgument;
   i=index(i);
  }else if((c.kind!=Use&&c.kind!=Drop)||c.arg>=ItemCount||c.arg2>=2048)return BadArgument;
  if(U(i)>=ItemCount||!present(i,server))return MissingItem;
  const char* type;
  if(!Interface::resolve(list,length,server.handles[i],type))return MissingItem;
  if(c.kind!=Move&&c.arg2&&c.arg2!=(server.handles[i]&4095))return Stale;
  Ptr item=call<Ptr>(0x1fb1a0,bag,i);
  int cell=items.cells[i];
  if(!item||index(cell)!=i)return MissingItem;
  if(c.kind==Move||c.kind==Drop){
   int pending;
   if(!field(input,0x130,pending)||pending!=-999)return Refused;
   // 1fbb10 and 1fc0ba both use cells. -1 as destination is drop.
   call<void>(0x2466f0,input,cell,c.kind==Drop?-1:int(c.arg2));
   return Sent;
  }
  int reason=checkItem(item,call<bool>(0x1fc290,panel,item));
  if(reason)return reason;
  int use;U weapon;
  if(!field(input,0x11c,use)||use!=-1||!field(input,0xf8,weapon)||weapon!=~0u)return Refused;
  // 1fdacb: ECX=MM_CharacterSheet, args (display cell, item index), ret 8.
  // Leave equipped toggles, books, armor and the actual weapon selection to it.
  call<void>(0x1fd600,panel,cell,i);
  if(field(input,0x11c,use)&&use==i)return Sent;
  if(field(input,0xf8,weapon)&&weapon!=~0u)return Sent;
  return pointsTo(item,base+0x390354)?Sent:Refused;
 }
};
static struct Link {
 U fd,session,seq,lastScan,lastSent,lastCommand;
 bool scanned,sent,disabled,checked,repeat;
 Log log;
 Client client;
 Bag server;
 State state,previous;
 Command pending,ignored;
 int before;
 U pendingAt;
 void open(){
  char value[4];ui.sheetIndices=false;
  if(!ui.on||(GetEnvironmentVariableA("RB_UI_SHEET",value,sizeof value)==1&&*value=='0'))return;
  log.open();
  unsigned char addr[16]={2,0,CommandPort>>8,CommandPort&255,127,0,0,1};
  U on=1;fd=socket(2,2,17);
  if(fd==~0u||ioctlsocket(fd,0x8004667e,&on)||bind(fd,addr,16)){
   if(fd!=~0u)closesocket(fd);
   log.line("disabled: socket/bind 28039");log.close();return;
  }
  session=GetTickCount();ui.sheetIndices=true;
 }
 void finish(){
  if(!ui.sheetIndices)return;
  if(pending.seq)log.line("sent/interrupted",&pending,Sent,before,-1);
  pending.seq=0;
 }
 void close(){
  if(!ui.sheetIndices)return;
  finish();closesocket(fd);log.close();ui.sheetIndices=false;
 }
 void activate(){
  if(!ui.sheetIndices)return;
  finish();
  if(!++session)++session;
  scanned=sent=disabled=checked=repeat=false;
  lastCommand=ignored.seq=state.doneSeq=0;state.doneResult=0;
 }
 bool abi(bool command){
  if(disabled)return false;
  Ptr base=GetModuleHandleA("client.dll"),engine=GetModuleHandleA("engine.dll");
  if(!base||!engine)return false;
  if(!checked||command||base!=client.base||engine!=client.engine){
   client.base=base;client.engine=engine;
   if(!client.supported()){
    disabled=true;log.line("disabled: DLL version, signature or vtable mismatch");return false;
   }
   checked=true;
  }
  return true;
 }
 int snapshot(Edict* list,int length,bool sim,bool command){
  state.flags=sim?0:Paused;state.points=ui.p.skillPoints;
  for(auto& skill:state.skill)skill={0,0,255,0};
  for(auto& slot:state.equipped)slot=-1;
  for(auto& item:state.usable)item=0;
  if(!sim)return IsPaused;
  if(!abi(command||!sent||lastScan-lastSent>=1000))return Unavailable;
  const char* type=className(list[1],1);
  Ptr p=(Ptr)list[1].ent;U flags,blocked,handle;Byte life,bars;float hp;
  if(!type||!exact(type,"player")||!field(p,0x300,life)||!field(p,0x310,hp)||
     !field(p,0x330,flags)||!field(p,0x1cdc,bars)||!field(p,0x5770,blocked)||!field(p,0x2328,handle)||
     !field(p,0x2b3c,state.points))return NoPlayer;
  if(life||!(hp>0))return IsDead;
  if(blocked||bars||(flags&0x60)){state.flags=Frozen;return IsFrozen;}
  auto inventory=Interface::resolve(list,length,handle,type);
  if(!inventory||!exact(type,"mm_inventory")||!copyBytes((Ptr)inventory->ent+0xbc8,&server,sizeof server))return NoPlayer;
  int gate=client.acquire();
  if(gate){state.flags=gate==IsFrozen?Frozen:gate==IsPaused?Paused:0;return gate;}
  U clientBag;
  if(!field(client.player,0x2c0c,clientBag)||((clientBag^handle)&0x3fffff)||
     state.points!=client.call<int>(0x1e64b0,client.player)||state.points<0){
   state.flags=Paused;return IsPaused;
  }
  if(!client.skills(state))return Unavailable;
  client.equipment(state);
  for(int i=0;i<ItemCount;++i){
   if(!client.present(i,server))continue;
   Ptr item=client.call<Ptr>(0x1fb1a0,client.bag,i);
   int result=client.checkItem(item,(state.usable[i]&Equipped)!=0);
   if(!result)state.usable[i]|=CanUse;
   else if(result==Requirement||result==Refused)state.usable[i]|=CannotUse;
  }
  state.flags=Ready;return 0;
 }
 bool receive(Command& c){
  for(int n=0;n<16;n++){
   Byte from[16];int len=16;
   int size=recvfrom(fd,(char*)&c,sizeof c,0,from,&len);
   if(size<0)return false;
   if(size!=sizeof c||len!=16||from[0]!=2||from[4]!=127||from[5]||from[6]||from[7]!=1||
      !equalBytes(c.magic,"SC01",4)||!c.seq)continue;
   if(c.session!=session||(lastCommand&&int(c.seq-lastCommand)<=0)){
    if(c.session==session&&c.seq==lastCommand){repeat=true;continue;}
    // An old datagram must never acknowledge a new command in another session
    // or replace the newest result. Log the rejection once per retry burst.
    if(c.session!=ignored.session||c.seq!=ignored.seq){
     ignored=c;log.line("ignored",&c,c.session==session?Stale:BadSession,state.points,state.points);
    }
    continue;
   }
   return true;
  }
  return false;
 }
 void tick(Edict* list,int length,bool sim){
  U now=GetTickCount();Command c;
  bool command=receive(c);
  // Do not defer an ACK by a second scan period when a command arrives
  // just before the 100 ms send limit.
  bool ackDue=sent&&now-lastSent>=100&&(repeat||state.doneSeq!=previous.doneSeq);
  if(!command&&!ackDue&&scanned&&now-lastScan<100)return;
  scanned=true;lastScan=now;
  int gate=snapshot(list,length,sim,command);
  if(pending.seq&&((state.points>=0&&state.points!=before)||now-pendingAt>=800||command)){
   log.line(state.points>=0&&state.points!=before?"sent/change":"sent/unconfirmed",&pending,Sent,before,state.points);
   pending.seq=0;
  }
  if(command){
   lastCommand=state.doneSeq=c.seq;
   int result=gate?gate:client.dispatch(c,state,server,list,length);
   state.doneResult=result;
   if(result==Sent&&c.kind==Buy){pending=c;pendingAt=now;before=state.points;}
   else log.line(result==Sent?"sent":"denied",&c,result,state.points,state.points);
  }
  if(sent&&now-lastSent<100)return;
  if(sent&&!repeat&&now-lastSent<1000&&equalBytes((Byte*)&state+16,(Byte*)&previous+16,sizeof state-16))return;
  state.magic[0]='S';state.magic[1]='H';state.magic[2]='0';state.magic[3]='1';
  state.seq=++seq;state.ms=now;state.session=session;
  Byte address[16]={2,0,StatePort>>8,StatePort&255,127,0,0,1};
  if(sendto(fd,(const char*)&state,sizeof state,0,address,16)==sizeof state){
   for(U i=0;i<sizeof state;i++)((volatile Byte*)&previous)[i]=((Byte*)&state)[i];
   sent=true;repeat=false;lastSent=now;
  }
 }
} link;
}
