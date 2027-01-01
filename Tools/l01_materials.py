"""Exact Source materials for RB_MAP (L01_A by default): world + static props.

Counterpart of Tools/l00_materials.py, but for the L01_A BSP chosen by
gameinfo.txt (Tools/chapter.py). Tools/mesh.py loads l00.bsp at import
time, so this script re-points mesh.b/model.b at the L01_A BSP right
after import and clears every material cache before resolving anything.
Writes only Private/L01Materials/; Private/L01_A is read, never written.
Water surfaces are reported as substitutes and tagged [woda] — they get
their own step later, exactly as in L00.

Run from the repo root:
  RB_HOST=<marked copy> RB_PBR=<pbr> python3 Tools/l01_materials.py
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / "Tools"))
from maps import NAME, TAG  # noqa: E402

OUT = PROJECT / "Private" / f"{TAG}Materials"


def fail(message):
    print("l01-materials:", message, flush=True)
    raise SystemExit(1)


def glb_doc(path):
    with path.open("rb") as stream:
        header = stream.read(20)
        if len(header) < 20 or header[:4] != b"glTF":
            fail(f"{path} is not a GLB")
        size = int.from_bytes(header[12:16], "little")
        return json.loads(stream.read(size))


def main():
    host = Path(os.environ.get("RB_HOST", "")).expanduser()
    if not (host / ".ashen-l00-sandbox").is_file():
        fail("RB_HOST nie wskazuje oznaczonej lokalnej kopii (brak .ashen-l00-sandbox)")
    os.environ.setdefault("RB_HOST", str(host.resolve()))

    import chapter  # wybiera BSP L01_A wg gameinfo.txt; importuje mesh (l00.bsp)
    import mesh
    import model

    chosen, _alt = chapter.select_maps(chapter.ROOT / "mm/gameinfo.txt")
    raw = chosen.read_bytes()
    sha = hashlib.sha256(raw).hexdigest()
    manifest_l01 = json.loads((chapter.OUT / "manifest.json").read_text())
    if manifest_l01.get("source_sha256") != sha:
        fail(f"BSP {NAME} rozni sie od manifestu Private/{NAME} (sha256)")
    # Obejscie mapy wpisanej w mesh.py: podmien BSP i wyczysc wszystkie cache.
    mesh.b = model.b = raw
    mesh._pakcache = (None, {})
    mesh._loosefiles = None
    mesh._readmatcache, mesh._problems = {}, {}
    mesh._vmtcache, mesh._paircache, mesh._vtfcache = {}, {}, {}

    OUT.mkdir(parents=True, exist_ok=True)
    world_stats = mesh.world(output=str(OUT / f"{TAG}Stone.glb"), prefix=NAME + "_",
                             manifest=str(OUT / "world.json"), resolve_materials=True)
    # mesh._blend_file zapisuje nosnik drugiej tekstury terenu jako
    # L00Blend.glb takze dla L01; zmien nazwe na wlasciwa mape.
    blend_glb = OUT / "L00Blend.glb"
    if blend_glb.is_file():
        blend_glb.replace(OUT / f"{TAG}Blend.glb")

    # Propy statyczne: te same zrodlo i nazwy co chapter_props, ale dokladne
    # materialy przez actors.dress zamiast samych substratow.
    import actors
    import chapter_props
    source = chapter_props.read_props()  # ustawia mesh.b/model.b na ten sam BSP
    if hashlib.sha256(mesh.b).hexdigest() != sha:
        fail("chapter_props czyta inny BSP niz swiat")
    paths = json.loads((chapter.OUT / "props.json").read_text())["paths"]
    f = actors.init()
    f.j["asset"]["generator"] = f"Ashen Reborn {NAME} exact materials (local RB_HOST)"
    cache, substitutes, skipped = {}, [], {}
    selfillum_fixed = []
    built = set()
    for name, _pos, _ang in source:
        if name.startswith("models/fx/"):
            skipped[name] = skipped.get(name, 0) + 1
            continue
        if os.environ.get("RB_SHARED"):
            import shared_skip
            if shared_skip.model(name):
                continue
        if name not in built:
            _hdr, _bones, vertices, parts, dirs = model.data(name)
            actors.new(f, paths[name])
            xyz = mesh.gl(vertices[:, 4:7], (0, 0, 0))
            for label, faces in parts:
                material, why = actors.dress(f, label, dirs, name, cache, f"{TAG}Prop_")
                if why:
                    substitutes.append(dict(name=label, model=name,
                                            substitute=mesh.matkey(label + " " + name),
                                            triangles=len(faces), reason=why))
                # Source $selfillum: albedo w masce alfa swieci bez oswietlenia.
                # bake gubi alfe, wiec bez tego UE swieci cala tekstura swiatlem.
                pair = actors.original(label, dirs)
                params = {}
                for d in dirs:
                    params = mesh._vmt_params(
                        mesh._cleanpath(d.replace("\\", "/").strip("/") + "/" + label)) or {}
                    if params:
                        break
                if pair is not None and mesh._switch(params, "$selfillum"):
                    base = pair[0].convert("RGBA")
                    from PIL import Image
                    emissive = Image.new("RGB", base.size, (0, 0, 0))
                    emissive.paste(base.convert("RGB"), mask=base.getchannel("A"))
                    mat = f.j["materials"][material]
                    mat["emissiveTexture"] = dict(index=f.texture(
                        mat["name"] + "_E", mesh.enc(emissive)))
                    mat["emissiveFactor"] = [1.0, 1.0, 1.0]
                    selfillum_fixed.append(dict(model=name, name=label))
                f.part(xyz, vertices[:, 10:12], faces, material)
            built.add(name)
    f.keep_names = True
    if f.j["meshes"]:
        f.save(str(OUT / f"{TAG}Details.glb"))
    else:
        (OUT / f"{TAG}Details.glb").unlink(missing_ok=True)

    # Kontrola pochodzenia: nazwy siatek musza byc identyczne z eksportem L01_A.
    stone_names = [n["name"] for n in glb_doc(OUT / f"{TAG}Stone.glb").get("nodes", [])
                   if n.get("mesh") is not None]
    detail_names = [n["name"] for n in glb_doc(OUT / f"{TAG}Details.glb").get("nodes", [])
                    if n.get("mesh") is not None] if f.j["meshes"] else []
    index_names = [n["name"] for n in glb_doc(chapter.OUT / f"assets/{TAG}Stone.glb")["nodes"]]
    if set(stone_names) != set(index_names) or len(stone_names) != len(index_names):
        fail(f"Nazwy sektorow swiata nie zgadzaja sie z Private/{NAME}: "
             f"{sorted(set(stone_names) ^ set(index_names))[:4]}")
    shared = json.loads((chapter.OUT / "props.json").read_text()).get("shared", {})
    if set(detail_names) != set(paths.values()) - set(shared):
        fail(f"Nazwy detali nie zgadzaja sie z Private/{NAME}/props.json")

    world_subs = world_stats.pop("substitutes")
    notes = world_stats.pop("notes")
    blends = world_stats.pop("blends")
    for row in world_subs:
        if "water" in row["name"]:
            row["reason"] += " [woda — osobny etap]"
    report = dict(
        map=NAME, source_bsp=str(chosen.relative_to(chapter.ROOT)),
        source_sha256=sha,
        world=dict(faces=world_stats["stats"].get("faces", 0),
                   materials_used=len(world_stats["materials"]),
                   exact=len(world_stats["materials"]) - len({r["name"] for r in world_subs}),
                   substitutes=world_subs, notes=notes),
        details=dict(models=len(built), parts_substitute=substitutes,
                     selfillum_fixed=selfillum_fixed,
                     skipped_fx=skipped),
        blends=blends)
    (OUT / "substitutes.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=1) + "\n")
    lines = [f"{NAME} swiat: {report['world']['faces']} scian, "
             f"{report['world']['materials_used']} materialow, "
             f"{report['world']['exact']} dokladnych, "
             f"{len(world_subs)} zastepczych", "",
             "SWIAT: sciany | material | zamiennik | powod"]
    lines += [f"{r['faces']:6} | {r['name']} | {r['substitute']} | {r['reason']}" for r in world_subs]
    lines += ["", f"DETALE: {len(built)} modeli, {len(substitutes)} czesci zastepczych",
              "sztuki trojkatow | model | material | powod"]
    lines += [f"{r['triangles']:6} | {r['model']} | {r['name']} | {r['reason']}" for r in substitutes]
    (OUT / "substitutes.txt").write_text("\n".join(lines) + "\n")
    (OUT / "manifest.json").write_text(json.dumps(dict(
        map=NAME, source_bsp=report["source_bsp"], source_sha256=sha,
        stone_meshes=len(stone_names), detail_meshes=len(detail_names),
        world=world_stats, blends=blends), ensure_ascii=False, indent=1) + "\n")
    print(f"{TAG}Materials swiat scian={report['world']['faces']} "
          f"materialy={report['world']['materials_used']} dokladne={report['world']['exact']} "
          f"zastepcze={len(world_subs)} detale modeli={len(built)} "
          f"czesci-zastepcze={len(substitutes)} sektory={len(stone_names)}")


if __name__ == "__main__":
    main()
