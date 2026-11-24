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
# On single-user systems (Knulli/Batocera), running as root is standard.
# On multi-user systems (ArkOS), never execute as root from outside Ports.
is_knulli=0
if [[ -d /userdata/system || -f /userdata/system/knulli.conf || -f /userdata/system/batocera.conf ]]; then
  is_knulli=1
fi
if [[ $(id -u) == 0 && "$is_knulli" != 1 && -z "${MM6_TESTING:-}" ]]; then
  mm6_log 'refuse_root_launcher'
  exit 1
fi

XDG_DATA_HOME=${XDG_DATA_HOME:-$HOME/.local/share}
if [ -d "/opt/system/Tools/PortMaster/" ]; then
  controlfolder="/opt/system/Tools/PortMaster"
elif [ -d "/opt/tools/PortMaster/" ]; then
  controlfolder="/opt/tools/PortMaster"
elif [ -d "$XDG_DATA_HOME/PortMaster/" ]; then
  controlfolder="$XDG_DATA_HOME/PortMaster"
elif [ -d "$BASE/PortMaster/" ]; then
  controlfolder="$BASE/PortMaster"
elif [ -d "/roms2/ports/PortMaster/" ]; then
  controlfolder="/roms2/ports/PortMaster"
else
  controlfolder="/roms/ports/PortMaster"
fi

[[ -f "$controlfolder/control.txt" ]] || { mm6_log "missing_portmaster_control path=$controlfolder/control.txt"; exit 1; }
display_override=${MM6_DISPLAY_RESOLUTION:-}
host_xdg_runtime=${XDG_RUNTIME_DIR:-}
mm6_portmaster_init() {
  local -x NO_SDL_RESOLUTION=1
  # Older Knulli hooks can ignore NO_SDL_RESOLUTION; keep them off KMS.
  if [[ "$is_knulli" == 1 ]]; then local -x SDL_VIDEODRIVER=dummy; fi
  source "$controlfolder/control.txt" || { mm6_log 'portmaster_control_failed'; return 1; }
  export PORT_32BIT=Y
  [ -f "${controlfolder}/device_info.txt" ] && source "${controlfolder}/device_info.txt"
  [ -f "${controlfolder}/mod_${CFW_NAME}.txt" ] && source "${controlfolder}/mod_${CFW_NAME}.txt"
  get_controls || { mm6_log 'get_controls_failed'; return 1; }
}
mm6_portmaster_init || exit 1
mm6_log "portmaster_ready cfw=${CFW_NAME:-unknown}"
if [[ ${CFW_NAME:-} == knulli ]]; then is_knulli=1; fi
source "$MM6_PORT/scripts/display-probe.sh" || exit 1
mm6_detect_display "$controlfolder" "$is_knulli" "$display_override"
export MM6_DISPLAY_RESOLUTION="$disp_res"
mm6_log "display_portmaster status=$disp_probe duration_ms=$disp_probe_ms"
mm6_log "display_resolution_detected src=$disp_src res=$MM6_DISPLAY_RESOLUTION"
if ! command -v python3 >/dev/null 2>&1; then
  mm6_log 'python3_missing_for_runtime_verification'
  exit 1
fi
if ! python3 -B "$MM6_PORT/scripts/verify_manifest.py" --root "$MM6_PORT" --manifest "$MM6_PORT/runtime-manifest.json" >> "$MM6_LOG_DIR/launcher.log" 2>&1; then
  mm6_log 'runtime_manifest_failed'
  exit 1
fi
mm6_log 'runtime_manifest_ready'

# Check for game assets in gamedata before starting Weston or preparing storage
has_game=0
for exe in \
  "$MM6_PORT/gamedata/MM6.exe" \
  "$MM6_PORT/gamedata/mm6.exe" \
  "$MM6_PORT/gamedata/MM6/MM6.exe" \
  "$MM6_PORT/gamedata/MM6/mm6.exe"; do
  if [[ -f "$exe" ]]; then
    has_game=1
    break
  fi
done

if [[ "$has_game" -ne 1 ]]; then
  # Also check case-insensitive match
  detected=$(find "$MM6_PORT/gamedata" -maxdepth 2 \( -iname "mm6.exe" \) 2>/dev/null | head -n 1)
  if [[ -n "$detected" ]]; then
    has_game=1
  elif [[ -d "$BASE/mm6/gamedata" ]]; then
    detected=$(find "$BASE/mm6/gamedata" -maxdepth 2 \( -iname "mm6.exe" \) 2>/dev/null | head -n 1)
    if [[ -n "$detected" ]]; then
      has_game=1
    fi
  fi
fi

