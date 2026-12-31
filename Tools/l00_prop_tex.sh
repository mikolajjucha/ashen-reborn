#!/usr/bin/env bash
# Build /Game/L00PropTex: GPU upscale, then a headless UE import.
# Usage: bash Tools/l00_prop_tex.sh [project dir with Ashen02.uproject]
# Needs finished ./ashen l00-materials and Tools/l00_look_mats.sh.
# RB_PROP_TEX=0 disables the textures in game. Parallel work:
# Runs/ue-slot.sh import bash Tools/l00_prop_tex.sh [project]
# Replaces the generated Content/L00PropTex of that project.
set -euo pipefail
root=$(cd -P "$(dirname "$0")/.." && pwd)
source "$root/.local.sh"
project=$(cd -P "${1:-$root/Unreal}" && pwd)
work=${RB_SR_WORK:-$root/../../work}
out=$root/Runs/l00-prop-tex-$(date +%Y%m%d-%H%M%S)-$$
mkdir -p "$out"
if [[ $project == "$root/Unreal" ]];then lock=$root/Runs/ue.lock;else lock=$root/Runs/agents.lock;fi
lock=${RB_LOCK:-$lock}
game='if pgrep -x mm.exe >/dev/null || pgrep -f "ashen (l00|play-game|play-render)|Bridge/(play|game).sh" >/dev/null;then echo "Gra działa - przerywam." >&2;exit 3;fi;exec "$@"'
(cd "$root" && RB_SR_MODELS=$work/r1models flock -o -w 900 "$lock" bash -c "$game" _ "$work/r1env/bin/python" Tools/l00_prop_tex.py)
script=$project/Content/Python/l00_prop_tex_import.py
[[ -f $script ]] || cp "$root/Unreal/Content/Python/l00_prop_tex_import.py" "$script"
export HOME="${RB_HOME:-$root/Private/home}"
export XDG_CONFIG_HOME="$HOME/.config" XDG_CACHE_HOME="$HOME/.cache" XDG_DATA_HOME="$HOME/.local/share" DOTNET_CLI_TELEMETRY_OPTOUT=1
mkdir -p "$HOME"
# Generated assets only; a fresh import needs an empty folder. Delete it only
# under the lock and after the game check, together with the import.
RB_BASE=$root/Private RB_OUT=$out flock -o -w 900 "$lock" bash -c "$game" _ \
 bash -c 'rm -rf -- "$0"; exec "$@"' "$project/Content/L00PropTex" \
 "$UE_ROOT/Engine/Binaries/Linux/UnrealEditor" "$project/Ashen02.uproject" -nosplash -nop4 -NoSound \
 -NoAnalytics -NoLiveCoding -NoAutoLoadPackages -NoCrashDialog -unattended -stdout -FullStdOutLogOutput \
 -NoSaveConfig -DisablePlugins=AndroidFileServer "-abslog=$out/engine.log" -nullrhi \
 -ini:EditorPerProjectUserSettings:[/Script/ModelContextProtocol.ModelContextProtocolSettings]:bAutoStartServer=False \
 "-ExecutePythonScript=$script" >"$out/output.log" 2>&1
cat "$out/report"
grep -q '^READY' "$out/report"
