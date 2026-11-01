/* Native synthetic harness. Never links/executes Wine, Box86, or game assets. */
#define _GNU_SOURCE
#define MM6_PROT_OWNER_LOCK
#include <stdint.h>
static void test_point(const char*, uint32_t*);
#define MM6_PROT_TEST_POINT(name, lock) test_point(name, lock)
#include "mm6_prot_lock.h"
#include <assert.h>
#include <pthread.h>
#include <signal.h>
#include <setjmp.h>
#include <stdio.h>
#include <string.h>
#include <sys/wait.h>

static mm6_prot_lock_t lock;
static const char* volatile inject_point;
static volatile sig_atomic_t injected, in_hook, abandon;
static sigjmp_buf escape;
static unsigned long counter;
static void handler(int signo)
{
    (void)signo;
    int token = mm6_prot_suspend(&lock);
    mm6_prot_acquire(&lock);
    mm6_prot_release(&lock);
    if(abandon) siglongjmp(escape, 1); /* Box86 abandonment path does not relock. */
    if(token) mm6_prot_acquire(&lock);
}
static void test_point(const char* point, uint32_t* ptr)
{
    (void)ptr;
    if(!in_hook && inject_point && !strcmp(point, inject_point)) {
        in_hook = 1;
        ++injected;
        raise(SIGUSR1);
        in_hook = 0;
    }
}
static void* worker(void* unused)
{
    (void)unused;
    for(int i=0; i<20000; ++i) {
        mm6_prot_acquire(&lock);
        ++counter;
        mm6_prot_release(&lock);
    }
    return NULL;
}
static void* foreign_release(void* unused)
{
    (void)unused;
    assert(!mm6_prot_suspend(&lock));
    return NULL;
}
static void require_child_exit(pid_t child, int expected)
{
    int status;
    assert(waitpid(child, &status, 0) == child);
    assert(WIFEXITED(status) && WEXITSTATUS(status) == expected);
}
int main(void)
{
    setbuf(stdout, NULL);
    puts("stage=owner");
    struct sigaction sa = {0};
    sa.sa_handler = handler;
    sigemptyset(&sa.sa_mask);
    assert(!sigaction(SIGUSR1, &sa, NULL));
    mm6_prot_init(&lock);
    errno = EDOM;
    mm6_prot_acquire(&lock);
    assert(mm6_prot_owned(&lock) && errno == EDOM);
    pthread_t t;
    assert(!pthread_create(&t, NULL, foreign_release, NULL));
    assert(!pthread_join(t, NULL));
    assert(mm6_prot_owned(&lock));
    assert(mm6_prot_suspend(&lock) == 1);
    assert(mm6_prot_suspend(&lock) == 0); /* no token when already free */
    mm6_prot_acquire(&lock);
    mm6_prot_release(&lock);
    assert(errno == EDOM);

    puts("stage=signal-return");
    const char* points[] = {"before-acquire", "after-acquire", "before-release", "after-release"};
    for(int i=0; i<4; ++i) {
        printf("return-point=%s\n", points[i]);
        injected = 0;
        inject_point = points[i];
        mm6_prot_acquire(&lock);
        assert(mm6_prot_owned(&lock));
        mm6_prot_release(&lock);
        assert(!mm6_prot_owned(&lock) && injected > 0);
    }
    inject_point = NULL;
    puts("stage=signal-abandon");
    for(int i=0; i<4; ++i) {
        mm6_prot_init(&lock);
        in_hook = 0;
        abandon = 1;
        if(!sigsetjmp(escape, 1)) {
            inject_point = points[i];
            mm6_prot_acquire(&lock);
            mm6_prot_release(&lock);
            assert(!"injection did not abandon");
        }
        inject_point = NULL;
        in_hook = abandon = 0;
        assert(__atomic_load_n(&lock, __ATOMIC_ACQUIRE) == 0);
        mm6_prot_acquire(&lock);
        mm6_prot_release(&lock);
    }
    /* The previous pthread representation permits this split state. */
    struct { int word, owner, users; } split = {2, 0, 0};
    assert(split.word != 0 && split.owner == 0 && split.users == 0);

    pthread_t workers[4];
    for(int i=0; i<4; ++i) assert(!pthread_create(&workers[i], NULL, worker, NULL));
    for(int i=0; i<4; ++i) assert(!pthread_join(workers[i], NULL));
    assert(counter == 80000);

    mm6_prot_acquire(&lock);
    pid_t child = fork();
    assert(child >= 0);
    if(!child) {
        assert(!mm6_prot_owned(&lock)); /* parent TID not reused in child */
        mm6_prot_init(&lock); /* production child-atfork hook */
        mm6_prot_acquire(&lock);
        assert(mm6_prot_owned(&lock));
        mm6_prot_release(&lock);
        _exit(0);
    }
    require_child_exit(child, 0);
    assert(mm6_prot_owned(&lock));
    mm6_prot_release(&lock);
    child = fork();
    assert(child >= 0);
    if(!child) {
        mm6_prot_acquire(&lock);
        mm6_prot_acquire(&lock); /* reject recursion, never silently unlock outer */
        _exit(1);
    }
    require_child_exit(child, 190);
    puts("PASS: owner transitions, signal return/abandon, foreign owner, contention, fork, recursion rejection");
    return 0;
}
