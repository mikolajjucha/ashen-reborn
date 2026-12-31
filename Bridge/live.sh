#!/usr/bin/env bash
set -euo pipefail
: "${RB_HOST:?Brak kopii testowej Source}"
width=${1:-800}
[[ $width == 800 || $width == 1280 ]]
[[ -f "$RB_HOST/.ashen-l00-sandbox" && $(realpath "$RB_HOST/compat/pfx") == "$RB_HOST/compat/pfx" ]]
[[ $(realpath "$RB_HOST/game") == "$RB_HOST/game" ]]
! pgrep -ix mm.exe || exit 3
id=live_$width"_"$(date +%s)
RB_PAIR=1 RB_RUN="$id" ./ashen test &
renderer=$!
for i in {1..160};do
 if grep -qs 'READY live' "Runs/$id/report";then break;fi
 kill -0 "$renderer" || exit 4
 sleep 1
done
grep 'READY live' "Runs/$id/report"
sleep 3
gamescope --backend headless -w 1920 -h 1080 -W 1920 -H 1080 -r 60 -- env -u WAYLAND_DISPLAY SDL_VIDEODRIVER=x11 bash "$PWD/Bridge/host.sh" "$id" "$width" > "Runs/$id/source.log" 2>&1
wait "$renderer"
