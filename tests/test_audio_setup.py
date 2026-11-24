"""Offline audio setup contracts; never execute the launcher or Wine/Box86."""
from pathlib import Path
import os
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "sdcard/ports/mm6/scripts/run-game.sh"
TEXT = SCRIPT.read_text(encoding="utf-8")
BASH = (r"C:\Program Files\Git\bin\bash.exe" if os.name == "nt"
        and Path(r"C:\Program Files\Git\bin\bash.exe").is_file()
        else shutil.which("bash"))


class AudioSetupTests(unittest.TestCase):
    def test_mode_validation_precedes_work(self):
        validation = TEXT.index('case "$MM6_AUDIO_MODE" in')
        self.assertLess(validation, TEXT.index('exec >>'))
        self.assertLess(validation, TEXT.index('rm -rf'))
        self.assertIn('alsa)', TEXT[:TEXT.index('ulimit -c')])

    def test_audio_on_keeps_baseline_dynarec_profile(self):
        # Audio ON keeps the exact validated baseline dynarec profile.
        # Strongmem=2 + bigblock=1 caused 2 FPS lock starvation on Cortex-A35.
        self.assertIn('export BOX86_DYNAREC_STRONGMEM=0', TEXT)
        self.assertIn('export BOX86_DYNAREC_BIGBLOCK=2', TEXT)
        self.assertIn('export BOX86_X11THREADS=1', TEXT)
        self.assertNotIn('BOX86_DYNAREC_STRONGMEM=2', TEXT)
        self.assertNotIn('BOX86_DYNAREC_BIGBLOCK=1', TEXT)
        self.assertNotIn('BOX86_DYNAREC_BIGBLOCK=0', TEXT)

    @unittest.skipUnless(BASH, "Bash unavailable")
    def test_mode_validation_synthetic(self):
        # Execute ONLY the initial validation snippet, not the real launcher.
        prefix = TEXT[:TEXT.index('ulimit -c')]
        for selection, accepted in [(None, True), ('alsa', True), ('disabled', False),
                                    ('alsa_safe', False), ('', False), ('pulse', False), ('ALSA', False)]:
            env = dict(os.environ)
            env.pop('MM6_AUDIO_MODE', None)
            if selection is not None:
                env['MM6_AUDIO_MODE'] = selection
            result = subprocess.run([BASH, '--noprofile', '--norc', '-c', prefix],
                                    stdin=subprocess.DEVNULL,
                                    env=env, capture_output=True, text=True, timeout=5)
            if "couldn't create signal pipe" in result.stderr:
                self.skipTest("Bash cannot create its signal pipe in this sandbox")
            self.assertEqual(result.returncode == 0, accepted,
                             (selection, result.stderr))

    @unittest.skipUnless(BASH, "Bash unavailable")
    def test_verified_route_and_fallback_use_matching_box_environment(self):
        helper = TEXT[TEXT.index('audio_route=legacy_alsa'):TEXT.index('\nwine_started=0')]
        body = r'''
set -eu
mm6_event() { event=$1; }
python3() { printf '%s\n' "$fake_output"; }
MM6_PORT=/mm6
MM6_WORK=$1
MM6_NATIVE_LIBS=/native
select_route() {
''' + helper + r'''
}
fake_output=$'ready\n/usr/lib32/alsa-lib\n/run/user/1000/pulse/native'
select_route
[[ "$event" == 'audio_firmware_probe status=probe_failed route=legacy_alsa' ]]
[[ " ${box_env[*]} " == *" LD_LIBRARY_PATH=/mm6/compat/alsa-legacy-armhf:/native "* ]]
printf 'fixture' > "$MM6_WORK/alsa-pulse-verified.conf"
select_route
[[ "$event" == 'audio_firmware_probe status=ready route=firmware_pulse' ]]
[[ " ${box_env[*]} " == *" ALSA_PLUGIN_DIR=/usr/lib32/alsa-lib PULSE_SERVER=unix:/run/user/1000/pulse/native "* ]]
[[ " ${box_env[*]} " == *" LD_LIBRARY_PATH=/native "* ]]
fake_output=probe_timeout
select_route
[[ "$event" == 'audio_firmware_probe status=probe_timeout route=legacy_alsa' ]]
[[ " ${box_env[*]} " == *" -u ALSA_PLUGIN_DIR -u PULSE_SERVER ALSA_CONFIG_PATH=/mm6/asound.conf "* ]]
'''
        with tempfile.TemporaryDirectory(prefix='audio-route-', dir=ROOT / '.temp') as directory:
            relative = Path(directory).relative_to(ROOT).as_posix()
            result = subprocess.run([BASH, '-c', body, '_', relative], stdin=subprocess.DEVNULL,
                                    cwd=ROOT, capture_output=True, text=True, timeout=10)
            self.assertEqual(result.returncode, 0, result.stderr)

    @unittest.skipUnless(BASH, "Bash unavailable")
    def test_registry_parser_synthetic(self):
        helper = TEXT[TEXT.index('verify_registry_value() {'):TEXT.index("\nverify_registry_value 'HKCU")]
        scratch = ROOT / '.temp'
        with tempfile.TemporaryDirectory(prefix='registry-test-', dir=scratch) as directory:
            relative = Path(directory).relative_to(ROOT).as_posix()
            # timeout is a shell stub: absolutely no Wine/Box86 invocation.
            body = r'''
set -eu
box_env=(env); MM6_BOX=NEVER_EXECUTE; MM6_WINE=NEVER_EXECUTE
# Git Bash cannot set RLIMIT_FSIZE; validate the request without a real runtime.
ulimit() { [[ "$*" == '-f 8' ]]; }
mm6_event() { :; }
timeout() { printf '%s\n' "$FAKE_QUERY"; return "${FAKE_RC:-0}"; }
FAKE_QUERY='    dsound    REG_SZ    native'
verify_registry_value key dsound REG_SZ native
if verify_registry_value key dsound REG_SZ builtin; then exit 1; fi
FAKE_QUERY='    dsoal-aldrv    REG_SZ'
verify_registry_value key dsoal-aldrv REG_SZ ''
FAKE_QUERY='    soundflag    REG_DWORD    0x00000009'
verify_registry_value key soundflag REG_DWORD 0x00000009
FAKE_QUERY='missing'
if verify_registry_value key soundflag REG_DWORD 0x00000009; then exit 1; fi
FAKE_RC=1
if verify_registry_value key soundflag REG_DWORD 0x00000009; then exit 1; fi
'''
            command = helper + f'\nMM6_WORK="{relative}"\n' + body
            result = subprocess.run([BASH, '-c', command], stdin=subprocess.DEVNULL, cwd=ROOT,
                                    capture_output=True, text=True, timeout=10)
            self.assertEqual(result.returncode, 0, result.stderr)

    @unittest.skipUnless(BASH, "Bash unavailable")
    def test_cleanup_does_not_touch_mixer(self):
        helper = TEXT[TEXT.index('cleanup_game() {'):TEXT.index('\ntrap cleanup_game EXIT')]
        for action, expected in [('exit 7', 7), ('kill -TERM $$', 143)]:
            # Only isolated cleanup function with every external effect stubbed.
            body = f'''
set -u
wine_started=0
MM6_KILL_PID_FILE=unused; MM6_GAME_STAGE=unused; MM6_WORK=unused
mm6_event() {{ :; }}
rm() {{ :; }}
stop_child() {{ :; }}
amixer() {{ printf MIXER_WRITE; }}
trap cleanup_game EXIT
trap 'exit 143' TERM
{action}
'''
            result = subprocess.run([BASH, '-c', helper + body], stdin=subprocess.DEVNULL,
                                    capture_output=True, text=True, timeout=10)
            self.assertEqual(result.returncode, expected, result.stderr)
            self.assertNotIn('MIXER_WRITE', result.stdout)

    def test_hashes_follow_staging(self):
        self.assertIn('staged_sha256', TEXT)
        marker = TEXT.index('staged_sha256')
        for name in ('ddraw.dll', 'ddraw.ini', 'dsound.dll', 'dsoal-aldrv.dll'):
            copy = TEXT.index('"$MM6_GAME_STAGE/' + name + '" || exit 1')
            self.assertLess(copy, marker, name)
        self.assertIn('sha256sum "$MM6_GAME_STAGE/', TEXT)
        self.assertNotIn('md5sum', TEXT)

    def test_checked_profile_and_verification_precede_ready(self):
        start = TEXT.index('audio_registry=')
        ready = TEXT.index('registry_ready', start)
        section = TEXT[start:ready]
        self.assertIn('settings-audio-on.reg', section)
        self.assertNotIn('settings-audio-off.reg', section)
        self.assertIn('[[ -s "$audio_registry"', section)
        self.assertIn('regedit.exe /s "$registry_file" || registry_failed', section)
        for name in ('Audio', 'dsound', 'dsoal-aldrv'):
            self.assertRegex(section, r'verify_registry_value[^\n]*\b' + name + r'\b[^\n]*\|\| registry_failed')
        self.assertIn('registry_game_settings_imported', TEXT)
        self.assertIn('timeout -k 2s 15s', section)
        self.assertIn('ulimit -f 8', section)
        self.assertNotIn('query "$key" /s', section)
        self.assertLess(ready, TEXT.index('mm6_event "game_launch'))

    def test_no_mixer_writes_and_early_cleanup(self):
        self.assertLess(TEXT.index('trap cleanup_game EXIT'), TEXT.index('# Start gptokeyb'))
        self.assertNotIn('amixer', TEXT)
        self.assertIn('if [[ "$wine_started" == 1 ]]; then', TEXT)
        self.assertNotIn('killall', TEXT)
        self.assertNotIn('pkill', TEXT)

    def test_prefix_init_contract(self):
        text = SCRIPT.read_text(encoding="utf-8")
        self.assertIn('wineboot --init', text)
        self.assertIn('.initialized', text)
        self.assertIn('timeout -k 5s 120s', text)
        self.assertIn('wine_prefix_init_start', text)
        self.assertIn('wine_prefix_init_done', text)
        self.assertLess(text.index('wineboot --init'), text.index('regedit.exe /s "$registry_file"'))


if __name__ == '__main__':
    unittest.main()
