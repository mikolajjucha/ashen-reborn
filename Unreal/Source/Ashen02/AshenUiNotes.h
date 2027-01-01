#pragma once

// What happens to the inventory and spell keys, for AshenInventory.h: one short
// log line per step ("Reborn UIKEY / UISTATE / UIVIEW") and a line of text for
// the player when a key can do nothing. RB_UI_LOG=0 stops the lines,
// RB_UI_LEGEND=0 the two lines over the character sheet, RB_UI_HINTS=0 the text on screen and the I alias of Tab.

#include "CoreMinimal.h"

namespace Ashen {

class FUiNotes {
public:
 // Keys watched, one bit each. Belt cell n (0..8) is Belt<<n.
 enum : uint32 {Tab=1,Objectives=2,Wheel=4,Previous=8,Next=16,Belt=32};
 // What UI01 last said.
 struct FNow {
  bool Live=false,Panel=false;
  uint32 Flags=0,Blocked=0,Filled=0;   // Filled: one bit per belt cell
  int32 Active=0,MainSpell=0,Items=0;
 };
 // Flag bits of UI01, as in FUiState.
 enum : uint32 {Inventory=1,Sheet=2,Book=4,Tutorial=8,Client=16,Stopped=32,Dead=128};

 bool Hints=true,Log=true,Legend=true;

 void Create(){
  Hints=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_UI_HINTS"))!=TEXT("0");
  Log=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_UI_LOG"))!=TEXT("0");
  Legend=FPlatformMisc::GetEnvironmentVariable(TEXT("RB_UI_LEGEND"))!=TEXT("0");
 }
 // The text for the player, empty when there is none.
 FString Text(double Now) const{return Now<Until?Message:FString();}
 // Last time a belt/weapon/spell key was pressed, used to wake the auto-fading belt.
 double LastBeltKeyAt() const{return BeltKeyAt;}

 // Every frame with the keys held now; a new press is what counts.
 void Keys(uint32 Held,const FNow& S,double Now){
  const uint32 Pressed=Held&~Before;Before=Held;
  if(!Pressed)return;
  if(Pressed&(Wheel|Previous|Next|(0x1ffu<<5)))BeltKeyAt=Now;
  for(int32 Bit=0;Bit<14;++Bit)if(Pressed&(1u<<Bit))Press(1u<<Bit,Bit,S,Now);
 }
 // Every frame: log changes of the game's answer and judge the last key.
 void Tick(const FNow& S,double Now){
  const uint32 Flags=S.Flags&0xffffu&~uint32(Stopped); // not every step of the wheel
  if((S.Live!=WasLive||Flags!=LastFlags||S.Blocked!=LastBlocked||S.Filled!=LastFilled||S.MainSpell!=LastSpell)&&
     Now-LoggedAt>.25&&Lines<400){
   WasLive=S.Live;LastFlags=Flags;LastBlocked=S.Blocked;LastFilled=S.Filled;LastSpell=S.MainSpell;LoggedAt=Now;++Lines;
   if(Log)UE_LOG(LogTemp,Display,TEXT("Reborn UISTATE live=%d flags=0x%x blocked=0x%x items=%d belt=0x%x spell=%d"),
    S.Live?1:0,Flags,S.Blocked,S.Items,S.Filled,S.MainSpell);
  }
  if(!Wait)return;
  if(Wait==Tab){
   if(S.Flags&Sheet){Answer(TEXT("Tab"),TEXT("sheet open"),Now);return;}
   if(Now-WaitAt<1.)return;
   Answer(TEXT("Tab"),TEXT("no sheet"),Now);
   Say(S.Blocked?TEXT("Teraz nie można otworzyć ekwipunku"):TEXT("Ekwipunek się nie otworzył"),Now);
  }else{
   if(S.Active!=WaitActive||S.MainSpell!=WaitSpell){Answer(TEXT("belt"),TEXT("changed"),Now);return;}
   if(Now-WaitAt<.8)return;
   Answer(TEXT("belt"),TEXT("no change"),Now);
   // The game may rightly keep what is already chosen; speak only when it says no.
   if(S.Blocked)Say(TEXT("Teraz nie można zmienić broni ani zaklęcia"),Now);
  }
 }
 // What the game did with a click in the sheet; controls.py logs the click itself.
 void Changed(int32 Points,int32 NewPoints,int32 Hand,int32 NewHand,uint32 Places,uint32 NewPlaces){
  if(!Log||(Points==NewPoints&&Hand==NewHand&&Places==NewPlaces)||Lines>=400)return;
  ++Lines;
  UE_LOG(LogTemp,Display,TEXT("Reborn UISHEET points %d->%d active %d->%d items %s"),Points,NewPoints,Hand,NewHand,
   Places==NewPlaces?TEXT("same"):TEXT("moved"));
 }
 // The first picture of a panel, or none after a second.
 void Picture(const TCHAR* What){
  if(Log)UE_LOG(LogTemp,Display,TEXT("Reborn UIVIEW %s"),What);
 }

private:
 FString Message;
 double Until=0.,WaitAt=0.,LoggedAt=0.,BeltKeyAt=-10.;
 uint32 Before=0,Wait=0,LastFlags=~0u,LastBlocked=0,LastFilled=0;
 int32 WaitActive=0,WaitSpell=0,LastSpell=0,Lines=0;
 bool WasLive=false;

 void Say(const TCHAR* What,double Now){
  if(!Hints)return;
  Message=What;Until=Now+3.;BeltKeyAt=Now;
  if(Log)UE_LOG(LogTemp,Display,TEXT("Reborn UIKEY message: %s"),What);
 }
 void Answer(const TCHAR* Key,const TCHAR* What,double Now){
  if(Log)UE_LOG(LogTemp,Display,TEXT("Reborn UIKEY %s answer: %s after %.0f ms"),Key,What,(Now-WaitAt)*1000.);
  Wait=0;
 }
 void Press(uint32 Key,int32 Bit,const FNow& S,double Now){
  static const TCHAR* const Names[14]={TEXT("Tab"),TEXT("O"),TEXT("wheel"),TEXT("["),TEXT("]"),
   TEXT("1"),TEXT("2"),TEXT("3"),TEXT("4"),TEXT("5"),TEXT("6"),TEXT("7"),TEXT("8"),TEXT("9")};
  if(Log)UE_LOG(LogTemp,Display,TEXT("Reborn UIKEY %s down live=%d flags=0x%x blocked=0x%x panel=%d"),
   Names[Bit],S.Live?1:0,S.Flags,S.Blocked,S.Panel?1:0);
  // Inside the sheet the same keys arrange the belt; the sheet shows that itself.
  if(S.Panel||Key==Objectives||(S.Flags&Dead))return;
  if(!S.Live){Say(TEXT("Gra Source nie przesyła stanu ekwipunku"),Now);return;}
  if(Key==Tab){
   if(!(S.Flags&Client)){Say(TEXT("Ekwipunek jest niedostępny w tej wersji gry"),Now);return;}
   Wait=Tab;WaitAt=Now;return;
  }
  if(!(S.Flags&Inventory)){Say(TEXT("Nie masz jeszcze ekwipunku"),Now);return;}
  if(!S.Filled){Say(TEXT("Pas jest pusty — nie masz jeszcze broni ani zaklęć"),Now);return;}
  if(Key>=Belt&&!(S.Filled&(1u<<(Bit-5)))){
   Say(*FString::Printf(TEXT("Miejsce %d na pasie jest puste"),Bit-4),Now);return;
  }
  Wait=Key;WaitAt=Now;WaitActive=S.Active;WaitSpell=S.MainSpell;
 }
};

} // namespace Ashen
