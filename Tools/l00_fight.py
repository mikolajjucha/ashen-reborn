"""Export the optional L00 fight clip package to one GLB.

Sibling of Tools/l00_combat.py (whose exporter, resampling and material
machinery it reuses).  Clips are chosen from the animation descriptor
tables by name and every clip is optional: an unavailable or broken clip
is skipped with a short key/result diagnostic and never stops the others.
Writes only Private/L00Fight.  Priority: guards and the hero.

Clips: guard_walk/guard_hit/guard_attack (necroguard, BodyGuard frame),
undead_hit (undead, L00Combat idle frame), charge/slash (hero bigslash
noshield arms), unarmed (the original @idle01, no repositioning) and
body_idle/body_walk (hero legs and lower torso, feet at Z=0, BodyGuard
front).  body_* geometry is isolated from the first-person model by
dominant leg bones when it has any; otherwise the clip is skipped.
"""
from __future__ import annotations

import json
from pathlib import Path
import struct

import numpy as np

import actors
from firstperson import camera_space
import mesh
import model
import rig
from l00_combat import (
    Exporter as _BaseExporter,
    anim_descriptors,
    bone_indices,
    check_bones,
    descriptor,
    dominant_bones,
    ground_z,
    plan,
    verify_glb,
    verify_source,
)


OUT = Path(__file__).resolve().parents[1] / "Private" / "L00Fight"
MAX_MESHES = 400

GUARD_MODEL = "models/npc/necroguard/npc_necroguard.mdl"
GUARD_ANIM = "mm/models/npc/guard/npc_guard_combat_animations.mdl"
NPC_MODEL = "models/npc/undead/npc_undead.mdl"
NPC_ANIM = "mm/models/npc/undead/npc_undead_animations.mdl"
ARMS_MODEL = "models/npc/player/first_basic.mdl"
SWORD_MODEL = "models/items/weapons/sword_short/sword_short.mdl"
ARMS_BASIC = "mm/models/npc/player/first_animations_basic.mdl"
ARMS_SWORD = "mm/models/npc/player/first_animations_sword.mdl"

LEG_TOKENS = ("pelvis", "hip", "leg", "thigh", "calf", "shin", "knee",
              "ankle", "foot", "toe")


class FightExporter(_BaseExporter):
    def __init__(self) -> None:
        super().__init__()
        self.f.j["asset"]["generator"] = "Ashen Reborn L00 fight clips (local RB_HOST)"

def pick(found, groups, exclude=("cyclop", "die", "death")):
    """First descriptor whose name contains a whole token group, or None."""
    for tokens in groups:
        for item in found:
            name = item["name"].lower()
            if all(token in name for token in tokens) \
                    and not any(bad in name for bad in exclude):
                return item
    return None


def chain(chosen):
    """Chain animation segments, dropping repeated shared boundary frames."""
    samples = []
    for position, item in enumerate(chosen):
        start = 0 if position == 0 else 1
        samples.extend((item["index"], frame) for frame in range(start, item["frames"]))
    return samples


def posed_points(obj, anim, seq: int, frame: int):
    posed = rig.skin(obj, rig.pose(anim, seq, frame))
    if not np.isfinite(posed).all():
        raise ValueError("Nieskończone współrzędne po skinningu")
    return posed


def choose_scored(found, positives, negatives=(), exclude_index=None):
    """Best descriptor by name score, never the first accidental match."""
    best = None
    for item in found:
        name = item["name"].lower()
        if item["index"] == exclude_index:
            continue
        if any(bad in name for bad in ("cyclop", "die", "death", "bow")):
            continue
        score = 0
        for tokens, points in positives:
            if all(token in name for token in tokens):
                score += points
        for token, points in negatives:
            if token in name:
                score -= points
        if score <= 0:
            continue
        candidate = (score, -item["index"], item)
        if best is None or candidate[:2] > best[:2]:
            best = candidate
    return best[2] if best else None


def guard_weapon(obj):
    """(bone, attach, sword) from the exact RightHand attachment, or None.

    Attachments are counted at MDL offset 240 with records at 244; the
    real bone index is the integer at record +8 (SK_R_Hand for the guard).
    No exact RightHand attachment means no weapon, never an invented one.
    """
    md = obj[0]
    try:
        count = model.I(md, 240)
        offset = model.I(md, 244)
        if count <= 0 or offset <= 0:
            return None
        for record in range(count):
            x = offset + record * 92
            if model.st(md, x + model.I(md, x)) != "RightHand":
                continue
            bone = model.I(md, x + 8)
            if not 0 <= bone < len(obj[1]):
                return None
            attach = np.eye(4)
            attach[:3] = np.array(
                struct.unpack_from("<12f", md, x + 12)).reshape(3, 4)
            return bone, attach, rig.data(SWORD_MODEL)
    except Exception:
        return None
    return None


