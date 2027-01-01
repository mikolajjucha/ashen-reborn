"""Build the outdoor exposure atlas and select opaque world Look instances."""
import argparse
import os
import struct
import sys
from pathlib import Path
import re
from zipfile import ZipFile

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from joint_campaign import CONTENT, NAMES, PRIVATE, ROOT, asset_path, backup, digest, map_slots, read, save
from l00_bones import Glb, ORIGIN

sys.path.append(str(ROOT / "Bridge"))
from levels import LEVELS

OUT = PRIVATE / "JointMoss"
ZIP = "Moss002_1K-PNG.zip"
SHA = "97010f72c7a32fa1e1242cfe872822c7c8b2ac445b47aa2e53cc877ccb2ec87a"
SIZE = 768
COLS, ROWS = 6, 3
KINDS = {"stone": 1, "paving": 1, "shingle": 2, "rock": 3, "wood": 4, "thatch": 4}
STRENGTH = {"ulica_dzien": 1., "zmierzch": .88, "noc": .95}
BASE = "/Game/JointLook/Moss/"


def scan(archive):
    if digest(archive) != SHA:
        raise ValueError("Unexpected ambientCG archive")
    with ZipFile(archive) as z:
        def plane(key):
            return np.asarray(Image.open(z.open(ZIP[:-4]+"_"+key+".png")).convert("RGB"), "f")
        rgb, normal = plane("Color"), plane("NormalDX")
    # Two components for the tangent normal, brightness and green chroma.
    luma = rgb @ np.array([.25, .6, .15], "f")
    tint = 64 + (rgb[:, :, 1] - rgb[:, :, 2])
    packed = np.dstack((normal[:, :, :2], luma, tint)).clip(0, 255)
    Image.fromarray(packed.astype("uint8")).save(OUT / "T_MossScan.png")
    (OUT / "SOURCE.txt").write_text(
        "ambientCG Moss002, CC0 1.0, https://ambientcg.com/view?id=Moss002\n"
        "https://docs.ambientcg.com/license/\nhttps://ambientcg.com/get?file="+ZIP+
        "\nSHA-256 "+SHA+"\nT_MossScan: NormalDX.rg, Color luminance, Color green chroma.\n"
        "T_MossCover is derived from local level geometry and is private.\n")


def quiet_areas(tag, lo, span, top):
    """Clear a soft path around outdoor navigation nodes, not nodes indoors below the street."""
    path = Path(os.environ["RB_HOST"])/"game"/next(m.bsp for m in LEVELS if m.tag==tag)
    with path.open("rb") as f:
        f.seek(8)
        offset,size = struct.unpack("<ii", f.read(8))
        f.seek(offset)
        entities = f.read(size).decode("latin1")
    quiet = np.ones_like(top)
    for entry in re.findall(r"\{[^{}]*\}", entities):
        row = dict(re.findall(r'"([^"]+)"\s*"([^"]*)"',entry))
        if not row.get("classname","").startswith(("info_node","info_player","npc_")) or not row.get("origin"):
            continue
        pos = (np.fromstring(row["origin"],sep=" ")-ORIGIN)*[2.54,-2.54,2.54]
        a,b = ((pos[:2]-lo[:2])*SIZE/span[:2]-.5)
        i,j = int(round(a)),int(round(b))
        if not (0<=i<SIZE and 0<=j<SIZE):
            continue
        if abs(lo[2]+(top[j,i]-1)*span[2]/254-pos[2])>165:
            continue
        rx,ry = np.ceil(215*SIZE/span[:2]).astype(int)
        x,y = np.arange(max(0,i-rx),min(SIZE,i+rx+1)),np.arange(max(0,j-ry),min(SIZE,j+ry+1))
        d = np.hypot((x-a)*span[0]/SIZE, (y[:,None]-b)*span[1]/SIZE)
        quiet[np.ix_(y,x)] = np.minimum(quiet[np.ix_(y,x)],np.clip((d-65.)/145.,0,1))
    print("quiet",tag,round(float((quiet<.5).mean()),4),flush=True)
    return Image.fromarray((quiet*255).astype("uint8"))


