"""Synthetic watcher helper tests: no launcher, game, console or real debugger."""
from pathlib import Path
import os
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = "sdcard/ports/mm6/scripts/freeze-watch.sh"
SOURCE = (ROOT / SCRIPT).read_text(encoding="utf-8")
# Windows' System32/bash.exe can be an unconfigured WSL shim. Prefer the
# installed Git Bash there; callers may explicitly select another Bash.
GIT_BASH = Path("C:/Program Files/Git/bin/bash.exe")
BASH = os.environ.get("MM6_TEST_BASH") or (
    str(GIT_BASH) if os.name == "nt" and GIT_BASH.is_file() else shutil.which("bash")
)


class FreezeWatchStaticTests(unittest.TestCase):
    def test_passive_and_private_defaults(self):
        self.assertIn('${MM6_WATCH_GDB:-0}', SOURCE)
        for forbidden in ("kill -CONT", "ffmpeg", "pgrep", "XAUTHORITY", "/environ", "bt full", "rm -rf"):
            self.assertNotIn(forbidden, SOURCE)
        self.assertIn("set print frame-arguments none", SOURCE)
        self.assertIn("umask 077", SOURCE)
        self.assertEqual(SOURCE.count('"/proc/$PID/maps"'), 1)
        loop = SOURCE[SOURCE.index("  while identity_matches;"):]
        self.assertNotIn("/maps", loop)
        self.assertIn("progress_stamp", loop)

    def test_attach_identity_and_status(self):
        attach = SOURCE[SOURCE.index("bt_dump() {"):SOURCE.index("dump_state() {")]
        self.assertLess(attach.index("identity_matches ||"), attach.index("timeout --signal"))
        self.assertIn("rc=${PIPESTATUS[0]}", attach)
        self.assertIn("result=attach-error", attach)
        self.assertIn("-nx -nh", attach)
        self.assertIn("PID=${1:?game pid required}", SOURCE)
        self.assertIn("STARTTIME=$(starttime_of", SOURCE)

    def test_bounded_outputs(self):
        self.assertEqual(SOURCE.count("head -c 1048576"), 3)
        self.assertIn("count > 2", SOURCE)
        self.assertIn("2097152", SOURCE)
        self.assertIn("checked_logs || return 1", SOURCE)
        self.assertIn("checked_root || return 1", SOURCE)
        self.assertIn("Legacy flat dumps", SOURCE)