def build_guard(exporter: FightExporter, clip: str):
    obj = rig.data(GUARD_MODEL)
    anim = rig.get(GUARD_ANIM)
    # No bone-name gate: the earlier actors.py guard poses skinned this
    # pair positionally, so a naming mismatch must not lose the clips.
    found = anim_descriptors(anim)
    attack_rules = ([(("attack", "sword"), 30), (("attack",), 20),
                     (("slash",), 16), (("strike",), 14), (("melee",), 14)],
                    [("idle", 8), ("block", 6)])
    if clip == "guard_idle":
        info = choose_scored(found, [(("idle",), 20), (("stand",), 14),
                                     (("combat",), 8)],
                             [("walk", 6), ("attack", 6)])
        loop, target, limit, prefix = True, 20.0, 48, "GuardIdle"
    elif clip == "guard_walk":
        # Forward locomotion only: combatmove_forward first, no backpedal.
        info = choose_scored(found,
                             [(("combatmove", "forward"), 40),
                              (("walk", "forward"), 30), (("walk", "fwd"), 30),
                              (("walk",), 20), (("run", "forward"), 18),
                              (("run",), 12), (("move",), 8), (("combat",), 4)],
                             [("back", 12), ("strafe", 8), ("left", 6),
                              ("right", 6), ("idle", 4)])
        loop, target, limit, prefix = True, 28.0, 56, "BodyWalk"
    elif clip == "guard_hit":
        # A real hit through the torso/front of the body.
        info = choose_scored(found,
                             [(("hit", "front"), 30), (("front", "hit"), 30),
                              (("hit", "torso"), 28), (("hit", "body"), 28),
                              (("hit", "chest"), 28), (("hit",), 14),
                              (("pain",), 10), (("flinch",), 10)],
                             [("head", 10), ("leg", 8), ("arm", 8), ("back", 6)])
        loop, target, limit, prefix = False, 28.0, 40, "BodyHit"
    elif clip == "guard_attack":
        info = choose_scored(found, *attack_rules)
        loop, target, limit, prefix = False, 28.0, 56, "BodyAttack"
    elif clip == "guard_attack_alt":
        primary = choose_scored(found, *attack_rules)
        info = choose_scored(found, *attack_rules,
                             exclude_index=primary["index"] if primary else None)
        loop, target, limit, prefix = False, 28.0, 56, "BodyAttackAlt"
    else:  # guard_recover: a real recover only, never getup/rise guesses
        info = choose_scored(found, [(("recover",), 24)])
        loop, target, limit, prefix = False, 24.0, 40, "BodyRecover"
    if info is None and clip == "guard_recover":
        # No real recover in the table: ship the neutral end of the stance
        # (one held last frame) instead of inventing a get-up animation.
        stance = choose_scored(found, [(("idle",), 20), (("stand",), 14),
                                       (("combat",), 8)],
                                [("walk", 6), ("attack", 6)])
        if stance is None:
            raise ValueError("Brak klipu recover i neutralnej postawy strażnika")
        info = stance
        indices_override = [info["frames"] - 1]
    else:
        indices_override = None
    if info is None:
        raise ValueError("Brak pasującego klipu strażnika w tabeli deskryptorów")
    fps, indices = plan(info["frames"], info["fps"], loop=loop,
                        target=target, max_frames=limit)
    if indices_override is not None:
        indices = indices_override
    weapon = guard_weapon(obj)
    root = next((index for index, (name, _) in enumerate(obj[1])
                 if any(token in name.lower()
                        for token in ("pelvis", "hips", "hip", "root"))), None)
    nodes = []
    first_root = None
    floor = None
    for frame in indices:
        q = rig.pose(anim, info["index"], frame)
        points = rig.skin(obj, q)
        if not np.isfinite(points).all():
            raise ValueError("Nieskończone współrzędne po skinningu")
        # Strip root motion: the renderer places the guard, so the whole
        # character must not travel with the animation.  Forward stays +X,
        # exactly as in the BodyGuard poses.
        root_shift = np.zeros(2)
        if root is not None:
            root_pos = q[root, :3, 3]
            if first_root is None:
                first_root = root_pos.copy()
            root_shift = root_pos[:2] - first_root[:2]
            points[:, :2] -= root_shift
        if floor is None:
            floor = float(points[:, 2].min())
        points[:, 2] -= floor
        node = f"{prefix}{len(nodes):03d}"
        actors.new(exporter.f, node)
        exporter.part(obj, points, "brown_leather")
        if weapon is not None:
            bone, attach, sword = weapon
            hand = q[bone] @ attach
            sword_points = sword[2][:, 4:7].copy()
            sword_points = np.column_stack(
                [-sword_points[:, 1], sword_points[:, 0], sword_points[:, 2]])
            sword_points = (sword_points @ hand[:3, :3].T + hand[:3, 3])
            # The sword rides the same root/floor correction as the body.
            sword_points[:, :2] -= root_shift
            sword_points[:, 2] -= floor
            exporter.part(sword, sword_points, "rusty_metal_02")
        nodes.append(node)
    return fps, nodes


