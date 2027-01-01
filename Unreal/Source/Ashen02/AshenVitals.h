#pragma once

// VS01, optional sibling of AN01. Plain C++ for the packet checks.
#include <cmath>
#include <cstdint>
#include <cstring>
#include <vector>

namespace AshenVitals {
enum : uint32_t { Health=1, DamageTimes=2, FireKnown=4, OnFire=8, ShieldKnown=16 };
struct FActor {
 int32_t Id,Serial;
 uint32_t Flags;
 float Hp,Damage,PlayerDamage;
 uint32_t Shield;
 float Pos[3];
};
static_assert(sizeof(FActor)==40);
struct FState {
 uint32_t Q=0,Ms=0;
 bool Valid=false;
 std::vector<FActor> Rows,Incoming,Drops;
 void Clear(){Valid=false;Rows.clear();Drops.clear();}
 void BeginFrame(){Drops.clear();}
 static bool Is(const uint8_t* Data,int Size){
  return Data&&Size>=16&&!std::memcmp(Data,"VS01",4);
 }
 bool Recent(uint32_t CurrentQ)const{return Valid&&CurrentQ-Q<=3;}
 const FActor* Player(uint32_t CurrentQ)const{
  return Recent(CurrentQ)&&!Rows.empty()&&Rows.front().Id==1&&(Rows.front().Flags&ShieldKnown)?&Rows.front():nullptr;
 }
 // Sender emits increasing edict IDs. Only compare adjacent snapshots from
 // the same life. Keep every observed drop when a render frame drains many q.
 bool Push(const uint8_t* Data,int Size,uint32_t AnimQ,uint32_t AnimMs){
  if(!Is(Data,Size))return false;
  uint32_t H[3];std::memcpy(H,Data+4,sizeof H);
  if(H[0]!=AnimQ||H[1]!=AnimMs||!H[2]||H[2]>512||Size!=16+int(H[2])*40||
     (Valid&&(int32_t(H[0]-Q)<=0||int32_t(H[1]-Ms)<0)))return false;
  Incoming.resize(H[2]);
  std::memcpy(Incoming.data(),Data+16,H[2]*sizeof(FActor));
  int32_t PrevId=0;
  for(const FActor& A:Incoming){
   if(A.Id<=PrevId||A.Id>=2048||!A.Flags||(A.Flags&~31u)||
      ((A.Flags&OnFire)&&!(A.Flags&FireKnown))||((A.Flags&ShieldKnown)&&A.Id!=1)||
      (A.Shield&&!(A.Flags&ShieldKnown)))return false;
   const float Values[]={A.Hp,A.Damage,A.PlayerDamage,A.Pos[0],A.Pos[1],A.Pos[2]};
   for(float V:Values)if(!std::isfinite(V)||std::fabs(V)>1.e6f)return false;
   PrevId=A.Id;
  }
  if(Recent(H[0])&&H[1]-Ms<=1000){
   auto It=Rows.begin();
   for(const FActor& A:Incoming){
    while(It!=Rows.end()&&It->Id<A.Id)++It;
    if(It!=Rows.end()&&It->Id==A.Id&&It->Serial==A.Serial&&(It->Flags&A.Flags&Health)&&
       It->Hp>0.f&&A.Hp<It->Hp&&Drops.size()<64)Drops.push_back(A);
   }
  }
  Q=H[0];Ms=H[1];Valid=true;Rows.swap(Incoming);
  return true;
 }
};
}
