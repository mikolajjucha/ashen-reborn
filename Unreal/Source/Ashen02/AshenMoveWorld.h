// F11 query side of F10. AWC1 -> immutable BVH, built on a worker. Same sweeps
// in the CPU replay and in UE; no cooking or registration of UObjects per map.
// See Tools/world_collision_check.py for the box/convex separating axes.
#pragma once
#include "AshenMoveCore.h"
#include "../../../Bridge/move_objects.h"
#include <cstdint>
#include <cstring>
#include <string_view>
#include <vector>

namespace AshenMotion {
class Geometry {
protected:
 struct Bounds {
  Vec lo{1.e30,1.e30,1.e30},hi{-1.e30,-1.e30,-1.e30};
  void add(Vec p){
   lo={std::min(lo.x,p.x),std::min(lo.y,p.y),std::min(lo.z,p.z)};
   hi={std::max(hi.x,p.x),std::max(hi.y,p.y),std::max(hi.z,p.z)};
  }
  bool touches(const Bounds& b)const{
   return lo.x<=b.hi.x&&lo.y<=b.hi.y&&lo.z<=b.hi.z&&hi.x>=b.lo.x&&hi.y>=b.lo.y&&hi.z>=b.lo.z;
  }
 };
 struct Axis {Vec n;double lo,hi;};
 struct Solid {Bounds box;unsigned first,end;bool entity;};
 struct Node {Bounds box;unsigned first,end,next;};
 std::vector<Solid> solids;
 std::vector<Axis> axes;
 std::vector<Node> tree;