def build_undead_hit(exporter: FightExporter):
    obj = rig.data(NPC_MODEL)
    anim = rig.get(NPC_ANIM)
    check_bones(obj, anim, "npc_undead")
    info = pick(anim_descriptors(anim),
                [("hit",), ("pain",), ("damage",), ("flinch",), ("stun",)])
    if info is None:
        raise ValueError("Brak klipu trafienia nieumarłego w tabeli deskryptorów")
    fps, indices = plan(info["frames"], info["fps"], loop=False,
                        target=24.0, max_frames=32)
    nodes = []
    for frame in indices:
        node = f"NpcHit{len(nodes):03d}"
        actors.new(exporter.f, node)
        exporter.part(obj, ground_z(posed_points(obj, anim, info["index"], frame)),
                      "brown_leather")
        nodes.append(node)
    return fps, nodes


def arms_setup():
    arms = rig.data(ARMS_MODEL)
    sword = rig.data(SWORD_MODEL)
    md = arms[0]
    x = model.I(md, 244) + 3 * 92
    if model.st(md, x + model.I(md, x)) != "RightHand":
        raise ValueError("Brak punktu RightHand w modelu rąk")
    attach = np.eye(4)
    attach[:3] = np.array(struct.unpack_from("<12f", md, x + 12)).reshape(3, 4)
    return arms, sword, attach


def arms_frame(exporter: FightExporter, arms, sword, attach, anim, seq: int,
               frame: int, node: str, with_sword: bool = True) -> None:
    q = rig.pose(anim, seq, frame)
    points = rig.skin(arms, q)
    actors.new(exporter.f, node)
    # The whole first_basic model, in the camera frame; nothing is cut
    # or bent, so every frame of a clip shares one topology.
    exporter.part(arms, camera_space(q, points), "brown_leather")
    if not with_sword:
        return
    hand = q[9] @ attach
    sword_points = sword[2][:, 4:7].copy()
    sword_points = np.column_stack(
        [-sword_points[:, 1], sword_points[:, 0], sword_points[:, 2]])
    sword_points = sword_points @ hand[:3, :3].T + hand[:3, 3]
    exporter.part(sword, camera_space(q, sword_points), "rusty_metal_02")


# Empty hands. Sequence 18 is anm_sword_noshield_idle, a sword grip, so
# the unarmed loop uses the neutral @idle01, exactly as authored.
UNARMED_SEQ = 1


