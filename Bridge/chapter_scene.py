"""Build and package the local scene of RB_MAP (L01_A by default) for the AR02 renderer."""
from __future__ import annotations

import argparse
import csv
import json
import math
import struct
import sys
from pathlib import Path
from typing import Iterable

ROOT = Path(__file__).resolve().parents[1]
PRIVATE = ROOT / "Private"
sys.path.insert(0, str(ROOT / "Tools"))
from maps import MAP, NAME, TAG  # noqa: E402

CHAPTER = PRIVATE / NAME
AR02 = struct.Struct("<4sQI9f3i")

# Fixed Source-coordinate fills along the dark L01_A approach road from the
# entrance to the gate. They are baked world positions (never camera-relative)
# and each sits about 245 units above the measured floor, spaced ~1080 units.
ROAD_FILLS = (
    (-1911.5, -5312.3, 183.6),
    (-2309.8, -4343.0, 120.3),
    (-2244.1, -3288.7, 109.7),
    (-1586.8, -2642.2, 171.4),
    (-574.2, -2418.3, 231.0),
)
ROAD_FILL_INTENSITY = 260

sys.path.insert(0, str(ROOT / "Unreal/Content/Python"))
import rb_wire  # noqa: E402


def _imported(chapter: Path, group: str) -> list[list[str]]:
    """Mesh paths of a map without the Lab import: Tools/l01_materials.sh puts
    every node of the GLB here, with its exact materials."""
    path = chapter / f"assets/{group}.glb"
    props = json.loads((chapter / "props.json").read_text()) if group.endswith("Details") else {}
    if group.endswith("Details") and (props.get("shared") or not path.is_file()):
        # Placement only, or models left to the shared library: all node names.
        names = list(json.loads((chapter / "props.json").read_text())["paths"].values())
    else:
        data = path.read_bytes()
        doc = json.loads(data[20:20 + int.from_bytes(data[12:16], "little")])
        names = [n["name"] for n in doc["nodes"] if n.get("mesh") is not None]
    return [[f"/Game/{TAG}Materials/{group}/{group}/StaticMeshes/{n}.{n}"] for n in names]


def load_scene_inputs(chapter: Path = CHAPTER, private: Path = PRIVATE) -> tuple[dict, list[str]]:
    base = MAP == "l01_a"
    if base:
        stone = json.loads((chapter / "index.json").read_text()).get("L01Stone", [])
        details = json.loads((chapter / "details_index.json").read_text())["L01Details"]
        lab = "/Game/Lab/"
    else:
        stone, details = (_imported(chapter, TAG + group) for group in ("Stone", "Details"))
        lab = f"/Game/{TAG}Materials/"
    lights_source = json.loads((chapter / "lights.json").read_text())
    shared = json.loads((private / "scene.json").read_text())
    rows = []
    for row in stone:
        if not row or not isinstance(row[0], str) or not row[0].startswith(f"{lab}{TAG}Stone/"):
            raise ValueError(f"Niepoprawny wpis {TAG}Stone")
        rows.append([row[0], 0, 0, 0, 0, 0, 0])
    if base and (len(rows) != 79 or len({r[0] for r in rows}) != 79):
        raise ValueError("Indeks L01_A musi zawierać 79 różnych siatek")
    props = json.loads((chapter / "props.json").read_text())
    paths = {row[0].rsplit(".", 1)[-1]: row[0] for row in details}
    if (not paths or len(paths) != len(details) or set(paths) != set(props["paths"].values())
            or any(not path.startswith(f"{lab}{TAG}Details/") for path in paths.values())):
        raise ValueError(f"Niepoprawny indeks {TAG}Details")
    if props["errors"] or len(props["inst"]) + sum(props["skipped_fx"].values()) != props["source_count"]:
        raise ValueError(f"Niepełny eksport statycznych obiektów {NAME}")
    for name, asset in props.get("shared", {}).items():
        paths[name] = f"/Game/SharedProps/{asset}.{asset}"
    for name, position, angles in props["inst"]:
        rows.append([paths[name], *rb_wire.position(position), *rb_wire.angles(angles)])
    lights = []
    for source_position, color in lights_source:
        r, g, b, intensity = map(float, color)
        lights.append([
            *rb_wire.position(source_position),
            *([1.0, 0.43, 0.14] if r > b * 1.3 else [0.49, 0.67, 0.95]),
            min(108, max(12, intensity * 0.12)), 810, int(intensity > 80),
        ])
    if base and len(lights) != 50:
        raise ValueError("Indeks świateł L01_A musi zawierać 50 wpisów")
    # The entrance displacement is outside every BSP point light. Approximate
    # light_environment ambient (145 174 196) in linear RGB, with L00 fill settings.
    ambient = [(channel / 196) ** 2.2 for channel in (145, 174, 196)]
    if base:
        lights.append([*rb_wire.position((10, -2060, 245)), *ambient, 380, 1660, 0])
    for source_position in ROAD_FILLS if base else ():
        lights.append([*rb_wire.position(source_position), *ambient,
                       ROAD_FILL_INTENSITY, 1660, 0])
    poses = list(shared["poses"])
    if not poses:
        raise ValueError("Brak współdzielonych póz")
    return {"rows": rows, "lights": lights, "poses": poses, "moving": []}, poses


def write_scene(chapter: Path = CHAPTER, private: Path = PRIVATE) -> dict:
    scene, _ = load_scene_inputs(chapter, private)
    chapter.mkdir(parents=True, exist_ok=True)
    (chapter / "scene.json").write_text(json.dumps(scene, separators=(",", ":")) + "\n")
    return scene


