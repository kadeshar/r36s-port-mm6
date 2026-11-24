#!/bin/bash
# Namespace management for Weston & seatd
mm6_namespace_open() {
 [[ -n ${MM6_PARENT_MNT_NS:-} && $(readlink /proc/self/ns/mnt) != "$MM6_PARENT_MNT_NS" ]] || { return 2; }
 [[ "$ORIGINAL_RUN" == /tmp/mm6-r36s.* && ! -L "$ORIGINAL_RUN" && -d "$ORIGINAL_RUN" && "$ALIAS" == "/run/mm6-r36s-$BASHPID" ]] || { return 2; }
 mkdir -m700 "$ORIGINAL_RUN/host-run" || { return 2; }
 mount --rbind /run "$ORIGINAL_RUN/host-run" || { return 2; };host_run_mounted=1
 mkdir -m755 "$ORIGINAL_RUN/private-run" || { return 2; }
 local entry name
 shopt -s nullglob dotglob
 for entry in "$ORIGINAL_RUN/host-run/"*;do
  name=${entry##*/}
  [[ "$name" == seatd.sock || "$name" == "${ALIAS##*/}" ]] && continue
  ln -s -- "$ALIAS/host-run/$name" "$ORIGINAL_RUN/private-run/$name" || { shopt -u nullglob dotglob;return 2; }
 done
 shopt -u nullglob dotglob
 mount --bind "$ORIGINAL_RUN/private-run" /run || { return 2; };run_mounted=1
 mkdir -m700 "$ALIAS" || { return 2; };alias_created=1
 mount --rbind "$ORIGINAL_RUN" "$ALIAS" || { return 2; };alias_mounted=1
 mkdir -m1777 "$ALIAS/private-tmp" || { return 2; }
 mount --bind "$ALIAS/private-tmp" /tmp || { return 2; };tmp_mounted=1
 export MM6_RUN="$ALIAS" MM6_WESTON="$ALIAS/weston"
 # /tmp is now private; use the recursive bind alias for the state submount.
 if [[ "${MM6_PREFIX:-}" == "$ORIGINAL_RUN/state/wineprefix" ]]; then
  export MM6_PREFIX="$ALIAS/state/wineprefix" MM6_WINE="$ALIAS/state/wine-8.0-x86" MM6_BOX="$ALIAS/state/box86"
 fi
 R=$ALIAS;W="$MM6_WESTON"
}

is_mountpoint() {
 if command -v mountpoint >/dev/null 2>&1; then
  mountpoint -q "$1"
 else
  local d1 d2
  d1=$(stat -c %d "$1" 2>/dev/null)
  d2=$(stat -c %d "$1/.." 2>/dev/null)
  [[ -n "$d1" && -n "$d2" && "$d1" -ne "$d2" ]]
 fi
}

mm6_namespace_close() {
 cd / || { return 2; }
 if [[ "$tmp_mounted" == 1 ]];then umount /tmp 2>/dev/null;fi
 if [[ "$alias_mounted" == 1 ]];then umount -R "$ALIAS" 2>/dev/null;fi
 if [[ "$alias_created" == 1 && "$ALIAS" == "/run/mm6-r36s-$BASHPID" ]] && ! is_mountpoint "$ALIAS";then rmdir "$ALIAS" 2>/dev/null || true;fi
 if [[ "$run_mounted" == 1 ]];then umount /run 2>/dev/null;fi
 if [[ "$host_run_mounted" == 1 ]];then umount -R "$ORIGINAL_RUN/host-run" 2>/dev/null;fi
}
