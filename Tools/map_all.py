#!/usr/bin/env python3
"""All CPU exports of one campaign map (no UE, no game) and a report of what is missing.

  bash Tools/map_all.sh <mapa>... [--only krok,krok] [--force] [--tylko-mapa | --wspolne [manifest]]
  python3 Tools/map_all.py --report [--out plik.md]

Every step is its own process under ``nice`` and a 3 GB memory scope, one map
and one step at a time. State: Runs/map_all/<mapa>.json (exit code, seconds,
peak memory, bytes written, what is missing); logs beside it. A step that
succeeded (or had nothing to export) is skipped on the next run. A failed step
does not stop the following ones.

--tylko-mapa exports only what belongs to the map itself: the steps that
convert models and materials are recorded as waiting for the shared library,
and static props are only placed (props.json), not converted.
--wspolne runs every step but leaves out what the manifest of the shared
library has (Tools/shared_skip.py): only the map's own data is written. After
the manifest changes, the next run repeats the steps that depend on it.
"""
from __future__ import annotations

import argparse
import collections
import fcntl
import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PRIVATE = ROOT / "Private"
STATE = ROOT / "Runs/map_all"
MIN_FREE = 300 * 10 ** 9
TIMEOUT = 3600
LIMIT = ["nice", "-n", "19", "systemd-run", "--user", "--scope", "-q",
         "-p", "MemoryMax=3G", "-p", "MemorySwapMax=512M"]
sys.path.insert(0, str(ROOT / "Tools"))
os.environ.setdefault("RB_MAP", "l01_a")
import entlump  # noqa: E402
import maps  # noqa: E402

# (step, script, folders it writes, steps it needs, lines that mean "not in this map")
STEPS = (
    ("geometria", "Tools/chapter.py", ["{name}"], (), ()),
    ("propy", "Tools/chapter_props.py", ["{name}"], ("geometria",), ()),
    ("lista", "Tools/map_used.py", ["{name}"], ("geometria",), ()),
    ("scena", "Bridge/chapter_scene.py", ["{name}"], ("propy",), ()),
    ("materialy", "Tools/l01_materials.py", ["{tag}Materials"], ("propy",), ()),
    ("encje", "Tools/l01_entities.py", ["{tag}Entities"], ("scena",), ()),
    ("przedmioty", "Tools/l01_items.py", ["{tag}Items"], ("encje",), ()),
    ("swiatla", "Tools/l01_lights.py", ["{tag}Lights"], ("scena",), ()),
    ("niebo", "Tools/sky_export.py", ["{sky}"], (), ("brak sky_camera",)),
    ("swiatlo-ulic", "Tools/l01_street.py", ["{tag}Lights"], (), ("brak light_environment",)),
    ("naklejki", "Tools/l01_decals.py", ["{tag}Decals"], ("geometria",), ()),
    ("woda", "Tools/l01_water.py", ["{tag}Water"], (), ()),
    ("liny", "Tools/l01_ropes.py", ["{tag}Ropes"], (), ()),
    ("dym", "Tools/l01_smoke.py", ["{tag}Smoke"], (), ("brak env_smokestack",)),
    ("ogien", "Tools/fire_export.py", ["{fire}"], (), ()),
    ("trawa", "Tools/map_grass.py", ["{tag}Grass"], (), ("brak detail props",)),
    ("wybuchy", "Tools/l01_bursts.py", ["{tag}Bursts"], ("encje",), ()),
    ("odlamki", "Tools/l01_shards.py", ["{tag}Break"], ("encje",), ()),
    ("trafienia", "Tools/l00_impacts.py", ["{tag}Impacts"], ("encje",), ()),
    ("maski-look", "Tools/map_look_mats.py", ["{tag}Look"], ("materialy",), ()),
    ("efekty", "Tools/map_fx.py", ["{tag}Fx"], (), ("brak efektów",)),
    ("surowe", "Tools/map_raw.py", ["{tag}Lights"], (), ()),
    ("zwloki", "Tools/map_corpses.py", ["{tag}Rig"], (), ("brak prop_ragdoll",)),
)

