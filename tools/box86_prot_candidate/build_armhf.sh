#!/bin/bash
# Compile experimental ARMHF candidate ONLY. Never run it, CTest, Wine, or game.
set -eu
ROOT=$(realpath "$(dirname "$0")/../..")
cd "$ROOT"
WORK="$ROOT/.temp/box86-prot-candidate"
[[ -d "$WORK/source" && ! -L "$WORK" && ! -L "$WORK/source" ]] || exit 2
# Assert no Git invocation survived preparation. NOGIT alone is insufficient upstream.
if grep -q 'git rev-parse' "$WORK/source/CMakeLists.txt"; then
  echo 'Unprepared upstream build would invoke Git; refusing' >&2; exit 2
fi
python3 -B tools/box86_prot_candidate/verify_source.py
chmod +x tools/box86_prot_candidate/armhf_cc.sh
sha256sum "$WORK/zig-x86_64-linux-0.15.2/zig" > "$WORK/compiler.sha256"
cmake -S "$WORK/source" -B "$WORK/build" -G Ninja \
  -DCMAKE_SYSTEM_NAME=Linux -DCMAKE_SYSTEM_PROCESSOR=arm \
  -DCMAKE_C_COMPILER="$ROOT/tools/box86_prot_candidate/armhf_cc.sh" \
  -DCMAKE_ASM_COMPILER="$ROOT/tools/box86_prot_candidate/armhf_cc.sh" \
  -DCMAKE_BUILD_TYPE=RelWithDebInfo -DGOA_CLONE=ON -DHAVE_TRACE=OFF \
  -DBAD_SIGNAL=OFF -DNOGIT=OFF -DCMAKE_C_FLAGS=-DMM6_PROT_OWNER_LOCK \
  -DNO_LIB_INSTALL=ON -DNO_CONF_INSTALL=ON
build_log="$WORK/build-$(date -u +%Y%m%dT%H%M%SZ).log"
rc=0
cmake --build "$WORK/build" --target box86 --parallel 2 > "$build_log" 2>&1 || rc=$?
printf 'Build log: %s (rc=%s)\n' "$build_log" "$rc"
[[ "$rc" == 0 ]] || exit "$rc"
file "$WORK/build/box86"
sha256sum "$WORK/build/box86" > "$WORK/candidate.sha256"
stat -c 'bytes=%s' "$WORK/build/box86"
# Inspect, never execute the ARM binary. Reject hidden atomic-library lock calls.
arm-linux-gnueabihf-readelf -h "$WORK/build/box86"
arm-linux-gnueabihf-nm -u "$WORK/build/box86" > "$WORK/undefined-symbols.txt"
if grep -E '__atomic_.*(4|8)|__sync_.*(4|8)' "$WORK/undefined-symbols.txt"; then
  echo 'Unexpected external atomic helper; not lock-free' >&2; exit 1
fi
arm-linux-gnueabihf-objdump -d "$WORK/build/box86" > "$WORK/disassembly.txt"
echo 'ARMHF candidate built, not executed, not approved for deployment'
