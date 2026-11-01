"""Offline candidate checks. Does not run compiler, emulator, launcher or SSH."""
import importlib.util
from pathlib import Path
import tarfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('prot_candidate_builder', ROOT / 'tools/prepare_box86_prot_candidate.py')
BUILDER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(BUILDER)
HEADER = (ROOT / 'tools/box86_prot_candidate/mm6_prot_lock.h').read_text(encoding='utf-8')


class CandidateContract(unittest.TestCase):
    def test_immutable_source_identity(self):
        self.assertEqual(BUILDER.COMMIT, 'fa59e748f91cee8542cfc996214bc4d582e4d6dd')
        recipe = (ROOT / 'tools/prepare_box86_prot_candidate.py').read_text(encoding='utf-8')
        self.assertIn('ed172675183984cc8d65d3fb8f795c32aae3d85a05511f0f22524cda8f801a26', recipe)
        self.assertIn('experimental-not-for-deployment', recipe)

    def test_atomic_owner_without_cached_tid(self):
        self.assertIn('__atomic_always_lock_free', HEADER)
        self.assertIn('syscall(SYS_gettid)', HEADER)
        self.assertNotIn('cached_tid', HEADER)
        self.assertNotIn('pthread_mutex_', HEADER)
        self.assertIn('__ATOMIC_ACQUIRE', HEADER)
        self.assertIn('__ATOMIC_RELEASE', HEADER)
        self.assertIn('if(expected == tid) mm6_prot_violation()', HEADER)

    def test_context_mismatch_refused(self):
        with self.assertRaises(ValueError):
            BUILDER.replace_once('abc abc', 'abc', 'new')
        with self.assertRaises(ValueError):
            BUILDER.replace_once('abc', 'absent', 'new')

    def test_tree_trim_is_one_line(self):
        original = '        } // else fallthrough\n    }\n    while (next && (next->start < end)'
        patched = BUILDER.transform_tree(original)
        self.assertEqual(patched.replace('        prev->end = start;\n', ''), original)

    def test_build_has_no_target_execution_or_deployment(self):
        text = (ROOT / 'tools/box86_prot_candidate/build_armhf.sh').read_text(encoding='utf-8')
        self.assertIn('verify_source.py', text)
        self.assertIn('--target box86', text)
        self.assertNotRegex(text, r'(?m)^\s*(?:ssh|scp|ctest|sudo)\b')
        self.assertNotRegex(text, r'(?m)^\s*["\w/$.-]+/box86["\s]*$')


class PreparedCandidate(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        archive = ROOT / '.temp/box86-prot-candidate/upstream.tar.gz'
        if not archive.exists():
            raise unittest.SkipTest('optional pinned source archive not prepared; no network in tests')
        raw = archive.read_bytes()
        if BUILDER.digest(raw) != 'ed172675183984cc8d65d3fb8f795c32aae3d85a05511f0f22524cda8f801a26':
            raise AssertionError('source archive hash mismatch')
        with tarfile.open(archive) as tf:
            cls.original = tf.extractfile('box86-' + BUILDER.COMMIT + '/src/custommem.c').read().decode()
        cls.patched = BUILDER.transform(cls.original)

    def test_no_global_custom_mutex(self):
        self.assertIn('#error MM6_PROT_OWNER_LOCK must not enable global USE_CUSTOM_MUTEX', self.patched)
        self.assertIn('static pthread_mutex_t mutex_blocks;', self.patched)

    def test_cursor_commit_after_success_and_no_fork_reset(self):
        text = self.patched
        self.assertIn('__atomic_compare_exchange_n(&registered_blocks', text)
        self.assertNotIn('++registered_blocks', text)
        self.assertIn('|| rb_set(memprot, start, end, PROT_READ | PROT_WRITE)', text)
        self.assertIn('base + block.size > UINTPTR_MAX - mask', text)
        self.assertNotIn('registered_blocks = 0', text)

    def test_restore_uses_same_lock_order(self):
        text = self.patched.split('void relockCustommemMutex(int locks)', 1)[1].split('static void init_mutexes', 1)[0]
        branch = text.split('#ifdef MM6_PROT_OWNER_LOCK', 1)[1].split('#else', 1)[0]
        self.assertLess(branch.index('prot_lock()'), branch.index('GO(mutex_blocks, 0)'))

    def test_generated_source_matches_current_recipe(self):
        current = ROOT / '.temp/box86-prot-candidate/source/src/custommem.c'
        if not current.exists():
            self.skipTest('candidate source not prepared')
        self.assertEqual(current.read_text(encoding='utf-8'), self.patched)


if __name__ == '__main__':
    unittest.main()
