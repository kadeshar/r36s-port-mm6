"""Static/synthetic storage regression checks; never launches the port."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
import uuid

ROOT = Path(__file__).resolve().parents[1]
PORTS = ROOT / 'sdcard/ports'


class StorageTests(unittest.TestCase):
    def test_bulky_state_is_rom_card_ext4_not_home(self):
        launcher = (PORTS / 'Might and Magic VI.sh').read_text(encoding='utf-8')
        storage = (PORTS / 'mm6/scripts/storage.sh').read_text(encoding='utf-8')
        self.assertIn('source "$MM6_PORT/scripts/storage.sh"', launcher)
        self.assertIn('mm6_prepare_storage || exit 1', launcher)
        self.assertNotIn('pd2-r36s', launcher)
        self.assertNotIn('MM6_PREFIX="$MM6_STATE/wineprefix"', launcher)
        self.assertIn('image="$MM6_PORT/storage/state.ext4"', storage)
        for name in ('MM6_PREFIX', 'MM6_WINE', 'MM6_BOX'):
            self.assertIn('export ' + name + '="$MM6_RUN/state/', storage)
        self.assertIn('mount -t ext4 -o loop,nosuid,nodev', storage)
        self.assertIn('storage_prefix_no_space', storage)
        embedded = storage.split("<<'PY'\n", 1)[1].split('\nPY\n', 1)[0]
        compile(embedded, '<storage-image-setup>', 'exec')

    def test_cleanup_precedes_mounts_and_namespace_remaps_state(self):
        launcher = (PORTS / 'Might and Magic VI.sh').read_text(encoding='utf-8')
        namespace = (PORTS / 'mm6/scripts/private-namespace.sh').read_text(encoding='utf-8')
        self.assertLess(launcher.index('trap mm6_cleanup EXIT'), launcher.index('mm6_prepare_storage ||'))
        self.assertIn('umount "$MM6_RUN/state" || clean=0', launcher)
        self.assertIn('"$clean" == 1', launcher)
        self.assertIn('MM6_PREFIX="$ALIAS/state/wineprefix"', namespace)
        self.assertIn('mount --rbind "$ORIGINAL_RUN" "$ALIAS"', namespace)

    def test_initialization_failure_logs_exit_and_disk_capacity(self):
        game = (PORTS / 'mm6/scripts/run-game.sh').read_text(encoding='utf-8')
        self.assertIn('wine_prefix_init_failed rc=$init_rc', game)
        self.assertIn('df -Pk "$MM6_PREFIX" "$MM6_STATE"', game)

    def test_launcher_checks_game_files_before_storage(self):
        launcher = (PORTS / 'Might and Magic VI.sh').read_text(encoding='utf-8')
        self.assertIn('has_game=0', launcher)
        self.assertIn('missing_game_files', launcher)
        self.assertIn('Returning to menu in 7 seconds...', launcher)
        idx_check = launcher.index('missing_game_files')
        idx_storage = launcher.index('mm6_prepare_storage')
        self.assertLess(idx_check, idx_storage)

    def test_launcher_detects_missing_game_files(self):
        bash = shutil.which('bash')
        if not bash:
            self.skipTest('bash not found in PATH')
        temp = os.path.join(tempfile.gettempdir(), 'mm6-sh-' + uuid.uuid4().hex)
        os.makedirs(temp)
        self.addCleanup(shutil.rmtree, temp, ignore_errors=True)
        ports_dir = Path(temp) / 'ports'
        ports_dir.mkdir()
        sh_script = ports_dir / 'Might and Magic VI.sh'
        shutil.copy2(PORTS / 'Might and Magic VI.sh', sh_script)
        mm6_dir = ports_dir / 'mm6'
        mm6_dir.mkdir()
        (mm6_dir / 'gamedata').mkdir()
        (mm6_dir / 'scripts').mkdir()
        shutil.copy2(PORTS / 'mm6/scripts/display-probe.sh', mm6_dir / 'scripts')
        (mm6_dir / 'scripts/verify_manifest.py').write_text('import sys; sys.exit(0)\n', encoding='utf-8')
        (mm6_dir / 'runtime-manifest.json').write_text('{}', encoding='utf-8')

        ctrl = ports_dir / 'PortMaster'
        ctrl.mkdir()
        (ctrl / 'control.txt').write_bytes(b'get_controls() { :; }\n')

        res = subprocess.run([bash, 'Might and Magic VI.sh'],
                             cwd=str(ports_dir),
                             env=dict(os.environ, WSLENV='MM6_TESTING/u', MM6_TESTING='1', XDG_DATA_HOME=str(temp)),
                             capture_output=True, text=True, errors='replace', timeout=10)
        self.assertEqual(res.returncode, 1)
        log_file = mm6_dir / 'logs/launcher.log'
        self.assertTrue(log_file.exists())
        self.assertIn('missing_game_files', log_file.read_text(encoding='utf-8'))

    def test_launcher_proceeds_when_game_files_present(self):
        bash = shutil.which('bash')
        if not bash:
            self.skipTest('bash not found in PATH')
        temp = os.path.join(tempfile.gettempdir(), 'mm6-sh-' + uuid.uuid4().hex)
        os.makedirs(temp)
        self.addCleanup(shutil.rmtree, temp, ignore_errors=True)
        ports_dir = Path(temp) / 'ports'
        ports_dir.mkdir()
        sh_script = ports_dir / 'Might and Magic VI.sh'
        shutil.copy2(PORTS / 'Might and Magic VI.sh', sh_script)
        mm6_dir = ports_dir / 'mm6'
        mm6_dir.mkdir()
        (mm6_dir / 'gamedata').mkdir()
        (mm6_dir / 'gamedata/MM6.exe').write_bytes(b'exe')
        (mm6_dir / 'scripts').mkdir()
        shutil.copy2(PORTS / 'mm6/scripts/display-probe.sh', mm6_dir / 'scripts')
        (mm6_dir / 'scripts/verify_manifest.py').write_text('import sys; sys.exit(0)\n', encoding='utf-8')
        (mm6_dir / 'runtime-manifest.json').write_text('{}', encoding='utf-8')
        (mm6_dir / 'scripts/storage.sh').write_bytes(b'mm6_prepare_storage() { echo "STORAGE_PREPARE_REACHED"; exit 0; }\n')

        ctrl = ports_dir / 'PortMaster'
        ctrl.mkdir()
        (ctrl / 'control.txt').write_bytes(b'get_controls() { :; }\n')

        res = subprocess.run([bash, 'Might and Magic VI.sh'],
                             cwd=str(ports_dir),
                             env=dict(os.environ, WSLENV='MM6_TESTING/u', MM6_TESTING='1', XDG_DATA_HOME=str(temp)),
                             capture_output=True, text=True, errors='replace', timeout=10)
        self.assertEqual(res.returncode, 0)
        self.assertIn("STORAGE_PREPARE_REACHED", res.stdout)
        log_file = mm6_dir / 'logs/launcher.log'
        if log_file.exists():
            self.assertNotIn('missing_game_files', log_file.read_text(encoding='utf-8'))

    def test_launcher_knulli_resets_sudo_when_root(self):
        launcher = (PORTS / 'Might and Magic VI.sh').read_text(encoding='utf-8')
        self.assertIn('if [[ $(id -u) -eq 0 ]]; then', launcher)
        self.assertIn('SUDO=()', launcher)

    def test_launcher_unshare_shim_fallback(self):
        launcher = (PORTS / 'Might and Magic VI.sh').read_text(encoding='utf-8')
        self.assertIn('unshare_shim.py', launcher)
        self.assertTrue((PORTS / 'mm6/scripts/unshare_shim.py').is_file())

    def test_namespace_is_mountpoint_fallback(self):
        namespace = (PORTS / 'mm6/scripts/private-namespace.sh').read_text(encoding='utf-8')
        self.assertIn('is_mountpoint()', namespace)
        self.assertIn('! is_mountpoint "$ALIAS"', namespace)
