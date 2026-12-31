#!/usr/bin/env bash
set -euo pipefail
cd -P "$(dirname "$0")/.."
primary=$(dirname "$(git rev-parse --path-format=absolute --git-common-dir)")
[[ "$PWD" != "$primary" && -f "$primary/Unreal/Ashen02.uproject" ]] || { echo "Uruchom w nowym worktree.";exit 2; }
# Every generated /Game folder, not only Lab: the game loads all of them.
items=(.local.sh Private Unreal/Binaries)
for dir in "$primary"/Unreal/Content/*/;do
 name=$(basename "$dir");[[ $name == Python ]] || items+=("Unreal/Content/$name")
done
for item in "${items[@]}";do
 [[ ! -e "$item" && ! -L "$item" && -e "$primary/$item" ]] || { echo "Sprawdź $item";exit 2; }
done
mkdir -p Unreal/Content
for item in "${items[@]}";do
 cp --reflink=auto -a "$primary/$item" "$item"
done
./ashen check
