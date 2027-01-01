#!/usr/bin/env bash
# Without arguments: the launcher (normally through ./ashen play-game).
# "host <id> <width>": the Source side, run by launcher.py inside Gamescope.
# host.sh sources these helpers for manual l00 and play sessions.
ashen_waveout(){
 [[ ${RB_WAVEOUT:-0} == 1 && ${RB_SOUND:-1} != 0 ]]
}
ashen_profile_env(){
 # Keep Wine errors (including SEH) in out. Restore verbose exception logging
 # independently of the engine's console mirroring for crash investigations.
 export WINEDEBUG=fixme-all,warn-seh
 if [[ ${RB_QUIET_SEH:-1} == 0 ]];then export WINEDEBUG=fixme-all,warn+seh;fi
 unset RB_FRAME_PATH
 if [[ ${RB_GAMEFRAME:-1} != 0 ]];then export RB_FRAME_PATH="Z:$1/gameframe.bin";fi
 # host.sh has built its Source arguments in load[] before calling us.
 if [[ ${BASH_SOURCE[0]} != "$0" ]] && ashen_waveout;then load=(-wavonly "${load[@]}");fi
}
ashen_profile_cfg(){
 # The -condebug writer runs before the con_trace check for OutputDebugStringA
 # in engine.dll (2006fcf3..2006fd0c).
 [[ ${RB_NO_DEBUGSTR:-1} == 0 ]] || printf 'con_trace 1\n'
}
if [[ ${BASH_SOURCE[0]} != "$0" ]];then return 0;fi
set -euo pipefail
bridge=$(cd -P "$(dirname "$0")" && pwd)
if [[ ${1:-} != host ]];then exec python3 "$bridge/launcher.py";fi
id=$2 width=$3
: "${RB_HOST:?Brak kopii Source}" "${RB_SESSION:?}" "${RB_DESKTOP:?}" "${RB_LAUNCHER_PID:?}"
stamp(){
 [[ ${RB_SOURCE_TIMING:-1} != 0 ]] || return 0
 local ns mono_ms
 ns=$(date +%s%3N 2>/dev/null || echo 0)
 mono_ms=$(awk '{printf "%d", $1*1000}' /proc/uptime 2>/dev/null || echo 0)
 printf '%s mono_ms=%s stage=%s %s\n' "$(date -u +%Y-%m-%dT%H:%M:%S.%3NZ)" "$mono_ms" "$1" "${2:-}" >> "$RB_SESSION/source-timing.log" 2>/dev/null || true
}
stamp game_sh_enter "id=$id save=${RB_SAVE:-}"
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
# The game starts L00 with "map_warrior": class 1 brings the Dark Vision spell.
start_class=${RB_START_CLASS:-1}
[[ $start_class =~ ^[0-3]$ ]] || start_class=1
new_game(){ # difficulty from the menu; must precede the map
 local easy=0 hard=0
 case ${1:-normal} in easy) easy=1;; hard) hard=1;; esac
 load=(+cl_mouselook 1 +mm_game_easy_difficulty "$easy" +mm_game_hard_difficulty "$hard" +mm_start_as_class "$start_class" +map l00)
}
# The panel capture reads the game window through X11; the WSI layer bypasses it.
if [[ ${RB_UI:-1} != 0 ]];then export DISABLE_GAMESCOPE_WSI=1;fi
export STEAM_COMPAT_CLIENT_INSTALL_PATH="$HOME/.local/share/Steam"
export STEAM_COMPAT_DATA_PATH="$root/compat"
export STEAM_COMPAT_INSTALL_PATH="$PWD"
export SteamAppId=2100 SteamGameId=2100 STEAM_COMPAT_APP_ID=2100
export PROTON_LOG_DIR="$d"
export WINEDLLOVERRIDES='d3d9=n,b;nvngx_dlssg,nvofapi64='
ashen_profile_env "$d"
# Optional built-in waveOut backend. The queued blocks finish once if Source
# stops mixing. It can add latency, so leave DirectSound as the default.
sound_args=()
if ashen_waveout;then sound_args=(-wavonly);fi
stamp source_profile "id=$id WINEDEBUG=$WINEDEBUG no_debugstr=${RB_NO_DEBUGSTR:-1} gameframe=${RB_GAMEFRAME:-1} waveout=${#sound_args[@]}"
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
 local rc=$?
 trap '' HUP INT TERM
 set +e
 if [[ -n $game ]] && { kill -0 "$game" 2>/dev/null || [[ ${used_standby:-0} == 1 ]]; };then WINEPREFIX="$root/compat/pfx" "$wineserver" -k || true;fi
 [[ -z $monitor ]] || kill "$monitor" 2>/dev/null || true
 [[ -z $watcher ]] || touch "$d/stop"
 if [[ -f "$d/config-before.cfg" ]];then
  cp -p "$d/config-before.cfg" mm/cfg/config.cfg || rc=1
  rm -f "mm/cfg/$id.cfg" mm/cfg/ashen_cmd.cfg || rc=1
 fi
 python3 -B "$bridge/language.py" off "$root/game" || rc=1
 if [[ -f "$d/bridge-before.dll" ]];then
  cp -p "$d/bridge-before.dll" bin/addons/bridge.dll || rc=1
  cmp -s "$d/bridge-before.dll" bin/addons/bridge.dll || { echo 'ERROR: bridge.dll restoration failed' >&2; rc=1; }
 fi
 if [[ -f "$root/local/rb-remix.dll" && ! -f d3d9.dll ]];then mv "$root/local/rb-remix.dll" d3d9.dll || rc=1;fi
 exit "$rc"
}
trap cleanup EXIT
trap 'exit 130' HUP INT TERM
cp -p mm/cfg/config.cfg "$d/config-before.cfg.part"
mv "$d/config-before.cfg.part" "$d/config-before.cfg"
# Texts of the game in RB_LANG; the cleanup takes them out again.
python3 -B "$bridge/language.py" on "$PWD" || echo 'Ostrzeżenie: teksty gry zostają po angielsku.'
[[ -f bin/addons/bridge.dll && ! -L bin/addons/bridge.dll ]]
if [[ -n ${RB_BRIDGE_DLL:-} && -s ${RB_BRIDGE_DLL:-} && ${RB_BRIDGE_REBUILD:-0} != 1 ]];then
 cp "$RB_BRIDGE_DLL" "$d/bridge.dll"
 printf 'Bridge: preverified %s\n' "$RB_BRIDGE_DLL" > "$d/bridge-build.log"
