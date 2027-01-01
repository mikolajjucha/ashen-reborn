#!/usr/bin/env bash
# The new ground for every map, one import after another:
#   bash Tools/new_ground_all.sh --estimate [maps]   table only: sectors, m2, paving, million triangles, MB, minutes
#   bash Tools/new_ground_all.sh --run [maps]        makes them; a map that is ready is skipped (FORCE=1 makes it again)
# Each map takes its own turn in Runs/ue-slot.sh. A failed map is named at the end, the others go on.
set -euo pipefail
root=$(cd -P "$(dirname "$0")/.." && pwd)
source "$root/.local.sh"
export RB_HOST RB_PBR OPENBLAS_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1
do=${1:-}; shift || true
maps=("$@")
((${#maps[@]})) || mapfile -t maps < <(grep -oP 'ASHEN_MAP\("\K\w+' "$root/Bridge/maps.h" | tr A-Z a-z)
tag(){ [[ $1 == l00 ]] && echo L00 || (cd "$root/Tools" && RB_MAP=$1 python3 -c 'from maps import TAG; print(TAG)'); }
case $do in
--estimate)
 printf 'mapa\tsektory\tm2\tbruk m2\tmln trojkatow\tMB\tminuty\n'
 cd "$root/Private"
 printf '%s\n' "${maps[@]}" | xargs -P4 -I{} sh -c 'RB_MAP={} python3 -W ignore ../Tools/new_ground_estimate.py 2>/dev/null || echo "{}	BLAD"' | sort |
  awk -F'\t' '{print;s+=$2;a+=$3;p+=$4;t+=$5;m+=$6;k+=$7}END{printf "razem\t%d\t%d\t%d\t%.1f\t%d\t%.0f\n",s,a,p,t,m,k}' ;;
--run)
 slot=$root/Runs/ue-slot.sh; bad=()
 for map in "${maps[@]}";do
  t=$(tag "$map")
  if [[ ${FORCE:-0} != 1 && -s $root/Private/NewGround/$t/ready.json ]];then echo "$map: gotowa";continue;fi
  free=$(df -Pm "$root" | awk 'NR==2{print $4}')
  ((free>20000)) || { echo "malo miejsca: $free MB";exit 1; }
  echo "== $map $(date +%H:%M)"
  "$slot" import bash "$root/Tools/new_ground.sh" "$map" || bad+=("$map")
 done
 echo "nieudane: ${bad[*]:-brak}"; ((${#bad[@]}==0)) ;;
*) sed -n 2,6p "$0";exit 2 ;;
esac
