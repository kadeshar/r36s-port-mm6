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
    103: 'up', 108: 'down', 105: 'left', 106: 'right',
    0x130: 'accept', 0x131: 'accept', 0x133: 'accept', 0x134: 'accept',
    0x13b: 'accept', 0x13a: 'cancel',
    0x2c1: 'accept', 0x2c0: 'cancel', 0x2c4: 'cancel',
    28: 'accept', 57: 'accept', 1: 'cancel',
}


def get_pad_actions():
    if os.environ.get('MM6_SWAP_AB') == '1' or os.environ.get('PD2_SWAP_AB') == '1':
        mapping = dict(PAD_ACTIONS)
        mapping[0x131] = 'cancel'
        mapping[0x130] = 'accept'
        return mapping
    return PAD_ACTIONS

PORT_VERSION = '1.0-test.1'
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
    cfg = {'fps': '0'}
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


def save_config(fps_level):
    try:
        p = config_path()
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, 'w', encoding='utf-8') as f:
            f.write('# MM6 launcher saved settings\n')
            f.write('fps=%s\n' % fps_level)
    except Exception:
        pass


class MenuModel:
    def __init__(self):
        cfg = load_config()
        self.row = 1  # default focus on "START GAME"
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

    def action(self, act):
        if self.result is not None:
            return
        if act == 'cancel':
            self.result = 'cancel'
        elif act in ('up', 'down'):
            self.row = (self.row + (-1 if act == 'up' else 1)) % 3
        elif act in ('left', 'right'):
            if self.row == 0:
                step = -1 if act == 'left' else 1
                self.fps_level = (self.fps_level + step) % len(OVERLAY_LEVELS)
        elif act == 'accept':
            if self.row == 0:
                self.fps_level = 0 if self.fps_level > 0 else 1
            elif self.row == 1:
                self.result = 'launch'
            elif self.row == 2:
                self.result = 'cancel'


# Handheld Vendor:Product IDs and names recognized across PortMaster ecosystem
PORTMASTER_PAD_IDS = {
    (0x484b, 0x1100),  # R36S / OGS / Powkiddy RGB10 MAX
    (0x484b, 0x1101),  # RG353V / RG353P / RG353M / RK3566
    (0x484b, 0x1000),  # Odroid Go Advance / RK2020
    (0x484b, 0x1111),  # Anbernic RG552
    (0x0912, 0x0031),  # Anbernic RG351P / RG351M / RG351V / RG351MP
    (0x0003, 0x0003),  # Gameforce Chi
    (0x8d96, 0x0221),  # GameKiddy Pixel
    (0x045e, 0x028e),  # Xbox 360 / XInput Controller
}

PORTMASTER_PAD_NAMES = (
    'go-super', 'gamepad', 'retrogame_joypad', 'joystick', 'joypad',
    'anbernic', 'odroidgo', 'gameforce', 'rk2020', 'trimui',
    'rg351', 'rg353', 'rg552', 'gkd', 'xbox', '8bitdo', 'playstation'
)

PORTMASTER_BY_PATH = (
    '/dev/input/by-path/platform-odroidgo3-joypad-event-joystick',
    '/dev/input/by-path/platform-odroidgo2-joypad-event-joystick',
    '/dev/input/by-path/platform-ff300000.usb-usb-0:1.2:1.0-event-joystick',
    '/dev/input/by-path/platform-gameforce-gamepad-event-joystick',
    '/dev/input/by-path/platform-singleadc-joypad-event-joystick',
    '/dev/input/by-path/platform-gamekiddy-joypad-event-joystick',
)


class PadReader:
    def __init__(self):
        self.fds = []
        self.fd = None
        self.held = set()
        self.stick_x = 0
        self.stick_y = 0
        self.actions_map = get_pad_actions()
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

        device_paths = []
        # 1. Check PortMaster known by-path device symlinks
        for bp in PORTMASTER_BY_PATH:
            if os.path.exists(bp):
                try:
                    resolved = os.path.realpath(bp)
                    if resolved not in device_paths:
                        device_paths.append(resolved)
                except OSError:
                    pass

        # 2. Check PortMaster recognized vendor/product IDs and device names
        for dev in devices:
            if dev[0] in device_paths:
                continue
            name_lower = dev[1].lower()
            if (dev[2], dev[3]) in PORTMASTER_PAD_IDS or any(k in name_lower for k in PORTMASTER_PAD_NAMES):
                device_paths.append(dev[0])

        if not device_paths:
            for p in sorted(Path('/dev/input').glob('event[0-9]*')):
                device_paths.append(str(p))

        if not device_paths and devices:
            device_paths = [devices[0][0]]

        open_fds = []
        for path in device_paths:
            try:
                fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | getattr(os, 'O_NOFOLLOW', 0))
                open_fds.append(fd)
                if fcntl is not None:
                    try:
                        mask = fcntl.ioctl(fd, 0x80604518, bytes(96))
                        for code in self.actions_map:
                            if code < len(mask) * 8 and (mask[code // 8] & (1 << (code % 8))):
                                self.held.add(code)
                    except Exception:
                        pass
            except OSError:
                continue

        self.fds = open_fds
        self.fd = open_fds[0] if open_fds else None

    def _process_data(self, data):
        acts = []
        while len(data) >= EVENT.size:
            _, _, kind, code, value = EVENT.unpack(data[:EVENT.size])
            data = data[EVENT.size:]
            if kind == 1:  # EV_KEY
                if value == 0:
                    self.held.discard(code)
                elif value == 1:
                    if code not in self.held:
                        self.held.add(code)
                        if code in self.actions_map:
                            acts.append(self.actions_map[code])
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

    def actions(self):
        if not self.fds:
            return []
        try:
            readable, _, _ = select.select(self.fds, [], [], 0)
        except (ValueError, OSError):
            return []
        if not readable:
            return []
        all_actions = []
        for fd in readable:
            try:
                data = os.read(fd, EVENT.size * 64)
            except OSError:
                continue
            if data:
                all_actions.extend(self._process_data(data))
        return all_actions

    def flush(self):
        if not self.fds:
            return
        for fd in self.fds:
            try:
                while select.select([fd], [], [], 0)[0]:
                    data = os.read(fd, EVENT.size * 64)
                    if not data:
                        break
            except OSError:
                pass

    def close(self):
        for fd in self.fds:
            try:
                os.close(fd)
            except OSError:
                pass
        self.fds = []
        self.fd = None


def main():
    try:
        from menu_x11 import Screen
    except ImportError:
        # Fallback to defaults if X11 client unavailable
        cfg = load_config()
        print('audio=alsa fps=%s' % cfg.get('fps', '0'), flush=True)
        return 0

    screen = None
    pad = None
    try:
        subtitle = ('R36S PORT ' + PORT_VERSION).upper()
        screen = Screen(FONT, subtitle=subtitle)
        pad = PadReader()
        model = MenuModel()
        screen.draw(model)

        time.sleep(0.4)
        if pad:
            pad.flush()
        screen.actions()

        while model.result is None:
            before = (model.row, model.fps_level)
            actions = (pad.actions() if pad else []) + screen.actions()
            for act in actions:
                model.action(act)
            if model.result is None:
                after = (model.row, model.fps_level)
                if after != before:
                    screen.draw(model)
                time.sleep(0.02)

        if model.result == 'launch':
            save_config(model.fps_level)
            print('audio=alsa fps=%d' % model.fps_level, flush=True)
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
