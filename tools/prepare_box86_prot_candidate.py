"""Prepare an isolated experimental protection-only Box86 candidate, never execute it.

Downloads only the immutable upstream source commit, records archive/file hashes,
then emits a unified patch and build tree under .temp. Not a release/deployer.
"""
import hashlib
import io
import json
from pathlib import Path
import tarfile
import urllib.request
import difflib

ROOT = Path(__file__).resolve().parents[1]
COMMIT = 'fa59e748f91cee8542cfc996214bc4d582e4d6dd'
WORK = ROOT / '.temp/box86-prot-candidate'
URL = f'https://codeload.github.com/ptitSeb/box86/tar.gz/{COMMIT}'


def digest(data):
    return hashlib.sha256(data).hexdigest()


def replace_once(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f'upstream context count mismatch: {old[:70]!r}')
    return text.replace(old, new, 1)


def transform(source):
    source = replace_once(source, '#include <errno.h>', '#include <errno.h>\n#include "mm6_prot_lock.h"')
    source = replace_once(source, '#ifdef USE_CUSTOM_MUTEX\nstatic uint32_t            mutex_prot;',
        '#ifdef MM6_PROT_OWNER_LOCK\nstatic mm6_prot_lock_t      mutex_prot;\n#else\n#ifdef USE_CUSTOM_MUTEX\nstatic uint32_t            mutex_prot;')
    # Keep all other mutexes pthread; this candidate explicitly forbids global custom locks.
    source = replace_once(source, 'static pthread_mutex_t     mutex_blocks;\n#endif',
        'static pthread_mutex_t     mutex_blocks;\n#endif\n#endif\n#ifdef MM6_PROT_OWNER_LOCK\n#ifdef USE_CUSTOM_MUTEX\n#error MM6_PROT_OWNER_LOCK must not enable global USE_CUSTOM_MUTEX\n#endif\nstatic pthread_mutex_t mutex_blocks;\n#define prot_lock() mm6_prot_acquire(&mutex_prot)\n#define prot_unlock() mm6_prot_release(&mutex_prot)\n#else\n#define prot_lock() mutex_lock(&mutex_prot)\n#define prot_unlock() mutex_unlock(&mutex_prot)\n#endif')
    source = source.replace('mutex_lock(&mutex_prot);', 'prot_lock();')
    source = source.replace('mutex_unlock(&mutex_prot);', 'prot_unlock();')
    # Functions below use this final release to publish pending allocator arenas.
    source = source.replace('    prot_unlock();', '    finishProtection();')
    marker = 'static blocklist_t*        p_blocks = NULL;    // actual blocks for custom malloc\n'
    addition = '''
#ifdef MM6_PROT_OWNER_LOCK
/* Allocation of tree nodes can allocate an arena. Publish only after the
 * outer tree operation is complete, not recursively inside rb_set.
 * Cursor advances after BOTH updates; fork preserves cursor and inherited trees.
 * Signal/nonlocal interruption during tree publication remains a release gate:
 * this experimental candidate does not promise transactional rbtree mutation. */
static int registered_blocks;
static void finishProtection(void)
{
    while(mapallmem && memprot) {
        mutex_lock(&mutex_blocks);
        int index = __atomic_load_n(&registered_blocks, __ATOMIC_RELAXED);
        if(index >= n_blocks) {
            mutex_unlock(&mutex_blocks);
            break;
        }
        blocklist_t block = p_blocks[index];
        mutex_unlock(&mutex_blocks);
        uintptr_t mask = (uintptr_t)box86_pagesize - 1;
        uintptr_t base = (uintptr_t)block.block;
        if(!block.size || block.size > UINTPTR_MAX - base
           || base + block.size > UINTPTR_MAX - mask)
            mm6_prot_violation();
        uintptr_t start = base & ~mask;
        uintptr_t end = (base + block.size + mask) & ~mask;
        if(rb_set(mapallmem, start, end, 1)
           || rb_set(memprot, start, end, PROT_READ | PROT_WRITE))
            mm6_prot_violation(); /* Never mark a failed publication complete. */
        MM6_PROT_TEST_POINT("before-cursor-commit", &mutex_prot);
        /* A handler can drain while ownership is suspended. Do not increment
         * twice or move a cursor backwards after returning from that handler.
         * This guards cursor commit only, NOT interrupted tree publication. */
        __atomic_compare_exchange_n(&registered_blocks, &index, index + 1, 0,
                                    __ATOMIC_RELAXED, __ATOMIC_RELAXED);
    }
    prot_unlock();
}
#else
#define finishProtection() prot_unlock()
#endif
'''
    source = replace_once(source, marker, marker + addition)
    source = replace_once(source, '    if(mapallmem)\n        setProtection((uintptr_t)p, allocsize, PROT_READ | PROT_WRITE);', '''    if(mapallmem) {
#ifdef MM6_PROT_OWNER_LOCK
        if(!mm6_prot_owned(&mutex_prot)) {
            prot_lock();
            finishProtection();
        }
#else
        setProtection((uintptr_t)p, allocsize, PROT_READ | PROT_WRITE);
#endif
    }''')
    source = replace_once(source, '    GO(mutex_prot, 1)\n    #undef GO\n    return ret;', '''#ifdef MM6_PROT_OWNER_LOCK
    if(mm6_prot_suspend(&mutex_prot)) ret |= 2;
#else
    GO(mutex_prot, 1)
#endif
    #undef GO
    return ret;''')
    source = replace_once(source, '    GO(mutex_prot, 1)\n    #undef GO\n}', '''#ifdef MM6_PROT_OWNER_LOCK
    if(locks & 2) prot_lock();
#else
    GO(mutex_prot, 1)
#endif
    #undef GO
}''')
    source = replace_once(source, '''    GO(mutex_blocks, 0)
#ifdef MM6_PROT_OWNER_LOCK
    if(locks & 2) prot_lock();
#else
    GO(mutex_prot, 1)
#endif''', '''#ifdef MM6_PROT_OWNER_LOCK
    /* Match normal prot -> allocator lock order when restoring both. */
    if(locks & 2) prot_lock();
    GO(mutex_blocks, 0)
#else
    GO(mutex_blocks, 0)
    GO(mutex_prot, 1)
#endif''')
    source = replace_once(source, '    pthread_mutex_init(&mutex_prot, &attr);', '''#ifdef MM6_PROT_OWNER_LOCK
    /* Init/fork child only; never reset another live thread's lock. */
    mm6_prot_init(&mutex_prot);
#else
    pthread_mutex_init(&mutex_prot, &attr);
#endif''')
    source = replace_once(source, '    pthread_mutex_destroy(&mutex_prot);', '''#ifndef MM6_PROT_OWNER_LOCK
    pthread_mutex_destroy(&mutex_prot);
#endif''')
    return source


