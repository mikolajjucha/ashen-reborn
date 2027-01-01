#!/usr/bin/env bash
# Run in the import slot. Supply --scans DIR only to rebuild the offline CC0 packs.
set -euo pipefail
cd "$(dirname "$0")/.."
source .local.sh
export RB_HOST PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
mkdir -p "${1:?work folder}"
work=$(realpath "$1")
shift
if [[ ${1:-} != --import-only ]]; then
    python3 Tools/map_look_mats_surface.py "$work" "$@"
fi
export HOME=$RB_HOME XDG_CONFIG_HOME=$RB_HOME/.config XDG_CACHE_HOME=$RB_HOME/.cache XDG_DATA_HOME=$RB_HOME/.local/share
export RB_BASE=$PWD/Private RB_OUT=$work
: > "$work/report"
"$UE_ROOT/Engine/Binaries/Linux/UnrealEditor" "$PWD/Unreal/Ashen02.uproject" -nosplash -nop4 -NoSound \
 -NoAnalytics -NoLiveCoding -NoAutoLoadPackages -NoCrashDialog -unattended -stdout -FullStdOutLogOutput \
 -NoSaveConfig -nullrhi -ini:EditorPerProjectUserSettings:[/Script/ModelContextProtocol.ModelContextProtocolSettings]:bAutoStartServer=False \
 "-ExecutePythonScript=$PWD/Unreal/Content/Python/map_look_mats_surface_import.py" > "$work/import.log" 2>&1
grep '^READY surfaces' "$work/report"
