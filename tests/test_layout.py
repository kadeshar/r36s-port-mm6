import hashlib
import json
from pathlib import Path
import unittest
import xml.etree.ElementTree as ET


ROOT = Path(__file__).resolve().parents[1]
PORTS = ROOT / "sdcard" / "ports"
PAYLOAD = PORTS / "mm6"
LAUNCHER = PORTS / "Might and Magic VI.sh"


class MM6LayoutTests(unittest.TestCase):
    def test_production_shape(self):
        self.assertTrue(LAUNCHER.is_file())
        self.assertTrue(PAYLOAD.is_dir())
        self.assertEqual(
            sorted(p.name for p in PORTS.iterdir() if p.is_file() and p.suffix == ".sh"),
            ["Might and Magic VI.sh"],
        )
        self.assertTrue((PAYLOAD / "scripts" / "weston-session.sh").is_file())
        self.assertTrue((PAYLOAD / "scripts" / "run-game.sh").is_file())
        self.assertTrue((PAYLOAD / "scripts" / "verify_manifest.py").is_file())
        self.assertTrue((PAYLOAD / "scripts" / "overlay" / "hotkey_listener.py").is_file())
        self.assertTrue((PAYLOAD / "runtime" / "box86").is_file())
        self.assertTrue((PAYLOAD / "gamedata" / "place_game_files_here.txt").is_file())

    def test_metadata(self):
        metadata = json.loads((PAYLOAD / "port.json").read_text(encoding="utf-8"))
        self.assertEqual(metadata["items"], ["Might and Magic VI.sh", "mm6/"])
        self.assertEqual(metadata["attr"]["arch"], ["aarch64"])
        self.assertIn("gamedata", metadata["attr"]["inst"])
        game = ET.parse(PAYLOAD / "gameinfo.xml").getroot().find("game")
        self.assertEqual(game.findtext("path"), "../Might and Magic VI.sh")
        self.assertEqual(game.findtext("image"), "./cover.png")
        self.assertEqual(game.findtext("thumbnail"), "./cover.png")
        self.assertEqual(metadata["attr"]["image"]["covers"], ["cover.png"])
        self.assertEqual(metadata["attr"]["image"]["screenshot"], "screenshot.jpg")

    def test_cover_is_reference_sized_png_banner(self):
        cover = (PAYLOAD / "cover.png").read_bytes()
        self.assertEqual(cover[:8], b"\x89PNG\r\n\x1a\n")
        self.assertEqual(int.from_bytes(cover[8:12], "big"), 13)
        self.assertEqual(cover[12:16], b"IHDR")
        self.assertEqual(int.from_bytes(cover[16:20], "big"), 1795)
        self.assertEqual(int.from_bytes(cover[20:24], "big"), 589)
        self.assertEqual(cover[24:26], b"\x08\x02")  # 8-bit RGB, no alpha

    def test_runtime_manifest(self):
        manifest = json.loads((PAYLOAD / "runtime-manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["schema_version"], 1)
        for artifact in manifest["artifacts"] + manifest.get("game_data", []):
            path = PAYLOAD / artifact["file"]
            self.assertTrue(path.is_file(), artifact["file"])
            self.assertEqual(path.stat().st_size, artifact["bytes"], artifact["file"])
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            self.assertEqual(digest, artifact["sha256"], artifact["file"])

        lock = json.loads((PAYLOAD / "runtime-lock.json").read_text(encoding="utf-8"))
        self.assertEqual(lock["manifest"], "runtime-manifest.json")
        self.assertEqual(
            lock["runtime"]["box86"],
            next(a["sha256"] for a in manifest["artifacts"] if a["file"] == "runtime/box86"),
        )

    def test_release_allowlist_is_exact(self):
        release = json.loads((ROOT / "release-files.json").read_text(encoding="utf-8"))
        actual = sorted(
            p.relative_to(PORTS).as_posix()
            for p in PORTS.rglob("*")
            if p.is_file()
        )
        self.assertEqual(sorted(release["files"]), actual)
        self.assertEqual(len(release["files"]), len(set(release["files"])))
        self.assertEqual(release["launcher"], "Might and Magic VI.sh")
        self.assertEqual(release["payload"], "mm6/")

    def test_payload_has_no_ephemeral_or_project_docs(self):
        forbidden_suffixes = (".log", ".old", ".bak", ".lock", ".pyc")
        for path in PAYLOAD.rglob("*"):
            relative = path.relative_to(PAYLOAD).as_posix()
            self.assertFalse(path.name == "__pycache__", relative)
            self.assertFalse("freeze-dumps" in path.parts, relative)
            self.assertFalse(path.name.lower() in {"readme.md", "memory.md"}, relative)
            self.assertFalse(any(path.name.lower().endswith(suffix) for suffix in forbidden_suffixes), relative)
            self.assertFalse(any(part.lower() in {"saves", "save"} for part in path.parts), relative)

        self.assertFalse(list(PORTS.rglob("*.md")))

    def test_launcher_rules_static(self):
        launcher = LAUNCHER.read_text(encoding="utf-8")
        run_game = (PAYLOAD / "scripts" / "run-game.sh").read_text(encoding="utf-8")
        weston = (PAYLOAD / "scripts" / "weston-session.sh").read_text(encoding="utf-8")
        tracker = (PAYLOAD / "scripts" / "overlay" / "fps_tracker.py").read_text(encoding="utf-8")
        overlay = (PAYLOAD / "scripts" / "overlay" / "performance_overlay.py").read_text(encoding="utf-8")
        hud = (PAYLOAD / "scripts" / "overlay" / "x11_hud.py").read_text(encoding="utf-8")
        start_menu = (PAYLOAD / "scripts" / "start_menu.py").read_text(encoding="utf-8")
        self.assertIn("get_controls", launcher)
        self.assertIn("PORT_32BIT=Y", launcher)
        self.assertIn("unshare --mount --propagation private", launcher)
        self.assertIn("pm_finish", launcher)
        for flag in (
            "BOX86_DYNAREC=1",
            "BOX86_DYNAREC_BIGBLOCK=2",
            "BOX86_DYNAREC_SAFEFLAGS=1",
            "BOX86_DYNAREC_STRONGMEM=0",
            "BOX86_DYNAREC_CALLRET=0",
        ):
            self.assertIn(flag, run_game)
        self.assertIn("mount --bind \"$MM6_PORT/gamedata\"", weston)
        self.assertIn("mount -o remount,bind,ro", weston)
        self.assertIn("MM6_GAME_STAGE=\"$MM6_WORK/game\"", run_game)
        self.assertIn("staged_writable_data_new_lod", run_game)
        self.assertIn("MM6_WORK/new.lod", run_game)
        self.assertIn("dsound=n;dsoal-aldrv=n", run_game)
        self.assertIn('"dsound"="native"', (PAYLOAD / "settings-audio-on.reg").read_text(encoding="utf-8"))
        self.assertIn("gamedata", tracker)
        self.assertIn("low_1pct", tracker)
        self.assertIn("low_01pct", tracker)
        self.assertIn("HotkeyListener", overlay)
        self.assertIn("AVG", hud)
        self.assertIn("1% LOW", hud)
        self.assertIn("MM6 {self.version}", hud)
        self.assertNotIn("R36S 1.0", hud)
        self.assertNotIn("killall", launcher + run_game + weston)
        self.assertNotIn("C:\\Games\\Might and Magic 6", launcher + run_game + weston)
        self.assertNotIn("projectdiablo2", launcher + run_game + weston)
        self.assertNotIn("Diablo II", hud)
        self.assertNotIn("b'diablo'", hud)
        self.assertNotIn("PD2_SWAP_AB", start_menu)
        self.assertIn("MM6.exe\\0MM6.exe\\0", hud)


if __name__ == "__main__":
    unittest.main()
