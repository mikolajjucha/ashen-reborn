#!/usr/bin/env python3
"""Porownanie torow ruchu: nagranie Source (an01.bin) kontra tor UE (CSV).

Formaty wejscia (Docs/ANIMACJA.md): an01.bin = powtarzane <u32 dlugosc><datagram
PS01|AN01>; AN01 moze konczyc sie blokiem RG01 (ciala prop_ragdoll, kosci
fizyczne w swiecie Source). Jednostki: pozycje Source (1 j. = 2,54 cm),
katy w stopniach (pitch,yaw,roll), czas z pola ms datagramu.

CSV toru (ten sam format dla Source i UE, 1 wiersz = 1 probka):
  t,q,kind,id,serial,bone,model,x,y,z,pitch,yaw,roll,vx,vy,vz,speed
  kind=an01 (rekord encji, bone=-1) albo kind=rg01 (kosc fizyczna ciala)
  t [s] od pierwszej probki pliku; predkosci [j.Source/s] z roznic skonczonych.

Uzycie:
  physics_compare.py extract an01.bin tor.csv [--q-from N] [--q-to N]
                         [--kind an01,rg01] [--id N]
  physics_compare.py compare tor_source.csv tor_ue.csv [--out wynik.csv]
                         [--png wykres.png] [--track PODCIAG]

Metryki porownania (na wspolnym czasie, tor UE interpolowany liniowo):
  czas_spadku_s: od probki o najwyzszym z przed spoczynkiem do spoczynku
                 (spoczynek = predkosc < prog przez reszte toru),
  droga: suma dlugosci odcinkow toru, predkosc_koncowa: speed w ostatniej
  probce przed spoczynkiem, polozenie_spoczynku: mediana ostatnich 10%
  probek, odchyłka: euklidesowa miedzy torami (max i srednia).
"""
import argparse, csv, math, struct, sys
from collections import defaultdict

HDR = struct.Struct("<4sIII")          # AN01: magic,q,ms,count
REC = struct.Struct("<iiIiffIi3f3fII")  # 64 B, Docs/ANIMACJA.md
BLK = struct.Struct("<4sI")
RGH = struct.Struct("<iiIiiI")         # 24 B naglowek obiektu RG01
RGB = struct.Struct("<i6f")            # 28 B kosc RG01
FIELDS = ["t","q","kind","id","serial","bone","model","x","y","z",
          "pitch","yaw","roll","vx","vy","vz","speed"]
CM = 2.54  # cm na jednostke Source


def iter_datagrams(path):
    with open(path, "rb") as f:
        data = f.read()
    off = 0
    while off + 4 <= len(data):
        n, = struct.unpack_from("<I", data, off)
        off += 4
        if n <= 0 or off + n > len(data):
            break
        yield data[off:off + n]
        off += n


def parse_an01(pkt):
    """Zwraca (q, ms, rekordy, ciala) albo None dla nie-AN01 / blednych."""
    if len(pkt) < HDR.size or pkt[:4] != b"AN01":
        return None
    _, q, ms, count = HDR.unpack_from(pkt)
    if count > 32 or len(pkt) < HDR.size + REC.size * count:
        return None
    end = HDR.size + REC.size * count
    recs = list(REC.iter_unpack(pkt[HDR.size:end]))
    # bloki AL01/AP01 pomijamy po rozmiarach (jak Bridge/anim_probe.py)
    for tag, fmt, limit in ((b"AL01", struct.Struct("<iiiifffI"), 128),
                            (b"AP01", struct.Struct("<ii24f"), 32)):
        if pkt[end:end + 4] == tag:
            if end + BLK.size > len(pkt):
                return None
            _, size = BLK.unpack_from(pkt, end)
            if size > limit:
                return None
            end += BLK.size + size * fmt.size
            if end > len(pkt):
                return None
    bodies = []
    if pkt[end:end + 4] == b"RG01":
        if end + BLK.size > len(pkt):
            return None
        _, nobj = BLK.unpack_from(pkt, end)
        end += BLK.size
        if not 1 <= nobj <= 16:
            return None
        for _ in range(nobj):
            if end + RGH.size > len(pkt):
                return None
            eid, ser, model, nid, nser, nb = RGH.unpack_from(pkt, end)
            end += RGH.size
            if not 1 <= nb <= 32 or end + RGB.size * nb > len(pkt):
                return None
            bones = list(RGB.iter_unpack(pkt[end:end + RGB.size * nb]))
            end += RGB.size * nb
            bodies.append((eid, ser, model, nid, nser, bones))
    return q, ms, recs, bodies


