#!/usr/bin/env bash
# Source console lines for sound, appended after play.cfg (all sound comes from
# the hidden game; UE runs with -NoSound). config.cfg is restored after a session.
# RB_SOUND=0 adds nothing. RB_VOLUME=0.35 is the old value.
# The client mixes independently of server ticks. AN01 gaps alone do not
# prove a DirectSound underrun. Keep the original 0.1 s unless overridden.
# RB_UE_SOUND=1 (checked by ./ashen): UE plays the sound. "volume" scales only the
# finished mix (201bd350, four output functions), so every event still reaches SD01.
if [[ ${RB_UE_SOUND:-0} == 1 ]];then printf 'volume 0\n';exit 0;fi
[[ ${RB_SOUND:-1} != 0 ]] || exit 0
volume=${RB_VOLUME:-1} mixahead=${RB_MIXAHEAD:-0.1}
[[ $volume =~ ^(0|1|0?\.[0-9]+)$ ]] || volume=1
[[ $mixahead =~ ^0?\.[0-9]+$ ]] || mixahead=0.1
# WaveOut can submit 16 x 256 stereo frames after a stall (93 ms at 44.1 kHz).
# Always paint at least that much before refilling its queue.
if [[ ${RB_WAVEOUT:-0} == 1 && $mixahead =~ ^0?\.0 ]];then mixahead=0.1;fi
printf 'volume %s\nsnd_mixahead %s\n' "$volume" "$mixahead"
if [[ ${RB_SOURCE_TIMING:-1} != 0 && ${RB_SAVE_TIMING:-1} != 0 && ${RB_VERIFY:-0} != 1 ]];then
 printf 'soundinfo\nsnd_mixahead\nsnd_noextraupdate\nasync_mode\n'
 # Optional only. Extra console I/O can itself lengthen a heavy spawn.
 if [[ ${RB_SOUND_STALL_LOG:-0} == 1 ]];then printf 'snd_async_spew_blocking 1\n';fi
fi
