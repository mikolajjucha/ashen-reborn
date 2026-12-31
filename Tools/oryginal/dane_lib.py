"""Wspólne czytniki danych oryginału (tylko odczyt). Bez zależności od Tools/*.py.

Katalog gry: $RB_HOST/game. Używane przez dane_*.py.
"""
import io, json, os, re, struct, zipfile, collections
from pathlib import Path

R = Path(__file__).resolve().parents[2]
HOST = Path(os.environ["RB_HOST"])
GAME = HOST / "game"
TAB = R / "Docs/Oryginal/tabele"
RUN = R / "Runs/oryginal-dane"


def save(name, obj):
    TAB.mkdir(parents=True, exist_ok=True)
    p = TAB / name
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    print("zapisano", p, p.stat().st_size)


# ---------- VPK (v2, katalog w *_dir.vpk, dane w *_NNN.vpk) ----------
class Vpk:
    def __init__(self):
        self.files = {}      # ścieżka -> (depot, plik archiwum, offset, długość, preload)
        self.header = {}
        self.dups = collections.defaultdict(list)
        for f in sorted((GAME / "vpks").glob("*dir.vpk")):
            b = f.read_bytes()
            sig, ver, tree = struct.unpack_from("<III", b, 0)
            self.header[f.name] = dict(sig=hex(sig), ver=ver, tree=tree, size=len(b))
            i = 28 if ver == 2 else 12
            base = i + tree

            def rd():
                nonlocal i
                j = b.index(0, i); s = b[i:j].decode("latin1"); i = j + 1; return s
            while (ext := rd()):
                while (folder := rd()):
                    while (name := rd()):
                        crc, n, a, o, l, t = struct.unpack_from("<IHHIIH", b, i); i += 18
                        key = (folder + "/" + name + "." + ext).lower()
                        arc = f if a == 0x7FFF else f.with_name(f.name.replace("dir", "%03d" % a))
                        if a == 0x7FFF: o += base
                        self.dups[key].append(f.name[:10])
                        self.files[key] = (f.name[:10], arc, o, l, b[i:i + n]); i += n

    def get(self, key):
        d, arc, o, l, pre = self.files[key.lower()]
        with open(arc, "rb") as h:
            h.seek(o); return pre + h.read(l)

    def size(self, key):
        d, arc, o, l, pre = self.files[key]; return l + len(pre)


_vpk = None
def vpk():
    global _vpk
    if _vpk is None: _vpk = Vpk()
    return _vpk


# ---------- BSP ----------
class Bsp:
    def __init__(self, data):
        self.b = data
        self.ident, self.version = struct.unpack_from("<4si", data, 0)
        self.lumps = [struct.unpack_from("<iii4s", data, 8 + i * 16) for i in range(64)]

    def lump(self, i):
        o, n, v, f = self.lumps[i]; return self.b[o:o + n]

    def entities(self):
        return parse_entities(self.lump(0).decode("latin1"))

    def pak(self):
        raw = self.lump(40)
        try: return zipfile.ZipFile(io.BytesIO(raw)) if raw else None
        except zipfile.BadZipFile: return None

    def game_lumps(self):
        g = self.lump(35); out = {}
        if len(g) < 4: return out
        # Dark Messiah: po liczniku jest dodatkowy int, a wpis ma 20 bajtów (zwykły Source: 16)
        n, = struct.unpack_from("<i", g, 0)
        for k in range(n):
            gid, fl, ver, off, ln = struct.unpack_from("<4sHHii", g, 8 + k * 20)
            out[gid[::-1].decode("latin1")] = (ver, off, ln)
        return out


def parse_entities(text):
    """Lista encji; każda to lista par (klucz, wartość) — klucze I/O się powtarzają."""
    out = []
    for block in re.findall(r"\{([^{}]*)\}", text):
        out.append(re.findall(r'"([^"]*)"\s+"([^"]*)"', block))
    return out


def ed(e):
    d = {}
    for k, v in e: d.setdefault(k, v)
    return d


