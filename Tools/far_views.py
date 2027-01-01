#!/usr/bin/env python3
"""Co widać w dali: linie wzroku w bryłach mapy (BSP oryginału) -> Runs/…/far_views.json i tabela.

    python3 Tools/far_views.py --out KATALOG [mapa ...]

Punkty: węzły NPC i start gracza, oko 64 j. nad podłogą. Ściany z drzewa BSP; rekwizyty, tereny
(displacement) i drzwi nie zasłaniają, więc liczby to górna granica. Liczy:
 * najdłuższe widoki (do kadrów) i jaka część promieni kończy się za pełną mgłą,
 * rekwizyty, które oryginał już zgasił (fademaxdist), a u nas są widoczne i nie przykrywa ich mgła.
"""
import argparse, json, struct, sys
from pathlib import Path
import numpy as np

T = Path(__file__).resolve().parent
sys.path[:0] = [str(T / "oryginal"), str(T.parent / "Bridge")]
import dane_lib as L  # noqa: E402

NEED = .9     # krycie mgły, przy którym brak znikania przestaje być widoczny
RNG = np.random.default_rng(7)


class Tree:
    def __init__(self, b):
        self.planes = np.frombuffer(b.lump(1), "<f4").reshape(-1, 5)[:, :4]
        self.nodes = np.frombuffer(b.lump(5), "<i4").reshape(-1, 8)[:, :3]
        n = len(b.lump(10)) // 32 if len(b.lump(10)) % 32 == 0 else len(b.lump(10)) // 56
        step = len(b.lump(10)) // n
        self.solid = np.array([struct.unpack_from("<i", b.lump(10), step * i)[0] & 1 for i in range(n)], bool)

    def hit(self, A, B):
        """Ułamek odcinka do pierwszej bryły (1 = wolna droga)."""
        best = np.ones(len(A), np.float32); D = B - A
        stack = [(0, np.arange(len(A)), np.zeros(len(A), np.float32), np.ones(len(A), np.float32))]
        while stack:
            node, i, t0, t1 = stack.pop()
            keep = t0 < best[i]
            if not keep.all(): i, t0, t1 = i[keep], t0[keep], t1[keep]
            if not len(i): continue
            if node < 0:
                if self.solid[-node - 1]: np.minimum.at(best, i, t0)
                continue
            plane, front, back = self.nodes[node]
            n = self.planes[plane]
            a, d = A[i] @ n[:3] - n[3], D[i] @ n[:3]
            s0, s1 = a + d * t0, a + d * t1
            f, k = (s0 >= 0) & (s1 >= 0), (s0 < 0) & (s1 < 0)
            x = ~(f | k)
            with np.errstate(all="ignore"): m = np.clip(-a / d, t0, t1)
            for child, same, first in ((front, f, s0 >= 0), (back, k, s0 < 0)):
                u = np.concatenate([i[same], i[x]])
                if len(u):
                    lo = np.where(first, t0, m)[x]; hi = np.where(first, m, t1)[x]
                    stack.append((child, u, np.concatenate([t0[same], lo]).astype(np.float32), np.concatenate([t1[same], hi]).astype(np.float32)))
        return best


