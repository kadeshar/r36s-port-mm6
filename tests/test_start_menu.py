"""Tests for start_menu.py model logic and font integrity."""
import os
import sys
from pathlib import Path
import unittest

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "sdcard" / "ports" / "mm6" / "scripts"
sys.path.insert(0, str(SCRIPTS))

import start_menu


class StartMenuTests(unittest.TestCase):
    def test_version_pin(self):
        self.assertEqual(start_menu.PORT_VERSION, '1.0-test.1')

    def test_font_contains_all_menu_characters(self):
        # Every character in every label, level, and version subtitle must exist in FONT
        subtitle = ('R36S PORT ' + start_menu.PORT_VERSION).upper()
        for ch in subtitle:
            self.assertIn(ch, start_menu.FONT, f"Character {ch!r} from subtitle {subtitle!r} not in FONT")
        for level in start_menu.OVERLAY_LEVELS:
            for ch in level:
                self.assertIn(ch, start_menu.FONT, f"Character {ch!r} from level {level!r} not in FONT")
        for text in ('PERF OVERLAY: ', 'START GAME', 'EXIT TO SYSTEM', '> ', '  '):
            for ch in text:
                self.assertIn(ch, start_menu.FONT, f"Character {ch!r} from text {text!r} not in FONT")

    def test_menu_model_defaults(self):
        orig_load = start_menu.load_config
        try:
            start_menu.load_config = lambda: {'fps': '0'}
            model = start_menu.MenuModel()
            self.assertEqual(model.row, 1)  # default focus on "START GAME"
            self.assertEqual(model.fps_level, 0)
            self.assertEqual(model.overlay_label, 'OFF')
            self.assertFalse(model.fps)
            self.assertIsNone(model.result)
        finally:
            start_menu.load_config = orig_load

    def test_menu_model_config_loading(self):
        orig_load = start_menu.load_config
        try:
            start_menu.load_config = lambda: {'fps': '2'}
            model = start_menu.MenuModel()
            self.assertEqual(model.row, 1)
            self.assertEqual(model.fps_level, 2)
            self.assertEqual(model.overlay_label, 'LEVEL 2')
            self.assertTrue(model.fps)

            start_menu.load_config = lambda: {'fps': '4'}
            model = start_menu.MenuModel()
            self.assertEqual(model.fps_level, 4)
            self.assertEqual(model.overlay_label, 'LEVEL 4')
        finally:
            start_menu.load_config = orig_load

    def test_menu_model_overlay_cycling(self):
        orig_load = start_menu.load_config
        try:
            start_menu.load_config = lambda: {'fps': '0'}
            model = start_menu.MenuModel()
            model.row = 0  # Focus on PERF OVERLAY

            # Right cycles forwards: 0 -> 1 -> 2 -> 3 -> 4 -> 0
            model.action('right')
            self.assertEqual(model.fps_level, 1)
            model.action('right')
            self.assertEqual(model.fps_level, 2)
            model.action('right')
            self.assertEqual(model.fps_level, 3)
            model.action('right')
            self.assertEqual(model.fps_level, 4)
            model.action('right')
            self.assertEqual(model.fps_level, 0)

            # Left cycles backwards: 0 -> 4 -> 3
            model.action('left')
            self.assertEqual(model.fps_level, 4)
            model.action('left')
            self.assertEqual(model.fps_level, 3)

            # Accept toggles between 0 and 1
            model.fps_level = 0
            model.action('accept')
            self.assertEqual(model.fps_level, 1)
            model.action('accept')
            self.assertEqual(model.fps_level, 0)
        finally:
            start_menu.load_config = orig_load

    def test_menu_model_navigation_and_actions(self):
        orig_load = start_menu.load_config
        try:
            start_menu.load_config = lambda: {'fps': '0'}
            model = start_menu.MenuModel()
            self.assertEqual(model.row, 1)  # START GAME

            # Navigation
            model.action('down')
            self.assertEqual(model.row, 2)  # EXIT TO SYSTEM
            model.action('down')
            self.assertEqual(model.row, 0)  # PERF OVERLAY
            model.action('up')
            self.assertEqual(model.row, 2)  # EXIT TO SYSTEM
            model.action('up')
            self.assertEqual(model.row, 1)  # START GAME

            # Accept on START GAME launches
            model.action('accept')
            self.assertEqual(model.result, 'launch')

            # Reset model and test exit
            model = start_menu.MenuModel()
            model.row = 2
            model.action('accept')
            self.assertEqual(model.result, 'cancel')

            # Reset model and test cancel action
            model = start_menu.MenuModel()
            model.action('cancel')
            self.assertEqual(model.result, 'cancel')
        finally:
            start_menu.load_config = orig_load

    def test_universal_pad_actions(self):
        actions = start_menu.get_pad_actions()
        # Standard buttons: BTN_START (0x13b), BTN_SELECT (0x13a), keyboard arrows (103, 108, 105, 106)
        self.assertEqual(actions[0x13b], 'accept')
        self.assertEqual(actions[0x13a], 'cancel')
        self.assertEqual(actions[103], 'up')
        self.assertEqual(actions[108], 'down')
        self.assertEqual(actions[105], 'left')
        self.assertEqual(actions[106], 'right')
        self.assertEqual(actions[28], 'accept')  # Enter
        self.assertEqual(actions[1], 'cancel')   # Esc

    def test_swap_ab_support(self):
        orig_env = os.environ.get('MM6_SWAP_AB')
        try:
            os.environ['MM6_SWAP_AB'] = '1'
            actions = start_menu.get_pad_actions()
            self.assertEqual(actions[0x131], 'cancel')
            self.assertEqual(actions[0x130], 'accept')
        finally:
            if orig_env is None:
                os.environ.pop('MM6_SWAP_AB', None)
            else:
                os.environ['MM6_SWAP_AB'] = orig_env

    def test_pad_reader_hat_and_stick_processing(self):
        reader = start_menu.PadReader.__new__(start_menu.PadReader)
        reader.actions_map = start_menu.get_pad_actions()
        reader.held = set()
        reader.stick_x = 0
        reader.stick_y = 0
        event = start_menu.EVENT

        # D-pad Hat input: ABS_HAT0X (16), ABS_HAT0Y (17)
        self.assertEqual(reader._process_data(event.pack(0, 0, 3, 16, -1)), ['left'])
        self.assertEqual(reader._process_data(event.pack(0, 0, 3, 16, 0)), [])
        self.assertEqual(reader._process_data(event.pack(0, 0, 3, 16, 1)), ['right'])
        self.assertEqual(reader._process_data(event.pack(0, 0, 3, 16, 0)), [])
        self.assertEqual(reader._process_data(event.pack(0, 0, 3, 17, -1)), ['up'])
        self.assertEqual(reader._process_data(event.pack(0, 0, 3, 17, 0)), [])
        self.assertEqual(reader._process_data(event.pack(0, 0, 3, 17, 1)), ['down'])
        self.assertEqual(reader._process_data(event.pack(0, 0, 3, 17, 0)), [])

        # Analog Stick: ABS_X (0), ABS_Y (1)
        self.assertEqual(reader._process_data(event.pack(0, 0, 3, 0, -20000)), ['left'])
        self.assertEqual(reader._process_data(event.pack(0, 0, 3, 0, 0)), [])
        self.assertEqual(reader._process_data(event.pack(0, 0, 3, 0, 20000)), ['right'])
        self.assertEqual(reader._process_data(event.pack(0, 0, 3, 0, 0)), [])
        self.assertEqual(reader._process_data(event.pack(0, 0, 3, 1, -20000)), ['up'])
        self.assertEqual(reader._process_data(event.pack(0, 0, 3, 1, 0)), [])
        self.assertEqual(reader._process_data(event.pack(0, 0, 3, 1, 20000)), ['down'])
        self.assertEqual(reader._process_data(event.pack(0, 0, 3, 1, 0)), [])


if __name__ == '__main__':
    unittest.main()
