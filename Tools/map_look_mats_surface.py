"""Plan static surface instances from the BSP material table and the installed Looks.

Read-only original data. Only the new /Game/SurfaceLook packages and their
index are written. A partial rollout keeps the previously imported maps.
"""
import argparse
import collections
import json
import os
import struct
import re
import sys
from pathlib import Path

import numpy as np
from PIL import Image
from PIL import ImageFilter

from joint_campaign import ROOT, PRIVATE, CONTENT, asset_path, digest, map_slots, read, save

sys.path.insert(0, str(ROOT / 'Bridge'))
from levels import LEVELS, NAMES

OUT = PRIVATE / 'SurfaceLook'
DEST = '/Game/SurfaceLook/'
# First matching material wins. Resolve both sides of a painted blend separately.
RULES = (
    (2, r'cliff|(?:^|_)rock|(?:^|_)cave|boulder|granite', {'rock', 'boulder'}),
    (3, r'soil|ground|mud|earth|gravel|dirt|sand(?!stone)|grass|tidelands|rubble', {'dirt', 'mud', 'sand', 'grass', 'gravel'}),
    (1, r'stone|pave|cobbl|brick|masonry|flagst|brokenwall|stoneblock', {'brick', 'concrete', 'tile', 'stone'}),
)
EXCLUDE = re.compile(r'door|window|(?:^|_)win|timber|plank|wood|beam|carv|arch|flashback|roof|shingle|metal|'
                     r'ornament|frieze|spider|water|_fx|glass|decal|ceiling|illumin|unlit|facade|chain|fence|grate')
SCANS = {1:'polyhaven_rock_boulder_dry', 2:'ambientcg_Rock051', 3:'polyhaven_brown_mud_dry'}


def classify(key, params, spec, second=False):
    suffix = '2' if second else ''
    name = params.get('$basetexture'+suffix, '').lower().replace('\\', '/').split('/')[-1]
    prop = params.get('$surfaceprop'+suffix, '').lower().strip()
    if EXCLUDE.search(key.lower()) or EXCLUDE.search(name) or prop.startswith(('metal','wood','glass')):
        return 0
    kind = spec.get('kind')
    if kind in ('metal','wood','prop','plaster','shingle','thatch') or spec.get('cutoff') is not None or spec.get('soft'):
        return 0
    # In a terrain blend the name of the pair (e.g. earthpave) is ambiguous.
    for family, pattern, _ in RULES:
        if re.search(pattern, name):
            return family
    for family, _, props in RULES:
        if prop in props:
            return family
    if kind in ('paving','rock','earth','rough'):
        return dict(paving=1, rock=2, earth=3, rough=1)[kind]
    for family, pattern, _ in RULES:
        if re.search(pattern, key.lower()):
            return family
    return 0


def vmt(level):
    import mesh
    mesh.b = (Path(os.environ['RB_HOST'])/'game'/level.bsp).read_bytes()
    mesh._pakcache, mesh._loosefiles = (None, {}), None
    mesh._readmatcache, mesh._problems = {}, {}
    mesh._vmtcache, mesh._paircache, mesh._vtfcache = {}, {}, {}
    table = mesh.lump(43)
    result = {}
    for (at,) in mesh.items(44, 'i'):
        path = mesh.original_name(table[at:].split(b'\0', 1)[0].decode('latin1').lower())
        result[path.replace('/', '_')] = mesh._vmt_params(mesh._cleanpath(path)) or {}
    return result


def pack(scans):
    # RG are signed slopes in increasing world texture coordinates. Both
    # libraries store the green component in the opposite direction (OpenGL).
    manifest = {r['source']+'_'+r['id']:r for r in read(scans/'manifest.json')}
    provenance = {}
    for code, name in SCANS.items():
        src = scans/name
        info = manifest[name].copy()
        if info['license'] != 'CC0-1.0':
            raise ValueError(name)
        info['sha256'] = {p.name:digest(p) for p in src.glob('*.jpg')}
        provenance[name] = info

        def channel(key):
            return np.asarray(Image.open(src/(key+'.jpg')).convert('L'),dtype=np.float32)/255.

        def norm(a):
            return np.clip(.5 + .185 * (a-a.mean()) / max(.001,a.std()),0.,1.)

        n = np.asarray(Image.open(src/'nor.jpg').convert('RGB'),dtype=np.float32)/255.
        lum = channel('diff')
        def blur(a, radius):
            pad = np.pad(np.rint(a*255).astype('uint8'),96,mode='wrap')
            low = Image.fromarray(pad).filter(ImageFilter.GaussianBlur(radius))
            return np.asarray(low,dtype=np.float32)[96:-96,96:-96]/255.

        ao, height = channel('ao'), channel('disp')
        tone = norm(lum - .65*blur(lum,31) + .23*ao)
        h = norm(height)
        if code==2:
            # The independent BC3 alpha block retains the narrow fissures
            # that disappear when tone shares endpoints with both slopes.
            h = norm(.43*h + .75*norm(height-blur(height,6))
                     + .67*norm(lum-blur(lum,5)) + .38*norm(ao))
            info['alpha'] = 'height, local height contrast, fine albedo and AO'
        rgba = np.stack((n[...,0],1.-n[...,1],tone,h),axis=-1)
        file = OUT/f'T_Surface{code}.png'
        Image.fromarray(np.rint(rgba*255).astype('uint8')).save(file)
        info['packed'] = file.name
        info['packed_sha256'] = digest(file)
    save(OUT/'sources.json',provenance)


