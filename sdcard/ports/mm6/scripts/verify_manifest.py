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
STAMP_NAME = "runtime-verify.stamp"
STAMP_MAX_BYTES = 65536


def read_stamp(stamp_path, manifest_hash, artifacts):
    try:
        if stamp_path.is_symlink() or stamp_path.stat().st_size > STAMP_MAX_BYTES:
            return False
        stamp = json.loads(stamp_path.read_text(encoding="utf-8"))
        if stamp.get("schema_version") != 1 or stamp.get("manifest_sha256") != manifest_hash:
            return False
        stamp_artifacts = stamp.get("artifacts", {})
        for a in artifacts:
            pin = stamp_artifacts.get(a["file"])
            if not pin or pin.get("bytes") != a["bytes"] or pin.get("sha256") != a["sha256"]:
                return False
        return True
    except Exception:
        return False


def write_stamp(stamp_path, manifest_hash, artifacts):
    try:
        stamp = {
            "schema_version": 1,
            "manifest_sha256": manifest_hash,
            "artifacts": {a["file"]: {"bytes": a["bytes"], "sha256": a["sha256"]} for a in artifacts}
        }
        stamp_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = stamp_path.with_name(f"{STAMP_NAME}.tmp")
        tmp.write_text(json.dumps(stamp, indent=1) + "\n", encoding="utf-8")
        tmp.replace(stamp_path)
    except Exception:
        pass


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


def verify(root, manifest_path, trust_stamp=True):
    if manifest_path.is_symlink() or manifest_path.stat().st_size > MAX_MANIFEST:
        raise ValueError("invalid manifest")
    manifest_bytes = manifest_path.read_bytes()
    manifest_hash = hashlib.sha256(manifest_bytes).hexdigest()
    document = json.loads(manifest_bytes.decode("utf-8"))
    artifacts = document.get("artifacts")
    if document.get("schema_version") != 1 or not isinstance(artifacts, list) or not artifacts or len(artifacts) > MAX_ARTIFACTS:
        raise ValueError("invalid manifest schema")

    stamp_path = root / "logs" / STAMP_NAME
    trusted = False
    if trust_stamp:
        trusted = read_stamp(stamp_path, manifest_hash, artifacts)

    seen = set()
    if trusted:
        for artifact in artifacts:
            if not isinstance(artifact, dict):
                raise ValueError("invalid artifact record")
            name = artifact.get("file")
            if name in seen:
                raise ValueError("duplicate artifact")
            seen.add(name)
            path = safe_path(root, name)
            expected_size = artifact.get("bytes")
            if type(expected_size) is not int or expected_size < 0 or path.stat().st_size != expected_size:
                raise ValueError("artifact size mismatch")
        return len(artifacts)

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

    write_stamp(stamp_path, manifest_hash, artifacts)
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
