#!/usr/bin/env bash
# Leaf materials of trees and bushes (Z2): list, then /Game/LeafLook in the
# project of this tree. Usage: Runs/ue-slot.sh import bash Tools/leaf_look.sh
# Needs the shared and local libraries imported. RB_LEAF_LOOK=0 in game: off.
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
source "$root/.local.sh"
export RB_HOST
PYTHONPATH="$root/Tools" nice -n 10 python3 "$root/Tools/shared_lib.py" leaves >/dev/null
out=$root/Runs/leaf-look
rm -rf "$out"; mkdir -p "$out" "$root/Private/home"
export HOME="${RB_HOME:-$root/Private/home}"
export XDG_CONFIG_HOME="$HOME/.config" XDG_CACHE_HOME="$HOME/.cache" XDG_DATA_HOME="$HOME/.local/share" DOTNET_CLI_TELEMETRY_OPTOUT=1
RB_LEAVES=1 RB_BASE=$root/Private RB_OUT=$out "$UE_ROOT/Engine/Binaries/Linux/UnrealEditor" "$root/Unreal/Ashen02.uproject" \
 -nosplash -nop4 -NoSound -NoAnalytics -NoLiveCoding -NoAutoLoadPackages -NoCrashDialog -unattended -stdout \
 -FullStdOutLogOutput -NoSaveConfig -DisablePlugins=AndroidFileServer "-abslog=$out/engine.log" -nullrhi \
 "-ini:EditorPerProjectUserSettings:[/Script/ModelContextProtocol.ModelContextProtocolSettings]:bAutoStartServer=False" \
 "-ExecutePythonScript=$root/Unreal/Content/Python/shared_lib_import.py" >"$out/output.log" 2>&1 || true
cat "$out/report"
grep -q '^READY' "$out/report"
