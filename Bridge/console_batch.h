// Dark Messiah SP: tier0 serializes DevMsg/DevWarning and Msg through the
// same public SpewOutputFunc. The -condebug writer opens and closes the
// file for every call. Keep whole lines (including input for record.py).
#pragma once
extern "C" __declspec(dllimport) void* __stdcall GetProcAddress(const char*,const char*);
extern "C" __declspec(dllimport) U __stdcall GetCurrentThreadId();

namespace AshenConsole {
using Output=int (__cdecl *)(int,const char*);
using Get=Output (__cdecl *)();
using Set=void (__cdecl *)(Output);
using Msg=void (__cdecl *)(const char*,...);
static Output engineOutput;
static Get get;
static Set set;
static Msg msg;
static U owner,used,lines,calls,elapsed;
static int kind;
static bool installed,measuringOnly,sending,draining;
static char batch[960]; // engine console file formatter has 1024 bytes

static bool eligible(int type,const char* s){
 if(type==1)return prefix(s,"[GetStoredCombatMoves - ");
 return type==0 && (prefix(s,"input ") || prefix(s,"output: (") ||
  prefix(s,"unhandled input: (") || prefix(s,"ai_relationship '") ||
  prefix(s,"Found npc_") || prefix(s,"TRAIN(") || prefix(s,"Removing from action list: ("));
}
static int forward(int type,const char* s){
 sending=true;
 U start=GetTickCount();
 int result=engineOutput(type,s);
 elapsed+=GetTickCount()-start;
 ++calls;
 sending=false;
 return result;
}
static void flush(){
 if(!used)return;
 batch[used]=0;
 used=0;
 forward(kind,batch);
}
static int __cdecl output(int type,const char* s){
 // Only the simulation thread ever touches the queue. Do not retain the
 // caller's string. Nested and background output keeps its original path.
 if(GetCurrentThreadId()!=owner || sending)return engineOutput(type,s);
 if(draining && type==0 && s && !*s){flush();return 1;}
 U n=0;
 if(s && eligible(type,s))while(n<sizeof batch && s[n])++n;
 if(!n || n==sizeof batch || s[n-1]!='\n'){
  flush();
  return engineOutput(type,s);
 }
 ++lines;
 if(measuringOnly)return forward(type,s);
 if(type!=kind || used+n>=sizeof batch)flush();
 kind=type;
 for(U i=0;i<n;++i)batch[used++]=s[i];
 return 1; // SPEW_CONTINUE for message and warning only
}
static bool known(const char* dll,U stamp){
 U pe,actual;
 return dll && field(dll,0x3c,pe) && pe<=4096 && field(dll,pe+8,actual) && actual==stamp;
}
static void open(){
 char option[4]={};
 if(installed)return;
 U n=GetEnvironmentVariableA("RB_CONSOLE_BATCH",option,sizeof option);
 if(n==1 && option[0]=='0')return;
 measuringOnly=n==1 && option[0]=='2';
 const char* tier=GetModuleHandleA("tier0.dll");
 const char* engine=GetModuleHandleA("engine.dll");
 if(!known(tier,0x456c449f) || !known(engine,0x456c6273))return;
 get=(Get)GetProcAddress(tier,"GetSpewOutputFunc");
 set=(Set)GetProcAddress(tier,"SpewOutputFunc");
 msg=(Msg)GetProcAddress(tier,"Msg");
 if(!get || !set || !msg)return;
 Output original=get();
 if(original!=(Output)(engine+0x1835e0))return;
 engineOutput=original;
 owner=GetCurrentThreadId();
 used=lines=calls=elapsed=0;
 set(output);
 installed=true;
}
static void tick(U q){
 if(!installed || !lines || get()!=output)return;
 // Re-enter through Msg to flush under tier0's own lock before publishing
 // RB01. This empty message is consumed above, never written to console.log.
 if(used){
  draining=true;
  msg("%s","");
  draining=false;
 }
 if(lines>=20)msg("RB_CONSOLE_BATCH mode=%u q=%u lines=%u calls=%u output_ms=%u\n",
                  measuringOnly?2u:1u,q,lines,calls,elapsed);
 lines=calls=elapsed=0;
}
static void close(){
 if(!installed)return;
 if(get()==output){
  tick(frame.seq+1);
  set(engineOutput);
 }
 installed=false;
}
}
