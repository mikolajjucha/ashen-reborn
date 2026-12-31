#!/usr/bin/env bash
# Source console lines for sound, appended after play.cfg (all sound comes from
# the hidden game; UE runs with -NoSound). config.cfg is restored after a session.
# RB_SOUND=0 adds nothing. RB_VOLUME=0.35 and RB_MIXAHEAD=0.1 are the old values.
[[ ${RB_SOUND:-1} != 0 ]] || exit 0
volume=${RB_VOLUME:-1} mixahead=${RB_MIXAHEAD:-0.05}
[[ $volume =~ ^(0|1|0?\.[0-9]+)$ ]] || volume=1
[[ $mixahead =~ ^0?\.[0-9]+$ ]] || mixahead=0.05
printf 'volume %s\nsnd_mixahead %s\n' "$volume" "$mixahead"
