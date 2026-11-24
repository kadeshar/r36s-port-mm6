#!/usr/bin/env python3
"""Small authenticated CORE X11 menu. No Xlib, SDL, grabs or file writes.

Screen(font, labels) blocks until its managed window is mapped and exposed.
All protocol, visibility and connection failures raise OSError (fail closed).
"""
import os
import select
import socket
import struct
import sys
import time

_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

import x11_probe

TIMEOUT = 5.0
MAX_FRAME = 262144
MAX_EVENTS = 1024
WIDTH, HEIGHT = 640, 480
KEYSYMS = {0xff52: 'up', 0xff54: 'down', 0xff51: 'left',
           0xff53: 'right', 0xff0d: 'accept', 0x20: 'accept',
           0xff1b: 'cancel', 0xff8d: 'accept'}


class MenuDisplayError(OSError):
    """Public diagnostic enum; never includes server strings or auth bytes."""
    CODES = frozenset(('connect_failed', 'auth_failed', 'setup_invalid',
                       'window_failed', 'not_visible', 'protocol_error',
                       'disconnected', 'timeout'))

    def __init__(self, code):
        if code not in self.CODES:
            raise ValueError('invalid display error code')
        self.code = code
        super().__init__(code)


def _pad(data):
    return data + b'\0' * (-len(data) % 4)


def _setup(data):
    """Validate the complete variable-length setup, including all screens."""
    if len(data) < 32:
        raise MenuDisplayError('setup_invalid')
    base, mask = struct.unpack_from('<II', data, 4)
    vendor_len, maximum = struct.unpack_from('<HH', data, 16)
    roots, formats = data[20:22]
    low, high = data[26:28]
    if not roots or not formats or maximum < 16 or low < 8 or high < low:
        raise MenuDisplayError('setup_invalid')
    if not base or base & mask or bin(mask).count('1') < 2:
        raise MenuDisplayError('setup_invalid')
    pos = 32 + ((vendor_len + 3) & ~3)
    if pos + formats * 8 > len(data):
        raise MenuDisplayError('setup_invalid')
    depths = set()
    for offset in range(pos, pos + formats * 8, 8):
        depth, bpp, scanpad = data[offset:offset + 3]
        if not 1 <= depth <= 32 or bpp not in (1, 4, 8, 16, 24, 32) or depth > bpp or scanpad not in (8, 16, 32):
            raise MenuDisplayError('setup_invalid')
        depths.add(depth)
    pos += formats * 8
    chosen = None
    for index in range(roots):
        if pos + 40 > len(data):
            raise MenuDisplayError('setup_invalid')
        root, cmap = struct.unpack_from('<II', data, pos)
        width, height = struct.unpack_from('<HH', data, pos + 20)
        visual = struct.unpack_from('<I', data, pos + 32)[0]
        depth, count = data[pos + 38:pos + 40]
        if not root or not cmap or not visual or not width or not height or depth not in depths or not count:
            raise MenuDisplayError('setup_invalid')
        pos += 40
        found = None
        for _ in range(count):
            if pos + 8 > len(data):
                raise MenuDisplayError('setup_invalid')
            vd = data[pos]
            nvisuals = struct.unpack_from('<H', data, pos + 2)[0]
            pos += 8
            if pos + nvisuals * 24 > len(data):
                raise MenuDisplayError('setup_invalid')
            for offset in range(pos, pos + nvisuals * 24, 24):
                vid, kind, bits, entries, red, green, blue = struct.unpack_from('<IBBHIII', data, offset)
                if vid == visual and vd == depth:
                    masks = (red, green, blue)
                    if kind != 4 or not 1 <= bits <= 32 or not entries:
                        raise MenuDisplayError('setup_invalid')
                    if any(not value or value >> depth for value in masks) or red & green or red & blue or green & blue:
                        raise MenuDisplayError('setup_invalid')
                    for value in masks:
                        shifted = value // (value & -value)
                        if shifted & (shifted + 1):
                            raise MenuDisplayError('setup_invalid')
                    found = masks
            pos += nvisuals * 24
        if found is None:
            raise MenuDisplayError('setup_invalid')
        if index == 0:
            chosen = (root, cmap, visual, depth, found)
    if pos != len(data):
        raise MenuDisplayError('setup_invalid')
    return base, mask, maximum, low, high, chosen


