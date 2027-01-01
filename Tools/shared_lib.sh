#!/usr/bin/env bash
# CPU export of the shared library: bash Tools/shared_lib.sh [step ...]
# Steps: scan materials look models smooth report sheet (default: all, one process each).
set -euo pipefail
cd -P "$(dirname "$0")/.."
source .local.sh
export RB_HOST RB_PBR
export PYTHONPATH="$PWD/Tools${PYTHONPATH:+:$PYTHONPATH}"
steps=("$@")
[[ ${#steps[@]} -gt 0 ]] || steps=(scan materials look models smooth report sheet)
for step in "${steps[@]}"; do
  [[ $step == --force ]] && continue
  nice -n 19 systemd-run --user --scope -q -p MemoryMax=3G -p MemorySwapMax=512M \
    python3 Tools/shared_lib.py "$step" $([[ " $* " == *" --force "* ]] && echo --force)
done
