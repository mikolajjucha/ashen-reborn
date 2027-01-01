#!/usr/bin/env bash
# Dane mapy -> zasoby UE (wznawialne). bash Tools/map_import.sh <mapa>... [--wspolne] [--only kroki] [--force]
exec python3 "$(cd "$(dirname "$0")" && pwd)/map_import.py" "$@"
