#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
source .local.sh
export RB_HOST
host=$(realpath "$RB_HOST")
[[ -f "$host/.ashen-l00-sandbox" && $(realpath "$host/compat/pfx") == "$host/compat/pfx" && $(realpath "$host/game") == "$host/game" ]]
[[ -f "$host/game/mm/SAVE/r96chapter.sav" && -f "$host/game/d3d9.dll" && -f "$host/game/bin/addons/bridge.dll" ]]
if pgrep -ix mm.exe >/dev/null;then echo 'Zamknij grę w kopii RB_HOST przed diagnostyką.' >&2;exit 3;fi

bash Bridge/build.sh
python3 Tests/saves.py
python3 Tests/relay.py

id="chapter_probe_$(date +%s)"
run="$PWD/Runs/$id"
host_run="$host/runs/$id"
mkdir -m 700 "$run"
save_hash=$(sha256sum "$host/game/mm/SAVE/r96chapter.sav" | cut -d' ' -f1)
config_hash=$(sha256sum "$host/game/mm/cfg/config.cfg" | cut -d' ' -f1)
d3d_hash=$(sha256sum "$host/game/d3d9.dll" | cut -d' ' -f1)
plugin_hash=$(sha256sum "$host/game/bin/addons/bridge.dll" | cut -d' ' -f1)
export RB_PLAY=1 RB_CHAPTER_PROBE=1 RB_VERIFY=1 RB_SAVE=r96chapter RB_SESSION="$run"
export RB_DESKTOP="$DISPLAY" PYTHONPATH="$PWD/Unreal/Content/Python:$PWD/Tools"
host_pid=
cleanup(){
 touch "$run/stop-input" 2>/dev/null || true
 if [[ -n ${host_pid:-} ]];then wait "$host_pid" 2>/dev/null || true;fi
 for name in frames.bin map.csv sync.csv record.log record-err out exit map map-bsp bridge-swap.sha256;do
  if [[ -f "$host_run/$name" ]];then cp "$host_run/$name" "$run/$name";fi
 done
}
trap cleanup EXIT HUP INT TERM
gamescope --backend headless -w 1280 -h 720 -W 1280 -H 720 -r 60 -- env -u WAYLAND_DISPLAY SDL_VIDEODRIVER=x11 bash "$PWD/Bridge/host.sh" "$id" 1280 >"$run/source.log" 2>&1 &
host_pid=$!
set +e
python3 Tests/chapter_probe.py "$run" --seconds 65
probe_rc=$?
wait "$host_pid"
host_rc=$?
set -e
host_pid=

for name in frames.bin map.csv sync.csv record.log record-err out exit map map-bsp bridge-swap.sha256;do
 if [[ -f "$host_run/$name" ]];then cp "$host_run/$name" "$run/$name";fi
done
[[ $(sha256sum "$host/game/mm/SAVE/r96chapter.sav" | cut -d' ' -f1) == "$save_hash" ]]
[[ $(sha256sum "$host/game/mm/cfg/config.cfg" | cut -d' ' -f1) == "$config_hash" ]]
[[ $(sha256sum "$host/game/d3d9.dll" | cut -d' ' -f1) == "$d3d_hash" ]]
[[ $(sha256sum "$host/game/bin/addons/bridge.dll" | cut -d' ' -f1) == "$plugin_hash" ]]
[[ -s "$run/frames.bin" && -s "$run/map.csv" ]]
echo "OK • kopia RB_HOST przywrócona; zapis, config.cfg, d3d9.dll i bridge.dll mają pierwotne SHA-256"
echo "Source zakończył proces kodem $host_rc"
echo "Dane diagnostyczne: $run/frames.bin i $run/map.csv (tylko lokalnie)"
if [[ $probe_rc != 0 ]];then echo "Bloker pomiaru: analiza W/start zwróciła kod $probe_rc" >&2;exit 4;fi
