// GF01: sparse profile of the Source callback. Same wrapping millisecond
// clock as AN01. No CRT or allocations. Writes only on stalls and shutdown.
#pragma once

static struct FrameTiming {
 // For q-1 -> q: AN01 delta = previous scan+tail + probe + outside
 // + skipped callbacks + current pre. send/write are subsets of the stages.
 struct Tick { U pre,scan,tail,send,write,bytes,sim; };
 struct Row {
  U magic,q,ms,delta,outside,skipped,skippedMs,probe;
  Tick previous,current;
 };
 static_assert(sizeof(Row)==88);
 void* file;
 Row rows[8];
 Tick prev;
 U used,entry,scanned,lastExit,lastStamp,probe,skipped,skippedMs;
 U sendMs,writeMs,bytes,count,totalMs,maxMs,slow,lastDump,notSim;
 bool measuring,havePrev;
 void open(){
  char path[1024];
  U n=GetEnvironmentVariableA("RB_FRAME_PATH",path,sizeof path);
  if(!n || n>=sizeof path)return;
  file=CreateFileA(path,0x40000000,1,nullptr,1,0x80,nullptr);
  if(file==(void*)-1)file=nullptr;
  used=count=totalMs=maxMs=slow=skipped=skippedMs=probe=notSim=0;
  havePrev=measuring=false;
 }
 void dump(){
  if(!file || !used)return;
  U written;
  if(!WriteFile(file,rows,used*sizeof(Row),&written,nullptr) || written!=used*sizeof(Row)){
   CloseHandle(file);file=nullptr;
  }
  used=0;lastDump=GetTickCount();
 }
 void reset(){
  dump();havePrev=false;skipped=skippedMs=probe=0;
 }
 void close(){
  if(!file)return;
  // GF99 summary: samples, total and max callback time, sparse row count.
  Row& r=rows[used++];
  for(U i=0;i<sizeof r;i++)((volatile char*)&r)[i]=0;
  r.magic=0x39394647;r.q=count;r.ms=totalMs;r.delta=maxMs;r.outside=slow;
  // GF99 only: NS01 distinguishes zero from an older log with no counter.
  r.skipped=notSim;r.probe=0x3130534e;
  dump();
  if(file)CloseHandle(file);
  file=nullptr;
 }
 void begin(bool sim){
  if(!file)return;
  if(!sim)++notSim; // All callbacks, including those without an AN01 sample.
  entry=GetTickCount();measuring=true;sendMs=writeMs=bytes=0;
 }
 void skip(){
  if(!measuring)return;
  measuring=false;
  if(havePrev){++skipped;skippedMs+=GetTickCount()-entry;}
 }
 void scanDone(){if(measuring)scanned=GetTickCount();}
 void finish(U q,U ms,bool sim){
  if(!measuring)return;
  U end=GetTickCount();
  measuring=false;
  Tick cur={ms-entry,scanned-ms,end-scanned,sendMs,writeMs,bytes,U(sim)};
  U inside=end-entry, delta=havePrev?ms-lastStamp:0;
  ++count;totalMs+=inside;
  if(inside>maxMs)maxMs=inside;
  if(delta>50 || inside>50){
   Row& r=rows[used++];
   r.magic=0x31304647;r.q=q;r.ms=ms;r.delta=delta;
   r.outside=havePrev?entry-lastExit-skippedMs:0;
   r.skipped=skipped;r.skippedMs=skippedMs;r.probe=probe;
   if(havePrev)r.previous=prev;
   else r.previous={0,0,0,0,0,0,0};
   r.current=cur;
   // Checkpoint on a slow tick, even if the host later kills Wine.
   if(++slow==1 || used==8 || end-lastDump>=1000)dump();
  }
  prev=cur;havePrev=true;lastStamp=ms;skipped=skippedMs=0;
  lastExit=GetTickCount();probe=lastExit-end;
 }
 int write(void* f,const void* p,U n,U* done,void* ov){
  if(!measuring)return WriteFile(f,p,n,done,ov);
  U start=GetTickCount();
  int ok=WriteFile(f,p,n,done,ov);
  writeMs+=GetTickCount()-start;bytes+=n;
  return ok;
 }
 int send(U fd,const char* p,int n,int flags,void* dest,int len){
  if(!measuring)return sendto(fd,p,n,flags,dest,len);
  U start=GetTickCount();
  int rc=sendto(fd,p,n,flags,dest,len);
  sendMs+=GetTickCount()-start;
  return rc;
 }
} frameTiming;
