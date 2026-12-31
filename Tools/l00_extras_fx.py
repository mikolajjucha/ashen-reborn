"""Export the L00 effects which no other exporter draws (read by AshenFx.h).

Light rays (additive fx models), point_spotlight beams, mm_butterflies, the
tutorial glints, two env_sprite. Writes Private/L00Fx/{fx.json,Rays.glb,
textures/}. Positions are UE centimetres. Game data stays local.

  RB_HOST=<marked copy> RB_PBR=<dir> python3 Tools/l00_extras_fx.py
"""
from __future__ import annotations

import json
import math
import os
from pathlib import Path
import struct

import numpy as np
from PIL import Image

import actors
import l00_extras as extras
import mesh
import model

OUT = extras.PROJECT / "Private" / "L00Fx"
game = extras.game
# Beam strength per texture; the models' own vertex alpha is not exported.
RAYS = {"ray_of_light03_v": .10, "l08door01_cr2_beam": .02, "l08door01_cr2_corona": .012,
        "l05_beam_large": .016, "l05_pillars": .05, "l05_pillar_short": .05}


def texture(name, key, alpha=False):
    """Save one VTF. Additive ones keep colour*alpha on black."""
    params = mesh._vmt_params(name) or {}
    image, why = mesh._tex(params.get("$basetexture") or name)
    if image is None:
        raise SystemExit("brak tekstury %s: %s" % (name, why))
    pixels = np.asarray(image.convert("RGBA"), dtype=float)
    if not alpha:
        pixels[..., :3] *= pixels[..., 3:4] / 255.0
        pixels[..., 3] = 255.0
    Image.fromarray(pixels.round().astype(np.uint8)).save(OUT / "textures" / (key + ".png"))
    return key


def static_props():
    """(model, origin, angles) of the sprp lump, as actors.props() reads it."""
    g = mesh.lump(35)
    offset, length = struct.unpack_from("<ii", g, 16)
    sprp = mesh.b[offset:offset + length]
    count = struct.unpack_from("<i", sprp, 0)[0]
    names = [sprp[4 + 128 * i:132 + 128 * i].split(b"\0")[0].decode("latin1").lower().replace("\\", "/")
             for i in range(count)]
    p = 4 + 128 * count
    p += 4 + 2 * struct.unpack_from("<i", sprp, p)[0]
    total = struct.unpack_from("<i", sprp, p)[0]
    p += 4
    stride = (len(sprp) - p) // total
    for i in range(total):
        x, y, z, pitch, yaw, roll, kind = struct.unpack_from("<6fH", sprp, p + i * stride)
        yield names[kind], (x, y, z), (pitch, yaw, roll)


def clip_length(start, direction, length):
    """Distance to the first world surface along a beam (Source units)."""
    bsp = clip_length.bsp
    if clip_length.tris is None:
        tris = []
        for face in range(bsp.world):
            _, _, _, num, tid, _, _, _ = bsp.faces[face]
            if num >= 3 and not bsp.infos[tid][-2] & 0x86:
                tris.extend(bsp.triangles(face))
        clip_length.tris = np.array(tris)
    a, b, c = (clip_length.tris[:, i] for i in range(3))
    e1, e2 = b - a, c - a
    h = np.cross(direction, e2)
    det = np.einsum("ij,ij->i", e1, h)
    ok = np.abs(det) > 1e-6
    inv = np.where(ok, 1.0 / np.where(ok, det, 1), 0)
    s = start - a
    u = np.einsum("ij,ij->i", s, h) * inv
    q = np.cross(s, e1)
    v = (q @ direction) * inv
    t = np.einsum("ij,ij->i", e2, q) * inv
    hit = ok & (u >= 0) & (v >= 0) & (u + v <= 1) & (t > 16) & (t < length)
    return float(t[hit].min()) if hit.any() else float(length)


def vector(text):
    return [float(x) for x in str(text).split()]


