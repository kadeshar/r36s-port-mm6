#!/usr/bin/env python3
"""Verify the firmware's Pulse-compatible ALSA route without playing audio."""
import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile


HELPER = 'compat/alsa-native/alsa-native.armhf'
HELPER_SIZE = 5540
HELPER_SHA256 = 'f320169c7c596136949f2ff7210808534708a9d22a1de9014179597b05f1aa21'
CONFIG_NAME = 'alsa-pulse-verified.conf'
PLUGIN_DIRS = (
    '/usr/lib32/alsa-lib',
    '/usr/lib/arm-linux-gnueabihf/alsa-lib',
    '/usr/local/lib/arm-linux-gnueabihf/alsa-lib',
    '/lib/arm-linux-gnueabihf/alsa-lib',
    '/usr/lib/alsa-lib',
)
PULSE_CONFIG = '''# No hardware fallback or firmware ALSA hooks.
pcm.!default {
  type pulse
}
pcm.!plughw {
  @args [ CARD DEV SUBDEV ]
  @args.CARD { type string default "0" }
  @args.DEV { type integer default 0 }
  @args.SUBDEV { type integer default -1 }
  type pulse
}
'''


def pulse_sockets(environ):
    runtime = environ.get('MM6_HOST_XDG_RUNTIME', '')
    candidates = ['/var/run/pulse/native', f'/run/user/{os.getuid()}/pulse/native']
    if runtime.startswith('/') and '\n' not in runtime and '\r' not in runtime:
        candidates.append(str(Path(runtime) / 'pulse/native'))
    for socket in dict.fromkeys(candidates):
        try:
            if stat.S_ISSOCK(Path(socket).stat().st_mode):
                yield socket
        except OSError:
            continue


def arm_plugin_dir(directories):
    for directory in directories:
        path = Path(directory) / 'libasound_module_pcm_pulse.so'
        try:
            if not path.is_file():
                continue
            with path.open('rb') as stream:
                header = stream.read(20)
        except OSError:
            continue
        # Little-endian ELF32, ARM, shared object. The open probe checks the ABI.
        if header[:7] == b'\x7fELF\x01\x01\x01' and header[16:20] == b'\x03\x00\x28\x00':
            return str(directory)
    return None


def live_sink(socket, environ, runner):
    env = dict(environ, LC_ALL='C', PULSE_SERVER='unix:' + socket)
    for key in ('LD_LIBRARY_PATH', 'LD_PRELOAD'):
        env.pop(key, None)
    try:
        result = runner(['pactl', 'get-sink-mute', '@DEFAULT_SINK@'], env=env,
                        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=0.8)
        return result.returncode == 0 and result.stdout.strip() in (b'Mute: yes', b'Mute: no')
    except (OSError, subprocess.SubprocessError):
        return False


def probe(port, work, sockets, directories=PLUGIN_DIRS, environ=None, runner=subprocess.run):
    env = dict(os.environ if environ is None else environ)
    sockets = tuple(sockets)
    if not sockets:
        return 'no_socket', None
    plugin = arm_plugin_dir(directories)
    if plugin is None:
        return 'plugin_missing', None
    socket = next((path for path in sockets if live_sink(path, env, runner)), None)
    if socket is None:
        return 'sink_unavailable', None

    helper_path = Path(port) / HELPER
    try:
        if helper_path.is_symlink() or not helper_path.is_file():
            return 'helper_invalid', None
        with helper_path.open('rb') as stream:
            content = stream.read(HELPER_SIZE + 1)
        if len(content) != HELPER_SIZE or hashlib.sha256(content).hexdigest() != HELPER_SHA256:
            return 'helper_invalid', None
    except OSError:
        return 'helper_invalid', None

    work = Path(work)
    config = work / CONFIG_NAME
    try:
        with tempfile.TemporaryDirectory(prefix='.alsa-probe-', dir=work) as directory:
            helper = Path(directory) / 'alsa-native.armhf'
            helper.write_bytes(content)
            helper.chmod(0o500)
            pending = Path(directory) / 'alsa.conf'
            pending.write_text(PULSE_CONFIG, encoding='ascii')
            env.update(LC_ALL='C', PULSE_SERVER='unix:' + socket,
                       ALSA_CONFIG_PATH=str(pending), ALSA_PLUGIN_DIR=plugin,
                       LD_LIBRARY_PATH=env.get('MM6_NATIVE_LIBS', ''),
                       LD_PRELOAD=env.get('MM6_NATIVE_PRELOAD', ''))
            with tempfile.TemporaryFile(dir=directory) as output:
                result = runner([str(helper), 'plughw:0,0'], env=env, stdout=output,
                                stderr=subprocess.DEVNULL, timeout=2)
                if result.returncode != 0:
                    return 'probe_failed', None
                output.seek(0)
                report = json.loads(output.read(1025))
            expected = {'schema_version': 1, 'status': 'ready', 'default_rc': 0, 'plughw_rc': 0}
            if report != expected or any(type(report[key]) is not int for key in expected if key != 'status'):
                return 'probe_failed', None
            pending.replace(config)
    except subprocess.TimeoutExpired:
        return 'probe_timeout', None
    except (OSError, ValueError, RecursionError):
        return 'probe_failed', None
    return 'ready', (plugin, socket)


if __name__ == '__main__':
    port, work = sys.argv[1:]
    status, route = probe(port, work, pulse_sockets(os.environ))
    print(status)
    if route:
        print(*route, sep='\n')
