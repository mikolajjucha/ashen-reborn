#pragma once

// The player's view between two Source samples (RB_CAMERA_SMOOTH=0: off).
// UE draws about 90 frames a second. Source has new view angles once per frame
// of its own (60 Hz) and a new position once per pair of player commands (30 ms).
// Both are carried on along their last measured speed, from the newest sample
// and never from an older one, so nothing is delayed. A wrong guess fades out in
// a frame or two. No engine types: Runs/kamera-ue/pomiar.cpp runs this file on
// recorded games; the constants below come from there.
#include <algorithm>
#include <cmath>
#include <cstdint>

namespace AshenCamera {

inline double Turn(double To,double From){return std::remainder(To-From,360.);}

// Three numbers sampled at irregular moments. Times are in seconds.
struct FChannel {
 bool Angles=false;
 double Limit=.03;      // longest step ahead
 double Shortest=.0125; // two measurements are never closer than this in game time
 double Jump=60.;       // a larger step is a cut, not a movement
 double Gain=1.;        // share of the measured speed that is used
 double Fresh=.5;       // the same for a speed that has just appeared or turned back
 double Blend=.3;       // weight of the speed before the last one
 double Fade=.01;       // time constant of a wrong guess

 bool Has=false;
 double At=0.,Span=0.,MissAt=0.;
 double Now[3]={},Old[3]={},Speed[3]={},Last[3]={},Miss[3]={};

 double Step(double To,double From) const{return Angles?Turn(To,From):To-From;}
 // Knot: a new measurement; otherwise the same one, corrected.
 // Length: game time since the last knot if Source counted it, else 0.
 // Moved: another source of the same movement; its speed still holds.
 // Returns how far the picture was from this sample, negative after a cut.
 double Take(double Time,const double* V,bool Knot,double Length=0.,bool Moved=false){
  if(!Has||Time-At>.1||Time<At){Cut(Time,V);return -1.;}
  double Seen[3],Next[3],Far=0.,Off=0.;
  Show(Time,Seen);
  for(int I=0;I<3;++I){const double D=Step(V[I],Now[I]);Far+=D*D;const double E=Step(Seen[I],V[I]);Off+=E*E;}
  if(Far>Jump*Jump){Cut(Time,V);return -1.;}
  if(Moved){At=Time;Span=0.;for(int I=0;I<3;++I)Old[I]=V[I];}
  else if(Knot){
   Span=std::max(Length>0.?Length:Time-At,Shortest);At=Time;
   for(int I=0;I<3;++I){Old[I]=Now[I];Last[I]=Speed[I];}
  }
  for(int I=0;I<3;++I){
   Now[I]=V[I];Miss[I]=0.;
   if(Span<=0.)continue;
   const double S=Step(V[I],Old[I])/Span;
   Speed[I]=S*Last[I]>0.?S+(Last[I]-S)*Blend:S*Fresh;
  }
  Show(Time,Next);
  for(int I=0;I<3;++I)Miss[I]=Step(Seen[I],Next[I]);
  MissAt=Time;
  return std::sqrt(Off);
 }
 void Cut(double Time,const double* V){
  Has=true;At=MissAt=Time;Span=0.;
  for(int I=0;I<3;++I){Now[I]=Old[I]=V[I];Speed[I]=Last[I]=Miss[I]=0.;}
 }
 void Show(double Time,double* Out) const{
  // Silence (pause, loading): settle on the last real sample.
  const double Ahead=std::clamp(Time-At,0.,Limit)*std::clamp((At+.12-Time)/.06,0.,1.);
  const double Left=std::exp(-std::max(0.,Time-MissAt)/Fade);
  for(int I=0;I<3;++I)Out[I]=Now[I]+Speed[I]*Gain*Ahead+Miss[I]*Left;
 }
};

// Position x y z, then pitch yaw roll, in Source units and degrees.
struct FView {
 FChannel Pos,Ang;
 uint32_t Command=0;
 double PosOff=-1.,AngOff=-1.; // see FChannel::Take, for the last sample
 FView(){
  Ang.Angles=true;Ang.Gain=.8;
  Pos.Limit=.035;Pos.Shortest=.015;Pos.Jump=96.;Pos.Fade=.02;
 }
 void Reset(){Pos.Has=Ang.Has=false;Command=0;}
 bool Ready() const{return Pos.Has&&Ang.Has;}
 // Number: last player command behind this position, 0 for a getpos view.
 void Take(double Time,uint32_t Number,const double* V){
  // Source may run two ticks in one frame: samples this close share a view.
  const bool Frame=Time-Ang.At>.006;
  if((Number!=0)!=(Command!=0))PosOff=Pos.Take(Time,V,true,0.,true);
  else if(Number){
   const int32_t Ran=int32_t(Number-Command);
   PosOff=Pos.Take(Time,V,Ran!=0,Ran>0&&Ran<8?Ran*.015:0.);
  }else PosOff=Pos.Take(Time,V,Frame);
  AngOff=Ang.Take(Time,V+3,Frame);
  Command=Number;
 }
 void Show(double Time,double* Out) const{Pos.Show(Time,Out);Ang.Show(Time,Out+3);}
};

enum class EViewSource { None, Walking, Controlled };

inline bool ViewCut(const double* From,const double* To){
 double Position=0.,Angle=0.;
 for(int I=0;I<3;++I){
  const double D=To[I]-From[I], A=Turn(To[I+3],From[I+3]);
  Position+=D*D;Angle+=A*A;
 }
 return Position>96.*96.||Angle>60.*60.;
}

// Presentation only. Controlled cameras move towards the latest measured pose,
// never beyond it. Walking keeps its predictor, except while catching up.
struct FPresentation {
 FView Walking;
 EViewSource Source=EViewSource::None;
 bool Direct=false;
 double LastRelay=0.,LastView=0.,BlendStart=0.,BlendEnd=0.,RecoverUntil=0.;
 double Raw[6]={},Origin[6]={};