def extract(path, q_from=None, q_to=None, kinds=("an01", "rg01"), only_id=None):
    rows, t0, last_ms = [], None, None
    for pkt in iter_datagrams(path):
        parsed = parse_an01(pkt)
        if not parsed:
            continue
        q, ms, recs, bodies = parsed
        if q_from is not None and q < q_from:
            continue
        if q_to is not None and q > q_to:
            continue
        if t0 is None:
            t0, last_ms = ms, ms
        dt_ms = (ms - t0) & 0xFFFFFFFF
        if dt_ms > 0x7FFFFFFF:  # cofniety zegar nowej generacji: nie zgaduj
            continue
        t = dt_ms / 1000.0
        if "an01" in kinds:
            for r in recs:
                eid, ser, model = r[0], r[1], r[2]
                if only_id is not None and eid != only_id:
                    continue
                rows.append(dict(t=t, q=q, kind="an01", id=eid, serial=ser,
                                 bone=-1, model=model, x=r[8], y=r[9], z=r[10],
                                 pitch=r[11], yaw=r[12], roll=r[13]))
        if "rg01" in kinds:
            for eid, ser, model, nid, nser, bones in bodies:
                if only_id is not None and eid != only_id and nid != only_id:
                    continue
                for b in bones:
                    rows.append(dict(t=t, q=q, kind="rg01", id=eid, serial=ser,
                                     bone=b[0], model=model, x=b[1], y=b[2], z=b[3],
                                     pitch=b[4], yaw=b[5], roll=b[6]))
    add_velocities(rows)
    return rows


def track_key(r):
    return (r["kind"], int(r["id"]), int(r["serial"]), int(r["bone"]))


def add_velocities(rows):
    by = defaultdict(list)
    for r in rows:
        by[track_key(r)].append(r)
    for tr in by.values():
        tr.sort(key=lambda r: r["t"])
        for i, r in enumerate(tr):
            p = tr[i - 1] if i else r
            n = tr[i + 1] if i + 1 < len(tr) else r
            dt = n["t"] - p["t"]
            if dt <= 1e-9 or dt > 1.0:
                r.update(vx=0.0, vy=0.0, vz=0.0, speed=0.0)
            else:
                vx, vy, vz = ((n["x"] - p["x"]) / dt, (n["y"] - p["y"]) / dt,
                              (n["z"] - p["z"]) / dt)
                r.update(vx=vx, vy=vy, vz=vz,
                         speed=math.sqrt(vx * vx + vy * vy + vz * vz))
    rows.sort(key=lambda r: (r["t"], track_key(r)))


def write_csv(rows, path):
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        for r in rows:
            w.writerow({k: (f"{r[k]:.6f}" if isinstance(r[k], float) else r[k])
                        for k in FIELDS})


def read_csv(path):
    rows = []
    with open(path, newline="") as f:
        for r in csv.DictReader(f):
            rows.append({k: (r[k] if k == "kind" else
                             int(r[k]) if k in ("q", "id", "serial", "bone", "model")
                             else float(r[k])) for k in FIELDS})
    add_velocities(rows)  # predkosc zawsze z pozycji, nie z pliku drugiej strony
    return rows


def rest_index(tr, prog=5.0):
    """Pierwszy indeks, od ktorego predkosc juz nie rosnie ponad prog."""
    for i in range(len(tr)):
        if all(r["speed"] < prog for r in tr[i:]):
            return i
    return len(tr) - 1


