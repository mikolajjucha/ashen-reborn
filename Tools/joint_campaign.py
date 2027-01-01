"""Plan the reviewed campaign import. No changes to the game or to GLB files.

The approval file contains fingerprints of reviewed thumbnails, not a blanket
class rule. A changed drawing or unfamiliar texture stays on its existing look.
Only use --restore with the exact work directory of the original import.
"""
import argparse
import collections
import hashlib
import json
import re
import shutil
import struct
from pathlib import Path

from PIL import Image, ImageChops

ROOT = Path(__file__).resolve().parents[1]
PRIVATE = ROOT / "Private"
CONTENT = ROOT / "Unreal/Content"
NAMES = dict(re.findall(r'ASHEN_MAP\("(\w+)",\s*"(\w+)"', (ROOT / "Bridge/maps.h").read_text()))
MASTERS = {"solid": "M_Shared", "masked": "M_Shared_Masked", "blend": "M_Shared_Blend"}


def read(path, default=None):
    return json.loads(path.read_text()) if path.is_file() else default


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True))
    tmp.replace(path)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def asset_path(asset):
    if not re.fullmatch(r"/Game/[A-Za-z0-9_/]+", asset):
        raise ValueError(asset)
    return Path(asset[6:] + ".uasset")


def backup(work, plan):
    """Snapshot only packages the plan can write. Keep the first snapshot."""
    ledger = read(work / "rollback.json", {})
    for path in sorted(plan["textures"].keys() | plan["instances"].keys() | set(plan["masters"])):
        if path in ledger:
            continue
        rel = asset_path(path)
        before = work / "original" / rel
        if not (CONTENT / rel).is_file():
            ledger[path] = None
            continue
        before.parent.mkdir(exist_ok=True, parents=True)
        shutil.copy2(CONTENT / rel, before)
        ledger[path] = digest(before)
    save(work / "rollback.json", ledger)


def restore(work):
    ledger = read(work / "rollback.json")
    if not ledger:
        raise ValueError("Missing import backup")
    for path, old in ledger.items():
        rel = asset_path(path)
        if old and digest(work / "original" / rel) != old:
            raise ValueError("Damaged backup: " + path)
    for path, old in ledger.items():
        rel = asset_path(path)
        if old:
            shutil.copy2(work / "original" / rel, CONTENT / rel)
        elif path.startswith("/Game/JointLook/") or path in ("/Game/SharedMats/"+m+"_Joint" for m in MASTERS.values()):
            (CONTENT / rel).unlink(missing_ok=True)
    (work / "done.json").unlink(missing_ok=True)
    (PRIVATE/"JointHeight/instances.txt").unlink(missing_ok=True)


def map_slots(tag):
    rows = (read(PRIVATE/(tag+"Look")/"spec.json", {}) or {}).get("materials", [])
    local = {(s["group"],s["texture"]):(r["name"],s,suffix)
             for r in rows for suffix,s in (("",r),("2",r.get("second"))) if s}
    slots = {}
    for path in [*sorted((PRIVATE/(tag+"Materials")).glob("*.glb")), PRIVATE/(tag+"Entities")/"Entities.glb"]:
        if not path.is_file():
            continue
        with path.open("rb") as f:
            length = struct.unpack_from("<I", f.read(20), 12)[0]
            doc = json.loads(f.read(length))
        for m in doc.get("materials", []):
            key = re.sub("^MI?_","",m["name"])
            slots[path.stem,key] = (m["name"], "baseColorTexture" not in m.get("pbrMetallicRoughness",{}))
    return local, slots


def facades(directory):
    known = read(directory/"Tools/facade_masks.json", {})
    protected = set(known.get("shapes", {}))
    for path in (directory/"Private").glob("*Facades/spec.json"):
        protected.update(read(path).get("kits",{}))
    return protected