else
 python3 "$bridge/launcher.py" plugin "$d/bridge.dll" > "$d/bridge-build.log" 2>&1
fi
[[ -s "$d/bridge.dll" ]]
cp -p bin/addons/bridge.dll "$d/bridge-before.dll.part"
mv "$d/bridge-before.dll.part" "$d/bridge-before.dll"
cp "$d/bridge.dll" bin/addons/bridge.dll
cmp -s "$d/bridge.dll" bin/addons/bridge.dll
stamp bridge_plugin_ready
mv d3d9.dll "$root/local/rb-remix.dll"
cp rtx.conf mm/cfg/rb.cfg "$d"
[[ $(realpath ashen_r2) == "$root/game/ashen_r2" && ! -L ashen_r2/console.log ]]
if [[ -e ashen_r2/console.log ]];then mv -- ashen_r2/console.log "$d/console-before.log";fi
if [[ ${RB_SOURCE_GPU_LOG:-0} == 1 || ${RB_SOURCE_FAST:-1} == 0 ]];then
 nvidia-smi --query-gpu=timestamp,memory.used,utilization.gpu,power.draw --format=csv -l 1 > "$d/gpu" 9>&- &
 monitor=$!
fi
export RB_LAUNCH_PID=$$
fast_cvars=()
if [[ ${RB_SOURCE_FAST:-1} != 0 ]];then
 # Hidden Source only renders 2D VGUI panels for ui_panel.py; skip heavy 3D shaders/shadows/HDR.
 fast_cvars=(+r_shadows 0 +mat_bumpmap 0 +mat_specular 0 +r_dynamic 0 +r_waterdrawreflection 0 +r_waterdrawrefraction 0 +mat_hdr_level 0 +mat_disable_bloom 1 +r_decals 0 +r_3dsky 0 +mat_very_high_texture 0)
