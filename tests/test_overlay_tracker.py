import json
from pathlib import Path
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
OVERLAY = ROOT / "sdcard" / "ports" / "mm6" / "scripts" / "overlay"
sys.path.insert(0, str(OVERLAY))
# Import production code without contaminating the release payload with bytecode.
_previous_bytecode = sys.dont_write_bytecode
sys.dont_write_bytecode = True
try:
    from fps_tracker import FPSTracker  # noqa: E402
    from x11_hud import X11HUD, resolve_port_version, FONT_6X9, LEVEL4_WIDTH  # noqa: E402
finally:
    sys.dont_write_bytecode = _previous_bytecode


class OverlayTrackerTests(unittest.TestCase):
    def _write_samples(self, path):
        path.write_text(
            "".join(
                json.dumps({"event": 1, "frames": frames, "duration_ms": 1000}) + "\n"
                for frames in (20, 30, 10)
            ),
            encoding="ascii",
        )

    def test_mm6_work_game_telemetry_and_statistics(self):
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            telemetry = work / "game" / "mm6-present.jsonl"
            telemetry.parent.mkdir()
            self._write_samples(telemetry)

            tracker = FPSTracker(str(work))
            values = tracker.update()
            tracker.close()

            self.assertEqual(tracker.telemetry_path, str(telemetry))
            self.assertEqual(values["fps"], 10)
            self.assertEqual(values["avg_fps"], 20.0)
            self.assertEqual(values["low_1pct"], 10.0)
            self.assertEqual(values["low_01pct"], 10.0)

    def test_legacy_gamedata_telemetry_is_compatibility_fallback(self):
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            telemetry = work / "gamedata" / "pd2-present.jsonl"
            telemetry.parent.mkdir()
            self._write_samples(telemetry)

            tracker = FPSTracker(str(work))
            values = tracker.update()
            tracker.close()

            self.assertEqual(tracker.telemetry_path, str(telemetry))
            self.assertGreater(values["avg_fps"], 0)

    def test_x11_hud_version_resolution_and_level4_header(self):
        import os

        # 1. Default should resolve to port manifest version ('1.0-test.1')
        orig_mm6_ver = os.environ.pop('MM6_PORT_VERSION', None)
        orig_port_ver = os.environ.pop('PORT_VERSION', None)
        try:
            ver = resolve_port_version()
            self.assertEqual(ver, '1.0-test.1')

            # 2. Environment variable overrides
            os.environ['PORT_VERSION'] = '1.0'
            self.assertEqual(resolve_port_version(), '1.0')

            os.environ['MM6_PORT_VERSION'] = '2.0-rc1'
            self.assertEqual(resolve_port_version(), '2.0-rc1')

            # 3. Explicit argument overrides environment
            self.assertEqual(resolve_port_version('1.5'), '1.5')

            # 4. X11HUD initialization
            hud = X11HUD(level=4, version='1.0-test.1')
            self.assertEqual(hud.version, '1.0-test.1')
            self.assertEqual(hud.width, LEVEL4_WIDTH)
            self.assertEqual(hud.width, 215)

            # 5. Header glyphs in FONT_6X9
            header = f'MM6 {hud.version}'
            for ch in header:
                self.assertIn(ch, FONT_6X9, f"Character '{ch}' must be present in FONT_6X9")
        finally:
            if orig_mm6_ver is not None:
                os.environ['MM6_PORT_VERSION'] = orig_mm6_ver
            else:
                os.environ.pop('MM6_PORT_VERSION', None)
            if orig_port_ver is not None:
                os.environ['PORT_VERSION'] = orig_port_ver
            else:
                os.environ.pop('PORT_VERSION', None)


if __name__ == "__main__":
    unittest.main()
