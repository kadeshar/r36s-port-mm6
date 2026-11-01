/* Upstream rbtree + candidate drain, but a tiny synthetic arena allocator.
 * Does not execute/link Box86 runtime and does not claim to test its allocator
 * or transactional safety of signal interruption inside rb_set. */
#define _GNU_SOURCE
#define MM6_PROT_OWNER_LOCK
#include <stdint.h>
static void tree_test_point(const char*, uint32_t*);
#define MM6_PROT_TEST_POINT(name, ptr) tree_test_point(name, ptr)
#include "mm6_prot_lock.h"
#include <assert.h>
#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/mman.h>
#include <sys/wait.h>
#include <signal.h>
#include <string.h>

typedef struct rbtree rbtree;
static rbtree *mapallmem, *memprot;
static mm6_prot_lock_t mutex_prot;
static pthread_mutex_t mutex_blocks = PTHREAD_MUTEX_INITIALIZER;
#define mutex_lock(m) pthread_mutex_lock(m)
#define mutex_unlock(m) pthread_mutex_unlock(m)
#define prot_lock() mm6_prot_acquire(&mutex_prot)
#define prot_unlock() mm6_prot_release(&mutex_prot)
static const uintptr_t box86_pagesize = 4096;
typedef struct { void* block; size_t size, used; void* mapping; size_t mapping_size; } blocklist_t;
static blocklist_t p_blocks[2048];
static int n_blocks;
static int force_new_arena, drain_growth;
static int force_drain_growth = 1;
static volatile sig_atomic_t trigger_cursor, in_handler, cursor_signals;
static void* arena_malloc(size_t size);
static void arena_free(void* p) { (void)p; }
static void finishProtection(void);
#include "../../.temp/box86-prot-candidate/tree_fixture.h"