fi
write_cfg(){
 # No replay waits here: the binds must work as soon as the map runs.
 {
  sed '/^exec motion/d;/^connect /d;/^wait/d' "$bridge/cfg/rb.cfg"
  sed '/^bind F9 /d;/^developer /d' "$bridge/play.cfg"
  printf 'developer 2\nbind F6 "save quick"\nbind F9 "load quick"\nbind F10 "exec ashen_cmd"\n'
  # developer 2 stays for the input lines in console.log; none of it belongs on the
  # picture ui_panel.py copies. con_drawnotify is dead in this engine.dll.
  [[ ${RB_UI_CLEAN:-1} == 0 ]] || printf 'contimes 0\ncon_notifytime 0\n'
  # The game's own "game over" window would take every key, also F9 and F10.
  # Aliases come before commands (engine.dll 2004d5a3): report it instead (record.py).
  [[ ${RB_GAMEOVER:-1} == 0 ]] || printf 'alias reload_confirm "echo RB_GAMEOVER"\n'
  ashen_profile_cfg
  bash "$bridge/sound.sh"
  # Original default: no mouse averaging. The sandbox config.cfg carries m_filter 1.
  [[ ${RB_MOUSE_FIX:-1} == 0 ]] || printf 'm_filter 0\n'
  cat "$RB_SESSION/boot.cfg"
 } >"mm/cfg/$id.cfg"
}
poll_dt=.05; press_dt=.15
if [[ ${RB_SOURCE_FAST:-1} == 0 ]];then poll_dt=.2; press_dt=.3; fi
set +e
if [[ $RB_SAVE == standby ]];then
 used_standby=0
 trap 'status=$?; if [[ ! -f "$d/slr-go" ]];then touch "$RB_SESSION/stop-input" || true;fi; (exit "$status"); cleanup' EXIT
 # Warm only SteamLinuxRuntime. Start Wine once, after the menu choice.
 cat >"$d/slr-run.sh" <<'SLREOF'
#!/usr/bin/env bash
set -u
p=$1 d=$2 session=$3 launcher_pid=$4 timing=${5:-1}
stamp_slr(){
 [[ $timing != 0 ]] || return 0
 local mono_ms
 mono_ms=$(awk '{printf "%d", $1*1000}' /proc/uptime 2>/dev/null || echo 0)
 printf '%s mono_ms=%s stage=%s %s\n' "$(date -u +%Y-%m-%dT%H:%M:%S.%3NZ)" "$mono_ms" "$1" "${2:-}" >> "$session/source-timing.log" 2>/dev/null || true
}
stamp_slr slr_entered
while :;do
 if [[ -f "$session/stop-input" ]] || ! kill -0 "$launcher_pid" 2>/dev/null;then
  stamp_slr warm_cancelled
  exit 0
 fi
 [[ ! -f "$d/slr-go" ]] || break
 sleep .02
