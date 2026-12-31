"""Verify the locally exported L01_A manifest without launching UE."""
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Unreal/Content/Python"))
import rb_wire


def check_position(row, prefix=""):
    source = row[prefix + "source"]
    expected = list(rb_wire.position(source)) if source is not None else None
    assert row[prefix + "ue_cm"] == expected, row


def main():
    manifest = json.loads((ROOT / "Private/L01_A/manifest.json").read_text())
    entities = manifest["entities"]
    starts = entities["player_starts"]
    assert any(row["source"] == [-603, 1461, 831] for row in starts)
    for group in ("player_starts", "landmarks", "transitions"):
        assert entities[group]
        for row in entities[group]:
            check_position(row)
    bounds = [row["brush_bounds"] for row in entities["transitions"] if row["brush_bounds"]]
    assert bounds
    for brush in bounds:
        check_position(brush, "center_")

    conversion = manifest["coordinate_conversion"]
    assert conversion["origin_source"] == list(rb_wire.ANCHOR)
    assert conversion["ue_axes_from_source"] == ["+X", "-Y", "+Z"]
    assert conversion["source_units_to_centimeters"] == 2.54
    assert conversion["gltf_axes_from_source"] == ["+X", "+Z", "-Y"]
    assert conversion["source_units_to_meters"] == 0.0254
    print("OK • L01_A • pozycje UE zgodne z rb_wire")


if __name__ == "__main__":
    main()