def raster(tag):
    pieces = []
    underside = []
    for layer in ("Stone","Blend"):
        path = PRIVATE/(tag+"Materials")/(tag+layer+".glb")
        if not path.is_file():
            continue
        glb = Glb(path)
        for mesh in glb.doc["meshes"]:
            for part in mesh["primitives"]:
                mat = glb.doc["materials"][part["material"]]
                if mat.get("alphaMode","OPAQUE") != "OPAQUE" or re.search("sky|water|nodraw|hide|glass", mat["name"], re.I):
                    continue
                p = glb.array(part["attributes"]["POSITION"])[:, [0,2,1]] * 100
                ids = glb.array(part["indices"]) if "indices" in part else np.arange(len(p))
                triangles = ids.reshape(-1,3)
                pieces.append(p[triangles])
                # In the open BSP shell the highest polygon may be the
                # inside face of a vault. glTF +Y is the vertical axis.
                ny = glb.array(part["attributes"]["NORMAL"])[:,1]
                underside.append(ny[triangles].mean(axis=1) < -.15)
    tris = np.concatenate(pieces)
    underside = np.concatenate(underside)
    lo = tris.min(axis=(0,1)) - 150
    span = tris.max(axis=(0,1)) + 150 - lo
    tris = (tris - lo) / span * [SIZE,SIZE,254] - [.5,.5,-1]
    # Sample triangle bounding boxes at texel centres in bounded batches.
    # Both sides of a ceiling block the sky. Never interpolate across maps.
    a,b,c = tris.transpose(1,0,2)
    b,c = b-a,c-a
    det = b[:,0]*c[:,1]-b[:,1]*c[:,0]
    start = np.ceil(tris.min(axis=1)[:,:2]).astype(int)
    wh = np.floor(tris.max(axis=1)[:,:2]).astype(int)-start+1
    counts = np.where(abs(det)>.0001, wh.prod(axis=1), 0)
    ends = counts.cumsum()
    top = np.zeros((SIZE,SIZE), "f")
    ceiling = np.zeros_like(top)
    for first in range(0,ends[-1],250000):
        i = np.arange(first,min(first+250000,ends[-1]))
        t = ends.searchsorted(i, side="right")
        j = i-ends[t]+counts[t]
        x,y = start[t,0]+j%wh[t,0],start[t,1]+j//wh[t,0]
        u,v = x-a[t,0],y-a[t,1]
        s = (u*c[t,1]-v*c[t,0])/det[t]
        w = (v*b[t,0]-u*b[t,1])/det[t]
        ok = (s>=-1e-6)&(w>=-1e-6)&(s+w<=1.000001)
        z = a[t,2]+s*b[t,2]+w*c[t,2]
        np.maximum.at(top,(y[ok],x[ok]),z[ok])
        down = ok & underside[t]
        np.maximum.at(ceiling,(y[down],x[down]),z[down])
    # Water is a surface datum for piers: using the seabed loses the
    # waterline on a quay. Use only the exported local face polygons.
    water = Image.new("L",(SIZE,SIZE))
    draw = ImageDraw.Draw(water)
    for path in sorted((PRIVATE/(tag+"Water")).glob("faces_*.json")):
        if "beneath" in path.stem:
            continue
        for row in read(path):
            points = (np.array(row["polygon"])-ORIGIN)*[2.54,-2.54,2.54]
            grid = (points-lo)/span*[SIZE,SIZE,254]
            z = int(round(1+grid[:,2].mean()))
            if 1<=z<=255:
                draw.polygon([tuple(pt) for pt in grid[:,:2]],fill=z)
    waterline = np.asarray(water,"f")
    top = np.maximum(top,waterline)
    quiet = quiet_areas(tag,lo,span,top)
    img = Image.fromarray(top.round().astype("uint8"))
    img = img.filter(ImageFilter.MaxFilter(3)).filter(ImageFilter.MinFilter(3))
    # The outer edge of a step/roof has a drop on one side. A nearby higher
    # surface is also a likely source of a drip on the wall below it.
    cell = np.mean(span[:2])/SIZE
    reach = min(7,max(2,round(136/cell)))
    lip = img.filter(ImageFilter.MaxFilter(2*reach+1))
    near = img.filter(ImageFilter.MinFilter(3))
    drop = (np.asarray(img,"f")-np.asarray(near,"f"))*span[2]/254.
    shore = np.asarray(water.filter(ImageFilter.MaxFilter(5)),"f")
    above = abs(top-shore)*span[2]/254.
    damp = (shore>0)*np.clip((455.-above)/180.,0,1)
    edge = Image.fromarray((np.maximum(np.clip((drop-7.)/36.,0,1),.54*damp)*255).astype("uint8"))
    # R gates weather at the fragment (fully sheltered at dz >= 135 cm).
    # If the highest hit is a ceiling, there is no walkable surface above
    # it. Reserve the full transition plus half a texel of height rounding.
    # Keep real outdoor roofs, upper decks, lips and water lines intact.
    blocked = (ceiling > 0) & (ceiling == top)
    clearance = 150.*254./span[2] + .5
    exposure = np.where(blocked, np.maximum(np.asarray(img), ceiling+clearance), np.asarray(img))
    cover = Image.fromarray(exposure.clip(0,255).round().astype("uint8"))
    joint = Image.merge("RGBA",(cover,lip,edge,quiet))
    return joint, [*lo[:2],*(1/span[:2])], [lo[2]-span[2]/254, span[2]*255/254]


