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


if __name__ == "__main__":
    unittest.main()
