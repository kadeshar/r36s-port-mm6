"""Fail closed before synthetic tests/build if the prepared source is stale/modified."""
import hashlib
import importlib.util
import json
from pathlib import Path
import tarfile

ROOT = Path(__file__).resolve().parents[2]
WORK = ROOT / '.temp/box86-prot-candidate'
spec = importlib.util.spec_from_file_location('candidate', ROOT / 'tools/prepare_box86_prot_candidate.py')
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)

def sha(data):
    return hashlib.sha256(data).hexdigest()

meta = json.loads((WORK / 'source-provenance.json').read_text(encoding='utf-8'))
archive = WORK / 'upstream.tar.gz'
assert sha(archive.read_bytes()) == 'ed172675183984cc8d65d3fb8f795c32aae3d85a05511f0f22524cda8f801a26'
assert sha((WORK / 'protection-owner-candidate.patch').read_bytes()) == meta['patch_sha256']
header = (ROOT / 'tools/box86_prot_candidate/mm6_prot_lock.h').read_bytes()
assert sha(header) == meta['header_sha256']
assert (WORK / 'source/src/include/mm6_prot_lock.h').read_bytes() == header
manifest = {}
with tarfile.open(archive) as tf:
    for item in tf.getmembers():
        if not item.isfile():
            continue
        rel = '/'.join(Path(item.name).parts[1:])
        original = tf.extractfile(item).read()
        expected = original
        if rel == 'src/custommem.c':
            expected = builder.transform(original.decode()).encode()
        elif rel == 'src/tools/rbtree.c':
            expected = builder.transform_tree(original.decode()).encode()
        elif rel == 'CMakeLists.txt':
            expected = original.replace(b'$(git rev-parse --short HEAD)', b'fa59e748-mm6-prot-experimental')
        actual = (WORK / 'source' / rel).read_bytes()
        if actual != expected:
            raise ValueError(f'stale/modified upstream source: {rel}')
        manifest[rel] = sha(actual)
manifest['src/include/mm6_prot_lock.h'] = sha(header)
print(f'PASS: exact upstream plus intended candidate changes ({len(manifest)} source files)')
(WORK / 'verified-source-manifest.json').write_text(json.dumps(manifest, sort_keys=True, indent=2)+'\n', encoding='utf-8')
