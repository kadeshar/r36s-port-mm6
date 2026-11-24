"""Synthetic reset tests: no SSH, Wine, launcher, or real game assets."""
import importlib.util
from pathlib import Path
import tempfile
import tarfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('fresh_install', ROOT / 'tools/simulate_fresh_install.py')
helper = importlib.util.module_from_spec(spec)
spec.loader.exec_module(helper)


class FreshInstallTests(unittest.TestCase):
    def setUp(self):
        scratch = ROOT / '.temp'
        scratch.mkdir(exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=scratch)
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.port = self.root / 'ports/mm6'
        self.state = self.root / 'home/state'
        for directory in (self.port / 'gamedata/Saves', self.state / 'saves', self.state / 'wineprefix'):
            directory.mkdir(parents=True)
        for path in (self.port / 'gamedata/MM6.exe', self.port / 'gamedata/ddraw.dll',
                     self.port / 'gamedata/Saves/notes.txt', self.state / 'saves/test.mm6',
                     self.state / 'wineprefix/user.reg', self.state / 'menu.conf',
                     self.port / 'log.txt'):
            path.write_bytes(b'synthetic fixture')
        # fcntl is console-only; reset logic itself is platform-independent.
        self.ns = {'__name__': 'synthetic'}
        exec(helper.REMOTE_SCRIPT.replace('import fcntl\n', ''), self.ns)
        self.ns['assert_idle'] = lambda: None

    def test_dry_run_is_read_only(self):
        before = self.ns['snapshot'](self.root)
        self.ns['reset'](self.port, self.state, True)
        self.assertEqual(before, self.ns['snapshot'](self.root))

    def test_reset_preserves_all_data_and_verifies_backups(self):
        before = self.ns['snapshot'](self.port / 'gamedata')
        self.ns['reset'](self.port, self.state, False)
        self.assertEqual(before, self.ns['snapshot'](self.port / 'gamedata'))
        self.assertTrue((self.state / 'saves/test.mm6').exists())
        self.assertFalse((self.state / 'wineprefix').exists())
        self.assertFalse((self.state / 'menu.conf').exists())
        self.assertFalse((self.port / 'log.txt').exists())
        backup = next(self.port.parent.glob('mm6-fresh-install-backup-*'))
        self.assertTrue((backup / 'reset-map.json').exists())
        self.assertTrue((backup / 'protected-sha256.json').exists())
        archives = list((backup / 'saves').rglob('*.tar'))
        self.assertTrue(archives)
        names = []
        for path in archives:
            with tarfile.open(path) as archive:
                names.extend(archive.getnames())
        self.assertIn('payload/notes.txt', names)

    def test_saves_inside_prefix_fail_before_changes(self):
        (self.state / 'wineprefix/Saves').mkdir()
        before = self.ns['snapshot'](self.root)
        with self.assertRaisesRegex(RuntimeError, 'Possible saves'):
            self.ns['reset'](self.port, self.state, False)
        self.assertEqual(before, self.ns['snapshot'](self.root))

    def test_backup_error_does_not_reset(self):
        with patch('tarfile.open', side_effect=OSError('synthetic backup error')):
            with self.assertRaises(OSError):
                self.ns['reset'](self.port, self.state, False)
        self.assertTrue((self.state / 'wineprefix/user.reg').exists())
        self.assertTrue((self.port / 'log.txt').exists())

    def test_archive_accepts_directory_trailing_slashes(self):
        source = self.root / 'archive-source'
        (source / ('long-directory-' * 10)).mkdir(parents=True)
        (source / 'notes.txt').write_bytes(b'synthetic archive content')
        original_open = tarfile.open

        def legacy_open(*args, **kwargs):
            archive = original_open(*args, **kwargs)
            if len(args) > 1 and args[1] == 'r':
                for member in archive.getmembers():
                    if member.isdir():
                        member.name = member.name.rstrip('/') + '/'
            return archive

        with patch('tarfile.open', side_effect=legacy_open):
            self.ns['archive_verified'](source, self.root / 'legacy.tar')

    def test_missing_game_fails_before_changes(self):
        (self.port / 'gamedata/MM6.exe').unlink()
        before = self.ns['snapshot'](self.root)
        with self.assertRaisesRegex(RuntimeError, 'MM6.exe missing'):
            self.ns['reset'](self.port, self.state, False)
        self.assertEqual(before, self.ns['snapshot'](self.root))

    def test_delete_game_files_isolates_game_and_preserves_saves(self):
        self.ns['reset'](self.port, self.state, False, delete_game_files=True)
        # Verify MM6.exe was removed
        self.assertFalse((self.port / 'gamedata/MM6.exe').exists())
        # Verify saves inside gamedata and state are preserved
        self.assertTrue((self.port / 'gamedata/Saves/notes.txt').exists())
        self.assertTrue((self.state / 'saves/test.mm6').exists())
        # Verify backup contains isolated-gamedata
        backup = next(self.port.parent.glob('mm6-fresh-install-backup-*'))
        self.assertTrue((backup / 'isolated-gamedata').exists())

    def test_is_image_attached_without_losetup_uses_sysfs(self):
        is_attached = self.ns['is_image_attached']
        dummy_img = self.port / 'storage/state.ext4'
        with patch('glob.glob', return_value=['/sys/block/loop0/loop/backing_file']), \
             patch('builtins.open', unittest.mock.mock_open(read_data=str(dummy_img.resolve()) + '\n')), \
             patch('shutil.which', return_value=None):
            self.assertTrue(is_attached(dummy_img))

    def test_is_image_attached_returns_false_when_no_match_and_no_losetup(self):
        is_attached = self.ns['is_image_attached']
        dummy_img = self.port / 'storage/state.ext4'
        with patch('glob.glob', return_value=[]), \
             patch('shutil.which', return_value=None), \
             patch('pathlib.Path.exists', return_value=False):
            self.assertFalse(is_attached(dummy_img))

    def test_attached_image_blocks_fresh_install_reset(self):
        storage_dir = self.port / 'storage'
        storage_dir.mkdir(parents=True, exist_ok=True)
        img = storage_dir / 'state.ext4'
        img.write_bytes(b'dummy ext4')
        with patch.dict(self.ns, {'is_image_attached': lambda p: True}):
            with self.assertRaisesRegex(RuntimeError, 'State image still attached'):
                self.ns['reset'](self.port, self.state, False)