 void split(unsigned first,unsigned end){
  const unsigned root=unsigned(tree.size());
  Bounds box;
  for(unsigned i=first;i<end;++i){box.add(solids[i].box.lo);box.add(solids[i].box.hi);}
  tree.push_back({box,first,end,0});
  if(end-first>6){
   const Vec extent=box.hi-box.lo;
   const Vec axis=extent.z>std::max(extent.x,extent.y)?up(1):extent.x>extent.y?Vec{1,0,0}:Vec{0,1,0};
   const unsigned mid=(first+end)/2;
   std::nth_element(solids.begin()+first,solids.begin()+mid,solids.begin()+end,[axis](const Solid& a,const Solid& b){
    return axis.dot(a.box.lo+a.box.hi)<axis.dot(b.box.lo+b.box.hi);
   });
   tree[root].end=first;
   split(first,mid);split(mid,end);
  }
  tree[root].next=unsigned(tree.size());
 }
 void addSolid(const Vec* v,unsigned size,const std::vector<Vec>& directions,bool entity){
  Solid s{{},unsigned(axes.size()),0,entity};
  for(unsigned j=0;j<size;++j)s.box.add(v[j]);
  for(Vec axis:directions){
   const double len=axis.length();
   if(len<1.e-7)continue;
   axis=axis*(1./len);
   bool seen=false;
   for(unsigned j=s.first;j<axes.size();++j)if(std::abs(axes[j].n.dot(axis))>1.-1.e-12){seen=true;break;}
   if(seen)continue;
   Axis a{axis,1.e30,-1.e30};
   for(unsigned j=0;j<size;++j){
    const double d=axis.dot(v[j]);
    a.lo=std::min(a.lo,d);a.hi=std::max(a.hi,d);
   }
   axes.push_back(a);
  }
  s.end=unsigned(axes.size());solids.push_back(s);
 }
 static void edge(std::vector<Vec>& dirs,Vec d){
  dirs.push_back({0,d.z,-d.y});dirs.push_back({-d.z,0,d.x});dirs.push_back({d.y,-d.x,0});
 }
 void test(const Solid& s,Vec from,Vec delta,Vec half,Hit& best)const{
  double enter=-1.e30,leave=1.,depth=1.e30,stop=0;
  Vec normal{},escape{};
  for(unsigned k=s.first;k<s.end;++k){
   const Axis& axis=axes[k];
   const Vec n=axis.n;
   const double r=std::abs(n.x)*half.x+std::abs(n.y)*half.y+std::abs(n.z)*half.z;
   const double p=from.dot(n),v=delta.dot(n),lo=axis.lo-r-p,hi=p-axis.hi-r;
   if(lo>=-1.e-6&&v<=1.e-10)return;
   if(hi>=-1.e-6&&v>=-1.e-10)return;
   if(-lo<depth){depth=-lo;escape=n*(-1);}
   if(-hi<depth){depth=-hi;escape=n;}
   if(std::abs(v)<1.e-10)continue;
   const double speed=std::abs(v),dist=v>0?lo:hi;
   if(dist>speed)return;
   const double t=dist/speed;
   if(t>enter){enter=t;stop=(dist-Skin)/speed;normal=v>0?n*(-1):n;}
   leave=std::min(leave,-(v>0?hi:lo)/speed);
   if(enter>leave+1.e-10)return;
  }
  if(depth>1.e-6){
   if(depth>best.depth)best={0,escape,depth,s.entity};
   else best.entity|=s.entity;
  }else if(!best.depth&&leave>=0&&stop<best.fraction){
   best={std::max(0.,stop),normal,0,s.entity};
  }else if(!best.depth&&leave>=0&&stop==best.fraction&&stop<1.)best.entity|=s.entity;
 }
 struct Reader {
  const std::uint8_t* p;
  std::size_t left;
  bool ok=true;
  template<class T>T get(){
   T v{};
   if(sizeof v>left){ok=false;return v;}
   std::memcpy(&v,p,sizeof v);p+=sizeof v;left-=sizeof v;return v;
  }
  unsigned u16(){return get<std::uint16_t>();}
  unsigned count(unsigned max=200000){
   unsigned n=get<std::uint32_t>();if(n>max){ok=false;return 0;}return n;
  }
  Vec vec(){
   Vec v{get<float>(),get<float>(),get<float>()};
   if(!v.finite()||v.dot(v)>1.e12)ok=false;
   return v;
  }
  std::string_view str(){
   unsigned n=u16();
   if(n>left){ok=false;return {};}
   std::string_view s(reinterpret_cast<const char*>(p),n);p+=n;left-=n;return s;
  }
 };
 struct Basis {
  Vec x{1,0,0},y{0,1,0},z{0,0,1},origin{};
  void place(Vec at,Vec angles){
   origin=at;
   const Vec a=angles*(3.14159265358979323846/180.);
   const double sp=std::sin(a.x),cp=std::cos(a.x),sy=std::sin(a.y),cy=std::cos(a.y),sr=std::sin(a.z),cr=std::cos(a.z);
   x={cp*cy,cp*sy,-sp};y={sp*sr*cy-cr*sy,sp*sr*sy+cr*cy,sr*cp};z={sp*cr*cy+sr*sy,sp*cr*sy-sr*cy,cr*cp};
  }
  Vec rotate(Vec p)const{return x*p.x+y*p.y+z*p.z;}
  Vec local(Vec p)const{p=p-origin;return {p.dot(x),p.dot(y),p.dot(z)};}
 };
 bool brushes(Reader& in,unsigned n,const Basis& transform,bool solid,bool entity){
  std::vector<Vec> v,dirs;
  for(unsigned i=0;i<n;++i){
   in.get<std::uint8_t>();in.get<std::uint32_t>();
   const unsigned nv=in.u16();
   if(!in.ok||nv<4||nv>4096)return false;
   v.resize(nv);
   for(auto& p:v)p=transform.origin+transform.rotate(in.vec());
   dirs={{1,0,0},{0,1,0},{0,0,1}};
   const unsigned nf=in.u16();
   if(!in.ok||nf<4||nf>4096)return false;
   for(unsigned j=0;j<nf;++j){
    dirs.push_back(transform.rotate(in.vec()));in.get<float>();in.u16();
    const unsigned size=in.get<std::uint8_t>();
    unsigned start=0,last=0;
    for(unsigned k=0;k<size;++k){
     const unsigned next=in.u16();
     if(!in.ok||next>=nv)return false;
     if(!k)start=next;else edge(dirs,v[next]-v[last]);
     last=next;
    }
    if(size)edge(dirs,v[start]-v[last]);
   }
   if(solid)addSolid(v.data(),nv,dirs,entity);
  }
  return in.ok;
 }
public:
 // The immutable index also accepts simple convex fixtures for CPU experiments.
 void box(Vec a,Vec b,bool entity=false){
  const Vec corners[]={a,b};
  addSolid(corners,2,{{1,0,0},{0,1,0},{0,0,1}},entity);
 }
 void triangle(Vec a,Vec b,Vec c){
  const Vec v[]={a,b,c};
  std::vector<Vec> dirs{{1,0,0},{0,1,0},{0,0,1},(b-a).cross(c-a)};
  edge(dirs,b-a);edge(dirs,c-b);edge(dirs,a-c);
  addSolid(v,3,dirs,false);
 }
 void build(){tree.clear();if(!solids.empty())split(0,unsigned(solids.size()));}
 void sweep(Vec a,Vec b,Hull hull,Hit& best)const{
  const Vec half=hull.half(),centre=hull.centre(),from=a+centre;
  Bounds query;query.add(from);query.add(b+centre);
  query.lo=query.lo-half;query.hi=query.hi+half;
  for(unsigned i=0;i<tree.size();){
   const Node& n=tree[i];
   if(!query.touches(n.box)){i=n.next;continue;}
   for(unsigned j=n.first;j<n.end;++j){
    const Solid& s=solids[j];
    if(!(hull.worldOnly&&s.entity)&&query.touches(s.box))test(s,from,b-a,half,best);
   }
   ++i;
  }
 }
};
#include "AshenMoveObjects.inl"
class World : public MovingWorld {
public:
 bool read(const std::uint8_t* bytes,std::size_t length){
  *this=World{};
  Reader in{bytes,length};
  if(in.get<std::uint32_t>()!=0x31435741||in.get<std::uint32_t>()!=1)return false;
  for(unsigned k=in.u16();k&&in.ok;--k)in.str();
  if(!brushes(in,in.count(),{},true,false)||!brushes(in,in.count(),{},false,false))return false;
  std::vector<Vec> v;
  for(unsigned k=in.count();k&&in.ok;--k){
   in.u16();v.resize(in.count(65536));
   for(auto& p:v)p=in.vec();
   for(unsigned j=in.count(262144);j&&in.ok;--j){
    const unsigned a=in.u16(),b=in.u16(),c=in.u16();
    if(a>=v.size()||b>=v.size()||c>=v.size())return false;
    triangle(v[a],v[b],v[c]);
   }
  }
  // Ladders, water and moving supports are driven by Source.
  for(unsigned k=in.count();k&&in.ok;--k){in.vec();in.vec();in.get<std::uint32_t>();}
  for(unsigned k=in.count();k&&in.ok;--k)in.vec();
  for(unsigned k=in.count();k&&in.ok;--k){
   const auto number=in.get<std::uint32_t>(),hammer=in.get<std::uint32_t>();
   const auto cls=in.str();in.str();const auto model=in.str();
   const Vec origin=in.vec(),angles=in.vec();
   const unsigned flags=in.u16(),n=in.u16();
   if(cls=="func_water_analog"||!n){
    if(!brushes(in,n,{},false,false))return false;
    continue;
   }
   auto& actor=actors.emplace_back();
   actor.number=number;actor.hammer=hammer;
   actor.model=hash(model);actor.kind=hash(cls);
   actor.brush=!model.empty()&&model.front()=='*';
   actor.spawn=origin;actor.initial=angles;actor.on=!(flags&1);
   if(!actor.shape.load(in,n,angles))return false;
   actor.reset();
  }
  if(!in.ok||in.left||solids.empty())return false;
  std::sort(actors.begin(),actors.end(),[](const Actor& a,const Actor& b){return a.number<b.number;});
  build();return true;
 }
 Hit SweepPlayer(Vec a,Vec b,Hull hull)const{
  Hit best;
  sweep(a,b,hull,best);
  if(!hull.worldOnly){
   const Vec h=hull.half(),c=hull.centre();
   Bounds q;q.add(a+c);q.add(b+c);q.lo=q.lo-h;q.hi=q.hi+h;
   for(const auto& actor:actors)if(actor.enabled&&actor.bounds.touches(q))
    actor.shape.sweep(a-actor.pose.origin,b-actor.pose.origin,hull,best);
   boxes.sweep(a,b,hull,best);
  }
  return best;
 }
};
} // namespace AshenMotion