# Steps that convert models and materials, which maps share.
LIBRARY = ("materialy", "encje", "przedmioty", "wybuchy", "odlamki", "trafienia", "maski-look")

# Steps whose result depends on --tylko-mapa and --wspolne.
MODAL = LIBRARY + ("propy", "scena")

# Classes some step reads; the rest of the visual ones end up in the report.
HANDLED = set("""worldspawn light light_spot light_environment env_fog_controller sky_camera
color_correction env_smokestack env_fire env_torch env_sprite env_explosion env_ar2explosion
env_dustpuff env_shooter env_wind infodecal info_overlay move_rope keyframe_rope prop_static
func_breakable func_physbox func_brush func_door func_door_rotating func_rotating func_button
func_rot_button func_illusionary func_tracktrain func_movelinear func_tank momentary_rot_button
prop_dynamic prop_physics prop_trap prop_door_free_rotating prop_dynamic_ornament
prop_lockpick point_spotlight env_lightglow env_sun env_steam env_embers env_bubbles func_dustmotes
func_smokevolume func_precipitation prop_ragdoll prop_ammo_arrow""".split())
INVISIBLE = set("""func_areaportal func_areaportalwindow func_occluder func_viscluster
func_nav_blocker func_clip_vphysics func_vehicleclip func_useableladder func_ladder
env_shake env_fade env_physexplosion env_message env_hudhint env_entity_maker
env_soundscape env_soundscape_proxy env_soundscape_triggerable env_global env_microphone
env_physimpact env_tonemap_controller point_template point_teleport point_hurt point_push
point_viewcontrol point_anglesensor point_clientcommand point_servercommand
point_devshot_camera point_velocitysensor point_proximity_sensor""".split())
# Reported apart: AI hints, sensors and editor messages draw nothing.
NOT_VISUAL = set("""func_mm_avoidsimplify env_npc_tactical_interest point_message point_camera env_zoom
point_angularvelocitysensor""".split())
VISUAL = ("env_", "func_", "prop_", "point_", "beam", "particle", "info_particle", "momentary_")


def local_env():
    env = dict(os.environ)
    for line in (ROOT / ".local.sh").read_text().splitlines():
        found = re.match(r'(\w+)="([^"]*)"', line.strip())
        if found:
            env[found[1]] = found[2]
    env["PYTHONPATH"] = str(ROOT / "Tools")
    env["PYTHONUNBUFFERED"] = "1"
    return env


def folders(name, patterns):
    tag = maps.TAGS[name]
    values = dict(name=name.upper(), tag=tag, sky="Sky" if name == "l01_a" else tag + "Sky",
                  fire="Fire" if name in ("l01_a", "l02_a") else tag + "Fire")
    return [PRIVATE / p.format(**values) for p in patterns]


def written(paths, since):
    return sum(f.stat().st_size for p in paths if p.is_dir() for f in p.rglob("*")
               if f.is_file() and f.stat().st_mtime >= since - 1)


def read_json(path):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return None


