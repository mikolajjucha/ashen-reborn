#pragma once

// Slow motion of the finishing blows (RB_SLOWMO=0 switches this off).
// The game scales its clock (mm_host_timescale: server.dll 22147689, applied to
// host_frametime in engine.dll 200cde9e) and keeps drawing at full rate, but the
// plugin samples once per server tick. At a scale of 0.1 that is one sample in
// 150 ms, so the scene must be played back in game time, not on arrival.
#include <algorithm>
#include <cmath>
#include <cstdint>

namespace AshenSlow {

// Game time of the picture. One plugin sample (q) is one server tick.
struct FClock {
 static constexpr double Tick=.015;
 static constexpr double Lag=.045;    // three ticks: poses change every second one
 bool Has=false,Active=false;
 uint32_t Base=0,Last=0;
 double Wall=0.,Since=0.,LastAt=0.;   // running time without pauses
 double Latest=0.,Play=0.;            // game time from Base: received, shown
 double Rate=1.;                      // game seconds per second, now
 struct FSample {double At,Game;} Ring[32]={};
 int Count=0;

 void Reset(){*this=FClock{};}
 void Arrive(uint32_t Q){
  const int32_t Step=int32_t(Q-Last);
  if(!Has||Step<0||Step>66){ // a load or a long loss: nothing to play through
   const double Now=Wall;
   Reset();
   Has=true;Base=Last=Q;Wall=LastAt=Now;Ring[Count++]={Now,0.};
   return;
  }
  if(!Step)return;
  Last=Q;LastAt=Wall;Latest=double(Q-Base)*Tick;
  Ring[Count++%32]={Wall,Latest};
 }
 // Speed of the arriving game time over about 50 ms, less in a silence.
 double Arrival() const{
  double E=1.;
  if(Count>1){
   const FSample& New=Ring[(Count-1)%32];
   int Back=1;
   const int Most=std::min(Count,32);
   while(Back<Most-1&&New.At-Ring[(Count-1-Back)%32].At<.05)++Back;
   const FSample& Old=Ring[(Count-1-Back)%32];
   if(New.At-Old.At>.02)E=(New.Game-Old.Game)/(New.At-Old.At);
  }
  const double Silence=Wall-LastAt;
  if(Silence>.03)E=std::min(E,Tick/Silence);
  return std::clamp(E,0.,1.);
 }
 // Seconds: unpaused time since the last frame. Returns the game time step.
 double Advance(double Seconds,bool Want){
  if(!(Seconds>0.))return 0.;
  Wall+=Seconds;
  if(!Has||(!Want&&!Active)){Play=Latest;Rate=1.;return Seconds;}
  if(!Active){Active=true;Play=Latest;Since=Wall;Rate=1.;}
  const double Behind=Latest-Play;
  double Goal=1.25; // leaving: catch up unnoticed
  if(Want){
   // The delay grows over a quarter of a second, by playing slightly slower.
   const double Aim=Lag*std::clamp((Wall-Since)/.25,0.,1.);
   Goal=Arrival()*std::clamp(1.+(Behind-Aim)/Lag,0.,1.35+std::max(0.,Behind-.12)*20.)
       *std::clamp(Behind/(std::min(Aim,Tick)+.002),0.,1.);
  }
  Rate+=(Goal-Rate)*(1.-std::exp(-Seconds/(Goal<Rate?.01:.08)));
  const double Before=Play;
  Play=std::min(Play+Rate*Seconds,Latest);
  if(Latest-Play>.25)Play=Latest-.25;
  if(!Want&&Latest-Play<1.e-4){Active=false;Play=Latest;}
  return Play-Before;
 }
 // Newest sample that may be shown.
 uint32_t Due() const{return Active?Base+uint32_t(Play/Tick+1.e-6):Last;}
 double GameOf(uint32_t Q) const{return double(int32_t(Q-Base))*Tick;}
};

} // namespace AshenSlow
