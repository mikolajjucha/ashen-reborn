#!/usr/bin/env python3
"""Dane fizyki dla UE: Private/Physics/{materials,<MAPA>}.bin (czyta AshenPhysicsData.h).

Parametry brył, więzy i rozpad bierze z tabel Docs/Oryginal/tabele/fizyka-*.json
(Tools/oryginal/fizyka_dane.py), z VPK dokłada tylko to, czego w nich nie ma:
wierzchołki wypukłych części, środek masy, bezwładność i kości ragdolli.
Brył wbudowanych w mapę (func_physbox, func_breakable; "*N") pochodzą z lumpu 29 BSP.

  python3 -I Tools/physics_export.py [--maps L00,L01_A] [--out katalog]

Układ wyjściowy: cm, kg, oś Y odbita (jak Ashen02.cpp). Pliki z danych gry, nie publikować.
"""
import argparse
import json
import math
import re
import struct
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Tools/oryginal"))
from dane_lib import TAB, Bsp, kd, keyvalues, map_entities, static_props, vpk  # noqa: E402

GRAVITY, STEP = -1524.0, 0.015        # fizyka-1 §2: sv_gravity 600 j./s², tick 0,015 s
ROT_FLOOR = 0.05                      # fizyka-1 §4: minimum osi = norma(J) × 0,05
# Modele tworzone przez kod gry, bez wpisu w encjach: dołączane do każdej mapy.
COMMON = ("models/items/weapons/", "models/items/armors/", "models/fx/bloodgibs/")
# Proba.bin: modele odbioru (fizyka-1 §12.1); wood_barrel_01 nie stoi na żadnej mapie.
TEST = ("models/props/furnitures/humans/wood_barrel_01.phy", "models/props/furnitures/humans/chests/crate01.phy",
        "models/npc/guard/npc_guard.phy")


def s(text):
    b = str(text).encode("utf-8")
    return struct.pack("<H", len(b)) + b


def ue_point(p):
    """Punkt IVP (m) -> UE (cm), fizyka-1 §3."""
    return (100.0 * p[0], -100.0 * p[2], -100.0 * p[1])


def hulls(data, start, end):
    """Wypukłe części jednej bryły VPHY: (środek masy, bezwładność jednostkowa, [punkty]).
    To samo przejście drzewa co solid() w fizyka_silnik.py, ale z geometrią."""
    tag, ver, typ, size = struct.unpack_from("<4sHHI", data, start)
    base = start + 28
    if (tag, ver, typ) != (b"VPHY", 256, 0) or data[base + 44:base + 48] != b"IVPS":
        return None
    limit = base + size
    if limit > end:
        raise ValueError("IVPS poza blokiem")
    com = struct.unpack_from("<3f", data, base)
    unit = struct.unpack_from("<3f", data, base + 12)
    stack = [base + struct.unpack_from("<i", data, base + 32)[0]]
    seen, out = set(), []
    while stack:
        node = stack.pop()
        if node in seen or node < base or node + 28 > limit:
            raise ValueError("zepsute drzewo IVPS")
        seen.add(node)
        right, offset = struct.unpack_from("<ii", data, node)
        if right:
            # prawe dziecko na stos pierwsze: części w kolejności z pliku
            stack.extend((node + right, node + 28))
            continue
        ledge = node + offset
        verts = ledge + struct.unpack_from("<i", data, ledge)[0]
        n = struct.unpack_from("<H", data, ledge + 12)[0]
        ids = set()
        for t in range(ledge + 16, ledge + 16 * (n + 1), 16):
            ids.update(struct.unpack_from("<H2xH2xH", data, t + 4))
        pts = []
        for i in sorted(ids):
            p = verts + i * 16
            if p < base or p + 12 > limit:
                raise ValueError("punkt poza IVPS")
            q = struct.unpack_from("<3f", data, p)
            if not all(map(math.isfinite, q)):
                raise ValueError("nieskończony punkt")
            pts.append(ue_point(q))
        out.append(pts)
    return com, unit, out


