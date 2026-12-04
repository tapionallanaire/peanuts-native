// Per-game baseline gate resolution (docs/env_switches.tsv epoch and old_default columns, game.tsv baseline and hold keys).
// Header only, no Vulkan or Android headers: dm/host/tests/t_gate.c tests it directly on the host PC.
// Resolution order (first hit wins):
//   1. Live control or env.txt (vka_ctl.c str_get / host getenv)
//   2. Profile option or dedicated key
//   3. [auto] rule for this driver (vka_auto.h / vka_auto_active)
//   4. Gate row whose epoch is above the profile's baseline (or explicitly held by the profile): returns old_default, logged as [gate]
//   5. The call site's default
#ifndef DM_GATE_H
#define DM_GATE_H

#include <stdint.h>
#include <stdio.h>
#include <string.h>

typedef struct {
    const char *key;
    uint32_t epoch;
    const char *old_default;
} dm_env_gate_t;

enum {
    DM_GATE_REASON_NONE = 0,
    DM_GATE_REASON_BASELINE = 1,
    DM_GATE_REASON_HOLD = 2,
};

#ifndef DM_ENV_GATES_CUSTOM
#  if defined(__has_include)
#    if __has_include("env_gates_gen.h")
#      include "env_gates_gen.h"
#    endif
#  endif
#endif

#ifndef DM_ENV_GATES_DEFINED
#define DM_ENV_GATES_DEFINED 1
#define DM_ENV_CURRENT_EPOCH 0u
enum { DM_ENV_GATE_COUNT = 0 };
static const dm_env_gate_t dm_env_gates[1] = { {NULL, 0u, NULL} };
#endif

static inline int dm_gate_is_held(const char *key, const char *const *holds, int nholds) {
    if (!key || !holds || nholds <= 0) return 0;
    for (int i = 0; i < nholds; i++) {
        if (holds[i] && !strcmp(holds[i], key)) return 1;
    }
    return 0;
}

// Look up key in an explicit gate table against baseline and an explicit hold list.
// Returns the matching gate row when the old default applies, or NULL when the new default applies.
static inline const dm_env_gate_t *dm_gate_match_in(const dm_env_gate_t *gates, int ngates, const char *key,
                                                    uint32_t baseline, const char *const *holds, int nholds, int *reason) {
    if (reason) *reason = DM_GATE_REASON_NONE;
    if (!gates || ngates <= 0 || !key || !*key) return NULL;
    for (int i = 0; i < ngates; i++) {
        const dm_env_gate_t *g = &gates[i];
        if (!g->key || g->epoch == 0 || !g->old_default) continue;
        if (strcmp(g->key, key) != 0) continue;
        if (baseline < g->epoch) {
            if (reason) *reason = DM_GATE_REASON_BASELINE;
            return g;
        }
        if (dm_gate_is_held(key, holds, nholds)) {
            if (reason) *reason = DM_GATE_REASON_HOLD;
            return g;
        }
        return NULL;
    }
    return NULL;
}

// Format the "[gate]" log line (no prefix, no newline) for one active gate.
static inline void dm_gate_line(char *b, size_t n, const dm_env_gate_t *g, uint32_t baseline, int reason) {
    if (!b || !n || !g) return;
    if (reason == DM_GATE_REASON_HOLD) {
        snprintf(b, n, "[gate] %s=%s because profile holds it (epoch %u)", g->key, g->old_default, (unsigned)g->epoch);
    } else {
        snprintf(b, n, "[gate] %s=%s because baseline %u < epoch %u", g->key, g->old_default, (unsigned)baseline, (unsigned)g->epoch);
    }
}

static inline uint32_t dm_gate_profile_baseline(void) {
#ifdef DM_GAME_BASELINE
    return (uint32_t)DM_GAME_BASELINE;
#else
    return 0u;
#endif
}

static inline int dm_gate_profile_holds_key(const char *key) {
    (void)key;
#if defined(DM_RUNTIME_PROFILE) && defined(DM_GAME_NHOLDS)
    for (unsigned i = 0; i < (unsigned)g_profile.nholds; i++) {
        if (!strcmp(g_profile.holds[i], key)) return 1;
    }
#elif defined(DM_GAME_NHOLDS) && defined(DM_GAME_HOLDS)
    static const char *const h[] = DM_GAME_HOLDS;
    for (int i = 0; i < DM_GAME_NHOLDS; i++) {
        if (h[i] && !strcmp(h[i], key)) return 1;
    }
#endif
    return 0;
}

// Look up key in the build's generated gate table against the active game profile.
static inline const dm_env_gate_t *dm_gate_lookup(const char *key, int *reason) {
    if (reason) *reason = DM_GATE_REASON_NONE;
    if (DM_ENV_GATE_COUNT <= 0 || !key || !*key) return NULL;
    uint32_t bl = dm_gate_profile_baseline();
    for (int i = 0; i < DM_ENV_GATE_COUNT; i++) {
        const dm_env_gate_t *g = &dm_env_gates[i];
        if (!g->key || g->epoch == 0 || !g->old_default) continue;
        if (strcmp(g->key, key) != 0) continue;
        if (bl < g->epoch) {
            if (reason) *reason = DM_GATE_REASON_BASELINE;
            return g;
        }
        if (dm_gate_profile_holds_key(key)) {
            if (reason) *reason = DM_GATE_REASON_HOLD;
            return g;
        }
        return NULL;
    }
    return NULL;
}

static inline const char *dm_gate_str(const char *key) {
    const dm_env_gate_t *g = dm_gate_lookup(key, NULL);
    return g ? g->old_default : NULL;
}

#endif
