#pragma once

// Bow and arrows. What the hands hold follows from the animation, at the cycles
// of the animation events in first_animations_bow.mdl and npc_necroguard.mdl
// (Docs/Oryginal/kod-3-walka.md); arrows that left the bow come as AF01
// (Docs/ANIMACJA.md). Plain Source units and axes, no engine objects here.
#include "CoreMinimal.h"

namespace AshenArrows {

inline constexpr const char* BowPath="models/items/weapons/bow_classic/bow_classic.mdl";
inline constexpr const char* ArrowPath="models/items/weapons/arrows/arrow_classic.mdl";
inline constexpr const char* BoltPath="models/items/weapons/arrows/arrow_bal_exp.mdl"; // ballista

// RB_BOW=0: the bow as before (right hand, rigid). RB_ARROWS=0: no arrows; the
// Bridge reads the same variable and sends none. RB_BOLT=0 (read by the Bridge
// only): no ballista bolts.
inline bool BowOn(){
 static const bool Value=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_BOW"))!=TEXT("0");
 return Value;
}
inline bool ArrowsOn(){
 static const bool Value=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_ARROWS"))!=TEXT("0");
 return Value;
}

// m_eArrowState of an arrow not yet shot: as the hand holds it, or on the
// string and pointing at Arrows_Aim.
enum class EHeld:uint8 {None,Hand,Nocked};
enum class EDraw:uint8 {None,Normal,Fast,Fatality};
struct FAction {
 bool Known=false;     // false: not a bow layer
 EHeld Held=EHeld::None;
 EDraw Draw=EDraw::None;
 float Bent=0.f;       // phase of the bend_in clip, 1 = held
};
inline FAction PlayerAction(const FString& Label,float T){
 FAction A;
 auto Is=[&Label](const TCHAR* S){return Label.Equals(S,ESearchCase::IgnoreCase);};
 auto Bend=[&A](EDraw Kind,float Phase){
  if(Phase>=0.f){A.Draw=Kind;A.Bent=FMath::Min(Phase,1.f);}
 };
 if(!Label.StartsWith(TEXT("layer_bow"))&&!Label.StartsWith(TEXT("layer_state_bow")))return A;
 A.Known=true;
 if(Is(TEXT("layer_bowattack_in"))){           // 2112 .25, 2113 and 2115 .5
  A.Held=T<.25f?EHeld::None:T<.5f?EHeld::Hand:EHeld::Nocked;
  Bend(EDraw::Normal,(T-.5f)/.5f);
 }else if(Is(TEXT("layer_bowattack_idle"))){
  A.Held=EHeld::Nocked;Bend(EDraw::Normal,1.f);
 }else if(Is(TEXT("layer_bowattack_shoot"))){  // 2114 and 2116 .143
  if(T<.143f){A.Held=EHeld::Nocked;Bend(EDraw::Normal,1.f);}
 }else if(Is(TEXT("layer_bowattack_fastreload"))){ // 2112 .3, 2115 .5, 2113 .567
  A.Held=T<.3f?EHeld::None:T<.567f?EHeld::Hand:EHeld::Nocked;
  Bend(EDraw::Fast,(T-.5f)/.5f);
 }else if(Is(TEXT("layer_bowattack_fatalitie_cancel"))){ // 2113 and 2115 .35
  A.Held=T<.35f?EHeld::Hand:EHeld::Nocked;
  Bend(EDraw::Fatality,(T-.35f)/.65f);
 }else if(Label.StartsWith(TEXT("layer_bowattack_fatalitie_"))){ // the stab: 22437a00(0)
  if(!Is(TEXT("layer_bowattack_fatalitie_out"))||T<.999f)A.Held=EHeld::Hand;
 }
 return A;
}
// The guard has no bend events: his bow stays straight in the original too.
inline EHeld GuardArrow(const FString& Label,float T){
 if(!Label.Equals(TEXT("layer_Bow_Attack"),ESearchCase::IgnoreCase)&&
    !Label.Equals(TEXT("bow_attack"),ESearchCase::IgnoreCase))return EHeld::None;
 return T<.137f||T>=.671f?EHeld::None:T<.411f?EHeld::Hand:EHeld::Nocked;
}

// Clip of bow_animations.mdl now, and how much of it to mix over the idle bow.
struct FBend {
 EDraw Last=EDraw::None;
 float LastBent=0.f,Since=0.f;
 struct FClip {const TCHAR* Name;float Phase,Weight;};
 FClip Tick(const FAction& A,float Dt){
  static constexpr const TCHAR* In[]={TEXT("idle"),TEXT("bow_bend_in"),TEXT("bow_bendfast_in"),TEXT("bow_bendfatality_in")};
  if(A.Draw!=EDraw::None){
   Last=A.Draw;LastBent=A.Bent;Since=0.f;
   return {In[int32(A.Draw)],A.Bent,1.f};
  }
  if(Last==EDraw::None)return {In[0],0.f,1.f};
  // 14 frames at 30 per second. A draw given up half way lets go from there.
  Since+=Dt;
  const float Phase=Since/(13.f/30.f);
  if(Phase>=1.f){Last=EDraw::None;return {In[0],0.f,1.f};}
  return {Last==EDraw::Fast?TEXT("bow_bendfast_out"):TEXT("bow_bend_out"),Phase,LastBent};
 }
};

// AF01: AN01's header, then the records of Bridge/bridge.cpp.
struct FItem {int32 Id,Serial;uint32 Kind,Flags;float Pos[3],Rot[3],Velocity[3];};
static_assert(sizeof(FItem)==52,"AF01 record");
constexpr int32 MaxItems=32;
constexpr uint32 Stuck=2u; // m_iArrowFlag
constexpr uint32 Bolt=0x10000000u; // added by the Bridge: the model is BoltPath

struct FFlight {
 bool Used=false,Listed=false,ResetMotion=false;
 FItem Item{};
 uint32 Ms=0;
 float At[3]={},Speed=0.f; // Source units, units per second
};
struct FTable {
 FFlight Flights[MaxItems];
 bool HasPacket=false;
 uint32 LastQ=0,LastMs=0,Rejected=0;
 double SeenAt=-1.;
 void Clear(){*this=FTable();}
 static bool Is(const uint8* Data,int32 Size){return Size>=16&&FMemory::Memcmp(Data,"AF01",4)==0;}
 static bool Valid(const FItem& I){
  for(const float* V:{I.Pos,I.Rot,I.Velocity})for(int32 K=0;K<3;++K)
   if(!FMath::IsFinite(V[K])||FMath::Abs(V[K])>1.e6f)return false;
  return I.Id>0&&I.Id<4096;
 }
 static float Distance(const float* A,const float* B){
  return FMath::Sqrt(FMath::Square(A[0]-B[0])+FMath::Square(A[1]-B[1])+FMath::Square(A[2]-B[2]));
 }
 void Push(const uint8* Data,int32 Size,double Clock){
  uint32 Q,Ms,Count;
  FMemory::Memcpy(&Q,Data+4,4);FMemory::Memcpy(&Ms,Data+8,4);FMemory::Memcpy(&Count,Data+12,4);
  if(Count>uint32(MaxItems)||Size!=16+int32(Count)*int32(sizeof(FItem))){++Rejected;return;}
  if(HasPacket&&(int32(Ms-LastMs)<0||(Ms==LastMs&&int32(Q-LastQ)<=0)))return;
  if(HasPacket&&int32(Q-LastQ)<0)Clear();
  HasPacket=true;LastQ=Q;LastMs=Ms;SeenAt=Clock;
  for(FFlight& F:Flights)F.Listed=false;
  // Reserve every continuing flight before a newcomer can reuse its slot.
  FItem Items[MaxItems];
  FFlight* Existing[MaxItems]={};
  uint32 N=0;
  for(uint32 I=0;I<Count;++I){
   FItem& Item=Items[N];FMemory::Memcpy(&Item,Data+16+I*sizeof(FItem),sizeof(FItem));
   if(!Valid(Item)){++Rejected;continue;}
   for(FFlight& F:Flights)if(F.Used&&F.Item.Id==Item.Id&&F.Item.Serial==Item.Serial){
    Existing[N]=&F;F.Listed=true;break;
   }
   ++N;
  }
  for(uint32 I=0;I<N;++I){
   const FItem& Item=Items[I];
   FFlight* Slot=Existing[I];
   const bool Known=Slot!=nullptr;
   if(!Slot)for(FFlight& F:Flights)if(!F.Used){Slot=&F;break;}
   if(!Slot)for(FFlight& F:Flights)if(!F.Listed){Slot=&F;break;}
   if(!Slot)continue;
   const float Step=Known?Distance(Item.Pos,Slot->Item.Pos):0.f;
   const float Seconds=Known?float(Ms-Slot->Ms)*.001f:0.f;
   if(!(Item.Flags&Stuck)){
    const float Zero[3]={};
    const float Moved=Seconds>.004f&&Seconds<.5f?Step/Seconds:0.f;
    Slot->Speed=FMath::Clamp(FMath::Max(Distance(Item.Velocity,Zero),Moved),0.f,8000.f);
   }
   if(!Known||Step>800.f){
    Slot->ResetMotion=true;
    if(Item.Flags&Stuck)Slot->Speed=0.f;
    for(int32 K=0;K<3;++K)Slot->At[K]=Item.Pos[K];
   }
   Slot->Used=Slot->Listed=true;Slot->Item=Item;Slot->Ms=Ms;
  }
 }
 // The server moves an arrow about 35 units per tick and its samples reach us
 // unevenly. Fly towards the newest one at the arrow's own speed and never past
 // it: the small lag that remains hides the jitter, and no arrow is ever drawn
 // behind the wall that stops it. A removed arrow still flies its last step.
 void Tick(float Dt){
  if(Dt<=0.f)return;
  for(FFlight& F:Flights){
   if(!F.Used)continue;
   const float Left=Distance(F.Item.Pos,F.At);
   const float Lag=F.Speed>1.f?Left/F.Speed:0.f;
   const float Step=F.Speed*Dt*(1.f+FMath::Max(0.f,Lag-.04f)*12.f);
   if(F.Speed<=1.f||Step>=Left){
    for(int32 K=0;K<3;++K)F.At[K]=F.Item.Pos[K];
    if(F.Item.Flags&Stuck)F.Speed=0.f; // from now on it only follows what it hit
    if(!F.Listed)F.Used=false;
   }else for(int32 K=0;K<3;++K)F.At[K]+=(F.Item.Pos[K]-F.At[K])*Step/Left;
  }
 }
};

} // namespace AshenArrows
