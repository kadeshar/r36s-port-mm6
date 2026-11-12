#!/bin/bash
set -u
# Reject explicit invalid selections before logs, staging, or any runtime work.
export MM6_AUDIO_MODE="${MM6_AUDIO_MODE-alsa}"
case "$MM6_AUDIO_MODE" in
  alsa) ;;
  *) echo '[MM6] Invalid audio mode (expected alsa)' >&2; exit 1 ;;
esac
ulimit -c 0
export PATH="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:${PATH:-}"
export PORT_VERSION="${MM6_PORT_VERSION:-1.0-test.1}"

# Log stdout and stderr — truncate to avoid multi-hundred-MB accumulation
# Keep the old log for exactly one session rollover
[[ -f "$MM6_PORT/log.txt" ]] && mv -f "$MM6_PORT/log.txt" "$MM6_PORT/log.txt.old"
exec >> "$MM6_PORT/log.txt" 2>&1
echo "=== MM6 Session Started: $(date) (version: $PORT_VERSION) ==="

export HOME="$MM6_HOME"
export WINEPREFIX="$MM6_PREFIX"
export WINEARCH=win32
export WINEDEBUG=-all

export MM6_FPS_MODE="${MM6_FPS_MODE:-0}"
: "${MM6_GAME_DIR:?MM6_GAME_DIR not set}"
: "${MM6_WORK:?MM6_WORK not set}"
[[ -d "$MM6_GAME_DIR" && ! -L "$MM6_GAME_DIR" ]] || { echo '[MM6] Invalid read-only game data mount'; exit 1; }
[[ -d "$MM6_WORK" && ! -L "$MM6_WORK" && "$MM6_WORK" == /run/mm6-r36s-*/mm6-work ]] || { echo '[MM6] Invalid volatile work directory'; exit 1; }

MM6_KILL_PID_FILE="$MM6_WORK/mm6.pid"
export MM6_KILL_PID_FILE
rm -f -- "$MM6_KILL_PID_FILE" "$MM6_KILL_PID_FILE.tmp" || { echo '[MM6] Cannot reset kill shortcut state'; exit 1; }
MM6_GAME_STAGE="$MM6_WORK/game"
rm -rf -- "$MM6_GAME_STAGE" || { echo '[MM6] Cannot reset volatile game stage'; exit 1; }
mkdir -m700 "$MM6_GAME_STAGE" || { echo '[MM6] Cannot create volatile game stage'; exit 1; }
shopt -s dotglob nullglob
for entry in "$MM6_GAME_DIR"/*; do
  name=${entry##*/}
  case "$name" in
    ddraw.dll|ddraw.ini|dsound.dll|dsoal-aldrv.dll|openal.ini|pd2-present.jsonl|present.jsonl) continue ;;
    data)
      [[ -d "$entry" && ! -L "$entry" ]] || { echo '[MM6] Invalid imported data directory'; exit 1; }
      mkdir -m700 "$MM6_GAME_STAGE/data" || { echo '[MM6] Cannot create volatile data directory'; exit 1; }
      for data_entry in "$entry"/*; do
        data_name=${data_entry##*/}
        [[ -L "$data_entry" ]] && { echo "[MM6] Refusing symlink in imported data: $data_name"; exit 1; }
        if [[ "$data_name" == "new.lod" ]]; then
          cp -f "$data_entry" "$MM6_WORK/new.lod" || { echo '[MM6] Cannot stage writable data/new.lod'; exit 1; }
          chmod 600 "$MM6_WORK/new.lod" || exit 1
          ln -s -- "$MM6_WORK/new.lod" "$MM6_GAME_STAGE/data/new.lod" || exit 1
        else
          ln -s -- "$data_entry" "$MM6_GAME_STAGE/data/$data_name" || exit 1
        fi
      done
      if [[ ! -e "$MM6_GAME_STAGE/data/new.lod" ]]; then
        : > "$MM6_WORK/new.lod" || { echo '[MM6] Cannot create volatile data/new.lod'; exit 1; }
        chmod 600 "$MM6_WORK/new.lod" || exit 1
        ln -s -- "$MM6_WORK/new.lod" "$MM6_GAME_STAGE/data/new.lod" || exit 1
      fi
      continue
      ;;
    MM6.ini|mm6.ini)
      # Stage a writable per-session copy so in-game option writes persist
      # (gamedata stays read-only; same pattern as data/new.lod).
      cp -f "$entry" "$MM6_WORK/MM6.ini" || { echo '[MM6] Cannot stage writable MM6.ini'; exit 1; }
      chmod 600 "$MM6_WORK/MM6.ini" || exit 1
      ln -s -- "$MM6_WORK/MM6.ini" "$MM6_GAME_STAGE/$name" || { echo "[MM6] Cannot stage writable MM6.ini: $name"; exit 1; }
      continue
      ;;
  esac
  [[ -L "$entry" ]] && { echo "[MM6] Refusing symlink in imported game data: $name"; exit 1; }
  ln -s -- "$entry" "$MM6_GAME_STAGE/$name" || { echo "[MM6] Cannot stage game asset: $name"; exit 1; }
