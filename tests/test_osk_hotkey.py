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
        self.assertFalse(o.is_game_kill_hotkey(o.EV_KEY, o.PAD_SELECT, 1, set()))
        self.assertFalse(o.is_game_kill_hotkey(o.EV_KEY, o.PAD_SELECT, 0, {o.PAD_GUIDE}))
        self.assertFalse(o.is_game_kill_hotkey(o.EV_KEY, o.PAD_X, 1, {o.PAD_GUIDE}))


if __name__ == "__main__":
    unittest.main()
