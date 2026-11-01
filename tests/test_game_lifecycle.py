"""Exercise extracted lifecycle helpers with fake /proc; never run the launcher."""
from pathlib import Path
import os
import shlex
import shutil
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]
TEXT = (ROOT / 'sdcard/ports/mm6/scripts/run-game.sh').read_text(encoding='utf-8')
HELPERS = TEXT[TEXT.index('game_process_snapshot() {'):TEXT.index('write_game_identity() {')]
BASH = (r'C:\Program Files\Git\bin\bash.exe' if os.name == 'nt'
        and Path(r'C:\Program Files\Git\bin\bash.exe').is_file() else shutil.which('bash'))


def stat_line(pid=12345, comm='MM6.exe', state='S', pgid=900, sid=900, start=777):
    # /proc stat: state is field 3, starttime field 22.
    fields = [state, '1', str(pgid), str(sid)] + ['0'] * 15 + [str(start)]
    return f'{pid} ({comm}) ' + ' '.join(fields)


class LifecycleStaticTests(unittest.TestCase):
    def test_monitor_uses_identity_and_state_not_kill_zero(self):
        monitor = TEXT[TEXT.index('  started=$(date +%s)'):]
        self.assertIn('while game_leader_running;', monitor)
        self.assertNotIn('while kill -0', monitor)
        self.assertIn('game_abnormal_end', monitor)
        self.assertIn('exit 1', monitor)
        self.assertIn('select_session_game && break', TEXT)
        self.assertNotIn('pgrep -x "MM6.exe" 2>/dev/null | head', TEXT)

    def test_helpers_do_not_signal_or_run_runtime(self):
        for forbidden in ('kill ', 'wineserver', 'MM6_BOX', 'eval ', 'source '):
            self.assertNotIn(forbidden, HELPERS)
        self.assertIn('game_leader_running || return 1', TEXT[TEXT.index('write_game_identity() {'):TEXT.index('cleanup_game() {')])

    def test_video_enabled_launch_contract(self):
        text = (ROOT / 'sdcard/ports/mm6/scripts/run-game.sh').read_text(encoding='utf-8')
        self.assertNotIn('-nomovie', text)
        self.assertIn('"C:\\MM6\\MM6.exe" &', text)
        self.assertIn('video_assets', text)


@unittest.skipUnless(BASH, 'Bash unavailable')
class LifecycleSyntheticTests(unittest.TestCase):
    def shell(self, body, fixture=None):
        fixture = stat_line() if fixture is None else fixture
        setup = '\n'.join([
            'set -eu', HELPERS,
            'mm6_pid=12345; mm6_start=777; mm6_pgid=900; mm6_sid=900; explorer_pid=900',
            'fixture=' + shlex.quote(fixture),
            'cat() { printf "%s\\n" "$fixture"; }',
        ])
        result = subprocess.run([BASH, '--noprofile', '--norc', '-c', setup + '\n' + body],
                                cwd=ROOT, capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_live_sleeping_running_stopped_leader_is_not_killed(self):
        for state in ('S', 'R', 'D', 'T', 't', 'I'):
            with self.subTest(state=state):
                self.shell('game_leader_running; [[ -z "$game_end_reason" ]]', stat_line(state=state))

    def test_zombie_and_dead_leader_end_monitor_even_with_live_workers(self):
        for state in ('Z', 'X', 'x'):
            with self.subTest(state=state):
                self.shell('''
# Old kill -0 would succeed; monitoring must not call it.
kill() { echo forbidden >&2; exit 99; }
if game_leader_running; then exit 1; fi
[[ "$game_end_reason" == leader_dead ]]
''', stat_line(state=state))

    def test_pid_reuse_group_session_and_name_changes_are_not_adopted(self):
        for fixture in (stat_line(start=778), stat_line(pgid=901),
                        stat_line(sid=901), stat_line(comm='other.exe')):
            self.shell('if game_leader_running; then exit 1; fi; [[ "$game_end_reason" == identity_changed ]]', fixture)

    def test_gone_process(self):
        self.shell('''
mm6_pid=999999999
cat() { return 1; }
if game_leader_running; then exit 1; fi
[[ "$game_end_reason" == process_gone ]]
''')

    def test_unreadable_existing_process_is_not_reported_as_gone(self):
        self.shell('''
mm6_pid=$$
cat() { return 1; }
if game_leader_running; then exit 1; fi
[[ "$game_end_reason" == identity_unreadable ]]
''')

    def test_malformed_or_truncated_stat_is_rejected(self):
        for fixture in ('bad data', '12345 (MM6.exe) S 1', stat_line(start='not-a-number')):
            self.shell('if game_process_snapshot 12345; then exit 1; fi', fixture)

    def test_comm_parentheses_and_pid_validation(self):
        self.shell('''
game_process_snapshot 12345
[[ "$proc_comm" == 'MM6 ) with (spaces)' && "$proc_start" == 777 ]]
if game_process_snapshot '12345;echo unsafe'; then exit 1; fi
if game_process_snapshot 1; then exit 1; fi
''', stat_line(comm='MM6 ) with (spaces)'))

    def test_dead_leader_monitor_enters_cleanup_and_preserves_failure(self):
        # Execute only the monitor snippet, never the launcher/staging/runtime.
        monitor = TEXT[TEXT.index('  started=$(date +%s)'):TEXT.index('\nelse\n  echo "MM6 child PID not found;')]
        script = '\n'.join([
            'set -eu', HELPERS,
            'mm6_pid=12345; mm6_start=777; mm6_pgid=900; mm6_sid=900',
            'fixture=' + shlex.quote(stat_line(state='Z')),
            'cat() { printf "%s\\n" "$fixture"; }',
            'mm6_event() { printf "EVENT:%s\\n" "$*"; }',
            # A fake trap records entry/status without any cleanup side effects.
            "trap 'rc=$?; echo CLEANUP:$rc' EXIT",
            monitor,
        ])
        result = subprocess.run([BASH, '-c', script], cwd=ROOT,
                                capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn('reason=leader_dead', result.stdout)
        self.assertIn('game_abnormal_end reason=leader_dead state=Z', result.stdout)
        self.assertIn('CLEANUP:1', result.stdout)

    def test_candidate_selection_excludes_other_sessions_and_handles_dead_leader(self):
        first = stat_line(pid=111, pgid=800, sid=800)
        second = stat_line(pid=222, state='Z')
        self.shell('''
pgrep() { printf '111\\n222\\n'; }
cat() {
  case "$1" in
    /proc/111/stat) printf '%s\\n' FIRST ;;
    /proc/222/stat) printf '%s\\n' SECOND ;;
    *) return 1 ;;
  esac
}
select_session_game
[[ "$mm6_pid" == 222 && "$mm6_start" == 777 ]]
if game_leader_running; then exit 1; fi
[[ "$game_end_reason" == leader_dead ]]
'''.replace('FIRST', shlex.quote(first)).replace('SECOND', shlex.quote(second)))


if __name__ == '__main__':
    unittest.main()
