#!/usr/bin/env bash
set -euo pipefail
: "${RB_HOST:?Brak kopii Source}" "${DISPLAY:?Brak sesji graficznej}"
[[ -f "$RB_HOST/.ashen-l00-sandbox" ]] && ! pgrep -ix mm.exe || exit 3
python3 Bridge/saves.py "${RB_SAVE:-r96guards}"
export RB_VERIFY=1 RB_PROBE_ID="verify_$(date +%s)_$$" RB_DESKTOP="$DISPLAY"
mkdir -p Runs
echo "Runs/$RB_PROBE_ID"
python3 Tests/live_preview.py "Runs/$RB_PROBE_ID.log" -- gamescope --backend headless -w 1600 -h 900 -W 1600 -H 900 -r 60 -- env -u WAYLAND_DISPLAY SDL_VIDEODRIVER=x11 python3 -u Tests/play.py || { tail -18 "Runs/$RB_PROBE_ID.log"; exit 1; }
grep '^CHECK ' "Runs/$RB_PROBE_ID.log"
grep -qx 'CHECK OK' "Runs/$RB_PROBE_ID.log"
grep '^USER_EXIT received=[1-9]' "Runs/$RB_PROBE_ID/report"
