// Included after bridge.cpp's snapshot helpers. No second entity scan.
// Retain a model only for this generation and lifetime of the edict.
#pragma once
#include "move_objects.h"
namespace AshenMove {
static struct ObjectCapture {
 struct Key {Entity* ptr;int serial;U hash;};
 Key model[2048];
 U lastSend,previous;
 bool active;
 void clear(){
  for(auto& k:model)k.ptr=nullptr;
  active=false;lastSend=previous=0;
 }
 static V velocityAt(const EntityState& state,unsigned offset){
  V v;
  __builtin_memcpy(&v,(const char*)&state+(offset-0x32c),sizeof v);
  return v;
 }
 static V vec(::Vec p){return {p.x,p.y,p.z};}
 void collect(Frame& f,Edict* list,int length,const Edict& e,int i,const char* name,const Snapshot& snap,const EntityState& state){
  if(!active||i<2||i>=2048)return;
  const bool npc=prefix(name,"npc_");
  if(!npc&&!prefix(name,"func_")&&!prefix(name,"prop_")&&!exact(name,"momentary_rot_button")&&!exact(name,"physics_prop"))return;
  const bool solid=state.solid!=0&&!(state.solidFlags&4);
  if(npc&&!solid)return;
  Objects& o=f.objects;
  V pos=vec(snap.pos),rot=vec(snap.modelRot),lo=vec(snap.lo),hi=vec(snap.hi);
  if(state.parent!=~0u&&(!mechanisms||!laterMap()||npc||exact(name,"momentary_rot_button")||exact(name,"physics_prop"))){
   ::Vec world,angles;
   if(composeTransform(list,length,state,world,angles,0)){pos=vec(world);rot=vec(angles);}
  }
  if(!bounded(pos,65536)||!bounded(rot,36000)||!bounded(lo,65536)||!bounded(hi,65536)||
     lo.x>hi.x||lo.y>hi.y||lo.z>hi.z){o.features|=Partial;return;}
  // A bounding sphere includes off-centre brush pivots and rotating gates.
  const float d=distance2(f.step.before.pos,pos);
  if(d>2.f*(384.f*384.f+distance2(lo,{})+distance2(hi,{})))return;
  if(o.count>=MaxObjects){o.features|=Partial;return;}
  auto& k=model[i];
  if(!npc&&(k.ptr!=e.ent||k.serial!=e.serial)){
   k={e.ent,e.serial,modelHash(e.ent,0x278)};
  }
  // m_vecAbsVelocity and angular velocity are already inside RawSnapshot.
  const V velocity=velocityAt(state,(state.flags&0x1000)?0x6d0:0x658);
  const V spin=velocityAt(state,0x664);
  const U flags=(solid?Solid:0u)|(npc?Npc:0u)|((state.solid==2||state.solidFlags&0x40)?AxisAligned:0u)|
    ((!bounded(velocity,0)||!bounded(spin,0))?Moving:0u);
  o.rows[o.count++]={U(i),U(e.serial),npc?0:k.hash,pathHash(exact(name,"physics_prop")?"prop_physics":name),flags,pos,rot,lo,hi};
 }
 // AWC1 button and legacy physics alias outside RB01's func_/prop_ set.
 void extra(Frame& f,Edict* list,int length,const Edict& e,int i,const char* name){
  Snapshot snap;RawSnapshot raw;
  if(snapshot(e.ent,snap,raw,false))collect(f,list,length,e,i,name,snap,raw.state);
  else f.objects.features|=Partial;
 }
} captureObjects;
} // namespace AshenMove
