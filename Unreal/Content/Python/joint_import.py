"""Install a reviewed, backed-up campaign plan into this UE project only."""
import hashlib
import json
import os
from pathlib import Path
import sys
import traceback

import unreal as u

sys.path.insert(0, str(Path(__file__).resolve().parent))
import shared_lib_import as shared
import map_look_mats_import as world

work = Path(os.environ["RB_JOINT_WORK"])
plan = json.loads((work / "plan.json").read_text())
ledger = json.loads((work / "rollback.json").read_text())
journal = work / "done.json"
done = json.loads(journal.read_text()) if journal.is_file() else {}
lib, edit = shared.lib, shared.edit
content = Path(__file__).resolve().parents[1]
if not set(ledger).issuperset(set().union(*plan.values())):
    raise RuntimeError("Backup does not cover import plan")


def file_of(asset):
    return content / (asset.removeprefix("/Game/") + ".uasset")


def signature(row):
    return hashlib.sha256(json.dumps(row,sort_keys=True).encode()).hexdigest()


def stamp(asset,row):
    st = file_of(asset).stat()
    return [signature(row),st.st_size,st.st_mtime_ns]


def ready(asset,row):
    return file_of(asset).is_file() and done.get(asset)==stamp(asset,row)


def checkpoint():
    tmp = journal.with_suffix(".tmp")
    tmp.write_text(json.dumps(done,sort_keys=True))
    tmp.replace(journal)


def load(path):
    item = lib.load_asset(path)
    if not item:
        raise RuntimeError("Missing "+path)
    return item


def import_maps():
    packing = u.TextureCompressionSettings
    rows = [(k,v) for k,v in plan["textures"].items() if not ready(k,v)]
    for start in range(0,len(rows),20):
        batch = rows[start:start+20]
        tasks = []
        for asset,spec in batch:
            if hashlib.sha256(Path(spec["file"]).read_bytes()).hexdigest()!=spec["digest"]:
                raise RuntimeError("Stale input "+asset)
            task = u.AssetImportTask()
            task.filename = spec["file"]
            task.destination_path,task.destination_name = asset.rsplit("/",1)
            task.automated = True
            task.replace_existing = True
            task.save = False
            tasks.append(task)
        shared.tools.import_asset_tasks(tasks)
        for (asset,spec),task in zip(batch,tasks):
            tex = load(asset)
            if not isinstance(tex,u.Texture2D) or not any(t==tex for t in task.get_objects()):
                raise RuntimeError("Texture import failed "+asset)
            normal = spec["kind"]=="N"
            tex.set_editor_property("srgb",False)
            tex.set_editor_property("compression_settings",packing.TC_NORMALMAP if normal else packing.TC_MASKS)
            tex.set_editor_property("flip_green_channel",normal)
            tex.set_editor_property("lod_group", u.TextureGroup.TEXTUREGROUP_WORLD_NORMAL_MAP if normal
                                    else u.TextureGroup.TEXTUREGROUP_WORLD)
            shared.save(tex)
            done[asset] = stamp(asset,spec)
        checkpoint()
        u.SystemLibrary.collect_garbage()
        shared.say("Joint textures",start+len(batch),"/",len(rows))


def world_master(path,kind):
    if lib.does_asset_exist(path):
        return load(path)
    _,tag,mode = kind.split(":")
    root = "/Game/"+tag+"Look/Textures/"
    world.tag = tag
    world.ROOT,name = path.rsplit("/",1)
    spec = json.loads((shared.base/(tag+"Look")/"spec.json").read_text())
    first = spec["materials"][0]
    sample = dict(D=world.original(first), N=load(root+first["texture"]+"_N"),
                  Mask=load(root+first["texture"]+"_M"))
    maps = dict(stone=load(root+"T_Detail_stone"),macro=load(root+"T_Macro"),floor=load(root+"T_Floor"))
    return world.master(name,mode=="masked",mode=="blend",sample,spec["floor"],maps)


def import_instances():
    masters = {}
    for path,kind in plan["masters"].items():
        if kind.startswith("world:"):
            mat = world_master(path,kind)
        else:
            mat = shared.master(kind,*shared.MASTERS[kind],
                load("/Engine/EngineResources/WhiteSquareTexture"),
                load("/Engine/EngineMaterials/DefaultNormal"),
                load("/Game/SharedTex/T_shared_macro"),joints=True)
        if mat.get_path_name().split(".")[0] != path:
            raise RuntimeError("Wrong joint master "+path)
        masters[path] = mat
        done[path] = stamp(path,kind)
        checkpoint()
    changed = 0
    for path,row in plan["instances"].items():
        if ready(path,row):
            continue
        inst = load(path) if lib.does_asset_exist(path) else lib.duplicate_asset(row["source"],path)
        if not inst:
            raise RuntimeError("Cannot create variant "+path)
        if "parent" in row:
            edit.set_material_instance_parent(inst,masters[row["parent"]])
        for key,source in row["textures"].items():
            tex = load(source)
            edit.set_material_instance_texture_parameter_value(inst,key,tex)
            if edit.get_material_instance_texture_parameter_value(inst,key)!=tex:
                raise RuntimeError("Missing texture binding "+path+" "+key)
        for key,value in row["scalars"].items():
            edit.set_material_instance_scalar_parameter_value(inst,key,float(value))
            if abs(edit.get_material_instance_scalar_parameter_value(inst,key)-value)>.001:
                raise RuntimeError("Missing scalar "+path+" "+key)
        shared.save(inst)
        done[path] = stamp(path,row)
        changed += 1
        if changed%25==0:
            checkpoint()
            u.SystemLibrary.collect_garbage()
            shared.say("Joint instances",changed)
    checkpoint()
    shared.say("Joint instances changed",changed)


try:
    import_maps()
    import_instances()
    index = shared.base / "JointHeight/instances.txt"
    tmp = index.with_suffix(".tmp")
    tmp.write_text("".join(row["source"]+"\n" for row in plan["instances"].values()))
    tmp.replace(index)
    shared.say("READY joints",len(plan["textures"]),len(plan["instances"]))
except Exception:
    shared.say(traceback.format_exc())
    raise