if [[ "$has_game" -ne 1 ]]; then
  mm6_log 'missing_game_files'
  target_tty="${CUR_TTY:-${CURR_TTY:-/dev/tty0}}"
  if [[ -w "$target_tty" ]]; then
    printf "\033c" > "$target_tty"
    printf "======================================================\n" > "$target_tty"
    printf " Might and Magic VI (R36S Port)\n" > "$target_tty"
    printf "======================================================\n\n" > "$target_tty"
    printf " ERROR: Game files missing from gamedata!\n\n" > "$target_tty"
    printf " Please copy your MM6 game files to:\n" > "$target_tty"
    printf "   %s/gamedata/\n\n" "$MM6_PORT" > "$target_tty"
    printf " Required files include:\n" > "$target_tty"
    printf "   - MM6.exe\n" > "$target_tty"
    printf "   - Data/ (icons.lod, new.lod, etc.)\n" > "$target_tty"
    printf "   - Sounds/ (Audio.snd and music)\n" > "$target_tty"
    printf "   - Anims/ (videos, optional)\n\n" > "$target_tty"
    printf " Returning to menu in 7 seconds...\n" > "$target_tty"
    printf "======================================================\n" > "$target_tty"
  fi
  [[ -z "${MM6_TESTING:-}" ]] && sleep 7
  if command -v pm_finish >/dev/null 2>&1; then pm_finish; fi
  exit 1
fi

SUDO=()
read -r -a SUDO <<< "${ESUDO:-sudo -n}"
[[ ${SUDO[0]:-} == sudo ]] && SUDO+=(-n)
if [[ $(id -u) -eq 0 ]]; then
  SUDO=()
fi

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

# ROM-card ext4 state image: no bulky runtime/prefix writes to OS/home.
export MM6_RUN=$(mktemp -d /tmp/mm6-r36s.XXXXXXXX) || exit 1
mm6_storage_mounted=0; mm6_weston_mounted=0
mm6_cleanup() {
  local rc=$? clean=1
  trap - EXIT INT TERM
  if [[ "$mm6_weston_mounted" == 1 ]]; then
    "${SUDO[@]}" umount "$MM6_RUN/weston" || clean=0
  fi
  if [[ "$mm6_storage_mounted" == 1 ]]; then
    "${SUDO[@]}" umount "$MM6_RUN/state" || clean=0
  fi
  if [[ "$clean" == 1 && "$MM6_RUN" == /tmp/mm6-r36s.* ]]; then
    rm -rf -- "$MM6_RUN"
  else
    mm6_log "cleanup_mount_busy retained=$MM6_RUN"
    rc=1
  fi
  mm6_log "launcher_exit rc=$rc cleanup=$clean"
  pm_finish
  exit "$rc"
}
trap mm6_cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
source "$MM6_PORT/scripts/storage.sh" || exit 1
mm6_prepare_storage || exit 1
mm6_log "runtime_selected wine=$MM6_WINE box=$MM6_BOX"
mkdir -p "$MM6_RUN/weston" || exit 1
"${SUDO[@]}" mount -t squashfs -o loop,ro "$MM6_PORT/runtime/weston_pkg_0.2.squashfs" "$MM6_RUN/weston" || exit 1
mm6_weston_mounted=1
export MM6_WESTON="$MM6_RUN/weston"
export MM6_PARENT_MNT_NS="$(readlink /proc/self/ns/mnt)"

if command -v unshare >/dev/null 2>&1; then
  UNSHARE_CMD=(unshare --mount --propagation private)
else
  UNSHARE_CMD=(python3 -B "$MM6_PORT/scripts/unshare_shim.py" --mount --propagation private)
fi

"${SUDO[@]}" "${UNSHARE_CMD[@]}" setsid env \
  PATH="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:${PATH:-}" \
  MM6_PORT="$MM6_PORT" MM6_PORT_VERSION="$PORT_VERSION" MM6_LOG_DIR="$MM6_LOG_DIR" MM6_RUN="$MM6_RUN" MM6_WESTON="$MM6_WESTON" MM6_USER="$MM6_USER" MM6_HOME="$MM6_HOME" MM6_STATE="$MM6_STATE" \
  MM6_WINE="$MM6_WINE" MM6_BOX="$MM6_BOX" MM6_PREFIX="$MM6_PREFIX" \
  MM6_GPTOKEYB="$MM6_GPTOKEYB" MM6_CONTROLLER_CONFIG="$MM6_CONTROLLER_CONFIG" MM6_PARENT_MNT_NS="$MM6_PARENT_MNT_NS" MM6_HOST_NATIVE_LIBS="${LD_LIBRARY_PATH:-}" \
  MM6_DISPLAY_RESOLUTION="$MM6_DISPLAY_RESOLUTION" MM6_HOST_XDG_RUNTIME="$host_xdg_runtime" \
  bash "$MM6_PORT/scripts/weston-session.sh" & runner_pid=$!

wait "$runner_pid"
rc=$?
exit "$rc"