def _pose_indices(private: Path) -> tuple[int, int]:
    groups = json.loads((private / "poses.json").read_text())
    names = [entry[0] for group in groups.values() for entry in group]
    idle = names.index(groups["Idle"][0][0])
    # Header guard pose is validated by UE even when its visibility flag is clear.
    guard = names.index(groups["Guard"][0][0])
    return idle, guard


def _frame_packet(t: int, state: tuple, idle: int, guard_pose: int) -> bytes | None:
    q, _ms, objects = state
    camera = objects.get(0)
    player = objects.get(1)
    if not camera or camera[1] != "camera" or not player or player[1] != "player":
        return None
    p = camera[2]
    r = camera[3]
    # L01_A has no confirmed first-person weapon/hand animation, and no L00
    # arena props. Hide hands and leave NPC and moving-object flags clear.
    return AR02.pack(b"AR02", t, q, *p, *r, 0, 0, 0, idle, guard_pose, 2)


def _camera(record: tuple[int, tuple, bytes]) -> tuple[tuple, tuple] | None:
    camera = record[1][2].get(0)
    if not camera or camera[1] != "camera" or len(camera) < 4:
        return None
    return tuple(camera[2]), tuple(camera[3])


def _angle_diff(a: tuple, b: tuple) -> float:
    return max(abs((x - y + 180.0) % 360.0 - 180.0) for x, y in zip(a, b))


def _pick_shots(records: list[tuple[int, tuple, bytes]], limit: int = 8) -> list[bytes]:
    seen: set[int] = set()
    views = []
    for record in records:
        _, state, packet = record
        q, ms = state[:2]
        camera = _camera(record)
        if camera is not None and q not in seen:
            seen.add(q)
            views.append((ms, camera, packet))
    if not views:
        return []

    # Ignore a brief vertical camera reset at load, retaining genuine vertical shots.
    start = views[0][0]
    for i, (ms, (_, angles), _) in enumerate(views):
        if ms - start > 100:
            break
        if abs(angles[0]) < 89.99:
            views = views[i:]
            break

    def distance(i: int, j: int) -> float:
        pos, angles = views[i][1]
        other_pos, other_angles = views[j][1]
        return max(math.dist(pos, other_pos) / 24, _angle_diff(angles, other_angles) / 15)

    if limit <= 1 or all(distance(0, i) < 1e-9 for i in range(len(views))):
        return [views[0][2]]

    # Reserve the timed shots before motion can exhaust the gallery budget.
    last = len(views) - 1
    selected = [last]
    if views[last][0] >= start + 7000:
        timed = min(range(len(views)), key=lambda i: abs(views[i][0] - start - 7000))
        if distance(timed, last) >= 1e-9:
            selected.append(timed)
    nearest = [min(distance(i, j) for j in selected) for i in range(len(views))]
    while len(selected) < limit:
        # Keep a distinct opening view, then maximize separation from all chosen views.
        index = 0 if nearest[0] >= 1 / 15 else max(range(len(views)), key=nearest.__getitem__)
        if nearest[index] < 1e-9:
            break
        selected.append(index)
        nearest = [min(d, distance(i, index)) for i, d in enumerate(nearest)]
    return [views[i][2] for i in sorted(selected)]


def _validate_capture_map(path: Path, states: list[tuple]) -> None:
    map_path = path.with_name("map.csv")
    if not map_path.is_file():
        raise ValueError(f"Brak map.csv obok nagrania: {map_path}")
    try:
        with map_path.open(newline="") as stream:
            rows = list(csv.reader(stream))
    except (OSError, csv.Error) as exc:
        raise ValueError(f"Nie można odczytać map.csv: {exc}") from exc
    if len(rows) != len(states):
        raise ValueError("Liczba wierszy map.csv nie odpowiada liczbie próbek frames.bin")
    for index, (row, state) in enumerate(zip(rows, states), 1):
        if len(row) != 2 or not row[0].isdigit():
            raise ValueError(f"Niepoprawny wiersz map.csv nr {index}")
        if row[1] != NAME:
            raise ValueError(f"Nagranie zawiera obcą mapę: {row[1]!r}")
        if int(row[0]) != state[0]:
            raise ValueError(f"Niezgodne q w map.csv w wierszu {index}")


def capture(path: Path, chapter: Path = CHAPTER, private: Path = PRIVATE) -> tuple[int, int]:
    idle, guard_pose = _pose_indices(private)
    samples = list(rb_wire.replay(path))
    _validate_capture_map(path, [state for _t, state in samples])
    records = []
    for t, state in samples:
        packet = _frame_packet(t, state, idle, guard_pose)
        if packet is not None:
            records.append((t, state, packet))
    if not records:
        raise ValueError("Nagranie nie zawiera próbek L01_A z kamerą i graczem")
    loop_data = b"".join(record[2] for record in records)
    shots_data = b"".join(_pick_shots(records))
    chapter.mkdir(parents=True, exist_ok=True)
    (chapter / "loop.bin").write_bytes(loop_data)
    (chapter / "shots.bin").write_bytes(shots_data)
    return len(records), len(shots_data) // AR02.size


def main(argv: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture", type=Path, help="jawne nagranie RB01 z L01_A i kamerą")
    args = parser.parse_args(argv)
    if args.capture:
        frames, shots = capture(args.capture.resolve())
    scene = write_scene()
    result = f"{NAME} scene rows={len(scene['rows'])} lights={len(scene['lights'])} poses={len(scene['poses'])} moving=0"
    if args.capture:
        result += f" capture={frames} gallery={shots}"
    print(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
