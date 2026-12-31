#!/usr/bin/env bash
# Import the exported spell textures and build /Game/SpellFx from nothing.
# A reimport over old assets keeps their first settings, as in
# Tools/import_l00_props.sh.
set -euo pipefail
cd -P "$(dirname "$0")/.."
root=$PWD
if [[ ${RB_UE_LOCKED:-0} != 1 ]]; then
  mkdir -p Runs
  exec env RB_UE_LOCKED=1 flock -n -o -E 3 Runs/ue.lock bash "$root/Tools/spell_fx.sh"
fi
source .local.sh
[[ -s Private/SpellFx/spells.json ]] || { echo "error=missing Private/SpellFx/spells.json (run Tools/spell_fx.py)"; exit 4; }
run_dir=$root/Runs/spell-fx-$(date +%Y%m%d-%H%M%S)-$$
mkdir -p "$run_dir/old"
export RB_OUT="$run_dir" RB_PRIVATE="$root/Private"
export HOME="${RB_HOME:-$root/Private/home}"
mkdir -p "$HOME"
export XDG_CONFIG_HOME="$HOME/.config" XDG_CACHE_HOME="$HOME/.cache" XDG_DATA_HOME="$HOME/.local/share"
rm -f -- Private/SpellFx/import.ready
if [[ -d Unreal/Content/SpellFx ]]; then mv -- Unreal/Content/SpellFx "$run_dir/old/"; fi
if ! "$UE_ROOT/Engine/Binaries/Linux/UnrealEditor" "$root/Unreal/Ashen02.uproject" \
    -nosplash -nop4 -NoSound -NoAnalytics -NoLiveCoding -NoAutoLoadPackages -NoCrashDialog \
    -unattended -stdout -FullStdOutLogOutput -NoSaveConfig -DisablePlugins=AndroidFileServer \
    -nullrhi "-abslog=$run_dir/engine.log" \
    -ini:EditorPerProjectUserSettings:[/Script/ModelContextProtocol.ModelContextProtocolSettings]:bAutoStartServer=False \
    "-ExecutePythonScript=$root/Unreal/Content/Python/spell_fx_import.py" \
    >"$run_dir/output.log" 2>&1 || [[ ! -s Private/SpellFx/import.ready ]]; then
  rm -rf -- Unreal/Content/SpellFx
  if [[ -d $run_dir/old/SpellFx ]]; then mv -- "$run_dir/old/SpellFx" Unreal/Content/; fi
  echo "error=import (old assets restored) log=$run_dir/output.log"
  exit 5
fi
echo "SpellFx gotowe • $run_dir"