def exists(path):
    return (CONTENT/asset_path(path)).is_file()


def fixed_brushes(tag):
    """Only enable/disable brushes. Skip a slot if also used by a movable mesh."""
    directory = PRIVATE/(tag+'Entities')
    glb = directory/'Entities.glb'
    if not glb.exists():
        return
    classes = collections.defaultdict(set)
    for item in read(directory/'entities.json')['slots']:
        classes[item.get('mesh')].add(item['cls'])
    with glb.open('rb') as f:
        n = struct.unpack_from('<I',f.read(20),12)[0]
        doc = json.loads(f.read(n))
    use = collections.defaultdict(set)
    for mesh in doc['meshes']:
        for primitive in mesh['primitives']:
            name = doc['materials'][primitive['material']]['name']
            if name.startswith('M_Brush_'):
                use[name].update(classes.get(mesh['name'],{'unknown'}))
    for raw,types in use.items():
        if types == {'func_brush'}:
            yield raw, re.sub(r'_\d+$','',raw[len('M_Brush_'):])


def thrown_stones(tag):
    """The stone mesh thrown by the wall's env_shooter is not the wall brush.
    Keep the shard's own UVs during flight. Leave general prop materials alone.
    """
    folder = PRIVATE/(tag+'Break')
    bursts = read(PRIVATE/(tag+'Bursts')/'bursts.json',{}).get('bursts',[])
    families = read(folder/'break.json',{}).get('families',{})
    names = {b['model'] for b in bursts if b.get('material')=='Stone' and b.get('kind')=='shoot'
             and 'boulder' in b.get('model','').lower()}
    meshes = {p['mesh'] for name in names for p in families.get(name,{}).get('parts',[])
              if p.get('surface','').lower() in ('stone','rock','concrete')}
    if not meshes or not (folder/'Break.glb').is_file():
        return
    with (folder/'Break.glb').open('rb') as f:
        n = struct.unpack_from('<I',f.read(20),12)[0]
        doc = json.loads(f.read(n))
    use = collections.defaultdict(set)
    for mesh in doc['meshes']:
        for primitive in mesh['primitives']:
            use[doc['materials'][primitive['material']]['name']].add(mesh['name'])
    for raw,parts in use.items():
        if raw.startswith('M_Break_') and parts <= meshes:
            yield f'/Game/{tag}Break/Break/Materials/{raw}'