@unittest.skipUnless(BASH, "Bash is unavailable")
class FreezeWatchSyntheticTests(unittest.TestCase):
    def shell(self, body):
        # All mutations stay in an isolated, known test directory. Sourcing only
        # defines helpers. GDB/timeout are shell stubs, never external programs.
        scratch = ROOT / ".temp"
        scratch.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="freeze-watch-test-", dir=scratch) as folder:
            relative = Path(folder).relative_to(ROOT).as_posix()
            setup = f'''
source {SCRIPT}
set -e
PORT=$(realpath '{relative}')
DUMP="$PORT/freeze-dumps"
LOG="$PORT/freeze-watch.log"
mkdir "$DUMP"
PID=12345
STARTTIME=777
sequence=0
: > "$LOG"
'''
            env = os.environ.copy()
            env.pop("MM6_WATCH_GDB", None)
            result = subprocess.run([BASH, "-c", setup + body],
                                    cwd=ROOT, capture_output=True, text=True,
                                    env=env, timeout=30)
            if result.returncode == 77:
                self.skipTest("Host Bash does not create real symbolic links")
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            return result.stdout

    def test_bash_syntax(self):
        result = subprocess.run([BASH, "-n", SCRIPT], cwd=ROOT,
                                capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_audio_profiles(self):
        text = self.shell('''
MM6_AUDIO_MODE=disabled audio_expectations
MM6_AUDIO_MODE=alsa audio_expectations
MM6_AUDIO_MODE=alsa_safe audio_expectations
MM6_AUDIO_MODE=invalid audio_expectations
''')
        self.assertIn("builtin-dsound,no-Wine-audio-drivers", text)
        self.assertIn("WineALSA,legacy-ARMHF-libasound", text)
        self.assertIn("profile=unknown", text)

    def test_default_and_changed_identity_never_attach(self):
        self.shell('''
gdb() { echo UNEXPECTED > "$PORT/attached"; }
timeout() { echo UNEXPECTED > "$PORT/attached"; }
starttime_of() { echo 778; }
bt_dump "$DUMP/default.bt"
MM6_WATCH_GDB=1 bt_dump "$DUMP/reused.bt"
[[ ! -e "$PORT/attached" && ! -e "$DUMP/default.bt" && ! -e "$DUMP/reused.bt" ]]
grep -q 'passive mode' "$LOG"
grep -q 'identity changed' "$LOG"
''')

    def test_ptrace_error_with_zero_exit_is_not_success(self):
        self.shell('''
gdb() { :; }
timeout() { echo 'ptrace: Operation not permitted.'; return 0; }
starttime_of() { echo 777; }
MM6_WATCH_GDB=1 bt_dump "$DUMP/game.bt"
grep -q 'ptrace: Operation not permitted' "$DUMP/game.bt"
grep -q 'rc=0 result=attach-error' "$LOG"
''')

    def test_nonzero_debugger_exit_is_preserved(self):
        # bt_dump runs in a conditional to permit its deliberately failing fake
        # timeout under the test harness's errexit (production has no errexit).
        self.shell('''
gdb() { :; }
timeout() { echo 'synthetic timeout'; return 124; }
starttime_of() { echo 777; }
if MM6_WATCH_GDB=1 bt_dump "$DUMP/game.bt"; then :; fi
grep -q 'rc=124 result=command-error' "$LOG"
''')

    def test_identity_parser_comm_with_parentheses(self):
        self.shell('''
cat() { printf '123 (name ) with spaces) S 0 0 0 0 0 0 0 0 0 0 11 12 0 0 0 0 0 0 777 0\\n'; }
[[ "$(starttime_of 123)" == 777 ]]
if starttime_of '123;echo unsafe'; then exit 1; fi
''')

    def test_rotation_and_three_bundle_retention(self):
        self.shell('''
head -c 2097152 /dev/zero > "$LOG"
log rotated
[[ $(stat -c %s "$LOG.1") == 2097152 ]]
[[ $(stat -c %s "$LOG") -lt 4096 ]]
starttime_of() { echo 777; }
snapshot_proc() { head -c 2097152 /dev/zero; }
# Old flat files are deliberately preserved as historical evidence.
printf legacy > "$DUMP/freeze-20200101-000000.txt"
for n in 1 2 3 4 5; do dump_state synthetic; done
count=0
for dir in "$DUMP"/freeze-*-*-*-*; do
  [[ -d "$dir" ]] || continue
  count=$((count + 1))
  [[ $(stat -c %s "$dir/snapshot.txt") == 1048576 ]]
  [[ ! -e "$dir/game.bt" ]]
done
[[ $count == 3 ]]
[[ $(cat "$DUMP/freeze-20200101-000000.txt") == legacy ]]
''')

    def test_unexpected_bundle_content_blocks_pruning(self):
        self.shell('''
for n in 1 2 3; do mkdir "$DUMP/freeze-20200101-00000$n-1-1"; done
printf preserve > "$DUMP/freeze-20200101-000001-1-1/unexpected"
if prune_bundles; then exit 1; fi
[[ -f "$DUMP/freeze-20200101-000001-1-1/unexpected" ]]
''')

    def test_symlink_root_and_log_fail_closed(self):
        self.shell('''
mkdir "$PORT/elsewhere"
DUMP="$PORT/link"
ln -s "$PORT/elsewhere" "$DUMP"
[[ -L "$DUMP" ]] || exit 77
if checked_root; then exit 1; fi
DUMP="$PORT/freeze-dumps"
printf preserve > "$PORT/elsewhere/target"
LOG="$PORT/linked.log"
ln -s "$PORT/elsewhere/target" "$LOG"
if log forbidden; then exit 1; fi
[[ $(cat "$PORT/elsewhere/target") == preserve ]]
''')

    def test_progress_metadata_only_and_missing_is_not_stall(self):
        self.shell('''
MM6_WORK="$PORT/work"
mkdir -p "$MM6_WORK/game"
if progress_stamp; then exit 1; fi
printf '{}\\n' > "$MM6_WORK/game/pd2-present.jsonl"
a=$(progress_stamp)
printf '{}\\n' >> "$MM6_WORK/game/pd2-present.jsonl"
b=$(progress_stamp)
[[ -n "$a" && "$a" != "$b" ]]
''')


if __name__ == "__main__":
    unittest.main()
