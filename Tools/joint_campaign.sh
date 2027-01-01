#!/usr/bin/env bash
# One command for the reviewed campaign. Run under the project's import slot.
#   bash Runs/ue-slot.sh import bash Tools/joint_campaign.sh /absolute/work
#   bash Tools/joint_campaign.sh /absolute/work --restore    (with UE closed)
set -euo pipefail
cd "$(dirname "$0")/.."
work=$(realpath -m "${1:?work directory}")
export PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
if [[ ${2:-} == --restore ]]; then
    exec python3 Tools/joint_campaign.py --work "$work" --restore
fi
mkdir -p "$work"
# The campaign snapshot predates the world Look import for L02_A. Build
# that library once, using the supplied masks if they are available.
if [[ ! -s Unreal/Content/L02Look/M_MapLook.uasset && ${2:-} != --prepare-only ]]; then
    if [[ -d Unreal/Content/L02Look ]]; then
        echo 'L02Look exists but is incomplete. Keep its contents before rebuilding.' >&2
        exit 1
    fi
    if [[ ! -s Private/L02Look/spec.json ]]; then
        ( source .local.sh; export RB_HOST RB_MAP=l02_a PYTHONPATH=$PWD/Tools
          ulimit -v 3100000; python3 Tools/map_look_mats.py )
    fi
    RB_LOOK_IMPORT_ONLY=1 bash Tools/map_look_mats.sh l02_a
fi
if [[ ${2:-} != --import-only ]]; then
    run=$(realpath --relative-to="$PWD" "$work")
    baseline=$PWD/Private
    if [[ -d "$work/base" ]]; then baseline=$run/base; fi
    ( ulimit -v 3100000
      python3 -u Tools/joint_height.py --all --entities --pack --complete --baseline "$baseline" --out "$run/candidates"
      python3 Tools/joint_campaign.py --work "$work" )
fi
if [[ ${2:-} == --prepare-only ]]; then exit 0; fi
source .local.sh
export HOME=$RB_HOME XDG_CONFIG_HOME=$RB_HOME/.config XDG_CACHE_HOME=$RB_HOME/.cache XDG_DATA_HOME=$RB_HOME/.local/share
export RB_BASE=$PWD/Private RB_OUT=$work RB_JOINT_WORK=$work
: > "$work/report"
"$UE_ROOT/Engine/Binaries/Linux/UnrealEditor" "$PWD/Unreal/Ashen02.uproject" -nosplash -nop4 -NoSound \
 -NoAnalytics -NoLiveCoding -NoAutoLoadPackages -NoCrashDialog -unattended -stdout -FullStdOutLogOutput \
 -NoSaveConfig -nullrhi -ini:EditorPerProjectUserSettings:[/Script/ModelContextProtocol.ModelContextProtocolSettings]:bAutoStartServer=False \
 "-ExecutePythonScript=$PWD/Unreal/Content/Python/joint_import.py" > "$work/import.log" 2>&1
grep '^READY joints' "$work/report"