def transform_tree(source):
    # Independently reproduced by the reference-map test: unsetting a range
    # starting inside prev and extending past it must trim prev's surviving tail.
    return replace_once(source, '''        } // else fallthrough
    }
    while (next && (next->start < end)''', '''        } // else fallthrough
        prev->end = start;
    }
    while (next && (next->start < end)''')


def main():
    WORK.mkdir(parents=True, exist_ok=True)
    archive = WORK / 'upstream.tar.gz'
    if archive.exists():
        raw = archive.read_bytes()
    else:
        with urllib.request.urlopen(URL, timeout=60) as response:
            raw = response.read(32 * 1024 * 1024 + 1)
        if len(raw) > 32 * 1024 * 1024:
            raise ValueError('oversized archive')
        archive.write_bytes(raw)
    if digest(raw) != 'ed172675183984cc8d65d3fb8f795c32aae3d85a05511f0f22524cda8f801a26':
        raise ValueError('pinned upstream archive hash mismatch')
    source_root = WORK / 'source'
    refresh = source_root.exists()
    if refresh:
        previous = json.loads((WORK / 'source-provenance.json').read_text(encoding='utf-8'))
        for rel, field in [('src/custommem.c', 'custommem_after_sha256'),
                           ('src/include/mm6_prot_lock.h', 'header_sha256')]:
            if digest((source_root / rel).read_bytes()) != previous[field]:
                raise ValueError('candidate source changed externally; refusing overwrite')
    else:
        source_root.mkdir()
    # Never extract links, devices or traversal entries from the archive.
    with tarfile.open(fileobj=io.BytesIO(raw), mode='r:gz') as tf:
        original = tf.extractfile('box86-' + COMMIT + '/src/custommem.c').read().decode('utf-8')
        cmake_original = tf.extractfile('box86-' + COMMIT + '/CMakeLists.txt').read().decode('utf-8')
        tree_original = tf.extractfile('box86-' + COMMIT + '/src/tools/rbtree.c').read().decode('utf-8')
        for item in ([] if refresh else tf.getmembers()):
            parts = Path(item.name).parts
            if not parts or parts[0] != 'box86-' + COMMIT or '..' in parts:
                raise ValueError('unexpected archive path')
            if item.isdir():
                continue
            if not item.isfile():
                raise ValueError('non-regular source archive member')
            dest = source_root.joinpath(*parts[1:])
            dest.parent.mkdir(parents=True, exist_ok=True)
            with tf.extractfile(item) as stream:
                dest.write_bytes(stream.read())
    # Upstream NOGIT still generates git_head.h via a git command: replace both
    # generated revision expressions rather than executing even a read-only Git op.
    cmake_path = source_root / 'CMakeLists.txt'
    cmake_current = cmake_path.read_text(encoding='utf-8')
    cmake_patched = cmake_original.replace('$(git rev-parse --short HEAD)', 'fa59e748-mm6-prot-experimental')
    if cmake_current not in (cmake_original, cmake_patched):
        raise ValueError('CMake source changed externally; refusing overwrite')
    cmake_path.write_text(cmake_patched, encoding='utf-8', newline='\n')
    tree_path = source_root / 'src/tools/rbtree.c'
    tree_current = tree_path.read_text(encoding='utf-8')
    tree_patched = transform_tree(tree_original)
    if tree_current not in (tree_original, tree_patched):
        raise ValueError('tree source changed externally; refusing overwrite')
    tree_path.write_text(tree_patched, encoding='utf-8', newline='\n')
    source = source_root / 'src/custommem.c'
    patched = transform(original)
    source.write_text(patched, encoding='utf-8', newline='\n')
    header = (ROOT / 'tools/box86_prot_candidate/mm6_prot_lock.h').read_bytes()
    (source_root / 'src/include/mm6_prot_lock.h').write_bytes(header)
    patch = ''.join(difflib.unified_diff(original.splitlines(True), patched.splitlines(True),
                                       'a/src/custommem.c', 'b/src/custommem.c'))
    patch += ''.join(difflib.unified_diff(tree_original.splitlines(True), tree_patched.splitlines(True),
                                        'a/src/tools/rbtree.c', 'b/src/tools/rbtree.c'))
    patch += ''.join(difflib.unified_diff(cmake_original.splitlines(True), cmake_patched.splitlines(True),
                                        'a/CMakeLists.txt', 'b/CMakeLists.txt'))
    patch += ''.join(difflib.unified_diff([], header.decode().splitlines(True),
                                        '/dev/null', 'b/src/include/mm6_prot_lock.h'))
    (WORK / 'protection-owner-candidate.patch').write_text(patch, encoding='utf-8', newline='\n')
    metadata = dict(status='experimental-not-for-deployment', commit=COMMIT, url=URL,
                    archive_sha256=digest(raw), archive_bytes=len(raw),
                    tree_before_sha256=digest(tree_original.encode()),
                    tree_after_sha256=digest(tree_patched.encode()),
                    cmake_after_sha256=digest(cmake_patched.encode()),
                    custommem_before_sha256=digest(original.encode()),
                    custommem_after_sha256=digest(patched.encode()), header_sha256=digest(header),
                    patch_sha256=digest(patch.encode()), define='MM6_PROT_OWNER_LOCK',
                    limitations=['Signal interruption during rbtree mutation is not transactional.',
                                 'Hardware performance/stability untested; gettid syscall per operation.',
                                 'Other pthread locks and signal paths remain upstream.'])
    (WORK / 'source-provenance.json').write_text(json.dumps(metadata, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(metadata, indent=2))


if __name__ == '__main__':
    main()