def props(b):
    """(model, środek, promień z braku lepszych danych 0, fademin, fademax) rekwizytów statycznych."""
    rows, names, size = L.static_props(b)
    _, off, ln = b.game_lumps()["sprp"]
    start = off + ln - len(rows) * size
    fade = np.array([struct.unpack_from("<2f", b.b, start + i * size + 36) for i in range(len(rows))]).reshape(-1, 2)
    return [r[0] for r in rows], np.array([r[1] for r in rows], np.float32).reshape(-1, 3), fade


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--dane", type=Path, default=T.parent / "Private/Far/far.json")
    ap.add_argument("maps", nargs="*")
    o = ap.parse_args(); o.out.mkdir(parents=True, exist_ok=True)
    for row in json.loads(o.dane.read_text())["maps"]:
        name = row["map"]
        if o.maps and name not in o.maps: continue
        es, _, b = L.map_entities(name.lower()); es = [L.ed(e) for e in es]
        tree = Tree(b)
        room = next((np.array(list(map(float, e["origin"].split()))) for e in es if e.get("classname") == "sky_camera"), None)
        P = [(list(map(float, e["origin"].split())), e["classname"]) for e in es
             if "origin" in e and e.get("classname", "") in ("info_node", "info_player_start", "info_node_hint", "info_hint", "path_corner")]
        E = np.array([p for p, _ in P], np.float32).reshape(-1, 3) + (0, 0, 64)
        if room is not None and len(E): E = E[np.linalg.norm(E - room, axis=1) > 600]
        free = tree.hit(E, E + np.float32([0, 0, 8])) >= 1
        E = E[free]
        if len(E) > 160: E = E[RNG.choice(len(E), 160, replace=False)]
        if not len(E): print(name, "brak punktów"); continue
        # 72 kierunki x 3 pochylenia
        yaw = np.radians(np.arange(0, 360, 5)); R = []
        for pitch in (-8, 0, 10):
            c = np.cos(np.radians(pitch)); R.append(np.stack([c * np.cos(yaw), c * np.sin(yaw), np.full(72, np.sin(np.radians(pitch)))], 1))
        R = np.concatenate(R).astype(np.float32); far = 16000.
        A = np.repeat(E, len(R), 0); Q = np.tile(R, (len(E), 1))
        dist = tree.hit(A, A + Q * far).reshape(len(E), -1) * far
        f = row["fog"] or {}
        on = f.get("enabled") and f["end"] > f["start"]
        cover = lambda d: np.clip((d - f["start"]) / (f["end"] - f["start"]), 0, 1) if on else np.zeros_like(d)
        # widok: średnia z okna 60 stopni w poziomie, im dłużej, tym lepiej
        level = dist[:, 72:144]; ring = np.concatenate([level, level[:, :12]], 1)
        wide = np.stack([np.minimum(ring[:, k:k + 12], 9000).mean(1) for k in range(72)], 1)
        views = []
        for j in np.argsort(-wide.max(1)):
            if all(np.linalg.norm(E[j] - v["eye"]) > 700 for v in views):
                k = int(wide[j].argmax()); views.append(dict(eye=E[j].round(1).tolist(), yaw=(k * 5 + 27.5) % 360, mean=round(float(wide[j, k])), longest=round(float(level[j].max()))))
            if len(views) == 6: break
        models, C, fade = props(b)
        shown = np.zeros(len(C), int); ours = np.zeros(len(C), int)
        if len(C):
            for e in E[:120]:
                d = np.linalg.norm(C - e, axis=1)
                gone = np.flatnonzero((fade[:, 1] > 0) & (d > fade[:, 1]) & (d < 9000))
                if not len(gone): continue
                aim = C[gone] + (0, 0, 24); way = aim - e; n = np.linalg.norm(way, axis=1, keepdims=True)
                seen = tree.hit(np.repeat(e[None], len(gone), 0), aim - way / n * 40) >= 1
                shown[gone[seen]] += 1
                ours[gone[seen & (cover(d[gone]) < NEED)]] += 1
        kinds = {}
        for i in np.flatnonzero(ours): kinds[models[i]] = kinds.get(models[i], 0) + int(ours[i])
        out = dict(map=name, eyes=len(E), sight_p50=round(float(np.median(dist))), sight_p95=round(float(np.percentile(dist, 95))), sight_max=round(float(dist.max())),
                   behind_fog=round(float((cover(dist) >= 1).mean()), 3), fog_end_cover_p95=round(float(cover(np.percentile(dist, 95))), 2),
                   props=len(C), fading=int((fade[:, 1] > 0).sum()) if len(C) else 0, revealed=int((shown > 0).sum()), revealed_clear=int((ours > 0).sum()),
                   lamps_clear=int(sum(ours[i] > 0 and any(w in models[i] for w in ("light", "lamp", "candle", "torch", "brazier", "lantern")) for i in range(len(C)))),
                   areaportal_windows=sum(e.get("classname") == "func_areaportalwindow" for e in es), views=views,
                   most=sorted(kinds.items(), key=lambda x: -x[1])[:8])
        (o.out / f"{name}.json").write_text(json.dumps(out, ensure_ascii=False, indent=1))
        print({k: v for k, v in out.items() if k not in ("views", "most")}, flush=True)


if __name__ == "__main__":
    main()