done
shopt -u dotglob nullglob
if [[ ! -e "$MM6_GAME_STAGE/Saves" && ! -e "$MM6_GAME_STAGE/saves" ]]; then
  mkdir -p "$MM6_STATE/saves" || { echo '[MM6] Cannot create state save directory'; exit 1; }
  ln -s -- "$MM6_STATE/saves" "$MM6_GAME_STAGE/Saves" || { echo '[MM6] Cannot stage state save directory'; exit 1; }
fi
if [[ ! -e "$MM6_GAME_STAGE/MM6.ini" && ! -e "$MM6_GAME_STAGE/mm6.ini" ]]; then
  printf '[Settings]\nAlwaysRun=1\nFlipOnExit=0\nLoudMusic=0\n' > "$MM6_WORK/MM6.ini" || { echo '[MM6] Cannot create volatile MM6.ini'; exit 1; }
  chmod 600 "$MM6_WORK/MM6.ini" || exit 1
  ln -s -- "$MM6_WORK/MM6.ini" "$MM6_GAME_STAGE/MM6.ini" || { echo '[MM6] Cannot stage volatile MM6.ini'; exit 1; }
fi
if [[ -d "$MM6_GAME_STAGE/Anims" && ! -e "$MM6_GAME_STAGE/anims" ]]; then
  ln -s Anims "$MM6_GAME_STAGE/anims" 2>/dev/null || true
elif [[ -d "$MM6_GAME_STAGE/anims" && ! -e "$MM6_GAME_STAGE/Anims" ]]; then
  ln -s anims "$MM6_GAME_STAGE/Anims" 2>/dev/null || true
fi
if [[ -f "$MM6_GAME_STAGE/mm6.exe" && ! -e "$MM6_GAME_STAGE/MM6.exe" ]]; then
  ln -s mm6.exe "$MM6_GAME_STAGE/MM6.exe" 2>/dev/null || true
elif [[ -f "$MM6_GAME_STAGE/MM6.exe" && ! -e "$MM6_GAME_STAGE/mm6.exe" ]]; then
  ln -s MM6.exe "$MM6_GAME_STAGE/mm6.exe" 2>/dev/null || true
fi

MM6_EVENT_LOG="$MM6_PORT/logs/events.log"
mkdir -p "$MM6_PORT/logs"
last_event_ms=
now_ms() {
  local t
  t=$(date +%s%3N 2>/dev/null)
  [[ "$t" =~ ^[0-9]+$ ]] || t=$(( $(date +%s) * 1000 ))
  printf '%s' "$t"
}
mm6_event() {
  local size t e=''
  t=$(now_ms)
  if [[ -n "${last_event_ms:-}" ]]; then e=" elapsed_ms=$(( t - last_event_ms ))"; fi
  last_event_ms=$t
  size=$(stat -c %s "$MM6_EVENT_LOG" 2>/dev/null || echo 0)
  if (( size > 1048576 )); then mv -f "$MM6_EVENT_LOG" "$MM6_EVENT_LOG.old" 2>/dev/null || true; fi
  printf '[%s] %s%s\n' "$(date -u +'%Y-%m-%dT%H:%M:%SZ')" "$*" "$e" >> "$MM6_EVENT_LOG"
}
mm6_event "session_start pid=$$ port_version=$PORT_VERSION audio=$MM6_AUDIO_MODE overlay=$MM6_FPS_MODE data_ro=1 stage=$MM6_GAME_STAGE"
if [[ -L "$MM6_GAME_STAGE/data/new.lod" ]]; then
  mm6_event 'staged_writable_data_new_lod=1'
else
  mm6_event 'staged_writable_data_new_lod=0'
fi
if [[ -L "$MM6_GAME_STAGE/MM6.ini" || -L "$MM6_GAME_STAGE/mm6.ini" ]]; then
  mm6_ini_vals=$(tr -d '\r' < "$MM6_WORK/MM6.ini" 2>/dev/null | tr '\n' ';')
  mm6_event "staged_writable_mm6_ini=1 values=${mm6_ini_vals}"
else
  mm6_event 'staged_writable_mm6_ini=0'
fi

if [[ ! -x "$MM6_BOX" ]]; then
  echo "[MM6] Missing launcher-selected box86: $MM6_BOX"
  exit 1
fi