def bones(mdl):
    """Nazwa kości -> (kwaternion, pozycja) pozy spoczynkowej w układzie modelu, UE."""
    if mdl[:4] != b"IDST" or struct.unpack_from("<i", mdl, 4)[0] != 44:
        return {}
    count, at = struct.unpack_from("<2i", mdl, 156)
    out = {}
    for k in range(count):
        x = at + k * 216
        off = x + struct.unpack_from("<i", mdl, x)[0]
        name = mdl[off:mdl.index(b"\0", off)].decode("latin1").lower()
        m = struct.unpack_from("<12f", mdl, x + 96)          # poseToBone 3x4
        rot = [[m[c * 4 + r] for c in range(3)] for r in range(3)]   # odwrotność = transpozycja
        tr = [-sum(rot[r][c] * m[c * 4 + 3] for c in range(3)) for r in range(3)]
        sg = (1, -1, 1)
        rot = [[sg[r] * sg[c] * rot[r][c] for c in range(3)] for r in range(3)]
        out[name] = (quat(rot), tuple(2.54 * sg[i] * tr[i] for i in range(3)))
    return out


def quat(m):
    """Macierz obrotu (kolumny = osie) -> (x, y, z, w), konwencja FQuat."""
    t = m[0][0] + m[1][1] + m[2][2]
    if t > 0:
        r = math.sqrt(1 + t) * 2
        q = ((m[2][1] - m[1][2]) / r, (m[0][2] - m[2][0]) / r, (m[1][0] - m[0][1]) / r, r / 4)
    else:
        i = max(range(3), key=lambda a: m[a][a])
        j, k = (i + 1) % 3, (i + 2) % 3
        r = math.sqrt(max(1e-12, 1 + m[i][i] - m[j][j] - m[k][k])) * 2
        v = [0.0, 0.0, 0.0]
        v[i] = r / 4
        v[j] = (m[j][i] + m[i][j]) / r
        v[k] = (m[k][i] + m[i][k]) / r
        q = (v[0], v[1], v[2], (m[k][j] - m[j][k]) / r)
    n = math.sqrt(sum(a * a for a in q))
    return tuple(a / n for a in q)


def inertia_ue(mass, mult, unit):
    """Przekątna bezwładności w kg·cm², osie UE (IVP Y i Z zamienione)."""
    mult = mult if mult > 0 else 1.0
    j = [mass * mult * unit[i] for i in (0, 2, 1)]
    floor = math.sqrt(sum(a * a for a in j)) * ROT_FLOOR
    return tuple(1e4 * max(a, floor) for a in j)


def solid_record(meta, geo, bind):
    com, unit, parts = geo
    mass = min(50000.0, max(0.1, float(meta.get("masa") or 1.0)))
    q, t = bind or ((0.0, 0.0, 0.0, 1.0), (0.0, 0.0, 0.0))
    out = [s(meta.get("nazwa", "")), s(meta.get("surfaceprop", "")),
           struct.pack("<f3f3f2f3ff4f3fH", mass,
                       *inertia_ue(mass, float(meta.get("inertia", 1.0)), unit), *ue_point(com),
                       float(meta.get("damping", 0)), float(meta.get("rotdamping", 0)),
                       *(meta.get("drag_axis_areas") or (0, 0, 0)), float(meta.get("volume", 0)),
                       *q, *t, len(parts))]
    for pts in parts:
        out.append(struct.pack("<H", len(pts)))
        out.extend(struct.pack("<3f", *p) for p in pts)
    return b"".join(out)


def phy_blocks(data, pos, count):
    for _ in range(count):
        n, = struct.unpack_from("<i", data, pos)
        yield pos + 4, pos + 4 + n
        pos += 4 + n


