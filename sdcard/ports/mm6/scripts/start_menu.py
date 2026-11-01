#!/usr/bin/env python3
"""Startup selection menu for Might and Magic VI on R36S.

Direct CORE X11 client (DISPLAY=:0) with evdev gamepad input.
Provides audio and performance-overlay choices before launching Wine/MM6.
Outputs a fixed protocol: 'audio=<disabled|alsa|alsa_safe> fps=<0|1|2|3|4>'
Exit 10 means cancel/exit.
"""
import os
from pathlib import Path
import select
import struct
import sys
import time

try:
    import fcntl
except ImportError:
    fcntl = None

# Ensure local script directory is in sys.path for sibling imports (menu_x11, x11_probe)
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

CANCEL = 10
EVENT = struct.Struct('@llHHi')  # Linux input_event
PAD_ACTIONS = {
    0x220: 'up', 0x221: 'down', 0x222: 'left', 0x223: 'right',
    0x130: 'accept', 0x131: 'accept', 0x133: 'accept', 0x134: 'accept',
    0x2c1: 'accept',
}

AUDIO_MODES = ('disabled', 'alsa', 'alsa_safe')
AUDIO_LABELS = ('OFF (FAST & SMOOTH)', 'ON (STOCK BOX86)', 'ON (SIGNAL-SAFE BOX86)')
OVERLAY_LEVELS = ('OFF', 'LEVEL 1', 'LEVEL 2', 'LEVEL 3', 'LEVEL 4')

# Built-in 5x7 font
FONT = dict(zip('ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 -:/<>.()', (
    '0E11111F111111', '1E11111E11111E', '0F10101010100F', '1E11111111111E',
    '1F10101E10101F', '1F10101E101010', '0F10101711110F', '1111111F111111',
    '0E04040404040E', '0101010111110E', '11121418141211', '1010101010101F',
    '111B1515111111', '11191513111111', '0E11111111110E', '1E11111E101010',
    '0E11111115120D', '1E11111E141211', '0F10100E01011E', '1F040404040404',
    '1111111111110E', '11111111110A04', '11111115151B11', '11110A040A1111',
    '11110A04040404', '1F01020408101F', '0E11131519110E', '040C040404040E',
    '0E11010204081F', '1E01010601011E', '02060A121F0202', '1F10101E01011E',
    '0E10101E11110E', '1F010204080808', '0E11110E11110E', '0E11110F01010E',
    '00000000000000', '0000001F000000', '00040000000400', '01020404081010',
    '02040810080402', '08040201020408', '00000000000C0C',
    '02040808080402', '08040202020408')))
FONT['x'] = '0000110A040A11'
FONT['&'] = '0C12140815120D'


def config_path():
    state = os.environ.get('MM6_STATE') or os.path.expanduser('~/.local/share/mm6-r36s')
    return os.path.join(state, 'menu.conf')


def load_config():
    cfg = {'audio': 'disabled', 'fps': '0'}
    try:
        with open(config_path(), 'r', encoding='utf-8') as f:
            for line in f:
                line = line.strip()
                if '=' in line and not line.startswith('#'):
                    k, v = line.split('=', 1)
                    cfg[k.strip().lower()] = v.strip().lower()
    except Exception:
        pass
    return cfg


def save_config(audio, fps_level):
    try:
        p = config_path()
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, 'w', encoding='utf-8') as f:
            f.write('# MM6 launcher saved settings\n')
            f.write('audio=%s\n' % audio)
            f.write('fps=%s\n' % fps_level)
    except Exception:
        pass


class MenuModel:
    def __init__(self):
        cfg = load_config()
        self.row = 2  # default focus on "START GAME"
        audio_cfg = cfg.get('audio')
        if audio_cfg in ('alsa_safe', 'signalsafe', 'safe'):
            self.audio_idx = 2
        elif audio_cfg in ('alsa', 'directsound', 'pulse', 'stock', 'alsa_stock'):
            self.audio_idx = 1
        else:
            self.audio_idx = 0
        raw_fps = cfg.get('fps', '0')
        if raw_fps in ('0', '1', '2', '3', '4'):
            self.fps_level = int(raw_fps)
        elif raw_fps in ('on', 'true', 'yes'):
            self.fps_level = 1
        else:
            self.fps_level = 0
        self.result = None

    @property
    def fps(self):
        return self.fps_level > 0

    @property
    def overlay_label(self):
        return OVERLAY_LEVELS[self.fps_level]

    @property
    def audio_label(self):
        return AUDIO_LABELS[self.audio_idx]

    @property
    def audio_mode(self):
        return AUDIO_MODES[self.audio_idx]

    def action(self, act):
        if self.result is not None:
            return
        if act == 'cancel':
            self.result = 'cancel'
        elif act in ('up', 'down'):
            self.row = (self.row + (-1 if act == 'up' else 1)) % 4
        elif act in ('left', 'right'):
            if self.row == 0:
                step = -1 if act == 'left' else 1
                self.audio_idx = (self.audio_idx + step) % len(AUDIO_MODES)
            elif self.row == 1:
                step = -1 if act == 'left' else 1
                self.fps_level = (self.fps_level + step) % len(OVERLAY_LEVELS)
        elif act == 'accept':
            if self.row == 0:
                self.audio_idx = (self.audio_idx + 1) % len(AUDIO_MODES)
            elif self.row == 1:
                self.fps_level = 0 if self.fps_level > 0 else 1
            elif self.row == 2:
                self.result = 'launch'
            elif self.row == 3:
                self.result = 'cancel'