static void cursor_handler(int sig)
{
    (void)sig;
    in_handler = 1;
    ++cursor_signals;
    int token = mm6_prot_suspend(&mutex_prot);
    prot_lock(); finishProtection();
    if(token) prot_lock();
    in_handler = 0;
}
static void tree_test_point(const char* point, uint32_t* ptr)
{
    (void)ptr;
    if(force_drain_growth && !strcmp(point, "before-cursor-commit")) {
        force_drain_growth = 0;
        force_new_arena = 1;
        assert(arena_malloc(64)); /* Append while drain active; next iteration must publish it. */
    }
    if(trigger_cursor && !in_handler && !strcmp(point, "before-cursor-commit")) {
        trigger_cursor = 0;
        assert(!raise(SIGUSR1));
    }
}
static void* arena_malloc(size_t size)
{
    assert(size <= 128);
    size = (size + 15) & ~(size_t)15;
    pthread_mutex_lock(&mutex_blocks);
    if(!n_blocks || p_blocks[n_blocks-1].used + size > 512 || force_new_arena) {
        force_new_arena = 0;
        assert(n_blocks < 2048);
        if(mapallmem && memprot && registered_blocks < n_blocks) ++drain_growth;
        void* mapping = mmap(NULL, 4096, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
        assert(mapping != MAP_FAILED);
        p_blocks[n_blocks++] = (blocklist_t){ .block=mapping, .size=513, .used=0,
                                             .mapping=mapping, .mapping_size=4096 };
    }
    blocklist_t* b = &p_blocks[n_blocks-1];
    void* result = (char*)b->block + b->used;
    b->used += size;
    pthread_mutex_unlock(&mutex_blocks);
    if(mapallmem && !mm6_prot_owned(&mutex_prot)) {
        prot_lock();
        finishProtection();
    }
    return result;
}
static int validate_node(rbnode* n, rbnode* parent, uintptr_t low, uintptr_t high)
{
    if(!n) return 1;
    assert(n->parent == parent && n->start >= low && n->end <= high && n->start < n->end);
    if(parent) assert(!!(n->meta & IS_LEFT) == (parent->left == n));
    if(!(n->meta & IS_BLACK)) {
        assert(!n->left || (n->left->meta & IS_BLACK));
        assert(!n->right || (n->right->meta & IS_BLACK));
    }
    int left = validate_node(n->left, n, low, n->start);
    int right = validate_node(n->right, n, n->end, high);
    assert(left == right);
    return left + !!(n->meta & IS_BLACK);
}
static void validate_tree(rbtree* tree)
{
    assert(!tree->is_unstable);
    assert(!tree->root || (!tree->root->parent && (tree->root->meta & IS_BLACK)));
    validate_node(tree->root, NULL, 0, UINTPTR_MAX);
}
static void verify_arenas(void)
{
    assert(registered_blocks == n_blocks);
    for(int i=0; i<n_blocks; ++i) {
        uintptr_t first = (uintptr_t)p_blocks[i].block;
        assert(rb_get(mapallmem, first) == 1);
        assert(rb_get(memprot, first) == (PROT_READ | PROT_WRITE));
        assert(rb_get(memprot, first + p_blocks[i].size - 1) == (PROT_READ | PROT_WRITE));
        uintptr_t page_first = first & ~(box86_pagesize-1);
        uintptr_t page_end = (first + p_blocks[i].size + box86_pagesize-1) & ~(box86_pagesize-1);
        assert(rb_get(memprot, page_first) == (PROT_READ | PROT_WRITE));
        assert(rb_get(memprot, page_end-1) == (PROT_READ | PROT_WRITE));
    }
    validate_tree(mapallmem);
    validate_tree(memprot);
}
int main(void)
{
    struct sigaction sa = {0};
    sa.sa_handler = cursor_handler;
    sigemptyset(&sa.sa_mask);
    assert(!sigaction(SIGUSR1, &sa, NULL));
    mapallmem = init_rbtree();
    memprot = init_rbtree();
    prot_lock(); finishProtection();
    /* Minimal regression for upstream rb_unset's missed left-tail trim. */
    prot_lock();
    assert(!rb_set(memprot, 100, 200, 1));
    assert(!rb_set(memprot, 250, 300, 2));
    assert(!rb_unset(memprot, 150, 280));
    assert(rb_get(memprot, 149) == 1);
    assert(rb_get(memprot, 175) == 0 && rb_get(memprot, 279) == 0);
    assert(rb_get(memprot, 280) == 2);
    finishProtection();
    trigger_cursor = 1;
    uint32_t expected[512] = {0};
    unsigned seed = 1729;
    for(int k=0; k<4000; ++k) {
        seed = seed * 1664525u + 1013904223u;
        unsigned start = seed % 511, length = 1 + ((seed >> 9) % (512-start));
        uint32_t value = 1 + ((seed >> 20) % 7);
        prot_lock();
        force_new_arena = !(k % 19); /* force allocation while rb_set holds lock */
        if(k % 3) {
            assert(!rb_set(memprot, 0x10000 + start, 0x10000 + start + length, value));
            for(unsigned j=start; j<start+length; ++j) expected[j] = value;
        } else {
            rb_unset(memprot, 0x10000 + start, 0x10000 + start + length);
            for(unsigned j=start; j<start+length; ++j) expected[j] = 0;
        }
        finishProtection();
        for(unsigned j=0; j<512; ++j) assert(rb_get(memprot, 0x10000+j) == expected[j]);
        verify_arenas();
    }
    assert(drain_growth > 0 && n_blocks > 20 && cursor_signals == 1);
    /* Large, unaligned, non-page-multiple arena must publish whole covered pages. */
    void* large = mmap(NULL, 73728, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    assert(large != MAP_FAILED);
    prot_lock();
    p_blocks[n_blocks++] = (blocklist_t){ .block=(char*)large+3, .size=65539, .used=512,
                                         .mapping=large, .mapping_size=73728 };
    finishProtection();
    verify_arenas();
    /* Inherited cursor must not replay all arena RW registrations after fork. */
    uintptr_t arena = (uintptr_t)p_blocks[0].block;
    prot_lock(); assert(!rb_set(memprot, arena, arena+1, PROT_READ)); finishProtection();
    pid_t child = fork();
    assert(child >= 0);
    if(!child) {
        mm6_prot_init(&mutex_prot);
        prot_lock(); finishProtection();
        assert(rb_get(memprot, arena) == PROT_READ);
        _exit(0);
    }
    int status;
    assert(waitpid(child, &status, 0) == child && WIFEXITED(status) && WEXITSTATUS(status)==0);
    printf("PASS: 4000 reference-map operations; %d tiny arenas; growth during draining; RB invariants; inherited cursor\n", n_blocks);
    for(int i=0; i<n_blocks; ++i) assert(!munmap(p_blocks[i].mapping, p_blocks[i].mapping_size));
    return 0;
}
