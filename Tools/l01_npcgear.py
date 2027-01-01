"""Hełmy i tarcze NPC (etap A4): sztywne siatki RIG1 dla AshenRig.h.

Gra trzyma je jako osobne encje weapon_mm_helmet_* / weapon_mm_shield_*
przypięte do przyczepów `Helmet` / `LeftShield`. Wierzchołki zapisujemy już
w układzie przyczepu (poza klatki 0 modelu), więc UE przypina je bez obrotów.
Uruchomienie: bash Tools/l01_npcgear.sh
"""
from __future__ import annotations

import json
import struct
import sys
from pathlib import Path

import numpy as np

import model
import rig
import rig_export as R

OUT = Path(__file__).resolve().parents[1] / "Private" / "L01Gear"
# L01_A: tylko strażnik (Docs/Oryginal/tabele/dane-osprzet.json). Kolejne mapy:
# dopisać tu i w tabeli nic więcej, UE i wtyczka rozpoznają model po skrócie.
MODELS = [
    "models/items/armors/helmets/helmet_guard.mdl",
    "models/items/armors/shield_guard/shield_guard.mdl",
]


def export(path: str) -> dict:
    obj = model.data(path)
    raw, verts, parts = obj[0], obj[2], obj[3]
    bones = R.bone_records(raw)
    if len(bones) != 1:
        raise ValueError(f"{path}: oczekiwana jedna kość, jest {len(bones)}")
    place = rig.pose(raw, 0, 0)[0] @ np.vstack(
        [np.array(bones[0]["pose_to_bone"]).reshape(3, 4), [0, 0, 0, 1]])
    pos = verts[:, 4:7] @ place[:3, :3].T + place[:3, 3]
    nrm = verts[:, 7:10] @ place[:3, :3].T
    indices = np.concatenate([f.reshape(-1) for _, f in parts]).astype("<u4")
    buf = bytearray(b"RIG1" + struct.pack("<7I", 1, 1, len(verts), len(indices), len(parts), 0, 0))
    buf += R._name("static", 32) + struct.pack("<i12f", -1, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0)
    for i in range(len(verts)):
        buf += struct.pack("<3f3f2f4B4f", *pos[i], *nrm[i], *verts[i, 10:12], 0, 0, 0, 0, 1, 0, 0, 0)
    buf += indices.tobytes()
    first = 0
    for name, faces in parts:
        buf += R._name(name, 64) + struct.pack("<2I", first, len(faces) * 3)
        first += len(faces) * 3
    file = Path(path).stem + ".rig"
    (OUT / file).write_bytes(bytes(buf))
    print(f"{file}: wierzchołki={len(verts)} indeksy={len(indices)} "
          f"min={pos.min(0).round(2).tolist()} max={pos.max(0).round(2).tolist()}")
    return {"file": file, "textures": R.export_textures(path, obj)}


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    R.OUT = OUT  # export_textures pisze PNG obok plików .rig
    models = {}
    for path in MODELS:
        try:
            models[path] = export(path)
        except (KeyError, ValueError) as error:
            # Brak danych = brak elementu, reszta działa.
            print(f"brak elementu {path}: {error}", file=sys.stderr)
    (OUT / "manifest.json").write_text(json.dumps({"models": models}, indent=1))
    return 0 if models else 1


if __name__ == "__main__":
    sys.exit(main())
