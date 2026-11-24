#!/usr/bin/env python3
"""Startup selection menu for Might and Magic VI on R36S.

Direct CORE X11 client (DISPLAY=:0) with evdev gamepad input.
Provides performance-overlay and controller choices.
Supports nested Options, Controller Setup, and interactive Calibration submenus.
Outputs a fixed protocol:
'fps=<0|1|2|3|4> ctrl=<auto|r36s|retrogame|rg35xxh|manual>'
Exit 10 means cancel/exit.
"""
import json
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
CALIB_TIMEOUT = 5.0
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
    return PAD_ACTIONS


PORT_VERSION = '1.0-test.1'
OVERLAY_LEVELS = ('OFF', 'LEVEL 1', 'LEVEL 2', 'LEVEL 3', 'LEVEL 4')
CONTROLLER_MODES = ('auto', 'r36s', 'retrogame', 'rg35xxh', 'manual')
CONTROLLER_LABELS = ('AUTO', 'R36S', 'RETROGAME', 'RG35XX-H', 'MANUAL')

STICK_TARGETS = {
    'LS_X': 0,  # ABS_X
    'LS_Y': 1,  # ABS_Y
    'RS_X': 3,  # ABS_RX
    'RS_Y': 4,  # ABS_RY
}

CALIB_TARGETS = (
    ('A', 'A BUTTON'),
    ('B', 'B BUTTON'),
    ('X', 'X BUTTON'),
    ('Y', 'Y BUTTON'),
    ('UP', 'DPAD UP'),
    ('DOWN', 'DPAD DOWN'),
    ('LEFT', 'DPAD LEFT'),
    ('RIGHT', 'DPAD RIGHT'),
    ('TL', 'L1 BUTTON'),
    ('LT', 'L2 BUTTON'),
    ('TR', 'R1 BUTTON'),
    ('RT', 'R2 BUTTON'),
    ('LS_X', 'L-STICK LEFT'),
    ('LS_Y', 'L-STICK UP'),
    ('RS_X', 'R-STICK LEFT'),
    ('RS_Y', 'R-STICK UP'),
    ('SELECT', 'SELECT BUTTON'),
    ('START', 'START BUTTON'),
    ('THUMBL', 'L3 BUTTON'),
    ('THUMBR', 'R3 BUTTON'),
    ('MODE', 'MENU / FN BUTTON'),
)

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
FONT['+'] = '0004041F040400'


def get_config_dir():
    port = os.environ.get('MM6_PORT')
    if port:
        return Path(port) / 'config'
    return Path(__file__).resolve().parents[1] / 'config'


def legacy_config_path():
    state = os.environ.get('MM6_STATE') or os.path.expanduser('~/.local/share/mm6-r36s')
    return os.path.join(state, 'menu.conf')


def config_path():
    return legacy_config_path()


def load_config():
    """Load configuration from settings.json or fallback legacy menu.conf."""
    cfg = {
        'schema_version': 1,
        'profile': 'gdi',
        'perf_overlay': 0,
    }
    settings_path = get_config_dir() / 'settings.json'
    if settings_path.is_file():
        try:
            with open(settings_path, 'r', encoding='utf-8') as f:
                data = json.load(f)
                if isinstance(data, dict):
                    cfg.update(data)
                    return cfg
        except Exception:
            pass

    # Legacy menu.conf fallback
    try:
        with open(legacy_config_path(), 'r', encoding='utf-8') as f:
            for line in f:
                line = line.strip()
                if '=' in line and not line.startswith('#'):
                    k, v = line.split('=', 1)
                    k = k.strip().lower()
                    v = v.strip().lower()
                    if k == 'fps':
                        cfg['perf_overlay'] = int(v) if v in ('0', '1', '2', '3', '4') else 0
    except Exception:
        pass
    return cfg


def save_config(fps_level):
    """Legacy save helper for backwards compatibility."""
    try:
        p = legacy_config_path()
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, 'w', encoding='utf-8') as f:
            f.write('# MM6 launcher saved settings\n')
            f.write('fps=%s\n' % fps_level)
    except Exception:
        pass


def save_settings(settings):
    """Save persistent launcher settings atomically to config/settings.json."""
    try:
        cdir = get_config_dir()
        cdir.mkdir(parents=True, exist_ok=True)
        path = cdir / 'settings.json'
        tmp = path.with_suffix('.tmp')
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(settings, f, indent=2)
        tmp.replace(path)
    except Exception:
        pass