def missing_of(name, step, log):
    """What the step could not export: [kind, what, reason]."""
    tag = maps.TAGS[name]
    rows = []
    if step == "lista":
        data = read_json(PRIVATE / name.upper() / "used.json") or {}
        rows += [["model", m, why] for m, why in data.get("missing_models", [])]
    elif step == "propy":
        data = read_json(PRIVATE / name.upper() / "props.json") or {}
        rows += [["model", m, f"efekt pominięty (x{n})"] for m, n in data.get("skipped_fx", {}).items()]
    elif step == "materialy":
        data = read_json(PRIVATE / f"{tag}Materials/substitutes.json") or {}
        rows += [["materiał", r["name"], r["reason"]] for r in data.get("world", {}).get("substitutes", [])]
        rows += [["materiał", f"{r['model']}:{r['name']}", r["reason"]]
                 for r in data.get("details", {}).get("parts_substitute", [])]
    elif step == "encje":
        data = read_json(PRIVATE / f"{tag}Entities/entities.json") or {}
        rows += [["encja", f"{r['cls']} {r['model']}", r["reason"]] for r in data.get("ignored", [])]
    elif step == "naklejki":
        data = read_json(PRIVATE / f"{tag}Decals/decals.json") or {}
        rows += [["naklejka", r["material"], r["skip"]] for r in data.get("rows", []) if r.get("skip")]
    elif step == "dym":
        data = read_json(PRIVATE / f"{tag}Smoke/smoke.json") or {}
        rows += [["materiał", m, "dym: brak tekstury"] for m in data.get("unresolved_materials", [])]
    # Water has no base texture: the "woda" step exports it; the window imposter
    # is a cubemap pane which the world mesh leaves out.
    rows = [r for r in rows if not (step == "materialy" and ("[woda" in r[2] or "dev_windowportal" in r[1]))]
    rows += [list(found) for found in re.findall(r"^brak-poz (\S+) (\S+) (.*)$", log, re.M)]
    for found in re.findall(r"^(?:zamiennik|fallback) (\S+) (\S+) (.*)$", log, re.M):
        rows.append(["materiał", f"{found[0]}:{found[1]}", found[2]])
    unique = {tuple(map(str, r)) for r in rows}
    return sorted(map(list, unique))


def error_of(log):
    """The last lines that say why a step failed."""
    lines = [x.strip() for x in log.splitlines() if x.strip()]
    if "Traceback" not in log:
        return lines[-1][:300] if lines else "brak komunikatu"
    place = [x for x in lines if x.startswith('File "') and "/Tools/" in x]
    where = re.sub(r'File ".*/(Tools|Bridge)/', "", place[-1]).replace('"', "") if place else ""
    return f"{lines[-1][:240]} [{where}]"


def unhandled(name, env):
    """(visual classes nothing reads, NPC classes) from the entity lump the exporters use."""
    game = Path(env["RB_HOST"]) / "game"
    path = game / f"ashen_scenery/maps/{name}.bsp"
    if not path.is_file():
        path = game / f"ashen_campaign/maps/{name}.bsp"
    os.environ.setdefault("RB_HOST", env["RB_HOST"])
    text = entlump.text(path.read_bytes(), name).decode("latin1")
    counts = collections.Counter(re.findall(r'"classname"\s+"([^"]+)"', text))
    other = {c: n for c, n in counts.items()
             if c.startswith(VISUAL) and c not in HANDLED and c not in INVISIBLE}
    return other, {c: n for c, n in counts.items() if c.startswith("npc_")}


def save(path, state):
    path.with_suffix(".part").write_text(json.dumps(state, ensure_ascii=False, indent=1))
    os.replace(path.with_suffix(".part"), path)


