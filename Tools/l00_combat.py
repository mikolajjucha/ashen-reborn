"""Export optional L00 combat clips (NPC and first-person arms) to one GLB.

Reads only the marked local RB_HOST copy, bakes real rig poses into static
meshes (the same approach as Tools/actors.py, Tools/strikes.py and
Tools/undead_npc.py) and writes Private/L00Combat/L00Combat.glb plus a
manifest for Unreal/Content/Python/l00_combat_import.py.  Every clip is
optional: a broken clip is isolated in the manifest's error map and never
stops the others.  Nothing outside Private/L00Combat is written.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import struct

import numpy as np

import actors
import codec
from firstperson import camera_space
import mesh
import rig
import model


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "Private" / "L00Combat"
TARGET_FPS = 12.0
MAX_MESHES = 400
MIN_FPS = 6.0

# First-person clips export the whole first_basic model, placed in the
# camera frame by firstperson.camera_space; the UE Hands transform is
# the identity, so no export bias compensates it.
NPC_MODEL = "models/npc/undead/npc_undead.mdl"
NPC_ANIM = "mm/models/npc/undead/npc_undead_animations.mdl"
ARMS_MODEL = "models/npc/player/first_basic.mdl"
SWORD_MODEL = "models/items/weapons/sword_short/sword_short.mdl"
ARMS_BASIC = "mm/models/npc/player/first_animations_basic.mdl"
ARMS_SWORD = "mm/models/npc/player/first_animations_sword.mdl"


def verify_source() -> None:
    host = Path(os.environ["RB_HOST"]).expanduser().resolve()
    marker = host / ".ashen-l00-sandbox"
    bsp = host / "game" / "ashen_r2/maps/l00.bsp"
    if not marker.is_file() or not bsp.is_file():
        raise ValueError("RB_HOST nie wskazuje oznaczonej lokalnej kopii")
    if hashlib.sha256(bsp.read_bytes()).digest() != hashlib.sha256(mesh.b).digest():
        raise ValueError("Parser L00 nie używa BSP wskazanego przez RB_HOST")


def read_bones(mdl_bytes: bytes):
    if mdl_bytes[:4] != b"IDST" or model.I(mdl_bytes, 4) != 44:
        raise ValueError("Niepoprawny nagłówek MDL")
    count = model.I(mdl_bytes, 156)
    offset = model.I(mdl_bytes, 160)
    return [
        (model.st(mdl_bytes, x + model.I(mdl_bytes, x)), model.I(mdl_bytes, x + 4))
        for x in range(offset, offset + count * 216, 216)
    ]


def anim_descriptors(anim_bytes: bytes) -> list[dict]:
    """All (index, name, fps, frames) descriptors of an animation MDL."""
    count = model.I(anim_bytes, 180)
    result = []
    for seq in range(count):
        header = model.I(anim_bytes, 184) + 100 * seq
        name = model.st(anim_bytes, header + model.I(anim_bytes, header + 4))
        fps = float(struct.unpack_from("<f", anim_bytes, header + 8)[0])
        frames = model.I(anim_bytes, header + 16)
        sections = model.I(anim_bytes, header + 52)
        if frames <= 0 or sections:
            continue
        result.append({"index": seq, "name": name, "fps": fps, "frames": frames})
    return result


def descriptor(anim_bytes: bytes, index: int, expected: str | None = None) -> dict:
    for item in anim_descriptors(anim_bytes):
        if item["index"] == index:
            if expected is not None and item["name"] != expected:
                raise ValueError(
                    f"Oczekiwano animacji {expected!r} pod idx={index}, jest {item['name']!r}")
            return item
    raise ValueError(f"Brak animacji idx={index}")


def check_bones(model_obj, anim_bytes: bytes, label: str) -> None:
    if read_bones(anim_bytes) != model_obj[1]:
        raise ValueError(f"Niezgodność kości {label}")


def plan(frames: int, fps: float, loop: bool, target: float = TARGET_FPS,
         max_frames: int = 48):
    """Resample a source clip, keeping duration and the mesh budget.

    The output count never exceeds the source frame count, so a target
    rate above the native rate cannot duplicate poses.
    """
    fps = float(fps) if fps and fps > 0 else target
    duration = frames / fps
    count = max(1, min(max_frames, frames, int(round(duration * target))))
    out_fps = round(count / duration, 3) if duration > 0 else target
    indices = []
    for k in range(count):
        src = int(round(k * fps / out_fps))
        value = src % frames if loop else min(frames - 1, src)
        if not indices or indices[-1] != value:
            indices.append(value)
    if not loop and indices[-1] != frames - 1:
        indices.append(frames - 1)
    if loop and len(indices) > 1 and indices[-1] == indices[0]:
        indices.pop()
    out_fps = round(len(indices) / duration, 3) if duration > 0 else target
    return out_fps, indices


def _vmt_param(vmt_text: str, key: str):
    match = re.search(rf'"{re.escape(key)}"\s+"([^"]+)"', vmt_text, flags=re.IGNORECASE)
    if not match:
        return None
    rel = match.group(1).strip().replace("\\", "/").lstrip("/").lower()
    if not rel.endswith(".vtf"):
        rel += ".vtf"
    return "mm/materials/" + rel


def _local_pair(label: str, dirs):
    key = label.lower()
    for d in dirs:
        folder = d.lower().replace("\\", "/").strip("/")
        vmt_key = f"mm/materials/{folder}/{key}.vmt"
        if vmt_key in codec.files:
            text = codec.get(vmt_key).decode("latin1", errors="replace")
            base = _vmt_param(text, "$baseTexture")
            normal = _vmt_param(text, "$bumpmap")
            if base and base in codec.files:
                return [codec.decode(codec.get(base)),
                        codec.decode(codec.get(normal)) if normal in codec.files else None]
    for d in dirs:
        folder = d.lower().replace("\\", "/").strip("/")
        candidate = f"mm/materials/{folder}/{key}.vtf"
        if candidate in codec.files:
            normal = f"mm/materials/{folder}/{key}_normal.vtf"
            return [codec.decode(codec.get(candidate)),
                    codec.decode(codec.get(normal)) if normal in codec.files else None]
    return None


class Exporter:
    def __init__(self) -> None:
        self.f = actors.init()
        self.f.j["asset"]["generator"] = "Ashen Reborn L00 combat clips (local RB_HOST)"
        self.materials: dict = {}
        self.clips: dict = {}
        self.errors: dict = {}

    def material(self, label: str, dirs, substrate: str) -> int:
        key = (label.lower(), tuple(dirs))
        if key in self.materials:
            return self.materials[key]
        pair = actors.original(label, dirs) or _local_pair(label, dirs)
        name = "Local_" + re.sub(r"[^A-Za-z0-9]+", "_", label) + f"_{len(self.materials)}"
        if pair:
            # Real materials only: exact mode keeps the original albedo
            # and its own normal instead of substitute relief.
            material = mesh.bake(self.f, name, pair[0], pair[1], n=1024,
                                 substrate=substrate, exact=True)
        else:
            material = mesh.bake(self.f, name, None, None, n=1024,
                                 substrate=substrate, exact=True)
        self.materials[key] = material
        return material

    def part(self, obj, points, substrate: str) -> None:
        for label, faces in obj[3]:
            material = self.material(label, obj[4], substrate)
            self.f.part(mesh.gl(points, (0, 0, 0)), obj[2][:, 10:12], faces, material)

    def run_clip(self, clip: str, build) -> None:
        meshes = len(self.f.j["meshes"])
        nodes_before = len(self.f.j["nodes"])
        scene = len(self.f.j["scenes"][0]["nodes"])
        try:
            fps, nodes = build(self)
            if not nodes:
                raise ValueError("Klip nie dał żadnej klatki")
            self.clips[clip] = {"fps": fps, "nodes": nodes}
            print(f"{clip}: {len(nodes)} klatek @ {fps:g} fps", flush=True)
        except Exception as exc:  # A damaged clip never stops the others.
            del self.f.j["meshes"][meshes:]
            del self.f.j["nodes"][nodes_before:]
            del self.f.j["scenes"][0]["nodes"][scene:]
            self.errors[clip] = str(exc)
            print(f"{clip}: POMINIĘTY ({exc})", flush=True)


def npc_points(exporter: Exporter, obj, anim_bytes, seq: int, frame: int):
    posed = rig.skin(obj, rig.pose(anim_bytes, seq, frame))
    if not np.isfinite(posed).all():
        raise ValueError("Nieskończone współrzędne po skinningu")
    return posed


def ground_z(points):
    out = points.copy()
    out[:, 2] -= out[:, 2].min()
    return out


def center_torso(points, ground: bool):
    out = points.copy()
    low, high = out.min(axis=0), out.max(axis=0)
    centre = (low + high) * 0.5
    out[:, 0] -= centre[0]
    out[:, 1] -= centre[1]
    if ground:
        out[:, 2] -= low[2]
    else:
        out[:, 2] -= centre[2]
    return out


def lay_down(points):
    """Return the posed body lying with its underside at Z=0, torso centred.

    An already flat body is only grounded and centred.  A vertical body is
    laid down by rotating its principal (longest) axis onto the ground
    plane, keeping the projected world-up as the new up.
    """
    low, high = points.min(axis=0), points.max(axis=0)
    extent = high - low
    out = points.astype(float).copy()
    if extent[2] > extent[0] and extent[2] > extent[1]:
        centred = out - out.mean(axis=0)
        _, _, vt = np.linalg.svd(centred, full_matrices=False)
        ex = vt[0] / np.linalg.norm(vt[0])
        ez = np.array([0.0, 0.0, 1.0]) - ex * float(np.dot([0.0, 0.0, 1.0], ex))
        if np.linalg.norm(ez) < 1e-6:
            ez = np.array([0.0, 1.0, 0.0]) - ex * float(np.dot([0.0, 1.0, 0.0], ex))
        ez = ez / np.linalg.norm(ez)
        ey = np.cross(ez, ex)
        rotation = np.stack([ex, ey, ez])
        out = centred @ rotation.T + out.mean(axis=0)
    return center_torso(out, ground=True)


def build_npc(exporter: Exporter, clip: str):
    obj = rig.data(NPC_MODEL)
    anim = rig.get(NPC_ANIM)
    check_bones(obj, anim, "npc_undead")

    def frames(prefix, seq, indices, transform):
        nodes = []
        for frame in indices:
            points = transform(npc_points(exporter, obj, anim, seq, frame))
            node = f"{prefix}{len(nodes):03d}"
            actors.new(exporter.f, node)
            exporter.part(obj, points, "brown_leather")
            nodes.append(node)
        return nodes

    if clip == "idle":
        info = descriptor(anim, 2, "@combatidle")
        fps, indices = plan(info["frames"], info["fps"], loop=True,
                            target=16.0, max_frames=56)
        return fps, frames("NpcIdle", 2, indices, ground_z)
    if clip == "fall":
        info = descriptor(anim, 64, "@falling")
        fps, indices = plan(info["frames"], info["fps"], loop=False,
                            target=24.0, max_frames=32)
        return fps, frames("NpcFall", 64, indices,
                           lambda p: center_torso(p, ground=False))
    if clip == "down":
        info = descriptor(anim, 55, "@Die_Impaled")
        # The lying pose is picked geometrically from the first half of
        # Die_Impaled, before any finisher lands: flattest body wins and
        # the earliest near-best frame is kept.  Only that frame ships.
        best = None
        for frame in range(max(1, info["frames"] // 2)):
            points = npc_points(exporter, obj, anim, 55, frame)
            extent = points.max(axis=0) - points.min(axis=0)
            score = float(extent[2] / max(extent[0], extent[1], 1e-6))
            if best is None or score < best[0] - 1e-9:
                best = (score, frame, points)
        _, _, points = best
        node = "NpcDown000"
        actors.new(exporter.f, node)
        exporter.part(obj, lay_down(points), "brown_leather")
        return TARGET_FPS, [node]
    raise ValueError(f"Nieznany klip NPC {clip}")


def dominant_bones(obj):
    """Dominant skin bone per vertex, decoded like rig.skin."""
    a = obj[2]
    ids = a.copy().view("uint8").reshape(-1, 48)[:, 12:16].astype(int)
    weights = a[:, 0:3]
    dominant = np.full(len(a), -1)
    best = np.full(len(a), -1.0)
    for j in range(3):
        valid = ids[:, 3] > j
        better = valid & (weights[:, j] > best)
        dominant[better] = ids[better, j]
        best[better] = weights[better, j]
    return dominant


def bone_indices(obj, tokens, extra=None):
    result = set()
    for index, (name, _) in enumerate(obj[1]):
        low = name.lower()
        if any(token in low for token in tokens) or (extra and extra(low)):
            result.add(index)
    return result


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


def arms_frame(exporter: Exporter, arms, sword, attach, anim, seq: int, frame: int,
               node: str, with_sword: bool = True) -> None:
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


def impale_samples(anim) -> tuple[list, float]:
    """Chain the confirmed Ground_Impal segments 44, 45 and 46 (in/idle/out).

    Every descriptor is validated by name: it must belong to the ground
    impale and must not be a cyclops finisher (47..49).  All three
    segments are exported, so the full drive-in, hold and return show.
    """
    chosen = []
    for index in (44, 45, 46):
        item = descriptor(anim, index)
        name = item["name"].lower()
        if "cyclop" in name or ("ground" not in name and "impal" not in name):
            raise ValueError(
                f"Indeks {index} nie jest segmentem Ground_Impal: {item['name']!r}")
        chosen.append(item)
    fps = chosen[0]["fps"]
    if any(item["fps"] != fps for item in chosen):
        raise ValueError("Segmenty Ground_Impal mają różne fps")
    samples = []
    for position, item in enumerate(chosen):
        start = 0 if position == 0 else 1  # Later segments share the contact frame.
        samples.extend((item["index"], frame) for frame in range(start, item["frames"]))
    return samples, float(fps)


def build_arms(exporter: Exporter, clip: str):
    arms, sword, attach = arms_setup()
    if clip == "impale":
        anim = rig.get(ARMS_SWORD)
        check_bones(arms, anim, "first_animations_sword")
        samples, fps = impale_samples(anim)
        fps, indices = plan(len(samples), fps, loop=False,
                            target=24.0, max_frames=72)
        nodes = []
        for out_index in indices:
            seq, frame = samples[out_index]
            node = f"ArmsImpale{len(nodes):03d}"
            arms_frame(exporter, arms, sword, attach, anim, seq, frame, node)
            nodes.append(node)
        return fps, nodes

    anim = rig.get(ARMS_BASIC)
    check_bones(arms, anim, "first_animations_basic")
    index = 3 if clip == "walk" else 18
    info = descriptor(anim, index)
    fast = clip == "walk"
    fps, indices = plan(info["frames"], info["fps"], loop=True,
                        target=26.0 if fast else 24.0,
                        max_frames=56 if fast else 56)
    prefix = "ArmsWalk" if clip == "walk" else "ArmsRest"
    nodes = []
    for frame in indices:
        node = f"{prefix}{len(nodes):03d}"
        arms_frame(exporter, arms, sword, attach, anim, index, frame, node)
        nodes.append(node)
    return fps, nodes


def verify_glb(path: Path, nodes: list[str]) -> None:
    raw = path.read_bytes()
    if len(raw) < 20:
        raise ValueError("Niekompletny GLB")
    magic, version, total, json_size, chunk_type = struct.unpack_from("<4sIIII", raw)
    if (magic != b"glTF" or version != 2 or total != len(raw)
            or chunk_type != int.from_bytes(b"JSON", "little") or 20 + json_size > len(raw)):
        raise ValueError("Niepoprawny kontener GLB")
    doc = json.loads(raw[20:20 + json_size])
    names = [node.get("name") for node in doc.get("nodes", [])]
    if names != nodes:
        raise ValueError("Niezgodne węzły GLB")
    if not doc.get("materials") or not doc.get("images"):
        raise ValueError("Brak osadzonych materiałów/tekstur w GLB")


def export() -> int:
    verify_source()
    OUT.mkdir(parents=True, exist_ok=True)
    exporter = Exporter()
    builders = {
        "idle": lambda ex: build_npc(ex, "idle"),
        "fall": lambda ex: build_npc(ex, "fall"),
        "down": lambda ex: build_npc(ex, "down"),
        "impale": lambda ex: build_arms(ex, "impale"),
        "walk": lambda ex: build_arms(ex, "walk"),
        "rest": lambda ex: build_arms(ex, "rest"),
    }
    for clip, builder in builders.items():
        exporter.run_clip(clip, builder)

    total = sum(len(item["nodes"]) for item in exporter.clips.values())
    if total > MAX_MESHES:
        exporter.errors["budget"] = f"{total} siatek przekracza budżet {MAX_MESHES}"
        print(f"budget: {total}/{MAX_MESHES} siatek", flush=True)
    if not exporter.clips:
        raise ValueError("Żaden klip nie został wyeksportowany")

    nodes = [node for item in exporter.clips.values() for node in item["nodes"]]
    glb = OUT / "L00Combat.glb"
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
