#!/usr/bin/env python3
"""Verify bundled MM6 runtime/compatibility artifacts without executing them."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

sys.dont_write_bytecode = True
MAX_MANIFEST = 256 * 1024
MAX_ARTIFACTS = 64
CHUNK = 1024 * 1024


def safe_path(root, name):
    if not isinstance(name, str) or not name or len(name) > 256:
        raise ValueError("invalid artifact name")
    relative = Path(name)
    if relative.is_absolute() or ":" in name or ".." in relative.parts:
        raise ValueError("unsafe artifact path")
    path = root / relative
    if path.is_symlink() or not path.is_file():
        raise ValueError("artifact missing or symlink")
    resolved = path.resolve()
    root_resolved = root.resolve()
    if resolved != root_resolved and root_resolved not in resolved.parents:
        raise ValueError("artifact escapes payload")
    return path


def verify(root, manifest_path):
    if manifest_path.is_symlink() or manifest_path.stat().st_size > MAX_MANIFEST:
        raise ValueError("invalid manifest")
    document = json.loads(manifest_path.read_text(encoding="utf-8"))
    artifacts = document.get("artifacts")
    if document.get("schema_version") != 1 or not isinstance(artifacts, list) or not artifacts or len(artifacts) > MAX_ARTIFACTS:
        raise ValueError("invalid manifest schema")
    seen = set()
    for artifact in artifacts:
        if not isinstance(artifact, dict):
            raise ValueError("invalid artifact record")
        name = artifact.get("file")
        if name in seen:
            raise ValueError("duplicate artifact")
        seen.add(name)
        path = safe_path(root, name)
        expected_size = artifact.get("bytes")
        expected_hash = artifact.get("sha256")
        if type(expected_size) is not int or expected_size < 0:
            raise ValueError("invalid artifact size")
        if not isinstance(expected_hash, str) or len(expected_hash) != 64:
            raise ValueError("invalid artifact hash")
        if path.stat().st_size != expected_size:
            raise ValueError("artifact size mismatch")
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            while True:
                block = stream.read(CHUNK)
                if not block:
                    break
                digest.update(block)
        if digest.hexdigest() != expected_hash.lower():
            raise ValueError("artifact hash mismatch")
    return len(artifacts)


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", required=True)
    parser.add_argument("--manifest", required=True)
    args = parser.parse_args(argv)
    try:
        count = verify(Path(args.root), Path(args.manifest))
    except (OSError, ValueError, json.JSONDecodeError):
        print("MM6_EVENT {\"event\":\"runtime_verify\",\"status\":\"failed\"}", file=sys.stderr, flush=True)
        return 1
    print("MM6_EVENT {\"event\":\"runtime_verify\",\"status\":\"ready\",\"count\":%d}" % count, file=sys.stderr, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
