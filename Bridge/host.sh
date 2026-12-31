#!/bin/bash
set -eu
bridge=$(cd -P "$(dirname "$0")" && pwd)
cd -P "$RB_HOST"
root=$PWD
[[ -f .ashen-l00-sandbox && $(realpath compat/pfx) == "$root/compat/pfx" && $(realpath game) == "$root/game" ]]
export RB_LITE=1
exec 9>lock
flock -n 9
[[ "$1" =~ ^[a-zA-Z0-9_]+$ ]] && ! pgrep -ix mm.exe || exit 3
d=$root/runs/$1
mkdir "$d"
unset RB_CAPTURE
if [[ ${RB_MANUAL_L00:-0} == 1 ]];then export RB_CAPTURE="Z:$d/an01.bin";fi
cd game
export STEAM_COMPAT_CLIENT_INSTALL_PATH="$HOME/.local/share/Steam"
export STEAM_COMPAT_DATA_PATH="$root/compat"
export STEAM_COMPAT_INSTALL_PATH="$PWD"
export SteamAppId=2100 SteamGameId=2100 STEAM_COMPAT_APP_ID=2100
export PROTON_LOG=1 PROTON_LOG_DIR="$d"
export WINEDLLOVERRIDES='d3d9=n,b;nvngx_dlssg,nvofapi64='
export WINEDEBUG=+loaddll
export PXR_PLUGINPATH_NAME="Z:${PWD}/lss/usd_plugins"
app="$STEAM_COMPAT_CLIENT_INSTALL_PATH/steamapps/common"
p="$app/Proton - Experimental/proton"
start=("$app/SteamLinuxRuntime_4/_v2-entry-point" --verb=run -- "$p")
mkdir -p ashen_r2/screenshots
load=(+load r96guards)
for f in "$bridge"/cfg/*.cfg;do cmp "$f" "mm/cfg/${f##*/}";done
play=${RB_PLAY:-0}
chapter_probe=${RB_CHAPTER_PROBE:-0}
campaign_mode=${RB_CAMPAIGN:-0}
test_map_io=${RB_TEST_MAP_IO:-0}
shelf_save=${RB_TEST_SHELF_SAVE:-0}
from_shelf=${RB_TEST_FROM_SHELF:-0}
from_arch=${RB_TEST_FROM_ARCH:-0}
from_undead=${RB_TEST_FROM_UNDEAD:-0}
[[ $test_map_io == 0 || $test_map_io == 1 ]] || exit 3
[[ $test_map_io == 0 || ( ${RB_VERIFY:-0} == 1 && $campaign_mode == 1 ) ]] || exit 3
[[ $shelf_save == 0 || ( $shelf_save == 1 && ${RB_VERIFY:-0} == 1 && $play == 1 && $campaign_mode == 1 ) ]] || exit 3
[[ $from_shelf == 0 || ( $from_shelf == 1 && ${RB_VERIFY:-0} == 1 && $play == 1 && $campaign_mode == 1 && ${RB_TEST_TUNNEL:-0} == 1 ) ]] || exit 3
[[ $from_arch == 0 || ( $from_arch == 1 && ${RB_VERIFY:-0} == 1 && $play == 1 && $campaign_mode == 1 && ${RB_TEST_SWORD:-0} == 1 ) ]] || exit 3
[[ $from_undead == 0 || ( $from_undead == 1 && ${RB_VERIFY:-0} == 1 && $play == 1 && $campaign_mode == 1 && ${RB_TEST_UNDEAD:-0} == 1 ) ]] || exit 3
[[ $from_arch == 0 || ( $from_shelf == 0 && $shelf_save == 0 && $from_undead == 0 ) ]] || exit 3
[[ $from_undead == 0 || ( $from_arch == 0 && $from_shelf == 0 && $shelf_save == 0 ) ]] || exit 3
[[ $shelf_save == 0 || ${RB_SAVE:-} == new ]] || exit 3
[[ $from_shelf == 0 || ${RB_SAVE:-} == ashen_shelf ]] || exit 3
[[ $from_arch == 0 || ${RB_SAVE:-} == autosave ]] || exit 3
[[ $from_undead == 0 || ${RB_SAVE:-} == autosave ]] || exit 3
cleanup(){
 local cleanup_rc=0
 if [[ -n ${monitor:-} ]];then kill "$monitor" 2>/dev/null || true;fi
 if [[ -n ${watcher:-} ]];then touch "$d/stop";fi
 if [[ $play == 1 && -f "$d/config-before.cfg" ]];then
  cp -p "$d/config-before.cfg" mm/cfg/config.cfg
  rm -f "mm/cfg/$1.cfg"
 fi
 if [[ ( $chapter_probe == 1 || $campaign_mode == 1 ) && -f "$d/bridge-before.dll" ]];then
  cp -p "$d/bridge-before.dll" bin/addons/bridge.dll
  cmp -s "$d/bridge-before.dll" bin/addons/bridge.dll || { echo 'ERROR: bridge.dll restoration failed' >&2; cleanup_rc=1; }
 fi
 if [[ -f "$root/local/rb-remix.dll" && ! -f d3d9.dll ]]; then mv "$root/local/rb-remix.dll" d3d9.dll;fi
 return "$cleanup_rc"
}
test -f d3d9.dll && test ! -e "$root/local/rb-remix.dll" || exit 6
trap 'cleanup "$1"' EXIT
trap 'exit 130' HUP INT TERM
cfg=rb
if [[ $play == 1 ]];then
 [[ $(realpath mm/cfg) == "$root/game/mm/cfg" && ! -L mm/cfg/config.cfg && ! -e "mm/cfg/$1.cfg" ]]
 cp mm/cfg/config.cfg "$d/config-before.cfg"
 cfg=$1
 save=${RB_SAVE:-r96guards}
 if [[ $chapter_probe == 1 ]];then
  [[ $save == r96chapter ]]
  level=$(python3 "$bridge/saves.py" --chapter-probe "$save")
  [[ $level == *'L01_A diagnostyka izolowana' ]]
  [[ -f bin/addons/bridge.dll && ! -L bin/addons/bridge.dll ]]
  cp -p bin/addons/bridge.dll "$d/bridge-before.dll"
  cp "$bridge/bridge.dll" bin/addons/bridge.dll
  sha256sum "$d/bridge-before.dll" "$bridge/bridge.dll" bin/addons/bridge.dll > "$d/bridge-swap.sha256"
 elif [[ $campaign_mode == 1 ]];then
  [[ $chapter_probe == 0 && -f "$root/.ashen-l00-sandbox" && -f bin/addons/bridge.dll && ! -L bin/addons/bridge.dll ]]
  python3 "$bridge/saves.py" --campaign "$save"
  bash "$bridge/build.sh" > "$d/bridge-build.log" 2>&1
  [[ -s "$bridge/bridge.dll" ]]
  cp -p bin/addons/bridge.dll "$d/bridge-before.dll"
  cp "$bridge/bridge.dll" bin/addons/bridge.dll
  cmp -s "$bridge/bridge.dll" bin/addons/bridge.dll
  sha256sum "$d/bridge-before.dll" "$bridge/bridge.dll" bin/addons/bridge.dll > "$d/bridge-swap.sha256"
 else
  python3 "$bridge/saves.py" "$save"
 fi
 if [[ $campaign_mode == 1 && $save == new ]];then
  restart="map l00"
  load=(+cl_mouselook 1 +map l00)
 else
  restart="load $save"
  load=(+cl_mouselook 1 +load "$save")
 fi
 { sed '/^exec motion/d;/^connect /d' "$bridge/cfg/rb.cfg"; sed "s/load r96guards/$restart/" "$bridge/play.cfg"; } | {
  if [[ $test_map_io == 1 || ( $campaign_mode == 1 && $save == new ) ]];then sed 's/^developer 0$/developer 2/'
  else cat
  fi
 } | {
  if [[ $shelf_save == 1 ]];then
   if [[ ! -e mm/SAVE/ashen_shelf.sav && ! -L mm/SAVE/ashen_shelf.sav ]];then
    sed '/^developer /a bind F6 "save ashen_shelf"'
   else cat
   fi
  elif [[ $from_shelf == 1 || $from_arch == 1 || $from_undead == 1 ]];then sed 's/^developer 0$/developer 2/'
  else cat
  fi
 } >"mm/cfg/$cfg.cfg"
 unset PROTON_LOG
 # Keep Wine's error and exception lines in $d/out: a crash of the game must leave a cause.
 export WINEDEBUG=fixme-all,warn+seh
