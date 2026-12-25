#!/bin/bash
# Run a single foreground transfer inside an existing, idle macOS Screen session.
set -euo pipefail
caller=$PWD
cd "$(dirname "$0")/.."
port=${OMEGA_PORT:-}
if [[ -z "$port" ]]; then
    shopt -s nullglob
    ports=(/dev/cu.usbserial* /dev/cu.wchusbserial* /dev/cu.usbmodem*)
    if [[ ${#ports[@]} != 1 ]]; then
        echo "Select one device explicitly with OMEGA_PORT=/dev/cu.usbserial-XXXX" >&2
        exit 1
    fi
    port=${ports[0]}
fi
[[ "$port" =~ ^/dev/cu\.(usbserial|wchusbserial|usbmodem)[A-Za-z0-9._-]*$ && -c "$port" ]] || {
    echo "Unsupported serial port" >&2; exit 1
}
case "${1:-} ${2:-}" in
    "ram_boot watch"|"ram_boot halt-watch"|"ram_boot prompt"|"upload send"|"upload paired"|"upload kernel"|"upload test"|"upload delta") ;;
    *) echo "Usage: $0 ram_boot {halt-watch|watch|prompt} or upload {test|send|kernel|paired|delta} {115200|500000} [old.sqfs]" >&2; exit 2;;
esac
if [[ $1 == upload && $2 == delta ]]; then
    [[ $# == 4 ]] || { echo "Missing previous SquashFS path" >&2; exit 2; }
    base=$4
    if [[ $base != /* ]]; then base="$caller/$base"; fi
    [[ -f "$base" && ! -L "$base" ]] || {
        echo "Delta mode requires a regular previous SquashFS file." >&2; exit 2
    }
    set -- "$1" "$2" "$3" "$base"
fi
mkdir -p build
session=${OMEGA_SCREEN:-}
owners=$(lsof -nP "$port" 2>/dev/null | awk 'NR>1 {print $1, $2}' | sort -u)
if ! [[ "$owners" =~ ^screen[[:space:]][0-9]+$ ]]; then
    echo "Expected exactly one Screen process and no other clients on $port." >&2
    exit 1
fi
pid=${owners#* }
if [ -z "$session" ]; then
    session=$( (screen -ls || :) | awk -v pid="$pid" 'index($1,pid ".")==1 { print $1 }')
fi
if ! [[ "$session" =~ ^[a-zA-Z0-9_.-]+$ ]] || [ "${session%%.*}" != "$pid" ]; then
    echo "No matching Screen session found for $port." >&2
    exit 1
fi
script=$1
shift
test -f "$PWD/scripts/$script.py"
if [[ "$script" == ram_boot || "$script" == upload ]]; then
    python3 scripts/check-artifacts.py
fi
if [ "${OMEGA_CHECK_ONLY:-0}" = 1 ]; then
    echo "Serial window 0 in $session on $port. Check only, no commands sent."
    exit 0
fi
exec screen -S "$session" -p 0 -X exec '!!.' /usr/bin/python3 "$PWD/scripts/$script.py" "$@"
