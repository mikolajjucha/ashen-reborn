#!/usr/bin/env bash
set -euo pipefail
cd -P "$(dirname "$0")/.."
primary=$(dirname "$(git rev-parse --path-format=absolute --git-common-dir)")
[[ "$PWD" != "$primary" && -f "$primary/Unreal/Ashen02.uproject" ]] || { echo "Uruchom w nowym worktree.";exit 2; }
for item in .local.sh Private Unreal/Content/Lab Unreal/Binaries;do
 [[ ! -e "$item" && ! -L "$item" && -e "$primary/$item" ]] || { echo "Sprawdź $item";exit 2; }
done
for item in .local.sh Private Unreal/Content/Lab Unreal/Binaries;do
 cp --reflink=auto -a "$primary/$item" "$item"
done
./ashen check
