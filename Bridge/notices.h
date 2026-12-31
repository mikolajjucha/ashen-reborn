// OB01: objectives and skill points of the player, for the notices in UE.
// Included by bridge.cpp; only reads. Sent on a change and every half second.
// RB_NOTICES=0: off. An older UE ignores the datagram.
//
// server.dll 22419940 / 22419cd0: eight names of 33 bytes, primary at +2d50
// (count +2f64), secondary at +2e58 (count +2f68); a finished one is renamed
// to "$$$name". m_iSkillPoints +2b3c.
static struct Notices{
 struct Data{U magic,seq,ms;int points,primary,secondary;char names[16][33];} p;
 static_assert(sizeof(Data)==552);
 bool on;U readAt,sentAt,last;
 void open(){
  char value[4];
  on=!(GetEnvironmentVariableA("RB_NOTICES",value,sizeof value)==1 && value[0]=='0');
 }
 void reset(){readAt=sentAt=last=0;}
 void send(U fd,Edict* list){
  if(!on)return;
  U now=GetTickCount();
  if(readAt && now-readAt<100)return;
  readAt=now|1;
  const char* type=className(list[1],1);
  if(!type || !exact(type,"player"))return;
  const void* base=list[1].ent;
  if(!field(base,0x2b3c,p.points) || !field(base,0x2f64,p.primary) || !field(base,0x2f68,p.secondary) ||
     p.points<0 || p.points>100000 || p.primary<0 || p.primary>8 || p.secondary<0 || p.secondary>8 ||
     !copyBytes((const char*)base+0x2d50,p.names,sizeof p.names))return;
  U h=2166136261u;
  for(U i=12;i<sizeof p;i++)h=(h^((const unsigned char*)&p)[i])*16777619u;
  if(h==last && now-sentAt<500)return;
  last=h;sentAt=now;
  p.magic=0x3130424f;++p.seq;p.ms=now;
  sendto(fd,(const char*)&p,sizeof p,0,uiDest,16);
 }
} notices;
