"""Effects of RB_MAP that no other exporter writes: Private/<TAG>Fx/fx.json.

"beams" (point_spotlight) and "sprites" (env_lightglow) are the fields
AshenFx.h already reads from L00Fx/fx.json; the materials are the imported
/Game/L00Fx ones. The other lists are data only, UE has no reader for them yet.
Positions and sizes are UE centimetres, as in L00Fx. Game data stays local.
"""
from __future__ import annotations

import json
import math
import os
import re
import struct
from pathlib import Path

import numpy as np

import chapter
import entlump
import fx_assets
from maps import MAP, TAG

OUT = Path(__file__).resolve().parents[1] / "Private" / (TAG + "Fx")


def numbers(entity, key, default="0 0 0"):
    return [float(x) for x in str(entity.get(key, default)).split()]


def number(entity, key, default=0.0):
    try:
        return float(entity.get(key, default))
    except ValueError:
        return float(default)


def game(p):
    """Source position to UE centimetres (Ashen02.cpp Game())."""
    return [round((p[0] - 1408.0) * 2.54, 2), round((320.0 - p[1]) * 2.54, 2), round((p[2] + 416.0) * 2.54, 2)]


def direction(angles):
    pitch, yaw = (math.radians(a) for a in angles[:2])
    return [math.cos(pitch) * math.cos(yaw), math.cos(pitch) * math.sin(yaw), -math.sin(pitch)]


def colour(entity, key="rendercolor"):
    return [round(c / 255, 4) for c in numbers(entity, key, "255 255 255")[:3]]


class World:
    """World faces (no displacements) and brush model bounds of the BSP."""

    def __init__(self, data):
        def lump(i):
            at, size = struct.unpack_from("<ii", data, 8 + i * 16)
            return data[at:at + size]

        self.models = lump(14)
        points = np.frombuffer(lump(3), "<f4").reshape(-1, 3)
        edges = np.frombuffer(lump(12), "<u2").reshape(-1, 2)
        loop = np.frombuffer(lump(13), "<i4")
        faces, infos = lump(7), lump(6)
        first, count = struct.unpack_from("<2i", self.models, 44)  # model 0: firstface, numfaces
        tris = []
        for face in range(first, first + count):
            start, num, info = struct.unpack_from("<ihh", faces, face * 56 + 4)
            if num < 3 or struct.unpack_from("<i", infos, info * 96 + 88)[0] & 0x86:
                continue
            ring = [points[edges[s][0] if s >= 0 else edges[-s][1]] for s in loop[start:start + num]]
            tris += [(ring[0], ring[i], ring[i + 1]) for i in range(1, num - 1)]
        self.tris = np.array(tris, dtype=float).reshape(-1, 3, 3)

    def clip(self, start, way, length):
        """Distance to the first world surface along a beam (Source units)."""
        if not len(self.tris):
            return length
        a, b, c = (self.tris[:, i] for i in range(3))
        e1, e2 = b - a, c - a
        h = np.cross(way, e2)
        det = np.einsum("ij,ij->i", e1, h)
        ok = np.abs(det) > 1e-6
        inv = np.where(ok, 1.0 / np.where(ok, det, 1), 0)
        s = start - a
        u = np.einsum("ij,ij->i", s, h) * inv
        q = np.cross(s, e1)
        v = (q @ way) * inv
        t = np.einsum("ij,ij->i", e2, q) * inv
        hit = ok & (u >= 0) & (v >= 0) & (u + v <= 1) & (t > 16) & (t < length)
        return float(t[hit].min()) if hit.any() else length

    def box(self, entity):
        """(centre, half size) in UE centimetres of a brush entity."""
        index = int(entity["model"][1:])
        bounds = struct.unpack_from("<6f", self.models, index * 52)
        low, high = np.array(bounds[:3]), np.array(bounds[3:])
        centre = (low + high) / 2 + numbers(entity, "origin")
        return game(centre), [round(float(v), 2) for v in (high - low) / 2 * 2.54]


def looks(e):
    """The render keys shared by env_sprite and prop_dynamic."""
    return dict(color=colour(e), alpha=round(number(e, "renderamt", 255) / 255, 4),
                rendermode=int(number(e, "rendermode")), renderfx=int(number(e, "renderfx")))


