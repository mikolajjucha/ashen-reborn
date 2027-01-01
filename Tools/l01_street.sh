#!/usr/bin/env bash
# Światło ulic: siatka z lightmap (Private/<tag>Lights/street.bin) i materiał /Game/Street/M_Street.
#   bash Tools/l01_street.sh dane l01_a|l02_a                          sama siatka, bez UE
#   Runs/ue-slot.sh import bash Tools/l01_street.sh material [projekt] materiał (raz, wspólny dla map)
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd -P)
source "$root/.local.sh"
case ${1:-} in
dane) export RB_HOST RB_MAP=${2:?mapa}; exec python3 -I "$root/Tools/l01_street.py";;
material) ;;
*) sed -n 2,4p "$0"; exit 2;;
esac
project=$(cd "${2:-$root/Unreal}" && pwd)
mkdir -p "$root/Runs"
RB_OUT=$(mktemp -d "$root/Runs/street-import-XXXXXXXX"); export RB_OUT
export HOME="${RB_HOME:-$root/Private/home}"
export XDG_CONFIG_HOME="$HOME/.config" XDG_CACHE_HOME="$HOME/.cache" XDG_DATA_HOME="$HOME/.local/share"
flock -o -w 900 "$root/Runs/ue.lock" "$UE_ROOT/Engine/Binaries/Linux/UnrealEditor" "$project/Ashen02.uproject" \
    -nosplash -nop4 -NoSound -NoAnalytics -NoLiveCoding -NoAutoLoadPackages -NoCrashDialog \
    -unattended -stdout -FullStdOutLogOutput -NoSaveConfig -nullrhi "-abslog=$RB_OUT/engine.log" \
    -ini:EditorPerProjectUserSettings:[/Script/ModelContextProtocol.ModelContextProtocolSettings]:bAutoStartServer=False \
    "-ExecutePythonScript=$project/Content/Python/l01_street_import.py" >"$RB_OUT/output.log" 2>&1 || true
[[ -s $RB_OUT/ready ]] || { grep -m5 -iE "error|Traceback" "$RB_OUT/output.log"; exit 1; }
echo "$RB_OUT"
