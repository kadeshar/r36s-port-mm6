#!/bin/bash
# MM6 freeze diagnostics. Started by run-game.sh inside the port mount namespace.
#
# usage: freeze-watch.sh <game-pid>
#
# Writes $MM6_PORT/freeze-watch.log (one compact line per sample) and, when the
# game stops using CPU or $MM6_PORT/.freeze-trigger appears, writes a full
# snapshot (thread states, thread syscalls, gdb backtraces of game+compositor,
# screenshot, dmesg) into $MM6_PORT/freeze-dumps/.
#
# Manual use while the game is frozen:
#   touch /roms2/ports/mm6/.freeze-trigger
#   then read the newest /roms2/ports/mm6/freeze-dumps/*.

set -u
PORT=${MM6_PORT:?MM6_PORT not set}
PID=${1:?game pid required}
LOG="$PORT/freeze-watch.log"
DUMP="$PORT/freeze-dumps"
TRIG="$PORT/.freeze-trigger"
INTERVAL=${MM6_WATCH_INTERVAL:-3}
GRAB_EVERY=${MM6_WATCH_GRAB_EVERY:-5}   # samples between frame hashes
STALL_SAMPLES=${MM6_WATCH_STALL_SAMPLES:-12}
# A box86-internal deadlock can leave the game at ~2-10% CPU instead of 0.
# Also dump when the screen hash has not changed for a long time AND the game
# is nearly idle (e.g. frozen on the loading screen with a live audio thread).
STALL_LOWCPU_TICKS=${MM6_WATCH_LOWCPU_TICKS:-150}   # jiffies per sample (3s => 0.5 core)
STALL_FRAME_SAMPLES=${MM6_WATCH_FRAME_SAMPLES:-8}   # x GRAB_EVERY samples (8*5*3s = 120s)
# A post-assertion exception loop can consume a full core with no new frames.
# One conservative dump also covers that case; an idle menu can false-positive.
STALL_BUSY_FRAME_SAMPLES=${MM6_WATCH_BUSY_FRAME_SAMPLES:-24} # ~6 minutes

mkdir -p "$DUMP"
: > "$LOG"
rm -f "$TRIG"

log() { printf '[%s] %s\n' "$(date +%H:%M:%S)" "$*" >> "$LOG"; }

trim_log() {
  local size
  size=$(stat -c %s "$LOG" 2>/dev/null || echo 0)
  if (( size > 2097152 )); then
    tail -c 1000000 "$LOG" > "$LOG.tmp" 2>/dev/null && mv "$LOG.tmp" "$LOG"
  fi
}

# total utime+stime jiffies of <pid>, all threads
ticks_of() {
  local pid=$1 sum=0 f
  for f in /proc/$pid/task/*/stat; do
    [[ -r "$f" ]] || continue
    local data rest
    data=$(<"$f") || continue
    rest=${data##*) }
    set -- $rest
    sum=$(( sum + ${12} + ${13} ))
  done
  echo "$sum"
}

frame_hash() {
  local f="$DUMP/.frame.$$.raw" h
  rm -f "$f"
  timeout 15 ffmpeg -nostdin -loglevel quiet -f x11grab -video_size 640x480 \
    -i "${DISPLAY:-:0}.0" -frames:v 1 -y -f rawvideo -pix_fmt gray "$f" >/dev/null 2>&1
  if [[ -s "$f" ]] && (( $(stat -c %s "$f") >= 300000 )); then
    h=$(md5sum "$f" | cut -c1-12)
  else
    h=ERR
  fi
  rm -f "$f"
  echo "$h"
}

snapshot_proc() { # $1 pid $2 label
  local pid=$1 label=$2 t
  echo "--- [$label] pid=$pid"
  echo "--- ps -T --sort=-pcpu"
  ps -T -p "$pid" -o pid,tid,stat,pcpu,time,wchan:28,comm --sort=-pcpu 2>&1
  echo "--- per-thread state/ticks/wchan/syscall"
  for t in /proc/$pid/task/*; do
    [[ -r "$t/stat" ]] || continue
    local tid=${t##*/} data rest wchan syscall
    data=$(<"$t/stat") || continue
    rest=${data##*) }
    set -- $rest
    wchan=$(cat "$t/wchan" 2>/dev/null) || wchan=?
    syscall=$(cat "$t/syscall" 2>/dev/null) || syscall=?
    printf 'tid=%-6s state=%s ticks=%s wchan=%s syscall=%s\n' \
      "$tid" "$1" "$(( ${12} + ${13} ))" "${wchan:-?}" "${syscall:-?}"
  done
  echo "--- /proc/$pid/status"
  cat "/proc/$pid/status" 2>&1
  echo "--- /proc/$pid/smaps_rollup"
  cat "/proc/$pid/smaps_rollup" 2>&1
  echo "--- loaded audio providers (winepulse expected, winealsa/shim NOT expected)"
  grep -Ei 'winepulse|winealsa|libpulse|libasound|libmm6_mutex|dsound|dsoal' "/proc/$pid/maps" 2>&1
  echo
}