def instances(tag, shared, looks):
    local, slots = map_slots(tag)
    for (group,key),(raw,linked) in slots.items():
        if group not in (tag+"Stone",tag+"Blend"):
            continue
        if re.search("window|door|glass|facade|arch_|sign|banner|grate|painting|carpet",key,re.I):
            continue
        if linked:
            row = shared["MI_"+key]
            if row["class"] not in ("opaque","blend") or any(row.get(k) for k in ("scroll","flipbook","animated","cutoff")):
                continue
            spec = looks.get("MI_"+key) or {}
            rel = "SharedMats/MI_"+key
        elif (group,key) in local:
            name,spec,suffix = local[group,key]
            if suffix or spec.get("cutoff") is not None:
                continue
            rel = tag+"Look/Instances/"+name
        else:
            continue
        kind = KINDS.get(spec.get("kind"))
        # Round slates, rectangular slates and split wood have different pitches.
        if kind == 2:
            if "roofrecslate" in key or "sanctslate" in key:
                kind = 5
            elif "roofwood" in key:
                kind = 6
        if not kind:
            continue
        for path in ("/Game/JointLook/"+rel,"/Game/"+rel):
            if (CONTENT/asset_path(path)).is_file():
                yield path,kind
                break
        wall = f"/Game/{tag}Walls/Materials/W_"+key
        if (CONTENT/asset_path(wall)).is_file():
            yield wall,kind


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("work",type=Path)
    parser.add_argument("--all", action="store_true")
    args = parser.parse_args()
    OUT.mkdir(exist_ok=True)
    scan(args.work/"cc0"/ZIP)
    classes = read(ROOT/"Unreal/Config/LightLib/patterns.json")["classes"]
    shared = read(PRIVATE/"SharedMeta/materials.json")["assets"]
    looks = read(PRIVATE/"SharedMeta/look.json")
    atlas = Image.new("RGBA", (COLS*SIZE,ROWS*SIZE))
    plan = dict(instances={},textures={BASE+"T_MossScan":{},BASE+"T_MossCover":{}},masters={})
    profiles = {}
    if len(NAMES)>32:
        raise ValueError("Expand the exposure atlas first")
    for index,(name,tag) in enumerate(NAMES.items()):
        lighting = read(PRIVATE/(tag+"Lights")/"lib.json",{})
        family = lighting.get("class") if lighting.get("sky") else None
        if tag in ("L01","L02"):
            family = "ulica_dzien"
        elif not args.all:
            continue
        if family not in STRENGTH or family not in classes:
            continue
        rows = dict(instances(tag,shared,looks))
        print(index,name,family,len(rows),flush=True)
        if not rows:
            raise ValueError(name)
        img,rect,z = raster(tag)
        slot = len(profiles)
        if slot>=COLS*ROWS:
            raise ValueError("Too many outdoor maps")
        atlas.paste(img, (SIZE*(slot%COLS), SIZE*(slot//COLS)))
        profiles[str(index)] = dict(name=name,slot=slot,rect=list(map(float,rect)),
                                   data=[*map(float,z),STRENGTH[family],2500 if tag in ("L11A","L11B1") else 4800])
        plan["instances"].update(rows)
    atlas.save(OUT/"T_MossCover.png")
    save(OUT/"profiles.json",profiles)
    save(args.work/"plan.json",plan)
    backup(args.work,plan)


if __name__=="__main__":
    main()
