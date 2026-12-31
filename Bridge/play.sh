#!/usr/bin/env bash
set -euo pipefail
: "${RB_HOST:?Brak kopii Source}" "${DISPLAY:?Brak sesji graficznej}"
[[ -f "$RB_HOST/.ashen-l00-sandbox" && $(realpath "$RB_HOST/game") == "$RB_HOST/game" ]]
manual_l00=0
if [[ ${RB_MANUAL_L00:-0} == 1 ]];then
 manual_l00=1
 for v in $(compgen -e RB_TEST_);do unset "$v";done
 for v in $(compgen -e RB_PROBE_);do unset "$v";done
 for v in $(compgen -e RB_LITE);do unset "$v";done
 for v in $(compgen -e RB_CHAPTER_PROBE);do unset "$v";done
 unset RB_LITE RB_CHAPTER_PROBE RB_PROBE_ID RB_BOT
 export RB_MANUAL_L00=1 RB_VERIFY=0 RB_CAMPAIGN=1
fi
export RB_SAVE=${1:-r96guards}
if [[ $manual_l00 == 1 ]];then RB_SAVE=new;fi
if [[ ${RB_CAMPAIGN:-0} == 1 ]];then python3 Bridge/saves.py --campaign "$RB_SAVE";else python3 Bridge/saves.py "$RB_SAVE";fi
! pgrep -ix mm.exe || { echo 'Gra jest już otwarta.'; exit 3; }
id=play_$(date +%Y%m%d_%H%M%S)_$$
if [[ ${RB_VERIFY:-0} == 1 ]];then
 [[ ${RB_PROBE_ID:-} =~ ^verify_[0-9_]+$ ]] || exit 2
 id=$RB_PROBE_ID
fi
export RB_PLAY=1 RB_RUN=$id RB_DESKTOP=$DISPLAY RB_SESSION="$PWD/Runs/$id"
print_manual_start(){
 [[ $manual_l00 == 1 ]] || return 0
 cat <<EOF
Ręczna gra L00 — zwykły start od początku, bez bota i wymuszonych limitów.
Identyfikator sesji: $id
Lokalizacja: Runs/$id/
F7 — znacznik i zrzut UE (marks.jsonl, mark-001.png itd.)
P — pauza · F9 — restart całego L00 · Esc — wyjście
Pierwsze wczytywanie może potrwać.
EOF
}
print_manual_end(){
 [[ $manual_l00 == 1 ]] || return 0
 cat <<EOF
Koniec ręcznej gry L00.
Identyfikator sesji: $id
Lokalizacja: Runs/$id/
EOF
}
print_manual_start
./ashen play-render &
ue=$!
trap 'touch "$RB_SESSION/stop-input" 2>/dev/null || true; print_manual_end' EXIT
for i in {1..160};do
 if grep -qs 'READY live' "$RB_SESSION/report";then break;fi
 kill -0 "$ue" || { wait "$ue"; exit 4; }
 sleep 1
done
grep -q 'READY live' "$RB_SESSION/report" || { kill "$ue"; exit 4; }
gamescope --backend headless -w 1280 -h 720 -W 1280 -H 720 -r 60 -- env -u WAYLAND_DISPLAY SDL_VIDEODRIVER=x11 bash "$PWD/Bridge/host.sh" "$id" 1280 >"$RB_SESSION/source.log" 2>&1 &
host=$!
while kill -0 "$ue" 2>/dev/null && kill -0 "$host" 2>/dev/null;do sleep .4; done
touch "$RB_SESSION/stop-input" "$RB_SESSION/source-ended"
wait "$host" || { echo "Błąd Source. Zobacz $RB_SESSION/source.log"; exit 5; }
wait "$ue"
