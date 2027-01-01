#!/usr/bin/env python3
"""Map data -> UE assets for one campaign map after L02_A. Resumable.

  bash Tools/map_import.sh <mapa>... [--wspolne] [--only krok,..] [--force] [--bez-eksportu]
  python3 Tools/map_import.py <mapa> --status

First Tools/map_all.py (CPU export, skips what is done), then one step after
another; every UE step is its own headless editor in an "import" slot of
Runs/ue-slot.sh. A step is skipped when it succeeded and neither its data nor
its script changed. State: Runs/map_import/<mapa>.json, logs beside it.
Light and effect steps (niebo, ogien, dym, woda, trawa, naklejki, liny) need
no geometry, material or model step and can be repeated alone with
--only <step> --force. The "snopy" step (light shaft meshes of all maps,
/Game/FxShared) is done once and kept in Runs/map_import/_wspolne.json.
"""
from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PRIVATE = ROOT / "Private"
CONTENT = ROOT / "Unreal/Content"
STATE = ROOT / "Runs/map_import"
PY = ROOT / "Unreal/Content/Python"
os.environ.setdefault("RB_MAP", "l01_a")
sys.path.insert(0, str(ROOT / "Tools"))
import maps  # noqa: E402

DONE = ("ok", "nd")


class Step:
    """data: Private folders read; out: /Game folders made; script: run by UE."""

    def __init__(self, name, script=None, data=(), out=(), need=None, env=None, marker=None, cpu=None,
                 listing=None, shared=False, before=None):
        # shared: one result for all maps (state _wspolne.json); before: CPU preparation.
        self.shared, self.before = shared, before
        self.name, self.script, self.data, self.out = name, script, data, out
        self.need, self.env, self.marker, self.cpu = need, env or {}, marker, cpu
        # listing: the slot list; without an own GLB every model is in the library.
        self.listing = listing


def steps():
    """{t} = tag, {n} = Private folder of the scene. ``need`` = no file, nothing to do."""
    return [
        Step("materialy", PY / "l01_materials_import.py", ["{t}Materials"], ["{t}Materials"],
             need="{t}Materials/manifest.json", env={"RB_BASE": "{private}"}, marker="{private}/{t}Materials/ready.json"),
        Step("encje", ROOT / "Tools/l01_entities.py", ["{t}Entities"], ["{t}Entities"],
             need="{t}Entities/Entities.glb", marker="{private}/{t}Entities/ready.json",
             listing="{t}Entities/entities.json"),
        Step("przedmioty", ROOT / "Tools/l01_items.py", ["{t}Items"], ["{t}Items"],
             need="{t}Items/Items.glb", marker="{private}/{t}Items/ready.json",
             listing="{t}Items/items.json"),
        Step("odlamki", ROOT / "Tools/l01_shards.py", ["{t}Break"], ["{t}Break"],
             need="{t}Break/Break.glb", marker="{private}/{t}Break/ready.json",
             listing="{t}Break/break.json"),
        Step("maski-look", PY / "map_look_mats_import.py", ["{t}Look"], ["{t}Look"],
             need="{t}Look/spec.json", env={"RB_BASE": "{private}"}, marker="{run}/report:^READY"),
        Step("sloty", ROOT / "Tools/map_import_ue.py", ["{t}Materials", "{t}Entities", "{t}Items", "{t}Break"],
             marker="{run}/ready"),
        Step("niebo", PY / "sky_import.py", ["{t}Sky"], ["{t}Sky"], need="{t}Sky/sky.json",
             env={"RB_SKY_DIR": "{t}Sky", "RB_PRIVATE": "{private}"}, marker="{run}/ready"),
        Step("naklejki", PY / "l01_decals_import.py", ["{t}Decals"], ["{t}Decals"], need="{t}Decals/decals.json",
             env={"RB_BASE": "{private}/{t}Decals"}, marker="{private}/{t}Decals/ready.json"),
        Step("woda", PY / "l01_water_import.py", ["{t}Water"], ["{t}Water"], need="{t}Water/params.json",
             env={"RB_PRIVATE": "{private}"}, marker="{run}/ready"),
        Step("liny", PY / "l01_ropes_import.py", ["{t}Ropes"], ["{t}Ropes"], need="{t}Ropes/RopeTube.glb",
             env={"RB_ROPES_BASE": "{private}/{t}Ropes"}, marker="{run}/ready"),
        Step("dym", PY / "l01_smoke_import.py", ["{t}Smoke"], ["{t}Smoke"], need="{t}Smoke/smoke.json",
             env={"RB_PRIVATE": "{private}"}, marker="{private}/{t}Smoke/import.ready"),
        Step("ogien", data=["{t}Fire"], cpu=fire),
        Step("trawa", ROOT / "Tools/map_grass.ue.py", ["{t}Grass"], ["{t}Grass"], need="{t}Grass/meta.json",
             marker="{private}/{t}Grass/ready"),
        Step("snopy", PY / "fx_shared_import.py", ["FxShared"], ["FxShared"], need="FxShared/shafts.json",
             env={"RB_PRIVATE": "{private}"}, marker="{run}/ready", shared=True, before=shafts),
        Step("kontrola", data=["{n}"], cpu=check),
    ]