def load_controller_mode():
    try:
        path = get_config_dir() / 'controller.json'
        if path.is_file():
            with open(path, 'r', encoding='utf-8') as f:
                mode = json.load(f).get('mode', 'auto')
                if mode in CONTROLLER_MODES:
                    return mode
    except Exception:
        pass
    env_mode = os.environ.get('MM6_CONTROLLER_MODE')
    return env_mode if env_mode in CONTROLLER_MODES else 'auto'


def save_controller_mode(mode):
    try:
        cdir = get_config_dir()
        cdir.mkdir(parents=True, exist_ok=True)
        path = cdir / 'controller.json'
        tmp = path.with_suffix('.tmp')
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump({'schema_version': 1, 'mode': mode}, f, indent=2)
        tmp.replace(path)
    except Exception:
        pass


def save_custom_pad(bindings):
    try:
        cdir = get_config_dir()
        cdir.mkdir(parents=True, exist_ok=True)
        path = cdir / 'custom_pad.json'
        tmp = path.with_suffix('.tmp')
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(bindings, f, indent=2)
        tmp.replace(path)
    except Exception:
        pass


class Menu:
    def __init__(self):
        cfg = load_config()
        self.screen = 'main'  # 'main' | 'options' | 'controller' | 'calibrate'
        self.row = 0          # Main screen defaults to row 0: 'START GAME'

        # Perf overlay
        raw_fps = cfg.get('perf_overlay', 0)
        if isinstance(raw_fps, int) and 0 <= raw_fps <= 4:
            self.fps_level = raw_fps
        elif str(raw_fps) in ('0', '1', '2', '3', '4'):
            self.fps_level = int(raw_fps)
        else:
            self.fps_level = 0

        # Controller mode
        self.controller_mode = load_controller_mode()

        self.result = None

        # Calibration state
        self.calib_step = 0
        self.calib_keys = {}
        self.calib_triggers = {}
        self.calib_axis_map = {}
        self.calib_axis_centers = {}
        self.calib_held_code = None
        self.calib_held_kind = None
        self.calib_held_peak = 0
        self.calib_held_start = 0.0
        self.calib_deadline = 0.0
        self.calib_needs_repaint = False
        self._cancel_chord_since = 0.0

    @property
    def fps(self):
        return self.fps_level > 0

    @property
    def overlay_label(self):
        return OVERLAY_LEVELS[self.fps_level]

    @property
    def controller_mode_label(self):
        idx = CONTROLLER_MODES.index(self.controller_mode) if self.controller_mode in CONTROLLER_MODES else 0
        return CONTROLLER_LABELS[idx]

    @property
    def calib_target_label(self):
        if self.calib_step < len(CALIB_TARGETS):
            return CALIB_TARGETS[self.calib_step][1]
        return 'COMPLETE'

    @property
    def calib_seconds_left(self):
        rem = max(0, int(self.calib_deadline - time.monotonic()) + 1)
        return min(5, rem)

    @property
    def calib_total_steps(self):
        return len(CALIB_TARGETS)

    def action(self, act):
        if self.result is not None:
            return

        if self.screen == 'main':
            if act == 'cancel':
                self.result = 'cancel'
            elif act in ('up', 'down'):
                self.row = (self.row + (-1 if act == 'up' else 1)) % 3
            elif act == 'accept':
                if self.row == 0:
                    self.result = 'launch'
                elif self.row == 1:
                    self.screen = 'options'
                    self.row = 0
                elif self.row == 2:
                    self.result = 'cancel'

        elif self.screen == 'options':
            if act == 'cancel':
                self.screen = 'main'
                self.row = 1
            elif act in ('up', 'down'):
                self.row = (self.row + (-1 if act == 'up' else 1)) % 3
            elif act in ('left', 'right', 'accept'):
                if self.row == 0:  # PERF OVERLAY
                    if act == 'left':
                        self.fps_level = (self.fps_level - 1) % len(OVERLAY_LEVELS)
                    elif act == 'right':
                        self.fps_level = (self.fps_level + 1) % len(OVERLAY_LEVELS)
                    else:
                        self.fps_level = 0 if self.fps_level > 0 else 1
                elif self.row == 1:  # CONTROLLER SETUP
                    if act == 'accept':
                        self.screen = 'controller'
                        self.row = 0
                elif self.row == 2:  # BACK
                    if act == 'accept':
                        self.screen = 'main'
                        self.row = 1

        elif self.screen == 'controller':
            if act == 'cancel':
                self.screen = 'options'
                self.row = 1
            elif act in ('up', 'down'):
                if self.controller_mode != 'manual':
                    # Only row 0 (MODE) and row 2 (BACK) are selectable when not manual
                    self.row = 2 if self.row == 0 else 0
                else:
                    self.row = (self.row + (-1 if act == 'up' else 1)) % 3
            elif act in ('left', 'right'):
                if self.row == 0:
                    delta = -1 if act == 'left' else 1
                    cur = CONTROLLER_MODES.index(self.controller_mode) if self.controller_mode in CONTROLLER_MODES else 0
                    self.controller_mode = CONTROLLER_MODES[(cur + delta) % len(CONTROLLER_MODES)]
                    save_controller_mode(self.controller_mode)
            elif act == 'accept':
                if self.row == 0:
                    cur = CONTROLLER_MODES.index(self.controller_mode) if self.controller_mode in CONTROLLER_MODES else 0
                    self.controller_mode = CONTROLLER_MODES[(cur + 1) % len(CONTROLLER_MODES)]
                    save_controller_mode(self.controller_mode)
                elif self.row == 1:
                    if self.controller_mode == 'manual':
                        self.start_calibration()
                elif self.row == 2:
                    self.screen = 'options'
                    self.row = 1

        elif self.screen == 'calibrate':
            if act in ('cancel', 'accept'):
                self.cancel_calibration()

    def start_calibration(self):
        self.screen = 'calibrate'
        self.row = 0
        self.calib_step = 0
        self.calib_keys = {}
        self.calib_triggers = {}
        self.calib_axis_map = {}
        self.calib_axis_centers = {}
        self.calib_held_code = None
        self.calib_held_kind = None
        self.calib_held_peak = 0
        self.calib_held_start = 0.0
        self.calib_deadline = time.monotonic() + CALIB_TIMEOUT
        self.calib_needs_repaint = True

    def cancel_calibration(self):
        self.screen = 'controller'
        self.row = 1
        self.calib_held_code = None
        self.calib_held_kind = None
        self.calib_held_peak = 0
        self.calib_held_start = 0.0
        self.calib_axis_centers.clear()
        self.calib_needs_repaint = True

    def skip_calibration_step(self, pad=None):
        self.calib_step += 1
        self.calib_held_code = None
        self.calib_held_kind = None
        self.calib_held_peak = 0
        self.calib_held_start = 0.0
        self.calib_axis_centers.clear()
        if self.calib_step >= len(CALIB_TARGETS):
            self.finish_calibration(pad=pad)
        else:
            self.calib_deadline = time.monotonic() + CALIB_TIMEOUT
        self.calib_needs_repaint = True

    def record_calibration_step(self, code, pad=None):
        if self.calib_step < len(CALIB_TARGETS):
            target_key, _ = CALIB_TARGETS[self.calib_step]
            if target_key == 'LT':
                self.calib_triggers[code] = 2  # ABS_Z
            elif target_key == 'RT':
                self.calib_triggers[code] = 5  # ABS_RZ
            else:
                self.calib_keys[code] = target_key
            self.calib_step += 1
            self.calib_held_code = None
            self.calib_held_kind = None
            self.calib_held_peak = 0
            self.calib_held_start = 0.0
            self.calib_axis_centers.clear()
            if self.calib_step >= len(CALIB_TARGETS):
                self.finish_calibration(pad=pad)
            else:
                self.calib_deadline = time.monotonic() + CALIB_TIMEOUT
            self.calib_needs_repaint = True

    def record_calibration_trigger(self, axis_code, pad=None):
        if self.calib_step < len(CALIB_TARGETS):
            target_key, _ = CALIB_TARGETS[self.calib_step]
            if target_key in ('LT', 'RT'):
                dest = 2 if target_key == 'LT' else 5
                self.calib_triggers[axis_code] = dest
                self.calib_step += 1
                self.calib_held_code = None
                self.calib_held_kind = None
                self.calib_held_peak = 0
                self.calib_held_start = 0.0
                self.calib_axis_centers.clear()
                if self.calib_step >= len(CALIB_TARGETS):
                    self.finish_calibration(pad=pad)
                else:
                    self.calib_deadline = time.monotonic() + CALIB_TIMEOUT
                self.calib_needs_repaint = True

    def record_calibration_stick(self, target_key, code, pad=None):
        if self.calib_step < len(CALIB_TARGETS):
            target_axis = STICK_TARGETS.get(target_key)
            if target_axis is not None:
                self.calib_axis_map[code] = target_axis
            self.calib_step += 1
            self.calib_held_code = None
            self.calib_held_kind = None
            self.calib_held_peak = 0
            self.calib_held_start = 0.0
            self.calib_axis_centers.clear()
            if self.calib_step >= len(CALIB_TARGETS):
                self.finish_calibration(pad=pad)
            else:
                self.calib_deadline = time.monotonic() + CALIB_TIMEOUT
            self.calib_needs_repaint = True

    def handle_calibration_event(self, kind, code, value, pad=None):
        if self.screen != 'calibrate' or self.calib_step >= len(CALIB_TARGETS):
            return

        now = time.monotonic()
        target_key, _ = CALIB_TARGETS[self.calib_step]

        if target_key in STICK_TARGETS:
            if kind == 3:  # EV_ABS
                info = pad.axis_info(code) if pad is not None and hasattr(pad, 'axis_info') else None
                if info is not None:
                    lo, hi = info[1], info[2]
                    flat = max(16, info[4])
                    span = max(1, hi - lo)
                    push_thresh = max(40, int(span * 0.20))
                    release_thresh = max(flat * 2, max(40, int(span * 0.10)))
                else:
                    push_thresh, release_thresh = 6000, 3000

                if code not in self.calib_axis_centers:
                    self.calib_axis_centers[code] = value
                center = self.calib_axis_centers[code]
                diff = abs(value - center)

                if self.calib_held_code == code:
                    if diff > self.calib_held_peak:
                        self.calib_held_peak = diff
                    if diff < release_thresh and (now - self.calib_held_start) >= 0.08:
                        self.record_calibration_stick(target_key, code, pad=pad)
                elif self.calib_held_code is None:
                    if diff >= push_thresh:
                        self.calib_held_code = code
                        self.calib_held_kind = 3
                        self.calib_held_peak = diff
                        self.calib_held_start = now
                        self.calib_needs_repaint = True
            return

        if kind == 1:  # EV_KEY
            if value == 1:
                if self.calib_held_code is None:
                    self.calib_held_code = code
                    self.calib_held_kind = 1
                    self.calib_held_start = now
                    self.calib_needs_repaint = True
            elif value == 0:
                if self.calib_held_code == code:
                    self.record_calibration_step(code, pad=pad)
        elif kind == 3:  # EV_ABS (Triggers)
            if target_key in ('LT', 'RT'):
                info = pad.axis_info(code) if pad is not None and hasattr(pad, 'axis_info') else None
                lo = info[1] if info is not None else 0
                hi = info[2] if info is not None else 255
                span = max(1, hi - lo)
                push_thresh = max(30, int(span * 0.35))
                release_thresh = max(10, int(span * 0.15))
                diff = abs(value - lo)
                if self.calib_held_code == code:
                    if diff < release_thresh and (now - self.calib_held_start) >= 0.08:
                        self.record_calibration_trigger(code, pad=pad)
                elif self.calib_held_code is None:
                    if diff >= push_thresh:
                        self.calib_held_code = code
                        self.calib_held_kind = 3
                        self.calib_held_start = now
                        self.calib_needs_repaint = True

    def finish_calibration(self, pad=None):
        axis_map = {'0': 0, '1': 1, '3': 3, '4': 4}
        for c, t in self.calib_axis_map.items():
            axis_map[str(c)] = t

        bindings = {
            'layout': 'manual',
            'keys': {str(c): k for c, k in self.calib_keys.items()},
            'triggers': {str(c): t for c, t in self.calib_triggers.items()},
            'axis_map': axis_map,
        }
        save_custom_pad(bindings)
        self.controller_mode = 'manual'
        save_controller_mode('manual')
        self.screen = 'controller'
        self.row = 1
        self.calib_held_code = None
        self.calib_held_kind = None
        self.calib_held_peak = 0
        self.calib_held_start = 0.0
        self.calib_axis_centers.clear()
        self.calib_needs_repaint = True

    def tick_calibration(self, pad=None):
        if self.screen != 'calibrate':
            return
        now = time.monotonic()
        if self.calib_held_code is not None and self.calib_held_kind == 3 and pad is not None:
            cur_val = pad.axis_val(self.calib_held_code)
            if cur_val is not None:
                info = pad.axis_info(self.calib_held_code)
                lo = info[1] if info else 0
                hi = info[2] if info else 255
                span = max(1, hi - lo)
                release_thresh = max(10, int(span * 0.15))
                target_key, _ = CALIB_TARGETS[self.calib_step] if self.calib_step < len(CALIB_TARGETS) else ('', '')
                if target_key in STICK_TARGETS:
                    center = self.calib_axis_centers.get(self.calib_held_code, (lo + hi) // 2)
                    diff = abs(cur_val - center)
                else:
                    diff = abs(cur_val - lo)
                if diff < release_thresh and (now - self.calib_held_start) >= 0.08:
                    if target_key in STICK_TARGETS:
                        self.record_calibration_stick(target_key, self.calib_held_code, pad=pad)
                    elif target_key in ('LT', 'RT'):
                        self.record_calibration_trigger(self.calib_held_code, pad=pad)
        if now >= self.calib_deadline:
            self.skip_calibration_step(pad=pad)

    def selection(self):
        return (
            'fps=' + str(self.fps_level),
            'ctrl=' + self.controller_mode,
        )


# Alias for backward compatibility
MenuModel = Menu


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
        self.last_raw = []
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
        raw = []
        while len(data) >= EVENT.size:
            _, _, kind, code, value = EVENT.unpack(data[:EVENT.size])
            data = data[EVENT.size:]
            raw.append((kind, code, value))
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
        self.last_raw = raw
        return acts

    def raw_events(self):
        res = self.last_raw
        self.last_raw = []
        return res

    def axis_info(self, code):
        """Query (value, min, max, fuzz, flat, res) for axis code via EVIOCGABS."""
        if fcntl is None:
            return None
        for fd in self.fds:
            try:
                val = struct.unpack('<6i', fcntl.ioctl(fd, 0x80184540 + code, bytes(24)))
                if val[2] > val[1]:
                    return val
            except Exception:
                pass
        return None

    def axis_val(self, code):
        info = self.axis_info(code)
        return info[0] if info else None

    def actions(self):
        if not self.fds:
            return []
        try:
            readable, _, _ = select.select(self.fds, [], [], 0)
        except (ValueError, OSError):
            return []
        if not readable:
            self.last_raw = []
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


def run(screen, pad, sleep=time.sleep):
    model = Menu()
    screen.draw(model)
    sleep(0.35)
    if pad:
        pad.flush()
    screen.actions()

    while model.result is None:
        before = (model.screen, model.row, model.fps_level, model.controller_mode)
        pad_actions = pad.actions() if pad else []
        screen_actions = screen.actions()

        if model.screen == 'calibrate':
            if 'cancel' in screen_actions:
                model.cancel_calibration()
            else:
                held_keys = getattr(pad, 'held', set()) if pad else set()
                # Cancel only if Select AND Start chord is held simultaneously for > 0.4s
                has_select = any(c in held_keys for c in (0x2c0, 0x13a, 0x136))
                has_start = any(c in held_keys for c in (0x2c1, 0x13b, 0x137))
                if has_select and has_start:
                    if getattr(model, '_cancel_chord_since', 0.0) == 0.0:
                        model._cancel_chord_since = time.monotonic()
                    elif time.monotonic() - model._cancel_chord_since >= 0.4:
                        model.cancel_calibration()
                else:
                    model._cancel_chord_since = 0.0
                    raw_events = getattr(pad, 'raw_events', lambda: [])() if pad else []
                    for kind, code, value in raw_events:
                        model.handle_calibration_event(kind, code, value, pad=pad)
                    model.tick_calibration(pad=pad)
        else:
            for act in pad_actions + screen_actions:
                model.action(act)

        if model.result is None:
            after = (model.screen, model.row, model.fps_level, model.controller_mode)
            if after != before:
                screen.draw(model)
            elif model.screen == 'calibrate' and model.calib_needs_repaint:
                model.calib_needs_repaint = False
                screen.draw(model)
            sleep(0.02)

    return model.selection() if model.result == 'launch' else None


def main():
    try:
        from menu_x11 import Screen
    except ImportError:
        cfg = load_config()
        fps = cfg.get('perf_overlay', 0)
        ctrl = load_controller_mode()
        print('fps=%s ctrl=%s' % (fps, ctrl), flush=True)
        return 0

    screen = None
    pad = None
    try:
        subtitle = ('R36S PORT ' + PORT_VERSION).upper()
        screen = Screen(FONT, subtitle=subtitle)
        pad = PadReader()
        selection = run(screen, pad)
        if selection is None:
            return CANCEL

        # Extract values from selection
        sel_dict = {}
        for token in selection:
            if '=' in token:
                k, v = token.split('=', 1)
                sel_dict[k] = v

        # Persist confirmed launcher configuration
        save_settings({
            'schema_version': 1,
            'profile': 'gdi',
            'perf_overlay': int(sel_dict.get('fps', '0')),
        })
        save_controller_mode(sel_dict.get('ctrl', 'auto'))
        save_config(int(sel_dict.get('fps', '0')))

        print(' '.join(selection), flush=True)
        return 0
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
