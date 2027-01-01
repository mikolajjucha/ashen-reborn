// F11. One command in Source coordinates, feet at the bottom of an axial box.
// No UE, transport, damage, triggers, sounds or animation. See fizyka-2 §6.
#pragma once

#include <algorithm>
#include <cmath>

namespace AshenMotion {
constexpr double Skin=1./32., Rise=18., Walkable=.7, MaxSpeed=25000.;
constexpr unsigned JumpButton=2, DuckButton=4;

struct Vec {
 double x=0,y=0,z=0;
 Vec operator+(Vec b)const{return {x+b.x,y+b.y,z+b.z};}
 Vec operator-(Vec b)const{return {x-b.x,y-b.y,z-b.z};}
 Vec operator*(double k)const{return {x*k,y*k,z*k};}
 double dot(Vec b)const{return x*b.x+y*b.y+z*b.z;}
 Vec cross(Vec b)const{return {y*b.z-z*b.y,z*b.x-x*b.z,x*b.y-y*b.x};}
 double length()const{return std::sqrt(dot(*this));}
 double xy2()const{return x*x+y*y;}
 bool finite()const{return std::isfinite(x)&&std::isfinite(y)&&std::isfinite(z);}
};
inline Vec up(double z){return {0,0,z};}

struct Hull {
 bool duck=false;
 int quadrant=0; // 0 = full, 1..4 = quarters used for the ground probe
 bool worldOnly=false; // diagnostic fallback, never eligible for a movement reply
 Vec half()const{return {quadrant?8.:16.,quadrant?8.:16.,duck?25.:36.};}
 Vec centre()const{return {quadrant?((quadrant-1)&1?8.:-8.):0.,
                           quadrant?((quadrant-1)&2?8.:-8.):0.,half().z};}
};
struct Hit {
 double fraction=1;
 Vec normal{};
 double depth=0; // initial overlap, positive along normal
 bool entity=false;
 bool floor()const{return !depth&&fraction<1&&normal.z>=Walkable;}
};
struct State {
 Vec pos{},velocity{};
 bool ground=false,duck=false;
 double jumpLeft=0; // active hold after the initial impulse, never rearmed in air
 double nextAccel=10.; // ground acceleration for the next command (1/s)
};
struct Input {
 double dt=.015,yaw=0,forward=0,side=0,vertical=0,limit=320,friction=1;
 double gravity=600,accel=10,jumpFactor=1,jumpMod=.7;
 Vec base{};
 unsigned buttons=0,oldButtons=0;
 bool verifySupport=false,standAtFeet=false,jumpLocked=false;
};
struct Result {
 double step=0;
 bool wall=false,landed=false,jumped=false,blocked=false,entity=false,recovered=false;
};

inline Vec limitVelocity(Vec v){
 auto clamp=[](double x){return std::isfinite(x)?std::clamp(x,-MaxSpeed,MaxSpeed):0.;};
 return {clamp(v.x),clamp(v.y),clamp(v.z)};
}
inline Vec clip(Vec v,Vec normal){
 v=v-normal*v.dot(normal); // sv_bounce = 0
 if(std::abs(v.x)<.1)v.x=0;
 if(std::abs(v.y)<.1)v.y=0;
 if(std::abs(v.z)<.1)v.z=0;
 return v;
}
inline void accelerate(State& s,const Input& c){
 const double angle=c.yaw*(3.14159265358979323846/180.),sn=std::sin(angle),cs=std::cos(angle);
 const Vec raw{c.forward*cs+c.side*sn,c.forward*sn-c.side*cs,0};
 const double planar=raw.length(),len=std::sqrt(raw.xy2()+c.vertical*c.vertical);
 if(planar<1.e-8||c.limit<=0)return;
 const Vec dir=raw*(1./planar);
 const double wish=planar*std::min(1.,c.limit/len);
 const double need=(s.ground?wish:std::min(wish,30.))-s.velocity.dot(dir);
 if(need>0)s.velocity=s.velocity+dir*std::min(need,(s.ground?c.accel:10.)*c.friction*wish*c.dt);
}
inline void friction(State& s,const Input& c){
 const double speed=std::sqrt(s.velocity.xy2());
 if(speed>=.1)s.velocity=s.velocity*std::max(0.,1.-std::max(speed,50.)*4.*c.friction*c.dt/speed);
}

// Sweep(fromFeet,toFeet,Hull) returns the first contact, including DIST_EPSILON.
template<class Sweep>
class Solver {
 Sweep& sweep;
 State& s;
 Result r;
 Hit trace(Vec a,Vec b,Hull box){
  const Hit h=sweep(a,b,box);
  r.entity|=h.entity;
  return h;
 }
 Hit ground(Vec a,Vec b){
  Hit h=trace(a,b,{s.duck});
  if(!h.depth&&h.fraction<1&&h.normal.z<Walkable){
   for(int q=1;q<=4;++q){
    const Hit part=trace(a,b,{s.duck,q});
    if(part.floor())return part;
   }
  }
  return h;
 }
 bool slide(double dt){
  const Vec start=s.velocity;
  Vec planes[5],incoming=start;
  int count=0;
  bool hit=false;
  for(int bump=0;bump<4&&s.velocity.dot(s.velocity)>1.e-10;++bump){
   const Vec delta=s.velocity*dt;
   const Hit h=trace(s.pos,s.pos+delta,{s.duck});
   if(h.depth){r.blocked=true;s.velocity={};return true;}
   if(h.fraction>0){s.pos=s.pos+delta*h.fraction;count=0;incoming=s.velocity;}
   if(h.fraction>=1)break;
   hit=true;
   r.wall|=h.normal.z<Walkable;
   dt*=1.-h.fraction;
   if(count>=5){s.velocity={};break;}
   planes[count++]=h.normal;
   bool moved=false;
   for(int i=0;i<count;++i){
    const Vec v=clip(incoming,planes[i]);
    int j=0;
    for(;j<count;++j)if(i!=j&&v.dot(planes[j])< -1.e-7)break;
    if(j==count){s.velocity=v;moved=true;break;}
   }
   if(!moved){
    if(count!=2){s.velocity={};break;}
    const Vec edge=planes[0].cross(planes[1]);
    const double d=edge.dot(edge);
    s.velocity=d>1.e-10?edge*(edge.dot(incoming)/d):Vec{};
   }
   if(s.velocity.dot(start)<=0){s.velocity={};break;}
  }
  return hit;
 }
 void walk(double dt){
  const State start=s;
  if(!slide(dt)||r.blocked)return;
  // Compare progress along the direct slide and the raised route.
  const State direct=s;
  const Result saved=r;
  const Hit ceiling=trace(start.pos,start.pos+up(Rise+Skin),{s.duck});
  if(ceiling.depth||ceiling.fraction<=0)return;
  s=start;
  const double raised=(Rise+Skin)*ceiling.fraction;
  s.pos.z+=raised;
  slide(dt);
  const Hit down=trace(s.pos,s.pos-up(raised+Skin),{s.duck});
  s.pos.z-=(raised+Skin)*down.fraction;
  if(!down.floor()||r.blocked||s.pos.z-start.pos.z>Rise+Skin||
     (s.pos-start.pos).xy2()+1.e-8<(direct.pos-start.pos).xy2()){
   s=direct;r=saved;return;
  }
  s.velocity.z=direct.velocity.z;
  r.step=std::max(0.,s.pos.z-start.pos.z);
 }
 void classify(bool walking){
  s.ground=false;
  if(s.velocity.z>140.)return;
  // Follow descending stairs only while supported. Falling uses the short probe.
  const Vec top=s.pos+up(2.);
  const double drop=walking?Rise:2.;
  const Hit h=ground(top,s.pos-up(drop));
  if(!h.floor())return;
  const double z=top.z-(2.+drop)*h.fraction;
  if(z>s.pos.z+Skin&&trace(s.pos,{s.pos.x,s.pos.y,z},{s.duck}).fraction<1)return;
  s.pos.z=z;
  s.ground=true;
 }
 void jump(const Input& c,double half){
  if(!(c.buttons&JumpButton)){s.jumpLeft=0;return;}
  if(!(c.oldButtons&JumpButton)){
   if(c.jumpLocked)return;
   if(!s.ground&&(s.velocity.z>0||!ground(s.pos,s.pos-up(17.)).floor()))return;
   s.velocity.z=(s.duck?0.:s.velocity.z)+160.*c.jumpFactor-half;
   s.ground=false;s.jumpLeft=.3;r.jumped=true;
  }else if(!s.ground&&s.jumpLeft>1.e-8){
   const double active=std::min(s.jumpLeft,c.dt);
   // Gravity also runs inside the active jump branch. Recorded q11373..83:
   // mean vz over successive pairs 149.29,142.45,135.61 ... (15 ms commands).
   s.velocity.z+=160.*6.*active*c.jumpMod-half;
   s.jumpLeft-=active;
  }
 }
public:
 Solver(Sweep& fn,State& state):sweep(fn),s(state){}
 Result run(const Input& c){
  if(!s.pos.finite()||!(c.dt>0&&c.dt<=.1)){r.blocked=true;return r;}
  s.velocity=limitVelocity(s.velocity);
  // The recorded ground handle may still refer to the floor before a
  // teleport or a platform correction. Only a supported start follows stairs.
  if(c.verifySupport&&s.ground&&ground(s.pos+up(2),s.pos-up(2)).fraction==1)s.ground=false;
  const bool crouch=(c.buttons&DuckButton)!=0;
  if(s.duck!=crouch){
   // An unduck already pending before leaving a ledge keeps the feet in
   // place. For a fresh air duck/unduck preserve the top of the hull.
   Vec feet=s.pos;
   if(!s.ground&&(crouch||!c.standAtFeet))feet.z+=crouch?22.:-22.;
   if(!trace(feet,feet,{crouch}).depth){s.duck=crouch;s.pos=feet;}
  }
  Hit overlap=trace(s.pos,s.pos,{s.duck});
  for(int i=0;overlap.depth&&i<3&&overlap.depth<=1.;++i){
   s.pos=s.pos+overlap.normal*(overlap.depth+Skin);
   r.recovered=true;
   overlap=trace(s.pos,s.pos,{s.duck});
  }
  if(overlap.depth){r.blocked=true;return r;}

  const double half=.5*c.gravity*c.dt;
  s.velocity.z+=c.base.z*c.dt-half;
  jump(c,half);
  const bool walking=s.ground;
  if(walking){s.velocity.z=0;friction(s,c);}
  accelerate(s,c);
  const Vec base{c.base.x,c.base.y,0};
  s.velocity=limitVelocity(s.velocity)+base;
  if(walking)walk(c.dt);else slide(c.dt);
  s.velocity=s.velocity-base;
  classify(walking);
  s.velocity.z-=half;
  if(s.ground){s.velocity.z=0;s.jumpLeft=0;r.landed=!walking;}
  s.velocity=limitVelocity(s.velocity);
  return r;
 }
};
template<class Sweep>
Result step(State& s,const Input& cmd,Sweep&& sweep){
 return Solver<Sweep>(sweep,s).run(cmd);
}
} // namespace AshenMotion
