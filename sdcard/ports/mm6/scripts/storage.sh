#!/bin/bash
# Sourced by the launcher. Wine requires Linux symlinks; ROM cards may be exFAT.
# Keep bulky generated state in an ext4 image, never on the small OS/home volume.
mm6_prepare_storage() {
  local storage="$MM6_PORT/storage" image="$MM6_PORT/storage/state.ext4"
  [[ ! -L "$storage" && ! -L "$image" ]] || { mm6_log 'storage_symlink_refused'; return 1; }
  mkdir -p "$storage" || return 1
  python3 - "$image" >> "$MM6_LOG_DIR/launcher.log" 2>&1 <<'PY'
import os
from pathlib import Path
import shutil
import subprocess
import sys

image = Path(sys.argv[1])
size = 1536 * 1024 * 1024
if image.exists():
    if not image.is_file() or image.stat().st_size != size:
        raise SystemExit('storage_image_invalid_size: preserve image for investigation')
    with image.open('rb') as stream:
        stream.seek(1080)
        if stream.read(2) != b'\x53\xef':
            raise SystemExit('storage_image_invalid_superblock: preserve image for investigation')
else:
    if shutil.disk_usage(image.parent).free < size + 128 * 1024 * 1024:
        raise SystemExit('storage_image_no_space: need 1664 MiB on ROM card')
    mkfs = None
    for candidate in ('/sbin/mke2fs', '/sbin/mkfs.ext4', '/usr/sbin/mke2fs', '/usr/sbin/mkfs.ext4', '/usr/bin/mke2fs', '/bin/mke2fs'):
        if Path(candidate).is_file():
            mkfs = candidate
            break
    if not mkfs:
        mkfs = shutil.which('mke2fs') or shutil.which('mkfs.ext4')
    if not mkfs:
        raise SystemExit('storage_image_missing_mke2fs')
    temporary = image.with_name('state.ext4.new')
    if temporary.exists() or temporary.is_symlink():
        raise SystemExit('storage_image_partial_exists: preserve for investigation')
    with temporary.open('xb') as stream:
        stream.truncate(size)
    # Legacy-kernel e2fsprogs feature policy (proven on this R36S); do not install any packages.
    for features in ('^64bit,^metadata_csum,^metadata_csum_seed,^orphan_file',
                     '^64bit,^metadata_csum,^metadata_csum_seed', '^64bit,^metadata_csum'):
        result = subprocess.run([mkfs, '-t', 'ext4', '-F', '-m0', '-O', features,
                                 str(temporary)], stderr=subprocess.PIPE, text=True)
        if result.stderr:
            print(result.stderr, file=sys.stderr, flush=True)
        if result.returncode == 0:
            break
        if 'invalid filesystem option' not in result.stderr.lower():
            raise SystemExit('storage_image_format_failed rc=%d' % result.returncode)
    else:
        raise SystemExit('storage_image_format_features_unsupported')
    with temporary.open('rb') as stream:
        stream.seek(1080)
        if stream.read(2) != b'\x53\xef':
            raise SystemExit('storage_image_format_verification_failed')
    os.replace(temporary, image)
print('storage_image_ready bytes=%d path=%s' % (size, image), flush=True)
PY
  [[ $? == 0 ]] || { mm6_log 'storage_image_failed'; return 1; }
  mkdir -p "$MM6_RUN/state" || return 1
  "${SUDO[@]}" mount -t ext4 -o loop,nosuid,nodev "$image" "$MM6_RUN/state" || {
    mm6_log 'storage_mount_failed'; return 1;
  }
  mm6_storage_mounted=1
  "${SUDO[@]}" chown "$(id -u):$(id -g)" "$MM6_RUN/state" || return 1
  export MM6_WINE="$MM6_RUN/state/wine-8.0-x86"
  export MM6_BOX="$MM6_RUN/state/box86"
  export MM6_PREFIX="$MM6_RUN/state/wineprefix"
  if [[ ! -d "$MM6_WINE" ]]; then
    mm6_log 'storage_runtime_extract_start'
    tar -xf "$MM6_PORT/runtime/wine-8.0-x86.tar.xz" -C "$MM6_RUN/state" || return 1
  fi
  if [[ ! -x "$MM6_BOX" ]]; then
    cp -- "$MM6_PORT/runtime/box86" "$MM6_BOX" && chmod 755 "$MM6_BOX" || return 1
  fi
  local available
  available=$(df -Pk "$MM6_RUN/state" | awk 'END {print $4}')
  mm6_log "storage_ready image=$image prefix=$MM6_PREFIX available_kib=$available"
  [[ "$available" =~ ^[0-9]+$ ]] || return 1
  if [[ ! -f "$MM6_PREFIX/.initialized" && "$available" -lt 524288 ]]; then
    mm6_log "storage_prefix_no_space available_kib=$available required_kib=524288"
    return 1
  fi
}
