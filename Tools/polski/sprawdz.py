"""sprawdz.py <pl-X.json>...: kompletnosc i zgodnosc znacznikow z Runs/polski/teksty.json. Kod 1 przy bledzie. Zakres: --zakres A|B|C"""
import json,re,sys,collections
from pathlib import Path
R=Path(__file__).resolve().parents[2]/'Runs/polski'
T=json.loads((R/'teksty.json').read_text(encoding='utf-8'))
def czesc(p):
    m=re.search(r'lvl_(\d\d)',p); return ('A' if int(m[1])<=5 else 'B') if m else 'C'
a=sys.argv[1:]; z=None
if '--zakres' in a: i=a.index('--zakres'); z=a[i+1]; del a[i:i+2]
pl={}
for f in a:
    for k,v in json.loads(Path(f).read_text(encoding='utf-8')).items(): pl[int(k)]=v
Z=re.compile(r'%[+\w]+%|%s\d|\$\w+\$|\\n|<[^>]*>'); zle=[]; uw=[]
for t in T:
    if z and czesc(t['plik'])!=z: continue
    i=t['id']; p=pl.get(i)
    if not p or not p.strip(): zle.append((i,'brak')); continue
    if collections.Counter(Z.findall(t['en']))!=collections.Counter(Z.findall(p)): zle.append((i,'znaczniki',t['en'][:90],p[:90]))
    if '"' in p or '\n' in p or '\t' in p: zle.append((i,'cudzyslow prosty / nowa linia'))
    if re.search('[А-Яа-я]',p): zle.append((i,'cyrylica'))
    if len(p)>max(len(t['en'])*1.35,len(t['en'])+12): uw.append((i,'dlugie',len(t['en']),len(p),p[:80]))
    if p==t['en'] and len(p.split())>3: uw.append((i,'bez zmian',p[:80]))
print('wpisow',sum(1 for t in T if not z or czesc(t['plik'])==z),'bledow',len(zle),'uwag',len(uw))
for x in zle[:40]: print('BLAD',*x)
for x in uw[:60]: print('uwaga',*x)
sys.exit(bool(zle))
