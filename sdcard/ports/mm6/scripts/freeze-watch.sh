#!/bin/bash
# Passive diagnostics; launcher interface: freeze-watch.sh <game-pid>.
# Touch $MM6_PORT/.freeze-trigger for a snapshot. MM6_WATCH_GDB=1 explicitly
# opts this session into game-only attaches (which can pause the game).
# No screenshots, compositor attaches, environments, cookies or save content.
set -u
umask 077
export LC_ALL=C

starttime_of() {
  local data rest
  [[ "$1" =~ ^[1-9][0-9]*$ ]] || return 1
  data=$(cat "/proc/$1/stat" 2>/dev/null) || return 1
  rest=${data##*) }; set -- $rest
  [[ $# -ge 20 && ${20} =~ ^[0-9]+$ ]] || return 1
  printf '%s\n' "${20}"
}
identity_matches() {
  local current
  current=$(starttime_of "$PID") || return 1
  [[ "$current" == "$STARTTIME" ]]
}
# Every deletion/rotation is confined to this checked, non-symlink root.
checked_root() {
  [[ -n "$PORT" && "$PORT" != / && -d "$PORT" && ! -L "$DUMP" ]] || return 1
  [[ "$(realpath -e -- "$DUMP" 2>/dev/null)" == "$PORT/freeze-dumps" ]]
}
checked_logs() {
  checked_root && [[ ! -L "$LOG" && ! -L "$LOG.1" ]] &&
    [[ ! -e "$LOG" || -f "$LOG" ]] && [[ ! -e "$LOG.1" || -f "$LOG.1" ]]
}
log() {
  local line size
  checked_logs || return 1
  printf -v line '[%s] %.2048s\n' "$(date +%H:%M:%S)" "$*"
  size=$(stat -c %s "$LOG" 2>/dev/null) || size=0
  if (( size + ${#line} > 2097152 )); then
    tail -c 2097152 "$LOG" > "$LOG.1" || return 1
    : > "$LOG" || return 1
  fi
  printf '%s' "$line" >> "$LOG"
}
audio_expectations() {
  case "${MM6_AUDIO_MODE:-disabled}" in
    disabled) echo 'profile=disabled expected=builtin-dsound,no-Wine-audio-drivers' ;;
    alsa|alsa_safe) echo 'profile=alsa expected=DSOAL/OpenAL-WinMM,WineALSA,legacy-ARMHF-libasound; Pulse/shim-not-expected' ;;
    *) echo 'profile=unknown expectations=unspecified' ;;
  esac
}
# Legacy flat dumps are historical evidence, outside this new managed retention.
# Only strictly named bundles and known files can be removed. Unexpected
# contents fail closed instead of recursively deleting arbitrary directories.
prune_bundles() {
  local dir file count
  local -a bundles=()
  checked_root || return 1
  for dir in "$DUMP"/freeze-*; do
    [[ -e "$dir" || -L "$dir" ]] || continue
    [[ "${dir##*/}" =~ ^freeze-[0-9]{8}-[0-9]{6}-[0-9]+-[0-9]+$ ]] || continue
    [[ -d "$dir" && ! -L "$dir" ]] || return 1
    bundles+=("$dir")
  done
  count=${#bundles[@]}
  # Leave two before creating the next bundle: at most three during capture.
  for dir in "${bundles[@]}"; do
    (( count > 2 )) || break
    checked_root || return 1
    [[ "$(realpath -e -- "$dir")" == "$DUMP/${dir##*/}" ]] || return 1
    for file in "$dir"/* "$dir"/.[!.]* "$dir"/..?*; do
      [[ -e "$file" || -L "$file" ]] || continue
      case "${file##*/}" in snapshot.txt|game.bt|logtail.txt) ;; *) return 1 ;; esac
      [[ -f "$file" && ! -L "$file" ]] || return 1
    done
    rm -f -- "$dir/snapshot.txt" "$dir/game.bt" "$dir/logtail.txt" || return 1
    rmdir -- "$dir" || return 1
    count=$((count - 1))
  done
}
# Observe existing renderer telemetry metadata, never screenshot or read game
# contents. Missing telemetry (e.g. overlay OFF) is not a stalled-frame signal.
progress_stamp() {
  local file
  [[ -n "${MM6_WORK:-}" ]] || return 1
  # pd2-present.jsonl: fixed telemetry filename written by the pinned cnc-ddraw renderer build
  # (compat/present-renderer). Renaming requires a ddraw.dll rebuild, not a script edit.
  for file in "$MM6_WORK/game/pd2-present.jsonl" "$MM6_WORK/pd2-present.jsonl"; do
    [[ -f "$file" && ! -L "$file" ]] || continue
    stat -c '%i:%s:%y' -- "$file" 2>/dev/null
    return
  done
  return 1
}
snapshot_proc() {
  local t data rest
  echo "game=$PID starttime=$STARTTIME"
  audio_expectations
  identity_matches || { echo 'identity changed; snapshot skipped'; return; }
  ps -T -p "$PID" -o pid,tid,stat,pcpu,time,wchan:28,comm
  for t in /proc/"$PID"/task/*; do
    [[ -r "$t/stat" ]] || continue
    data=$(cat "$t/stat" 2>/dev/null) || continue
    rest=${data##*) }; set -- $rest
    [[ $# -ge 13 ]] || continue
    printf 'tid=%s state=%s ticks=%s wchan=' "${t##*/}" "$1" "$(( ${12} + ${13} ))"
    cat "$t/wchan" 2>/dev/null; echo
  done
  cat "/proc/$PID/status" "/proc/$PID/smaps_rollup" 2>/dev/null
  # One maps read per dump only; OFF need not ever load an audio driver.
  echo '--- loaded audio providers (not proof of playback)'
  grep -Ei 'winepulse|winealsa|libpulse|libasound|libmm6_mutex|dsound|dsoal' "/proc/$PID/maps" 2>/dev/null
  echo '--- memory / load'
  head -8 /proc/meminfo
  cat /proc/loadavg
  echo '--- ALSA playback status'
  for t in /proc/asound/card*/pcm*p/sub*/status; do
    [[ -r "$t" ]] || continue
    echo "--- $t"; cat "$t"
  done
}
bt_dump() {
  local target=$1 rc result
  [[ "${MM6_WATCH_GDB:-0}" == 1 ]] || { log 'gdb skipped: passive mode'; return; }
  command -v gdb >/dev/null 2>&1 && command -v timeout >/dev/null 2>&1 || {
    log 'gdb skipped: gdb/timeout unavailable'; return;
  }
  # Revalidate immediately before attaching, not merely at startup.
  identity_matches || { log 'gdb skipped: process identity changed'; return; }
  timeout --signal=TERM --kill-after=5 20 gdb -nx -nh -batch \
    -iex 'set auto-load off' -ex 'set pagination off' \
    -ex 'set print frame-arguments none' -p "$PID" \
    -ex 'thread apply all bt 20' -ex 'detach' -ex 'quit' 2>&1 |
    head -c 1048576 > "$target"
  rc=${PIPESTATUS[0]}
  # GDB may return zero despite ptrace denial: preserve and classify raw errors.
  # Never force SIGCONT on a target whose stop state we do not own.
  if grep -Eiq 'ptrace:|Operation not permitted|Permission denied|Could not attach|No such process' "$target"; then
    result=attach-error
  elif (( rc != 0 )); then result=command-error
  elif grep -Eq '^Thread |^#0 ' "$target"; then result=backtrace-recorded
  else result=no-backtrace
  fi
  log "gdb pid=$PID rc=$rc result=$result"
}
dump_state() {
  local why=$1 out serial
  identity_matches || return 1
  prune_bundles || { log 'dump skipped: unsafe retention paths'; return 1; }
  sequence=$((sequence + 1))
  printf -v serial '%012d' "$sequence"
  out="$DUMP/freeze-$(date +%Y%m%d-%H%M%S)-$$-$serial"
  mkdir -- "$out" || return 1
  # Three files capped at 1 MiB each: <=3 MiB, below the 8 MiB budget.
  { echo "reason=$why"; snapshot_proc; } 2>&1 | head -c 1048576 > "$out/snapshot.txt"
  bt_dump "$out/game.bt"
  tail -60 "$LOG" | head -c 1048576 > "$out/logtail.txt"
  log "dump reason=$why bundle=${out##*/}"
}
main() {
  PORT=$(realpath -e -- "${MM6_PORT:?MM6_PORT not set}") || return 1
  [[ "$PORT" != / && -d "$PORT" ]] || return 1
  PID=${1:?game pid required}
  STARTTIME=$(starttime_of "$PID") || return 1
  LOG="$PORT/freeze-watch.log"
  DUMP="$PORT/freeze-dumps"
  TRIG="$PORT/.freeze-trigger"
  [[ ! -L "$DUMP" ]] || return 1
  mkdir -p -- "$DUMP" || return 1
  checked_logs || return 1
  local interval=${MM6_WATCH_INTERVAL:-3} stalls=${MM6_WATCH_STALL_SAMPLES:-12}
  [[ "$interval" =~ ^[1-9][0-9]*$ && "$stalls" =~ ^[1-9][0-9]*$ ]] || return 1
  local previous=-1 total delta streak=0 dumped=0 sequence=0 data rest rss
  local progress='' last_progress='' same_progress=0
  local grab=${MM6_WATCH_GRAB_EVERY:-5} frames=${MM6_WATCH_FRAME_SAMPLES:-8}
  local busy=${MM6_WATCH_BUSY_FRAME_SAMPLES:-24} lowcpu=${MM6_WATCH_LOWCPU_TICKS:-150}
  [[ "$grab" =~ ^[1-9][0-9]*$ && "$frames" =~ ^[1-9][0-9]*$ &&
     "$busy" =~ ^[1-9][0-9]*$ && "$lowcpu" =~ ^(0|[1-9][0-9]*)$ ]] || return 1
  # Normalize a pre-existing oversized rollover from older watcher versions.
  if [[ -f "$LOG.1" ]] && (( $(stat -c %s "$LOG.1") > 2097152 )); then
    checked_logs || return 1
    : > "$LOG.1" || return 1
  fi
  log "watchdog start game=$PID starttime=$STARTTIME gdb_opt_in=${MM6_WATCH_GDB:-0} $(audio_expectations)"
  while identity_matches; do
    data=$(cat "/proc/$PID/stat" 2>/dev/null) || break
    rest=${data##*) }; set -- $rest
    [[ $# -ge 20 ]] || break
    # Process utime/stime include all threads; avoid per-thread polling.
    total=$(( ${12} + ${13} ))
    delta=0
    if (( previous >= 0 )); then delta=$((total - previous)); fi
    if (( previous >= 0 && delta == 0 )); then streak=$((streak + 1)); else streak=0; fi
    previous=$total
    rss=$(awk '/^VmRSS:/{print $2"kB"}' "/proc/$PID/status" 2>/dev/null)
    progress=$(progress_stamp) || progress=''
    if [[ -n "$progress" && "$progress" == "$last_progress" ]]; then
      same_progress=$((same_progress + 1))
    else same_progress=0
    fi
    last_progress=$progress
    log "cpu_delta=$delta idle_samples=$streak present_stale_samples=$same_progress telemetry=${progress:+available} rss=${rss:-?}"
    if (( dumped == 0 && (same_progress >= busy * grab ||
          (same_progress >= frames * grab && delta <= lowcpu)) )); then
      dumped=1
      dump_state "possible-no-present-progress-${same_progress}samples"
    fi
    if (( dumped == 0 && streak >= stalls )); then
      dumped=1
      dump_state "possible-idle-${streak}samples"
    fi
    if [[ -f "$TRIG" && ! -L "$TRIG" ]] && checked_root; then
      rm -f -- "$TRIG" || break
      dumped=1
      dump_state manual-trigger
    fi
    sleep "$interval"
  done
  log "watchdog stop game=$PID (gone or identity changed)"
}
# Sourceable helpers support synthetic tests without starting the watcher.
if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then main "$@"; fi
