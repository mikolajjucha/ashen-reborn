// Included in AshenMotion after Geometry. The world BVH never changes. Each
// brush entity has a local BVH, translated at query time and rebuilt only on
// rotation. Rebuilding SAT also regenerates the player-axis/edge cross axes.
class MovingWorld : public Geometry {
protected:
 struct Shape : Geometry {
  std::vector<std::uint8_t> data;
  unsigned count=0;
  Vec angles{};
  void clear(){axes.clear();solids.clear();tree.clear();}
  bool load(Reader& in,unsigned n,Vec a){
   const auto* start=in.p;
   Basis t;t.place({},a);
   if(!brushes(in,n,t,true,true)||solids.empty())return false;
   count=n;angles=a;data.assign(start,in.p);build();return true;
  }
  void turn(Vec a){
   if((a-angles).dot(a-angles)<1.e-10)return;
   clear();Basis t;t.place({},a);angles=a;
   Reader in{data.data(),data.size()};
   brushes(in,count,t,true,true); // validated and owned at load time
   build();
  }
  Bounds bounds(Vec at)const{
   const Bounds& b=tree[0].box;return {b.lo+at,b.hi+at};
  }
 };
 struct Actor {
  unsigned number=0,hammer=0,model=0,kind=0,id=0,serial=0,seen=0;
  bool on=false,enabled=false,brush=false,observed=false;
  Vec spawn{},initial{};
  Basis pose{};
  Bounds bounds{};
  Shape shape;
  void move(Vec origin,Vec angles,bool solid){
   enabled=solid;
   if(solid){shape.turn(angles);bounds=shape.bounds(origin);}
   pose.place(origin,angles);
  }
  void reset(){id=serial=seen=0;observed=false;move(spawn,initial,on);}
  bool nearby(Vec p)const{
   // A doorway may be next to the player even when its pivot is far away.
   const Vec q=enabled?Vec{std::clamp(p.x,bounds.lo.x,bounds.hi.x),
                            std::clamp(p.y,bounds.lo.y,bounds.hi.y),
                            std::clamp(p.z,bounds.lo.z,bounds.hi.z)}:pose.origin;
   return (p-q).dot(p-q)<384.*384.;
  }
 };
 std::vector<Actor> actors;
 Shape boxes;
 struct Support {
  Basis pose{};
  Vec feet{};
  unsigned seq=0,player=0,jumps=0,handle=0,serial=0;
 } platform;
 unsigned epoch=0,session=0,generation=0;
 static Vec vec(AshenMove::V v){return {v.x,v.y,v.z};}
 static unsigned hash(std::string_view s){
  unsigned h=2166136261u;
  for(unsigned char c:s){
   if(c>='A'&&c<='Z')c+='a'-'A';
   if(c=='\\')c='/';
   h=(h^c)*16777619u;
  }
  return s.empty()?0:h;
 }
 static double square(Vec v){return v.dot(v);}
 // A new prop must not steal a matching model from an edict still present
 // later in the same snapshot. Rows are validated in ascending edict order.
 static bool present(const AshenMove::Objects& data,const Actor& a){
  const auto* end=data.rows+data.count;
  const auto* r=std::lower_bound(data.rows,end,a.id,[](const auto& k,unsigned id){return k.id<id;});
  return r!=end&&r->id==a.id&&r->serial==a.serial;
 }
 Actor* match(const AshenMove::Object& row,const AshenMove::Objects& data){
  Actor* best=nullptr;
  double first=1.e30,second=1.e30;
  const Vec p=vec(row.pos);
  for(auto& a:actors){
   if(a.seen==epoch||a.kind!=row.kind||(row.model&&a.model!=row.model))continue;
   if(a.id==row.id&&a.serial==row.serial)return &a;
   if(a.id&&present(data,a))continue;
   const double d=std::min(square(p-a.pose.origin),square(p-a.spawn));
   if(d<first){second=first;first=d;best=&a;}
   else second=std::min(second,d);
  }
  // Unique brush *N is stable across travel. With no model require the
  // same class and an unambiguous exact spawn. Never pick an arbitrary prop.
  if(!best||second-first<1.||(!row.model&&first>4.)||((!best->brush||second<1.e30)&&first>64.*64.))return nullptr;
  return best;
 }
public:
 struct Motion {
  unsigned matched=0,disabled=0,npcs=0,unknown=0;
  bool complete=false,support=false;
  Vec ride{};
 };
 void resetObjects(){
  for(auto& a:actors)a.reset();
  boxes.clear();platform={};epoch=session=generation=0;
 }
 // EN01's slot maps straight to the BSP number through the manifest.
 // A direct RB01 collision observation has priority over visibility hints.
 bool MoveEntity(unsigned number,unsigned hammer,Vec origin,Vec angles,bool broken){
  if(!origin.finite()||!angles.finite())return false;
  auto it=std::lower_bound(actors.begin(),actors.end(),number,[](const Actor& a,unsigned n){return a.number<n;});
  if(!number||it==actors.end()||it->number!=number){
   if(!hammer)return false;
   it=std::find_if(actors.begin(),actors.end(),[hammer](const Actor& a){return a.hammer==hammer;});
   if(it==actors.end())return false;
  }
  if(!it->observed)it->move(origin,angles,it->on&&!broken);
  return true;
 }
 Motion update(const AshenMove::Step& p,const AshenMove::Objects* data){
  using namespace AshenMove;
  Motion info;
  if(session!=p.run||generation!=p.generation){
   if(session)resetObjects();
   session=p.run;generation=p.generation;
  }
  boxes.clear();
  if(!data||!(data->features&Scanned))return info;
  ++epoch;
  info.complete=!(data->features&Partial);
  const unsigned support=p.after.ground&4095u;
  for(unsigned i=0;i<data->count;++i){
   const Object& r=data->rows[i];
   const Vec pos=vec(r.pos),rot=vec(r.angles);
   const bool solid=(r.flags&AshenMove::Solid)!=0,npc=(r.flags&Npc)!=0;
   if(info.complete&&solid&&!npc&&support==r.id&&(p.after.flags&OnGround)){
    Basis next;next.place(pos,rot);
    if(platform.seq+1==p.seq&&platform.player==p.serial&&platform.jumps==p.jumps&&
       platform.handle==p.after.ground&&platform.serial==r.serial&&
       p.before.ground==p.after.ground&&(p.before.flags&OnGround)){
     // Track the material point under the previous feet even on a rotating
     // parent. Source has already transported the authoritative player.
     info.ride=pos+next.rotate(platform.pose.local(platform.feet))-platform.feet;
     info.support=square(info.ride)>1.e-8||bool(r.flags&Moving);
    }
    platform={next,vec(p.after.pos),p.seq,p.serial,p.jumps,p.after.ground,r.serial};
   }
   const Vec lo=vec(r.lo),hi=vec(r.hi);
   const bool hasBox=hi.x>lo.x&&hi.y>lo.y&&hi.z>lo.z;
   Actor* a=npc?nullptr:match(r,*data);
   if(a){
    a->id=r.id;a->serial=r.serial;a->seen=epoch;a->observed=true;
    // A SOLID_BBOX or FSOLID_FORCE_WORLD_ALIGNED brush can rotate visually
    // while Source keeps its collision hull aligned with the world.
    const bool axial=solid&&hasBox&&(r.flags&AxisAligned);
    a->move(pos,rot,solid&&!axial);
    if(axial)boxes.box(pos+lo,pos+hi,true);
    ++info.matched;if(!solid)++info.disabled;
    continue;
   }
   if(!solid)continue;
   // NPCs have world-aligned collision boxes, independent of looking yaw.
   // An unknown model may stand in the way too. Keep this contact unsafe.
   if(!hasBox)continue;
   if(npc)++info.npcs;else ++info.unknown;
   if(npc||(r.flags&AxisAligned))boxes.box(pos+lo,pos+hi,true);
   else{
    Basis t;t.place(pos,rot);Bounds b;
    for(unsigned k=0;k<8;++k)b.add(pos+t.rotate({k&1?hi.x:lo.x,k&2?hi.y:lo.y,k&4?hi.z:lo.z}));
    boxes.box(b.lo,b.hi,true);
   }
  }
  boxes.build();
  // An edict can vanish on breaking or be reused. Only forget nearby
  // observations in a complete snapshot, never on a truncated packet.
  if(info.complete)for(auto& a:actors)if(a.id&&a.seen!=epoch&&a.nearby(vec(p.before.pos))){
   a.enabled=false;a.id=a.serial=0;++info.disabled;
  }
  return info;
 }
};
