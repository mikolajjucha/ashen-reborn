#!/usr/bin/env bash
# Wszystkie eksporty CPU mapy (bez UE): bash Tools/map_all.sh <mapa>... | all [--only kroki] [--force]
exec python3 "$(cd -P "$(dirname "$0")" && pwd)/map_all.py" "$@"