done
mapfile -t mm_args < "$d/slr-args" || exit 3
stamp_slr proton_exec_warm "args=${#mm_args[@]}"
exec "$p" run "$PWD/mm.exe" "${mm_args[@]}"
SLREOF
 chmod +x "$d/slr-run.sh"
 "${app}/SteamLinuxRuntime_4/_v2-entry-point" --verb=run -- bash "$d/slr-run.sh" "$p" "$d" "$RB_SESSION" "$RB_LAUNCHER_PID" "${RB_SOURCE_TIMING:-1}" > "$d/out" 2>&1 &
 game=$!
 # Wait for player click (launch-cmd) or menu exit (stop-input).
 while kill -0 "$game" 2>/dev/null;do
  if [[ -f "$RB_SESSION/stop-input" ]] || ! kill -0 "$RB_LAUNCHER_PID" 2>/dev/null;then
   touch "$RB_SESSION/stop-input"
   wait "$game"
   exit 0
  fi
  if [[ -f "$RB_SESSION/launch-cmd" ]];then
   read -r cmd_kind cmd_name < "$RB_SESSION/launch-cmd" || true
   rm -f "$RB_SESSION/launch-cmd"
   if [[ $cmd_kind == new ]];then
    export RB_SAVE=new
    new_game "$cmd_name"
   elif [[ $cmd_kind == load && $cmd_name =~ ^[a-zA-Z0-9_]+$ ]];then
    export RB_SAVE=$cmd_name
    load=(+cl_mouselook 1 +load "$RB_SAVE")
   else
    touch "$RB_SESSION/stop-input"
    wait "$game"
    exit 3
   fi
   write_cfg || exit 3
   args=(-novid -dev -windowed -w "$width" -h "$((width * 9 / 16))" -condebug -tempcontent -dxlevel 90 "${sound_args[@]}" +mat_dxlevel 90 +mat_vsync 0 +sv_cheats 0 "${fast_cvars[@]}" "${load[@]}" +exec "$id")
   printf '%s\n' "${args[@]}" > "$d/slr-args.tmp" || exit 3
   mv "$d/slr-args.tmp" "$d/slr-args" || exit 3
   python3 "$bridge/record.py" "$d" > "$d/record.log" 2> "$d/record-err" 9>&- &
   watcher=$!
   touch "$d/slr-go" || exit 3
   stamp standby_dispatched "save=$RB_SAVE"
   break
  fi
  sleep .02
 done
 if [[ -z $watcher ]];then
  wait "$game"
  exit $?
 fi
else
 if [[ $RB_SAVE == new ]];then new_game "${RB_DIFFICULTY:-normal}";else load=(+cl_mouselook 1 +load "$RB_SAVE");fi
 write_cfg
 args=(-novid -dev -windowed -w "$width" -h "$((width * 9 / 16))" -condebug -tempcontent -dxlevel 90 "${sound_args[@]}" +mat_dxlevel 90 +mat_vsync 0 +sv_cheats 0 "${fast_cvars[@]}" "${load[@]}" +exec "$id")
 python3 "$bridge/record.py" "$d" > "$d/record.log" 2> "$d/record-err" 9>&- &
 watcher=$!
 stamp proton_exec "save=$RB_SAVE"
 "${start[@]}" run "$PWD/mm.exe" "${args[@]}" > "$d/out" 2>&1 &
 game=$!
fi
recorder_failed=0
while kill -0 "$game" 2>/dev/null;do
 if [[ -f "$RB_SESSION/stop-input" ]] || ! kill -0 "$watcher" 2>/dev/null || ! kill -0 "$RB_LAUNCHER_PID" 2>/dev/null;then
  if [[ ! -f "$RB_SESSION/stop-input" ]] && ! kill -0 "$watcher" 2>/dev/null;then recorder_failed=1;fi
  touch "$RB_SESSION/stop-input"
  for i in {1..20};do kill -0 "$game" 2>/dev/null || break; sleep .4; done
  if kill -0 "$game" 2>/dev/null;then WINEPREFIX="$root/compat/pfx" "$wineserver" -k;fi
  break
 fi
 if [[ -f "$RB_SESSION/press" ]];then
  python3 "$bridge/launcher.py" press F10
  sleep "$press_dt"
  rm -f "$RB_SESSION/press"
 fi
 sleep "$poll_dt"
done
wait "$game"
rc=$?
# The recorder ending first (crash) must count as a failure.
if ! kill -0 "$watcher" 2>/dev/null && [[ ! -f "$RB_SESSION/stop-input" && $rc == 0 ]];then rc=5;fi
touch "$d/stop"
wait "$watcher" || recorder_failed=1
if [[ $recorder_failed == 1 && $rc == 0 ]];then rc=5;fi
echo "$rc" > "$d/exit"
for f in ashen_r2/console.log ashen_r2/screenshots;do if test -e "$f";then mv "$f" "$d/";fi;done
tail -3 "$d/out"; tail -3 "$d/console.log"
exit "$rc"
