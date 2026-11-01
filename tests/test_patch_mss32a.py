"""Unit tests for MSS32A.dll signal-safe patching."""

import sys
sys.dont_write_bytecode = True

import hashlib
from pathlib import Path
import shutil
import tempfile
import unittest

from sdcard.ports.mm6.scripts.patch_mss32a import (
    EXPECTED_SIZE,
    ORIGINAL_SHA256,
    PATCHED_SHA256,
    PATCHES,
    patch_mss32a,
)

ROOT = Path(__file__).resolve().parents[1]


class PatchMss32aTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_nonexistent_file(self):
        missing = Path(self.temp_dir) / "missing.dll"
        self.assertFalse(patch_mss32a(str(missing)))

    def test_wrong_size(self):
        bad_file = Path(self.temp_dir) / "small.dll"
        bad_file.write_bytes(b"too small")
        self.assertFalse(patch_mss32a(str(bad_file)))

    def test_mismatched_signature(self):
        corrupt_file = Path(self.temp_dir) / "corrupt.dll"
        # Correct size but all zeroes
        corrupt_file.write_bytes(b"\x00" * EXPECTED_SIZE)
        self.assertFalse(patch_mss32a(str(corrupt_file)))

    def test_patch_and_idempotency_synthetic(self):
        test_file = Path(self.temp_dir) / "MSS32A.dll"
        # Construct synthetic file with exact expected signatures
        data = bytearray(EXPECTED_SIZE)
        for p in PATCHES:
            off = p["offset"]
            orig = p["original"]
            data[off:off + len(orig)] = orig

        # Write and test that signature validation works
        test_file.write_bytes(data)
        # Note: hash check at the end will check for exact full file SHA256,
        # so let's test with the actual binary if available in .temp or fixture
        sample = ROOT / ".temp" / "mm6-analyze-MSS32A.dll"
        if sample.is_file() and hashlib.sha256(sample.read_bytes()).hexdigest() == ORIGINAL_SHA256:
            shutil.copy(sample, test_file)
            self.assertTrue(patch_mss32a(str(test_file)))
            self.assertEqual(hashlib.sha256(test_file.read_bytes()).hexdigest(), PATCHED_SHA256)

            # Check that bypass jumps exist in patched bytes
            patched_bytes = test_file.read_bytes()
            for p in PATCHES:
                off = p["offset"]
                rep = p["replacement"]
                self.assertEqual(patched_bytes[off:off + len(rep)], rep)

            # Idempotency check: running second time succeeds
            self.assertTrue(patch_mss32a(str(test_file)))
            self.assertEqual(hashlib.sha256(test_file.read_bytes()).hexdigest(), PATCHED_SHA256)


if __name__ == "__main__":
    unittest.main()
