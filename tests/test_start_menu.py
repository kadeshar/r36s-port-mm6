"""Tests for start_menu.py model logic, submenus, settings persistence, and font integrity."""
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path
import unittest

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "sdcard" / "ports" / "mm6" / "scripts"
sys.path.insert(0, str(SCRIPTS))

import start_menu


class StartMenuTests(unittest.TestCase):
    def setUp(self):
        self._temp_port = tempfile.mkdtemp()
        self._orig_port = os.environ.get('MM6_PORT')
        os.environ['MM6_PORT'] = self._temp_port

    def tearDown(self):
        if self._orig_port is not None:
            os.environ['MM6_PORT'] = self._orig_port
        else:
            os.environ.pop('MM6_PORT', None)
        shutil.rmtree(self._temp_port, ignore_errors=True)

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
        for text in (
            'MIGHT AND MAGIC VI', 'OPTIONS', 'CONTROLLER SETUP', 'CONTROLLER CALIBRATION',
            'START GAME', 'EXIT TO SYSTEM', 'BACK', 'ASSIGN BUTTONS',
            'PERF OVERLAY: ', 'OFF', 'LEVEL 1',
            'MODE: ', 'AUTO', 'R36S', 'RETROGAME', 'RG35XX-H', 'MANUAL',
            'PUSH: ', 'PRESS: ', 'RELEASE BUTTON', 'RELEASE STICK',
            'TIMEOUT: 5S - WAIT TO SKIP', 'STEP 1 OF 21',
            '> ', '  ', '+',
        ):
            for ch in text:
                self.assertIn(ch, start_menu.FONT, f"Character {ch!r} from text {text!r} not in FONT")

    def test_menu_model_defaults(self):
        orig_load = start_menu.load_config
        try:
            start_menu.load_config = lambda: {
                'schema_version': 1, 'profile': 'gdi', 'perf_overlay': 0
            }
            model = start_menu.Menu()
            self.assertEqual(model.screen, 'main')
            self.assertEqual(model.row, 0)  # default focus on "START GAME"
            self.assertEqual(model.fps_level, 0)
            self.assertEqual(model.overlay_label, 'OFF')
            self.assertFalse(model.fps)
            self.assertIsNone(model.result)
        finally:
            start_menu.load_config = orig_load

    def test_main_menu_navigation(self):
        orig_load = start_menu.load_config
        try:
            start_menu.load_config = lambda: {
                'schema_version': 1, 'perf_overlay': 0
            }
            model = start_menu.Menu()
            self.assertEqual(model.screen, 'main')
            self.assertEqual(model.row, 0)  # START GAME

            # Down navigation
            model.action('down')
            self.assertEqual(model.row, 1)  # OPTIONS
            model.action('down')
            self.assertEqual(model.row, 2)  # EXIT TO SYSTEM
            model.action('down')
            self.assertEqual(model.row, 0)  # Loops to START GAME

            # Up navigation
            model.action('up')
            self.assertEqual(model.row, 2)  # EXIT TO SYSTEM
            model.action('up')
            self.assertEqual(model.row, 1)  # OPTIONS
            model.action('up')
            self.assertEqual(model.row, 0)  # START GAME

            # Launch on row 0
            model.action('accept')
            self.assertEqual(model.result, 'launch')

            # Cancel on row 2
            model = start_menu.Menu()
            model.row = 2
            model.action('accept')
            self.assertEqual(model.result, 'cancel')

            # Direct cancel key on main menu
            model = start_menu.Menu()
            model.action('cancel')
            self.assertEqual(model.result, 'cancel')
        finally:
            start_menu.load_config = orig_load

    def test_options_submenu_navigation_and_cycling(self):
        orig_load = start_menu.load_config
        try:
            start_menu.load_config = lambda: {
                'schema_version': 1, 'perf_overlay': 0
            }
            model = start_menu.Menu()
            # Enter Options submenu
            model.row = 1  # OPTIONS
            model.action('accept')
            self.assertEqual(model.screen, 'options')
            self.assertEqual(model.row, 0)  # Row 0: PERF OVERLAY

            # 1. PERF OVERLAY cycling (Row 0)
            model.action('right')
            self.assertEqual(model.fps_level, 1)
            self.assertEqual(model.overlay_label, 'LEVEL 1')
            model.action('right')
            self.assertEqual(model.fps_level, 2)
            model.action('left')
            self.assertEqual(model.fps_level, 1)
            # Accept toggles between off and on
            model.fps_level = 0
            model.action('accept')
            self.assertEqual(model.fps_level, 1)
            model.action('accept')
            self.assertEqual(model.fps_level, 0)

            # 2. CONTROLLER SETUP (Row 1) -> switches to controller screen
            model.action('down')
            self.assertEqual(model.row, 1)
            model.action('accept')
            self.assertEqual(model.screen, 'controller')
            self.assertEqual(model.row, 0)

            # Back from controller to options
            model.action('cancel')
            self.assertEqual(model.screen, 'options')
            self.assertEqual(model.row, 1)

            # 3. BACK to main menu (Row 2)
            model.action('down')
            self.assertEqual(model.row, 2)
            model.action('accept')
            self.assertEqual(model.screen, 'main')
            self.assertEqual(model.row, 1)
        finally:
            start_menu.load_config = orig_load

    def test_controller_submenu_and_calibration(self):
        orig_load = start_menu.load_config
        try:
            start_menu.load_config = lambda: {'schema_version': 1, 'perf_overlay': 0}
            model = start_menu.Menu()
            model.screen = 'controller'
            model.row = 0

            # Controller mode cycling
            model.controller_mode = 'auto'
            model.action('right')
            self.assertEqual(model.controller_mode, 'r36s')
            model.action('right')
            self.assertEqual(model.controller_mode, 'retrogame')
            model.action('right')
            self.assertEqual(model.controller_mode, 'rg35xxh')
            model.action('right')
            self.assertEqual(model.controller_mode, 'manual')

            # When manual, row 1 (ASSIGN BUTTONS) is selectable
            model.action('down')
            self.assertEqual(model.row, 1)
            model.action('accept')
            self.assertEqual(model.screen, 'calibrate')
            self.assertEqual(model.calib_step, 0)
            self.assertIn('BUTTON', model.calib_target_label)

            # Cancel calibration
            model.cancel_calibration()
            self.assertEqual(model.screen, 'controller')
            self.assertEqual(model.row, 1)
        finally:
            start_menu.load_config = orig_load

    def test_settings_persistence(self):
        temp_dir = tempfile.mkdtemp()
        orig_env = os.environ.get('MM6_PORT')
        try:
            os.environ['MM6_PORT'] = temp_dir
            settings_path = Path(temp_dir) / 'config' / 'settings.json'
            self.assertFalse(settings_path.exists())

            # Save settings
            start_menu.save_settings({
                'schema_version': 1,
                'profile': 'gdi',
                'perf_overlay': 2,
            })
            self.assertTrue(settings_path.is_file())

            # Verify loaded settings
            loaded = start_menu.load_config()
            self.assertEqual(loaded['perf_overlay'], 2)

            # Verify controller mode persistence
            start_menu.save_controller_mode('retrogame')
            self.assertEqual(start_menu.load_controller_mode(), 'retrogame')
        finally:
            if orig_env is None:
                os.environ.pop('MM6_PORT', None)
            else:
                os.environ['MM6_PORT'] = orig_env
            shutil.rmtree(temp_dir, ignore_errors=True)

    def test_universal_pad_actions(self):
        actions = start_menu.get_pad_actions()
        self.assertEqual(actions[0x13b], 'accept')
        self.assertEqual(actions[0x13a], 'cancel')
        self.assertEqual(actions[103], 'up')
        self.assertEqual(actions[108], 'down')
        self.assertEqual(actions[105], 'left')
        self.assertEqual(actions[106], 'right')
        self.assertEqual(actions[28], 'accept')  # Enter
        self.assertEqual(actions[1], 'cancel')   # Esc

    def test_pad_reader_hat_and_stick_processing(self):
        reader = start_menu.PadReader.__new__(start_menu.PadReader)
        reader.actions_map = start_menu.get_pad_actions()
        reader.held = set()
        reader.stick_x = 0
        reader.stick_y = 0
        reader.last_raw = []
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
