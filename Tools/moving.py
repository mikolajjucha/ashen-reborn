from actors import *
import rb_wire as rb
def fittings(output='assets/Fittings.glb',manifest='moving.json',resolve_materials=False):
 r=list(rb.replay('frames.bin'))[207][1][2]
 ents=[dict(re.findall(r'"([^"]+)"\s*"([^"]*)"',x)) for x in re.findall(r'\{[^{}]*\}',lump(0).decode('latin1'))]
 models={};inst=[];f=init();mats={};skipped=[];substitutes=[]
 for i,(_,kind,p,r0,*_) in r.items():
  if kind not in ('prop_dynamic','prop_trap','prop_physics'):continue
  pool=[e for e in ents if e.get('classname')==kind and e.get('model','').startswith('models/')]
  if not pool:continue
  dist,e=min(((np.linalg.norm(np.array(p)-list(map(float,e['origin'].split()))),e) for e in pool),key=lambda x:x[0])
  if dist>60 and i!=326:continue
  if i==326:e=next(x for x in pool if x.get('origin')=='1371 121 -414')
  nm=e['model'].lower()
  if nm not in models:
   try:
    m,bones,a,parts,dirs=data(nm);assert parts and all(len(faces)>0 for _,faces in parts)
   except Exception as x:skipped.append((nm,str(x)));continue
   key='Scene%03d'%len(models);models[nm]=key;new(f,key)
   for label,faces in parts:
    if resolve_materials:
     material,reason=dress(f,label,dirs,nm,mats,'Fitting_')
     if reason:substitutes.append(dict(name=label,model=nm,substitute=matkey(label+' '+nm),triangles=len(faces),reason=reason))
    else:
     k='rusty_metal_02' if re.search('grid|spike|iron|metal|torch',nm) else matkey(nm)
     if 'crate' in nm:k='wood_table_worn'
     if k not in mats:mats[k]=bake(f,'Fitting'+str(len(mats)),n=512,substrate=k)
     material=mats[k]
    f.part(gl(a[:,4:7],[0,0,0]),a[:,10:12],faces,material)
  inst.append([i,models[nm],p,r0])
 print(len(inst),len(models),skipped[:2],[(k,v) for k,v in models.items() if 'spike' in k or 'grid' in k])
 f.save(output)
 Path(manifest).write_text(json.dumps(inst))
 for row in substitutes:row['instances']=sum(x[1]==models[row['model']] for x in inst)
 return dict(inst=len(inst),models=len(models),materials=len(mats),substitutes=substitutes)
if __name__=='__main__':fittings()