def sprites_of(entities, assets):
    rows = []
    for index, e in enumerate(entities):
        if e.get("classname") != "env_sprite":
            continue
        name = e.get("targetname", "")
        sprite = assets.sprite(e.get("model", ""))
        if not sprite:
            print("brak-poz encja env_sprite:%s brak materiału" % e.get("model", "?"))
            continue
        rows.append(dict(id=index, hammer=e.get("id", ""), name=name, sprite=sprite,
                         pos=game(numbers(e, "origin")), scale=number(e, "scale", 1.0),
                         framerate=number(e, "framerate"), glow_proxy=number(e, "GlowProxySize", 2.0),
                         parent=e.get("parentname", ""), spawnflags=int(number(e, "spawnflags")),
                         # CSprite: a named sprite without "Start On" waits for an input.
                         enabled=not name or bool(int(number(e, "spawnflags")) & 1),
                         in_fire=any(x in sprite for x in ("glow09", "glow_torch")), **looks(e)))
    return rows


def shafts_of(data, entities, assets):
    """models/fx/ray_of_lux: static props (lump 35) and prop_dynamic entities."""
    rows = []

    def add(model, origin, angles, **rest):
        mesh_key = assets.shaft(model)
        pitch, yaw, roll = angles
        rows.append(dict(model=mesh_key, pos=game(origin), rot=[-pitch, -yaw, roll], angles=angles, **rest))

    for index, (model, origin, angles, skin, fade_min, fade_max) in enumerate(fx_assets.static_props(data)):
        if model.startswith(fx_assets.SHAFTS):
            add(model, origin, angles, source="static", id=index, hammer="", name="", skin=skin, scale=1.0,
                color=[1.0, 1.0, 1.0], alpha=1.0, rendermode=0, renderfx=0, enabled=True,
                fade_min=fade_min * 2.54, fade_max=fade_max * 2.54, parent="")
    for index, e in enumerate(entities):
        model = e.get("model", "").replace("\\", "/").lower()
        if e.get("classname", "").startswith("prop_") and model.startswith(fx_assets.SHAFTS):
            add(model, numbers(e, "origin"), numbers(e, "angles"), source="entity", id=index,
                hammer=e.get("id", ""), name=e.get("targetname", ""), skin=int(number(e, "skin")),
                scale=number(e, "modelscale", 1.0), enabled=number(e, "StartDisabled") == 0,
                fade_min=number(e, "fademindist", -1) * 2.54, fade_max=number(e, "fademaxdist") * 2.54,
                parent=e.get("parentname", ""), **looks(e))
    return rows