def prepare(work, config, facade_root):
    shared = read(PRIVATE/"SharedMeta/materials.json")["assets"]
    looks = read(PRIVATE/"SharedMeta/look.json")
    obj = PRIVATE/"ObjLook"
    objects = {row["name"]:row for row in read(obj/"spec.json",{}).get("materials",[])}
    table = read(obj/"table.json",{}).get("objects",{})
    protected = facades(facade_root) | set(config["facades"])
    plan = dict(textures={},instances={},masters={})
    choices, sources = {}, {}
    pool = work/"stage"
    pool.mkdir(exist_ok=True)
    accepted = set(config["approved"])

    def texture(pic, channel):
        checksum = digest(pic)
        asset = f"/Game/JointLook/Textures/T_J{checksum[:20]}_{channel}"
        file = pool/(asset.rsplit("/",1)[1]+".png")
        if not file.exists() or digest(file) != checksum:
            tmp = file.with_suffix(".tmp")
            shutil.copyfile(pic,tmp)
            tmp.replace(file)
        previous = plan["textures"].setdefault(asset,dict(file=str(file.resolve()),digest=checksum,kind=channel))
        if previous["digest"] != checksum:
            raise ValueError("Ambiguous texture "+asset)
        return asset

    for tag in NAMES.values():
        local, slots = map_slots(tag)
        folder = work/"candidates"/tag
        for path in sorted(folder.rglob("*.json")):
            key = path.stem
            name = path.relative_to(work/"candidates").with_suffix("").as_posix()
            group = path.relative_to(folder).parts[0]
            raw, linked = slots[group,key]
            info = read(path)
            tile = digest(path.with_name(key+"_review.jpg"))[:16]
            choices[name] = dict(review=tile,kind=info["kind"],result="keep")
            if tile not in accepted or info["kind"] == "plain" or info["fallback_normal"]:
                continue
            if re.search(r"window|arch_|_arch|timbering|doorenclosure",key,re.I):
                continue
            family = "local"
            suffix = ""
            shared_kind = None
            object_path = ("/Game/SharedMats/MI_"+key if linked else
                           f"/Game/{tag}Entities/Entities/Materials/{raw}")
            if group=="Entities" and object_path in table:
                family = "object"
                instance = table[object_path]
                if instance not in objects or path.parent.name=="Layer2":
                    continue
                spec = objects[instance]
                inst = "/Game/ObjLook/Instances/"+instance
                canonical = instance.removeprefix("MI_")
            elif linked:
                family = "shared"
                row = shared["MI_"+key]
                if row["class"] not in ("opaque","masked","blend") or row.get("scroll") or row.get("flipbook") or row.get("animated"):
                    continue
                spec = looks.get("MI_"+key)
                if path.parent.name=="Layer2":
                    suffix = "2"
                    spec = (spec or {}).get("second")
                if not spec:
                    continue
                shared_kind = ("blend" if row["class"]=="blend" and "D2" in row["textures"] else
                               "masked" if row["class"]=="masked" or row.get("cutoff") is not None else "solid")
                inst = "/Game/SharedMats/MI_"+key
                canonical = key
            elif (group,key) in local:
                instance,spec,suffix = local[group,key]
                inst = f"/Game/{tag}Look/Instances/"+instance
                canonical = key.removesuffix("_B")
                if tag == "L00":
                    family = "legacy"
            else:
                continue
            canonical = re.sub(r"_xm?\d+_m?\d+$", "", canonical)
            if (re.search(r"window|arch_|_arch|facade|doorenclosure",canonical,re.I)
                    or canonical in protected and canonical != "generic_l01_l01_stonewall01"):
                choices[name]["why"]="facade"
                continue
            if not (CONTENT / asset_path(inst)).is_file() or spec.get("cutoff") is not None:
                continue
            if not info["template"] and family != "object":
                continue
            if spec.get("kind") in ("metal","earth","prop") or spec.get("depth",3) <= 0:
                continue
            source = (inst,suffix)
            if source in sources:
                choices[name].update(choices[sources[source]])
                choices[name]["alias"]=sources[source]
                continue
            m = path.with_name(key+"_M.png")
            n = path.with_name(key+"_N.png")
            # Unpacked GLB entities use the object agent's roughness and
            # wetness. Never install a generic placeholder mask on a prop.
            if family=="object":
                template = (obj if spec["own"] else PRIVATE)/"SharedLook/textures"/(spec["mask"]+".png")
                if not template.is_file():
                    continue
                with Image.open(template) as img:
                    r,g,b,_ = img.convert("RGBA").split()
                with Image.open(m) as img:
                    contact,_,_,height = img.convert("RGBA").resize(r.size,Image.Resampling.BOX).split()
                m = pool/("Obj_"+instance+"_M.png")
                Image.merge("RGBA",(ImageChops.lighter(r,contact),g,b,height)).save(m,compress_level=2)
            legacy = family=="legacy"
            pictures = {"Mask"+suffix:texture(m,"M"), "N"+suffix:texture(n,"N")}
            mild = info["kind"] in ("weathered","architecture")
            depth = info["depth"]
            if family=="object":
                depth = min(depth, float(spec["depth"]))
            if canonical in protected:
                # The manual stonewall01 mask models only the small joints.
                depth = min(1.5,depth)
            with Image.open(m) as img:
                mean = sum(i*v for i,v in enumerate(img.getchannel("R").histogram()))/(255*img.width*img.height)
            numbers={}
            if not legacy:
                numbers["Depth"+suffix]=depth
                numbers["Gain"+suffix]=1/(1-.45*spec["ao"]*mean)
            else:
                numbers["Strength"]=1.
            target = plan["instances"].setdefault(inst,dict(textures={},scalars={}))
            if shared_kind:
                master = "/Game/SharedMats/"+MASTERS[shared_kind]+"_Joint"
                plan["masters"][master]=shared_kind
                target["parent"]=master
                pictures["Height"+suffix]=pictures["Mask"+suffix]
                numbers.update({"SizeU"+suffix:spec["size"][0], "SizeV"+suffix:spec["size"][1],
                                "UseMask"+suffix:1., "AO"+suffix:spec["ao"]})
            target["textures"].update(pictures)
            target["scalars"].update(numbers)
            choices[name].update(result="mild" if mild else "good",target=inst,slot=suffix)
            sources[source]=name
        # Reuse the stock Look textures and floor atlas. Instances that only
        # gain close-up grain keep all their original masks and POM settings.
        if tag in ("L00","L02"):
            continue
        look = PRIVATE/(tag+"Look")
        for row in read(look/"spec.json",{}).get("materials",[]):
            inst = f"/Game/{tag}Look/Instances/"+row["name"]
            if not (CONTENT/asset_path(inst)).is_file():
                continue
            with Image.open(look/"textures"/(row["texture"]+"_N.png")) as img:
                texels = img.width*img.height
            mode = "blend" if row["second"] else "masked" if row["cutoff"] is not None else "solid"
            master = f"/Game/JointLook/{tag}Look/M_Joint_{mode}"
            plan["masters"][master] = "world:"+tag+":"+mode
            item = plan["instances"].setdefault(inst,dict(textures={},scalars={}))
            item["parent"] = master
            item["scalars"]["Texels"] = texels
    def variant(path):
        return "/Game/JointLook/"+path[6:]
    for entry in choices.values():
        if "target" in entry:
            entry["target"] = variant(entry["target"])
    plan["instances"] = {variant(src):dict(row,source=src) for src,row in plan["instances"].items()}
    save(work/"choices.json",choices)
    save(work/"plan.json",plan)
    print("Occurrences",collections.Counter(c["result"] for c in choices.values()),"unique slots",len(sources))
    print("Packages",{k:len(v) for k,v in plan.items()})
    return plan


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work",required=True,type=Path)
    parser.add_argument("--facades",default=ROOT,type=Path)
    parser.add_argument("--restore",action="store_true")
    parser.add_argument("--plan-only",action="store_true")
    args=parser.parse_args()
    if args.restore:
        restore(args.work)
    else:
        plan=prepare(args.work,read(PRIVATE/"JointHeight/campaign.json"),args.facades)
        if not args.plan_only:
            backup(args.work,plan)