def metrics(tr):
    if not tr:
        return None
    ri = rest_index(tr)
    peak = max(range(ri + 1), key=lambda i: tr[i]["z"])
    droga = sum(math.dist((a["x"], a["y"], a["z"]), (b["x"], b["y"], b["z"]))
                for a, b in zip(tr, tr[1:]))
    tail = tr[max(0, int(len(tr) * 0.9)):]
    med = lambda k: sorted(r[k] for r in tail)[len(tail) // 2]
    return dict(probek=len(tr), czas_spadku_s=tr[ri]["t"] - tr[peak]["t"],
                droga=droga, predkosc_koncowa=tr[ri]["speed"],
                spoczynek=(med("x"), med("y"), med("z")), spoczynek_t=tr[ri]["t"])


def interp(tr, t):
    if t <= tr[0]["t"]:
        return tr[0]
    if t >= tr[-1]["t"]:
        return tr[-1]
    lo, hi = 0, len(tr) - 1
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if tr[mid]["t"] <= t:
            lo = mid
        else:
            hi = mid
    a, b = tr[lo], tr[hi]
    f = (t - a["t"]) / (b["t"] - a["t"]) if b["t"] > a["t"] else 0.0
    return {k: a[k] + (b[k] - a[k]) * f for k in ("x", "y", "z")}


def compare(ref_rows, ue_rows):
    ref, ue = defaultdict(list), defaultdict(list)
    for r in ref_rows:
        ref[track_key(r)].append(r)
    for r in ue_rows:
        ue[track_key(r)].append(r)
    out = []
    for key in sorted(set(ref) & set(ue)):
        a, b = sorted(ref[key], key=lambda r: r["t"]), sorted(ue[key], key=lambda r: r["t"])
        devs = [math.dist((r["x"], r["y"], r["z"]),
                          (lambda p: (p["x"], p["y"], p["z"]))(interp(b, r["t"])))
                for r in a if b[0]["t"] <= r["t"] <= b[-1]["t"]]
        if not devs:
            continue
        ma, mb = metrics(a), metrics(b)
        out.append(dict(kind=key[0], id=key[1], serial=key[2], bone=key[3],
                        probek=len(devs),
                        max_odch=max(devs), sr_odch=sum(devs) / len(devs),
                        spadek_ref=ma["czas_spadku_s"], spadek_ue=mb["czas_spadku_s"],
                        droga_ref=ma["droga"], droga_ue=mb["droga"],
                        vkon_ref=ma["predkosc_koncowa"], vkon_ue=mb["predkosc_koncowa"],
                        spocz_ref=ma["spoczynek"], spocz_ue=mb["spoczynek"],
                        blad_spocz=math.dist(ma["spoczynek"], mb["spoczynek"])))
    return out, ref, ue


def plot(ref, ue, path, only=None):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    keys = [k for k in sorted(set(ref) & set(ue))
            if only is None or only in f"{k[0]}:{k[1]}/{k[2]}#{k[3]}"]
    if not keys:
        keys = sorted(ref)[:1]
    fig, ax = plt.subplots(figsize=(10, 5))
    for key in keys[:8]:
        for rows, ls, tag in ((ref, "-", "Source"), (ue, "--", "UE")):
            tr = sorted(rows[key], key=lambda r: r["t"])
            ax.plot([r["t"] for r in tr], [r["z"] for r in tr], ls,
                    label=f"{tag} {key[0]} {key[1]}/{key[2]} b{key[3]}")
    ax.set_xlabel("t [s]"); ax.set_ylabel("z [j. Source]")
    ax.legend(fontsize=7); ax.grid(alpha=.3)
    fig.tight_layout(); fig.savefig(path, dpi=120)


def fmt_row(r):
    s = lambda v: f"{v[0]:.1f},{v[1]:.1f},{v[2]:.1f}"
    return (f"{r['kind']} id={r['id']}/{r['serial']} b={r['bone']} n={r['probek']} "
            f"max={r['max_odch']:.2f} sr={r['sr_odch']:.2f} "
            f"spadek={r['spadek_ref']:.3f}/{r['spadek_ue']:.3f}s "
            f"droga={r['droga_ref']:.1f}/{r['droga_ue']:.1f} "
            f"vkon={r['vkon_ref']:.1f}/{r['vkon_ue']:.1f} "
            f"spocz=({s(r['spocz_ref'])}) / ({s(r['spocz_ue'])}) "
            f"blad_spocz={r['blad_spocz']:.2f} j. ({r['blad_spocz']*CM:.1f} cm)")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("extract")
    e.add_argument("an01"); e.add_argument("csv")
    e.add_argument("--q-from", type=int); e.add_argument("--q-to", type=int)
    e.add_argument("--kind", default="an01,rg01"); e.add_argument("--id", type=int)
    c = sub.add_parser("compare")
    c.add_argument("ref"); c.add_argument("ue")
    c.add_argument("--out"); c.add_argument("--png"); c.add_argument("--track")
    a = ap.parse_args(argv)
    if a.cmd == "extract":
        rows = extract(a.an01, a.q_from, a.q_to,
                       tuple(k.strip() for k in a.kind.split(",")), a.id)
        write_csv(rows, a.csv)
        ntr = len({track_key(r) for r in rows})
        print(f"extract: {len(rows)} probek, {ntr} torow -> {a.csv}")
        return 0
    ref_rows, ue_rows = read_csv(a.ref), read_csv(a.ue)
    out, ref, ue = compare(ref_rows, ue_rows)
    print("tor | probek | odch max/sr [j.] | spadek ref/ue [s] | droga ref/ue | "
          "v_konc ref/ue | spoczynek ref / ue | blad spoczynku")
    for r in out:
        print(fmt_row(r))
    if not out:
        print("brak wspolnych torow (kind,id,serial,bone)")
    if a.out:
        with open(a.out, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(out[0]) if out else ["kind"])
            if out:
                w.writeheader()
                for r in out:
                    w.writerow({**r, "spocz_ref": ";".join(map(str, r["spocz_ref"])),
                                "spocz_ue": ";".join(map(str, r["spocz_ue"]))})
        print(f"compare: {len(out)} torow -> {a.out}")
    if a.png:
        plot(ref, ue, a.png, a.track)
        print(f"wykres -> {a.png}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
