#!/usr/bin/env python3
"""Back up and reset generated MM6 state; never launch MM6 or alter gamedata/saves.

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
    print('[FRESH-INSTALL] ' + message, flush=True)


def is_image_attached(image):
    resolved = str(Path(image).resolve())
    try:
        import glob
        for bf in glob.glob('/sys/block/loop*/loop/backing_file'):
            try:
                with open(bf, 'r') as f:
                    content = f.read().strip()
                if content and str(Path(content).resolve()) == resolved:
                    return True
            except (OSError, IOError):
                continue
    except Exception:
        pass
    losetup_bin = shutil.which('losetup') or (Path('/sbin/losetup') if Path('/sbin/losetup').exists() else None)
    if losetup_bin:
        try:
            cmd = [str(losetup_bin), '-j', resolved]
            if hasattr(os, 'geteuid') and os.geteuid() != 0 and shutil.which('sudo'):
                cmd = ['sudo', '-n'] + cmd
            res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True)
            if res.returncode == 0 and res.stdout.strip():
                return True
        except Exception:
            pass
    return False


def is_relative_to(path, root):
    # Older console Python predates Path.is_relative_to (3.9); same containment rule.
    try:
        path.relative_to(root)
    except ValueError:
        return False
    return True


def snapshot(root):
    result = {}
    if not root.exists():
        return result
    for path in sorted(root.rglob('*')):
        key = path.relative_to(root).as_posix()
        if path.is_symlink():
            result[key] = {'link': os.readlink(path)}
        elif path.is_file():
            digest = hashlib.sha256()
            with path.open('rb') as stream:
                for chunk in iter(lambda: stream.read(1024 * 1024), b''):
                    digest.update(chunk)
            result[key] = {'bytes': path.stat().st_size, 'sha256': digest.hexdigest()}
        elif path.is_dir():
            result[key] = {'directory': True}
    return result


def file_digest(path):
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def archive_verified(source, destination):
    # ROM partitions may be exFAT: links belong inside tar, never on the filesystem.
    expected = snapshot(source) if source.is_dir() else {}
    if source.is_dir():
        expected['.'] = {'directory': True}
    elif source.is_symlink():
        expected['.'] = {'link': os.readlink(source)}
    else:
        expected['.'] = {'bytes': source.stat().st_size,
                         'sha256': file_digest(source)}
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tarfile.open(destination, 'w', dereference=False) as archive:
        archive.add(source, arcname='payload', recursive=True)
    observed = {}
    with tarfile.open(destination, 'r') as archive:
        for member in archive:
            # Python 3.7 PAX long directory names may retain a trailing slash.
            name = member.name.rstrip('/') if member.isdir() else member.name
            key = name[len('payload/'): ] if name.startswith('payload/') else '.'
            if member.isdir():
                observed[key] = {'directory': True}
            elif member.issym():
                observed[key] = {'link': member.linkname}
            elif member.isfile() or member.islnk():
                digest = hashlib.sha256()
                size = 0
                with archive.extractfile(member) as stream:
                    for chunk in iter(lambda: stream.read(1024 * 1024), b''):
                        digest.update(chunk)
                        size += len(chunk)
                observed[key] = {'bytes': size, 'sha256': digest.hexdigest()}
            else:
                raise RuntimeError('Unsupported backup entry: %s' % member.name)
    if expected != observed:
        raise RuntimeError('Archive backup verification failed: %s' % source)


def assert_idle():
    # Read only: never stop processes, unmount, or launch runtime components.
    for entry in Path('/proc').iterdir():
        if not entry.name.isdigit():
            continue
        try:
            args = (entry / 'cmdline').read_bytes().split(b'\0')
        except FileNotFoundError:
            continue
        except PermissionError:
            # Same-user processes must be inspectable; other users cannot own our Wine.
            if entry.stat().st_uid == os.getuid():
                raise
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


def reset(port, state, dry_run, delete_game_files=False):
    port, state = Path(port), Path(state)
    if port.is_symlink() or state.is_symlink():
        raise RuntimeError('Refusing symlink port/state roots')
    port, state = port.resolve(), state.resolve()
    if not (port / 'gamedata').is_dir():
        raise RuntimeError('Missing gamedata directory')
    if not delete_game_files and not any(p.is_file() and p.name.lower() == 'mm6.exe'
               for p in (port / 'gamedata').iterdir()):
        raise RuntimeError('MM6.exe missing; reset not performed')
    protected = {
        'gamedata': port / 'gamedata',
        'port_upper': port / 'Saves', 'port_lower': port / 'saves',
        'state_upper': state / 'Saves', 'state_lower': state / 'saves',
    }
    for candidate in (port / 'gamedata').iterdir():
        if candidate.is_dir() and candidate.name.lower().startswith('save'):
            protected['gamedata_' + candidate.name] = candidate
    before = {name: snapshot(path) for name, path in protected.items()}
    targets = []
    for name in ('wineprefix', 'menu.conf', '.initialized', '.registry_verified',
                 'runtime-verify.stamp', 'wine-8.0-x86', 'box86'):
        candidate = state / name
        if candidate.exists() or candidate.is_symlink():
            targets.append(candidate)
    for name in ('settings.json', 'controller.json', 'custom_pad.json'):
        candidate = port / 'config' / name
        if candidate.exists() or candidate.is_symlink():
            targets.append(candidate)
    for pattern in ('*.log', '*.log.old', '*.stamp', 'log.txt', 'log.txt.old',
                    'logs/*.log', 'logs/*.log.old', 'logs/*.stamp', 'freeze-dumps'):
        targets.extend(port.glob(pattern))
    # The MM6-only ext4 image now holds generated Wine runtime/prefix, not saves.
    for image_name in ('state.ext4', 'state.ext4.new'):
        image = port / 'storage' / image_name
        if image.exists():
            if is_image_attached(image):
                raise RuntimeError('State image still attached; refuse reset: %s' % image)
            targets.append(image)

    isolated_game_entries = []
    if delete_game_files:
        for entry in (port / 'gamedata').iterdir():
            if entry.name.lower().startswith('save') or entry.name.lower() == 'place_game_files_here.txt':
                continue
            isolated_game_entries.append(entry)

    targets = sorted(set(targets))
    for path in targets:
        # Validate every exact resolved target before moving it. Never follow links.
        if path.is_symlink() or not (is_relative_to(path.resolve(), port) or
                                     is_relative_to(path.resolve(), state)):
            raise RuntimeError('Unsafe reset target: %s' % path)
        for protected_path in protected.values():
            resolved = protected_path.resolve()
            if is_relative_to(path.resolve(), resolved) or is_relative_to(resolved, path.resolve()):
                raise RuntimeError('Reset overlaps protected data: %s' % path)
        if path.is_dir() and any(p.name.lower() in ('save', 'saves') or
                                 p.suffix.lower() in ('.mm6', '.sav')
                                 for p in path.rglob('*')):
            raise RuntimeError('Possible saves inside reset target: %s; manual review required' % path)
        if os.path.ismount(path):
            raise RuntimeError('Mounted reset target: %s' % path)
        log(('WOULD RESET ' if dry_run else 'PLAN RESET ') + str(path))
    if delete_game_files:
        for entry in isolated_game_entries:
            log(('WOULD ISOLATE ' if dry_run else 'PLAN ISOLATE ') + str(entry))
    if dry_run:
        log('DRY-RUN complete; no files changed (%d reset targets%s)' % (
            len(targets), ', %d isolated game targets' % len(isolated_game_entries) if delete_game_files else ''))
        return
    timestamp = datetime.datetime.now().strftime('%Y%m%d_%H%M%S_%f')
    backup = port.parent / ('mm6-fresh-install-backup-' + timestamp)
    backup.mkdir(exist_ok=False)
    log('Backup directory: ' + str(backup))
    # Back up every file in save directories, regardless of extension.
    for label, root in protected.items():
        if label == 'gamedata':
            roots = [p for p in root.rglob('*') if p.is_dir() and p.name.lower() in ('save', 'saves')]
        else:
            roots = [root] if root.exists() else []
        for index, source in enumerate(roots):
            destination = backup / 'saves' / label / (str(index) + '.tar')
            archive_verified(source, destination)
    (backup / 'protected-sha256.json').write_text(json.dumps(before, indent=2))
    moves = []
    # Prepare a complete rollback map before the first move.
    for index, source in enumerate(targets):
        moves.append({'source': str(source), 'backup': str(backup / 'runtime' / (str(index) + '.tar'))})
    if delete_game_files and isolated_game_entries:
        (backup / 'isolated-gamedata').mkdir(parents=True, exist_ok=True)
        for index, source in enumerate(isolated_game_entries):
            moves.append({'source': str(source), 'backup': str(backup / 'isolated-gamedata' / (str(index) + '.tar'))})
    (backup / 'reset-map.json').write_text(json.dumps(moves, indent=2))
    (backup / 'runtime').mkdir()
    for item in moves:
        source, destination = Path(item['source']), Path(item['backup'])
        archive_verified(source, destination)
    log('PASS: all save and runtime backups SHA256 verified before reset')
    assert_idle()
    for item in moves:
        source = Path(item['source'])
        log('RESET ' + str(source))
        if source.is_dir():
            shutil.rmtree(source)
        else:
            source.unlink()
        if source.exists() or source.is_symlink():
            raise RuntimeError('Reset target still exists: %s' % source)
    after = {name: snapshot(path) for name, path in protected.items()}
    if not delete_game_files:
        if before != after:
            raise RuntimeError('Protected data changed; retain backup and investigate')
        log('PASS: complete gamedata and save directory SHA256 inventories unchanged')
    else:
        for name in protected:
            if name == 'gamedata':
                continue
            if before[name] != after[name]:
                raise RuntimeError('Save data changed in %s during game file isolation!' % name)
        if any(p.is_file() and p.name.lower() == 'mm6.exe' for p in (port / 'gamedata').iterdir()):
            raise RuntimeError('MM6.exe still present in gamedata after isolation')
        log('PASS: game files isolated; save directory SHA256 inventories unchanged')
    log('PASS: generated state reset; session.lock inode preserved (lock releases on exit)')
    log('User must launch Might and Magic VI from EmulationStation; no game was launched')


def main():
    dry_run = '--dry-run' in sys.argv
    delete_game_files = '--delete-game-files' in sys.argv
    assert_idle()
    ports = [Path('/roms2/ports/mm6'), Path('/roms/ports/mm6')]
    port = next((p for p in ports if p.is_dir()), None)
    if port is None:
        raise RuntimeError('MM6 port directory not found')
    state = Path.home() / '.local/share/mm6-r36s'
    lock = state / 'session.lock'
    # Do not unlink the flock inode: concurrent launchers must see the same lock.
    if lock.exists():
        if lock.is_symlink():
            raise RuntimeError('Symlink session.lock refused')
        with lock.open('rb') as stream:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
            assert_idle()
            reset(port, state, dry_run, delete_game_files)
    elif dry_run:
        reset(port, state, dry_run, delete_game_files)
    else:
        state.mkdir(parents=True, exist_ok=True)
        with lock.open('a+b') as stream:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
            assert_idle()
            reset(port, state, dry_run, delete_game_files)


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
                        help='Trusted console SSH fingerprint for PuTTY; override if the host key changes')
    parser.add_argument('--password', help='Prefer MM6_SSH_PASSWORD or interactive prompt')
    parser.add_argument('--local', action='store_true')
    parser.add_argument('--dry-run', action='store_true')
    parser.add_argument('--delete-game-files', action='store_true',
                        help='Isolate game files into backup to test missing-game-files preflight warning')
    args = parser.parse_args()
    flags = []
    if args.dry_run:
        flags.append('--dry-run')
    if args.delete_game_files:
        flags.append('--delete-game-files')
    if args.local:
        exec(compile(REMOTE_SCRIPT, '<fresh-install>', 'exec'), {'__name__': '__main__'})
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
