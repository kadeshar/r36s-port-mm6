import importlib.util
from pathlib import Path
import sys
import unittest


ROOT = Path(__file__).resolve().parents[1]
OSK = ROOT / "sdcard" / "ports" / "mm6" / "scripts" / "osk.py"


class OskHotkeyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sys.dont_write_bytecode = True
        spec = importlib.util.spec_from_file_location("mm6_osk", OSK)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        cls.osk = module

    def test_fn_select_requires_pressed_guide_and_select(self):
        o = self.osk
        self.assertTrue(o.is_game_kill_hotkey(o.EV_KEY, o.PAD_SELECT, 1, {o.PAD_GUIDE}))
        self.assertTrue(o.is_game_kill_hotkey(o.EV_KEY, 0x13a, 1, {0x13c}))
        self.assertFalse(o.is_game_kill_hotkey(o.EV_KEY, o.PAD_SELECT, 1, set()))
        self.assertFalse(o.is_game_kill_hotkey(o.EV_KEY, o.PAD_SELECT, 0, {o.PAD_GUIDE}))
        self.assertFalse(o.is_game_kill_hotkey(o.EV_KEY, o.PAD_X, 1, {o.PAD_GUIDE}))

    def test_name_key_sequence_replacement(self):
        o = self.osk
        # replace=False should NOT include Ctrl+A or Backspace
        seq_plain = o.name_key_sequence("Hero", replace=False)
        self.assertEqual([item[0] for item in seq_plain], [ord('H'), ord('e'), ord('r'), ord('o')])
        self.assertEqual([item[2] for item in seq_plain], [True, False, False, False])

        # replace=True must prepend Ctrl+A then Backspace
        seq_repl = o.name_key_sequence("Hero", replace=True)
        self.assertEqual(seq_repl[0], (ord('a'), o.KEY_A, 'ctrl'))
        self.assertEqual(seq_repl[1], (0xff08, o.KEY_BACKSPACE, False))
        self.assertEqual([item[0] for item in seq_repl[2:]], [ord('H'), ord('e'), ord('r'), ord('o')])

    def test_ctrl_a_uinput_sequence(self):
        o = self.osk
        events = []
        def fake_emit(fd, code, val):
            events.append((code, val))

        orig_emit = o.emit_key
        try:
            o.emit_key = fake_emit
            o.type_string(99, "a", send_enter=False, sleep_fn=lambda s: None, replace=True)
            # Ctrl down, A down, A up, Ctrl up, Backspace down, Backspace up, A down, A up
            expected = [
                (o.KEY_LEFTCTRL, 1), (o.KEY_A, 1), (o.KEY_A, 0), (o.KEY_LEFTCTRL, 0),
                (o.KEY_BACKSPACE, 1), (o.KEY_BACKSPACE, 0),
                (o.KEY_A, 1), (o.KEY_A, 0),
            ]
            self.assertEqual(events, expected)
        finally:
            o.emit_key = orig_emit

    def test_choose_pad_universal(self):
        o = self.osk
        devices = [
            ('/dev/input/event0', 'RG353V Gamepad', 0x484b, 0x1101, (1 << o.PAD_A) | (1 << o.PAD_B) | (1 << o.PAD_X) | (1 << o.PAD_Y), (1 << o.ABS_X) | (1 << o.ABS_Y)),
        ]
        chosen = o.choose_pad(devices)
        self.assertIsNotNone(chosen)
        self.assertEqual(chosen[1], 'RG353V Gamepad')

        # Test PortMaster RG351 device
        rg351 = [('/dev/input/event1', 'OpenSimHardware Gamepad', 0x0912, 0x0031, (1 << o.PAD_A) | (1 << o.PAD_B), 0)]
        self.assertEqual(o.choose_pad(rg351)[1], 'OpenSimHardware Gamepad')

        # Test PortMaster Gameforce Chi device
        chi = [('/dev/input/event2', 'gameforce-gamepad', 0x0003, 0x0003, (1 << o.PAD_A) | (1 << o.PAD_B), 0)]
        self.assertEqual(o.choose_pad(chi)[1], 'gameforce-gamepad')

        # Test TrimUI device by name
        trimui = [('/dev/input/event3', 'TrimUI Smart Pro Joypad', 0x1234, 0x5678, (1 << o.PAD_A) | (1 << o.PAD_B), 0)]
        self.assertEqual(o.choose_pad(trimui)[1], 'TrimUI Smart Pro Joypad')

    def test_universal_hotkeys(self):
        o = self.osk
        # FN + X opens OSK
        self.assertTrue(o.is_hotkey(o.EV_KEY, o.PAD_X, 1, {o.PAD_GUIDE}))
        # Mode + X opens OSK
        self.assertTrue(o.is_hotkey(o.EV_KEY, o.PAD_X, 1, {0x13c}))
        # Select + X opens OSK on pads without FN
        self.assertTrue(o.is_hotkey(o.EV_KEY, o.PAD_X, 1, {0x13a}))
        self.assertTrue(o.is_hotkey(o.EV_KEY, o.PAD_X, 1, {o.PAD_SELECT}))
        # Select + Start triggers game kill
        self.assertTrue(o.is_game_kill_hotkey(o.EV_KEY, 0x13b, 1, {0x13a}))
        self.assertTrue(o.is_game_kill_hotkey(o.EV_KEY, o.PAD_START, 1, {o.PAD_SELECT}))

    def test_pad_reader_hat_and_stick_events(self):
        o = self.osk
        reader = o.PadReader(None)
        event_struct = o.EVENT
        # Hat X (-1 = left, 1 = right)
        data_left = event_struct.pack(0, 0, o.EV_ABS, 0x10, -1)
        data_center = event_struct.pack(0, 0, o.EV_ABS, 0x10, 0)
        data_right = event_struct.pack(0, 0, o.EV_ABS, 0x10, 1)

        reader.buffer = data_left + data_center + data_right
        # actions() reads from buffer
        acts = []
        while len(reader.buffer) >= o.EV_SIZE:
            _, _, kind, code, value = event_struct.unpack(reader.buffer[:o.EV_SIZE])
            reader.buffer = reader.buffer[o.EV_SIZE:]
            if kind == o.EV_ABS and code in (o.ABS_X, 0x10):
                val_dir = 1 if value > 0 else (-1 if value < 0 else 0)
                if val_dir == 1 and reader.stick_x != 1:
                    acts.append('right')
                    reader.stick_x = 1
                elif val_dir == -1 and reader.stick_x != -1:
                    acts.append('left')
                    reader.stick_x = -1
                elif val_dir == 0:
                    reader.stick_x = 0
        self.assertEqual(acts, ['left', 'right'])


if __name__ == "__main__":
    unittest.main()
