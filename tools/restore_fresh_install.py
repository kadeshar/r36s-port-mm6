#!/usr/bin/env python3
"""Restore isolated game files from a fresh-install simulation backup.

Remote by default; --dry-run is strictly read-only. See AGENTS.md procedure.
"""
import argparse
import getpass
import os
import shutil
import subprocess
import sys


REMOTE_SCRIPT = r'''
import datetime
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile


def log(message):
    print('[RESTORE] ' + message, flush=True)


def file_digest(path):
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def snapshot(root):
    result = {}
    if not root.exists():
        return result
    for path in sorted(root.rglob('*')):
        key = path.relative_to(root).as_posix()
        if path.is_symlink():
            result[key] = {'link': os.readlink(path)}
        elif path.is_file():
            result[key] = {'bytes': path.stat().st_size, 'sha256': file_digest(path)}
        elif path.is_dir():
            result[key] = {'directory': True}
    return result


def assert_idle():
    for entry in Path('/proc').iterdir():
        if not entry.name.isdigit():
            continue
        try:
            args = (entry / 'cmdline').read_bytes().split(b'\0')
        except (FileNotFoundError, PermissionError):
            continue
        text = b' '.join(args).lower()
        if any(b'wine' in Path(os.fsdecode(arg)).name.lower().encode() or
               b'box86' in Path(os.fsdecode(arg)).name.lower().encode() or
               b'wp_weston' in arg for arg in args[:1]):
            raise RuntimeError('Wine/Box86/Weston runtime active (pid %s); exit it first' % entry.name)
        if (b'mm6.exe' in text or b'mm6-r36s.' in text or
                any(b'/mm6/scripts/' in arg or b'might and magic vi.sh' in arg.lower()
                    for arg in args)):
            raise RuntimeError('Active MM6 session detected (pid %s); exit it first' % entry.name)


def restore(port, backup_dir, dry_run):
    port = Path(port).resolve()
    gamedata = port / 'gamedata'
    if not gamedata.is_dir():
        raise RuntimeError('Missing gamedata directory: %s' % gamedata)

    backup_dir = Path(backup_dir).resolve()
    if not backup_dir.is_dir():
        raise RuntimeError('Backup directory does not exist: %s' % backup_dir)

    reset_map_file = backup_dir / 'reset-map.json'
    protected_sha_file = backup_dir / 'protected-sha256.json'
    if not reset_map_file.is_file() or not protected_sha_file.is_file():
        raise RuntimeError('Invalid backup: missing reset-map.json or protected-sha256.json')

    reset_map = json.loads(reset_map_file.read_text())
    protected_sha = json.loads(protected_sha_file.read_text())

    isolated_entries = [
        item for item in reset_map
        if '/isolated-gamedata/' in item['backup'] or '\\isolated-gamedata\\' in item['backup']
    ]

    if not isolated_entries:
        log('No isolated game files found in reset-map.json; nothing to restore.')
        return

    log('Found %d game asset entries to restore from %s' % (len(isolated_entries), backup_dir))

    for item in isolated_entries:
        source = Path(item['source'])
        tar_path = Path(item['backup'])
        if not tar_path.is_file():
            raise RuntimeError('Missing backup archive: %s' % tar_path)
        log(('WOULD RESTORE ' if dry_run else 'PLAN RESTORE ') + str(source))

    if dry_run:
        log('DRY-RUN complete; no files changed (%d restore targets)' % len(isolated_entries))
        return

    assert_idle()

    # Pre-check saves
    save_dirs = [p for p in gamedata.iterdir() if p.is_dir() and p.name.lower().startswith('save')]
    saves_before = {p.name: snapshot(p) for p in save_dirs}

    for item in isolated_entries:
        source = Path(item['source'])
        tar_path = Path(item['backup'])
        log('RESTORING ' + str(source))
        with tarfile.open(tar_path, 'r') as archive:
            first_member = archive.next()
            if first_member is None:
                continue
            if first_member.isdir() and first_member.name in ('payload', 'payload/'):
                source.mkdir(parents=True, exist_ok=True)
                for member in archive.getmembers():
                    if member.name in ('payload', 'payload/'):
                        continue
                    rel_name = member.name[len('payload/'):]
                    target_path = source / rel_name
                    if member.isdir():
                        target_path.mkdir(parents=True, exist_ok=True)
                    elif member.issym():
                        if target_path.exists() or target_path.is_symlink():
                            target_path.unlink()
                        os.symlink(member.linkname, target_path)
                    elif member.isfile() or member.islnk():
                        target_path.parent.mkdir(parents=True, exist_ok=True)
                        with archive.extractfile(member) as src, target_path.open('wb') as dst:
                            shutil.copyfileobj(src, dst)
            else:
                source.parent.mkdir(parents=True, exist_ok=True)
                with archive.extractfile('payload') as src, source.open('wb') as dst:
                    shutil.copyfileobj(src, dst)

    # Post-check saves integrity
    saves_after = {p.name: snapshot(p) for p in save_dirs}
    if saves_before != saves_after:
        raise RuntimeError('Saves were altered during game file restoration!')

    # Post-check gamedata integrity against snapshot taken before isolation
    if 'gamedata' in protected_sha:
        expected_gamedata = protected_sha['gamedata']
        current_gamedata = snapshot(gamedata)
        for key, exp_meta in expected_gamedata.items():
            if key not in current_gamedata:
                raise RuntimeError('Expected restored file missing: %s' % key)
            curr_meta = current_gamedata[key]
            if exp_meta != curr_meta:
                raise RuntimeError('Restored file metadata mismatch for %s: expected %r, got %r' % (
                    key, exp_meta, curr_meta))
        log('PASS: all %d restored gamedata entries matched original SHA256 inventories' % len(expected_gamedata))

    log('PASS: game files restored successfully; save directories intact')


def find_latest_backup(port):
    parent = Path(port).resolve().parent
    backups = sorted(parent.glob('mm6-fresh-install-backup-*'))
    if not backups:
        raise RuntimeError('No fresh-install backup directories found in %s' % parent)
    return backups[-1]


def main():
    dry_run = '--dry-run' in sys.argv
    backup_arg = None
    for arg in sys.argv:
        if arg.startswith('--backup-dir='):
            backup_arg = arg.split('=', 1)[1]
    assert_idle()
    ports = [Path('/roms2/ports/mm6'), Path('/roms/ports/mm6')]
    port = next((p for p in ports if p.is_dir()), None)
    if port is None:
        raise RuntimeError('MM6 port directory not found')
    backup_dir = Path(backup_arg) if backup_arg else find_latest_backup(port)
    restore(port, backup_dir, dry_run)


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        log('ERROR: ' + str(error))
        sys.exit(1)
'''


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--host', default='192.168.50.136')
    parser.add_argument('--user', default='ark')
    parser.add_argument('--host-key', default='SHA256:9UNDGASqoxG+1+QvXCKYXwRBzqC8frOyZz38OU3rhKA',
                        help='Trusted console SSH fingerprint for PuTTY')
    parser.add_argument('--password', help='SSH password')
    parser.add_argument('--backup-dir', help='Specific backup directory to restore from')
    parser.add_argument('--local', action='store_true')
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args()

    flags = []
    if args.dry_run:
        flags.append('--dry-run')
    if args.backup_dir:
        flags.append('--backup-dir=' + args.backup_dir)

    if args.local:
        exec(compile(REMOTE_SCRIPT, '<restore-fresh-install>', 'exec'), {'__name__': '__main__'})
        return 0

    if shutil.which('plink'):
        password = args.password or os.environ.get('MM6_SSH_PASSWORD') or getpass.getpass('SSH password: ')
        command = ['plink', '-batch', '-hostkey', args.host_key, '-pw', password,
                   args.user + '@' + args.host]
    elif shutil.which('ssh'):
        command = ['ssh', '-o', 'StrictHostKeyChecking=no', args.user + '@' + args.host]
    else:
        parser.error('Neither plink nor ssh is available')

    return subprocess.run(command + ['python3', '-'] + flags,
                          input=REMOTE_SCRIPT, text=True, check=False).returncode


if __name__ == '__main__':
    sys.exit(main())
