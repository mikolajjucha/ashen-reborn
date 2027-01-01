#!/usr/bin/env bash
# Preview captures of the imported library: bash Tools/shared_lib_sheet.sh
# For a copy of the project, inside: Runs/ue-slot.sh render bash Tools/shared_lib_sheet.sh
set -euo pipefail
root=$(cd -P "$(dirname "$0")/.." && pwd)
source "$root/.local.sh"
out=$root/Runs/shared-sheet-$(date +%Y%m%d-%H%M%S)-$$
mkdir -p "$out"
export HOME="${RB_HOME:-$root/Private/home}"
export XDG_CONFIG_HOME="$HOME/.config" XDG_CACHE_HOME="$HOME/.cache" XDG_DATA_HOME="$HOME/.local/share" DOTNET_CLI_TELEMETRY_OPTOUT=1
RB_BASE=$root/Private RB_OUT=$out timeout -k 5 500 \
 "$UE_ROOT/Engine/Binaries/Linux/UnrealEditor" "$root/Unreal/Ashen02.uproject" -RenderOffScreen -nosplash -nop4 -NoSound \
 -NoAnalytics -NoLiveCoding -NoAutoLoadPackages -NoCrashDialog -unattended -stdout -FullStdOutLogOutput -NoSaveConfig \
 -DisablePlugins=AndroidFileServer "-abslog=$out/engine.log" \
 -ini:EditorPerProjectUserSettings:[/Script/ModelContextProtocol.ModelContextProtocolSettings]:bAutoStartServer=False \
 "-ExecCmds=py $root/Unreal/Content/Python/shared_lib_sheet.py" >"$out/output.log" 2>&1 || true
cat "$out/report"
echo "$out"
