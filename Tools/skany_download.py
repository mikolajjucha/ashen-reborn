"""Fetch Poly Haven 4K glTF models. By default get geometry only for matching."""
import concurrent.futures
import hashlib
import json
from pathlib import Path
import sys
import requests

ROOT = Path(__file__).resolve().parents[1] / 'Private/Skany'
INDEX = ROOT / 'sources.json'
CANDIDATES = ['rock_boulder_dry','rock_face_01','rock_face_02','namaqualand_cliff_01','namaqualand_cliff_02',
              'boulder_01', *[f'namaqualand_boulder_0{i}' for i in range(2,7)],'stone_01','rock_07','rock_09']


def fetch(url):
    response = requests.get(url, headers={'User-Agent':'LocalAssetImporter/1.0'},timeout=75)
    response.raise_for_status()
    return response.content


def get(pair):
    key, info = pair
    p = ROOT / key
    p.parent.mkdir(parents=True,exist_ok=True)
    data = p.read_bytes() if p.exists() else fetch(info['url'])
    if len(data)!=info['size'] or hashlib.md5(data).hexdigest()!=info['md5']:
        raise ValueError(f'Bad size or checksum for {key}')
    if not p.exists():
        p.write_bytes(data)
    print(key,len(data),flush=True)
    return key,dict(url=info['url'],sha256=hashlib.sha256(data).hexdigest(),bytes=len(data))


def main(names):
    ROOT.mkdir(exist_ok=True)
    sources = json.loads(INDEX.read_text()) if INDEX.exists() else {}
    queue = []
    for name in names or CANDIDATES:
        if name not in CANDIDATES:
            raise ValueError(name)
        api = f'https://api.polyhaven.com/files/{name}'
        data = json.loads(fetch(api))['gltf']['4k']['gltf']
        sources.setdefault(name,dict(license='CC0-1.0',source='https://polyhaven.com/a/'+name,api=api,files={}))
        for path,info in [(name+'_4k.gltf',data),*data['include'].items()]:
            if '..' in path or path.startswith('/') or not info['url'].startswith('https://dl.polyhaven.org/'):
                raise ValueError(path)
            if names or path.endswith(('.gltf','.bin')):
                queue.append((name+'/'+path,info))
    with concurrent.futures.ThreadPoolExecutor(3) as pool:
        results=[pool.submit(get,job) for job in queue]
        for r in results:
            if r.exception():
                print(r.exception(),file=sys.stderr)
                continue
            key,entry=r.result()
            name,path=key.split('/',1)
            sources[name]['files'][path]=entry
    INDEX.write_text(json.dumps(sources,indent=2,sort_keys=True)+'\n')
    if any(r.exception() for r in results):
        raise SystemExit(1)


if __name__=='__main__':
    main(sys.argv[1:])