 bool Ready() const{return Source!=EViewSource::None;}
 void Reset(){
  Source=EViewSource::None;Walking.Reset();BlendStart=BlendEnd=RecoverUntil=0.;
 }
 void Show(double Now,double* Out) const{
  if(Source==EViewSource::Walking&&BlendEnd==0.){
   Walking.Show(Now,Out);
   return;
  }
  const double Alpha=BlendEnd>BlendStart?std::clamp((Now-BlendStart)/(BlendEnd-BlendStart),0.,1.):1.;
  for(int I=0;I<6;++I){
   const double Delta=I<3?Raw[I]-Origin[I]:Turn(Raw[I],Origin[I]);
   Out[I]=Alpha>=1.?Raw[I]:Origin[I]+Alpha*Delta;
  }
 }
 // A fast turn can leave the anchor far behind. Keep the angular error and
 // positional error bounded even on the first frame after a new sample.
 void LimitLag(const double* Target,int Start,double Limit){
  double Delta[3],LengthSquared=0.;
  for(int I=0;I<3;++I){
   const int Axis=Start+I;
   Delta[I]=Start?Turn(Origin[Axis],Target[Axis]):Origin[Axis]-Target[Axis];
   LengthSquared+=Delta[I]*Delta[I];
  }
  if(LengthSquared<=Limit*Limit)return;
  const double Scale=Limit/std::sqrt(LengthSquared);
  for(int I=0;I<3;++I)Origin[Start+I]=Target[Start+I]+Delta[I]*Scale;
 }
 // Relay time detects a delivery gap. View time may repeat when Source is
 // using the console camera. Use the actual presentation time for catch-up.
 bool Take(EViewSource Mode,double Relay,double View,double Now,uint32_t Command,
           const double* V,bool Cut,bool Recover){
  const double Gap=Relay-LastRelay;
  const bool Discontinuity=Mode!=Source||Direct!=(Command!=0)||Gap<0.||
   Gap>.400||View<LastView||ViewCut(Raw,V)||Cut;
  if(Discontinuity){
   Reset();
   Source=Mode;Direct=Command!=0;LastRelay=Relay;LastView=View;
   std::copy_n(V,6,Raw);
   if(Mode==EViewSource::Walking)Walking.Take(View,Command,V);
   return true;
  }
  LastRelay=Relay;LastView=View;
  const bool AfterGap=Recover&&Gap>=.060;
  if(AfterGap)RecoverUntil=Now+.055;
  const bool CatchingUp=Now<RecoverUntil;
  if(Mode==EViewSource::Walking&&!CatchingUp){
   BlendStart=BlendEnd=RecoverUntil=0.;
   Walking.Take(View,Command,V);
  }else if(AfterGap||!std::equal(Raw,Raw+6,V)){
   Show(Now,Origin);
   if(Mode==EViewSource::Controlled){LimitLag(V,0,8.);LimitLag(V,3,4.);}
   BlendStart=Now;BlendEnd=CatchingUp?RecoverUntil:Now+.020;
  }
  if(Mode==EViewSource::Walking&&CatchingUp){
   // Seed at the measured view so handing back to prediction is continuous.
   Walking.Reset();Walking.Take(View,Command,V);
  }
  std::copy_n(V,6,Raw);
  return false;
 }
};

} // namespace AshenCamera
