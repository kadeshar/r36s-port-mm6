#!/bin/bash
# Local standalone tests only; never execute Box86 or Wine.
set -eu
ROOT=$(realpath "$(dirname "$0")/../..")
cd "$ROOT"
WORK="$ROOT/.temp/box86-prot-candidate"
[[ -d "$WORK" && ! -L "$WORK" ]] || exit 2
python3 -B tools/box86_prot_candidate/verify_source.py
for c in gcc clang clang-18 clang-19 arm-linux-gnueabihf-gcc arm-linux-gnueabihf-gcc-12 arm-linux-gnueabihf-gcc-13; do
  command -v "$c" || true
done
[[ ! -d /usr/arm-linux-gnueabihf ]] || echo ARMHF_SYSROOT_PRESENT
gcc -std=gnu11 -O2 -Wall -Wextra -Werror -pthread tools/box86_prot_candidate/test_owner_lock.c -o "$WORK/test-owner-lock"
rc=0
timeout 15 "$WORK/test-owner-lock" || rc=$?
printf 'harness_rc=%s\n' "$rc"
[[ "$rc" == 0 ]] || exit "$rc"
python3 tools/box86_prot_candidate/prepare_tree_fixture.py
gcc -std=gnu11 -O2 -Wall -Wextra -Wno-unused-function -pthread tools/box86_prot_candidate/test_tree_drain.c -o "$WORK/test-tree-drain"
timeout 30 "$WORK/test-tree-drain"
