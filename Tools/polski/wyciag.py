"""Teksty gry (en, fr, ru) -> Runs/polski/teksty.json: [{id,plik,klucz,en,fr,ru}]. Kolejnosc jak w plikach."""
import json,re,sys
from pathlib import Path
R=Path(__file__).resolve().parents[2]; sys.path.insert(0,str(R/'Tools/oryginal'))
from dane_lib import vpk
V=vpk(); ks=sorted(V.files if hasattr(V,'files') else V.keys() if hasattr(V,'keys') else V.list())
P=re.compile(r'^[ \t]*"([^"\n]+)"[ \t]+"((?:[^"\\]|\\.)*)"',re.M)
def txt(b): return b.decode('utf-16') if b[:2] in(b'\xff\xfe',b'\xfe\xff') else b.decode('utf-8-sig','replace')
def czytaj(k):
    if k not in ks: return []
    return [(a,b) for a,b in P.findall(re.sub(r'(?m)^[ \t]*//.*$','',txt(V.get(k)))) if a.lower()!='language' and not a.startswith('[')]
if __name__=='__main__':
    pliki=[k for k in ks if re.match(r'mm/resource/english/.*\.txt$',k)]+['mm/resource/mm_itemnames_english.txt']
    obce={}
    for j in('french','russian'):
        obce[j]={}
        for k in ks:
            if re.match(rf'mm/resource/{j}/.*\.txt$',k) or k==f'mm/resource/mm_itemnames_{j}.txt' : 
                for a,b in czytaj(k): obce[j].setdefault(a.lower(),b)
    out=[]
    for k in pliki:
        for a,b in czytaj(k):
            if not re.search('[A-Za-z]{2}',re.sub(r'<[^>]*>','',b)): continue
            out.append(dict(id=len(out),plik=k.split('resource/')[1],klucz=a,en=b,fr=obce['french'].get(a.lower(),''),ru=obce['russian'].get(a.lower(),'')))
    (R/'Runs/polski/teksty.json').write_text(json.dumps(out,ensure_ascii=False,indent=0),encoding='utf-8')
    print(len(out))
