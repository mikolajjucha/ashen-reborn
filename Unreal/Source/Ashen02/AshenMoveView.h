// Display only. Mouse counts have already gone to Source via IN01. Keep only
// the part not yet seen in the real view, including partial m_filter responses.
#pragma once
#include "AshenMoveStep.h"

namespace AshenMotion {
class View {
 struct Axis {
  double pending=0,sent=0,raw=0,last=0;
  bool ready=false;
  double show(double angle,double t){
   const double change=ready?std::remainder(angle-raw,360.):0.;
   ready=true;raw=angle;
   if(std::abs(change)>20||t-last>=.1)pending=0;
   else if(pending*change>0)pending-=std::copysign(std::min(std::abs(pending),std::abs(change)),pending);
   if(sent){pending=std::clamp(pending+sent,-12.,12.);last=t;sent=0;}
   return pending*std::clamp((last+.1-t)/.05,0.,1.);
  }
 };
 Axis pitch,yaw;
 Vec path[AshenMove::MaxInputs+1]{},head{},feet{},eye{};
 unsigned count=0;
 double at=0,interval=0,height=0,frame=0,transition=0;
 bool crouch=false,live=false;
 double offset[5]{};
 Vec platform{};
 double rideAt=0,rideSpan=0;
 Vec point(double now)const{
  const double k=std::clamp((now-at)/interval,0.,double(count));
  const unsigned i=std::min(unsigned(k),count-1);
  return path[i]+(path[i+1]-path[i])*(k-i);
 }
public:
 void mouse(int dx,int dy){
  if(!live||dx< -4096||dx>4096||dy< -4096||dy>4096)return;
  // config-before.cfg: sensitivity 3.01, m_pitch and m_yaw 0.022.
  yaw.sent-=dx*.06622;pitch.sent+=dy*.06622;
 }
 // The Source camera already contains the full support displacement.
 // Start one interval behind it and blend to zero; never add it twice.
 void ride(Vec delta,double now,double span){
  if(!delta.finite()||delta.length()>16.||!(span>0&&span<=.1))return;
  platform=delta;rideAt=now;rideSpan=span;
 }
 void take(const Packet& p,const Estimate& e,double now){
  rideSpan=0;
  const Vec start=live?point(now):e.path[0];
  if(!live){
   transition=now;frame=now;head={};
   height=std::clamp(double(p.before.eye.z),35.,61.065);
  }
  live=true;at=now;interval=double(p.dt)*p.lagged;count=p.inputs;
  feet=unpack(p.after.pos);eye=unpack(p.after.eye);crouch=e.end.duck;
  path[0]=start;
  for(unsigned i=1;i<=count;++i)path[i]=e.path[i];
 }
 void release(double now){
  rideSpan=0;
  if(!live)return;
  pitch={};yaw={};live=false;transition=now;
 }
 // Source already chose the view and hand transform. Modify only a walking
 // camera, never a scene cut, a load, a paused camera or an unknown action.
 void show(double now,bool aligned,const double* raw,double* v){
  if(!live){
   if(aligned&&rideSpan>0&&now>=rideAt&&now-rideAt<rideSpan){
    const double k=1.-(now-rideAt)/rideSpan;
    v[0]-=platform.x*k;v[1]-=platform.y*k;v[2]-=platform.z*k;
   }
   if(!transition||now-transition>=.06){transition=0;return;}
   const double left=1.-std::clamp((now-transition)/.06,0.,1.);
   for(int i=0;i<5;++i)v[i]+=offset[i]*left;
   return;
  }
  const Vec source{raw[0],raw[1],raw[2]};
  // Preserve the measured client CameraAdd, not a second copy of eye height.
  const Vec add=source-feet-eye;
  if(aligned&&add.length()<=18.)head=add;
  const double delta=std::clamp(now-frame,0.,.1)*2.75*(61.065-35.);
  frame=now;
  height+=std::clamp((crouch?35.:61.065)-height,-delta,delta);
  const Vec pos=point(now)+head+up(height);
  if((source-pos).length()>40.){*this={};return;}
  const double w=std::clamp((now-transition)/.06,0.,1.);
  const double local[]={
   v[0]+(pos.x-v[0])*w,v[1]+(pos.y-v[1])*w,v[2]+(pos.z-v[2])*w,
   std::clamp(std::remainder(raw[3],360.)+pitch.show(raw[3],now),-89.,89.),
   raw[4]+yaw.show(raw[4],now)
  };
  for(int i=0;i<5;++i){
   offset[i]=i<3?local[i]-v[i]:std::remainder(local[i]-v[i],360.);
   v[i]=local[i];
  }
 }
};
} // namespace AshenMotion
