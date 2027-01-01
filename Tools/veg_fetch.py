#!/usr/bin/env python3
"""Roślinność CC0 dla Tools/veg_meshes.py: pobranie do Private/Veg/src/<id>/ i manifest sum.

Tylko oficjalne adresy ambientCG i Poly Haven. Każde archiwum trafia do osobnego, pustego
katalogu; rozpakowywane są wyłącznie obrazy, po sprawdzeniu nazwy i rozmiaru.
Użycie: python3 -I Tools/veg_fetch.py [--check]
"""
import hashlib, json, shutil, sys, time, urllib.parse, urllib.request, zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "Private/Veg/src"
MANIFEST = ROOT / "Private/Veg/manifest.json"
AGENT = "veg-fetch/1.0"
HOSTS = {"ambientcg.com", "acg-download.struffelproductions.com", "api.polyhaven.com", "dl.polyhaven.org"}
AMBIENT = ["Foliage001", "Foliage002", "Foliage004", "Foliage006"]
HAVEN = ["nettle_plant", "weed_plant_02"]
# Parts of the second atlas (Tools/veg_wood.py): 1K is plenty for things under two metres.
SMALL = ["shrub_03", "fern_02", "dry_branches_medium_01", "rock_moss_set_01", "rock_07", "rock_09"]
IMAGES = (".jpg", ".jpeg", ".png")
LIMIT = 200 << 20


class Same(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, url):
        allowed(url)
        return super().redirect_request(req, fp, code, msg, headers, url)


def allowed(url):
    p = urllib.parse.urlsplit(url)
    if p.scheme != "https" or not (p.hostname in HOSTS or (p.hostname or "").endswith(".ambientcg.com")):
        raise SystemExit("adres spoza listy: " + url)


def get(url):
    allowed(url)
    opener = urllib.request.build_opener(Same)
    with opener.open(urllib.request.Request(url, headers={"User-Agent": AGENT}), timeout=120) as r:
        data = r.read(LIMIT + 1)
    if len(data) > LIMIT:
        raise SystemExit("za duży plik: " + url)
    return data


def sha(data):
    return hashlib.sha256(data).hexdigest()


def fresh(name):
    d = OUT / name
    if d.exists():
        shutil.rmtree(d)
    d.mkdir(parents=True)
    return d


def ambient(name):
    url = f"https://ambientcg.com/get?file={name}_2K-JPG.zip"
    data = get(url)
    d = fresh(name)
    (d / "archive.zip").write_bytes(data)
    rows = [dict(file="archive.zip", url=url, bytes=len(data), sha256=sha(data))]
    with zipfile.ZipFile(d / "archive.zip") as z:
        for i in z.infolist():
            base = Path(i.filename).name
            if i.is_dir() or not base.lower().endswith(IMAGES) or base != i.filename or i.file_size > LIMIT:
                continue
            raw = z.read(i)
            (d / base).write_bytes(raw)
            rows.append(dict(file=base, bytes=len(raw), sha256=sha(raw)))
    return dict(id=name, page=f"https://ambientcg.com/a/{name}", licence="CC0 1.0", source="ambientCG", files=rows)


def haven(name, size="2k"):
    listing = json.loads(get(f"https://api.polyhaven.com/files/{name}"))
    entry = listing["gltf"][size]["gltf"]
    d = fresh(name)
    wanted = {name + ".gltf": entry}
    wanted.update({Path(k).name: v for k, v in entry["include"].items()})
    # The glTF colour is a JPG: the mask lies apart.
    if "Alpha" in listing:
        wanted[f"{name}_alpha_{size}.png"] = listing["Alpha"][size]["png"]
    rows = []
    for base, item in sorted(wanted.items()):
        if not base.lower().endswith(IMAGES + (".gltf", ".bin")) or "/" in base or base.startswith("."):
            continue
        data = get(item["url"])
        if hashlib.md5(data).hexdigest() != item["md5"]:
            raise SystemExit("zła suma: " + item["url"])
        (d / base).write_bytes(data)
        rows.append(dict(file=base, url=item["url"], bytes=len(data), sha256=sha(data)))
        time.sleep(.2)
    return dict(id=name, page=f"https://polyhaven.com/a/{name}", licence="CC0 1.0", source="Poly Haven", files=rows)


def check():
    bad = 0
    for a in json.loads(MANIFEST.read_text())["assets"]:
        for f in a["files"]:
            p = OUT / a["id"] / f["file"]
            if not p.is_file() or sha(p.read_bytes()) != f["sha256"]:
                print("niezgodny", p); bad += 1
    print("sprawdzono, niezgodnych:", bad)
    return bad


if __name__ == "__main__":
    if "--check" in sys.argv:
        sys.exit(1 if check() else 0)
    done = []
    old = {a["id"]: a for a in json.loads(MANIFEST.read_text())["assets"]} if MANIFEST.is_file() and "--all" not in sys.argv else {}
    for name, how in [(n, ambient) for n in AMBIENT] + [(n, haven) for n in HAVEN] + [(n, lambda n: haven(n, "1k")) for n in SMALL]:
        row = old.get(name) or how(name)
        done.append(row)
        print(name, len(row["files"]), sum(f["bytes"] for f in row["files"]) >> 10, "KB", flush=True)
    MANIFEST.write_text(json.dumps(dict(assets=done), indent=1) + "\n")
