import json,sys,shutil
from pathlib import Path
src=json.loads(Path(sys.argv[1]).read_text())
index=Path('Private/index.json')
expected={'Fittings':{f'Scene{i:03d}' for i in range(4)}}
if 'Strikes' in src:
 expected['Strikes']=set(json.loads(Path('Private/strikes.json').read_text())['frames'])
for group,names in expected.items():
 if group in src:
  assert len(src[group])==len(names) and {r[0].split('.')[-1] for r in src[group]}==names
if '--merge-group' in sys.argv:
 group=sys.argv[sys.argv.index('--merge-group')+1]
 assert group in expected and set(src)=={group}
 rows=src[group]
 dst=json.loads(index.read_text())
 out=Path(sys.argv[1]).parent
 shutil.copy2(index,out/'index-before.json')
 dst[group]=rows
 index.write_text(json.dumps(dst))
 before=json.loads((out/'index-before.json').read_text())
 after=json.loads(index.read_text())
 assert {k:v for k,v in after.items() if k!=group}=={k:v for k,v in before.items() if k!=group}
else:
 assert {k:len(v) for k,v in src.items()}==dict(L00Stone=61,Details=85,Actors=98,Fittings=4,Strikes=len(expected['Strikes']))
 index.write_text(json.dumps(src))