def _setup_screen_size(data):
    """Extract root screen width/height from a validated X11 setup response."""
    vendor_len = struct.unpack_from('<H', data, 16)[0]
    formats = data[21]
    pos = 32 + ((vendor_len + 3) & ~3) + formats * 8
    return struct.unpack_from('<HH', data, pos + 20)


class Screen:
    def __init__(self, font, labels=None, subtitle='R36S PORT'):
        self.socket = None
        self.window = self.gc = self.pixmap = None
        self.width, self.height = WIDTH, HEIGHT
        self.font = dict(font)
        self.labels = tuple(labels) if labels is not None else ()
        self._raw_subtitle = str(subtitle).upper()
        self.subtitle = self._raw_subtitle[:WIDTH // 18]
        self._buffer = bytearray()
        self._sequence = 0
        self._menu = None
        self._held = set()
        self._release = None
        self._keys = {}
        self._initializing = True
        self._mapped = self._exposed = False
        self._pending = []
        if ' ' not in self.font:
            raise ValueError('a space glyph required')
        for glyph in self.font.values():
            if not isinstance(glyph, str) or len(glyph) != 14:
                raise ValueError('font must contain seven hex rows')
            try:
                if any(int(glyph[i:i + 2], 16) > 31 for i in range(0, 14, 2)):
                    raise ValueError('font row outside five pixels')
            except ValueError:
                raise ValueError('invalid 5x7 font') from None
        stage = 'auth_failed'
        try:
            status, cookie = x11_probe._auth_status()
            if status != 'ready' or not isinstance(cookie, bytes) or len(cookie) != 16:
                raise MenuDisplayError('auth_failed')
            stage = 'connect_failed'
            deadline = time.monotonic() + TIMEOUT
            if not hasattr(socket, 'AF_UNIX'):
                raise MenuDisplayError('connect_failed')
            self.socket = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            self.socket.settimeout(self._remaining(deadline))
            self.socket.connect('/tmp/.X11-unix/X0')
            stage = 'setup_invalid'
            name = x11_probe.AUTH_NAME
            self._send(struct.pack('<BBHHHHH', ord('l'), 0, 11, 0, len(name), len(cookie), 0) + _pad(name) + _pad(cookie), deadline)
            header = self._receive(8, deadline)
            status, _, major, minor, units = struct.unpack('<BBHHH', header)
            if status in (0, 2):
                raise MenuDisplayError('auth_failed')
            if status != 1 or major != 11 or minor != 0 or units < 8:
                raise MenuDisplayError('setup_invalid')
            setup_data = self._receive(units * 4, deadline)
            setup = _setup(setup_data)
            self.width, self.height = _setup_screen_size(setup_data)
            _, compact, px = self._layout_params()
            max_sub = (self.width - 24) // (6 * px) if compact else self.width // (6 * px)
            self.subtitle = self._raw_subtitle[:max(1, max_sub)]
            base, mask, self.maximum, self.low, self.high, root = setup
            self.root, self.colormap, self.visual, self.depth, self.masks = root
            bit1 = mask & -mask
            bit2 = (mask ^ bit1) & -(mask ^ bit1)
            self.window, self.gc = base | bit1, base | bit2
            # Two available resource bits yield three distinct nonzero IDs.
            self.pixmap = base | bit1 | bit2
            stage = 'window_failed'
            self._keyboard(deadline)
            # Managed InputOutput window: override_redirect is deliberately absent.
            event_mask = 1 | 2 | (1 << 15) | (1 << 16) | (1 << 17)
            self._request(1, self.depth, struct.pack('<IIhhHHHHIIIII', self.window, self.root,
                          0, 0, self.width, self.height, 0, 1, self.visual,
                          2 | 2048 | 8192, self._pixel((12, 16, 24)), event_mask, self.colormap), deadline)
            self._property(39, b'Might and Magic VI', deadline)  # WM_NAME / STRING
            self._property(67, b'MM6.exe\0MM6.exe\0', deadline)  # WM_CLASS
            # Compose off-screen at the window's depth; the same GC can serve
            # both drawables. graphics_exposures=False avoids CopyArea events.
            self._request(53, self.depth, struct.pack('<IIHH', self.pixmap, self.window, self.width, self.height), deadline)
            self._request(55, 0, struct.pack('<IIIII', self.gc, self.window, 4 | 65536, 0, 0), deadline)
            self._request(8, 0, struct.pack('<I', self.window), deadline)
            self._roundtrip(deadline)
            stage = 'not_visible'
            while not (self._mapped and self._exposed):
                self._event(self._frame(deadline))
            reply = self._reply(3, struct.pack('<I', self.window), deadline)
            if len(reply) != 44 or reply[26] != 2:
                raise MenuDisplayError('not_visible')
            # Snapshot server key state after mapping: held Enter must be released.
            reply = self._reply(44, b'', deadline)
            if len(reply) != 40:
                raise MenuDisplayError('protocol_error')
            mask = reply[8:]
            for code, action in self._keys.items():
                if action == 'accept' and code < len(mask) * 8 and (mask[code // 8] & (1 << (code % 8))):
                    self._held.add(code)
                    self._release = action
            self._initializing = False
        except (MenuDisplayError, socket.error):
            self.close()
            raise
        except Exception:
            self.close()
            raise MenuDisplayError(stage) from None

    def _remaining(self, deadline):
        rem = deadline - time.monotonic()
        if rem <= 0:
            raise MenuDisplayError('timeout')
        return rem

    def _send(self, data, deadline):
        total = 0
        while total < len(data):
            self.socket.settimeout(self._remaining(deadline))
            sent = self.socket.send(data[total:])
            if not sent:
                raise MenuDisplayError('disconnected')
            total += sent

    def _receive(self, count, deadline):
        chunks = []
        received = 0
        while received < count:
            self.socket.settimeout(self._remaining(deadline))
            chunk = self.socket.recv(count - received)
            if not chunk:
                raise MenuDisplayError('disconnected')
            chunks.append(chunk)
            received += len(chunk)
        return b''.join(chunks)

    def _frame(self, deadline):
        while len(self._buffer) < 32:
            self.socket.settimeout(self._remaining(deadline))
            chunk = self.socket.recv(4096)
            if not chunk:
                raise MenuDisplayError('disconnected')
            self._buffer.extend(chunk)
        size = 32
        if self._buffer[0] == 1:
            size += struct.unpack_from('<I', self._buffer, 4)[0] * 4
        if size > MAX_FRAME:
            raise MenuDisplayError('protocol_error')
        while len(self._buffer) < size:
            self.socket.settimeout(self._remaining(deadline))
            chunk = self.socket.recv(min(4096, size - len(self._buffer)))
            if not chunk:
                raise MenuDisplayError('disconnected')
            self._buffer.extend(chunk)
        frame = bytes(self._buffer[:size])
        del self._buffer[:size]
        return frame

    def _request(self, opcode, detail, body, deadline):
        body = _pad(body)
        units = 1 + len(body) // 4
        if units > self.maximum or units > 65535:
            raise MenuDisplayError('protocol_error')
        self._sequence = (self._sequence + 1) & 65535
        self._send(struct.pack('<BBH', opcode, detail, units) + body, deadline)
        return self._sequence

    def _reply(self, opcode, body, deadline):
        self._request(opcode, 0, body, deadline)
        seq = self._sequence
        for _ in range(MAX_EVENTS):
            frame = self._frame(deadline)
            kind = frame[0]
            if kind == 1 and struct.unpack_from('<H', frame, 2)[0] == seq:
                return frame
            if kind == 0 and struct.unpack_from('<H', frame, 2)[0] == seq:
                raise MenuDisplayError('protocol_error')
            self._event(frame)
        raise MenuDisplayError('protocol_error')

    def _roundtrip(self, deadline):
        # Roundtrip forces server synchronization, catching errors synchronously.
        self._reply(43, b'', deadline)

    def _property(self, prop, value, deadline):
        body = struct.pack('<IIBB2xII', self.window, prop, 31, 8, len(value), len(value))
        self._request(18, 0, body + _pad(value), deadline)

    def _keyboard(self, deadline):
        reply = self._reply(101, struct.pack('<BB2x', self.low, self.high - self.low + 1), deadline)
        per = reply[1]
        keys = {}
        for code, sym in enumerate(struct.iter_unpack('<%sI' % per, reply[32:]), self.low):
            for ks in sym[:2]:
                if ks in KEYSYMS:
                    keys[code] = KEYSYMS[ks]
                    break
        self._keys = keys

    def _event(self, frame):
        kind = frame[0] & 0x7f
        if kind == 12:  # Expose
            if struct.unpack_from('<I', frame, 4)[0] == self.window:
                self._exposed = True
                if not self._initializing:
                    self._repaint = True
        elif kind == 19:  # MapNotify
            if struct.unpack_from('<I', frame, 8)[0] == self.window:
                self._mapped = True
        elif kind == 2:  # KeyPress
            code = frame[1]
            if code in self._keys and code not in self._held:
                self._held.add(code)
                action = self._keys[code]
                if not self._initializing and (action != self._release or action not in ('accept', 'cancel')):
                    self._pending.append(action)
        elif kind == 3:  # KeyRelease
            code = frame[1]
            self._held.discard(code)
            if code in self._keys and self._keys[code] == self._release:
                self._release = None
        elif kind == 34:  # MappingNotify
            if not self._initializing:
                self._remap = True

    def _pixel(self, rgb):
        result = 0
        for component, mask in zip(rgb, self.masks):
            bit = mask & -mask
            result |= ((component * (mask // bit) + 127) // 255) * bit
        return result

    def _layout_params(self):
        """Return (scale, compact, px) matching the active X11 screen dimensions."""
        if self.width >= WIDTH and self.height >= HEIGHT:
            scale = 2 if (self.width >= WIDTH * 2 and self.height >= HEIGHT * 2) else 1
            return scale, False, 3 * scale
        px = 2 if (self.width >= 440 and self.height >= 300) else 1
        return 1, True, px

    def _rectangles(self, rectangles, color, deadline):
        if not rectangles:
            return
        self._request(56, 0, struct.pack('<III', self.gc, 4, self._pixel(color)), deadline)
        batch = min(2048, (self.maximum - 3) // 2)
        for start in range(0, len(rectangles), batch):
            body = bytearray(struct.pack('<II', self.pixmap, self.gc))
            for x, y, width, height in rectangles[start:start + batch]:
                if x < 0 or y < 0 or width <= 0 or height <= 0 or x + width > self.width or y + height > self.height:
                    raise ValueError('rectangle outside menu')
                body.extend(struct.pack('<hhHH', x, y, width, height))
            self._request(70, 0, body, deadline)

    def _text(self, x, y, text, color, deadline, clip=None, px_size=3):
        rectangles = []
        adv = 6 * px_size
        for char in text:
            glyph = self.font.get(char, self.font.get(' ', '00000000000000'))
            for row in range(7):
                bits = int(glyph[row * 2:row * 2 + 2], 16)
                for col in range(5):
                    if bits & (1 << (4 - col)):
                        px = x + col * px_size
                        py = y + row * px_size
                        if 0 <= px < self.width and 0 <= py < self.height:
                            if clip is None or (clip[0] <= px and px + px_size <= clip[1]):
                                rectangles.append((px, py, min(px_size, self.width - px), min(px_size, self.height - py)))
            x += adv
        self._rectangles(rectangles, color, deadline)

    def draw(self, menu):
        if self.socket is None:
            raise MenuDisplayError('protocol_error')
        self._menu = menu
        self._repaint = False
        deadline = time.monotonic() + TIMEOUT

        screen_type = getattr(menu, 'screen', 'main')
        scale, compact, px = self._layout_params()
        adv = 6 * px

        def draw_text(tx, ty, text, color, clip=None):
            self._text(tx, ty, text, color, deadline, clip=clip, px_size=px)

        if screen_type == 'main':
            rows = (
                'START GAME',
                'OPTIONS',
                'EXIT TO SYSTEM',
            )
            sub = self.subtitle
        elif screen_type == 'options':
            overlay_lbl = getattr(menu, 'overlay_label', 'OFF')
            rows = (
                'PERF OVERLAY: ' + overlay_lbl,
                'CONTROLLER SETUP',
                'BACK',
            )
            sub = 'OPTIONS'
        elif screen_type == 'controller':
            mode_lbl = getattr(menu, 'controller_mode_label', 'AUTO')
            rows = (
                'MODE: ' + mode_lbl,
                'ASSIGN BUTTONS',
                'BACK',
            )
            sub = 'CONTROLLER SETUP'
        elif screen_type == 'calibrate':
            target_lbl = getattr(menu, 'calib_target_label', 'BUTTON')
            rem = getattr(menu, 'calib_seconds_left', 5)
            step_idx = getattr(menu, 'calib_step', 0) + 1
            step_tot = getattr(menu, 'calib_total_steps', 21)
            held = getattr(menu, 'calib_held_code', None) is not None
            is_stick = 'STICK' in target_lbl
            if held:
                prompt = 'RELEASE STICK' if is_stick else 'RELEASE BUTTON'
            else:
                prompt = ('PUSH: ' if is_stick else 'PRESS: ') + target_lbl
            rows = (
                prompt,
                'TIMEOUT: ' + str(rem) + 'S - WAIT TO SKIP',
                'STEP ' + str(step_idx) + ' OF ' + str(step_tot),
            )
            sub = 'CONTROLLER CALIBRATION'
        else:
            raise ValueError('invalid menu screen')

        if menu.row not in range(len(rows)):
            raise ValueError('invalid menu selection')

        # Background
        self._rectangles([(0, 0, self.width, self.height)], (12, 10, 10), deadline)

        if not compact:
            ox = (self.width - WIDTH * scale) // 2
            oy = (self.height - HEIGHT * scale) // 2
            title_x = ox + (WIDTH * scale - len('MIGHT AND MAGIC VI') * adv) // 2
            title_y = oy + 26 * scale
            sub_x = ox + (WIDTH * scale - len(sub) * adv) // 2
            sub_y = oy + 60 * scale
            div_x, div_w = ox + 40 * scale, 560 * scale
            h_div1_y, h_div2_y = oy + 94 * scale, oy + 97 * scale
            box_x, box_w, box_h = ox + 34 * scale, 572 * scale, 32 * scale
            box_pad_y = 4 * scale
            row_x = ox + 46 * scale
            row_y0 = oy + (130 if len(rows) <= 3 else 102) * scale
            row_step = (58 if len(rows) <= 3 else (46 if len(rows) <= 5 else 36)) * scale
            f_div1_y, f_div2_y = oy + 330 * scale, oy + 332 * scale
            footer_ys = (oy + 348 * scale, oy + 382 * scale, oy + 416 * scale)
            border_t = 2 * scale

            # Outer decorative frame (burnished gold)
            self._rectangles([
                (ox + 6 * scale, oy + 6 * scale, (WIDTH - 12) * scale, border_t),
                (ox + 6 * scale, oy + (HEIGHT - 8) * scale, (WIDTH - 12) * scale, border_t),
                (ox + 6 * scale, oy + 6 * scale, border_t, (HEIGHT - 12) * scale),
                (ox + (WIDTH - 8) * scale, oy + 6 * scale, border_t, (HEIGHT - 12) * scale),
            ], (140, 105, 35), deadline)

            # Inner decorative frame (deep royal blue)
            self._rectangles([
                (ox + 12 * scale, oy + 12 * scale, (WIDTH - 24) * scale, 1),
                (ox + 12 * scale, oy + (HEIGHT - 13) * scale, (WIDTH - 24) * scale, 1),
                (ox + 12 * scale, oy + 12 * scale, 1, (HEIGHT - 24) * scale),
                (ox + (WIDTH - 13) * scale, oy + 12 * scale, 1, (HEIGHT - 24) * scale),
            ], (25, 45, 95), deadline)
        else:
            title_x = max(16, (self.width - len('MIGHT AND MAGIC VI') * adv) // 2)
            title_y = 18 if px == 2 else 12
            sub_x = max(16, (self.width - len(sub) * adv) // 2)
            sub_y = title_y + 7 * px + (6 if px == 2 else 4)
            div_x, div_w = 24, self.width - 48
            h_div1_y = sub_y + 7 * px + (6 if px == 2 else 4)
            h_div2_y = h_div1_y + 3
            footer_line_h = 7 * px + (6 if px == 2 else 4)
            footer_ys = tuple(self.height - 18 - (3 - idx) * footer_line_h for idx in range(3))
            f_div1_y = footer_ys[0] - 10
            f_div2_y = f_div1_y + 2
            row_y0 = h_div2_y + (10 if px == 2 else 6)
            row_step = max(7 * px + 6, (f_div1_y - row_y0 - 4) // max(1, len(rows)))
            box_x = 18
            box_w = self.width - 36
            box_pad_y = 3 if px == 2 else 2
            box_h = 7 * px + box_pad_y * 2
            row_x = box_x + 8
            border_t = 1

        # Header titles
        draw_text(title_x, title_y, 'MIGHT AND MAGIC VI', (235, 195, 60))
        draw_text(sub_x, sub_y, sub, (120, 175, 235))

        # Decorative header divider lines
        self._rectangles([(div_x, h_div1_y, div_w, 2 if not compact else 1)], (160, 125, 45), deadline)
        self._rectangles([(div_x, h_div2_y, div_w, 1)], (25, 45, 95), deadline)

        # Highlight background box for selected row (skip on calibrate screen)
        if screen_type != 'calibrate':
            sel_y = row_y0 + row_step * menu.row
            self._rectangles([(box_x, sel_y - box_pad_y, box_w, box_h)], (18, 28, 54), deadline)
            self._rectangles([
                (box_x, sel_y - box_pad_y, box_w, border_t),
                (box_x, sel_y - box_pad_y + box_h - border_t, box_w, border_t),
                (box_x, sel_y - box_pad_y, border_t, box_h),
                (box_x + box_w - border_t, sel_y - box_pad_y, border_t, box_h),
            ], (210, 170, 60), deadline)

        # Draw rows text
        for i, label in enumerate(rows):
            is_sel = (i == menu.row) and (screen_type != 'calibrate')
            prefix = '> ' if is_sel else '  '
            color = (255, 225, 100) if is_sel else (185, 175, 160)
            y = row_y0 + row_step * i
            if screen_type == 'controller' and i == 1 and getattr(menu, 'controller_mode', 'auto') != 'manual':
                draw_text(row_x, y, '  ' + label, (95, 90, 85))
            elif screen_type == 'calibrate' and i == 0:
                draw_text(row_x, y, '  ' + label, (255, 225, 100))
            else:
                draw_text(row_x, y, prefix + label, color)

        # Decorative footer divider lines
        self._rectangles([(div_x, f_div1_y, div_w, 1)], (25, 45, 95), deadline)
        self._rectangles([(div_x, f_div2_y, div_w, 2 if not compact else 1)], (160, 125, 45), deadline)

        # Footer control instructions
        if screen_type == 'calibrate':
            footer_labels = (
                'PRESS AND RELEASE TO BIND',
                'WAIT 5S TO SKIP BUTTON',
                'HOLD SELECT+START: CANCEL',
            )
        elif screen_type == 'main':
            footer_labels = (
                'DPAD / ARROWS: NAVIGATE',
                'A / START / ENTER: SELECT',
                'B / SELECT / ESC: QUIT',
            )
        else:
            footer_labels = (
                'DPAD / ARROWS: NAVIGATE / CHANGE',
                'A / START / ENTER: SELECT',
                'B / SELECT / ESC: BACK',
            )
        footer_color = (140, 130, 120)
        for fy, label in zip(footer_ys, footer_labels):
            draw_text(row_x, fy, label, footer_color)

        # Publish only the complete frame, in one core-X11 CopyArea request.
        self._request(62, 0, struct.pack('<IIIhhhhHH', self.pixmap, self.window,
                      self.gc, 0, 0, 0, 0, self.width, self.height), deadline)
        self._roundtrip(deadline)

    def actions(self):
        if self.socket is None:
            raise MenuDisplayError('protocol_error')
        deadline = time.monotonic() + TIMEOUT
        for _ in range(MAX_EVENTS):
            if not self._buffer and not select.select([self.socket], [], [], 0)[0]:
                break
            frame = self._frame(deadline)
            if frame[0] == 1:
                raise MenuDisplayError('protocol_error')
            self._event(frame)
        else:
            raise MenuDisplayError('protocol_error')
        if getattr(self, '_remap', False):
            self._remap = False
            self._keyboard(deadline)
        if getattr(self, '_repaint', False):
            self._repaint = False
            if self._menu is not None:
                self.draw(self._menu)
        result, self._pending = self._pending, []
        return result

    def close(self):
        client, self.socket = self.socket, None
        if client is not None:
            client.close()
        self.window = self.gc = self.pixmap = None
