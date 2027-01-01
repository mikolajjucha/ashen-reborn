#!/usr/bin/env bash
# From the project root:
#   bash Tools/skany.sh mesh /path/to/blender
#   bash Runs/ue-slot.sh import bash Tools/skany.sh import Runs/skany/import
set -euo pipefail
root=$(cd -P "$(dirname "$0")/.." && pwd)
source "$root/.local.sh"
export RB_HOST OPENBLAS_NUM_THREADS=2 OMP_NUM_THREADS=2 PYTHONDONTWRITEBYTECODE=1
case ${1:-} in
  mesh)
    bin=$(realpath "${2:?Blender executable}")
    export HOME="$(dirname "$(dirname "$bin")")/home"
    read -ra sources <<< "$(python3 -c 'import json,sys; print(*json.load(open(sys.argv[1]))["library"])' "$root/Tools/skany.json")"
    python3 "$root/Tools/skany_download.py" "${sources[@]}" rock_boulder_dry
    "$bin" --background --factory-startup --threads 6 --python-exit-code 1 --python "$root/Tools/skany_blender.py"
    python3 "$root/Tools/skany.py"
    python3 "$root/Tools/skany_collision.py"
    exit 0 ;;
  import) out=$(realpath -m "${2:?Output directory}") ;;
  *) exit 2 ;;
esac
mkdir -p "$out"
export HOME="${RB_HOME:-$root/Private/home}"
export XDG_CONFIG_HOME="$HOME/.config" XDG_CACHE_HOME="$HOME/.cache" XDG_DATA_HOME="$HOME/.local/share"
export RB_OUT="$out"
: > "$out/report"
"$UE_ROOT/Engine/Binaries/Linux/UnrealEditor" "$root/Unreal/Ashen02.uproject" \
  -nosplash -nop4 -NoSound -NoAnalytics -NoLiveCoding -NoAutoLoadPackages -NoCrashDialog -unattended -stdout \
  -FullStdOutLogOutput -NoSaveConfig -DisablePlugins=AndroidFileServer "-abslog=$out/engine.log" -nullrhi \
  "-ini:EditorPerProjectUserSettings:[/Script/ModelContextProtocol.ModelContextProtocolSettings]:bAutoStartServer=False" \
  "-ExecutePythonScript=$root/Tools/skany.ue.py" >"$out/output.log" 2>&1 || true
cat "$out/report"
grep -qx READY "$out/report"