def export():
    chosen, _alt = chapter.select_maps(chapter.ROOT / "mm/gameinfo.txt")
    data = chosen.read_bytes()
    world = World(data)
    text = entlump.text(data, MAP).decode("latin1")
    entities = [dict(re.findall(r'"([^"]*)"\s*"([^"]*)"', block)) for block in re.findall(r"\{([^{}]*)\}", text)]
    out = {key: [] for key in ("beams", "beams_off", "sprites", "moths", "suns", "embers", "steam",
                               "motes", "smoke_volumes", "precipitation", "bubbles")}
    for index, e in enumerate(entities):
        kind, name = e.get("classname"), e.get("targetname", "")
        common = dict(id=index, hammer=e.get("id", ""), name=name)
        if kind == "point_spotlight":
            origin, way = np.array(numbers(e, "origin")), np.array(direction(numbers(e, "angles")))
            length = world.clip(origin, way, number(e, "spotlightlength", 500))
            row = dict(common, start=game(origin), end=game(origin + way * length),
                       width=number(e, "spotlightwidth", 50) * 2.54, color=colour(e), parent=e.get("parentname", ""))
            out["beams" if int(number(e, "spawnflags")) & 1 else "beams_off"].append(row)
        elif kind == "env_lightglow":
            out["sprites"].append(dict(common, kind="glow", pos=game(numbers(e, "origin")),
                                       size=number(e, "HorizontalGlowSize", 30) * 2.54, color=colour(e),
                                       vertical=number(e, "VerticalGlowSize", 30) * 2.54,
                                       min_dist=number(e, "MinDist") * 2.54, max_dist=number(e, "MaxDist") * 2.54))
        elif kind == "env_sun":
            pitch = number(e, "pitch")
            yaw = numbers(e, "angles")[1]
            p, y = math.radians(pitch), math.radians(yaw)
            out["suns"].append(dict(common, pitch=pitch, yaw=yaw, size=number(e, "size"), color=colour(e),
                                    # assumed: opposite of the light_environment convention
                                    to_sun=[round(-math.cos(p) * math.cos(y), 4), round(math.cos(p) * math.sin(y), 4),
                                            round(-math.sin(p), 4)]))
        elif kind == "env_steam":
            way = direction(numbers(e, "angles"))
            out["steam"].append(dict(common, pos=game(numbers(e, "origin")), dir=[way[0], -way[1], way[2]],
                                     enabled=number(e, "InitialState") == 1, color=colour(e),
                                     alpha=number(e, "renderamt", 255) / 255,
                                     **{k: number(e, src) * 2.54 for k, src in (
                                         ("length", "JetLength"), ("speed", "Speed"), ("spread", "SpreadSpeed"),
                                         ("start_size", "StartSize"), ("end_size", "EndSize"))},
                                     rate=number(e, "Rate"), type=int(number(e, "type"))))
        elif kind == "mm_butterflies":
            out["moths"].append(dict(common, kind="bat" if "bat" in e.get("SkinOverride", "") else "moth",
                                     center=game(numbers(e, "origin")),
                                     radius=number(e, "FlightRadius", 100) * 2.54,
                                     inner=number(e, "InnerRadius", 20) * 2.54, speed=number(e, "BaseSpeed", 30) * 2.54,
                                     count=int(number(e, "Population", 5)),
                                     size=number(e, "Scale", 2) * (4.0 if "bat" in e.get("SkinOverride", "") else 3.0),
                                     reach=number(e, "NoDrawDist", 1000) * 2.54))
        elif kind in ("env_embers", "func_dustmotes", "func_smokevolume", "func_precipitation", "env_bubbles"):
            if not e.get("model", "").startswith("*"):
                print("brak-poz encja %s brak bryły (%s)" % (kind, name or index))
                continue
            centre, half = world.box(e)
            row = dict(common, center=centre, extent=half)
            if kind == "env_embers":
                way = direction(numbers(e, "angles"))
                row.update(color=colour(e), speed=number(e, "speed") * 2.54, lifetime=number(e, "lifetime"),
                           density=number(e, "density"), type=int(number(e, "particletype")),
                           dir=[way[0], -way[1], way[2]], enabled=True)
                out["embers"].append(row)
            elif kind == "func_dustmotes":
                row.update(color=colour(e, "Color"), alpha=number(e, "Alpha", 255) / 255,
                           rate=number(e, "SpawnRate"), speed=number(e, "SpeedMax") * 2.54,
                           life=[number(e, "LifetimeMin"), number(e, "LifetimeMax")],
                           size=[number(e, "SizeMin") * 2.54, number(e, "SizeMax") * 2.54],
                           max_dist=number(e, "DistMax") * 2.54, enabled=number(e, "StartDisabled") == 0)
                out["motes"].append(row)
            elif kind == "func_smokevolume":
                row.update(material=e.get("material", ""), color=[colour(e, "Color1"), colour(e, "Color2")],
                           density=number(e, "Density"), speed=number(e, "MovementSpeed") * 2.54,
                           rotation=number(e, "RotationSpeed"), spacing=number(e, "ParticleSpacingDistance") * 2.54,
                           width=number(e, "ParticleDrawWidth") * 2.54)
                out["smoke_volumes"].append(row)
            elif kind == "func_precipitation":
                row.update(type=int(number(e, "preciptype")), color=colour(e), alpha=number(e, "renderamt", 255) / 255)
                out["precipitation"].append(row)
            else:
                row.update(density=number(e, "density"), frequency=number(e, "frequency"))
                out["bubbles"].append(row)
    assets = fx_assets.Assets(data)
    out["env_sprites"] = sprites_of(entities, assets)
    out["shafts"] = shafts_of(data, entities, assets)
    if not any(out.values()):
        raise SystemExit("brak efektów w %s" % MAP)
    OUT.mkdir(parents=True, exist_ok=True)
    part = OUT / "fx.json.part"
    part.write_text(json.dumps(dict(version=1, parts=[], rays=[], never_shown=[], fx_assets=assets.used, **out), indent=1))
    os.replace(part, OUT / "fx.json")
    print(TAG + "Fx " + " ".join("%s=%d" % (k, len(v)) for k, v in out.items() if v))


if __name__ == "__main__":
    export()
