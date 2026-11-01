#!/bin/bash
# PORTMASTER: mm6.zip, Might and Magic VI.sh
umask 077
ulimit -c 0

PORT_VERSION="1.0-test.1"
RUNTIME_VERSION="8.0"

BASE=$(cd -- "$(dirname -- "$0")" && pwd -P) || exit 1
export MM6_PORT="$BASE/mm6"
export MM6_LOG_DIR="$MM6_PORT/logs"
mkdir -p "$MM6_LOG_DIR" || exit 1

last_event_ms=
now_ms() {
  local t
  t=$(date +%s%3N 2>/dev/null)
  [[ "$t" =~ ^[0-9]+$ ]] || t=$(( $(date +%s) * 1000 ))
  printf '%s' "$t"
}
mm6_event() {
  local t e=''
  t=$(now_ms)
  if [[ -n "${last_event_ms:-}" ]]; then e=',"elapsed_ms":'$(( t - last_event_ms )); fi
  last_event_ms=$t
  printf 'MM6_EVENT {%s%s}\n' "$1" "$e"
}

mm6_log() {
  printf '[%s] %s\n' "$(date -u +'%Y-%m-%dT%H:%M:%SZ')" "$*" >> "$MM6_LOG_DIR/launcher.log"
}
mm6_log "launcher_start pid=$$ uid=$(id -u) port=$MM6_PORT port_version=$PORT_VERSION"
mm6_event "\"event\":\"phase\",\"phase\":\"preflight\",\"port_version\":\"$PORT_VERSION\",\"runtime_version\":\"$RUNTIME_VERSION\""
[[ $(id -u) != 0 ]] || { mm6_log 'refuse_root_launcher'; exit 1; }

XDG_DATA_HOME=${XDG_DATA_HOME:-$HOME/.local/share}
if [ -d "/opt/system/Tools/PortMaster/" ]; then
  controlfolder="/opt/system/Tools/PortMaster"
elif [ -d "/opt/tools/PortMaster/" ]; then
  controlfolder="/opt/tools/PortMaster"
elif [ -d "$XDG_DATA_HOME/PortMaster/" ]; then
  controlfolder="$XDG_DATA_HOME/PortMaster"
elif [ -d "/roms2/ports/PortMaster/" ]; then
  controlfolder="/roms2/ports/PortMaster"
else
  controlfolder="/roms/ports/PortMaster"
fi

[[ -f "$controlfolder/control.txt" ]] || { mm6_log "missing_portmaster_control path=$controlfolder/control.txt"; exit 1; }
source "$controlfolder/control.txt" || { mm6_log 'portmaster_control_failed'; exit 1; }
export PORT_32BIT=Y
[ -f "${controlfolder}/device_info.txt" ] && source "${controlfolder}/device_info.txt"
[ -f "${controlfolder}/mod_${CFW_NAME}.txt" ] && source "${controlfolder}/mod_${CFW_NAME}.txt"
get_controls || { mm6_log 'get_controls_failed'; exit 1; }
mm6_log "portmaster_ready cfw=${CFW_NAME:-unknown}"
if ! command -v python3 >/dev/null 2>&1; then
  mm6_log 'python3_missing_for_runtime_verification'
  exit 1
fi
if ! python3 -B "$MM6_PORT/scripts/verify_manifest.py" --root "$MM6_PORT" --manifest "$MM6_PORT/runtime-manifest.json" >> "$MM6_LOG_DIR/launcher.log" 2>&1; then
  mm6_log 'runtime_manifest_failed'
  exit 1
fi
mm6_log 'runtime_manifest_ready'

SUDO=()
read -r -a SUDO <<< "${ESUDO:-sudo -n}"
[[ ${SUDO[0]:-} == sudo ]] && SUDO+=(-n)

export MM6_GPTOKEYB="${GPTOKEYB:-}" MM6_CONTROLLER_CONFIG="${sdl_controllerconfig:-}"
export MM6_HOME="$HOME" MM6_USER="$(id -un)" MM6_STATE="$HOME/.local/share/mm6-r36s"

mkdir -p "$MM6_STATE" || exit 1
exec 9>"$MM6_STATE/session.lock" || { mm6_log 'state_lock_open_failed'; exit 1; }
flock -n 9 || { mm6_log 'session_already_running'; exit 1; }
mm6_log "state_ready state=$MM6_STATE"
if command -v sysctl >/dev/null 2>&1; then sysctl -w vm.swappiness=10 >/dev/null 2>&1 || true; fi
sync
if [[ -w /proc/sys/vm/drop_caches ]]; then echo 3 > /proc/sys/vm/drop_caches 2>/dev/null || true; fi
mm6_log 'memory_guard_applied'

