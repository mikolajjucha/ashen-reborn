"""Common glTF data in centimetres, +Y up, +Z towards the viewer."""
import json
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'Private/Skany'


def scan(name):
    meta = json.loads((DATA/name/(name+'_4k.gltf')).read_text())
    blob = (DATA/name/meta['buffers'][0]['uri']).read_bytes()
    def read(index):
        a = meta['accessors'][index]
        view = meta['bufferViews'][a['bufferView']]
        w = {'SCALAR':1,'VEC2':2,'VEC3':3}[a['type']]
        dtype = {5123:'<u2',5125:'<u4',5126:'<f4'}[a['componentType']]
        return np.frombuffer(blob, dtype, w*a['count'],
                             view.get('byteOffset',0)+a.get('byteOffset',0)).reshape(-1,w)
    part, = meta['meshes'][0]['primitives']
    a = part['attributes']
    return read(a['POSITION']).astype(float)*100, read(a['TEXCOORD_0']).astype(float), read(part['indices']).reshape(-1,3).astype(int)


def unit(x):
    return x/np.maximum(np.linalg.norm(x,axis=-1,keepdims=True),1e-10)