def run(name, only, force, env, own):
    # A changed manifest repeats the steps which left things out for it.
    shared = hashlib.sha256(Path(env["RB_SHARED"]).read_bytes()).hexdigest()[:12] \
        if env.get("RB_SHARED") else False
    STATE.mkdir(parents=True, exist_ok=True)
    path = STATE / f"{name}.json"
    state = read_json(path) or dict(map=name, steps={})
    state["unhandled"], state["npc"] = unhandled(name, env)
    done = ("ok", "nd")
    for step, script, outputs, needs, nothing in STEPS:
        old = state["steps"].get(step)
        if only and step not in only:
            continue
        if not force and old and old["status"] in done \
                and (step not in MODAL or old.get("wspolne", False) == shared or own):
            continue
        if own and step in LIBRARY:
            state["steps"][step] = dict(status="czeka", error="czeka na bibliotekę", code=None,
                                        seconds=0, peak_mb=0, mb=0, missing=[])
            save(path, state)
            continue
        free = shutil.disk_usage(ROOT).free
        if free < MIN_FREE:
            raise SystemExit(f"STOP: wolne {free / 1e9:.0f} GB < {MIN_FREE / 1e9:.0f} GB")
        blocked = [n for n in needs if state["steps"].get(n, {}).get("status") not in ("ok", "lista")]
        if blocked:
            record = dict(status="zablokowany", error="zależy od: " + ", ".join(blocked),
                          code=None, seconds=0, peak_mb=0, mb=0, missing=[])
        else:
            start = time.time()
            logfile = STATE / f"{name}.{step}.log"
            with logfile.open("w") as out:
                child = subprocess.Popen(
                    LIMIT + ["timeout", str(TIMEOUT), sys.executable, script],
                    cwd=ROOT, env={**env, "RB_MAP": name, "RB_NO_MODELS": "1" if own else "0"}, stdin=subprocess.DEVNULL,
                    stdout=out, stderr=subprocess.STDOUT)
                _, status, usage = os.wait4(child.pid, 0)
                child.returncode = code = os.waitstatus_to_exitcode(status)
            log = logfile.read_text(errors="replace")
            record = dict(code=code, seconds=round(time.time() - start, 1),
                          peak_mb=round(usage.ru_maxrss / 1024),
                          mb=round(written(folders(name, outputs), start) / 1e6, 1),
                          missing=missing_of(name, step, log) if code == 0 else [])
            if code == 0:
                # "lista": placement only, so a full run repeats the step.
                record["status"] = "lista" if own and step == "propy" else "ok"
            elif any(text in log for text in nothing):
                record.update(status="nd", error=error_of(log))
            else:
                reason = error_of(log)
                if code in (-9, 137):
                    reason = "przekroczony limit 3 GB (proces zabity)"
                elif code == 124:
                    reason = f"przekroczony czas {TIMEOUT} s"
                record.update(status="błąd", error=reason)
        if shared and step in MODAL:
            record["wspolne"] = shared
        state["steps"][step] = record
        save(path, state)
        print(f"{name} {step:13} {record['status']:11} {record['seconds']:7.1f} s "
              f"{record['mb']:8.1f} MB braki={len(record['missing'])} {record.get('error', '')}",
              flush=True)


def covered(row):
    """An entity the entity step skips because a later step exports it."""
    kind, what = row[:2]
    if kind == "model":  # light shafts: the "efekty" step
        return what.startswith("models/fx/ray_of_lux/")
    return kind == "encja" and what.startswith(("item_", "prop_ragdoll ", "prop_ammo_arrow ", "env_sprite "))


