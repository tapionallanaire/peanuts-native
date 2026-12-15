// The pool tables' slots on the Android replay (dm/gfx/vk_android/vka_poolslot.h): a slot is written only when the view it would get is another than it holds, judged by
// the view handle and its image's serial, and a write over a known view counts as a change (a slot rewritten while parts that may read it are on the GPU)
#include "../../gfx/vk_android/vka_poolslot.h"
#include <stdio.h>

static int g_fail;
#define CHECK(c, ...) do { if (!(c)) { g_fail++; printf("FAIL %s:%d: ", __FILE__, __LINE__); printf(__VA_ARGS__); printf("\n"); } } while (0)

int main(void) {
    vkps t = {0}; const void *old = (const void *)1;
    int a, b; const void *va = &a, *vb = &b;
    CHECK(vkps_put(&t, 5, va, 10, &old) == 1 && old == NULL && t.writes == 1 && t.changes == 0, "a first write: written, no change");
    CHECK(vkps_put(&t, 5, va, 10, &old) == 0 && t.writes == 1, "the same view again: not written");
    CHECK(vkps_put(&t, 5, vb, 10, &old) == 1 && old == va && t.changes == 1, "another view of the same image: written, a change");
    CHECK(vkps_put(&t, 5, vb, 11, &old) == 1 && old == vb && t.changes == 2, "the same handle of a new image (a handle reused after its image went): written");
    CHECK(vkps_put(&t, 5, NULL, 0, &old) == 0 && t.e[5].v == vb, "no view: nothing written, the slot keeps what it holds");
    CHECK(vkps_put(&t, 3000000, va, 1, &old) == 1 && t.n > 3000000 && t.e[5].v == vb && t.e[5].serial == 11, "a high ID: the table grows, earlier slots kept");
    CHECK(vkps_put(&t, 4096, va, 1, NULL) == 1 && vkps_put(&t, 4096, va, 1, NULL) == 0, "without old");
    vkps_free(&t);

    // PEANUTS: vkps_ring rotation and fence-safety checks (DM_VK_POOL_RING)
    vkps_ring r; vkps_ring_init(&r);
    int na = 0; uint64_t wf = 0;
    CHECK(vkps_ring_pick(&r, 0, 1, &na, &wf) == 0 && !na && !wf && r.cur == 0 && r.rotations == 0, "idle set 0: reused without rotation");
    r.fence[0] = 5; r.seq[0] = 100;
    CHECK(vkps_ring_pick(&r, 5, 6, &na, &wf) == 0 && !na && !wf, "completed set 0: reused without rotation");
    CHECK(vkps_ring_pick(&r, 4, 6, &na, &wf) == 1 && na == 1 && !wf, "busy set 0: asks to lazily allocate set 1");
    CHECK(vkps_ring_commit_alloc(&r) == 1 && r.n == 2 && r.cur == 1 && r.allocs == 1 && r.rotations == 1, "set 1 committed");
    r.fence[1] = 6; r.seq[1] = 120;
    CHECK(vkps_ring_pick(&r, 5, 7, &na, &wf) == 0 && !na && !wf && r.cur == 0, "set 0 retired while set 1 busy: rotates back to set 0 without alloc");
    r.fence[0] = 7; r.seq[0] = 150;
    CHECK(vkps_ring_pick(&r, 5, 8, &na, &wf) == 2 && na == 1 && !wf, "sets 0,1 busy: allocates set 2");
    vkps_ring_commit_alloc(&r); r.fence[2] = 8; r.seq[2] = 180;
    CHECK(vkps_ring_pick(&r, 5, 9, &na, &wf) == 3 && na == 1 && !wf, "sets 0,1,2 busy: allocates set 3");
    vkps_ring_commit_alloc(&r); r.fence[3] = 9; r.seq[3] = 200;
    // All 4 sets busy (fences 7, 6, 8, 9), done=5, cur_sub=10 -> must pick oldest (set 1, fence 6) and wait on 6
    CHECK(vkps_ring_pick(&r, 5, 10, &na, &wf) == 1 && !na && wf == 6 && r.cur == 1 && r.waits == 1, "all 4 busy: waits on oldest submitted set 1 (fence 6)");
    // Multiple retired sets: picks highest seq (set 2 seq 180 over set 0 seq 150)
    r.fence[1] = 10; r.seq[1] = 220;
    CHECK(vkps_ring_pick(&r, 8, 11, &na, &wf) == 2 && !na && !wf && r.cur == 2, "multiple retired: prefers highest synced seq");
    // Mid-submission OOM fallback when only set 0 exists with fence == cur_sub_fence -> never waits on own unsubmitted fence
    vkps_ring r2; vkps_ring_init(&r2); r2.fence[0] = 42;
    CHECK(vkps_ring_fallback_wait(&r2, 40, 42, &wf) == 0 && wf == 0, "OOM fallback never deadlocks on current unsubmitted fence");
    // OOM fallback when set 0 has an already-submitted fence < cur_sub_fence -> waits on it
    CHECK(vkps_ring_fallback_wait(&r2, 40, 43, &wf) == 0 && wf == 42 && r2.waits == 1, "OOM fallback waits on already-submitted fence");

    if (g_fail) { printf("t_android_poolslot: %d FAILED\n", g_fail); return 1; }
    printf("PASS: pool table slots (vka_poolslot.h): written only when their view changes, changes counted, ring rotation verified\n");
    return 0;
}
