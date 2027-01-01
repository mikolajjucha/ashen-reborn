#!/usr/bin/env bash
# Wygląd postaci rozdziałów (Private/L01RigLook, /Game/L01RigLook): geometria
# i materiały z VMT tą samą drogą co L00 (Tools/rig_look.py --l01), potem
# import UE. Użycie: bash Tools/rig_look_l01.sh [katalog projektu].
# Relief skóry (rig_relief.py) wymaga torch i spandrel: RB_TORCH_PY=<r1env>/bin/python
# oraz RB_SR_MODELS=<katalog RealESRGAN>. RB_LOOK_MODELS=cyclope,ghoul: które modele.
# RB_LOOK_IMPORT_ONLY=1 pomija generowanie obrazów. Wyłącznik w grze: RB_LOOK_NPC=0.
set -euo pipefail
root=$(cd -P "$(dirname "$0")/.." && pwd)
source "$root/.local.sh"
export RB_HOST
project=$(cd -P "${1:-$root/Unreal}" && pwd)
[[ ${RB_LOOK_IMPORT_ONLY:-0} == 1 ]] || (cd "$root/Private" && PYTHONPATH="$root/Tools" "${RB_TORCH_PY:-python3}" "$root/Tools/rig_look.py" --l01 --models "${RB_LOOK_MODELS:-cyclope}")
# Inna siatka = inne numery wierzchołków: bez <model>.look.flex znikają mimika i źrenice.
[[ ${RB_LOOK_IMPORT_ONLY:-0} == 1 ]] || python3 "$root/Tools/flex_export.py" L01Rig
out=$root/Runs/rig-look-l01-$(date +%Y%m%d-%H%M%S)-$$
mkdir -p "$out"
export HOME="${RB_HOME:-$root/Private/home}"
export XDG_CONFIG_HOME="$HOME/.config" XDG_CACHE_HOME="$HOME/.cache" XDG_DATA_HOME="$HOME/.local/share" DOTNET_CLI_TELEMETRY_OPTOUT=1
mkdir -p "$HOME"
if [[ $project == "$root/Unreal" ]];then lock=$root/Runs/ue.lock;else lock=$root/Runs/agents.lock;fi
game='if pgrep -x mm.exe >/dev/null;then echo "Gra działa - przerywam." >&2;exit 3;fi;exec "$@"'
RB_RIG_LOOK_DIR=L01RigLook RB_BASE=$root/Private RB_PROJECT=$project flock -o -w 900 "$lock" bash -c "$game" _ \
 "$UE_ROOT/Engine/Binaries/Linux/UnrealEditor" "$project/Ashen02.uproject" -nosplash -nop4 -NoSound \
 -NoAnalytics -NoLiveCoding -NoAutoLoadPackages -NoCrashDialog -unattended -stdout -FullStdOutLogOutput \
 -NoSaveConfig -DisablePlugins=AndroidFileServer "-abslog=$out/engine.log" -nullrhi \
 -ini:EditorPerProjectUserSettings:[/Script/ModelContextProtocol.ModelContextProtocolSettings]:bAutoStartServer=False \
 -run=pythonscript "-script=$root/Tools/rig_look.ue.py" >"$out/output.log" 2>&1 || true
grep -a "LOOK READY\|Error:" "$out/output.log" | head
grep -aq "LOOK READY" "$out/output.log"
