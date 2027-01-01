"""Eksport RIG1 (Docs/ANIMACJA.md): geometria, szkielet i klipy Source -> UE.

Uruchomienie (z katalogu Private):
    PYTHONPATH=../Tools python3 ../Tools/rig_export.py [--l01 | --shared] [--verify]

Układ mstudioseqdesc (MDL v44, wariant Dark Messiah) potwierdzony na danych:
rekord ma 212 B, ale względem SDK jest przesunięty o jedno słowo -- pole na
+0 wskazuje początek pliku, etykieta jest na +4, nazwa activity na +8,
flags +12, activity +16, numblends +56, animindexindex +60 (int16[]),
groupsize +68/+72, paramindex +76, start +84, end +92, fadein/out +104/+108,
autolayers +148/+152, weightlist +156, posekey +160. Tabela parametrów
modelu: +300/+304, rekord 20 B. Dla każdego źródła sprawdzamy: etykiety drukowalne,
numblends == groupsize[0]*groupsize[1], indeksy animacji w zakresie
deskryptorów, a nazwy animacji zgodne z etykietami sekwencji.
"""
from __future__ import annotations

import argparse
import json
import re
import struct
import sys
from pathlib import Path

import numpy as np

import firstperson
import mesh
import model
import rig
from codec import get

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "Private" / "L00Rig"
SEQDESC_SIZE = 212
MAX_FILE_BYTES = 300_000_000

BODY_MODEL = "models/npc/player/player_basic.mdl"
BOW_MODEL = "models/items/weapons/bow_classic/bow_classic.mdl"
ARROW_MODEL = "models/items/weapons/arrows/arrow_classic.mdl"
BOLT_MODEL = "models/items/weapons/arrows/arrow_bal_exp.mdl"  # ballista, func_tank maps
# L00: the archer shares the necroguard MDL.
NPC_ADDITIONS = [
    "models/npc/phenrig/npc_phenrig.mdl",
    BOW_MODEL,
    ARROW_MODEL,
    BOLT_MODEL,
    "models/items/weapons/quiver_guard/quiver_guard.mdl",
]
# npc_horse_rideable and npc_horse use the same MDL. npc_crow has no
# model key in the BSP. The sword is shared with L00 and the player.
L01_MODELS = [
    "models/npc/guard/npc_guard.mdl",
    "models/npc/ghoul/npc_ghoul.mdl",
    "models/npc/villager_male/npc_villager_male.mdl",
    "models/npc/villager_female/npc_villager_female.mdl",
    "models/npc/cyclope_undead/npc_cyclope_undead.mdl",
    "models/npc/horse/horse.mdl",
    "models/npc/pig/pig.mdl",
    "models/npc/crow/npc_crow.mdl",
]
# Only the models that L02_A adds. Guards, villagers and crows come from L01Rig,
# swords, the crossbow (bow_classic) and the quiver from L00Rig.
L02_MODELS = [
    "models/npc/leanna/npc_leanna.mdl",
    "models/npc/wizard/npc_wizard.mdl",
]
# Own set per map tag (maps.py).
CHAPTERS = {"L01": L01_MODELS, "L02": L02_MODELS}
RAGDOLLS = {
    f"models/npc/{npc}/npc_{npc}_{cut}{link}.mdl": f"models/npc/{npc}/npc_{npc}.mdl"
    for npc, cuts in (
        ("undead", ("halfcuted", "nohead", "shrinked")),
        ("necroguard", ("nohead", "noleftarm", "noleftleg", "norightarm", "norightleg", "shrinked")),
    )
    for cut in cuts
    for link in (("",) if cut == "shrinked" else ("", "_link"))
}
MODELS = [
    "models/npc/player/first_basic.mdl",
    "models/npc/undead/npc_undead.mdl",
    "models/npc/necroguard/npc_necroguard.mdl",
    "models/items/weapons/sword_short/sword_short.mdl",
    BODY_MODEL, *NPC_ADDITIONS, *RAGDOLLS,
]
# Models of the map's prop_ragdoll bodies (--corpses): skeleton, mesh and
# textures only; their pose is the bones Source sends (RG01).
CORPSES: list = []


def corpse_models():
    """Models of prop_ragdoll in the entity lump the game loads for RB_MAP."""
    import chapter
    import entlump
    from maps import MAP

    chosen, _alt = chapter.select_maps(chapter.ROOT / "mm/gameinfo.txt")
    text = entlump.text(chosen.read_bytes(), MAP).decode("latin1")
    found = set()
    for block in re.findall(r"\{([^{}]*)\}", text):
        e = dict(re.findall(r'"([^"]*)"\s*"([^"]*)"', block))
        if e.get("classname", "").startswith("prop_ragdoll") and e.get("model"):
            found.add(e["model"].replace("\\", "/").lower())
    return sorted(found)


VIEW_MODEL = "models/npc/player/first_basic.mdl"


def _s(raw: bytes, off: int) -> str:
    return model.st(raw, off)


def bone_records(raw: bytes):
    count = model.I(raw, 156)
    base = model.I(raw, 160)
    out = []
    for i in range(count):
        p = base + 216 * i
        out.append({
            "name": _s(raw, p + model.I(raw, p)),
            "parent": model.I(raw, p + 4),
            "pos": struct.unpack_from("<3f", raw, p + 32),
            "quat": struct.unpack_from("<4f", raw, p + 44),
            "pose_to_bone": struct.unpack_from("<12f", raw, p + 96),
        })
    return out


def raw_anim_descriptors(raw: bytes):
    out = []
    for i in range(model.I(raw, 180)):
        h = model.I(raw, 184) + 100 * i
        out.append({
            "index": i,
            "name": _s(raw, h + model.I(raw, h + 4)),
            "fps": float(struct.unpack_from("<f", raw, h + 8)[0]),
            "flags": model.I(raw, h + 12),
            "frames": model.I(raw, h + 16),
            "sections": model.I(raw, h + 52),
        })
    return out


