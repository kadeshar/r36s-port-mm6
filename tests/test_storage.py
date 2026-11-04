"""Static/synthetic storage regression checks; never launches the port."""
from pathlib import Path
import unittest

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
