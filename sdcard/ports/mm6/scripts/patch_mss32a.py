#!/usr/bin/env python3
"""Safely patches MSS32A.dll in volatile game stage to eliminate SuspendThread/ResumeThread deadlocks."""

import hashlib
import os
import sys

# Expected original file size and signatures
EXPECTED_SIZE = 269312
ORIGINAL_SHA256 = "accfc15fa5924c5ddcc21025f35af908e4e7ed7576b664ab54d7137e45323e75"
PATCHED_SHA256 = "7037db6d2882c060bb9667c4d54f0e5005a153b4897809cde8856368bab1012c"

PATCHES = [
    # Site 1: SuspendThread in mixer timer thread (offset 0x1168, 21 bytes)
    # Original: a1 24 e9 03 20 (mov eax, [0x2003e924]) ; 50 (push eax) ; ff 15 1c 02 04 20 (call SuspendThread) ; 83 f8 ff (cmp eax, -1) ; 0f 84 42 01 00 00 (je)
    # Patched:  eb 13 (jmp +19 -> lands at 0x117d) + 19 NOPs
    {
        "offset": 0x1168,
        "original": bytes.fromhex("a124e9032050ff151c02042083f8ff0f8442010000"),
        "replacement": b"\xeb\x13" + b"\x90" * 19,
    },
    # Site 1: ResumeThread in mixer timer thread (offset 0x12b3, 12 bytes)
    # Original: a1 24 e9 03 20 (mov eax, [0x2003e924]) ; 50 (push eax) ; ff 15 fc 02 04 20 (call ResumeThread)
    # Patched:  eb 0a (jmp +10 -> lands at 0x12bf) + 10 NOPs
    {
        "offset": 0x12B3,
        "original": bytes.fromhex("a124e9032050ff15fc020420"),
        "replacement": b"\xeb\x0a" + b"\x90" * 10,
    },
    # Site 2: SuspendThread in waveOutProc callback (offset 0xbc02, 17 bytes)
    # Original: a1 24 e9 03 20 ; 50 ; ff 15 1c 02 04 20 (call SuspendThread) ; 83 f8 ff ; 74 38
    # Patched:  eb 0f (jmp +15 -> lands at 0xbc13) + 15 NOPs
    {
        "offset": 0xBC02,
        "original": bytes.fromhex("a124e9032050ff151c02042083f8ff7438"),
        "replacement": b"\xeb\x0f" + b"\x90" * 15,
    },
    # Site 2: ResumeThread in waveOutProc callback (offset 0xbc3f, 12 bytes)
    # Original: a1 24 e9 03 20 ; 50 ; ff 15 fc 02 04 20 (call ResumeThread)
    # Patched:  eb 0a (jmp +10 -> lands at 0xbc4b) + 10 NOPs
    {
        "offset": 0xBC3F,
        "original": bytes.fromhex("a124e9032050ff15fc020420"),
        "replacement": b"\xeb\x0a" + b"\x90" * 10,
    },
]


def patch_mss32a(filepath: str) -> bool:
    if not os.path.isfile(filepath):
        sys.stderr.write(f"[patch_mss32a] File not found: {filepath}\n")
        return False

    with open(filepath, "rb") as f:
        data = bytearray(f.read())

    if len(data) != EXPECTED_SIZE:
        sys.stderr.write(f"[patch_mss32a] Unexpected size {len(data)}, expected {EXPECTED_SIZE}\n")
        return False

    current_hash = hashlib.sha256(data).hexdigest()
    if current_hash == PATCHED_SHA256:
        print(f"[patch_mss32a] Already patched (sha256={current_hash[:16]}...)")
        return True

    # Validate all sites before making any changes
    for p in PATCHES:
        off = p["offset"]
        orig = p["original"]
        actual = bytes(data[off:off + len(orig)])
        if actual != orig:
            sys.stderr.write(
                f"[patch_mss32a] Byte mismatch at offset {hex(off)}: expected {orig.hex()}, got {actual.hex()}\n"
            )
            return False

    # Apply all patches
    for p in PATCHES:
        off = p["offset"]
        rep = p["replacement"]
        data[off:off + len(rep)] = rep

    new_hash = hashlib.sha256(data).hexdigest()
    if new_hash != PATCHED_SHA256:
        sys.stderr.write(
            f"[patch_mss32a] Result hash mismatch: got {new_hash}, expected {PATCHED_SHA256}\n"
        )
        return False

    # Atomic write to destination
    tmp_path = filepath + ".tmp"
    with open(tmp_path, "wb") as f:
        f.write(data)
    os.replace(tmp_path, filepath)

    print(f"[patch_mss32a] Successfully patched {filepath} (sha256={new_hash[:16]}...)")
    return True


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.stderr.write("Usage: patch_mss32a.py <path_to_MSS32A.dll>\n")
        sys.exit(1)
    if not patch_mss32a(sys.argv[1]):
        sys.exit(1)
