"""Validate the selective UE import of the prebuilt L01_A GLB."""
import json
import re
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def glb_nodes(path):
    blob = path.read_bytes()
    if len(blob) < 20 or blob[:4] != b"glTF":
        raise RuntimeError(f"Niepoprawny GLB: {path}")
    version, total, json_size = struct.unpack_from("<III", blob, 4)
    if version != 2 or total != len(blob) or blob[16:20] != b"JSON":
        raise RuntimeError("Niepoprawny nagłówek GLB L01_A")
    doc = json.loads(blob[20:20 + json_size])
    return [n["name"] for n in doc.get("nodes", []) if n.get("mesh") is not None]


def main():
    run, base = map(lambda value: Path(value).resolve(), sys.argv[1:3])
    report_path, log_path = run / "report", run / "engine.log"
    meshes_path = run / "meshes.json"
    for path in (report_path, log_path, meshes_path):
        if not path.is_file():
            raise RuntimeError(f"Brak pliku zabezpieczającego import: {path.name}")

    report = report_path.read_text(errors="replace")
    log = log_path.read_text(errors="replace")
    if "SAVED" not in report or "chapter_summary 79 5" not in report:
        raise RuntimeError("Raport UE nie potwierdza zapisu 79 siatek i 5 materiałów")
    if "Traceback" in log or re.search(r"\bError:\s", log):
        raise RuntimeError("Log UE zawiera błąd lub traceback")

    expected = glb_nodes(base / "assets/L01Stone.glb")
    canonical = {f"L01_A_Sector{i:03d}" for i in range(79)}
    if len(expected) != 79 or set(expected) != canonical:
        raise RuntimeError("GLB nie zawiera oczekiwanego zestawu 79 sektorów")
    data = json.loads(meshes_path.read_text())
    rows = data.get("L01Stone", [])
    paths = [row[0] for row in rows]
    names = [path.rsplit(".", 1)[-1] for path in paths]
    if len(rows) != 79 or len(set(names)) != 79 or set(names) != canonical:
        raise RuntimeError("Raport UE nie zawiera kompletu ścieżek siatek")

    content = ROOT / "Unreal/Content"
    missing = []
    for asset in paths:
        package = asset.split(".", 1)[0].removeprefix("/Game/")
        file = content / (package + ".uasset")
        if not file.is_file():
            missing.append(str(file.relative_to(ROOT)))
    if missing:
        raise RuntimeError("Brak plików UE: " + ", ".join(missing[:8]))

    material_lines = [line for line in report.splitlines() if line.startswith("nanite ")]
    material_paths = [line.split(maxsplit=1)[1] for line in material_lines]
    if len(material_paths) != 5 or any(not p.startswith("/Game/Lab/L01Stone/") or "/Materials/" not in p for p in material_paths):
        raise RuntimeError("Raport nie potwierdza flag Nanite dla 5 materiałów GLB")
    for asset in material_paths:
        package = asset.split(".", 1)[0].removeprefix("/Game/")
        if not (content / (package + ".uasset")).is_file():
            raise RuntimeError("Brak zaimportowanego materiału: " + package)

    index = base / "index.json"
    index.write_text(json.dumps({"L01Stone": rows}, separators=(",", ":")) + "\n")
    saved = json.loads(index.read_text())
    if len(saved["L01Stone"]) != 79:
        raise RuntimeError("Nie udało się zapisać osobnego indeksu L01_A")
    print("CHAPTER OK meshes=79 materials=5 index=Private/L01_A/index.json")


if __name__ == "__main__":
    main()
