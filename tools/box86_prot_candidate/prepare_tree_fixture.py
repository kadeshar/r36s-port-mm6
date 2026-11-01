"""Extract upstream tree and the ACTUAL generated drain for native synthetic tests."""
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
WORK = ROOT / '.temp/box86-prot-candidate'
source = (WORK / 'source/src/tools/rbtree.c').read_text(encoding='utf-8')
body = source[source.index('typedef struct rbnode'):]
body = body[:body.index('\n#ifdef RBTREE_TEST\nint main()')]
custommem = (WORK / 'source/src/custommem.c').read_text(encoding='utf-8')
drain = custommem[custommem.index('static int registered_blocks;'):]
drain = drain[:drain.index('\n#else\n#define finishProtection')]
fixture = ('/* Generated from pinned rbtree.c and actual candidate drain. */\n'
           '#define rbtreeMalloc arena_malloc\n#define rbtreeFree arena_free\n'
           '#define LOG_NONE 0\n#define printf_log(level, ...) fprintf(stderr, __VA_ARGS__)\n'
           '#define dynarec_log(...) ((void)0)\n'
           + body + '\n' + drain + '\n')
(WORK / 'tree_fixture.h').write_text(fixture, encoding='utf-8', newline='\n')
