#!/bin/bash
# Device-only native server tests. NEVER launches Wine/MM6 or plays a sample.
set -eu
PORT=$(cd -- "$(dirname -- "$0")/../.." && pwd -P)
export MM6_PORT="$PORT"
export MM6_STATE="${MM6_STATE:-$HOME/.local/share/mm6-r36s}"
if pgrep -x MM6.exe >/dev/null || pgrep -f '^bash .*/scripts/run-game[.]sh' >/dev/null; then
  echo 'Stop the port before running native audio tests' >&2
  exit 1
fi
source "$PORT/scripts/audio-pulse.sh"
trap mm6_pulse_stop EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

mm6_pulse_start
pid=$pulse_pid
mm6_pulse_stop
[[ -z "$pulse_pid" && -z "$pulse_run" ]]
if kill -0 "$pid" 2>/dev/null; then
  echo 'FAIL: server leaked after normal stop' >&2
  exit 1
fi
echo 'PASS: server readiness and normal cleanup'

# A socket without a working protocol client is NOT readiness.
mm6_pulse_client() { return 1; }
if mm6_pulse_start; then
  echo 'FAIL: accepted unresponsive protocol client' >&2
  exit 1
fi
[[ -z "$pulse_pid" && -z "$pulse_run" ]]
echo 'PASS: readiness failure rejected and server cleaned up'
echo 'Native plumbing only; Wine routing/gameplay still require user testing'
