"""Validate selective L01Details import against local GLB and Source BSP."""
from collections import Counter
import json
from pathlib import Path
import re
import sys

from chapter_index import ROOT, glb_nodes

sys.path.insert(0, str(ROOT / "Tools"))
from chapter_props import read_props


def check(run):
    base = ROOT / "Private/L01_A"
    props = json.loads((base / "props.json").read_text())
    source = read_props()
    effects = Counter(n for n, _, _ in source if n.startswith("models/fx/"))
    expected = [[props["paths"][name], list(p), list(r)] for name, p, r in source if name not in effects]
    if len(source) != 613 or props["source_count"] != len(source) or props["errors"]:
        raise RuntimeError("Niezgodna liczba static props lub błędy eksportu")
    if props["inst"] != expected or props["skipped_fx"] != effects:
        raise RuntimeError("Niezgodność modelu, transformacji BSP lub pominiętych efektów")
    names = {row[0] for row in expected}
    nodes = glb_nodes(base / "assets/L01Details.glb")
    if len(nodes) != len(names) or set(nodes) != names or len(props["paths"]) != len(names):
        raise RuntimeError("Niezgodne siatki L01Details")
    log = (run / "engine.log").read_text(errors="replace")
    report = (run / "report").read_text()
    if "Traceback" in log or re.search(r"\bError:\s", log) or "SAVED" not in report:
        raise RuntimeError("Błąd w logu importu")
    mats = [line.split(maxsplit=1)[1] for line in report.splitlines() if line.startswith("nanite ")]
    if not mats or f"chapter_summary {len(names)} {len(mats)}\n" not in report:
        raise RuntimeError("Brak potwierdzenia materiałów Nanite")
    rows = json.loads((run / "meshes.json").read_text())["L01Details"]
    paths = [row[0] for row in rows]
    if len(rows) != len(names) or {p.rsplit(".", 1)[-1] for p in paths} != names:
        raise RuntimeError("Niepełny import L01Details")
    for path in paths + mats:
        if not path.startswith("/Game/Lab/L01Details/"):
            raise RuntimeError("Obca ścieżka w imporcie")
        file = ROOT / "Unreal/Content" / (path.split(".", 1)[0].removeprefix("/Game/") + ".uasset")
        if not file.is_file():
            raise RuntimeError(f"Brak {file}")
    (base / "details_index.json").write_text(json.dumps({"L01Details": rows}) + "\n")
    print(f"L01Details OK • modele {len(rows)} • materiały Nanite {len(mats)} • instancje {len(expected)}")


if __name__ == "__main__":
    check(Path(sys.argv[1]))
