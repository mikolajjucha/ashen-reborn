#!/usr/bin/env bash
# Export only missing gibs and import any new mesh batch through an editor slot.
set -euo pipefail
cd "$(dirname "$0")/.."
project=$PWD
source .local.sh
export RB_HOST RB_PBR PYTHONDONTWRITEBYTECODE=1
if [[ ${1:-} == --audit ]]; then exec python3 Tools/campaign_gibs.py "$@"; fi
[[ ${1:-} == --maps && $# -ge 2 ]] || { echo "użycie: $0 --audit | --maps MAP... | --maps all" >&2; exit 2; }

mkdir -p Private/CampaignGibs Runs
exec 9>Runs/campaign-gibs.lock
flock -xn 9 || { echo "Trwa import katalogu rozpadu." >&2; exit 3; }
python3 Tools/campaign_gibs.py "$@"
[[ -s Private/CampaignGibs/pending.json ]] || exit 0
[[ -f Unreal/Binaries/Linux/libUnrealEditor-Ashen02.so ]] || { echo "Najpierw skompiluj moduł UE." >&2; exit 4; }

base=$project
while [[ ! -x $base/Runs/ue-slot.sh && $base != / ]]; do base=$(dirname "$base"); done
[[ -x $base/Runs/ue-slot.sh ]] || { echo "Brak Runs/ue-slot.sh" >&2; exit 4; }
logs=$(mktemp -d "$base/Runs/campaign-gibs.XXXXXX")
echo "log: $logs/import.log"
bash "$base/Runs/ue-slot.sh" import timeout -k 15 600 "$UE_ROOT/Engine/Binaries/Linux/UnrealEditor" \
    "$project/Unreal/Ashen02.uproject" -nosplash -nop4 -NoSound -NoAnalytics -NoLiveCoding \
    -NoAutoLoadPackages -NoCrashDialog -unattended -stdout -FullStdOutLogOutput -NoSaveConfig \
    -DisablePlugins=AndroidFileServer -nullrhi \
    "-ini:EditorPerProjectUserSettings:[/Script/ModelContextProtocol.ModelContextProtocolSettings]:bAutoStartServer=False" \
    "-ExecutePythonScript=$project/Tools/campaign_gibs.py" >"$logs/import.log" 2>&1
[[ ! -e Private/CampaignGibs/pending.json && -s Private/CampaignGibs/catalog.json ]]
