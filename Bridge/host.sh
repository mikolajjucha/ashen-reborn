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
game=
cleanup(){
 local cleanup_rc=$?
 trap '' HUP INT TERM
 set +e
 if [[ -n ${monitor:-} ]];then kill "$monitor" 2>/dev/null || true;fi
 if [[ -n ${game:-} ]] && kill -0 "$game" 2>/dev/null;then
  touch "$RB_SESSION/stop-input" || true
  for i in {1..20};do kill -0 "$game" 2>/dev/null || break; sleep .4; done
  if kill -0 "$game" 2>/dev/null;then
   WINEPREFIX="$root/compat/pfx" "$app/Proton - Experimental/files/bin/wineserver" -k || true
   kill "$game" 2>/dev/null || true
  fi
 fi
 if [[ -n ${watcher:-} ]];then touch "$d/stop";fi
 if [[ $play == 1 ]];then python3 -B "$bridge/language.py" off "$root/game" || cleanup_rc=1;fi
 if [[ $play == 1 && -f "$d/config-before.cfg" ]];then
  cp -p "$d/config-before.cfg" mm/cfg/config.cfg || cleanup_rc=1
  rm -f "mm/cfg/$1.cfg" || cleanup_rc=1
 fi
 if [[ ( $chapter_probe == 1 || $campaign_mode == 1 ) && -f "$d/bridge-before.dll" ]];then
  cp -p "$d/bridge-before.dll" bin/addons/bridge.dll || cleanup_rc=1
  cmp -s "$d/bridge-before.dll" bin/addons/bridge.dll || { echo 'ERROR: bridge.dll restoration failed' >&2; cleanup_rc=1; }
 fi
 if [[ -f "$root/local/rb-remix.dll" && ! -f d3d9.dll ]]; then mv "$root/local/rb-remix.dll" d3d9.dll || cleanup_rc=1;fi
 exit "$cleanup_rc"
}
# Heal a copy whose previous session was killed before its cleanup (as game.sh).
if [[ ! -f d3d9.dll && -f "$root/local/rb-remix.dll" ]];then mv "$root/local/rb-remix.dll" d3d9.dll;fi
test -f d3d9.dll && test ! -e "$root/local/rb-remix.dll" || exit 6
trap 'cleanup "$1"' EXIT
trap 'exit 130' HUP INT TERM
cfg=rb
if [[ $play == 1 ]];then
 [[ $(realpath mm/cfg) == "$root/game/mm/cfg" && ! -L mm/cfg/config.cfg && ! -e "mm/cfg/$1.cfg" ]]
 cp -p mm/cfg/config.cfg "$d/config-before.cfg.part"
 mv "$d/config-before.cfg.part" "$d/config-before.cfg"
 # Texts of the game in RB_LANG; the cleanup takes them out again.
 python3 -B "$bridge/language.py" on "$PWD" || echo 'Ostrzeżenie: teksty gry zostają po angielsku.'
 cfg=$1
 save=${RB_SAVE:-r96guards}
 if [[ $chapter_probe == 1 ]];then
  [[ $save == r96chapter ]]
  level=$(python3 "$bridge/saves.py" --chapter-probe "$save")
  [[ $level == *'L01_A diagnostyka izolowana' ]]
  [[ -f bin/addons/bridge.dll && ! -L bin/addons/bridge.dll ]]
  cp -p bin/addons/bridge.dll "$d/bridge-before.dll.part"
  mv "$d/bridge-before.dll.part" "$d/bridge-before.dll"
  cp "$bridge/bridge.dll" bin/addons/bridge.dll
  sha256sum "$d/bridge-before.dll" "$bridge/bridge.dll" bin/addons/bridge.dll > "$d/bridge-swap.sha256"
 elif [[ $campaign_mode == 1 ]];then
  [[ $chapter_probe == 0 && -f "$root/.ashen-l00-sandbox" && -f bin/addons/bridge.dll && ! -L bin/addons/bridge.dll ]]
  save_line=$(python3 "$bridge/saves.py" --campaign "$save");echo "$save_line"
  if [[ ${RB_SOURCE_FAST:-1} != 0 && ${RB_BRIDGE_REBUILD:-0} != 1 ]];then
   python3 "$bridge/launcher.py" plugin "$d/bridge.dll" > "$d/bridge-build.log" 2>&1
   [[ -s "$d/bridge.dll" ]]
   cp -p bin/addons/bridge.dll "$d/bridge-before.dll.part"
   mv "$d/bridge-before.dll.part" "$d/bridge-before.dll"
   cp "$d/bridge.dll" bin/addons/bridge.dll
   cmp -s "$d/bridge.dll" bin/addons/bridge.dll
   sha256sum "$d/bridge-before.dll" "$d/bridge.dll" bin/addons/bridge.dll > "$d/bridge-swap.sha256"
  else
   bash "$bridge/build.sh" > "$d/bridge-build.log" 2>&1
   [[ -s "$bridge/bridge.dll" ]]
   cp -p bin/addons/bridge.dll "$d/bridge-before.dll.part"
   mv "$d/bridge-before.dll.part" "$d/bridge-before.dll"
   cp "$bridge/bridge.dll" bin/addons/bridge.dll
   cmp -s "$bridge/bridge.dll" bin/addons/bridge.dll
   sha256sum "$d/bridge-before.dll" "$bridge/bridge.dll" bin/addons/bridge.dll > "$d/bridge-swap.sha256"
  fi
 else
  python3 "$bridge/saves.py" "$save"
 fi
 if [[ $campaign_mode == 1 && $save == new ]];then
  # The game starts L00 with "map_warrior": class 1 brings the Dark Vision spell.
  start_class=${RB_START_CLASS:-1}
  [[ $start_class =~ ^[0-3]$ ]] || start_class=1
  restart="mm_start_as_class $start_class;map l00"
  load=(+cl_mouselook 1 +mm_start_as_class "$start_class" +map l00)
 else
  restart="load $save"
  load=(+cl_mouselook 1 +load "$save")
 fi
 { sed '/^exec motion/d;/^connect /d' "$bridge/cfg/rb.cfg"; sed "s/load r96guards/$restart/" "$bridge/play.cfg"; bash "$bridge/sound.sh"; [[ ${RB_MOUSE_FIX:-1} == 0 ]] || printf 'm_filter 0\n'; } | {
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
 # Keep probes and scripted campaigns on their existing diagnostics.
 export WINEDEBUG=fixme-all,warn+seh
 if [[ ${RB_VERIFY:-0} != 1 && $chapter_probe == 0 && ( ${RB_MANUAL_L00:-0} == 1 || $campaign_mode == 0 ) ]];then
  source "$bridge/game.sh"
  ashen_profile_env "$d"
  ashen_profile_cfg >>"mm/cfg/$cfg.cfg"
  echo "source_profile id=$1 WINEDEBUG=$WINEDEBUG no_debugstr=${RB_NO_DEBUGSTR:-1} gameframe=${RB_GAMEFRAME:-1}"
 fi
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
  if [[ $save == r96chapter || ( $save == autosave && $from_arch == 0 && $from_undead == 0 ) ]];then
   read -r _ level _ <<<"$save_line"  # map of the save, checked by saves.py
   printf '%s\n' "$level" > "$d/map";sha256sum "$(python3 "$bridge/levels.py" "$level")" > "$d/map-bsp"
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
nvidia-smi --query-gpu=timestamp,memory.used,utilization.gpu,power.draw --format=csv -l 1 > "$d/gpu" 9>&- &
monitor=$!
export RB_LAUNCH_PID=$$
python3 "$bridge/record.py" "$d" > "$d/record.log" 2> "$d/record-err" 9>&- &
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
  sleep "${RB_HOST_POLL:-.1}"
 done
 wait "$game"
else
 timeout --kill-after=6 110 "${start[@]}" run "$PWD/mm.exe" "${args[@]}" > "$d/out" 2>&1
fi
rc=$?
if test "$rc" = 124; then WINEPREFIX="$root/compat/pfx" "$app/Proton - Experimental/files/bin/wineserver" -k; fi
touch "$d/stop"
wait "$watcher" || { if [[ $rc == 0 ]];then rc=5;fi; }
echo "$rc" > "$d/exit"
for f in ashen_r2/console.log ashen_r2/screenshots d3d9.log mm_d3d9.log .trex/NvRemixBridge.log rtx-remix/logs;do if test -e "$f";then mv "$f" "$d/";fi;done
ls "$d/screenshots"|xargs
tail -3 "$d/out"; tail -3 "$d/console.log"; date; exit "$rc"
