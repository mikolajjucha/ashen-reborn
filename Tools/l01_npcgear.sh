#!/usr/bin/env bash
# Hełmy i tarcze NPC do Private/L01Gear z oznaczonej kopii RB_HOST. UE nic nie
# importuje: AshenRig.h czyta pliki .rig i PNG w czasie gry, tak jak L01Rig.
set -euo pipefail
cd -P "$(dirname "$0")/.."
source .local.sh
export RB_HOST
[[ -f $RB_HOST/.ashen-l00-sandbox ]] || { echo 'error=RB_HOST bez oznaczenia kopii'; exit 4; }
cd Private
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=../Tools python3 ../Tools/l01_npcgear.py
