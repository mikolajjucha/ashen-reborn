#!/usr/bin/env bash
# Oczy postaci: FL01 v2 z obrazami do Private/L0?Rig i materiał /Game/AshenEyes.
#   Runs/ue-slot.sh import bash Tools/eyes.sh
# RB_EYES_MATERIAL=1: tylko materiał.
set -euo pipefail
cd -P "$(dirname "$0")/.."
root=$PWD
source .local.sh
export RB_HOST RB_PROJECT="$root/Unreal"
export HOME="${RB_HOME:-$root/Private/home}"
export XDG_CONFIG_HOME="$HOME/.config" XDG_CACHE_HOME="$HOME/.cache" XDG_DATA_HOME="$HOME/.local/share"
mkdir -p "$HOME" Runs
[[ ${RB_EYES_MATERIAL:-0} == 1 ]] || python3 -B Tools/flex_export.py
run=$(mktemp -d "$root/Runs/eyes-XXXXXXXX")
"$UE_ROOT/Engine/Binaries/Linux/UnrealEditor" "$root/Unreal/Ashen02.uproject" \
  -nosplash -nop4 -NoSound -NoAnalytics -NoLiveCoding -NoAutoLoadPackages -NoCrashDialog \
  -unattended -stdout -FullStdOutLogOutput -NoSaveConfig -DisablePlugins=AndroidFileServer -nullrhi \
  "-abslog=$run/engine.log" \
  -ini:EditorPerProjectUserSettings:[/Script/ModelContextProtocol.ModelContextProtocolSettings]:bAutoStartServer=False \
  "-ExecutePythonScript=$root/Tools/eyes.ue.py" >"$run/output.log" 2>&1 || true
grep -q "EYES READY" "$run/output.log" || { echo "error=import log=$run/output.log"; grep -m20 -E 'Error|Traceback|raise' "$run/output.log"; exit 5; }
echo "AshenEyes gotowe"