fi
if [[ "${RB_LITE:-0}" == 1 ]];then
 mv d3d9.dll "$root/local/rb-remix.dll"
 args=(-novid -dev -windowed -w "$2" -h "$(( $2 == 800 ? 600 : $2 * 9 / 16 ))" -condebug -tempcontent -dxlevel 90 +mat_dxlevel 90 +mat_vsync 0 +sv_cheats 0 "${load[@]}" +exec "$cfg")
fi
cp rtx.conf mm/cfg/rb.cfg "$d"
 if [[ $chapter_probe == 1 ]];then
 printf 'L01_A\n' > "$d/map"
 sha256sum ashen_scenery/maps/l01_a.bsp > "$d/map-bsp"
 elif [[ $campaign_mode == 1 ]];then
  if [[ $save == r96chapter || ( $save == autosave && $from_arch == 0 && $from_undead == 0 ) ]];then printf 'L01_A\n' > "$d/map";sha256sum ashen_scenery/maps/l01_a.bsp > "$d/map-bsp"
  else printf 'L00\n' > "$d/map";sha256sum ashen_r2/maps/l00.bsp > "$d/map-bsp";fi
 else
 sha256sum ashen_r2/maps/l00.bsp > "$d/map"
fi
# Keep a crashed session's getpos lines out of the new recording.
[[ $(realpath ashen_r2) == "$root/game/ashen_r2" && ! -L ashen_r2/console.log ]]
if [[ -e ashen_r2/console.log ]];then
 [[ -f ashen_r2/console.log ]]
 mv -- ashen_r2/console.log "$d/console-before.log"