# Setup runtime paths (reuse existing pd2-r36s runtime or extract)
if [[ -d "$HOME/.local/share/pd2-r36s/runtime-d77d023bd904/wine-8.0-x86" ]]; then
  export MM6_WINE="$HOME/.local/share/pd2-r36s/runtime-d77d023bd904/wine-8.0-x86"
  export MM6_BOX="$HOME/.local/share/pd2-r36s/box86-5870bf87c450/box86"
  export MM6_PREFIX="$MM6_STATE/wineprefix"
  if [[ ! -d "$MM6_PREFIX" && -d "$HOME/.local/share/pd2-r36s/wineprefix" ]]; then
    cp -r "$HOME/.local/share/pd2-r36s/wineprefix" "$MM6_PREFIX"
    ln -sfn ../drive_c "$MM6_PREFIX/dosdevices/c:" 2>/dev/null || true
    ln -sfn / "$MM6_PREFIX/dosdevices/z:" 2>/dev/null || true
    rm -f "$MM6_PREFIX/dosdevices/s:" 2>/dev/null || true
  fi
fi

# Fallback: if not found, use mm6-r36s own runtime directory
if [[ -z "${MM6_WINE:-}" || ! -d "${MM6_WINE:-}" ]]; then
  export MM6_WINE="$MM6_STATE/wine-8.0-x86"
  export MM6_BOX="$MM6_STATE/box86"
  export MM6_PREFIX="$MM6_STATE/wineprefix"
  if [[ ! -d "$MM6_WINE" && -f "$MM6_PORT/runtime/wine-8.0-x86.tar.xz" ]]; then
    tar -xf "$MM6_PORT/runtime/wine-8.0-x86.tar.xz" -C "$MM6_STATE"
  fi
  if [[ ! -x "$MM6_BOX" && -f "$MM6_PORT/runtime/box86" ]]; then
    cp -f "$MM6_PORT/runtime/box86" "$MM6_BOX"
    chmod 755 "$MM6_BOX"
  fi
fi

if [[ -z "${MM6_BOX:-}" || ! -x "${MM6_BOX:-}" ]]; then
  export MM6_BOX="$MM6_STATE/box86"
  if [[ ! -x "$MM6_BOX" && -f "$MM6_PORT/runtime/box86" ]]; then
    cp -f "$MM6_PORT/runtime/box86" "$MM6_BOX"
    chmod 755 "$MM6_BOX"
  fi
fi
[[ -d "${MM6_WINE:-}" && -x "${MM6_BOX:-}" ]] || { mm6_log "runtime_missing wine=${MM6_WINE:-unset} box=${MM6_BOX:-unset}"; exit 1; }
mm6_log "runtime_selected wine=$MM6_WINE box=$MM6_BOX"

# Prepare run directory
export MM6_RUN=$(mktemp -d /tmp/mm6-r36s.XXXXXXXX) || exit 1
mkdir -p "$MM6_RUN/weston"

# Mount weston squashfs
"${SUDO[@]}" mount -t squashfs -o loop,ro "$MM6_PORT/runtime/weston_pkg_0.2.squashfs" "$MM6_RUN/weston" || exit 1
export MM6_WESTON="$MM6_RUN/weston"

export MM6_PARENT_MNT_NS="$(readlink /proc/self/ns/mnt)"

mm6_cleanup() {
  local rc=$?
  trap - EXIT INT TERM
  mm6_log "launcher_exit rc=$rc"
  "${SUDO[@]}" umount "$MM6_RUN/weston" 2>/dev/null
  rm -rf "$MM6_RUN" 2>/dev/null
  pm_finish
  exit "$rc"
}
trap mm6_cleanup EXIT INT TERM

"${SUDO[@]}" unshare --mount --propagation private setsid env \
  PATH="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:${PATH:-}" \
  MM6_PORT="$MM6_PORT" MM6_PORT_VERSION="$PORT_VERSION" MM6_LOG_DIR="$MM6_LOG_DIR" MM6_RUN="$MM6_RUN" MM6_WESTON="$MM6_WESTON" MM6_USER="$MM6_USER" MM6_HOME="$MM6_HOME" MM6_STATE="$MM6_STATE" \
  MM6_WINE="$MM6_WINE" MM6_BOX="$MM6_BOX" MM6_PREFIX="$MM6_PREFIX" \
  MM6_GPTOKEYB="$MM6_GPTOKEYB" MM6_CONTROLLER_CONFIG="$MM6_CONTROLLER_CONFIG" MM6_PARENT_MNT_NS="$MM6_PARENT_MNT_NS" MM6_HOST_NATIVE_LIBS="${LD_LIBRARY_PATH:-}" \
  bash "$MM6_PORT/scripts/weston-session.sh" & runner_pid=$!

wait "$runner_pid"
rc=$?
exit "$rc"