def pose_parameters(raw):
    for i in range(model.I(raw, 300)):
        p = model.I(raw, 304) + 20 * i
        name, flags, start, end, loop = struct.unpack_from("<ii3f", raw, p)
        name = _s(raw, p + name)
        if not name.isprintable() or not name or not np.isfinite([start, end, loop]).all():
            raise ValueError(f"poseparam[{i}]")
        yield dict(name=name, flags=flags, start=start, end=end, loop=loop)


def parse_sequences(raw: bytes):
    """Sekwencje jednego MDL; rzuca, gdy układ 212 B nie pasuje do danych."""
    out = []
    for i in range(model.I(raw, 188)):
        p = model.I(raw, 192) + SEQDESC_SIZE * i
        label = _s(raw, p + model.I(raw, p + 4))
        activity_name = _s(raw, p + model.I(raw, p + 8))
        numblends = model.I(raw, p + 56)
        gx, gy = model.I(raw, p + 68), model.I(raw, p + 72)
        anim_index_off = model.I(raw, p + 60)
        if not label or any(not (32 <= ord(c) < 127) for c in label):
            raise ValueError(f"seqdesc[{i}]: niedrukowalna etykieta {label!r}")
        if numblends <= 0 or gx * gy != numblends:
            raise ValueError(f"seqdesc {label!r}: numblends={numblends} groupsize={gx}x{gy}")
        anims = [struct.unpack_from("<h", raw, p + anim_index_off + 2 * j)[0]
                 for j in range(numblends)]
        n_anim = model.I(raw, 180)
        if any(a < 0 or a >= n_anim for a in anims):
            raise ValueError(f"seqdesc {label!r}: indeks animacji poza zakresem {anims}")
        fadein, fadeout = struct.unpack_from("<2f", raw, p + 104)
        weights = struct.unpack_from(f"<{model.I(raw, 156)}f", raw, p + model.I(raw, p + 156))
        if not all(0 <= w <= 1 for w in weights) or not (0 <= fadein < 60 and 0 <= fadeout < 60):
            raise ValueError(f"seqdesc[{i}]: wagi lub czasy")
        axes = []
        key_off = model.I(raw, p + 160)
        for axis, size in enumerate((gx, gy)):
            idx, start, end = struct.unpack_from("<i4xf4xf", raw, p + 76 + 4 * axis)
            keys = []
            if size > 1:
                if not 0 <= idx < model.I(raw, 300) or start == end:
                    raise ValueError(f"seqdesc[{i}]: oś {axis}")
                if key_off:
                    keys = struct.unpack_from(f"<{size}f", raw, p + key_off + 4 * axis * gx)
                    if not (np.allclose([keys[0], keys[-1]], [start, end])
                            # Phenrig body_lift ends in two almost identical zero keys.
                            and (np.diff(keys) * np.sign(end - start) >= -1e-6).all()):
                        raise ValueError(f"seqdesc[{i}]: klucze osi {axis}")
            axes.append(dict(paramindex=idx, start=start, end=end, keys=keys))
        layers = []
        for j in range(model.I(raw, p + 148)):
            off = p + model.I(raw, p + 152) + j * 24
            seq, _, flags, start, peak, tail, end = struct.unpack_from("<hhi4f", raw, off)
            if not 0 <= seq < model.I(raw, 188) or not start <= peak <= tail <= end:
                raise ValueError(f"seqdesc[{i}]: warstwa {j}")
            layers.append(dict(sequence=seq, flags=flags, start=start, peak=peak, tail=tail, end=end))
        out.append({
            "label": label,
            "activity_name": activity_name,
            "flags": model.I(raw, p + 12),
            "activity": model.I(raw, p + 16),
            "anims": anims,
            "groupsize": (gx, gy),
            "axes": axes, "fadein": fadein, "fadeout": fadeout,
            "weights": weights, "autolayers": layers,
        })
    return out


def source_paths(model_path: str, raw: bytes):
    paths = [model_path]
    for i in range(model.I(raw, 336)):
        p = model.I(raw, 340) + 8 * i
        paths.append(_s(raw, p + model.I(raw, p + 4)).lower().replace("\\", "/"))
    return paths


def quat_from_matrix(r: np.ndarray):
    tr = r[0, 0] + r[1, 1] + r[2, 2]
    if tr > 0:
        s = np.sqrt(tr + 1.0) * 2
        q = np.array([(r[2, 1] - r[1, 2]) / s, (r[0, 2] - r[2, 0]) / s,
                      (r[1, 0] - r[0, 1]) / s, 0.25 * s])
    elif r[0, 0] > r[1, 1] and r[0, 0] > r[2, 2]:
        s = np.sqrt(1.0 + r[0, 0] - r[1, 1] - r[2, 2]) * 2
        q = np.array([0.25 * s, (r[0, 1] + r[1, 0]) / s,
                      (r[0, 2] + r[2, 0]) / s, (r[2, 1] - r[1, 2]) / s])
    elif r[1, 1] > r[2, 2]:
        s = np.sqrt(1.0 + r[1, 1] - r[0, 0] - r[2, 2]) * 2
        q = np.array([(r[0, 1] + r[1, 0]) / s, 0.25 * s,
                      (r[1, 2] + r[2, 1]) / s, (r[0, 2] - r[2, 0]) / s])
    else:
        s = np.sqrt(1.0 + r[2, 2] - r[0, 0] - r[1, 1]) * 2
        q = np.array([(r[0, 2] + r[2, 0]) / s, (r[1, 2] + r[2, 1]) / s,
                      0.25 * s, (r[1, 0] - r[0, 1]) / s])
    n = np.linalg.norm(q)
    return q / n if n else np.array([0.0, 0.0, 0.0, 1.0])


def bind_globals(bones):
    glob = [None] * len(bones)
    def build(i):
        if glob[i] is None:
            b = bones[i]
            t = np.eye(4)
            t[:3, :3] = rig.quat(b["quat"])
            t[:3, 3] = b["pos"]
            glob[i] = build(b["parent"]) @ t if b["parent"] >= 0 else t
        return glob[i]
    for i in range(len(bones)):
        build(i)
    return glob