def report(out):
    states = [read_json(STATE / f"{m}.json") for m in maps.OTHERS]
    lines = ["# Raport eksportu CPU map", "",
             "Tryb „własne”: bez elementów z manifestu biblioteki (--wspolne); „pełny”: wszystko na mapę.", "",
             f"Kroków na mapę: {len(STEPS)}. „ok” obejmuje rozstawienie propów bez modeli. „nd” = tego w mapie nie ma. "
             "„czeka” = czeka na bibliotekę modeli i materiałów. MB = pliki zapisane przez kroki "
             "(ostatni przebieg każdego kroku). Braki = liczba różnych pozycji (materiały, modele, "
             "encje, naklejki) plus klasy widoczne bez eksportera.", "",
             "| mapa | tryb | ok | nd | czeka | nieudane | czas s | pamięć max MB | MB | braki | klasy bez eksportera |",
             "|---|---|---|---|---|---|---|---|---|---|---|"]
    common = collections.defaultdict(set)
    errors = collections.defaultdict(list)
    for name, state in zip(maps.OTHERS, states):
        if not state:
            lines.append(f"| {name} | nie uruchomiona ||||||||||")
            continue
        steps = state["steps"]
        bad = [s for s, r in steps.items() if r["status"] in ("błąd", "zablokowany")]
        missing = sum(not covered(x) for r in steps.values() for x in r["missing"])
        lines.append("| %s | %s | %d | %d | %d | %s | %.0f | %d | %.0f | %d | %d |" % (
            name, "własne" if any(r.get("wspolne") for r in steps.values()) else "pełny",
            sum(r["status"] in ("ok", "lista") for r in steps.values()),
            sum(r["status"] == "nd" for r in steps.values()),
            sum(r["status"] == "czeka" for r in steps.values()), ", ".join(bad) or "–",
            sum(r["seconds"] for r in steps.values()), max(r["peak_mb"] for r in steps.values()),
            sum(r["mb"] for r in steps.values()), missing, len(set(state.get("unhandled", {})) - NOT_VISUAL)))
        for step, r in steps.items():
            if r["status"] == "błąd":
                errors[step, r["error"]].append(name)
            for kind, what, reason in (x for x in r["missing"] if not covered(x)):
                common[kind, what, reason].add(name)
        for cls in state.get("unhandled", {}):
            common["poza" if cls in NOT_VISUAL else "klasa", cls,
                   "nie dotyczy obrazu" if cls in NOT_VISUAL else "nikt jej nie eksportuje"].add(name)
    lines += ["", "## Nieudane kroki", "", "| krok | błąd | mapy |", "|---|---|---|"]
    for (step, error), names in sorted(errors.items(), key=lambda x: -len(x[1])):
        lines.append(f"| {step} | {error.replace('|', '/')} | {len(names)}: {', '.join(names)} |")
    for kind in ("klasa", "materiał", "model", "przedmiot", "encja", "naklejka", "poza"):
        rows = sorted((k for k in common if k[0] == kind), key=lambda k: (-len(common[k]), k))
        if not rows:
            continue
        title = "Nie dotyczy obrazu" if kind == "poza" else f"Najczęstsze braki: {kind}"
        lines += ["", f"## {title} (różnych: {len(rows)})", "",
                  "| co | powód | map |", "|---|---|---|"]
        lines += [f"| {k[1]} | {k[2][:120].replace('|', '/')} | {len(common[k])} |"
                  for k in rows[:100 if kind == "klasa" else 25]]
    out.write_text("\n".join(lines) + "\n")
    print(out)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("maps", nargs="*", help="mapy albo 'all' (29 nieprzeniesionych)")
    ap.add_argument("--only", help="tylko te kroki, po przecinku")
    ap.add_argument("--force", action="store_true", help="powtórz także udane kroki")
    ap.add_argument("--tylko-mapa", action="store_true", help="bez modeli i materiałów (czekają na bibliotekę)")
    ap.add_argument("--wspolne", nargs="?", const=PRIVATE / "SharedMeta/manifest.json", type=Path,
                    help="pomiń to, co jest w manifeście biblioteki wspólnej")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--out", type=Path, default=STATE / "RAPORT-MAP.md")
    args = ap.parse_args()
    names = maps.OTHERS if args.maps == ["all"] else [m.lower() for m in args.maps]
    unknown = [m for m in names if m not in maps.TAGS]
    if unknown:
        ap.error("nieznane mapy: " + ", ".join(unknown))
    only = set(args.only.split(",")) if args.only else None
    if only and only - {s[0] for s in STEPS}:
        ap.error("nieznany krok; są: " + ", ".join(s[0] for s in STEPS))
    if names:
        STATE.mkdir(parents=True, exist_ok=True)
        with (STATE / "lock").open("w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            env = local_env()
            if not (Path(env["RB_HOST"]) / ".ashen-l00-sandbox").is_file():
                raise SystemExit("RB_HOST nie wskazuje oznaczonej lokalnej kopii")
            if args.wspolne:
                if json.loads(args.wspolne.read_text()).get("format") != 1:
                    raise SystemExit("nieznany format manifestu")
                env["RB_SHARED"] = str(args.wspolne.resolve())
            for name in names:
                run(name, only, args.force, env, args.tylko_mapa)
    if args.report or names:
        STATE.mkdir(parents=True, exist_ok=True)
        report(args.out)


if __name__ == "__main__":
    main()
