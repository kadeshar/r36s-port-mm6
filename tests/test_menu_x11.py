"""Tests for menu_x11.py X11 client, layout adaptation across resolutions, and screens."""
import struct
import sys
from pathlib import Path
import unittest
from unittest import mock

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "sdcard" / "ports" / "mm6" / "scripts"
sys.path.insert(0, str(SCRIPTS))

import menu_x11 as x11
from start_menu import FONT, Menu


def setup_body(width=640, height=480):
    body = bytearray(32)
    struct.pack_into('<IIIIHH', body, 0, 1, 0x200000, 0x1fffff, 0, 0, 4096)
    body[20:28] = bytes((1, 1, 0, 0, 32, 32, 8, 255))
    body += bytes((24, 32, 32, 0, 0, 0, 0, 0))
    root = bytearray(40)
    struct.pack_into('<II', root, 0, 0x100, 0x20)
    struct.pack_into('<HHHH', root, 20, width, height, 160, 120)
    struct.pack_into('<I', root, 32, 0x21)
    root[38:40] = bytes((24, 1))
    body += root + struct.pack('<BxH4x', 24, 1)
    body += struct.pack('<IBBHIIII', 0x21, 4, 8, 256, 0xff0000, 0xff00, 0xff, 0)
    return bytes(body)


def reply(sequence, body=b'', detail=0):
    result = bytearray(32)
    struct.pack_into('<BBHI', result, 0, 1, detail, sequence, len(body) // 4)
    return bytes(result) + body


def event(kind, window, key=0, stamp=0):
    result = bytearray(32)
    result[0:2] = bytes((kind, key))
    if kind in (2, 3):
        struct.pack_into('<I', result, 4, stamp)
    offset = 4 if kind == 12 else 12 if kind in (2, 3) else 8
    struct.pack_into('<I', result, offset, window)
    return bytes(result)


class FakeSocket:
    def __init__(self, setup):
        self.incoming = bytearray()
        self.requests = []
        self.connected = None
        self.closed = False
        self.sequence = 0
        self.setup = setup
        self.timeouts = []

    def connect(self, path):
        self.connected = path

    def settimeout(self, timeout):
        self.timeouts.append(timeout)

    def send(self, data):
        self.sendall(data)
        return len(data)

    def sendall(self, data):
        data = bytes(data)
        self.requests.append(data)
        if data[0] == ord('l') and len(self.requests) == 1:
            self.incoming.extend(struct.pack('<BBHHH', 1, 0, 11, 0, len(self.setup) // 4) + self.setup)
            return
        self.sequence = (self.sequence + 1) & 65535
        opcode, detail, units = struct.unpack_from('<BBH', data)
        assert len(data) == units * 4
        if opcode == 1:
            self.window = struct.unpack_from('<I', data, 4)[0]
        elif opcode == 101:
            low, count = data[4:6]
            mapping = {38: 0xff0d, 40: 0xff52, 41: 0xff1b, 42: 0x20}
            self.incoming.extend(reply(self.sequence, b''.join(struct.pack('<I', mapping.get(k, 0)) for k in range(low, low + count)), 1))
        elif opcode == 8:
            self.incoming.extend(event(19, self.window))
            self.incoming.extend(event(12, self.window))
        elif opcode == 43:
            self.incoming.extend(reply(self.sequence))
        elif opcode == 3:
            response = bytearray(reply(self.sequence, bytes(12)))
            response[26] = 2  # Viewable
            self.incoming.extend(response)
        elif opcode == 44:
            response = bytearray(reply(self.sequence, bytes(8)))
            self.incoming.extend(response)

    def recv(self, count):
        chunk = self.incoming[:count]
        del self.incoming[:count]
        return bytes(chunk)

    def close(self):
        self.closed = True


class MenuX11Tests(unittest.TestCase):
    def test_setup_screen_size_extraction(self):
        for w, h in ((640, 480), (720, 720), (854, 480), (1280, 720), (480, 320)):
            setup_bytes = setup_body(w, h)
            extracted_w, extracted_h = x11._setup_screen_size(setup_bytes)
            self.assertEqual((extracted_w, extracted_h), (w, h))

    def test_layout_params_scaling(self):
        screen = x11.Screen.__new__(x11.Screen)

        # Standard R36S 640x480
        screen.width, screen.height = 640, 480
        scale, compact, px = screen._layout_params()
        self.assertEqual(scale, 1)
        self.assertFalse(compact)
        self.assertEqual(px, 3)

        # RGB30 720x720
        screen.width, screen.height = 720, 720
        scale, compact, px = screen._layout_params()
        self.assertEqual(scale, 1)
        self.assertFalse(compact)
        self.assertEqual(px, 3)

        # High-res 1280x960
        screen.width, screen.height = 1280, 960
        scale, compact, px = screen._layout_params()
        self.assertEqual(scale, 2)
        self.assertFalse(compact)
        self.assertEqual(px, 6)

        # Small 480x320
        screen.width, screen.height = 480, 320
        scale, compact, px = screen._layout_params()
        self.assertEqual(scale, 1)
        self.assertTrue(compact)
        self.assertEqual(px, 2)

    def test_draw_all_screens_within_bounds(self):
        for w, h in ((640, 480), (720, 720), (854, 480), (1280, 720), (480, 320)):
            with self.subTest(width=w, height=h):
                server = FakeSocket(setup=setup_body(w, h))
                with mock.patch.object(x11.x11_probe, '_auth_status', return_value=('ready', b'k' * 16)), \
                     mock.patch.object(x11.socket, 'socket', return_value=server), \
                     mock.patch.object(x11.socket, 'AF_UNIX', 1, create=True):
                    screen = x11.Screen(FONT, subtitle='R36S PORT 1.0-test.1')

                try:
                    self.assertEqual((screen.width, screen.height), (w, h))
                    menu = Menu()

                    # 1. Main screen draw
                    menu.screen = 'main'
                    menu.row = 0
                    screen.draw(menu)

                    # 2. Options screen draw
                    menu.screen = 'options'
                    menu.row = 0
                    screen.draw(menu)

                    # 3. Controller screen draw
                    menu.screen = 'controller'
                    menu.row = 0
                    screen.draw(menu)

                    # 4. Calibrate screen draw
                    menu.screen = 'calibrate'
                    menu.row = 0
                    screen.draw(menu)

                    # Verify rectangles were within window dimensions
                    draws = [p for p in server.requests if p[0] == 70]
                    self.assertTrue(draws)
                    for packet in draws:
                        for offset in range(12, len(packet), 8):
                            rx, ry, rw, rh = struct.unpack_from('<hhHH', packet, offset)
                            self.assertTrue(0 <= rx < w, f"rx={rx} outside 0..{w}")
                            self.assertTrue(0 <= ry < h, f"ry={ry} outside 0..{h}")
                            self.assertTrue(rw > 0 and rh > 0)
                            self.assertTrue(rx + rw <= w, f"rx+rw={rx+rw} > {w}")
                            self.assertTrue(ry + rh <= h, f"ry+rh={ry+rh} > {h}")
                finally:
                    screen.close()


if __name__ == '__main__':
    unittest.main()
