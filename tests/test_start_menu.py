"""Tests for start_menu.py model logic and font integrity."""
import os
import sys
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "sdcard" / "ports" / "mm6" / "scripts"
sys.path.insert(0, str(SCRIPTS))

import start_menu


class StartMenuTests(unittest.TestCase):
    def test_audio_modes_and_labels_match(self):
        self.assertEqual(len(start_menu.AUDIO_MODES), len(start_menu.AUDIO_LABELS))
        self.assertEqual(start_menu.AUDIO_MODES, ('disabled', 'alsa', 'alsa_safe'))
        self.assertEqual(
            start_menu.AUDIO_LABELS,
            ('OFF (FAST & SMOOTH)', 'ON (STOCK BOX86)', 'ON (SIGNAL-SAFE BOX86)')
        )

    def test_font_contains_all_menu_characters(self):
        # Every character in every label must exist in the 5x7 font dictionary
        for label in start_menu.AUDIO_LABELS:
            for ch in label:
                self.assertIn(ch, start_menu.FONT, f"Character {ch!r} from label {label!r} not in FONT")
        for level in start_menu.OVERLAY_LEVELS:
            for ch in level:
                self.assertIn(ch, start_menu.FONT, f"Character {ch!r} from level {level!r} not in FONT")

    def test_menu_model_defaults(self):
        # Isolate config
        orig_load = start_menu.load_config
        try:
            start_menu.load_config = lambda: {'audio': 'disabled', 'fps': '0'}
            model = start_menu.MenuModel()
            self.assertEqual(model.row, 2)  # default focus on "START GAME"
            self.assertEqual(model.audio_idx, 0)
            self.assertEqual(model.audio_mode, 'disabled')
            self.assertEqual(model.audio_label, 'OFF (FAST & SMOOTH)')
            self.assertEqual(model.fps_level, 0)
            self.assertFalse(model.fps)
            self.assertIsNone(model.result)
        finally:
            start_menu.load_config = orig_load

    def test_menu_model_config_loading(self):
        orig_load = start_menu.load_config
        try:
            # Test alsa_safe
            start_menu.load_config = lambda: {'audio': 'alsa_safe', 'fps': '2'}
            model = start_menu.MenuModel()
            self.assertEqual(model.audio_idx, 2)
            self.assertEqual(model.audio_mode, 'alsa_safe')
            self.assertEqual(model.audio_label, 'ON (SIGNAL-SAFE BOX86)')
            self.assertEqual(model.fps_level, 2)

            # Test stock alsa
            start_menu.load_config = lambda: {'audio': 'alsa', 'fps': '1'}
            model = start_menu.MenuModel()
            self.assertEqual(model.audio_idx, 1)
            self.assertEqual(model.audio_mode, 'alsa')
            self.assertEqual(model.audio_label, 'ON (STOCK BOX86)')
        finally:
            start_menu.load_config = orig_load

    def test_menu_model_cycling_actions(self):
        orig_load = start_menu.load_config
        try:
            start_menu.load_config = lambda: {'audio': 'disabled', 'fps': '0'}
            model = start_menu.MenuModel()
            model.row = 0  # Focus on AUDIO

            # Right cycles forwards: 0 -> 1 -> 2 -> 0
            model.action('right')
            self.assertEqual(model.audio_mode, 'alsa')
            model.action('right')
            self.assertEqual(model.audio_mode, 'alsa_safe')
            model.action('right')
            self.assertEqual(model.audio_mode, 'disabled')

            # Left cycles backwards: 0 -> 2 -> 1 -> 0
            model.action('left')
            self.assertEqual(model.audio_mode, 'alsa_safe')
            model.action('left')
            self.assertEqual(model.audio_mode, 'alsa')
            model.action('left')
            self.assertEqual(model.audio_mode, 'disabled')

            # Accept toggles/cycles next: 0 -> 1 -> 2 -> 0
            model.action('accept')
            self.assertEqual(model.audio_mode, 'alsa')
            model.action('accept')
            self.assertEqual(model.audio_mode, 'alsa_safe')
            model.action('accept')
            self.assertEqual(model.audio_mode, 'disabled')
        finally:
            start_menu.load_config = orig_load


if __name__ == '__main__':
    unittest.main()
