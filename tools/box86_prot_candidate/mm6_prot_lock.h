/* Experimental MM6 protection-only lock; not a release/runtime safety claim.
 * No pthread internals, repair thread, cached TID, or hidden libatomic mutex.
 * Owner and lock are one 32-bit word: there is no owner-publication window.
 * Does NOT make interrupted tree mutations transactional; see candidate docs.
 */
#ifndef MM6_PROT_LOCK_H
#define MM6_PROT_LOCK_H
#ifdef MM6_PROT_OWNER_LOCK
#include <stdint.h>
#include <unistd.h>
#include <sys/syscall.h>
#include <sched.h>
#include <errno.h>

typedef uint32_t mm6_prot_lock_t;
_Static_assert(__atomic_always_lock_free(sizeof(uint32_t), 0),
               "MM6 protection owner requires lock-free 32-bit atomics");
#ifndef MM6_PROT_TEST_POINT
#define MM6_PROT_TEST_POINT(name, lock) ((void)0)
#endif

static inline uint32_t mm6_prot_tid(void)
{
    /* Deliberately uncached: coherent under signal reentry and fork. Cost must
     * be measured before any production promotion. Linux SYS_gettid only. */
    long tid = syscall(SYS_gettid);
    if(tid <= 0 || (unsigned long)tid > UINT32_MAX) _exit(190);
    return (uint32_t)tid;
}
static inline void mm6_prot_violation(void)
{
    static const char message[] = "MM6_PROT invariant failure; refusing unsafe recursive/foreign release\n";
    ssize_t written = write(2, message, sizeof(message)-1);
    (void)written;
    _exit(190);
}
static inline int mm6_prot_owned(mm6_prot_lock_t* lock)
{
    int saved_errno = errno;
    uint32_t tid = mm6_prot_tid();
    int result = __atomic_load_n(lock, __ATOMIC_ACQUIRE) == tid;
    errno = saved_errno;
    return result;
}
static inline void mm6_prot_acquire(mm6_prot_lock_t* lock)
{
    int saved_errno = errno;
    const uint32_t tid = mm6_prot_tid();
    for(;;) {
        uint32_t expected = 0;
        MM6_PROT_TEST_POINT("before-acquire", lock);
        if(__atomic_compare_exchange_n(lock, &expected, tid, 0,
                                       __ATOMIC_ACQUIRE, __ATOMIC_RELAXED)) {
            MM6_PROT_TEST_POINT("after-acquire", lock);
            errno = saved_errno;
            return;
        }
        /* Recursion must be deferred at the allocator, not silently accepted
         * followed by an inner release of an outer critical section. */
        if(expected == tid) mm6_prot_violation();
        sched_yield();
    }
}
static inline int mm6_prot_suspend(mm6_prot_lock_t* lock)
{
    int saved_errno = errno;
    uint32_t expected = mm6_prot_tid();
    MM6_PROT_TEST_POINT("before-release", lock);
    int result = __atomic_compare_exchange_n(lock, &expected, 0, 0,
                                             __ATOMIC_RELEASE, __ATOMIC_RELAXED);
    MM6_PROT_TEST_POINT("after-release", lock);
    errno = saved_errno;
    return result;
}
static inline void mm6_prot_release(mm6_prot_lock_t* lock)
{
    if(!mm6_prot_suspend(lock)) mm6_prot_violation();
}
static inline void mm6_prot_init(mm6_prot_lock_t* lock)
{
    /* Before threads exist, or fork child only. Not a recovery operation. */
    __atomic_store_n(lock, 0, __ATOMIC_RELAXED);
}
#endif
#endif
