"""Synthetic firmware fixtures; no real SDL, pactl, ARM helper or launcher."""
import importlib.util
import json
from pathlib import Path
import subprocess
import tempfile
from types import SimpleNamespace
import unittest

from test_audio_setup import BASH, ROOT

PAYLOAD = ROOT / 'sdcard/ports/mm6'
SPEC = importlib.util.spec_from_file_location('audio_probe', PAYLOAD / 'scripts/audio-probe.py')
AUDIO = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(AUDIO)


@unittest.skipUnless(BASH, 'Bash unavailable')
class DisplayProbeTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory(prefix='display-probe-', dir=ROOT / '.temp')
        self.addCleanup(scratch.cleanup)
        self.directory = Path(scratch.name)
        self.relative = self.directory.relative_to(ROOT).as_posix()

    def file(self, name, contents):
        path = self.directory / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(contents.encode('ascii'))
        return path

    def detect(self, override='', knulli='0', output='', rc='0'):
        body = r'''
set -u
source sdcard/ports/mm6/scripts/display-probe.sh
now_ms() { printf 100; }
export SDL_VIDEODRIVER=dummy
timeout() {
  [[ "$1 $2 $3" == '-k 1 2' && " $* " == *' SDL_KMSDRM_REQUIRE_DRM_MASTER=0 '* ]] || return 3
  if [[ "$knulli" == 1 ]]; then
    [[ " $* " == *' -u DISPLAY -u WAYLAND_DISPLAY SDL_VIDEODRIVER=kmsdrm '* ]] || return 3
  else
    [[ " $* " == *' -u SDL_VIDEODRIVER '* ]] || return 3
  fi
  printf '%s\n' "$probe_output"
  return "$probe_rc"
}
knulli=$3 probe_output=$4 probe_rc=$5
mm6_detect_display "$1" "$knulli" "$2" "$1/sys"
printf '%s %s %s %s' "$disp_src" "$disp_res" "$disp_probe" "$disp_probe_ms"
'''
        result = subprocess.run([BASH, '-c', body, '_', self.relative, override, knulli, output, rc],
                                cwd=ROOT, text=True, capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, '')
        return result.stdout

    def test_probe_all_firmware_but_override_wins(self):
        self.file('sdl_resolution.aarch64', '#!/bin/sh\n').chmod(0o755)
        for knulli in ('0', '1'):
            self.assertEqual(self.detect(knulli=knulli, output='Current Display Resolution: 1280 720'),
                             'portmaster 1280x720 ready 0')
        self.assertEqual(self.detect(override='800x600', rc='124'), 'override 800x600 override 0')

    def test_timeout_falls_back_to_connected_card0(self):
        self.file('sdl_resolution', '#!/bin/sh\n').chmod(0o755)
        self.file('sys/class/drm/card0-DSI-1/status', 'disconnected\n')
        self.file('sys/class/drm/card0-DSI-1/modes', '800x600\n')
        self.file('sys/class/drm/card0-HDMI-A-1/status', 'connected\n')
        self.file('sys/class/drm/card0-HDMI-A-1/modes', '0640x0480\n1024x768\n')
        self.file('sys/class/drm/card1-DSI-1/status', 'connected\n')
        self.file('sys/class/drm/card1-DSI-1/modes', '1280x720\n')
        self.assertEqual(self.detect(rc='124'), 'drm 1024x768 timeout 0')
        self.assertEqual(self.detect(output='shell metacharacters;foo'), 'drm 1024x768 invalid 0')

    def test_framebuffer_uses_visible_mode_never_virtual_size(self):
        self.file('sys/class/graphics/fb0/virtual_size', '640,960\n')
        self.assertEqual(self.detect(), 'default 640x480 missing 0')
        self.file('sys/class/graphics/fb0/modes', 'U:800x600p-60\n')
        self.assertEqual(self.detect(), 'fb 800x600 missing 0')
        self.file('sys/class/graphics/fb0/mode', 'U:640x480p-60\n')
        self.assertEqual(self.detect(), 'fb 640x480 missing 0')


class AudioFirmwareProbeTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory(prefix='audio-probe-', dir=ROOT / '.temp')
        self.addCleanup(scratch.cleanup)
        self.work = Path(scratch.name)
        self.plugin = self.work / 'plugin'
        self.plugin.mkdir()
        self.plugin_file = self.plugin / 'libasound_module_pcm_pulse.so'
        self.plugin_file.write_bytes(b'\x7fELF\x01\x01\x01' + b'\0' * 9 + b'\x03\x00\x28\x00')
        self.report = {'schema_version': 1, 'status': 'ready', 'default_rc': 0, 'plughw_rc': 0}
        self.calls = []
        self.timeout = False
        self.config = self.work / AUDIO.CONFIG_NAME

    def runner(self, command, *, env, stdout, stderr, timeout):
        self.calls.append(command[0])
        if command[0] == 'pactl':
            self.assertEqual(command, ['pactl', 'get-sink-mute', '@DEFAULT_SINK@'])
            self.assertNotIn('LD_LIBRARY_PATH', env)
            self.assertEqual(timeout, 0.8)
            output = b'Mute: no\n' if env['PULSE_SERVER'] == 'unix:/live/socket' else b''
            return SimpleNamespace(returncode=int(not output), stdout=output)
        self.assertEqual(command[1:], ['plughw:0,0'])
        self.assertEqual(timeout, 2)
        self.assertEqual(env['LD_LIBRARY_PATH'], '/armhf')
        self.assertEqual(env['PULSE_SERVER'], 'unix:/live/socket')
        self.assertEqual(env['ALSA_PLUGIN_DIR'], str(self.plugin))
        pending = Path(env['ALSA_CONFIG_PATH'])
        self.assertIn('pcm.!default', pending.read_text())
        self.assertIn('pcm.!plughw', pending.read_text())
        self.assertFalse(self.config.exists())
        if self.timeout:
            raise subprocess.TimeoutExpired(command, timeout)
        stdout.write(json.dumps(self.report).encode('ascii'))
        return SimpleNamespace(returncode=0)

    def probe(self, sockets=('/live/socket',), port=PAYLOAD):
        return AUDIO.probe(port, self.work, sockets, [self.plugin],
                           {'LD_LIBRARY_PATH': '/host', 'MM6_NATIVE_LIBS': '/armhf'}, self.runner)

    def test_requires_socket_arm32_plugin_and_live_sink(self):
        self.assertEqual(self.probe(()), ('no_socket', None))
        self.assertEqual(self.probe(('/stale/socket',)), ('sink_unavailable', None))
        self.plugin_file.write_bytes(b'\x7fELF\x02\x01\x01' + b'\0' * 9 + b'\x03\x00\xb7\x00')
        self.assertEqual(self.probe(), ('plugin_missing', None))
        self.assertEqual(self.calls, ['pactl'])
        self.assertFalse(self.config.exists())

    def test_two_pcm_opens_required_before_publishing_route(self):
        self.report['plughw_rc'] = -2
        self.assertEqual(self.probe(), ('probe_failed', None))
        self.assertFalse(self.config.exists())
        self.report['plughw_rc'] = 0
        self.assertEqual(self.probe(('/stale/socket', '/live/socket')),
                         ('ready', (str(self.plugin), '/live/socket')))
        self.assertEqual(self.config.read_text(), AUDIO.PULSE_CONFIG)

    def test_helper_must_be_pinned_and_bounded(self):
        self.assertEqual(self.probe(port=self.work), ('helper_invalid', None))
        self.timeout = True
        self.assertEqual(self.probe(), ('probe_timeout', None))
        self.assertFalse(self.config.exists())
        self.assertFalse(list(self.work.glob('.alsa-probe-*')))