def map_bytes(name, original=True):
    """BSP mapy: original=True -> z VPK (oryginał), False -> pierwszy wg ścieżek gameinfo."""
    key = "mm/maps/%s.bsp" % name
    if not original:
        for folder in search_paths():
            p = GAME / folder / "maps" / (name + ".bsp")
            if p.exists(): return p.read_bytes(), str(p.relative_to(GAME))
    return vpk().get(key), "vpk:" + key


def search_paths():
    t = re.sub(r"//[^\n]*", "", (GAME / "mm/gameinfo.txt").read_text("latin1"))
    m = re.search(r'(?i)SearchPaths\s*\{([^{}]*)\}', t)
    return [x.replace("|gameinfo_path|.", "mm") for x in re.findall(r'(?im)^\s*Game\s+(\S+)', m[1])]


def maps():
    return sorted(k[8:-4] for k in vpk().files if k.startswith("mm/maps/") and k.endswith(".bsp") and "/" not in k[8:])


# ---------- KeyValues (VMT, skrypty) ----------
_tok = re.compile(r'//[^\n]*|"((?:[^"\\]|\\.)*)"|([{}])|([^\s{}"]+)')

def keyvalues(text):
    """Parser KeyValues -> lista (klucz, wartość|lista). Zachowuje duplikaty i kolejność."""
    toks = []
    for m in _tok.finditer(text):
        if m.group(0).startswith("//"): continue
        if m.group(2): toks.append((m.group(2),))
        else: toks.append(m.group(1) if m.group(1) is not None else m.group(3))
    pos = 0

    def block():
        nonlocal pos
        out = []
        while pos < len(toks):
            t = toks[pos]; pos += 1
            if t == ("}",): return out
            if t == ("{",): continue
            if pos < len(toks) and toks[pos] == ("{",):
                pos += 1; out.append((t, block()))
            elif pos < len(toks) and not isinstance(toks[pos], tuple):
                out.append((t, toks[pos])); pos += 1
            else:
                out.append((t, ""))
        return out
    return block()


def kd(kv):
    return {k.lower(): v for k, v in kv}


def text(key):
    return vpk().get(key).decode("latin1")


def map_entities(name):
    """Encje oryginału: łatka mm/maps/<mapa>_l_0.lmp z VPK wygrywa z lumpem 0 w BSP (tak ładuje silnik).
    Zwraca (encje, źródło, bsp)."""
    b = Bsp(vpk().get("mm/maps/%s.bsp" % name))
    key = "mm/maps/%s_l_0.lmp" % name
    if key in vpk().files:
        raw = vpk().get(key)
        off, lid, ver, ln, rev = struct.unpack_from("<5i", raw, 0)
        if lid == 0:
            return parse_entities(raw[off:off + ln].decode("latin1")), "vpk:" + key, b
    return b.entities(), "bsp:lump0", b


def static_props(b):
    """Lista (model, origin, angles, skin, solid, flags) z game lump sprp v6 (DM: rekord 136 bajtów)."""
    gl = b.game_lumps().get("sprp")
    if not gl: return [], [], 0
    ver, off, ln = gl; d = b.b; p = off
    n, = struct.unpack_from("<i", d, p); p += 4
    names = [d[p + 128 * i:p + 128 * i + 128].split(b"\0")[0].decode("latin1").lower().replace("\\", "/") for i in range(n)]
    p += 128 * n
    nl, = struct.unpack_from("<i", d, p); p += 4 + 2 * nl
    cnt, = struct.unpack_from("<i", d, p); p += 4
    size = (off + ln - p) // cnt if cnt else 0
    out = []
    for i in range(cnt):
        x, y, z, pi, ya, ro, k, fl, lc, solid, flags = struct.unpack_from("<6fHHHBB", d, p + i * size)
        skin, = struct.unpack_from("<i", d, p + i * size + 32)
        out.append((names[k], (x, y, z), (pi, ya, ro), skin, solid, flags))
    return out, names, size