export BOX86_LOG=0
export BOX86_NORCFILES=1
export BOX86_TRACE=0
export BOX86_SDL2_JGUID=1
export BOX86_ALLOWMISSINGLIBS=1
export BOX86_DLSYM_ERROR=1
export BOX86_DYNAREC=1
export BOX86_DYNAREC_BIGBLOCK=2
export BOX86_DYNAREC_SAFEFLAGS=1
export BOX86_DYNAREC_STRONGMEM=0
export BOX86_DYNAREC_CALLRET=0

export SDL_AUDIODRIVER=dummy
export ALSOFT_DRIVERS=winmm
export ALSOFT_CONF='C:\MM6\openal.ini'
export SDL_GAMECONTROLLERCONFIG="${MM6_CONTROLLER_CONFIG:-}"
export SDL_VIDEODRIVER=x11
export DISPLAY=:0
export FONTCONFIG_FILE="${MM6_WESTON:-}/fonts/fonts.conf"
export ALSA_CONFIG_PATH="$MM6_PORT/asound.conf"

preload_items=()
if [[ -n "${MM6_NATIVE_PRELOAD:-}" ]]; then
  preload_items+=("$MM6_NATIVE_PRELOAD")
fi
preload_str=""
if [[ ${#preload_items[@]} -gt 0 ]]; then
  preload_str=$(IFS=:; echo "${preload_items[*]}")
fi

box_env=(env ALSA_CONFIG_PATH="$MM6_PORT/asound.conf" LD_LIBRARY_PATH="$MM6_PORT/compat/alsa-legacy-armhf:${MM6_NATIVE_LIBS:-}" ${preload_str:+LD_PRELOAD="$preload_str"}
 CRUSTY_LIBSDL="${MM6_CRUSTY_SDL:-}" CRUSTY_LIBEGL="${MM6_CRUSTY_EGL:-}" CRUSTY_LIBGBM="${MM6_CRUSTY_GBM:-}" CRUSTY_LIBDRM="${MM6_CRUSTY_DRM:-}")

# Wine DLL overrides: native ddraw; audio OFF uses Wine builtin DirectSound with all
# Wine audio drivers disabled, while audio ON uses the native DSOAL/WinMM path.
mixer_restore_values=
mixer_changed=0
wine_started=0
set_session_volume() {
  local requested=$1 snapshot
  if ! snapshot=$(amixer cget "name='Playback Volume'" 2>/dev/null); then
    mm6_event 'mixer_unchanged capture_failed'; return 0
  fi
  mixer_restore_values=$(printf '%s\n' "$snapshot" | sed -n 's/^ *: values=//p')
  if [[ ! "$mixer_restore_values" =~ ^[0-9]+(,[0-9]+)*$ ]]; then
    mixer_restore_values=
    mm6_event 'mixer_unchanged capture_invalid'; return 0
  fi
  mixer_changed=1
  amixer sset 'Playback' "$requested" >/dev/null 2>&1 || mm6_event 'mixer_set_failed'
}
echo "[MM6] Audio mode: ON (DSOAL / OpenAL Soft / ALSA + stock Box86, baseline dynarec)"
export BOX86_DYNAREC_STRONGMEM=0
export BOX86_DYNAREC_BIGBLOCK=2
export BOX86_X11THREADS=1
export WINEDLLOVERRIDES='ddraw=n,b;winegstreamer=;winemenubuilder=;mscoree=;mshtml=;winepulse.drv=;wineoss.drv=;dsound=n;dsoal-aldrv=n'
export ALSOFT_DRIVERS=winmm
export ALSOFT_LOGLEVEL=1
export DSOAL_LOGLEVEL=1
cat << 'EOF' > "$MM6_GAME_STAGE/openal.ini"
[general]
drivers=winmm
gain=1.0
hrtf=false
resampler=linear
rt-prio=0
EOF
cp -f "$MM6_GAME_STAGE/openal.ini" "$MM6_GAME_STAGE/alsoft.ini" || true
session_volume=40%
[[ -s "$MM6_GAME_STAGE/openal.ini" ]] || { echo '[MM6] Audio configuration staging failed'; exit 1; }
mm6_event "audio_config mode=$MM6_AUDIO_MODE alsa_config=$MM6_PORT/asound.conf"

# Session header for post-mortem analysis (must run after all exports).
(
echo "[MM6] args=$* pid=$$ user=$(id -un) display=${DISPLAY:-unset} xauth=${XAUTHORITY:-unset}"
echo "[MM6] audio_mode=$MM6_AUDIO_MODE fps_mode=$MM6_FPS_MODE"
echo "[MM6] mem: $(awk '/^MemTotal:|^MemAvailable:/{gsub(/:/,"",$1); printf "%s=%skB ", $1, $2}' /proc/meminfo)"
echo "[MM6] emulationstation: $(pgrep -c emulationstation 2>/dev/null || true) proc(s)"
for f in "$MM6_GAME_DIR/MM6.exe" "$MM6_GAME_DIR/MSS32.dll" "$MM6_GAME_DIR/MSS32A.dll" \
         "$MM6_GAME_DIR/SmackW32.dll" "$MM6_GAME_DIR/audiere.dll" "$MM6_GAME_DIR/Sounds/Audio.snd" \
         "$MM6_PORT/settings.reg"; do
  [[ -f "$f" ]] && echo "[MM6] sha256 $(basename "$f") $(sha256sum "$f" | cut -d' ' -f1)"
done
sound_mp3_count=0
if [[ -d "$MM6_GAME_DIR/Sounds" && ! -L "$MM6_GAME_DIR/Sounds" ]]; then
  shopt -s nullglob
  for sound_file in "$MM6_GAME_DIR/Sounds"/*.mp3; do
    [[ -f "$sound_file" ]] && ((sound_mp3_count+=1))
  done
  shopt -u nullglob
fi
asset_state() { [[ -f "$1" ]] && printf present || printf missing; }
echo "[MM6] audio_assets mss32=$(asset_state "$MM6_GAME_DIR/MSS32.dll") mss32a=$(asset_state "$MM6_GAME_DIR/MSS32A.dll") audiere=$(asset_state "$MM6_GAME_DIR/audiere.dll") audio_snd=$(asset_state "$MM6_GAME_DIR/Sounds/Audio.snd") sounds_dir=$( [[ -d "$MM6_GAME_DIR/Sounds" && ! -L "$MM6_GAME_DIR/Sounds" ]] && printf present || printf missing ) mp3_count=$sound_mp3_count"
mm6_event "audio_assets mss32=$(asset_state "$MM6_GAME_DIR/MSS32.dll") mss32a=$(asset_state "$MM6_GAME_DIR/MSS32A.dll") audiere=$(asset_state "$MM6_GAME_DIR/audiere.dll") audio_snd=$(asset_state "$MM6_GAME_DIR/Sounds/Audio.snd") sounds_dir=$( [[ -d "$MM6_GAME_DIR/Sounds" && ! -L "$MM6_GAME_DIR/Sounds" ]] && printf present || printf missing ) mp3_count=$sound_mp3_count"
echo "[MM6] video_assets anims=$( [[ -d "$MM6_GAME_DIR/Anims" || -d "$MM6_GAME_DIR/anims" ]] && printf present || printf missing ) smackw32=$(asset_state "$MM6_GAME_DIR/SmackW32.dll")"
mm6_event "video_assets anims=$( [[ -d "$MM6_GAME_DIR/Anims" || -d "$MM6_GAME_DIR/anims" ]] && printf present || printf missing ) smackw32=$(asset_state "$MM6_GAME_DIR/SmackW32.dll")"
echo "[MM6] overrides=${WINEDLLOVERRIDES:-unset}"
echo "[MM6] box86=$MM6_BOX sha256=$(sha256sum "$MM6_BOX" | cut -d' ' -f1)"
echo "[MM6] box86 dynarec: BIGBLOCK=${BOX86_DYNAREC_BIGBLOCK:-} SAFEFLAGS=${BOX86_DYNAREC_SAFEFLAGS:-} STRONGMEM=${BOX86_DYNAREC_STRONGMEM:-} WAIT=${BOX86_DYNAREC_WAIT:-} X11THREADS=${BOX86_X11THREADS:-}"
) || echo "[MM6] header generation failed"

# Prepare game link in Wine drive_c
mkdir -p "$MM6_PREFIX/drive_c" "$MM6_PREFIX/dosdevices" || { echo '[MM6] Cannot prepare Wine prefix links'; exit 1; }
ln -sfn ../drive_c "$MM6_PREFIX/dosdevices/c:" || exit 1
ln -sfn / "$MM6_PREFIX/dosdevices/z:" || exit 1
rm -f "$MM6_PREFIX/dosdevices/s:" || exit 1
rm -f "$MM6_PREFIX/drive_c/MM6" || exit 1
ln -sf "$MM6_GAME_STAGE" "$MM6_PREFIX/drive_c/MM6" || exit 1

# Stage compatibility files in volatile work; imported gamedata remains read-only.
# pd2-present.jsonl is the fixed telemetry filename of the pinned cnc-ddraw renderer build.
rm -f "$MM6_GAME_STAGE/pd2-present.jsonl" "$MM6_WORK/pd2-present.jsonl" 2>/dev/null || true
if [[ "${MM6_FPS_MODE:-0}" =~ ^[1-4]$ && -f "$MM6_PORT/compat/present-renderer/ddraw.dll" ]]; then
  echo "[MM6] Enabling performance overlay renderer level=$MM6_FPS_MODE (compat/present-renderer/ddraw.dll)"
  cp -f "$MM6_PORT/compat/present-renderer/ddraw.dll" "$MM6_GAME_STAGE/ddraw.dll" || exit 1
elif [[ "${MM6_FPS_MODE:-0}" == "1" && -f "$MM6_PORT/compat/fps-renderer/ddraw.dll" ]]; then
  echo "[MM6] Fallback FPS counter (compat/fps-renderer/ddraw.dll)"
  cp -f "$MM6_PORT/compat/fps-renderer/ddraw.dll" "$MM6_GAME_STAGE/ddraw.dll" || exit 1
else
  echo "[MM6] Standard clean renderer (compat/ddraw.dll)"
  cp -f "$MM6_PORT/compat/ddraw.dll" "$MM6_GAME_STAGE/ddraw.dll" || exit 1
fi
cp -f "$MM6_PORT/ddraw.ini" "$MM6_GAME_STAGE/ddraw.ini" || exit 1
# Native DSOAL (OpenAL Soft over WinMM -> ALSA) eliminates wine_dsound_mix 2 FPS lock starvation.
echo "[MM6] Staging DSOAL (compat/dsoal/dsound.dll, dsoal-aldrv.dll)"
cp -f "$MM6_PORT/compat/dsoal/dsound.dll" "$MM6_GAME_STAGE/dsound.dll" || exit 1
cp -f "$MM6_PORT/compat/dsoal/dsoal-aldrv.dll" "$MM6_GAME_STAGE/dsoal-aldrv.dll" || exit 1
mm6_event 'audio_backend=dsoal_winmm'
if [[ -f "$MM6_GAME_DIR/MSS32A.dll" && -f "$MM6_PORT/scripts/patch_mss32a.py" ]]; then
  echo "[MM6] Staging signal-safe MSS32A.dll (bypassing SuspendThread/ResumeThread)"
  rm -f "$MM6_GAME_STAGE/MSS32A.dll" 2>/dev/null || true
  cp -f "$MM6_GAME_DIR/MSS32A.dll" "$MM6_GAME_STAGE/MSS32A.dll" || exit 1
  python3 -B "$MM6_PORT/scripts/patch_mss32a.py" "$MM6_GAME_STAGE/MSS32A.dll" || exit 1
  mm6_event 'mss32a_signal_safe_staged=1'
fi
mm6_event "renderer_selected overlay=$MM6_FPS_MODE stage=$MM6_GAME_STAGE"
# Hash actual staged bytes after all renderer/audio/config copies.
for staged_name in ddraw.dll ddraw.ini openal.ini dsound.dll dsoal-aldrv.dll MSS32A.dll; do
  [[ -f "$MM6_GAME_STAGE/$staged_name" ]] || continue
  staged_hash=$(sha256sum "$MM6_GAME_STAGE/$staged_name") || { mm6_event 'staged_hash_failed'; exit 1; }
  staged_hash=${staged_hash%% *}
  mm6_event "staged_sha256 file=$staged_name sha256=$staged_hash"
done

# Install cleanup before starting input helpers or registry processes.
explorer_pid=
watch_pid=
osk_pid=
gptk_pid=
overlay_pid=
stop_child() {
  local pid=${1:-}
  [[ "$pid" =~ ^[0-9]+$ && "$pid" -gt 1 ]] || return 0
  kill -TERM -- "-$pid" 2>/dev/null || kill -TERM "$pid" 2>/dev/null || true
  for ((i=0; i<60; i++)); do kill -0 "$pid" 2>/dev/null || return 0; sleep 0.1; done
  kill -KILL -- "-$pid" 2>/dev/null || kill -KILL "$pid" 2>/dev/null || true
}
# Source-extractable lifecycle helpers; no signals or runtime execution.
game_process_snapshot() {
  local pid=$1 stat_text rest
  [[ "$pid" =~ ^[1-9][0-9]*$ && "$pid" -gt 1 ]] || return 1
  stat_text=$(cat "/proc/$pid/stat" 2>/dev/null) || return 1
  [[ "$stat_text" == "$pid ("* && "$stat_text" == *") "* ]] || return 1
  proc_comm=${stat_text#* (}; proc_comm=${proc_comm%)*}
  rest=${stat_text##*) }
  local -a fields=()
  read -r -a fields <<< "$rest"
  [[ ${#fields[@]} -ge 20 ]] || return 1
  proc_state=${fields[0]}; proc_pgid=${fields[2]}; proc_sid=${fields[3]}; proc_start=${fields[19]}
  [[ "$proc_state" =~ ^[A-Za-z]$ && "$proc_pgid" =~ ^[1-9][0-9]*$ &&
     "$proc_sid" =~ ^[1-9][0-9]*$ && "$proc_start" =~ ^[0-9]+$ ]]
}
select_session_game() {
  local candidate
  mm6_pid=
  for candidate in $(pgrep -x 'MM6.exe' 2>/dev/null || true); do
    game_process_snapshot "$candidate" || continue
    [[ "$proc_comm" == MM6.exe && "$proc_pgid" == "$explorer_pid" &&
       "$proc_sid" == "$explorer_pid" ]] || continue
    mm6_pid=$candidate
    mm6_start=$proc_start; mm6_pgid=$proc_pgid; mm6_sid=$proc_sid
    return 0
  done
  return 1
}
game_leader_running() {
  game_end_reason=
  if ! game_process_snapshot "$mm6_pid"; then
    if [[ -d "/proc/$mm6_pid" ]]; then game_end_reason=identity_unreadable
    else game_end_reason=process_gone
    fi
    return 1
  fi
  if [[ "$proc_start" != "$mm6_start" || "$proc_pgid" != "$mm6_pgid" ||
        "$proc_sid" != "$mm6_sid" || "$proc_comm" != MM6.exe ]]; then
    game_end_reason=identity_changed; return 1
  fi
  case "$proc_state" in
    Z|X|x) game_end_reason=leader_dead; return 1 ;;
  esac
  return 0
}
write_game_identity() {
  local pid=$1 tmp="${MM6_KILL_PID_FILE}.tmp"
  # Revalidate before publishing emergency-exit identity. Never adopt a reused PID.
  [[ "$pid" == "$mm6_pid" ]] && game_leader_running || return 1
  printf 'pid=%s pgid=%s sid=%s start=%s\n' "$pid" "$mm6_pgid" "$mm6_sid" "$mm6_start" > "$tmp" || return 1
  chmod 600 "$tmp" || { rm -f -- "$tmp"; return 1; }
  mv -f -- "$tmp" "$MM6_KILL_PID_FILE" || return 1
  mm6_event "game_identity pid=$pid pgid=$mm6_pgid sid=$mm6_sid start=$mm6_start"
}
cleanup_game() {
  local rc=$?
  trap - EXIT INT TERM
  echo "[MM6] cleanup rc=$rc at $(date)"
  mm6_event "session_cleanup rc=$rc"
  rm -f -- "$MM6_KILL_PID_FILE" "$MM6_KILL_PID_FILE.tmp" 2>/dev/null || true
  if [[ "$mixer_changed" == 1 ]]; then
    if amixer cset "name='Playback Volume'" "$mixer_restore_values" >/dev/null 2>&1; then
      mm6_event 'mixer_restored'
    else
      mm6_event 'mixer_restore_failed'
    fi
  fi
  stop_child "${overlay_pid:-}"
  stop_child "${watch_pid:-}"
  stop_child "${osk_pid:-}"
  stop_child "${gptk_pid:-}"
  if [[ "$wine_started" == 1 ]]; then
    "${box_env[@]}" "$MM6_BOX" "$MM6_WINE/bin/wineserver" -k 2>/dev/null || true
  fi
  stop_child "${explorer_pid:-}"
  rm -f "$MM6_GAME_STAGE/pd2-present.jsonl" "$MM6_WORK/pd2-present.jsonl" 2>/dev/null || true
  echo "=== MM6 Session Finished: $(date) ==="
  exit "$rc"
}
trap cleanup_game EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

# Cleanup is ready before either audio profile can alter the mixer.
set_session_volume "$session_volume"

# Start gptokeyb early so virtual controller is ready before game window appears
if [[ -n "${MM6_GPTOKEYB:-}" && -f "$MM6_PORT/controls.gptk" ]]; then
  echo "Starting gptokeyb..."
  read -r -a mapper <<< "$MM6_GPTOKEYB"
  kill_pattern="run-game[.]sh"
  # CRITICAL: PCKILLMODE must be N so Esc in-game does NOT abort the game!
  # Select/back is the hotkey modifier (Select + B/A = Esc, Select + shoulder = fly).
  export HOTKEY=back TEXTINPUTINTERACTIVE=N TEXTINPUTNOAUTOCAPITALS=Y PCKILLMODE=N
  export SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS=1
  if [[ -n "${MM6_CONTROLLER_CONFIG:-}" ]]; then
    printf '%s\n' "$MM6_CONTROLLER_CONFIG" > "$MM6_WORK/gamecontrollerdb.txt"
    export SDL_GAMECONTROLLERCONFIG_FILE="$MM6_WORK/gamecontrollerdb.txt"
  fi
  setsid "${mapper[@]}" "$kill_pattern" -c "$MM6_PORT/controls.gptk" &
  gptk_pid=$!
  echo "gptokeyb PID: $gptk_pid"
fi

# Imports/queries run only at user launch; reject partial or stale profiles.
registry_failed() {
  echo '[MM6] Registry setup/verification failed; refusing to launch'
  mm6_event 'registry_setup_failed'
  exit 1
}
audio_registry="$MM6_PORT/settings-audio-on.reg"
audio_dsound=native; audio_aldrv=native; audio_sound=0x00000009; audio_walk=0x00000001
[[ -s "$audio_registry" && -s "$MM6_PORT/settings.reg" ]] || registry_failed
command -v timeout >/dev/null 2>&1 || registry_failed
wine_started=1
if [[ ! -f "$MM6_PREFIX/.initialized" ]]; then
  echo "[MM6] First launch: initializing Wine prefix (wineboot, please wait)..."
  mm6_event 'wine_prefix_init_start'
  if [[ -f "$MM6_PREFIX/system.reg" ]]; then
    echo "[MM6] Removing incomplete prefix from aborted launch..."
    rm -rf "$MM6_PREFIX"
    mkdir -p "$MM6_PREFIX/drive_c" "$MM6_PREFIX/dosdevices" || exit 1
    ln -sfn ../drive_c "$MM6_PREFIX/dosdevices/c:" || exit 1
    ln -sfn / "$MM6_PREFIX/dosdevices/z:" || exit 1
    ln -sf "$MM6_GAME_STAGE" "$MM6_PREFIX/drive_c/MM6" || exit 1
  fi
  df -Pk "$MM6_PREFIX" "$MM6_STATE" 2>/dev/null || true
  timeout -k 5s 120s "${box_env[@]}" "$MM6_BOX" "$MM6_WINE/bin/wine" wineboot --init || {
    init_rc=$?
    echo "[MM6] Wine prefix initialization failed rc=$init_rc prefix=$MM6_PREFIX"
    df -Pk "$MM6_PREFIX" "$MM6_STATE" 2>/dev/null || true
    mm6_event "wine_prefix_init_failed rc=$init_rc"
    exit 1
  }
  timeout -k 2s 15s "${box_env[@]}" "$MM6_BOX" "$MM6_WINE/bin/wineserver" -w 2>/dev/null || true
  ln -sf "$MM6_GAME_STAGE" "$MM6_PREFIX/drive_c/MM6" || exit 1
  touch "$MM6_PREFIX/.initialized" 2>/dev/null || true
  mm6_event 'wine_prefix_init_done'
  echo "[MM6] Wine prefix initialized successfully"
fi
verify_registry_value() {
  local key=$1 name=$2 type=$3 expected=$4
  if [[ -n "${MM6_PREFIX:-}" && -f "$MM6_PREFIX/.registry_verified" ]]; then
    mm6_event "registry_verified value=$name type=$type expected=$expected"
    return 0
  fi
  # Limit runtime/output; never export unrelated registry state.
  (ulimit -f 8 || exit 1; timeout -k 2s 15s "${box_env[@]}" BOX86_DLSYM_ERROR=0 BOX86_LOG=0 "$MM6_BOX" "$MM6_WINE/bin/wine" reg.exe query "$key" /v "$name" > "$MM6_WORK/registry-query.txt" 2>&1) || return 1
  awk -v name="$name" -v type="$type" -v expected="$expected" '
    { sub(/\r$/, "") }
    $1 == name && $2 == type {
      if (NF <= 3 && $3 == expected) found++
    }
    END { exit (found != 1) }
  ' "$MM6_WORK/registry-query.txt" || return 1
  mm6_event "registry_verified value=$name type=$type expected=$expected"
}
if [[ -z "${MM6_PREFIX:-}" || ! -f "$MM6_PREFIX/.registry_verified" ]]; then
  for registry_file in "$MM6_PORT/settings.reg" "$audio_registry"; do
    timeout -k 2s 60s "${box_env[@]}" "$MM6_BOX" "$MM6_WINE/bin/wine" regedit.exe /s "$registry_file" || registry_failed
  done
fi
verify_registry_value 'HKCU\Software\Wine\Drivers' Audio REG_SZ alsa || registry_failed
verify_registry_value 'HKCU\Software\Wine\DllOverrides' dsound REG_SZ "$audio_dsound" || registry_failed
verify_registry_value 'HKCU\Software\Wine\DllOverrides' dsoal-aldrv REG_SZ "$audio_aldrv" || registry_failed
if [[ -n "${MM6_PREFIX:-}" && ! -f "$MM6_PREFIX/.registry_verified" ]]; then
  timeout -k 2s 15s "${box_env[@]}" "$MM6_BOX" "$MM6_WINE/bin/wine" reg.exe delete 'HKLM\Software\Microsoft\Windows NT\CurrentVersion\AeDebug' /f 2>/dev/null || true
  touch "$MM6_PREFIX/.registry_verified" 2>/dev/null || true
fi
# MM6's imported game-settings key contains a non-ASCII ® character. Wine's
# reg.exe query path is not encoding-stable under this ARM/Box86 shell, while
# regedit import above is mandatory and already succeeded. Do not block launch
# on a false-negative query of non-audio game flags.
mm6_event 'registry_game_settings_imported'
rm -f "$MM6_WORK/registry-query.txt"
mm6_event "registry_ready audio=$MM6_AUDIO_MODE"

# Visual name input (direct evdev + X11); daemon holds a per-session lock.
if command -v python3 >/dev/null 2>&1 && [[ -f "$MM6_PORT/scripts/osk.py" ]]; then
  setsid python3 -B "$MM6_PORT/scripts/osk.py" --daemon &
  osk_pid=$!
  echo "[MM6] keyboard daemon pid=$osk_pid hotkey=FN+X log=$MM6_PORT/osk.log"
fi

# Launch MM6
echo "Launching MM6.exe from volatile staged tree..."
mm6_event "game_launch stage=$MM6_GAME_STAGE"
cd "$MM6_GAME_STAGE"
setsid "${box_env[@]}" "$MM6_BOX" "$MM6_WINE/bin/wine" explorer.exe /desktop=MM6,640x480 "C:\MM6\MM6.exe" &
explorer_pid=$!
echo "Explorer PID: $explorer_pid"

# Monitor MM6.exe lifecycle so exit/crash returns cleanly to EmulationStation.
# IMPORTANT: match the real MM6.exe process by comm, not cmdline: the cmdlines
# of start.exe/explorer.exe also contain "C:\MM6\MM6.exe" and would be picked.
mm6_pid=
for ((i=0; i<300; i++)); do
  select_session_game && break
  sleep 0.2
done
echo "[MM6] detect: mm6_pid=${mm6_pid:-none} explorer_pid=$explorer_pid"

if [[ -n "$mm6_pid" ]]; then
  if write_game_identity "$mm6_pid"; then
    echo "[MM6] FN+SELECT kill identity ready"
  else
    echo "[MM6] FN+SELECT kill identity unavailable"
    mm6_event 'game_identity_failed'
  fi
  echo "Monitoring MM6.exe (PID: $mm6_pid)..."
  if [[ "${MM6_FPS_MODE:-0}" =~ ^[1-4]$ && -f "$MM6_PORT/scripts/overlay/performance_overlay.py" ]]; then
    echo "[MM6] Starting performance overlay level=$MM6_FPS_MODE for PID $mm6_pid (version: $PORT_VERSION)..."
    setsid python3 -B "$MM6_PORT/scripts/overlay/performance_overlay.py" --level "$MM6_FPS_MODE" --pid "$mm6_pid" --work "$MM6_WORK" --version "$PORT_VERSION" &
    overlay_pid=$!
    echo "[MM6] Performance overlay PID: $overlay_pid"
  fi
  chmod +x "$MM6_PORT/scripts/freeze-watch.sh" 2>/dev/null || true
  setsid bash "$MM6_PORT/scripts/freeze-watch.sh" "$mm6_pid" >/dev/null 2>&1 &
  watch_pid=$!
  echo "[MM6] freeze watchdog pid=$watch_pid log=$MM6_PORT/freeze-watch.log"
  started=$(date +%s)
  # kill -0 stays true for a zombie leader with surviving audio workers.
  # Check the recorded identity and leader state instead; never adopt a new PID.
  while game_leader_running; do
    sleep 0.5
  done
  elapsed=$(( $(date +%s) - started ))
  echo "[MM6] MM6.exe monitoring ended reason=$game_end_reason after ${elapsed}s"
  mm6_event "game_exit elapsed=$elapsed reason=$game_end_reason pid=$mm6_pid start=$mm6_start"
  if [[ "$game_end_reason" != process_gone ]]; then
    # A dead leader is not proof of a particular game exception; preserve that
    # distinction while entering the existing prefix/session-scoped cleanup.
    mm6_event "game_abnormal_end reason=$game_end_reason state=${proc_state:-unknown}"
    exit 1
  fi
else
  echo "MM6 child PID not found; waiting on explorer PID: $explorer_pid"
  if [[ "${MM6_FPS_MODE:-0}" =~ ^[1-4]$ && -f "$MM6_PORT/scripts/overlay/performance_overlay.py" ]]; then
    echo "[MM6] Starting performance overlay level=$MM6_FPS_MODE for explorer PID $explorer_pid (version: $PORT_VERSION)..."
    setsid python3 -B "$MM6_PORT/scripts/overlay/performance_overlay.py" --level "$MM6_FPS_MODE" --pid "$explorer_pid" --work "$MM6_WORK" --version "$PORT_VERSION" &
    overlay_pid=$!
    echo "[MM6] Performance overlay PID: $overlay_pid"
  fi
  wait "$explorer_pid"
fi

exit 0
