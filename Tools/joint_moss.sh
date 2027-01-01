#!/usr/bin/env bash
# Run in the import slot after joint_campaign.sh. Put Moss002_1K-PNG.zip in WORK/cc0.
set -euo pipefail
cd "$(dirname "$0")/.."
source .local.sh
export RB_HOST
work=$(realpath "${1:?work folder}")
export PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
if [[ ${2:-} != --import-only ]]; then
    ( ulimit -v 3100000; python3 Tools/joint_moss.py "$work" "${@:2}" )
fi
export HOME=$RB_HOME XDG_CONFIG_HOME=$RB_HOME/.config XDG_CACHE_HOME=$RB_HOME/.cache XDG_DATA_HOME=$RB_HOME/.local/share
export RB_BASE=$PWD/Private RB_OUT=$work
: > "$work/report"
"$UE_ROOT/Engine/Binaries/Linux/UnrealEditor" "$PWD/Unreal/Ashen02.uproject" -nosplash -nop4 -NoSound \
 -NoAnalytics -NoLiveCoding -NoAutoLoadPackages -NoCrashDialog -unattended -stdout -FullStdOutLogOutput \
 -NoSaveConfig -nullrhi -ini:EditorPerProjectUserSettings:[/Script/ModelContextProtocol.ModelContextProtocolSettings]:bAutoStartServer=False \
 "-ExecutePythonScript=$PWD/Unreal/Content/Python/joint_moss_import.py" > "$work/import.log" 2>&1
grep '^READY moss' "$work/report"
