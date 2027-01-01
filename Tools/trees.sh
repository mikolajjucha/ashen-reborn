#!/usr/bin/env bash
# Crowns of trees and bushes (RB_TREES): data of all maps and /Game/Trees.
#   bash Tools/trees.sh fetch|assets|maps [L01_A ...]|feet   CPU, no UE
#   Runs/ue-slot.sh import bash Tools/trees.sh import     /Game/Trees
# Rules: Unreal/Config/LightLib/trees.json. RB_TREES=0 in game: off.
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
source "$root/.local.sh"
export RB_HOST
step=${1:?fetch|assets|maps|feet|import}; shift
case $step in
fetch)
  # CC0, ambientCG only. Every archive goes to an empty folder of its own.
  to=$root/Private/Trees/cc0; mkdir -p "$to"
  while read -r name kind sum; do
    [ ! -d "$to/$name" ] || continue
    part=$(mktemp -d)
    curl -fsSL -A "asset-fetch/1.0" "https://ambientcg.com/get?file=${name}_1K-$kind.zip" -o "$part/a.zip"
    echo "$sum  $part/a.zip" | sha256sum -c --quiet
    mkdir "$part/$name"
    python3 -I -c 'import sys,zipfile
z=zipfile.ZipFile(sys.argv[1])
assert not [n for n in z.namelist() if "/" in n or "\\" in n or ".." in n]
z.extractall(sys.argv[2])' "$part/a.zip" "$part/$name"
    mv "$part/$name" "$to/$name"; rm -rf "$part"; echo "$name"
  done <"$root/Tools/trees_cc0.txt" ;;
assets | maps | list | feet)
  exec nice -n 10 python3 "$root/Tools/trees.py" "$step" "$@" ;;
import)
  out=$root/Runs/trees-import
  rm -rf "$out"; mkdir -p "$out" "$root/Private/home"
  export HOME="${RB_HOME:-$root/Private/home}"
  export XDG_CONFIG_HOME="$HOME/.config" XDG_CACHE_HOME="$HOME/.cache" XDG_DATA_HOME="$HOME/.local/share" DOTNET_CLI_TELEMETRY_OPTOUT=1
  eval "$(python3 - "$root/Unreal/Config/LightLib/trees.json" <<'PY'
import json, shlex, sys
rules = json.load(open(sys.argv[1]))["species"]
print("export RB_SPECIES=" + ",".join(rules))
for name, spec in rules.items():
    look = " ".join("%s=%g" % p for p in spec.get("look", {}).items())
    print("export RB_LOOK_%s=%s" % (name.upper(), shlex.quote(look)))
PY
)"
  RB_BASE=$root/Private RB_OUT=$out "$UE_ROOT/Engine/Binaries/Linux/UnrealEditor" "$root/Unreal/Ashen02.uproject" \
    -nosplash -nop4 -NoSound -NoAnalytics -NoLiveCoding -NoAutoLoadPackages -NoCrashDialog -unattended -stdout \
    -FullStdOutLogOutput -NoSaveConfig -DisablePlugins=AndroidFileServer "-abslog=$out/engine.log" -nullrhi \
    "-ini:EditorPerProjectUserSettings:[/Script/ModelContextProtocol.ModelContextProtocolSettings]:bAutoStartServer=False" \
    "-ExecutePythonScript=$root/Tools/trees.ue.py" >"$out/output.log" 2>&1 || true
  cat "$out/report"
  grep -q '^READY' "$out/report" ;;
*) sed -n 2,6p "$0"; exit 2 ;;
esac