def build_hero(exporter: FightExporter, clip: str):
    arms, sword, attach = arms_setup()
    if clip in ("unarmed", "kick"):
        anim = rig.get(ARMS_BASIC)
        check_bones(arms, anim, "first_animations_basic")
        if clip == "kick":
            info = pick(anim_descriptors(anim), [("kick",)]) or descriptor(anim, 80)
            fps, indices = plan(info["frames"], info["fps"], loop=False,
                                target=28.0, max_frames=48)
            nodes = []
            for frame in indices:
                node = f"ArmsKick{len(nodes):03d}"
                arms_frame(exporter, arms, sword, attach, anim,
                           info["index"], frame, node)
                nodes.append(node)
            return fps, nodes
        info = descriptor(anim, UNARMED_SEQ)
        if "idle01" not in info["name"].lower():
            raise ValueError("Sekwencja bez broni to nie @idle01")
        fps, indices = plan(info["frames"], info["fps"], loop=True,
                            target=24.0, max_frames=48)
        nodes = []
        for frame in indices:
            node = f"ArmsUnarmed{len(nodes):03d}"
            arms_frame(exporter, arms, sword, attach, anim,
                       info["index"], frame, node, with_sword=False)
            nodes.append(node)
        return fps, nodes

    anim = rig.get(ARMS_SWORD)
    check_bones(arms, anim, "first_animations_sword")
    found = anim_descriptors(anim)
    if clip in ("quick", "block"):
        if clip == "quick":
            # Only the two strikes.py segments, never other directions.
            by_name = {item["name"]: item for item in found}
            names = ("anm_fastattack_sword_noshield_A",
                     "anm_fastattack_sword_noshield_end")
            if any(name not in by_name for name in names):
                raise ValueError("Brak segmentów anm_fastattack_sword_noshield_A/_end")
            chosen = [by_name[name] for name in names]
            samples = chain(chosen)
            source_fps = chosen[0]["fps"]
        else:
            info = pick(found, [("block", "sword"), ("block",),
                                ("parry",), ("guard",)])
            if info is None:
                raise ValueError("Brak klipu block w tabeli deskryptorów")
            samples = [(info["index"], frame) for frame in range(info["frames"])]
            source_fps = info["fps"]
        fps, indices = plan(len(samples), source_fps, loop=False,
                            target=28.0, max_frames=64)
        nodes = []
        for out in indices:
            seq, frame = samples[out]
            node = f"Arms{'Quick' if clip == 'quick' else 'Block'}{len(nodes):03d}"
            arms_frame(exporter, arms, sword, attach, anim, seq, frame, node)
            nodes.append(node)
        return fps, nodes
    group = [item for item in found
             if "bigslash" in item["name"].lower()
             and "noshield" in item["name"].lower()]
    if not group:
        group = [item for item in found if "bigslash" in item["name"].lower()]
    if not group:
        raise ValueError("Brak klipów bigslash noshield w tabeli deskryptorów")
    group.sort(key=lambda item: item["index"])
    # The table holds several directions, each with in/idle/out segments
    # (roughly idx 8..26).  Never chain attacks together: keep exactly one
    # direction, use its `in` segment for the charge and its `out` for
    # the released slash.
    def role(item):
        tokens = item["name"].lower().replace("-", "_").split("_")
        for wanted in ("in", "idle", "out"):
            if wanted in tokens:
                return wanted
        return ""

    def stem(item):
        tokens = [token for token in item["name"].lower().replace("-", "_").split("_")
                  if token not in {"in", "idle", "out"}]
        return "_".join(tokens)

    directions: dict[str, list] = {}
    for item in group:
        directions.setdefault(stem(item), []).append(item)

    def direction_key(entry):
        _, items = entry
        roles = {role(item) for item in items}
        return ("in" not in roles, "out" not in roles, min(i["index"] for i in items))

    _, chosen_group = sorted(directions.items(), key=direction_key)[0]
    by_role = {role(item): item for item in chosen_group}
    ordered = sorted(chosen_group, key=lambda item: item["index"])
    charge_item = by_role.get("in", ordered[0])
    slash_item = by_role.get("out", ordered[-1])
    single = None
    if slash_item is charge_item and len(ordered) > 1:
        slash_item = ordered[-1] if clip == "slash" else ordered[0]
        charge_item = ordered[0]
    if slash_item is charge_item:
        single = charge_item
    if single is not None:
        # One segment only: its first half winds up to the held pose and
        # the second half is the released blow.
        item = group[0]
        half = max(1, item["frames"] // 2)
        nodes = []
        if clip == "charge":
            samples = [(item["index"], frame) for frame in range(half + 1)]
        else:
            samples = [(item["index"], frame) for frame in range(half, item["frames"])]
        fps, indices = plan(len(samples), item["fps"], loop=False,
                            target=28.0, max_frames=64)
        for out in indices:
            seq, frame = samples[out]
            node = f"Arms{'Charge' if clip == 'charge' else 'Slash'}{len(nodes):03d}"
            arms_frame(exporter, arms, sword, attach, anim, seq, frame, node)
            nodes.append(node)
        return fps, nodes
    # Exactly one segment: the charge is the direction's `in` (ending in
    # the held pose) and the slash is that same direction's `out`.
    item = charge_item if clip == "charge" else slash_item
    samples = [(item["index"], frame) for frame in range(item["frames"])]
    fps, indices = plan(len(samples), item["fps"], loop=False,
                        target=28.0, max_frames=64)
    nodes = []
    for out in indices:
        seq, frame = samples[out]
        node = f"Arms{'Charge' if clip == 'charge' else 'Slash'}{len(nodes):03d}"
        arms_frame(exporter, arms, sword, attach, anim, seq, frame, node)
        nodes.append(node)
    return fps, nodes


def find_body_model():
    """Full player model: models/npc/player/, 'basic' without 'first'.

    A candidate needs its VVD/VTX companions in rig.files and the locally
    confirmed player_trousers_1 material among its parts.
    """
    candidates = []
    for key in sorted(rig.files):
        base = key.rsplit("/", 1)[-1]
        if not key.endswith(".mdl") or "/models/npc/player/" not in key:
            continue
        if "basic" not in base or "first" in base:
            continue
        stem = key[:-4]
        if stem + ".vvd" not in rig.files or stem + ".dx90.vtx" not in rig.files:
            continue
        candidates.append(key[3:] if key.startswith("mm/") else key)
    for name in candidates:
        try:
            obj = rig.data(name)
        except Exception:
            continue
        labels = {label.lower() for label, _ in obj[3]}
        if "player_trousers_1" in labels and bone_indices(obj, LEG_TOKENS):
            return obj
    raise ValueError("Brak pełnego modelu gracza z player_trousers_1")


def find_body_anim(obj):
    """The model's own basic animation MDL (no 'first'), bones matching."""
    for key in sorted(rig.files):
        base = key.rsplit("/", 1)[-1]
        if not key.endswith(".mdl") or "/models/npc/player/" not in key:
            continue
        if "animation" not in base or "basic" not in base or "first" in base:
            continue
        try:
            anim = rig.get(key)
            check_bones(obj, anim, "player basic")
        except Exception:
            continue
        return anim
    return None


def rotate_about_y(points, mask, pivot, angle):
    out = points.copy()
    if not mask.any():
        return out
    cos, sin = np.cos(angle), np.sin(angle)
    rel = out[mask] - pivot
    out[mask, 0] = pivot[0] + cos * rel[:, 0] + sin * rel[:, 2]
    out[mask, 2] = pivot[2] - sin * rel[:, 0] + cos * rel[:, 2]
    return out


def build_body(exporter: FightExporter, clip: str):
    obj = find_body_model()
    dominant = dominant_bones(obj)
    keep_bones = bone_indices(obj, LEG_TOKENS,
                              extra=lambda low: "spine" in low or "pelvis" in low)
    if not keep_bones:
        raise ValueError("Pełny model gracza nie ma kości nóg")
    vertex_keep = np.isin(dominant, list(keep_bones))

    anim = find_body_anim(obj)
    base_points = None
    walk = None
    if anim is not None:
        found = anim_descriptors(anim)
        walk = pick(found, [("walk",), ("run",), ("move",)])
        idle = pick(found, [("idle",), ("stand",), ("rest",)]) or (found[0] if found else None)
        if idle is not None:
            base_points = posed_points(obj, anim, idle["index"], 0)
    if base_points is None:
        base_points = obj[2][:, 4:7].astype(float).copy()

    # Cut everything above the waist: bone mask first, then a geometric
    # waist line from the base pose bounds.
    waist = float(base_points[:, 2].min()
                  + 0.55 * (base_points[:, 2].max() - base_points[:, 2].min()))
    selections = []
    for label, faces in obj[3]:
        chosen = faces[vertex_keep[faces].all(axis=1)
                       & (base_points[faces, 2] <= waist + 2.0).all(axis=1)]
        if len(chosen):
            selections.append((label, chosen))
    if not selections:
        raise ValueError("Pusta geometria ciała po odcięciu powyżej pasa")

    nodes = []

    def add_frame(points, node):
        out = points.astype(float).copy()
        centre = (out.min(axis=0) + out.max(axis=0)) * 0.5
        out[:, 0] -= centre[0]
        out[:, 1] -= centre[1]
        out[:, 2] -= out[:, 2].min()
        actors.new(exporter.f, node)
        for label, chosen in selections:
            material = exporter.material(label, obj[4], "brown_leather")
            exporter.f.part(mesh.gl(out, (0, 0, 0)), obj[2][:, 10:12],
                            chosen, material)
        nodes.append(node)

    if clip == "body_idle":
        add_frame(base_points, "BodyIdle000")
        return 12.0, nodes

    if walk is not None and anim is not None:
        fps, indices = plan(walk["frames"], walk["fps"], loop=True,
                            target=24.0, max_frames=48)
        for frame in indices:
            add_frame(posed_points(obj, anim, walk["index"], frame),
                      f"BodyWalk{len(nodes):03d}")
        return fps, nodes

    # Fallback: one gentle alternating gait cycle from the base pose.
    # Each leg swings about its hip, the swinging leg bends at the knee
    # and its foot lifts; exactly one cycle is exported.
    bones = obj[1]
    children: dict[int, list[int]] = {}
    for index, (_, parent) in enumerate(bones):
        if parent >= 0:
            children.setdefault(parent, []).append(index)

    def subtree(root):
        result, stack = set(), [root]
        while stack:
            current = stack.pop()
            if current not in result:
                result.add(current)
                stack.extend(children.get(current, []))
        return result

    legs = []
    for index, (name, _) in enumerate(bones):
        low = name.lower()
        if "thigh" in low or ("leg" in low and "calf" not in low):
            legs.append((index, subtree(index)))
    if len(legs) < 2:
        raise ValueError("Brak dwóch nóg do syntezy chodu")
    leg_data = []
    for thigh, members in legs[:2]:
        member_mask = np.isin(dominant, list(members))
        calf = next((i for i in members
                     if "calf" in bones[i][0].lower() or "shin" in bones[i][0].lower()),
                    None)
        calf_mask = (np.isin(dominant, list(subtree(calf)))
                     if calf is not None else np.zeros(len(dominant), bool))
        hip = base_points[member_mask].mean(axis=0) if member_mask.any() else None
        knee = (base_points[calf_mask].mean(axis=0)
                if calf is not None and calf_mask.any() else hip)
        if hip is None:
            raise ValueError("Brak geometrii nogi do syntezy chodu")
        leg_data.append((member_mask, calf_mask, hip, knee))

    frame_count = 24
    for k in range(frame_count):
        phase = 2.0 * np.pi * k / frame_count
        points = base_points.copy()
        for side, (member_mask, calf_mask, hip, knee) in enumerate(leg_data):
            swing = 0.26 * np.sin(phase + side * np.pi)
            points = rotate_about_y(points, member_mask, hip, swing)
            bend = 0.5 * max(0.0, np.sin(phase + side * np.pi - 0.9))
            points = rotate_about_y(points, calf_mask, knee, -bend)
            lift = member_mask & (points[:, 2] < hip[2] - 20.0)
            points[lift, 2] += 2.5 * max(0.0, np.sin(phase + side * np.pi))
        add_frame(points, f"BodyWalk{len(nodes):03d}")
    return 24.0, nodes


def export() -> int:
    verify_source()
    OUT.mkdir(parents=True, exist_ok=True)
    exporter = FightExporter()
    builders = {
        "guard_idle": lambda ex: build_guard(ex, "guard_idle"),
        "guard_walk": lambda ex: build_guard(ex, "guard_walk"),
        "guard_hit": lambda ex: build_guard(ex, "guard_hit"),
        "guard_attack": lambda ex: build_guard(ex, "guard_attack"),
        "guard_attack_alt": lambda ex: build_guard(ex, "guard_attack_alt"),
        "guard_recover": lambda ex: build_guard(ex, "guard_recover"),
        "undead_hit": build_undead_hit,
        "charge": lambda ex: build_hero(ex, "charge"),
        "slash": lambda ex: build_hero(ex, "slash"),
        "quick": lambda ex: build_hero(ex, "quick"),
        "kick": lambda ex: build_hero(ex, "kick"),
        "block": lambda ex: build_hero(ex, "block"),
        "unarmed": lambda ex: build_hero(ex, "unarmed"),
        "body_idle": lambda ex: build_body(ex, "body_idle"),
        "body_walk": lambda ex: build_body(ex, "body_walk"),
    }
    for clip, builder in builders.items():
        exporter.run_clip(clip, builder)

    total = sum(len(item["nodes"]) for item in exporter.clips.values())
    if total > MAX_MESHES:
        exporter.errors["budget"] = f"{total} siatek przekracza budżet {MAX_MESHES}"
    if not exporter.clips:
        raise ValueError("Żaden klip nie został wyeksportowany")

    nodes = [node for item in exporter.clips.values() for node in item["nodes"]]
    glb = OUT / "L00Fight.glb"
    exporter.f.save(glb)
    verify_glb(glb, nodes)
    manifest = {"clips": exporter.clips, "errors": exporter.errors, "meshes": total}
    (OUT / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8")
    print(f"total: {total} siatek, błędów: {len(exporter.errors)}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(export())