def export():
    if not (Path(os.environ["RB_HOST"]).expanduser() / ".ashen-l00-sandbox").is_file():
        raise SystemExit("RB_HOST nie wskazuje oznaczonej lokalnej kopii")
    (OUT / "textures").mkdir(parents=True, exist_ok=True)
    clip_length.bsp, clip_length.tris = extras.Bsp(), None
    entities = extras.entities()

    # Additive fx models: five static props and one prop_dynamic.
    f = actors.init()
    f.j["asset"]["generator"] = "Ashen Reborn L00 fx (local RB_HOST)"
    plain = f.material("plain", None)
    meshes, rays, parts = {}, [], {}
    placed = [(m, o, a) for m, o, a in static_props() if m.startswith("models/fx/")]
    placed += [(e["model"].replace("\\", "/").lower(), vector(e["origin"]), vector(e.get("angles", "0 0 0")))
               for e in entities if e.get("classname") == "prop_dynamic"
               and e.get("model", "").replace("\\", "/").lower().startswith("models/fx/")]
    for path, origin, (pitch, yaw, roll) in placed:
        if path not in meshes:
            _, _, vertices, faces_by_skin, _ = model.data(path)
            meshes[path] = []
            for label, faces in faces_by_skin:
                key = "Ray_%02d" % len(parts)
                actors.new(f, key)
                f.part(mesh.gl(vertices[:, 4:7], (0, 0, 0)), vertices[:, 10:12], faces, plain)
                name = label.lower()
                folder = {"r": "generic/fx/", "l08d": "fx/l08_door/", "l05_": "fx/l05_pit/"}
                source = next(v for k, v in folder.items() if name.startswith(k)) + name
                if not mesh._vmt_params(source):
                    source = "models/" + source
                parts[key] = dict(mesh=key, texture=texture(source, name), strength=RAYS[name],
                                  scroll=0.0, mask="")
                if name == "l05_beam_large":
                    # $texture2: the mask which leaves only soft streaks.
                    parts[key].update(scroll=.5, mask=texture("fx/l05_pit/l07_ray_mask", "ray_mask"))
                meshes[path].append(key)
        for key in meshes[path]:
            rays.append(dict(mesh=key, pos=game(origin), rot=[-pitch, -yaw, roll]))
    glb = OUT / "Rays.glb"
    f.save(str(glb) + ".part")
    os.replace(str(glb) + ".part", glb)

    beams, moths, sprites = [], [], []
    for index, e in enumerate(entities):
        kind = e.get("classname")
        if kind == "point_spotlight" and int(e.get("spawnflags", 0)) & 1:
            origin = np.array(vector(e["origin"]))
            pitch, yaw, _ = (math.radians(a) for a in vector(e["angles"]))
            direction = np.array([math.cos(pitch) * math.cos(yaw), math.cos(pitch) * math.sin(yaw),
                                  -math.sin(pitch)])
            length = clip_length(origin, direction, float(e.get("spotlightlength", 500)))
            width = float(e.get("spotlightwidth", 50))
            beams.append(dict(id=index, start=game(origin), end=game(origin + direction * length),
                              width=width * 2.54,
                              color=[c / 255 for c in vector(e.get("rendercolor", "255 255 255"))]))
        elif kind == "mm_butterflies":
            # Skin picks effects/butterfly<N>_spr, counted from 0: 2 is the moth.
            bat = "bat" in e.get("SkinOverride", "")
            moths.append(dict(id=index, kind="bat" if bat else "moth", center=game(vector(e["origin"])),
                              radius=float(e.get("FlightRadius", 100)) * 2.54,
                              inner=float(e.get("InnerRadius", 20)) * 2.54,
                              speed=float(e.get("BaseSpeed", 30)) * 2.54,
                              count=int(e.get("Population", 5)),
                              size=float(e.get("Scale", 2)) * (4.0 if bat else 3.0),
                              reach=float(e.get("NoDrawDist", 1000)) * 2.54))
    shown = {parts_[0].lower() for e in entities for k, v in e.items() if k.startswith("On")
             for parts_ in [v.replace("\x1b", ",").split(",")]
             if len(parts_) > 1 and parts_[1] == "ShowSprite"}
    never = []
    for index, e in enumerate(entities):
        if e.get("classname") != "env_sprite":
            continue
        name, texture_name = e.get("targetname", ""), e.get("model", "").lower()
        position = game(vector(e["origin"]))
        if "glint" in texture_name:
            # A glint starts off; without a ShowSprite output it never appears.
            if int(e.get("spawnflags", 0)) & 1 or name.lower() in shown:
                sprites.append(dict(id=index, kind="glint", pos=position, size=42.0))
            else:
                never.append(dict(id=index, name=name, pos=vector(e["origin"])))
        elif name == "Key.sprite":
            sprites.append(dict(id=index, kind="key", pos=position, size=70.0))
        elif "light_glow03" in texture_name:
            sprites.append(dict(id=index, kind="glow", pos=position, size=150.0))

    texture("sprites/glow_test02", "beam")
    texture("fx/glint/glint", "glint")
    texture("sprites/blueflare1", "key")
    texture("sprites/light_glow03", "glow")
    texture("effects/butterfly3_spr", "moth", alpha=True)
    texture("effects/bat_spr", "bat", alpha=True)
    document = dict(version=1, parts=list(parts.values()), rays=rays, beams=beams,
                    moths=moths, sprites=sprites, never_shown=never)
    (OUT / "fx.json").write_text(json.dumps(document, indent=1))
    print("L00Fx rays=%d beams=%d moth_groups=%d moths=%d sprites=%d glints_never_shown=%d" %
          (len(rays), len(beams), len(moths), sum(m["count"] for m in moths), len(sprites), len(never)))
    for beam in beams:
        print("  beam %d length %.0f cm" % (beam["id"], math.dist(beam["start"], beam["end"])))


if __name__ == "__main__":
    export()
