#!/bin/bash
# Explicit developer-only local download. Never used by the game launcher.
# Pin from https://ziglang.org/download/index.json, Zig 0.15.2 x86_64-linux.
set -eu
ROOT=$(realpath "$(dirname "$0")/../..")
WORK="$ROOT/.temp/box86-prot-candidate"
[[ -d "$WORK" && ! -L "$WORK" ]] || exit 2
archive="$WORK/zig-x86_64-linux-0.15.2.tar.xz"
if [[ ! -f "$archive" ]]; then
  curl --fail --location --max-time 180 --output "$archive" https://ziglang.org/download/0.15.2/zig-x86_64-linux-0.15.2.tar.xz
fi
printf '%s  %s\n' 02aa270f183da276e5b5920b1dac44a63f1a49e55050ebde3aecc9eb82f93239 "$archive" | sha256sum -c -
if [[ ! -e "$WORK/zig-extracted.ok" ]]; then
  [[ ! -e "$WORK/zig-x86_64-linux-0.15.2" ]] || { echo 'Partial existing compiler; refusing overwrite' >&2; exit 2; }
  tar -xJf "$archive" --no-same-owner -C "$WORK"
  printf '%s\n' 02aa270f183da276e5b5920b1dac44a63f1a49e55050ebde3aecc9eb82f93239 > "$WORK/zig-extracted.ok"
fi