def read_json(path):
    try:
        return json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return None


def write_json(path, doc, **kw):
    part = path.with_name(path.name + ".part")
    part.write_text(json.dumps(doc, ensure_ascii=False, **kw))
    os.replace(part, path)


def writable(path):
    """Never write through a link into another tree (copies link Private to main)."""
    if not path.resolve().is_relative_to(ROOT):
        raise RuntimeError(f"{path} prowadzi poza {ROOT} - nie piszę przez dowiązanie")
    return path


def fire(c):
    """Add the map to Private/Fire/fire.json, which AshenFire.h reads for every map."""
    source = PRIVATE / (c["t"] + "Fire") / "fire.json"
    own = read_json(source)
    if not own:
        return ("błąd" if source.exists() else "nd"), "brak danych ognia", []
    number = map_number(c["n"])
    path = writable(PRIVATE / "Fire/fire.json")
    with (STATE / "fire.lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        common = read_json(path)
        if not common:
            return "błąd", "brak Private/Fire/fire.json", []
        if not own["maps"][0]["rows"]:
            remaining = [m for m in common["maps"] if m["index"] != number]
            if len(remaining) != len(common["maps"]):
                common["maps"] = remaining
                write_json(path, common)
            return "nd", "brak ognia", []
        have = {m["key"] for m in common["materials"]}
        missing = [f"ogień: brak materiału {m['key']} w /Game/Fire" for m in own["materials"] if m["key"] not in have]
        differ = [m["key"] for m in own["materials"] if m["key"] in have
                  and digest(PRIVATE / "Fire" / m["texture"]) != digest(PRIVATE / (c["t"] + "Fire") / m["texture"])]
        missing += [f"ogień: inna tekstura {k}, zostaje wspólna" for k in differ]
        entry = dict(own["maps"][0], index=number)
        common["maps"] = sorted([m for m in common["maps"] if m["index"] != number] + [entry],
                                key=lambda m: m["index"])
        write_json(path, common)
    return "ok", f"mapa {number}: {len(entry['rows'])} płomieni", missing


def shafts():
    """FxShared/shafts.json: material of every slot of every shared shaft mesh,
    gathered from the fx.json of the maps present (kept when a map is absent)."""
    shared = PRIVATE / "FxShared"
    if not shared.is_dir():
        return
    path = writable(shared / "shafts.json")
    rows = read_json(path) or {}
    for fx in sorted(PRIVATE.glob("*Fx/fx.json")):
        found = (read_json(fx) or {}).get("fx_assets", {})
        for mesh in found.get("meshes", {}).values():
            if "glb" in mesh:
                rows[Path(mesh["glb"]).stem] = [found["materials"][m] for m in mesh["materials"]]
    rows = {k: v for k, v in rows.items() if (shared / "meshes" / (k + ".glb")).is_file()}
    if rows and rows != read_json(path):
        write_json(path, rows, indent=1, sort_keys=True)


def check(c):
    """Every /Game path the map data names must exist as an asset."""
    files = [c["n"] + "/scene.json"] + [c["t"] + f for f in (
        "Entities/entities.json", "Items/items.json", "Smoke/smoke.json", "Smoke/fire.json")]
    wanted = set()
    for rel in files:
        if (PRIVATE / rel).is_file():
            wanted |= set(re.findall(r'"/Game/([\w/]+)\.\w+"', (PRIVATE / rel).read_text()))
    fx = read_json(PRIVATE / (c["t"] + "Fx") / "fx.json") or {}
    meshes = fx.get("fx_assets", {}).get("meshes", {})
    for row in fx.get("shafts", []):
        mesh = meshes.get(row.get("model"), {})
        asset = mesh.get("asset", "").split(".")[0][len("/Game/"):]
        if not asset and "glb" in mesh:
            asset = "FxShared/StaticMeshes/" + Path(mesh["glb"]).stem
        wanted.add(asset or "brak-modelu/" + str(row.get("model")))
    # Asset names ignore case (smoke_white_thick and Smoke_white_thick are one).
    have = {str(f.relative_to(CONTENT))[:-len(".uasset")].lower() for f in CONTENT.rglob("*.uasset")}
    missing = sorted("/Game/" + p for p in wanted if p.lower() not in have)
    if not (PRIVATE / c["n"] / "scene.json").is_file():
        return "błąd", "brak scene.json", missing
    scene = read_json(PRIVATE / files[0])
    if (not isinstance(scene, dict) or not all(isinstance(scene.get(k), list) for k in ("rows", "lights", "poses"))
            or not scene["rows"] or not scene["poses"]):
        return "błąd", "nieprawidłowy scene.json (rows, lights, poses)", missing
    return ("błąd" if missing else "ok"), f"odwołań {len(wanted)}, brakuje {len(missing)}", missing


def map_number(name):
    text = (ROOT / "Bridge/maps.h").read_text()
    names = re.findall(r'^ASHEN_MAP\("(\w+)"', text, re.M)
    return names.index(name)


def digest(path):
    return hashlib.sha1(path.read_bytes()).hexdigest() if path.is_file() else ""


def inputs_hash(step, c):
    h = hashlib.sha1()
    for script in ([step.script] if step.script else [Path(__file__)]):
        h.update(script.read_bytes())
    for pattern in step.data:
        folder = PRIVATE / pattern.format(**c)
        for f in sorted(folder.rglob("*")) if folder.is_dir() else []:
            # Markers the steps themselves write.
            if f.is_file() and f.name not in ("ready.json", "ready", "import.ready"):
                h.update(f"{f.relative_to(PRIVATE)} ".encode())
                h.update(hashlib.sha1(f.read_bytes()).digest())
    if step.name == "sloty":
        h.update(digest(PRIVATE / "SharedMeta/manifest.json").encode())
    return h.hexdigest()[:16]


def size_mb(folders):
    return round(sum(f.stat().st_size for p in folders if p.is_dir() for f in p.rglob("*") if f.is_file()) / 1e6, 1)


def ue_slot():
    for base in (ROOT, *ROOT.parents):
        if (base / "Runs/ue-slot.sh").is_file():
            return base / "Runs/ue-slot.sh"
    raise SystemExit("brak Runs/ue-slot.sh")


def local_env():
    env = dict(os.environ)
    for line in (ROOT / ".local.sh").read_text().splitlines():
        found = re.match(r'(?:export )?(\w+)="([^"]*)"', line.strip())
        if found:
            env[found[1]] = os.path.expandvars(found[2])
    env.setdefault("UE_ROOT", "")
    home = env.get("RB_HOME") or str(PRIVATE / "home")
    env.update(HOME=home, XDG_CONFIG_HOME=home + "/.config", XDG_CACHE_HOME=home + "/.cache",
               XDG_DATA_HOME=home + "/.local/share", DOTNET_CLI_TELEMETRY_OPTOUT="1",
               PYTHONPATH=str(ROOT / "Tools"))
    return env


def warnings_of(log):
    """Distinct UE warnings and errors which name this project's work."""
    rows = []
    for line in log.splitlines():
        if re.search(r"(LogPython|LogInterchange\w*|LogMaterial|LogStaticMesh|LogTexture|LogGLTF\w*): (Warning|Error):"
                     r"|Traceback|Fatal error|Ensure condition failed", line):
            rows.append(re.sub(r"^\[[^\]]*\](\[[^\]]*\])?", "", line).strip()[:240])
    return sorted(set(rows))


def run_ue(step, c, env):
    run = STATE / f"{'_wspolne' if step.shared else c['map']}.{step.name}"
    shutil.rmtree(run, ignore_errors=True)
    run.mkdir(parents=True)
    values = dict(c, private=str(PRIVATE), run=str(run))
    env = dict(env, RB_MAP=c["map"], RB_TAG=c["t"], RB_OUT=str(run),
               **{k: v.format(**values) for k, v in step.env.items()})
    marker, _, pattern = step.marker.format(**values).partition(":")
    marker = writable(Path(marker))
    marker.unlink(missing_ok=True)
    # A reimport over old assets keeps their first settings: from nothing.
    for folder in step.out:
        shutil.rmtree(writable(CONTENT / folder.format(**c)), ignore_errors=True)
    editor = Path(env["UE_ROOT"]) / "Engine/Binaries/Linux/UnrealEditor"
    command = ["bash", str(ue_slot()), "import", str(editor), str(ROOT / "Unreal/Ashen02.uproject"),
               "-nosplash", "-nop4", "-NoSound", "-NoAnalytics", "-NoLiveCoding", "-NoAutoLoadPackages",
               "-NoCrashDialog", "-unattended", "-stdout", "-FullStdOutLogOutput", "-NoSaveConfig",
               "-DisablePlugins=AndroidFileServer", "-nullrhi", f"-abslog={run}/engine.log",
               "-ini:EditorPerProjectUserSettings:[/Script/ModelContextProtocol.ModelContextProtocolSettings]:bAutoStartServer=False",
               f"-ExecutePythonScript={step.script}"]
    with (run / "output.log").open("w") as out:
        code = subprocess.call(command, cwd=ROOT, env=env, stdout=out, stderr=subprocess.STDOUT,
                               stdin=subprocess.DEVNULL)
    log = (run / "output.log").read_text(errors="replace")
    ok = code == 0 and marker.is_file() and (not pattern or re.search(pattern, marker.read_text(), re.M)) \
        and "Traceback" not in log
    missing = []
    report = read_json(run / "slots.json")
    if report:
        missing = report["missing"]
    return ("ok" if ok else "błąd"), code, warnings_of(log), missing, run


def run_map(name, args):
    c = dict(map=name, t=maps.TAGS[name], n=name.upper())
    STATE.mkdir(parents=True, exist_ok=True)
    path = STATE / f"{name}.json"
    state = read_json(path) or dict(map=name, steps={})
    env = local_env()
    failed = False
    fresh_meshes = False  # "sloty" must follow any new mesh import
    for step in steps():
        if args.only and step.name not in args.only:
            continue
        store, record_path = state, path
        if step.shared:
            record_path = STATE / "_wspolne.json"
            store = read_json(record_path) or dict(map="_wspolne", steps={})
        if step.before:
            step.before()
        old = store["steps"].get(step.name, {})
        key = inputs_hash(step, c)
        outputs = [CONTENT / f.format(**c) for f in step.out]
        # A library-only step produces a marker, no map-local asset folder.
        have_outputs = all(p.is_dir() for p in outputs)
        if step.listing and not (PRIVATE / step.need.format(**c)).is_file() and (PRIVATE / step.listing.format(**c)).is_file():
            have_outputs = Path(step.marker.format(**c, private=str(PRIVATE))).is_file()
        current = old.get("hash") == key and (old.get("status") == "nd" or
                                              old.get("status") == "ok" and have_outputs)
        # The check is cheap and sums up the others: always run it.
        if current and not args.force and step.name != "kontrola" and not (step.name == "sloty" and fresh_meshes):
            print(f"{name} {step.name:11} pominięty (gotowy)", flush=True)
            continue
        start = time.time()
        record = dict(code=0, warnings=[], missing=[], mb=0, note="")
        try:
            if step.need and not (PRIVATE / step.need.format(**c)).is_file():
                if step.listing and (PRIVATE / step.listing.format(**c)).is_file():
                    marker = step.marker.format(**c, private=str(PRIVATE))
                    write_json(writable(Path(marker)), dict(meshes=0, materials=0))
                    record.update(status="ok", note="same modele z biblioteki")
                    step.out = ()
                else:
                    record.update(status="nd", note="brak danych " + step.need.format(**c))
            elif step.cpu:
                status, note, missing = step.cpu(c)
                if step.name == "kontrola":  # references alone do not show a failed step
                    rows = dict(state["steps"], **(read_json(STATE / "_wspolne.json") or {"steps": {}})["steps"])
                    bad = [k for k, r in rows.items() if k in {s.name for s in steps()} - {"kontrola"}
                           and r["status"] not in DONE]
                    if bad:
                        status, note = "błąd", f"{note}; nieudane kroki: {', '.join(bad)}"
                record.update(status=status, note=note, missing=missing)
                key = inputs_hash(step, c)  # it may have rewritten its own data
            else:
                status, code, warnings, missing, run = run_ue(step, c, env)
                record.update(status=status, code=code, warnings=warnings, missing=missing,
                              mb=size_mb(outputs), note=str(run.relative_to(ROOT)))
        except Exception as error:  # noqa: BLE001 - recorded, the other steps go on
            record.update(status="błąd", code=1, note=f"{type(error).__name__}: {error}")
        fresh_meshes |= step.name in ("materialy", "encje", "przedmioty", "odlamki") and record["status"] == "ok"
        record.update(seconds=round(time.time() - start, 1), hash=key, when=time.strftime("%F %T"))
        store["steps"][step.name] = record
        write_json(record_path, store, indent=1)
        failed |= record["status"] not in DONE
        print(f"{name} {step.name:11} {record['status']:4} {record['seconds']:6.1f} s {record['mb']:8.1f} MB "
              f"ostrzeżeń={len(record['warnings'])} braków={len(record['missing'])} {record['note']}", flush=True)
        for row in record["missing"][:10]:
            print("    brak:", row, flush=True)
    return failed


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("maps", nargs="+")
    ap.add_argument("--only", help="tylko te kroki, po przecinku")
    ap.add_argument("--force", action="store_true", help="powtórz także gotowe kroki")
    ap.add_argument("--bez-eksportu", action="store_true", help="nie uruchamiaj Tools/map_all.py")
    ap.add_argument("--wspolne", action="store_true", help="eksport z biblioteką Private/SharedMeta/manifest.json")
    ap.add_argument("--status", action="store_true")
    args = ap.parse_args()
    names = [m.lower() for m in args.maps]
    refused = [m for m in names if m not in maps.OTHERS]
    if refused:
        ap.error("tylko mapy po L02_A (L00, L01_A i L02_A mają własne importy): " + ", ".join(refused))
    args.only = set(args.only.split(",")) if args.only else None
    known = {s.name for s in steps()}
    if args.only and args.only - known:
        ap.error("nieznany krok; są: " + ", ".join(s.name for s in steps()))
    if args.status:
        for name in names:
            rows = (read_json(STATE / f"{name}.json") or {"steps": {}})["steps"]
            rows.update((read_json(STATE / "_wspolne.json") or {"steps": {}})["steps"])
            for step, r in rows.items():
                print(f"{name} {step:11} {r['status']:4} {r['seconds']:6.1f} s {r['mb']:8.1f} MB {r['note']}")
        return 0
    if not args.bez_eksportu and not args.only:
        command = ["bash", str(ROOT / "Tools/map_all.sh"), *names] + (["--wspolne"] if args.wspolne else [])
        start = time.time()
        if subprocess.call(command, cwd=ROOT):
            raise SystemExit("eksport CPU nieudany")
        print(f"eksport CPU: {time.time() - start:.1f} s", flush=True)
    failed = False
    for name in names:
        failed |= run_map(name, args)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