class PadReader:
    def __init__(self):
        self.fd = None
        self.held = set()
        self.stick_x = 0
        self.stick_y = 0
        devices = []
        for p in sorted(Path('/sys/class/input').glob('event[0-9]*')):
            base = p / 'device'
            try:
                name = (base / 'name').read_text().strip()
                id_dir = base / 'id'
                vid = int((id_dir / 'vendor').read_text(), 16)
                pid = int((id_dir / 'product').read_text(), 16)
                devices.append(('/dev/input/' + p.name, name, vid, pid))
            except Exception:
                continue
        chosen = None
        for dev in devices:
            if (dev[2], dev[3]) == (0x484b, 0x1100):
                chosen = dev[0]
                break
        if not chosen:
            for dev in devices:
                if 'GO-Super' in dev[1] or 'Gamepad' in dev[1]:
                    chosen = dev[0]
                    break
        if not chosen and devices:
            chosen = devices[0][0]
        if chosen:
            try:
                self.fd = os.open(chosen, os.O_RDONLY | os.O_NONBLOCK | getattr(os, 'O_NOFOLLOW', 0))
                # read held keys
                if fcntl is not None:
                    mask = fcntl.ioctl(self.fd, 0x80604518, bytes(96))
                    for code in PAD_ACTIONS:
                        if code < len(mask) * 8 and (mask[code // 8] & (1 << (code % 8))):
                            self.held.add(code)
            except Exception:
                if self.fd is not None:
                    os.close(self.fd)
                self.fd = None

    def actions(self):
        if self.fd is None or not select.select([self.fd], [], [], 0)[0]:
            return []
        acts = []
        try:
            data = os.read(self.fd, EVENT.size * 64)
        except OSError:
            return []
        while len(data) >= EVENT.size:
            _, _, kind, code, value = EVENT.unpack(data[:EVENT.size])
            data = data[EVENT.size:]
            if kind == 1:  # EV_KEY
                if value == 0:
                    self.held.discard(code)
                elif value == 1:
                    if code not in self.held:
                        self.held.add(code)
                        if code in PAD_ACTIONS:
                            acts.append(PAD_ACTIONS[code])
            elif kind == 3:  # EV_ABS
                if code in (0x01, 0x11):  # ABS_Y, ABS_HAT0Y
                    new_y = -1 if (value < -16000 or value == -1) else (1 if (value > 16000 or value == 1) else 0)
                    if new_y != self.stick_y:
                        self.stick_y = new_y
                        if new_y == -1:
                            acts.append('up')
                        elif new_y == 1:
                            acts.append('down')
                elif code in (0x00, 0x10):  # ABS_X, ABS_HAT0X
                    new_x = -1 if (value < -16000 or value == -1) else (1 if (value > 16000 or value == 1) else 0)
                    if new_x != self.stick_x:
                        self.stick_x = new_x
                        if new_x == -1:
                            acts.append('left')
                        elif new_x == 1:
                            acts.append('right')
        return acts

    def flush(self):
        if self.fd is None:
            return
        try:
            while select.select([self.fd], [], [], 0)[0]:
                data = os.read(self.fd, EVENT.size * 64)
                if not data:
                    break
        except OSError:
            pass

    def close(self):
        if self.fd is not None:
            try:
                os.close(self.fd)
            except OSError:
                pass
            self.fd = None


def main():
    try:
        from menu_x11 import Screen
    except ImportError:
        # Fallback to defaults if X11 client unavailable
        cfg = load_config()
        print('audio=%s fps=%s' % (cfg.get('audio', 'disabled'), cfg.get('fps', '0')), flush=True)
        return 0

    screen = None
    pad = None
    try:
        screen = Screen(FONT)
        pad = PadReader()
        model = MenuModel()
        screen.draw(model)

        time.sleep(0.4)
        if pad:
            pad.flush()
        screen.actions()

        while model.result is None:
            before = (model.row, model.audio_idx, model.fps_level)
            actions = (pad.actions() if pad else []) + screen.actions()
            for act in actions:
                model.action(act)
            if model.result is None:
                after = (model.row, model.audio_idx, model.fps_level)
                if after != before:
                    screen.draw(model)
                time.sleep(0.02)

        if model.result == 'launch':
            save_config(model.audio_mode, model.fps_level)
            print('audio=%s fps=%d' % (model.audio_mode, model.fps_level), flush=True)
            return 0
        return CANCEL
    except KeyboardInterrupt:
        return CANCEL
    except Exception as exc:
        sys.stderr.write('MM6 start_menu error: %s\n' % exc)
        return 1
    finally:
        if pad:
            pad.close()
        if screen:
            screen.close()


if __name__ == '__main__':
    raise SystemExit(main())
