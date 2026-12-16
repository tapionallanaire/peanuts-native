"""dm_cntpct_spin() backs off tight cntpct_el0 busy-wait loops without affecting normal reads or work loops."""  # PEANUTS
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3]


class CntpctSpin(unittest.TestCase):
    @unittest.skipUnless(shutil.which('cc'), 'C compiler required')
    def test_cntpct_spin_backoff_and_guards(self):
        src_text = (ROOT / 'dm/host/hle_thread.c').read_text(encoding='utf-8')
        start = src_text.index('static void cntpct_learn(thr_t *me)')
        end = src_text.index('// Short timed waits as polls.', start)
        cntpct_block = src_text[start:end]

        harness = r'''
#include <assert.h>
#include <stdatomic.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define SPIN_GAP_NS 20000ull
#define YIELD_IDLE_NS 50000ull
#define YIELD_LEARN_NS 1000000ull
#define YIELD_PACE_GUARD_NS 150000ull

typedef struct { const char *name; } module_t;
typedef struct thr {
    uint64_t nsvc, nyield, nbackoff, nspin, spin_site;
    const char *spin_mod;
    _Atomic uint64_t ypoll_until;
    uint64_t crun_svc, cnt_gate, cnt_gate2, crun_t0, cnt_sig, cnt_sig2, cnt_ret;
    unsigned cnt_run;
    int cnt_sig_ok;
    uint64_t clw_sig, clw_end, clw_per[4], clw_paced;
    unsigned clw_n;
} thr_t;

static thr_t g_thr;
static uint64_t g_now_ns = 1000000000ull;
static int g_detclock = 0, g_others_idle = 1, g_pace_on = 1;
static struct { int init, gate_off, pace_off; long long poll_us; char backoff[32]; } g_spincfg;
static int64_t g_yb_cap = 250000, g_yb_start = 2000000;
static _Atomic uint64_t g_y_n, g_y_bo, g_y_early, g_y_paced, g_y_per;
static uint64_t g_sleeps, g_sleep_ns_total, g_last_bo;

static void spin_env(void) { g_spincfg.init = 1; }
static int dm_detclock_enabled(void) { return g_detclock; }
static uint64_t now_ns(void) { return g_now_ns; }
static int yield_pace_on(void) { return g_pace_on; }
static int yield_others_idle(thr_t *me, uint64_t now) { (void)me; (void)now; return g_others_idle; }
static uint64_t yield_sleep_ns(uint64_t run_ns) {
    uint64_t s = run_ns / 8;
    if (s < 10000) s = 10000;
    return s < (uint64_t)g_yb_cap ? s : (uint64_t)g_yb_cap;
}
static uint64_t yield_backoff_ns(uint64_t run_ns) {
    if (!g_yb_cap || run_ns < (uint64_t)g_yb_start) return 0;
    return yield_sleep_ns(run_ns);
}
static void yield_sleep(thr_t *me, uint64_t bo) {
    (void)me;
    g_sleeps++;
    g_last_bo = bo;
    g_sleep_ns_total += bo;
    g_now_ns += bo;
}
static void yield_report(uint64_t now) { (void)now; }
static const module_t *module_of(void *p) { (void)p; static const module_t m = {"sdk"}; return &m; }
static int g_keythr;
static void *pthread_getspecific(int k) { (void)k; return &g_thr; }

''' + cntpct_block + r'''

static void reset_state(void) {
    memset(&g_thr, 0, sizeof g_thr);
    g_now_ns = 1000000000ull;
    g_sleeps = g_sleep_ns_total = g_last_bo = 0;
    g_detclock = 0; g_others_idle = 1; g_pace_on = 1;
    atomic_store(&g_y_n, 0); atomic_store(&g_y_bo, 0);
    atomic_store(&g_y_early, 0); atomic_store(&g_y_paced, 0); atomic_store(&g_y_per, 0);
}

int main(void) {
    uint64_t regs[32] = {0};
    regs[19] = 0x1000; regs[20] = 0x2000; regs[21] = 0x3000;

    // 1. Normal periodic clock reads with intervening SVCs never sleep.
    reset_state();
    for (int i = 0; i < 500; i++) {
        g_thr.nsvc++;
        g_now_ns += 500000;
        dm_cntpct_spin(0x5000, 0x100, regs);
    }
    assert(g_sleeps == 0);

    // 2. Real work loop mutating x19 between clock reads never sleeps.
    reset_state();
    for (int i = 0; i < 500; i++) {
        regs[19] = (uint64_t)i;
        g_now_ns += 5000;
        dm_cntpct_spin(0x5000, 0x100, regs);
    }
    assert(g_sleeps == 0);

    // 3. Pure clock-wait frame loop (33.33 ms frames, 5 ms work + 28.33 ms busy-wait) backs off,
    // learns the 33.33 ms period, and wakes without overrunning the deadline once learned.
    reset_state();
    regs[19] = 0x1000;
    uint64_t period = 33333333ull;
    uint64_t frame_start = g_now_ns;
    for (int f = 0; f < 6; f++) {
        g_thr.nsvc++; // frame work includes SVCs
        g_now_ns = frame_start + 5000000ull; // 5 ms of frame work
        uint64_t deadline = frame_start + period;
        uint64_t sleeps_before = g_sleeps;
        while (g_now_ns < deadline) {
            dm_cntpct_spin(0x5000, 0x100, regs);
            g_now_ns += 1000; // 1 us per spin pass
        }
        assert(g_sleeps > sleeps_before);
        if (f >= 4) {
            // Once period is learned, last sleep stops 150 us before deadline -> overrun <= 2 us.
            assert(g_now_ns - deadline <= 2000);
        }
        frame_start = deadline;
    }
    assert(atomic_load(&g_y_paced) >= 1);
    uint64_t learned = atomic_load(&g_y_per);
    assert(learned >= 32000000ull && learned <= 35000000ull);

    // 4. Two-site cntpct_el0 loop backs off cleanly as well.
    reset_state();
    uint64_t end = g_now_ns + 10000000ull;
    for (int i = 0; g_now_ns < end; i++) {
        dm_cntpct_spin(i & 1 ? 0x5004 : 0x5000, 0x100, regs);
        g_now_ns += 1000;
    }
    assert(g_sleeps > 20);

    // 5. Detclock disables back-off sleeps.
    reset_state();
    g_detclock = 1;
    for (int i = 0; i < 500; i++) {
        dm_cntpct_spin(0x5000, 0x100, regs);
        g_now_ns += 10000;
    }
    assert(g_sleeps == 0);
    return 0;
}
'''
        with tempfile.TemporaryDirectory() as td:
            src, exe = Path(td) / 'cntpct_spin.c', Path(td) / 'cntpct_spin'
            src.write_text(harness, encoding='utf-8')
            built = subprocess.run(
                ['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror', str(src), '-o', str(exe)],
                capture_output=True, text=True,
            )
            self.assertEqual(built.returncode, 0, built.stderr)
            ran = subprocess.run([str(exe)], capture_output=True, text=True)
            self.assertEqual(ran.returncode, 0, ran.stderr)


if __name__ == '__main__':
    unittest.main()
