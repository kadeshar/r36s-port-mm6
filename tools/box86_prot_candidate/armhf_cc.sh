#!/bin/bash
# Prepared workspace-local Zig compiler; no downloads or target execution here.
set -eu
ROOT=$(realpath "$(dirname "$0")/../..")
export ZIG_GLOBAL_CACHE_DIR="$ROOT/.temp/box86-prot-candidate/zig-cache"
# Deterministic experimental build timestamp, not a claim of production rebuild.
export SOURCE_DATE_EPOCH=0
args=()
for arg in "$@"; do
  case "$arg" in
    -mcpu=cortex-a35) args+=(-mcpu=cortex_a35) ;;
    -march=armv8-a+crc+simd+crypto) ;; # Zig CPU name supplies the ARMv8-A model.
    *) args+=("$arg") ;;
  esac
done
exec "$ROOT/.temp/box86-prot-candidate/zig-x86_64-linux-0.15.2/zig" cc -target arm-linux-gnueabihf.2.34 -Wno-error=date-time "${args[@]}"