BODY_ARM_MATERIALS = {"player_leather_2", "player_gloves_1", "player_gloves_1_left"}


def first_person_body(obj):
    """Keep the original skeleton and indices, mask faces by dominant influence.

    Stop at the second spine joint. Preserve the complete sleeve and glove
    sections separately for climbing. The head and neck stay excluded.
    """
    raw, bones, verts, parts, dirs = obj
    keep = []
    for name, parent in bones:
        keep.append(name in ("SK_Root", "SK_Spine_1", "SK_Spine_2", "SK_L_Leg", "SK_R_Leg")
                    or (parent >= 0 and keep[parent] and not name.startswith("SK_Spine_")))
    indices = verts.copy().view("uint8").reshape(-1, 48)[:, 12:15]
    dominant = indices[np.arange(len(verts)), verts[:, :3].argmax(axis=1)]
    visible = np.asarray(keep)[dominant]
    masked = [(name, faces if name in BODY_ARM_MATERIALS else faces[visible[faces].all(axis=1)])
              for name, faces in parts]
    return raw, bones, verts, [(name, faces) for name, faces in masked if len(faces)], dirs


def build_plan(model_path: str):
    obj = model.data(model_path)
    if model_path == BODY_MODEL:
        obj = first_person_body(obj)
    raw = obj[0]
    bones = bone_records(raw)
    if model_path in RAGDOLLS or model_path in CORPSES:
        # The VVD includes unused vertices. Only export the section indices
        # of this piece, with its own skeleton and original material names.
        used = np.unique(np.concatenate([f.ravel() for _, f in obj[3]]))
        remap = np.empty(len(obj[2]), dtype=np.int32)
        remap[used] = np.arange(len(used))
        parts = [(name, remap[f]) for name, f in obj[3]]
        obj = raw, obj[1], obj[2][used], parts, obj[4]
        return dict(obj=obj, bones=bones, poseParameters=[], clips=[], sequences=[],
                    skipped_clips=[], overridden=0)
    sources = source_paths(model_path, raw)
    src_bytes = [get("mm/" + p) for p in sources]
    # The bow bends: its clips come from the included bow_animations.mdl.
    static = model_path.startswith("models/items/weapons/") and model_path != BOW_MODEL and model_path not in SHARED

    clips = []          # globalne klipy pliku .rig
    clip_by_key = {}    # (source, anim) -> indeks klipu
    skipped_clips = []
    for si, sb in enumerate(src_bytes):
        if static and si > 0:
            continue
        for d in raw_anim_descriptors(sb):
            if d["sections"]:
                skipped_clips.append((d["name"], si, d["index"], f"sekcje={d['sections']}"))
                continue
            if d["frames"] <= 0:
                skipped_clips.append((d["name"], si, d["index"], "brak klatek"))
                continue
            clip_by_key[(si, d["index"])] = len(clips)
            clips.append({"name": d["name"].lstrip("@"), "anim": d["index"],
                          "fps": d["fps"] if d["fps"] > 0 else 30.0,
                          "frames": d["frames"], "source": si, "loop": False,
                          "delta": bool(d["flags"] & 4)})

    sequences = []
    slot = {}
    params, param_ids = [], {}
    local_slots = []
    overridden = kept = 0
    for si, sb in enumerate(src_bytes):
        # AP01 and the rig use virtual model indices. MDL descriptors use
        # local indices, even when the same parameter occurs in several MDLs.
        param_map = []
        for param in pose_parameters(sb):
            key = param["name"].casefold()
            if key not in param_ids:
                param_ids[key] = len(params)
                params.append(param)
            param_map.append(param_ids[key])
        indices = {b["name"]: i for i, b in enumerate(bone_records(sb))}
        bone_map = [indices.get(b["name"]) for b in bones]
        local_slots.append([])
        for sq in parse_sequences(sb):
            if static and si > 0:
                entry = {"label": sq["label"], "activity": sq["activity"], "clip": -1,
                         "loop": bool(sq["flags"] & 1), "grid": [],
                         "reason": "model statyczny"}
            else:
                grid = []
                reason = None
                for a in sq["anims"]:
                    ci = clip_by_key.get((si, a))
                    if ci is None:
                        reason = f"anim {a} pominięta (sekcje lub brak klatek)"
                        break
                    grid.append(ci)
                if reason is not None:
                    entry = {"label": sq["label"], "activity": sq["activity"], "clip": -1,
                             "loop": bool(sq["flags"] & 1), "grid": [], "reason": reason}
                else:
                    entry = {"label": sq["label"], "activity": sq["activity"],
                             "clip": grid[len(grid) // 2], "loop": bool(sq["flags"] & 1),
                             "grid": grid}
                    if entry["loop"]:
                        for ci in grid:
                            clips[ci]["loop"] = True
            for axis in sq["axes"]:
                idx = axis["paramindex"]
                axis["paramindex"] = param_map[idx] if 0 <= idx < len(param_map) else -1
            entry.update({k: sq[k] for k in ("flags", "fadein", "fadeout", "groupsize",
                                             "axes", "autolayers")})
            entry["weights"] = [sq["weights"][i] if i is not None else 0. for i in bone_map]
            key = entry["label"].lower()
            # As virtualmodel_t::AppendSequences: only labels from earlier
            # models are compared, and an existing entry is replaced only
            # when it is a forward declaration (STUDIO_OVERRIDE).
            if key in slot and slot[key][0] < si:
                local_slots[si].append(slot[key][2])
                if slot[key][1] & 0x1000:
                    sequences[slot[key][2]] = entry
                    slot[key] = (si, sq["flags"], slot[key][2])
                    overridden += 1
                else:
                    kept += 1
            else:
                local_slots[si].append(len(sequences))
                slot.setdefault(key, (si, sq["flags"], len(sequences)))
                sequences.append(entry)
            for layer in entry["autolayers"]:
                layer["source"] = si
    for entry in sequences:
        for layer in entry["autolayers"]:
            layer["sequence"] = local_slots[layer.pop("source")][layer["sequence"]]
    return {"obj": obj, "bones": bones, "sources": sources, "src_bytes": src_bytes,
            "poseParameters": params,
            "clips": clips, "skipped_clips": skipped_clips, "sequences": sequences,
            "overridden": overridden, "static": static}


def clip_frame_indices(plan):
    """Indeksy klatek źródłowych per klip; decimacja 1/2 tylko ponad 300 MB."""
    clips = plan["clips"]
    n_bones = len(plan["bones"])
    obj = plan["obj"]
    fixed = 32 + 84 * n_bones + 52 * len(obj[2]) + 4 * sum(len(f) for _, f in obj[3]) \
        + 72 * len(obj[3]) + 84 * model.I(plan["obj"][0], 240) + 92 * len(clips)
    total = fixed + 28 * n_bones * sum(c["frames"] for c in clips)
    decimate = total > MAX_FILE_BYTES
    result = []
    for c in clips:
        step = 2 if (decimate and c["frames"] > 60) else 1
        result.append((list(range(0, c["frames"], step)), step))
    return result, decimate, total


def animation_source(plan, clip):
    # rig.pose adds the MDL rest transform to compressed channels. Delta
    # channels (including absent bones) are relative to identity instead.
    si = clip["source"]
    raw = plan["src_bytes"][si]
    if not clip["delta"]:
        return raw
    cache = plan.setdefault("delta_sources", {})
    if si not in cache:
        data = bytearray(raw)
        for i in range(model.I(raw, 156)):
            p = model.I(raw, 160) + 216 * i
            struct.pack_into("<10f", data, p + 32, 0, 0, 0, 0, 0, 0, 1, 0, 0, 0)
        cache[si] = bytes(data)
    return cache[si]


def pose_locals(plan, clip, frame_idx, anim_cache):
    """Lokalne (pos, quat) kości modelu dla klatki; mapowanie kości po nazwie."""
    sb = animation_source(plan, clip)
    key = clip["source"]
    if key not in anim_cache:
        anim_bones = bone_records(sb)
        anim_cache[key] = {b["name"]: i for i, b in enumerate(anim_bones)}
    name_to_anim = anim_cache[key]
    glob_anim = rig.pose(sb, clip["anim"], frame_idx)
    bind = plan["bind_globals"]
    glob = np.empty_like(glob_anim[:len(plan["bones"])]) if len(plan["bones"]) <= len(glob_anim) \
        else np.zeros((len(plan["bones"]), 4, 4))
    for i, b in enumerate(plan["bones"]):
        ai = name_to_anim.get(b["name"])
        glob[i] = glob_anim[ai] if ai is not None else bind[i]
    out = []
    for i, b in enumerate(plan["bones"]):
        local = glob[i] if b["parent"] < 0 else \
            np.linalg.inv(glob[b["parent"]]) @ glob[i]
        out.append((local[:3, 3].copy(), quat_from_matrix(local[:3, :3])))
    return out


def _name(text: str, size: int) -> bytes:
    raw = text.encode("latin1", "replace")[:size - 1]
    return raw + b"\0" * (size - len(raw))


def rest_clip(plan):
    """Indeks klipu spoczynkowej kamery z firstperson.py (klatka 0) albo None."""
    anim = firstperson._REST_ANIM.removeprefix("mm/")
    if anim not in plan["sources"]:
        return None
    source = plan["sources"].index(anim)
    for ci, clip in enumerate(plan["clips"]):
        if clip["source"] == source and clip["anim"] == firstperson._REST_SEQUENCE:
            return ci
    return None


# --shared complements the base L00Rig and L01Gear. Both the player and
# NPCs use these rows. There is no map or weapon path table in the renderer.
SHARED = set()
SHARED_NPCS = ('menelag', 'necromancer', 'necromancer_lord', 'spider_mini',
               'arantir', 'goblin', 'seagull')
DUMMY = 'models/props/tools/humans/training_dummy/training_dummy.mdl'
# These old MDLs reference materials which no longer ship in the VPKs.
REPLACEMENT_MATERIALS = {
    'metal_shield_medium_v': 'models/shield_guard/shield_guard',
    'wood_medium_shield_v': 'models/shield_guard/shield_guard',
    'orc_weapons': 'models/wp_axe/metal_axe01_v',
    'skewer': 'models/wp_axe/metal_axe01_v',
    'metal_key_standard_v': 'models/key_standard/metal_key_standard_v',
}


def equipment(path):
    """Class from the MDL's animation library, grip from its attachment."""
    raw = get('mm/' + path)
    name = Path(path).stem
    library = Path(source_paths(path, raw)[-1]).stem.removesuffix('_animations')
    kind = library if library in ('sword', 'staff', 'daggers', 'bow') else name.split('_')[0]
    if '/armors/shield' in path:
        kind = 'shield'
    if name == 'bl_hammer':
        kind = 'hammer'
    if name == 'gob_roc':
        kind = 'throw'
    if name.startswith('lockpick'):
        kind = 'lockpick'
    grip = {'bow': 'LeftHand_Bow', 'staff': 'RightHand_Staff',
            'daggers': 'RightHand_Daggers', 'shield': 'LeftShield',
            'lockpick': 'RightHand_Lockpick'}.get(kind, 'RightHand')
    # Idle gives the real MDL -> attachment rotation. Some static weapons
    # (hook, forged swords) already point along X. L01Gear bakes it offline.
    base = rig.pose(raw, 0, 0)[0]
    offset = base @ np.vstack([np.reshape(bone_records(raw)[0]['pose_to_bone'], (3, 4)), [0, 0, 0, 1]])
    if kind == 'staff':
        for i in range(model.I(raw, 240)):
            p = model.I(raw, 244) + i * 92
            if _s(raw, p + model.I(raw, p)).lower() == 'righthand_staff':
                pos = np.reshape(struct.unpack_from('<12f', raw, p + 12), (3, 4))[:, 3]
                offset[:3, 3] -= (base @ np.r_[pos, 1])[:3]
    if name == 'shield_guard':
        offset = np.eye(4)
    row = dict(kind=kind, grip=grip, transform=offset[:3].round(5).ravel().tolist())
    if kind == 'daggers':
        row.update(second='LeftHand_Daggers', other=path)
    if name == 'lockpick_01':
        row.update(second='LeftHand_Lockpick', other=path.replace('_01.mdl', '_02.mdl'))
    if kind == 'bow':
        arrow = 'arrow_explosive' if 'explosive' in name else 'arrow_rope' if 'rope' in name else 'arrow_classic'
        row['arrow'] = f'models/items/weapons/arrows/{arrow}.mdl'
    return row


def shared_preload(weapons, defaults):
    """Warm the MDLs mentioned by each map, including templates and crates.

    This is only a prediction. AN01 and UI01 provide the actual model hashes.
    Read the engine's entity lumps, including LMP overrides, without building
    any map assets.
    """
    import entlump
    from maps import LEVELS

    sys.path.append(str(ROOT / 'Tools' / 'oryginal'))
    by_stem = {Path(p).stem: p for p in weapons}
    aliases = {
        'arx_short_sword': 'sword_short', 'arx_long_sword': 'sword_long',
        'arx_silver_sword': 'sword_silver', 'arx_wakizashi_of_excellence': 'sword_wakizashi_ex',
        'arxcrossbow': 'bow_classic', 'arxcrossbowrope': 'bow_ropearrow',
        'arxdaggers': 'daggers', 'arxkatana': 'sword_wakizashi',
        'arxorccleaver': 'sword_orc', 'arxclub': 'club', 'arxsword': 'sword_short',
        'daggers_of_ashes': 'daggers_ash', 'shield_orcsmall': 'shield_orc_small',
    }
    out = {}
    for level in LEVELS:
        entities, _, _ = entlump.map_entities(level.name.lower())
        found = set()
        for pairs in entities:
            for key, raw in pairs:
                value = raw.lower().replace('\\', '/')
                if value.startswith('weapon_') and (key.lower() in (
                        'classname', 'additionalequipment', 'additionalshield', 'rangeweapon')
                        or key.lower().startswith('itemclass')):
                    name = value[7:].removeprefix('mm_')
                    value = by_stem.get(aliases.get(name, name.removeprefix('arx_')), '')
                rule = weapons.get(value, {})
                if rule.get('missing'):
                    value = defaults[rule['kind']]
                if value in SHARED:
                    found.add(value)
                    found.update(p for p in (rule.get('arrow'), rule.get('other')) if p in SHARED)
        out[level.name] = sorted(found)
    return out


def shared_models():
    from assets import files
    paths = sorted(k[3:] for k in files if k.endswith('.mdl') and k.startswith((
        'mm/models/items/weapons/', 'mm/models/items/armors/shield',
        'mm/models/items/special/lockpicks/', 'mm/models/items/special/doityourselfsword/sword_full.'))
        and not any(s in k for s in ('/animations/', '_chunk', '/cube.mdl')))
    weapons = {path: equipment(path) for path in paths}
    candidates = {}
    for path, row in weapons.items():
        candidates.setdefault(row['kind'], path)
        if Path(path).stem in ('bow_classic', 'daggers', 'sword_short', 'shield_guard',
                               'staff_wood', 'lockpick_01', 'arrow_classic'):
            candidates[row['kind']] = path
    # The 154 first-person shield/noshield labels all contain _sword_.
    # This more specific match keeps the sword primary even with no MDL hash.
    candidates['_sword_'] = candidates['sword']
    paths = [p for p in paths if p not in MODELS and not p.endswith('/shield_guard.mdl')]
    # Include every armed NPC from the entity tables, except base chapter
    # characters already registered by the game. Corpse exports omit clips.
    actors = {f'models/npc/{npc}/npc_{npc}.mdl' for npc in SHARED_NPCS}
    classes = json.loads((ROOT / 'Docs/Oryginal/tabele/dane-osprzet.json').read_text())['klasy']
    for entries in classes.values():
        if any(s.startswith(('additionalequipment=weapon_', 'additionalshield=weapon_', 'rangeweapon=weapon_'))
               for s in entries):
            actors.update(s[6:].lower() for s in entries if s.startswith('model='))
    paths += [DUMMY] + sorted(actors.difference(MODELS, L01_MODELS, L02_MODELS))
    paths += sorted(k[3:] for k in files if k.startswith('mm/models/npc/player/first_')
                    and k.endswith('.mdl') and 'animations' not in k and k[3:] != VIEW_MODEL)
    # BSP weaponmodel overrides referring to MDLs absent from the archives.
    # Preserve the family when AN01 contains such a hash without usable layers.
    for missing, kind in (('wizardstaff', 'staff'), ('sword_guard', 'sword')):
        alias = f'models/items/weapons/{missing}/{missing}.mdl'
        weapons.setdefault(alias, dict(weapons[candidates[kind]], missing=True))
    return paths, weapons, candidates


def material_key(model_path, name):
    # The different characters' eyeball_l/eyeball_r textures are unrelated.
    return Path(model_path).stem + "__" + name if model_path in SHARED or model_path in L01_MODELS + L02_MODELS + CORPSES else name


def export_model(model_path: str) -> dict:
    plan = build_plan(model_path)
    plan["bind_globals"] = bind_globals(plan["bones"])
    frame_idx, decimate, est_total = clip_frame_indices(plan)
    obj = plan["obj"]
    raw, bones, verts, parts = obj[0], plan["bones"], obj[2], obj[3]

    indices = np.concatenate([f.reshape(-1) for _, f in parts]).astype("<u4") \
        if parts else np.zeros(0, "<u4")
    ids = verts.copy().view("uint8").reshape(-1, 48)[:, 12:16]

    header_size = 32
    bones_off = header_size
    verts_off = bones_off + 84 * len(bones)
    index_off = verts_off + 52 * len(verts)
    sect_off = index_off + 4 * len(indices)
    point_off = sect_off + 72 * len(parts)
    n_points = 0 if model_path in RAGDOLLS or model_path in CORPSES else model.I(raw, 240)
    clip_off = point_off + 84 * n_points
    data_off = clip_off + 92 * len(plan["clips"])

    buf = bytearray()
    buf += b"RIG1" + struct.pack("<7I", 1, len(bones), len(verts), len(indices),
                                 len(parts), n_points, len(plan["clips"]))
    for b in bones:
        buf += _name(b["name"], 32) + struct.pack("<i12f", b["parent"], *b["pose_to_bone"])
    for r in range(len(verts)):
        count = int(min(3, max(1, ids[r, 3])))
        bone_idx = [int(ids[r, j]) if j < count else 0 for j in range(4)]
        w = [float(verts[r, j]) if j < count else 0.0 for j in range(4)]
        s = sum(w)
        w = [x / s for x in w] if s > 0 else [1.0, 0.0, 0.0, 0.0]
        buf += struct.pack("<3f3f2f4B4f", *verts[r, 4:7], *verts[r, 7:10],
                           *verts[r, 10:12], *bone_idx, *w)
    buf += indices.tobytes()
    first = 0
    for material, faces in parts:
        count = int(len(faces) * 3)
        buf += _name(material_key(model_path, material), 64) + struct.pack("<2I", first, count)
        first += count
    att_base = model.I(raw, 244)
    for i in range(n_points):
        p = att_base + 92 * i
        buf += _name(_s(raw, p + model.I(raw, p)), 32) \
            + struct.pack("<i12f", model.I(raw, p + 8),
                          *struct.unpack_from("<12f", raw, p + 12))

    clip_offsets = []
    pos = data_off
    stored_frames = []
    for ci, c in enumerate(plan["clips"]):
        idxs, step = frame_idx[ci]
        stored_frames.append(len(idxs))
        clip_offsets.append(pos)
        pos += 28 * len(bones) * len(idxs)
    for ci, c in enumerate(plan["clips"]):
        buf += _name(c["name"], 64) + struct.pack(
            "<ifIIIQ", c["anim"], c["fps"] / frame_idx[ci][1], stored_frames[ci],
            1 if c["loop"] else 0, c["source"], clip_offsets[ci])
    assert len(buf) == data_off, (len(buf), data_off)

    anim_cache = {}
    for ci, c in enumerate(plan["clips"]):
        idxs, _ = frame_idx[ci]
        prev = [None] * len(bones)
        for fi in idxs:
            locals_ = pose_locals(plan, c, fi, anim_cache)
            for bi, (p, q) in enumerate(locals_):
                if prev[bi] is not None and float(np.dot(prev[bi], q)) < 0:
                    q = -q
                prev[bi] = q
                buf += struct.pack("<3f4f", *p, *q)
    file_name = Path(model_path).stem + ".rig"
    OUT.mkdir(parents=True, exist_ok=True)
    part = OUT / (file_name + ".part")
    part.write_bytes(bytes(buf))
    part.replace(OUT / file_name)
    return {"model": model_path, "file": file_name, "plan": plan,
            "bytes": len(buf), "decimate": decimate, "est_bytes": est_total,
            "stored_frames": stored_frames}


def parse_rig(path: Path):
    data = path.read_bytes()
    assert data[:4] == b"RIG1", path
    version, nb, nv, ni, ns, np_, nc = struct.unpack_from("<7I", data, 4)
    assert version == 1
    off = 32
    bones = []
    for _ in range(nb):
        bones.append((_s(data, off), struct.unpack_from("<i", data, off + 32)[0],
                      np.array(struct.unpack_from("<12f", data, off + 36)).reshape(3, 4)))
        off += 84
    verts = np.frombuffer(data, "<f4", count=nv * 13, offset=off).reshape(nv, 13).copy()
    bone_idx = np.frombuffer(data, "u1", count=nv * 52, offset=off).reshape(nv, 52)[:, 32:36].copy()
    weights = verts[:, 9:13]
    off += 52 * nv
    indices = np.frombuffer(data, "<u4", count=ni, offset=off).copy()
    off += 4 * ni
    sections = []
    for _ in range(ns):
        sections.append((_s(data, off), *struct.unpack_from("<2I", data, off + 64)))
        off += 72
    points = []
    for _ in range(np_):
        points.append((_s(data, off), struct.unpack_from("<i", data, off + 32)[0]))
        off += 84
    clips = []
    for _ in range(nc):
        clips.append({"name": _s(data, off), "anim": struct.unpack_from("<i", data, off + 64)[0],
                      "fps": struct.unpack_from("<f", data, off + 68)[0],
                      "frames": struct.unpack_from("<I", data, off + 72)[0],
                      "flags": struct.unpack_from("<I", data, off + 76)[0],
                      "source": struct.unpack_from("<I", data, off + 80)[0],
                      "offset": struct.unpack_from("<Q", data, off + 84)[0]})
        off += 92
    return {"data": data, "bones": bones, "verts": verts, "bone_idx": bone_idx,
            "weights": weights, "indices": indices, "sections": sections,
            "points": points, "clips": clips, "header_end": off}


def verify_model(model_path: str, file_name: str) -> dict:
    parsed = parse_rig(OUT / file_name)
    data = parsed["data"]
    errors = []
    nb = len(parsed["bones"])
    if parsed["indices"].size and int(parsed["indices"].max()) >= len(parsed["verts"]):
        errors.append("indeks wierzchołka poza zakresem")
    if parsed["bone_idx"].size and int(parsed["bone_idx"].max()) >= nb:
        errors.append("indeks kości wierzchołka poza zakresem")
    wsum = parsed["weights"].sum(1)
    if len(wsum) and float(np.abs(wsum - 1).max()) > 1e-4:
        errors.append("wagi nie sumują się do 1")
    total_sect = sum(c for _, _, c in parsed["sections"])
    if total_sect != len(parsed["indices"]):
        errors.append("sekcje nie pokrywają indeksów")
    for c in parsed["clips"]:
        end = c["offset"] + 28 * nb * c["frames"]
        if c["offset"] < parsed["header_end"] or end > len(data):
            errors.append(f"klip {c['name']}: dane poza plikiem")
    last_end = max([parsed["header_end"]] + [c["offset"] + 28 * nb * c["frames"]
                                              for c in parsed["clips"]])
    if last_end != len(data):
        errors.append(f"rozmiar pliku {len(data)} != koniec danych {last_end}")

    plan = build_plan(model_path)
    plan["bind_globals"] = bind_globals(plan["bones"])
    frame_idx, _, _ = clip_frame_indices(plan)
    obj = plan["obj"]

    # Globalne macierze z danych RIG1 dla wybranej klatki klipu.
    def skin_from_rig(ci, stored_frame):
        c = parsed["clips"][ci]
        off = c["offset"] + stored_frame * 28 * nb
        locals_ = []
        for bi in range(nb):
            vals = struct.unpack_from("<3f4f", data, off + 28 * bi)
            t = np.eye(4)
            t[:3, :3] = rig.quat(vals[3:])
            t[:3, 3] = vals[:3]
            locals_.append(t)
        glob = [None] * nb
        def build(i):
            if glob[i] is None:
                parent = parsed["bones"][i][1]
                glob[i] = locals_[i] if parent < 0 else build(parent) @ locals_[i]
            return glob[i]
        mats = np.array([build(i) @ np.vstack([parsed["bones"][i][2], [0, 0, 0, 1]])
                         for i in range(nb)])
        v = np.column_stack([parsed["verts"][:, :3], np.ones(len(parsed["verts"]))])
        res = np.zeros((len(v), 3))
        for j in range(4):
            w = parsed["weights"][:, j]
            sel = w != 0
            res[sel] += w[sel, None] * (mats[parsed["bone_idx"][sel, j], :3, :]
                                         @ v[sel, :, None])[:, :, 0]
        return res

    n_clips = len(parsed["clips"])
    if n_clips >= 5:
        chosen = sorted(set(int(x) for x in np.linspace(0, n_clips - 1, 5)))
    else:
        chosen = list(range(n_clips))
    max_err = 0.0
    checked = 0
    anim_cache = {}
    for ci in chosen:
        c = plan["clips"][ci]
        idxs, _ = frame_idx[ci]
        for sf in {0, len(idxs) // 2, len(idxs) - 1}:
            sb = animation_source(plan, c)
            if c["source"] not in anim_cache:
                anim_cache[c["source"]] = {b["name"]: i
                                            for i, b in enumerate(bone_records(sb))}
            glob_anim = rig.pose(sb, c["anim"], idxs[sf])
            glob = np.zeros((nb, 4, 4))
            for i, b in enumerate(plan["bones"]):
                ai = anim_cache[c["source"]].get(b["name"])
                glob[i] = glob_anim[ai] if ai is not None else plan["bind_globals"][i]
            ref = rig.skin(obj, glob)
            got = skin_from_rig(ci, sf)
            max_err = max(max_err, float(np.abs(ref - got).max()))
            checked += 1
    return {"model": model_path, "file": file_name, "clips_checked": len(chosen),
            "frames_checked": checked, "max_err": max_err, "errors": errors,
            "bytes": len(data)}


def clip_distances(plan):
    """Last mstudio movement endpos is cumulative, in Source units per cycle."""
    distances = []
    for clip in plan["clips"]:
        raw = plan["src_bytes"][clip["source"]]
        desc = model.I(raw, 184) + 100 * clip["anim"]
        count, offset = struct.unpack_from("<ii", raw, desc + 20)
        length = 0.
        if count > 0:
            end = desc + offset + (count - 1) * 44
            x, y = struct.unpack_from("<ff", raw, end + 32)
            length = float(np.hypot(x, y))
            if not np.isfinite(length):
                raise ValueError("Nieprawidłowy dystans klipu")
        distances.append(length)
    return distances


def export_textures(model_path, obj):
    """Resolve the actual MDL material directories, including shared eye names."""
    textures = {}
    for name in sorted(set(name for name, _ in obj[3])):
        for directory in obj[4]:
            pair = mesh.vmt_pair(directory + "/" + name)
            if not pair and model_path in SHARED and name in REPLACEMENT_MATERIALS:
                pair = mesh.vmt_pair(REPLACEMENT_MATERIALS[name])
            if pair:
                key = material_key(model_path, name)
                use_mask = model_path in SHARED or model_path in L01_MODELS + L02_MODELS
                alpha = pair[0].info.get("ashen_alpha") if use_mask else None
                filename = key + (".mask.png" if alpha else ".png")
                if Path(filename).name != filename:
                    raise ValueError(name)
                image = pair[0].convert("RGBA" if alpha else "RGB")
                if alpha:
                    image.putalpha(image.getchannel("A").point(lambda a: 255 if a >= 255*alpha else 0))
                image.save(OUT / filename)
                textures[key] = filename
                break
        else:
            raise ValueError(f"Brak materiału {name}")
    return textures


def main() -> int:
    global OUT
    ap = argparse.ArgumentParser()
    ap.add_argument("--verify", action="store_true", help="tylko weryfikacja plików RIG1")
    only = ap.add_mutually_exclusive_group()
    only.add_argument("--ragdolls-only", action="store_true", help="uzupełnij warianty ciał L00")
    only.add_argument("--npc-only", action="store_true", help="uzupełnij brakujące modele NPC i broń L00")
    only.add_argument("--bow-only", action="store_true", help="uzupełnij łuk (z wyginaniem) i strzałę")
    only.add_argument("--bolt-only", action="store_true", help="uzupełnij bełt balisty")
    only.add_argument("--body-only", action="store_true", help="uzupełnij istniejący eksport o ciało")
    only.add_argument("--l01", action="store_true", help="osobny zestaw postaci L01_A")
    only.add_argument("--chapter", action="store_true", help="zestaw postaci mapy RB_MAP (maps.py)")
    only.add_argument("--corpses", action="store_true", help="ciała (prop_ragdoll) mapy RB_MAP")
    only.add_argument("--shared", action="store_true", help="wspólne uzbrojenie, ręce i NPC")
    args = ap.parse_args()
    if args.shared:
        OUT = ROOT / "Private" / "SharedRig"
        shared, weapons, defaults = shared_models()
        SHARED.update(shared)
    tag = "L01" if args.l01 else None
    if args.chapter or args.corpses:
        from maps import TAG as tag
    if args.corpses:
        if tag in CHAPTERS:
            raise SystemExit("brak prop_ragdoll do eksportu: mapa ma własny zestaw Rig")
        CORPSES[:] = corpse_models()
        if not CORPSES:
            raise SystemExit("brak prop_ragdoll")
    if tag:
        OUT = ROOT / "Private" / (tag + "Rig")
    if args.verify:
        manifest = json.loads((OUT / "manifest.json").read_text())
        ok = True
        for model_path, info in manifest["models"].items():
            r = verify_model(model_path, info["file"])
            status = "OK" if not r["errors"] and r["max_err"] < 0.01 else "FAIL"
            ok &= status == "OK"
            print(f"verify {r['file']}: klipów={r['clips_checked']} "
                  f"klatek={r['frames_checked']} max_err={r['max_err']:.6f} "
                  f"błędów={len(r['errors'])} {status}")
            for e in r["errors"]:
                print("  ", e)
        return 0 if ok else 1

    partial = args.body_only or args.npc_only or args.ragdolls_only or args.bow_only or args.bolt_only
    manifest = json.loads((OUT / "manifest.json").read_text()) if partial else {"models": {}}
    chosen = CORPSES if args.corpses else CHAPTERS[tag] if tag else MODELS
    if args.ragdolls_only:
        chosen = list(RAGDOLLS)
    if args.body_only:
        chosen = [BODY_MODEL]
    if args.npc_only:
        chosen = NPC_ADDITIONS
    if args.bow_only:
        chosen = [BOW_MODEL, ARROW_MODEL]
    if args.bolt_only:
        chosen = [BOLT_MODEL]
    if args.shared:
        previous = OUT / "manifest.json"
        old = json.loads(previous.read_text())["models"] if previous.is_file() else {}
        manifest.update(weapons=weapons, defaults=defaults, preload=shared_preload(weapons, defaults))
        chosen = shared
    for model_path in chosen:
        if args.shared and model_path in old:
            entry = old[model_path]
            if ((entry.get("sharedVersion") == 1 or "clipDistances" in entry)
                    and all((OUT / f).is_file() for f in [entry["file"], *entry["textures"].values()])):
                manifest["models"][model_path] = entry
                continue
        r = export_model(model_path)
        plan = r["plan"]
        skipped_seq = [s for s in plan["sequences"] if s["clip"] < 0]
        manifest["models"][model_path] = {
            "file": r["file"],
            "bones": len(plan["bones"]),
            "clips": len(plan["clips"]),
            "poseParameters": plan["poseParameters"],
            "bindPose": [[*b["pos"], *b["quat"]] for b in plan["bones"]],
            "sequences": plan["sequences"],
        }
        if model_path in RAGDOLLS:
            manifest["models"][model_path]["ragdollBase"] = RAGDOLLS[model_path]
        if args.shared or model_path in NPC_ADDITIONS or model_path in L01_MODELS + L02_MODELS + CORPSES:
            manifest["models"][model_path]["textures"] = export_textures(model_path, plan["obj"])
        if args.shared:
            entry = manifest["models"][model_path]
            entry["sharedVersion"] = 1
            if model_path.startswith("models/npc/player/"):
                rest = rest_clip(plan)
                entry["restClip"] = rest if rest is not None else plan["sequences"][1]["clip"]
            elif model_path.startswith("models/npc/"):
                entry["clipDistances"] = clip_distances(plan)
        if model_path == BODY_MODEL:
            manifest["models"][model_path]["armSections"] = [
                i for i, (name, _) in enumerate(plan["obj"][3]) if name in BODY_ARM_MATERIALS]
        if model_path == VIEW_MODEL:
            rest = rest_clip(plan)
            if rest is None:
                raise ValueError(f"{model_path}: brak klipu spoczynkowej kamery")
            manifest["models"][model_path]["restClip"] = rest
        print(f"{r['file']}: kości={len(plan['bones'])} "
              f"wierzchołki={len(plan['obj'][2])} klipy={len(plan['clips'])} "
              f"sekwencje={len(plan['sequences'])} pominięte_sekwencje={len(skipped_seq)} "
              f"pominięte_klipy={len(plan['skipped_clips'])} "
              f"nadpisane_etykiety={plan['overridden']} "
              f"rozmiar={r['bytes']} decymacja={r['decimate']}")
        for name, si, ai, why in plan["skipped_clips"]:
            print(f"  pominięty klip {name} (source={si}, anim={ai}): {why}")
        for s in skipped_seq:
            print(f"  pominięta sekwencja {s['label']}: {s.get('reason', 'brak klipu')}")
    if not (args.shared or args.body_only or args.ragdolls_only or args.bow_only or args.bolt_only or args.corpses):
        for path, entry in manifest["models"].items():
            if path.startswith("models/npc/") and path not in (BODY_MODEL, VIEW_MODEL) and path not in RAGDOLLS:
                plan = build_plan(path)
                if len(plan["clips"]) != entry["clips"]:
                    raise ValueError(f"{path}: zmieniony układ klipów, wymagany pełny eksport")
                entry["clipDistances"] = clip_distances(plan)
    if args.shared:
        # Match offered quivers to their wearers. All other archers use the base quiver.
        for path, row in weapons.items():
            if row["kind"] != "quiver":
                continue
            owner = "npc_" + Path(path).stem.removeprefix("quiver_")
            for actor, entry in manifest["models"].items():
                if Path(actor).stem == owner:
                    entry["quiver"] = path
    part = OUT / "manifest.json.part"
    part.write_text(json.dumps(manifest, indent=1, ensure_ascii=False))
    part.replace(OUT / "manifest.json")
    print("manifest:", OUT / "manifest.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
