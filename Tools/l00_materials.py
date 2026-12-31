"""One-time local L00 export with exact Source materials.

Run from Private/ (as ./ashen convert does). Writes only L00Materials/:
L00Stone.glb and Details.glb with the same mesh names and geometry as the
base conversion, but with per-material Source textures where they can be
resolved exactly. Anything unresolved keeps the existing generic fallback.
The UE import step writes ready.json only after a fully verified import.
"""
import json
import os
import sys
from pathlib import Path

HOST = Path(os.environ.get("RB_HOST", ""))
OUT = Path("L00Materials")


def fail(message):
    print("l00-materials:", message, flush=True)
    raise SystemExit(1)


def glb_names(path):
    with path.open("rb") as stream:
        header = stream.read(20)
        if len(header) < 20 or header[:4] != b"glTF":
            fail(f"{path} is not a GLB")
        size = int.from_bytes(header[12:16], "little")
        doc = json.loads(stream.read(size))
    return [node["name"] for node in doc.get("nodes", []) if node.get("mesh") is not None]


def write_report(world_stats, detail_stats, fitting_stats):
    """Local list of surfaces that did not get their own Source texture."""
    world = world_stats.pop("substitutes")
    notes = world_stats.pop("notes")
    details = sorted(detail_stats.pop("substitutes"),
                     key=lambda row: (-row["triangles"], row["model"], row["name"]))
    used = {}
    for row in details:
        used[row["model"]] = 0
    for name, _, _ in model.props():
        if name in used:
            used[name] += 1
    for row in details:
        row["instances"] = used[row["model"]]
    details += fitting_stats.pop("substitutes")
    faces = world_stats["stats"].get("faces", 0)
    lost = sum(row["faces"] for row in world)
    (OUT / "substitutes.json").write_text(json.dumps(
        dict(world_faces=faces, substituted_faces=lost, world=world,
             details=details, notes=notes), ensure_ascii=False, indent=1) + "\n")
    lines = [f"Zamienniki tekstur L00: {lost} z {faces} ścian świata, "
             f"{len(details)} części detali", ""]
    lines.append("ŚWIAT (od największej powierzchni): ściany | materiał | zamiennik | powód")
    lines += [f"{r['faces']:6} | {r['name']} | {r['substitute']} | {r['reason']}" for r in world]
    lines += ["", "DETALE: sztuki | model | materiał | zamiennik | powód"]
    lines += [f"{r['instances']:6} | {r['model']} | {r['name']} | {r['substitute']} | {r['reason']}"
              for r in details]
    lines += ["", "WŁASNA TEKSTURA, ALE NIEPEŁNA: ściany | materiał | czego brakuje"]
    lines += [f"{r['faces']:6} | {r['name']} | {r['reason']}" for r in notes]
    (OUT / "substitutes.txt").write_text("\n".join(lines) + "\n")
    return dict(world_faces=faces, substituted_faces=lost, world=len(world),
                details=len(details), notes=len(notes))


def main():
    if not HOST or not (HOST / ".ashen-l00-sandbox").exists() or not (HOST / "game").is_dir():
        fail("RB_HOST sandbox copy is unavailable")
    OUT.mkdir(parents=True, exist_ok=True)
    # ready.json stays until the UE import starts, so a failed export keeps
    # the previously imported textures in use.

    from mesh import world
    from actors import extras
    global model
    import model

    world_stats = world(
        output=str(OUT / "L00Stone.glb"),
        manifest=str(OUT / "world.json"),
        resolve_materials=True,
    )
    detail_stats = extras(
        output=str(OUT / "Details.glb"),
        manifest=str(OUT / "props.json"),
        resolve_materials=True,
        existing_props="props.json",
    )
    from moving import fittings
    fitting_stats = fittings(
        output=str(OUT / "Fittings.glb"),
        manifest=str(OUT / "moving.json"),
        resolve_materials=True,
    )
    if json.loads((OUT / "moving.json").read_text()) != json.loads(Path("moving.json").read_text()):
        fail("Fittings differ from moving.json")
    (OUT / "blends.json").write_text(json.dumps(world_stats["blends"]))
    report = write_report(world_stats, detail_stats, fitting_stats)
    # Models that already failed in the original props.json conversion are
    # absent from it and must not stop this export; the strict name check
    # below still fails if a model that props.json does contain is missing.
    stone_names = glb_names(OUT / "L00Stone.glb")
    detail_names = glb_names(OUT / "Details.glb")
    canonical = set(json.loads(Path("props.json").read_text())["paths"].values())
    if not stone_names or any(not name.startswith("Sector") for name in stone_names):
        fail("L00Stone mesh names changed")
    if set(detail_names) != canonical:
        fail("Details mesh names differ from props.json")
    manifest = dict(
        stone=world_stats,
        details={k: v for k, v in detail_stats.items() if k != "errors"},
        fittings=fitting_stats,
        stone_meshes=len(stone_names),
        detail_meshes=len(detail_names),
        substitutes=report,
    )
    (OUT / "manifest.json").write_text(json.dumps(manifest))
    print("l00-materials exported", manifest, flush=True)


if __name__ == "__main__":
    main()
