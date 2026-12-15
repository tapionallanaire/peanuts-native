// What each slot of the pool tables holds (vka_tex.c "What each slot of the pool tables holds"): a slot is written only when the view it would get differs from the one it
// holds, judged by the view handle and its image's serial (a view handle may be reused once its image is gone; a serial never is). Pure C, no Vulkan: the unit test
// dm/host/tests/t_android_poolslot.c checks it
#pragma once
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

typedef struct { const void *v; uint64_t serial; } vkps_ent;
typedef struct { vkps_ent *e; uint32_t n; uint64_t writes, changes; } vkps;   // one table (a binding of the pool set)

// Slot id will hold view v of the image with serial: 1 = write it (another view than it holds, or nothing known), 0 = it holds that view already. *old: the view it held
// (NULL: none known); a write over a known view counts as a change (a slot rewritten under parts that may read it)
static inline int vkps_put(vkps *t, uint32_t id, const void *v, uint64_t serial, const void **old) {
    if (old) *old = NULL;
    if (!v) return 0;
    if (id >= t->n) {
        uint32_t n = t->n ? t->n : 1024; while (n <= id) n *= 2;
        vkps_ent *a = realloc(t->e, (size_t)n * sizeof *a); if (!a) return 1;
        memset(a + t->n, 0, (size_t)(n - t->n) * sizeof *a); t->e = a; t->n = n;
    }
    vkps_ent *s = &t->e[id];
    if (s->v == v && s->serial == serial) return 0;
    if (old) *old = s->v;
    if (s->v) t->changes++;
    s->v = v; s->serial = serial; t->writes++;
    return 1;
}
static inline void vkps_free(vkps *t) { free(t->e); memset(t, 0, sizeof *t); }

// PEANUTS: lazy ring of bindless pool descriptor sets (vka_tex.c DM_VK_POOL_RING). When a live slot is overwritten while an already-submitted command buffer may still
// be reading the active set on the GPU (g_set_fence[cur] > done), rotate to a retired set (or lazily allocate up to VKPS_RING_MAX) instead of overwriting in flight.
// Only sets with fence < cur_sub_fence are waitable so a mid-submission update never deadlocks on its own unsubmitted fence.
enum { VKPS_RING_MAX = 4 };
typedef struct {
    uint64_t fence[VKPS_RING_MAX];
    uint64_t seq[VKPS_RING_MAX];
    int cur, n;
    uint64_t rotations, waits, allocs;
} vkps_ring;

static inline void vkps_ring_init(vkps_ring *r) { memset(r, 0, sizeof *r); r->n = 1; }

// Decide which set to write to before overwriting a live slot. Returns target index; sets *need_alloc = 1 when caller must allocate slot r->n first
// (and call vkps_ring_commit_alloc on success or vkps_ring_fallback_wait on failure), or *wait_fence > 0 when caller must wait for GPU completion before writing.
static inline int vkps_ring_pick(vkps_ring *r, uint64_t done, uint64_t cur_sub_fence, int *need_alloc, uint64_t *wait_fence) {
    *need_alloc = 0; *wait_fence = 0;
    if (r->n <= 0) r->n = 1;
    if (r->fence[r->cur] <= done) return r->cur;
    // Prefer a retired set with the highest synced seq to minimize delta descriptor writes.
    int best = -1;
    for (int i = 0; i < r->n; i++) {
        if (i == r->cur || r->fence[i] > done) continue;
        if (best < 0 || r->seq[i] > r->seq[best]) best = i;
    }
    if (best >= 0) { r->cur = best; r->rotations++; return best; }
    if (r->n < VKPS_RING_MAX) { *need_alloc = 1; return r->n; }
    // All sets are still in flight: pick the oldest already-submitted set (fence < cur_sub_fence) to wait on.
    int old = -1;
    for (int i = 0; i < r->n; i++) {
        if (cur_sub_fence && r->fence[i] >= cur_sub_fence) continue;
        if (old < 0 || r->fence[i] < r->fence[old]) old = i;
    }
    if (old < 0) return r->cur;
    *wait_fence = r->fence[old];
    if (old != r->cur) { r->cur = old; r->rotations++; }
    r->waits++;
    return old;
}

static inline int vkps_ring_commit_alloc(vkps_ring *r) {
    int k = r->n++;
    r->fence[k] = 0; r->seq[k] = 0;
    r->cur = k; r->rotations++; r->allocs++;
    return k;
}

// Allocation of a new ring set failed (OOM): wait on the oldest already-submitted set if any, else stay on cur without deadlocking on cur_sub_fence.
static inline int vkps_ring_fallback_wait(vkps_ring *r, uint64_t done, uint64_t cur_sub_fence, uint64_t *wait_fence) {
    *wait_fence = 0;
    int old = -1;
    for (int i = 0; i < r->n; i++) {
        if (cur_sub_fence && r->fence[i] >= cur_sub_fence) continue;
        if (old < 0 || r->fence[i] < r->fence[old]) old = i;
    }
    if (old < 0) return r->cur;
    if (r->fence[old] > done) { *wait_fence = r->fence[old]; r->waits++; }
    if (old != r->cur) { r->cur = old; r->rotations++; }
    return old;
}
