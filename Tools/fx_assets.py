"""Meshes and textures of light shafts and sprites (map_fx.py).

What the shared library has (the manifest of mapy-wspolne) is only referred to;
the rest is written once for all maps to Private/FxShared and never removed.
"""
from __future__ import annotations

import json
import os
import struct
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SHARED = ROOT / "Private" / "FxShared"
SHAFTS = "models/fx/ray_of_lux/"

import actors
import codec
import fire_export
import mesh
import model
from maps import MAP


def manifest():
    path = os.environ.get("RB_SHARED")
    if not path:
        for path in (ROOT / "Private/SharedMeta/manifest.json",
                     ROOT.parents[1] / "mapy-wspolne/tree/Private/SharedMeta/manifest.json"):
            if Path(path).is_file():
                break
    return json.loads(Path(path).read_text()) if Path(path).is_file() else {}


def static_props(data):
    """(model, origin, angles, skin, fade min, fade max) of lump 35, this game's layout."""
    at = struct.unpack_from("<i", data, 8 + 35 * 16)[0]
    count = struct.unpack_from("<i", data, at)[0]
    for index in range(count):  # 20 byte entries after an extra int
        ident, _flags, _version, offset, _length = struct.unpack_from("<4sHHii", data, at + 8 + index * 20)
        if ident == b"prps":
            break
    else:
        return
    names = [data[offset + 4 + 128 * i:offset + 132 + 128 * i].split(b"\0")[0].decode("latin1").lower()
             .replace("\\", "/") for i in range(struct.unpack_from("<i", data, offset)[0])]
    at = offset + 4 + 128 * len(names)
    at += 4 + 2 * struct.unpack_from("<i", data, at)[0]
    for index in range(struct.unpack_from("<i", data, at)[0]):
        record = at + 4 + index * 136
        values = struct.unpack_from("<6fH", data, record)
        skin, low, high = struct.unpack_from("<iff", data, record + 32)
        yield names[values[6]], list(values[:3]), list(values[3:6]), skin, low, high


def save_image(image, name):
    path = SHARED / "textures" / name
    if not path.is_file():
        path.parent.mkdir(parents=True, exist_ok=True)
        part = path.with_suffix(".part")
        image.save(part, "PNG")
        os.replace(part, path)
    return "FxShared/textures/" + name


def slug(path):
    return path.replace("/", "_")


class Assets:
    def __init__(self, data):
        mesh.b = model.b = data
        library = manifest()
        self.materials = {**library.get("materials", {}), **library.get("overrides", {}).get(MAP, {})}
        self.models = library.get("models", {})
        self.assets = library.get("assets", {})
        self.used = dict(meshes={}, materials={})

    def material(self, path):
        """Key in fx_assets.materials of the material ``path``, or None."""
        known = self.used["materials"]
        if path in known:
            return path
        params = mesh._vmt_params(path)
        if params is None:
            return None
        row = dict(params={k: v for k, v in params.items() if k.startswith("$") and isinstance(v, str)},
                   proxies=params.get("proxies", {}))
        base = mesh._cleanpath(params.get("$basetexture"))
        raw = mesh._material_file(base + ".vtf") if base else None
        if raw:
            row["pixels"] = list(codec.info(raw)[:2])
        name = self.materials.get(path)
        if name:
            entry = self.assets.get(name, {})
            row.update(asset="/Game/SharedMats/%s.%s" % (name, name), blend=entry.get("blend"),
                       **({"flipbook": entry["flipbook"]} if "flipbook" in entry else {}))
        else:
            if not raw:
                return None
            frames = struct.unpack_from("<H", raw, 24)[0]
            if frames > 1:
                sheet = SHARED / "textures" / (slug(base) + ".png")
                sheet.parent.mkdir(parents=True, exist_ok=True)
                made = fire_export.atlas(fire_export.read_frames(mesh, codec, base), sheet)
                row.update(texture="FxShared/textures/" + sheet.name, **made)
            else:
                image, why = mesh._tex(base)
                if image is None:
                    print("brak-poz materiał %s %s" % (path, why))
                    return None
                row["texture"] = save_image(image.convert("RGBA"), slug(base) + ".png")
            mask = mesh._cleanpath(params.get("$separatealphatexture"))
            if mask:
                image, why = mesh._tex(mask)
                if image is not None:
                    row["alpha_texture"] = save_image(image.convert("RGBA"), slug(mask) + ".png")
            row["blend"] = "additive" if mesh._switch(params, "$additive") else "translucent"
        known[path] = row
        return path

    def sprite(self, value):
        path = mesh._cleanpath(value.removesuffix(".spr"))
        return self.material(path) if path else None

    def shaft(self, path):
        """Key in fx_assets.meshes of a light shaft model."""
        known = self.used["meshes"]
        if path in known:
            return path
        _, _, vertices, parts, dirs = model.data(path)
        sections = []
        for label, _faces in parts:
            for folder in dirs:
                found = mesh._cleanpath(folder.replace("\\", "/").strip("/") + "/" + label)
                if found and self.material(found):
                    break
            else:
                found = None
                print("brak-poz materiał %s:%s brak VMT" % (path, label))
            sections.append(found)
        name = self.models.get(path)
        if name:
            known[path] = dict(asset="/Game/SharedProps/%s.%s" % (name, name), materials=sections)
            return path
        stem = "Shaft_" + Path(path).stem
        target = SHARED / "meshes" / (stem + ".glb")
        if not target.is_file():
            out = actors.init()
            out.j["asset"]["generator"] = "Ashen Reborn light shafts (local RB_HOST)"
            actors.new(out, stem)
            for (label, faces), _section in zip(parts, sections):
                index = out.material(label, None)
                out.part(mesh.gl(vertices[:, 4:7], (0, 0, 0)), vertices[:, 10:12], faces, index)
            out.keep_names = True
            target.parent.mkdir(parents=True, exist_ok=True)
            part = target.with_name(stem + ".part")
            out.save(str(part))
            os.replace(part, target)
        known[path] = dict(glb="FxShared/meshes/" + stem + ".glb", materials=sections)
        return path