def prepare(level, shared, looks):
    tag = level.tag
    materials = vmt(level)
    local, slots = map_slots(tag)
    rows = {}
    for (group,key),(raw,linked) in sorted(slots.items()):
        if group != tag+'Stone' or 'bones' in key:
            continue
        params = materials.get(key, {})
        if linked:
            item = shared.get('MI_'+key, {})
            if (item.get('class') not in ('opaque','blend') or item.get('cutoff') is not None
                    or any(item.get(k) for k in ('scroll','flipbook','animated')) or 'E' in item.get('textures',{})):
                continue
            spec = looks.get('MI_'+key)
            if not spec or 'D' not in item.get('textures',{}):
                continue
            if ('D2' in item['textures']) != bool(spec.get('second')):
                continue
            params = {**item.get('params',{}), **params}
            src = '/Game/SharedMats/MI_'+key
            base = src
            tint = item['tint'][:3]
        elif (group,key) in local:
            name,spec,suffix = local[group,key]
            if suffix:
                continue
            src = f'/Game/{tag}Materials/{group}/{group}/Materials/{name}'
            base = f'/Game/{tag}Look/Instances/{name}'
            tint = spec.get('tint',[1,1,1])
        else:
            continue
        if not exists(base):
            continue
        family = classify(key, params, spec)
        second = spec.get('second')
        other = classify(key, params, second, True) if second else family
        if not family or not other:
            continue
        joint = '/Game/JointLook/' + base[6:]
        if exists(joint):
            base = joint
        aliases = [src, f'/Game/{tag}Walls/Materials/W_{key}']
        if second and not linked:
            aliases.append(src.removesuffix('_Blend'))
        aliases = [s for s in aliases if exists(s)]
        if not aliases:
            continue
        # Older Look masks use alpha for metal. Only the joint library
        # guarantees the convention 1 = face, 0 = depression.
        row = dict(base=base, family=family, other=other, blend=int(bool(second)), tint=tint,
                   size=spec.get('size',[300,300]), depth=spec.get('depth',0) if base==joint else 0,
                   props=[params.get(k,'') for k in ('$surfaceprop','$surfaceprop2','$basetexture','$basetexture2')],
                   aliases=aliases)
        rows[('Shared_' if linked else tag+'_')+key] = row

    # Fracture brushes switch with the intact wall. Alias the same drawing,
    # including joint normals. A cut has its own rock texture and no mortar.
    objects = read(PRIVATE/'ObjLook/table.json',{}).get('objects',{})
    for raw,key in fixed_brushes(tag):
        alias = f'/Game/{tag}Entities/Entities/Materials/{raw}'
        if not exists(alias):
            continue
        row = rows.get(tag+'_'+key)
        if row and not row['blend']:
            row['aliases'].append(alias)
        elif 'stonebreak' in key and alias in objects:
            base = '/Game/ObjLook/Instances/'+objects[alias]
            if exists(base):
                # The cut is a 64px image averaging 60/255, vs 148 on the
                # face. Lift the albedo of the exposed rock, keeping hue and
                # the cast shadow. The cavity must remain darker than the face.
                rows[tag+'_'+key] = dict(base=base,family=2,other=2,blend=0,tint=[2.5]*3,
                                         size=[65,65],depth=0,aliases=[alias])
    for alias in thrown_stones(tag):
        if alias in objects and exists(alias):
            base = '/Game/ObjLook/Instances/'+objects[alias]
            if exists(base):
                rows[tag+'_'+alias.rsplit('/',1)[1]] = dict(base=base,family=2,other=2,blend=-1,
                    tint=[1,1,1],size=[220,220],depth=0,aliases=[alias])
    # Terrain with loose bones uses an independent mesh and H.rgba layout.
    # Do not replace the original hidden slots on the flat map.
    for path in (CONTENT/(tag+'Bones2')/'Materials').glob('M_*bones_Blend.uasset'):
        key = path.stem[2:-6]
        prefix = f'/Game/{tag}Bones2/'
        first = f'/Game/{tag}Materials/{tag}Stone/{tag}Stone/Textures/'+key
        second = prefix+'Textures/'+key
        family = classify(key,materials.get(key,{}),{})
        if family:
            rows[tag+'_Relief_'+key] = dict(base='',family=family,other=family,blend=2,tint=[1,1,1],
                size=[320,320],depth=0,aliases=[prefix+'Materials/'+path.stem],
                pictures=dict(D=first+'_D',N=first+'_N',Mask=prefix+'Textures/Terrain_H',
                              D2=second+'_D',N2=second+'_N',Mask2=prefix+'Textures/Terrain_H'))
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('work', type=Path)
    parser.add_argument('--masonry-only',action='store_true',help='install only masonry variants over the existing index')
    parser.add_argument('--scans',type=Path,help='directory containing the cached CC0 manifest.json')
    choice = parser.add_mutually_exclusive_group(required=True)
    choice.add_argument('--maps',nargs='+',choices=NAMES)
    choice.add_argument('--all',action='store_true')
    args = parser.parse_args()
    OUT.mkdir(exist_ok=True)
    if args.scans:
        pack(args.scans)
    for info in read(OUT/'sources.json').values():
        if digest(OUT/info['packed']) != info['packed_sha256']:
            raise ValueError('Damaged CC0 pack')
    shared = read(PRIVATE/'SharedMeta/materials.json')['assets']
    looks = read(PRIVATE/'SharedMeta/look.json')
    maps = read(OUT/'maps.json',{})
    selected = {}
    for level in LEVELS:
        if args.all or level.name in args.maps:
            rows = prepare(level, shared, looks)
            if not rows:
                print('No matching opaque slots in',level.name,'- keeping the previous map')
                continue
            selected.update(rows)
            maps[level.name] = {src:DEST+'MI_'+key for key,row in rows.items() for src in row['aliases']}
            print(level.name, len(rows), dict(collections.Counter(r['family'] for r in rows.values())))
    if not selected:
        raise RuntimeError('No matching world slots')
    save(args.work/'plan.json',dict(rows=selected,maps=maps,repack=bool(args.scans),masonry_only=args.masonry_only))


if __name__ == '__main__':
    main()