bt_dump() { # $1 pid $2 target-file
  if command -v gdb >/dev/null 2>&1; then
    timeout --signal=KILL 60 gdb -p "$1" -batch \
      -ex 'set pagination off' \
      -ex 'thread apply all bt 20' > "$2" 2>&1
    local rc=$?
    kill -CONT "$1" 2>/dev/null || true
    log "gdb $1 rc=$rc -> $(basename "$2")"
  fi
}

dump_state() {
  local why=$1
  local tag out
  tag="$(date +%Y%m%d-%H%M%S)"
  out="$DUMP/freeze-$tag"
  log "DUMP reason=$why -> $(basename "$out").*"

  {
    echo "=== MM6 freeze dump"
    echo "reason:  $why"
    echo "time:    $(date)"
    echo "game:    $PID  weston: ${WESTON_PID:-?}  xwayland: ${XWAY_PID:-?}"
    echo "uptime:  $(cat /proc/uptime)"
    echo "loadavg: $(cat /proc/loadavg)"
    echo "display: ${DISPLAY:-unset}"
    echo
    snapshot_proc "$PID" game
    [[ -n "${WESTON_PID:-}" ]] && snapshot_proc "$WESTON_PID" weston
    [[ -n "${XWAY_PID:-}" ]] && snapshot_proc "$XWAY_PID" xwayland
    echo "--- meminfo"
    head -8 /proc/meminfo
    echo
    echo "--- ALSA PCM status (native server/system dmix)"
    for f in /proc/asound/card*/pcm*p/sub*/status; do
      echo "--- $f"; cat "$f" 2>/dev/null
    done
    echo "--- native PulseAudio log (tail)"
    tail -40 "$PORT/pulse.log" 2>/dev/null
    echo "--- dmesg (tail)"
    dmesg 2>/dev/null | tail -60
  } > "$out.txt" 2>&1

  timeout 25 ffmpeg -nostdin -loglevel quiet -f x11grab -video_size 640x480 \
    -i "${DISPLAY:-:0}.0" -frames:v 1 -y "$out.png" >/dev/null 2>&1 || \
    log "screenshot failed"

  chmod 644 "$out.txt" "$out.png" 2>/dev/null

  bt_dump "$PID" "$out.bt"
  [[ -n "${WESTON_PID:-}" ]] && bt_dump "$WESTON_PID" "$out.weston.bt"
  [[ -n "${XWAY_PID:-}" ]] && bt_dump "$XWAY_PID" "$out.xwayland.bt"

  tail -60 "$LOG" > "$DUMP/logtail-$tag.txt" 2>/dev/null
}

WESTON_PID=$(pgrep -f 'wp_weston' 2>/dev/null | head -1)
XWAY_PID=$(pgrep -f 'Xwayland' 2>/dev/null | head -1)
WESTON_PID=${WESTON_PID:-}
XWAY_PID=${XWAY_PID:-}

log "watchdog start game=$PID weston=${WESTON_PID:-?} xwayland=${XWAY_PID:-?} display=${DISPLAY:-none} xauth=${XAUTHORITY:-none}"

declare -A PREV_TICKS=()
prev_total=-1
prev_ws=-1
zero_streak=0
same_frame_streak=0
last_frame="none"
dumped=0
audio_seen=0
i=0

