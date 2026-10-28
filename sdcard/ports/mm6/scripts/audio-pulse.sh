#!/bin/bash
# Private native-arm64 PulseAudio. Source from run-game.sh; --probe tests only
# server/PCM plumbing, never Wine or the game. No system daemon/install changes.
MM6_PULSE_SHA=fe591c5f6948de976749353e40ec146cbda0576023f5e27d04f942b28f22c91f
pulse_pid=
pulse_run=

mm6_pulse_client() {
  env -u LD_PRELOAD -u ALSA_CONFIG_PATH LD_LIBRARY_PATH="$pulse_libs" \
    "$pulse_root/usr/bin/pactl" --server="$PULSE_SERVER" "$@"
}

mm6_pulse_stop() {
  if [[ -n "${pulse_pid:-}" ]]; then
    kill -TERM "$pulse_pid" 2>/dev/null || true
    wait "$pulse_pid" 2>/dev/null || true
    pulse_pid=
  fi
  # The server is session-private; never use pulseaudio -k / killall.
  if [[ -n "${pulse_run:-}" && "$pulse_run" == /tmp/mm6-pulse.* ]]; then
    rm -f "$pulse_run/native" "$pulse_run/server.pa" "$pulse_run/client.conf"
    rmdir "$pulse_run" 2>/dev/null || true
    pulse_run=
  fi
}

mm6_pulse_start() {
  local archive="$MM6_PORT/runtime/pulseaudio-17-arm64.tar.gz" stage i
  [[ "$(uname -m)" == aarch64 ]] || { echo '[MM6] Pulse runtime requires aarch64'; return 1; }
  mkdir -p "$MM6_STATE" || return 1
  pulse_root="$MM6_STATE/pulseaudio-${MM6_PULSE_SHA:0:12}"
  if [[ ! -f "$pulse_root/.complete" ]]; then
    echo "$MM6_PULSE_SHA  $archive" | sha256sum -c - || return 1
    stage=$(mktemp -d "$MM6_STATE/pulse-unpack.XXXXXXXX") || return 1
    tar -xzf "$archive" -C "$stage" || return 1
    touch "$stage/.complete"
    # A partial/parallel install must not be silently reused.
    [[ ! -e "$pulse_root" ]] || { echo "[MM6] Incomplete/conflicting runtime: $pulse_root"; return 1; }
    mv "$stage" "$pulse_root" || return 1
  fi
  pulse_modules="$pulse_root/usr/lib/pulse-17.0+dfsg1/modules"
  pulse_libs="$pulse_root/usr/lib/aarch64-linux-gnu/pulseaudio:$pulse_root/usr/lib/aarch64-linux-gnu:$pulse_modules:/usr/lib/aarch64-linux-gnu:/lib/aarch64-linux-gnu"
  pulse_run=$(mktemp -d /tmp/mm6-pulse.XXXXXXXX) || return 1
  chmod 700 "$pulse_run"
  export PULSE_SERVER="unix:$pulse_run/native"
  export PULSE_CLIENTCONFIG="$pulse_run/client.conf"
  export PULSE_RUNTIME_PATH="$pulse_run"
  export PULSE_STATE_PATH="$MM6_STATE/pulse-state"
  mkdir -p "$PULSE_STATE_PATH" || return 1
  cat > "$PULSE_CLIENTCONFIG" <<EOF
autospawn = no
enable-shm = no
default-server = $PULSE_SERVER
EOF
  cat > "$pulse_run/server.pa" <<EOF
.fail
# Native ALSA default shares the console's existing dmix with EmulationStation.
# Never steal the hw PCM: EmulationStation keeps it open even outside the game.
load-module module-alsa-sink sink_name=mm6 device=default rate=44100 channels=2 format=s16le tsched=0 mmap=0 fragments=4 fragment_size=4096
set-default-sink mm6
load-module module-native-protocol-unix socket=$pulse_run/native auth-anonymous=1 auth-cookie-enabled=0
EOF
  [[ ! -f "$MM6_PORT/pulse.log" ]] || mv -f "$MM6_PORT/pulse.log" "$MM6_PORT/pulse.log.old"
  echo "[MM6] audio=private-pulse runtime=$pulse_root socket=$PULSE_SERVER shm=disabled device=native-alsa-default"
  # Do not inherit the Wine armhf libraries, legacy ALSA config or any shim.
  env -u LD_PRELOAD ALSA_CONFIG_PATH=/usr/share/alsa/alsa.conf LD_LIBRARY_PATH="$pulse_libs" \
    "$pulse_root/usr/bin/pulseaudio" --daemonize=no --use-pid-file=no \
    --exit-idle-time=-1 --disallow-exit --disable-shm=yes --enable-memfd=no \
    --realtime=no --high-priority=no --resample-method=trivial --log-time=yes \
    --dl-search-path="$pulse_modules" --log-level=notice \
    --log-target="file:$MM6_PORT/pulse.log" -n -F "$pulse_run/server.pa" &
  pulse_pid=$!
  for ((i=0; i<50; i++)); do
    kill -0 "$pulse_pid" 2>/dev/null || break
    if [[ -S "$pulse_run/native" ]] && mm6_pulse_client info > "$pulse_run/info" 2>&1; then
      cat "$pulse_run/info"
      rm -f "$pulse_run/info"
      mm6_pulse_client list short sinks
      return 0
    fi
    sleep 0.1
  done
  echo '[MM6] Private audio server failed; refusing silent/ALSA fallback. See pulse.log'
  tail -30 "$MM6_PORT/pulse.log" 2>/dev/null || true
  rm -f "$pulse_run/info"
  mm6_pulse_stop
  return 1
}

if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
  set -u
  [[ "${1:-}" == --probe ]] || { echo 'usage: audio-pulse.sh --probe'; exit 2; }
  MM6_PORT=${MM6_PORT:-$(cd -- "$(dirname -- "$0")/.." && pwd -P)}
  MM6_STATE=${MM6_STATE:-$HOME/.local/share/mm6-r36s}
  trap mm6_pulse_stop EXIT
  trap 'exit 130' INT
  trap 'exit 143' TERM
  mm6_pulse_start || exit 1
  echo '[MM6] Native audio plumbing probe passed; no Wine/game launched'
fi