class Models:
    """Rekordy binarne modeli z VPK, liczone raz i współdzielone przez mapy."""

    def __init__(self):
        self.v = vpk()
        table = json.loads((TAB / "fizyka-modele.json").read_text("utf-8"))["modele"]
        self.table = {k.lower(): v for k, v in table.items()}
        self.cache, self.errors, self.mismatch = {}, [], []

    def record(self, key):
        """key: 'models/....phy' małymi literami. Zwraca (bajty, [klucze odłamków]) lub None."""
        if key not in self.cache:
            self.cache[key] = None
            if key in self.table and "mm/" + key in self.v.files:
                try:
                    self.cache[key] = self._build(key)
                except (ValueError, struct.error, IndexError, KeyError) as e:
                    self.errors.append(f"{key}: {e}")
        return self.cache[key]

    def _build(self, key):
        meta = self.table[key]
        raw = self.v.get("mm/" + key)
        size, _, count, _ = struct.unpack_from("<4i", raw, 0)
        geo = [hulls(raw, a, b) for a, b in phy_blocks(raw, size, count)]
        entries = {e["i"]: e for e in meta.get("solidy", [])}
        joints = meta.get("ragdollconstraint") or []
        mdl = "mm/" + key[:-4] + ".mdl"
        bind = bones(self.v.get(mdl)) if joints and mdl in self.v.files else {}
        out_solids = []
        for i, g in enumerate(geo):
            if g is None:
                raise ValueError(f"bryła {i} nie jest wielościanem IVPS")
            e = entries.get(i, {})
            b = bind.get(e.get("nazwa", "").lower())
            if joints and b is None:
                self.mismatch.append(f"{key}: brak kości {e.get('nazwa')}")
            out_solids.append(solid_record(e, g, b))
        walked = sum(len(g[2]) for g in geo)
        if walked != meta.get("ledges") or len(geo) != meta.get("bryl"):
            self.mismatch.append(f"{key}: bryły/części {len(geo)}/{walked}, tabela {meta.get('bryl')}/{meta.get('ledges')}")
        out_joints = []
        for j in joints:
            if j["parent"] >= len(geo) or j["child"] >= len(geo):
                continue
            x, y, z = j["x"], j["y"], j["z"]
            # odbicie Y: obrót wokół X i Z zmienia znak, wokół Y nie
            lo, hi = (-x[1], y[0], -z[1]), (-x[0], y[1], -z[0])
            out_joints.append(struct.pack("<2h9f", j["parent"], j["child"], *lo, *hi, x[2], y[2], z[2]))
        breaks, pieces = [], []
        for b in meta.get("break") or []:
            name = str(b.get("model", "")).replace("\\", "/").strip("/").lower()
            if not name:
                continue
            name = name[:-4] if name.endswith(".mdl") else name
            piece = (name if name.startswith("models/") else "models/" + name) + ".phy"
            fade = b.get("fadetime", b.get("fade", 0))
            breaks.append(s(piece[:-4] + ".mdl") + struct.pack("<fB", float(fade or 0), int(bool(b.get("debris", 0)))))
            pieces.append(piece)
        pd = meta.get("mdl_prop_data") or {}
        head = s(key[:-4] + ".mdl") + s(pd.get("base", "")) + struct.pack(
            "<Bfi3H", int(bool(meta.get("concave"))) | (2 if joints else 0),
            float(meta.get("totalmass") or 0), int(pd.get("health", 0) or 0),
            len(out_solids), len(out_joints), len(breaks))
        return head + b"".join(out_solids + out_joints + breaks), pieces


def brush_records(bsp):
    """Bryły encji pędzlowych z lumpu 29 (physcollide); model 0 to świat, pomijany."""
    d = bsp.lump(29)
    p, out = 0, []
    while p + 16 <= len(d):
        index, data_size, key_size, count = struct.unpack_from("<4i", d, p)
        p += 16
        if index < 0:
            break
        blocks = list(phy_blocks(d, p, count))
        p += data_size
        text = d[p:p + key_size].decode("latin1").strip("\0")
        p += key_size
        if index == 0:
            continue
        entries = {}
        for k, v in keyvalues(text):
            if k.lower() in ("solid", "staticsolid") and isinstance(v, list):
                e = kd(v)
                entries[int(e.get("index", len(entries)))] = e
        solids = []
        for i, (a, b) in enumerate(blocks):
            g = hulls(d, a, b)
            if g is None:
                continue
            e = entries.get(i, {})
            meta = dict(nazwa="", surfaceprop=e.get("surfaceprop", ""), masa=float(e.get("mass", 0) or 0),
                        damping=float(e.get("damping", 0) or 0), rotdamping=float(e.get("rotdamping", 0) or 0),
                        inertia=float(e.get("inertia", 1) or 1), volume=float(e.get("volume", 0) or 0))
            solids.append(solid_record(meta, g, None))
        if solids:
            mass = sum(float(e.get("mass", 0) or 0) for e in entries.values())
            out.append(s("*%d" % index) + s("") + struct.pack("<Bfi3H", 0, mass, 0, len(solids), 0, 0)
                       + b"".join(solids))
    return out