fi
date
nvidia-smi --query-gpu=timestamp,memory.used,utilization.gpu,power.draw --format=csv -l 1 > "$d/gpu" &
monitor=$!
export RB_LAUNCH_PID=$$
python3 "$bridge/record.py" "$d" > "$d/record.log" 2> "$d/record-err" &
watcher=$!
set +e
if [[ $play == 1 ]];then
 "${start[@]}" run "$PWD/mm.exe" "${args[@]}" > "$d/out" 2>&1 &
 game=$!
 while kill -0 "$game" 2>/dev/null;do
  if [[ -f "$RB_SESSION/stop-input" ]] || ! kill -0 "$watcher" 2>/dev/null;then
   for i in {1..20};do kill -0 "$game" 2>/dev/null || break; sleep .4; done
   if kill -0 "$game" 2>/dev/null;then WINEPREFIX="$root/compat/pfx" "$app/Proton - Experimental/files/bin/wineserver" -k;fi
   break
  fi
  sleep .5
 done
 wait "$game"
else
 timeout --kill-after=6 110 "${start[@]}" run "$PWD/mm.exe" "${args[@]}" > "$d/out" 2>&1
fi
rc=$?
if test "$rc" = 124; then WINEPREFIX="$root/compat/pfx" "$app/Proton - Experimental/files/bin/wineserver" -k; fi
touch "$d/stop"
wait "$watcher"
echo "$rc" > "$d/exit"
for f in ashen_r2/console.log ashen_r2/screenshots d3d9.log mm_d3d9.log .trex/NvRemixBridge.log rtx-remix/logs;do if test -e "$f";then mv "$f" "$d/";fi;done
ls "$d/screenshots"|xargs
tail -3 "$d/out"; tail -3 "$d/console.log"; date; exit "$rc"
