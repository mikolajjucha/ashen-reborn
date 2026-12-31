#!/usr/bin/env bash
# Without arguments: the launcher (normally through ./ashen play-game).
# "host <id> <width>": the Source side, run by launcher.py inside Gamescope.
set -euo pipefail
bridge=$(cd -P "$(dirname "$0")" && pwd)
if [[ ${1:-} != host ]];then exec python3 "$bridge/launcher.py";fi
id=$2 width=$3
: "${RB_HOST:?Brak kopii Source}" "${RB_SESSION:?}" "${RB_DESKTOP:?}" "${RB_LAUNCHER_PID:?}"
cd -P "$RB_HOST"
root=$PWD
[[ -f .ashen-l00-sandbox && $(realpath compat/pfx) == "$root/compat/pfx" && $(realpath game) == "$root/game" ]]
[[ $id =~ ^[a-zA-Z0-9_]+$ && ${RB_SAVE:-} =~ ^[a-zA-Z0-9_]+$ ]] || exit 3
exec 9>lock
# A restart may still meet the previous wineserver holding the lock.
flock -w 30 9 || exit 3
! pgrep -ix mm.exe || exit 3
d=$root/runs/$id
mkdir -p "$root/runs"
mkdir "$d"
unset RB_CAPTURE
if [[ ${RB_MANUAL_L00:-0} == 1 ]];then export RB_CAPTURE="Z:$d/an01.bin";fi
cd game
[[ $(realpath mm/cfg) == "$root/game/mm/cfg" && ! -L mm/cfg/config.cfg && ! -e "mm/cfg/$id.cfg" ]]
export RB_LITE=1 RB_PLAY=1 RB_CAMPAIGN=1
export STEAM_COMPAT_CLIENT_INSTALL_PATH="$HOME/.local/share/Steam"
export STEAM_COMPAT_DATA_PATH="$root/compat"
export STEAM_COMPAT_INSTALL_PATH="$PWD"
export SteamAppId=2100 SteamGameId=2100 STEAM_COMPAT_APP_ID=2100
export PROTON_LOG_DIR="$d"
export WINEDLLOVERRIDES='d3d9=n,b;nvngx_dlssg,nvofapi64='
export WINEDEBUG=fixme-all,warn+seh
export PXR_PLUGINPATH_NAME="Z:${PWD}/lss/usd_plugins"
app="$STEAM_COMPAT_CLIENT_INSTALL_PATH/steamapps/common"
p="$app/Proton - Experimental/proton"
wineserver="$app/Proton - Experimental/files/bin/wineserver"
start=("$app/SteamLinuxRuntime_4/_v2-entry-point" --verb=run -- "$p")
for f in "$bridge"/cfg/*.cfg;do cmp "$f" "mm/cfg/${f##*/}";done
mkdir -p ashen_r2/screenshots
# Heal a copy whose previous session was killed before its cleanup.
if [[ ! -f d3d9.dll && -f "$root/local/rb-remix.dll" ]];then mv "$root/local/rb-remix.dll" d3d9.dll;fi
test -f d3d9.dll && test ! -e "$root/local/rb-remix.dll" || exit 6
game= watcher= monitor=
cleanup(){
 local rc=0
 if [[ -n $game ]] && kill -0 "$game" 2>/dev/null;then WINEPREFIX="$root/compat/pfx" "$wineserver" -k || true;fi
 [[ -z $monitor ]] || kill "$monitor" 2>/dev/null || true
 [[ -z $watcher ]] || touch "$d/stop"
 if [[ -f "$d/config-before.cfg" ]];then
  cp -p "$d/config-before.cfg" mm/cfg/config.cfg
  rm -f "mm/cfg/$id.cfg" mm/cfg/ashen_cmd.cfg
 fi
 if [[ -f "$d/bridge-before.dll" ]];then
  cp -p "$d/bridge-before.dll" bin/addons/bridge.dll
  cmp -s "$d/bridge-before.dll" bin/addons/bridge.dll || { echo 'ERROR: bridge.dll restoration failed' >&2; rc=1; }
 fi
 if [[ -f "$root/local/rb-remix.dll" && ! -f d3d9.dll ]];then mv "$root/local/rb-remix.dll" d3d9.dll;fi
 return "$rc"
}
trap cleanup EXIT
trap 'exit 130' HUP INT TERM
cp mm/cfg/config.cfg "$d/config-before.cfg"
[[ -f bin/addons/bridge.dll && ! -L bin/addons/bridge.dll ]]
python3 "$bridge/launcher.py" plugin "$d/bridge.dll" > "$d/bridge-build.log" 2>&1
[[ -s "$d/bridge.dll" ]]
cp -p bin/addons/bridge.dll "$d/bridge-before.dll"
cp "$d/bridge.dll" bin/addons/bridge.dll
cmp -s "$d/bridge.dll" bin/addons/bridge.dll
if [[ $RB_SAVE == new ]];then load=(+cl_mouselook 1 +map l00);else load=(+cl_mouselook 1 +load "$RB_SAVE");fi
# No replay waits here: the binds must work as soon as the map runs.
{
 sed '/^exec motion/d;/^connect /d;/^wait/d' "$bridge/cfg/rb.cfg"
 sed '/^bind F9 /d;/^developer /d' "$bridge/play.cfg"
 printf 'developer 2\nbind F6 "save quick"\nbind F9 "load quick"\nbind F10 "exec ashen_cmd"\n'
 cat "$RB_SESSION/boot.cfg"
} >"mm/cfg/$id.cfg"
mv d3d9.dll "$root/local/rb-remix.dll"
args=(-novid -dev -windowed -w "$width" -h "$((width * 9 / 16))" -condebug -tempcontent -dxlevel 90 +mat_dxlevel 90 +mat_vsync 0 +sv_cheats 0 "${load[@]}" +exec "$id")
cp rtx.conf mm/cfg/rb.cfg "$d"
[[ $(realpath ashen_r2) == "$root/game/ashen_r2" && ! -L ashen_r2/console.log ]]
if [[ -e ashen_r2/console.log ]];then mv -- ashen_r2/console.log "$d/console-before.log";fi
nvidia-smi --query-gpu=timestamp,memory.used,utilization.gpu,power.draw --format=csv -l 1 > "$d/gpu" 9>&- &
monitor=$!
export RB_LAUNCH_PID=$$
python3 "$bridge/record.py" "$d" > "$d/record.log" 2> "$d/record-err" 9>&- &
watcher=$!
set +e
"${start[@]}" run "$PWD/mm.exe" "${args[@]}" > "$d/out" 2>&1 &
game=$!
while kill -0 "$game" 2>/dev/null;do
 if [[ -f "$RB_SESSION/stop-input" ]] || ! kill -0 "$watcher" 2>/dev/null || ! kill -0 "$RB_LAUNCHER_PID" 2>/dev/null;then
  touch "$RB_SESSION/stop-input"
  for i in {1..20};do kill -0 "$game" 2>/dev/null || break; sleep .4; done
  if kill -0 "$game" 2>/dev/null;then WINEPREFIX="$root/compat/pfx" "$wineserver" -k;fi
  break
 fi
 if [[ -f "$RB_SESSION/press" ]];then
  python3 "$bridge/launcher.py" press F10
  sleep .3
  rm -f "$RB_SESSION/press"
 fi
 sleep .2
done
wait "$game"
rc=$?
# The recorder ending first (crash) must count as a failure.
if ! kill -0 "$watcher" 2>/dev/null && [[ ! -f "$RB_SESSION/stop-input" && $rc == 0 ]];then rc=5;fi
touch "$d/stop"
wait "$watcher"
echo "$rc" > "$d/exit"
for f in ashen_r2/console.log ashen_r2/screenshots;do if test -e "$f";then mv "$f" "$d/";fi;done
tail -3 "$d/out"; tail -3 "$d/console.log"
exit "$rc"
