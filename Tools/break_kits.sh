#!/usr/bin/env bash
# Rozpad ceramiki, szkla, kosci i kamienia: eksport z RB_HOST i import do /Game/BreakKitsHard.
# Uzycie: bash Tools/break_kits.sh   (z korzenia drzewa)
set -euo pipefail
cd -P "$(dirname "$0")/.."
root=$PWD
if [[ ${RB_UE_LOCKED:-0} != 1 ]]; then
  mkdir -p Runs
  exec env RB_UE_LOCKED=1 flock -w 900 -o -E 3 Runs/ue.lock bash "$root/Tools/break_kits.sh"
fi
source .local.sh
export RB_HOST RB_PBR
export PYTHONPATH="$root/Tools${PYTHONPATH:+:$PYTHONPATH}"
[[ -f $RB_HOST/.ashen-l00-sandbox ]] || { echo 'error=RB_HOST bez oznaczenia kopii'; exit 4; }
[[ -f Private/CampaignGibs/catalog.json ]] || { echo 'error=brak Private/CampaignGibs/catalog.json'; exit 4; }
run_dir=$root/Runs/break-kits-$(date +%Y%m%d-%H%M%S)-$$
mkdir -p "$run_dir"
rm -f "$root/Private/BreakKitsHard/ready.json"
t0=$(date +%s)
if ! python3 Tools/break_kits.py >"$run_dir/export.log" 2>&1; then
  echo "error=export log=$run_dir/export.log"; tail -20 "$run_dir/export.log"; exit 4
fi
echo "eksport: $(( $(date +%s) - t0 )) s"
export HOME="${RB_HOME:-$root/Private/home}"
mkdir -p "$HOME"
export XDG_CONFIG_HOME="$HOME/.config" XDG_CACHE_HOME="$HOME/.cache" XDG_DATA_HOME="$HOME/.local/share"
export DOTNET_CLI_TELEMETRY_OPTOUT=1
rm -rf -- "$root/Unreal/Content/BreakKitsHard"
t0=$(date +%s)
if ! "$UE_ROOT/Engine/Binaries/Linux/UnrealEditor" "$root/Unreal/Ashen02.uproject" \
    -nosplash -nop4 -NoSound -NoAnalytics -NoLiveCoding -NoAutoLoadPackages -NoCrashDialog \
    -unattended -stdout -FullStdOutLogOutput -NoSaveConfig -DisablePlugins=AndroidFileServer \
    -nullrhi \
    "-abslog=$run_dir/engine.log" \
    -ini:EditorPerProjectUserSettings:[/Script/ModelContextProtocol.ModelContextProtocolSettings]:bAutoStartServer=False \
    "-ExecutePythonScript=$root/Tools/break_kits.py" \
    >"$run_dir/output.log" 2>&1 || [[ ! -s $root/Private/BreakKitsHard/ready.json ]]; then
  echo "error=import log=$run_dir/output.log"; tail -20 "$run_dir/output.log"; exit 5
fi
echo "import: $(( $(date +%s) - t0 )) s"
echo "BreakKitsHard gotowe: $(cat "$root/Private/BreakKitsHard/ready.json") log=$run_dir"