def map_models(name, models):
    """Klucze .phy używane przez mapę (encje, propy statyczne z kolizją) i rekordy pędzli."""
    ents, _, bsp = map_entities(name)
    keys = set()

    def add(path):
        path = path.replace("\\", "/").lower().strip()
        if path.endswith(".mdl"):
            keys.add((path if path.startswith("models/") else "models/" + path)[:-4] + ".phy")

    for ent in ents:
        for _, value in ent:
            if value.lower().endswith(".mdl"):
                add(value)
    for prop in static_props(bsp)[0]:
        if prop[4]:
            add(prop[0])
    keys.update(k for k in models.table if k.startswith(COMMON))
    return keys, brush_records(bsp)


def write_materials(out):
    d = json.loads((TAB / "fizyka-powierzchnie.json").read_text("utf-8"))["powierzchnie"]
    rows = [struct.pack("<4sIffI", b"APM1", 1, GRAVITY, STEP, len(d))]
    for name, e in sorted(d.items(), key=lambda a: a[1]["indeks"]):
        v = e["rozwiniete"]
        rows.append(s(name) + struct.pack(
            "<6f", float(v.get("friction", 0.8)), float(v.get("elasticity", 0.25)),
            float(v.get("density", 2000)), float(v.get("dampening", 0)),
            2.54 * float(v.get("thickness", 0)), float(v.get("jumpfactor", 1))))
    (out / "materials.bin").write_bytes(b"".join(rows))
    return len(d)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--maps", help="lista map po przecinku; domyślnie wszystkie z Bridge/maps.h")
    ap.add_argument("--out", default=str(ROOT / "Private/Physics"))
    args = ap.parse_args()
    t0 = time.time()
    known = re.findall(r'ASHEN_MAP\("([^"]+)"', (ROOT / "Bridge/maps.h").read_text("utf-8"))
    names = args.maps.split(",") if args.maps else known
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    print("materiały:", write_materials(out))
    models = Models()
    used = set()
    for name in names:
        keys, brushes = map_models(name.lower(), models)
        queue, done, records = sorted(keys), set(), []
        while queue:                                  # odłamki break{} rekurencyjnie
            key = queue.pop()
            if key in done:
                continue
            done.add(key)
            r = models.record(key)
            if r:
                records.append(r[0])
                queue.extend(r[1])
                used.add(key)
        records.sort()
        blob = struct.pack("<4sII", b"APH1", 1, len(records) + len(brushes)) + b"".join(records + brushes)
        (out / (name + ".bin")).write_bytes(blob)
        print(f"{name:7s} modele {len(records):4d}  pędzle {len(brushes):3d}  {len(blob) / 1024:7.1f} KiB")
    # Ciała postaci z odciętymi częściami: gra podmienia model dopiero przy śmierci, więc
    # mapy go nie znają. Jeden plik dla wszystkich map (AshenRagdoll.h).
    dolls = sorted(r[0] for k in models.table if k.startswith("models/npc/") for r in [models.record(k)] if r)
    (out / "Ragdolls.bin").write_bytes(struct.pack("<4sII", b"APH1", 1, len(dolls)) + b"".join(dolls))
    print(f"ciała postaci: {len(dolls)}")
    test = [models.record(k)[0] for k in TEST]
    (out / "Proba.bin").write_bytes(struct.pack("<4sII", b"APH1", 1, len(test)) + b"".join(test))
    print(f"różnych modeli: {len(used)}; błędy: {len(models.errors)}; niezgodności z tabelą: {len(models.mismatch)}; "
          f"czas {time.time() - t0:.1f} s")
    for line in (models.errors + sorted(set(models.mismatch)))[:20]:
        print("  ", line)
    return 1 if models.errors else 0


if __name__ == "__main__":
    sys.exit(main())
