"""PEANUTS(upstream-candidate): Exercise the production Vulkan completion records with a controlled GPU timeline.

The GPU and the completion thread can progress independently. No game files or
graphics driver are needed; record publication, polling and locking are real.
"""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3]


class FencePoll(unittest.TestCase):
    @unittest.skipUnless(shutil.which('cc'), 'C compiler required')
    def test_completion_and_polling(self):
        source = (ROOT / 'dm/gfx/vk_android/vka_dev.c').read_text()
        records = source[source.index('enum { POST_RING ='):source.index('// ---------- Gates ----------')]
        completion = source[source.index('static void *completion_main(void *arg) {'):source.index('// ---------- Scratch memory ----------')]
        compwake = (ROOT / 'dm/gfx/vk_android/vka_compwake.h').read_text().replace('#pragma once', '')   # vka_dev.c's #include of it
        pre = r'''
#define _POSIX_C_SOURCE 200809L
#include <assert.h>
#include <pthread.h>
#include <sched.h>
#include <stdatomic.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>
typedef int VkResult;
typedef int VkSemaphore;
enum { VK_SUCCESS = 0, VK_TIMEOUT = 2 };
static struct { int dev, tl; } V;
static _Atomic uint64_t gpu;
static _Atomic int counter_error, worker_waits;
static uint64_t now_ns(void) {
    struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t);
    return (uint64_t)t.tv_sec * 1000000000 + t.tv_nsec;
}
static int counter(int dev, int tl, uint64_t *v) {
    (void)dev; (void)tl; *v = atomic_load(&gpu); return atomic_load(&counter_error);
}
static struct { int (*vkGetSemaphoreCounterValue)(int, int, uint64_t *); } vk = {counter};
#define VRED(...) do { fprintf(stderr, __VA_ARGS__); abort(); } while (0)
#define VKA_ENV(k, fallback) (fallback)
#define pthread_setname_np(...) ((void)0)
static void vka_fp_host(const char *name) { (void)name; }
static void vka_exec_stall_parts(void) {}
void vka_perf_thread(int nice) { (void)nice; }
static int vka_worker_cpu_wait(uint64_t f) { (void)f; atomic_fetch_add(&worker_waits, 1); return 1; }
static void vka_worker_cpu_wait_end(int w) { atomic_fetch_sub(&worker_waits, w); }
static int vka_hung(void) { return 0; }
static uint64_t vka_hang_ns(void) { return 10000000000ull; }
static uint64_t vka_fence_queued(void) { return atomic_load(&gpu); }
static void hang_declare(uint64_t f, uint64_t v, double t, const char *s) {
    (void)f; (void)v; (void)t; (void)s; abort();
}
static _Atomic int feedback_allowed, feedback_entered, feedback_returned;
static VkResult vka_tl_wait(int tl, uint64_t want, uint64_t timeout) {
    (void)tl; (void)timeout;
    atomic_store(&feedback_entered, 1);
    while (!atomic_load(&feedback_allowed) || atomic_load(&gpu) < want) sched_yield();
    atomic_fetch_add(&feedback_returned, 1);
    return VK_SUCCESS;
}
'''
        cases = r'''
static _Atomic uint64_t effects;
static _Atomic int pause_effect, effect_entered, effect_release, after_calls;
static void apply(void *p, int n) {
    assert(n == 1); uint64_t f = *(uint64_t *)p;
    if (atomic_load(&pause_effect)) {
        atomic_store(&effect_entered, 1);
        while (!atomic_load(&effect_release)) sched_yield();
    }
    // Exactly once and in order, including when the two completion paths race.
    assert(atomic_load(&effects) + 1 == f);
    atomic_store(&effects, f); free(p);
}
static uint64_t post(void) {
    uint64_t f = vka_fence_next(), *p = malloc(sizeof *p); assert(p); *p = f;
    vka_fence_post(f, p, 1, apply); return f;
}
static void after(void *p) {
    assert(vka_done() >= (uintptr_t)p);
    assert(atomic_load(&effects) >= (uintptr_t)p);
    atomic_fetch_add(&after_calls, 1);
}
static void *poller(void *p) {
    uint64_t f = (uintptr_t)p, until = now_ns() + 2000000000ull;
    while (!vka_wait_done(f, 0)) { assert(now_ns() < until); sched_yield(); }
    assert(atomic_load(&effects) >= f); return NULL;
}
static void entered(_Atomic int *flag) {
    uint64_t until = now_ns() + 2000000000ull;
    while (!atomic_load(flag)) { assert(now_ns() < until); sched_yield(); }
}
static void *release_owner(void *p) {
    (void)p; struct timespec delay = {0, 20000000}; nanosleep(&delay, NULL);
    atomic_store(&effect_release, 1); return NULL;
}
int main(int argc, char **argv) {
    assert(argc == 2);
    if (!strcmp(argv[1], "poll")) {
        for (int i = 0; i < 3; i++) post();
        vka_after(2, after, (void *)2);
        atomic_store(&gpu, 2);
        // The GPU is finished, but the background completion thread has not run.
        assert(vka_wait_done(1, 0));
        assert(vka_wait_done(2, 0) && atomic_load(&effects) == 2);
        assert(!vka_wait_done(3, 0) && vka_done() == 2 && !atomic_load(&after_calls));
        // Resource retirement cannot run on a poller's thread while it holds a resource lock.
        pthread_t feedback; assert(!pthread_create(&feedback, NULL, completion_main, NULL));
        entered(&after_calls); assert(atomic_load(&after_calls) == 1);
        atomic_store(&gpu, 3); assert(vka_wait_done(3, 0));
        assert(atomic_load(&effects) == 3 && !atomic_load(&worker_waits));
        // An unposted future fence must not be invented by a high counter.
        atomic_store(&gpu, 99); assert(!vka_wait_done(99, 0) && vka_done() == 3);
    } else if (!strcmp(argv[1], "pending")) {
        post(); uint64_t t0 = now_ns();
        assert(!vka_wait_done(1, 0));
        assert(!vka_wait_done(1, 5000000));
        assert(now_ns() - t0 < 200000000 && !atomic_load(&worker_waits));
        assert(!atomic_load(&effects) && !vka_done());
        atomic_store(&gpu, 1); atomic_store(&counter_error, -4);
        assert(!vka_wait_done(1, 0) && !vka_done() && !atomic_load(&effects));
    } else if (!strcmp(argv[1], "owner")) {
        post(); post(); post(); atomic_store(&gpu, 2); atomic_store(&pause_effect, 1);
        pthread_t owner; assert(!pthread_create(&owner, NULL, poller, (void *)2));
        entered(&effect_entered);
        assert(!vka_wait_done(3, 0)); // Pending GPU work still returns immediately, even with a CPU owner.
        pthread_t release; assert(!pthread_create(&release, NULL, release_owner, NULL));
        // The GPU is done. A busy CPU completion owner must not turn that into
        // a timeout, or report success before its writes are actually visible.
        assert(vka_wait_done(1, 0) && atomic_load(&effects) >= 1);
        assert(!pthread_join(release, NULL) && !pthread_join(owner, NULL));
        assert(vka_done() == 2 && atomic_load(&effects) == 2);
    } else if (!strcmp(argv[1], "race")) {
        post(); atomic_store(&gpu, 1);
        pthread_t feedback; assert(!pthread_create(&feedback, NULL, completion_main, NULL));
        entered(&feedback_entered);
        assert(vka_wait_done(1, 0)); // Feedback is deliberately held behind this waiter.
        atomic_store(&feedback_allowed, 1); entered(&feedback_returned);
        for (int round = 0; round < 40; round++) {
            uint64_t f = 0;
            for (int k = 0; k < 128; k++) f = post();
            atomic_store(&gpu, f);
            pthread_t waiters[4];
            for (int k = 0; k < 4; k++) assert(!pthread_create(waiters + k, NULL, poller, (void *)(uintptr_t)f));
            for (int k = 0; k < 4; k++) assert(!pthread_join(waiters[k], NULL));
            assert(vka_done() == f && atomic_load(&effects) == f);
        }
        assert(vka_done() > POST_RING); // Reused slots cannot be completed twice by stale feedback.
    } else abort();
    printf("%s passed\n", argv[1]); return 0;
}
'''
        with tempfile.TemporaryDirectory() as td:
            src, exe = Path(td) / 'fences.c', Path(td) / 'fences'
            src.write_text(pre + compwake + records + completion + cases)
            subprocess.run(['cc', '-std=gnu11', '-O1', '-g', '-Wall', '-Wextra', '-Werror',
                            '-Wno-unused-function', '-Wno-unused-variable', '-pthread',
                            '-fsanitize=address,undefined', str(src), '-o', str(exe)], check=True)
            for case in ('poll', 'pending', 'owner', 'race'):
                with self.subTest(case=case):
                    ran = subprocess.run([str(exe), case], capture_output=True, text=True, timeout=15)
                    self.assertEqual(ran.returncode, 0, ran.stdout + ran.stderr)


if __name__ == '__main__':
    unittest.main()
