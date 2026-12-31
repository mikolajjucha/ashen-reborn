"""Export rope spans and UE mesh templates of RB_MAP
(L01_A by default) from RB_HOST.

Reuses the general span/template logic of Tools/l00_ropes.py with the
BSP re-pointed at L01_A (mesh.py loads l00.bsp at import). Same output
format as L00: Private/L01Ropes/{ChainLink,RopeTube,CableTube}.glb and
spans.csv rows "group,template,width,points...". All L01_A spans are
group "static" (no L00 crate/coffin signal groups).
"""
import collections
import os
import sys
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / "Tools"))
from maps import TAG  # noqa: E402

OUT = PROJECT / "Private" / f"{TAG}Ropes"


def main():
    host = Path(os.environ.get("RB_HOST", "")).expanduser()
    if not (host / ".ashen-l00-sandbox").is_file():
        raise SystemExit("Wymagana oznaczona kopia RB_HOST")
    os.environ.setdefault("RB_HOST", str(host.resolve()))
    import chapter
    import mesh
    import model
    chosen, _alt = chapter.select_maps(chapter.ROOT / "mm/gameinfo.txt")
    raw = chosen.read_bytes()
    mesh.b = model.b = raw
    mesh._pakcache = (None, {})

    import l00_ropes
    OUT.mkdir(parents=True, exist_ok=True)
    l00_ropes.OUT = OUT
    for name, material in l00_ropes.MATERIALS.items():
        l00_ropes.write_template(name, material)
    rows = list(l00_ropes.spans())
    temporary = OUT / "spans.tmp"
    with temporary.open("w") as stream:
        for _group, material, width, points in rows:
            template = next((n for n, p in l00_ropes.MATERIALS.items() if material == p),
                            "ChainLink" if "cr_chain" in material else
                            "RopeTube" if material == "cable/rope" else "CableTube")
            coordinates = ",".join(f"{n:.5f}" for n in points.ravel())
            print(f"static,{template},{width:g},{coordinates}", file=stream)
    temporary.replace(OUT / "spans.csv")
    print(TAG + "Ropes", collections.Counter(m for _, m, _, _ in rows), "spans=", len(rows))


if __name__ == "__main__":
    main()