while kill -0 "$PID" 2>/dev/null; do
  i=$((i + 1))
  if (( audio_seen == 0 )) && grep -Eq 'winepulse[.]so|winealsa[.]so' "/proc/$PID/maps" 2>/dev/null; then
    audio_seen=1
    log "loaded audio providers (expected winepulse; no winealsa/shim):"
    grep -Ei 'winepulse|winealsa|libpulse|libasound|libmm6_mutex|dsound|dsoal' "/proc/$PID/maps" >> "$LOG" 2>/dev/null || true
  fi
  total=0
  nthreads=0
  line_top=""
  declare -A CUR_TICKS=()
  for t in /proc/$PID/task/*; do
    [[ -r "$t/stat" ]] || continue
    tid=${t##*/}
    stat=$(<"$t/stat") || continue
    rest=${stat##*) }
    set -- $rest
    ticks=$(( ${12} + ${13} ))
    state=$1
    CUR_TICKS[$tid]=$ticks
    total=$((total + ticks))
    nthreads=$((nthreads + 1))
    if [[ -n "${PREV_TICKS[$tid]:-}" ]]; then
      d=$((ticks - PREV_TICKS[$tid]))
      if (( d > 0 )); then
        if [[ -n "$line_top" ]]; then line_top+=","; fi
        line_top+="$tid:${state}:+$d"
      fi
    fi
  done
  PREV_TICKS=()
  for k in "${!CUR_TICKS[@]}"; do PREV_TICKS[$k]=${CUR_TICKS[$k]}; done

  if (( prev_total < 0 )); then delta=$total; else delta=$((total - prev_total)); fi
  prev_total=$total

  ws_delta="-"
  if [[ -n "${WESTON_PID:-}" ]]; then
    ws=$(ticks_of "$WESTON_PID")
    if (( prev_ws >= 0 )); then ws_delta="+$((ws - prev_ws))"; fi
    prev_ws=$ws
  fi

  rss=$(awk '/^VmRSS:/{print $2"kB"}' "/proc/$PID/status" 2>/dev/null)
  avail=$(awk '/^MemAvailable:/{print $2"kB"}' /proc/meminfo)
  load=$(cut -d' ' -f1 /proc/loadavg)

  if (( i % GRAB_EVERY == 0 )); then
    h=$(frame_hash)
    if [[ "$h" == ERR ]]; then
      same_frame_streak=0
      last_frame=ERR
    elif [[ "$h" == "$last_frame" ]]; then
      same_frame_streak=$((same_frame_streak + 1))
    else
      same_frame_streak=0
      last_frame=$h
    fi
  fi

  printf '[%s] t=%-4s cpu=+%-5s ws=%-6s thr=%-3s streak0=%-3s frame=%s same=%-3s rss=%s avail=%s load=%s %s\n' \
    "$(date +%H:%M:%S)" "$i" "$delta" "$ws_delta" "$nthreads" "$zero_streak" \
    "${last_frame:-?}" "$same_frame_streak" "${rss:-?}" "$avail" "$load" "$line_top" >> "$LOG"

  if (( delta == 0 )); then zero_streak=$((zero_streak + 1)); else zero_streak=0; fi

  if (( dumped == 0 && zero_streak >= STALL_SAMPLES )); then
    dumped=1
    dump_state "no-cpu-progress-${zero_streak}samples"
  fi

  if (( dumped == 0 && zero_streak < STALL_SAMPLES \
        && same_frame_streak >= STALL_FRAME_SAMPLES \
        && delta <= STALL_LOWCPU_TICKS )); then
    dumped=1
    dump_state "static-frame-${same_frame_streak}x${GRAB_EVERY}samples-lowcpu-${delta}ticks"
  fi

  if (( dumped == 0 && same_frame_streak >= STALL_BUSY_FRAME_SAMPLES )); then
    dumped=1
    dump_state "possible-static-frame-busyloop-${same_frame_streak}x${GRAB_EVERY}samples-${delta}ticks"
  fi

  if [[ -e "$TRIG" ]]; then
    rm -f "$TRIG"
    dumped=1
    dump_state "manual-trigger"
  fi

  trim_log
  sleep "$INTERVAL"
done

log "watchdog stop game=$PID (process gone)"
