import os,sys,json,time,traceback
from pathlib import Path
import unreal as u
base=Path(os.environ['RB_BASE'])
out=Path(os.environ['RB_OUT'])
mode=os.environ['RB_MODE']
if Path(u.Paths.convert_relative_path_to_full(u.Paths.project_dir())).resolve()!=Path(__file__).resolve().parents[2]:raise RuntimeError('wrong project')
def say(*args):
 msg=' '.join(map(str,args));u.log('L00 '+msg)
 with (out/'report').open('a') as f:print(msg,file=f)
tools=u.AssetToolsHelpers.get_asset_tools()
def import_one(path):
 t=u.AssetImportTask()
 t.filename=str(path)
 t.destination_path='/Game/Lab/'+path.stem
 t.automated=True;t.replace_existing=(mode in ('import','chapter-import','chapter-props'));t.save=True
 tools.import_asset_tasks([t])
 assets=t.get_objects();say('import',path.name,len(assets))
 rows=[]
 for a in assets:
  if isinstance(a,u.StaticMesh):
   b=a.get_bounding_box();row=[a.get_path_name(),[b.min.x,b.min.y,b.min.z],[b.max.x,b.max.y,b.max.z],a.get_num_triangles(0) if hasattr(a,'get_num_triangles') else 0,len(a.get_editor_property('static_materials'))]
   say('mesh',row);rows.append(row)
 if not rows:raise RuntimeError('No mesh '+str(path))
 return rows
def fix_nanite_materials(folder='/Game/Lab'):
 lib=u.EditorAssetLibrary
 fixed=0
 for path in lib.list_assets(folder,recursive=True,include_folder=False):
  if '/Materials/' not in path:continue
  m=lib.load_asset(path)
  if not isinstance(m,(u.Material,u.MaterialInstanceConstant)):continue
  if not u.AshenMaterialLibrary.ensure_nanite_usage(m):raise RuntimeError('Could not set Nanite usage: '+path)
  if not lib.save_loaded_asset(m,True):raise RuntimeError('Could not save material: '+path)
  say('nanite',path);fixed+=1
 if not fixed:raise RuntimeError('No material assets found under '+folder)
 say('materials',fixed)
try:
 if mode in ('chapter-import','chapter-props'):
  details=mode=='chapter-props'
  group='L01Details' if details else 'L01Stone'
  glb=base/'assets'/(group+'.glb')
  with glb.open('rb') as stream:
   header=stream.read(20)
   doc=json.loads(stream.read(int.from_bytes(header[12:16],'little')))
  expected=[n.get('name') for n in doc.get('nodes',[]) if n.get('mesh') is not None]
  if details:
   canonical=set(json.loads((base/'props.json').read_text())['paths'].values())
   if not canonical or canonical!={f'L01Detail{i:03d}' for i in range(len(canonical))}:
    raise RuntimeError('Unexpected L01_A detail names')
  else:
   canonical={f'L01_A_Sector{i:03d}' for i in range(79)}
  if len(expected)!=len(canonical) or set(expected)!=canonical:
   raise RuntimeError('Unexpected L01_A GLB mesh inventory')
  data={group:import_one(glb)}
  rows=data[group]
  names=[r[0].rsplit('.',1)[-1] for r in rows]
  if len(names)!=len(expected) or set(names)!=set(expected):
   raise RuntimeError('Imported mesh paths do not match GLB nodes')
  folder='/Game/Lab/'+group
  fix_nanite_materials(folder)
  mats=[p for p in u.EditorAssetLibrary.list_assets(folder,recursive=True,include_folder=False)
        if '/Materials/' in p and isinstance(u.EditorAssetLibrary.load_asset(p),(u.Material,u.MaterialInstanceConstant))]
  count=len(doc['materials']) if details else 5
  if len(mats)!=count:raise RuntimeError('Unexpected material count: '+str(len(mats)))
  say('chapter_summary',len(rows),len(mats))
  (out/'meshes.json').write_text(json.dumps(data))
  say('SAVED')
 elif mode=="materials":
  fix_nanite_materials()
  say("SAVED")
 elif mode in ('import','fittings','strikes'):
  data={}
  queue=(base/'queue').read_text().splitlines()
  if mode!='import' and queue!=[mode.capitalize()]:raise RuntimeError('Unexpected import group')
  for k in queue:
   data[k]=import_one(base/'assets'/(k+'.glb'))
  fix_nanite_materials('/Game/Lab' if mode=='import' else '/Game/Lab/'+mode.capitalize())
  (out/'meshes.json').write_text(json.dumps(data))
 else:
  sys.path.insert(0,str(base.parent/'Unreal/Content/Python'))
  exec((base.parent/'Unreal/Content/Python/view.py').read_text(),globals())
except Exception:
 say(traceback.format_exc());raise
