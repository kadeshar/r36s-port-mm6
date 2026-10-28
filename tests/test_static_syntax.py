import json
from pathlib import Path
import shutil
import subprocess
import unittest
import xml.etree.ElementTree as ET


ROOT = Path(__file__).resolve().parents[1]
PORTS = ROOT / "sdcard" / "ports"
PAYLOAD = PORTS / "mm6"


class StaticSyntaxTests(unittest.TestCase):
    def test_python_scripts_compile_without_writing_bytecode(self):
        for path in PAYLOAD.rglob("*.py"):
            source = path.read_text(encoding="utf-8")
            compile(source, str(path), "exec", dont_inherit=True)

    def test_json_and_xml_metadata_parse(self):
        for path in PAYLOAD.rglob("*.json"):
            json.loads(path.read_text(encoding="utf-8"))
        ET.parse(PAYLOAD / "gameinfo.xml")

    def test_bash_scripts_parse_when_bash_exists(self):
        bash = shutil.which("bash")
        if bash is None:
            self.skipTest("bash is unavailable on this host")
        scripts = [*PORTS.glob("*.sh"), *PAYLOAD.rglob("*.sh")]
        for path in scripts:
            relative = path.relative_to(ROOT).as_posix()
            result = subprocess.run(
                [bash, "-n", relative],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(result.returncode, 0, f"{path}: {result.stderr}")


if __name__ == "__main__":
    unittest.main()
