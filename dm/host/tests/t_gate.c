// Per-game baseline gate resolution (dm/host/dm_gate.h): baseline < epoch, baseline >= epoch, holds, and "[gate]" log line formatting.
#include <stdio.h>
#include <string.h>
#include "../dm_gate.h"

static int fails;
#define CHECK(c, ...) do { if (!(c)) { fails++; printf("FAIL %s:%d: ", __FILE__, __LINE__); printf(__VA_ARGS__); printf("\n"); } } while (0)

int main(void) {
    static const dm_env_gate_t gates[] = {
        {"DM_VK_IMG_DECL", 42u, "0"},
        {"DM_VK_PUSH_DELTA", 10u, "0"},
        {"DM_AUDREN_WAIT", 15u, "0"},
    };
    int reason = DM_GATE_REASON_NONE;
    const dm_env_gate_t *g;
    char line[256];

    // Existing profile with no baseline (0) is frozen below every gate
    g = dm_gate_match_in(gates, 3, "DM_VK_IMG_DECL", 0u, NULL, 0, &reason);
    CHECK(g && !strcmp(g->old_default, "0") && reason == DM_GATE_REASON_BASELINE, "baseline 0 held below epoch 42");

    // Profile at baseline 41: held for epoch 42, adopted for epoch 10 and 15
    g = dm_gate_match_in(gates, 3, "DM_VK_IMG_DECL", 41u, NULL, 0, &reason);
    CHECK(g && !strcmp(g->old_default, "0") && reason == DM_GATE_REASON_BASELINE, "baseline 41 held below epoch 42");
    dm_gate_line(line, sizeof line, g, 41u, reason);
    CHECK(!strcmp(line, "[gate] DM_VK_IMG_DECL=0 because baseline 41 < epoch 42"), "gate line: %s", line);

    g = dm_gate_match_in(gates, 3, "DM_VK_PUSH_DELTA", 41u, NULL, 0, &reason);
    CHECK(!g && reason == DM_GATE_REASON_NONE, "baseline 41 adopts epoch 10");

    // Profile at baseline 42 adopts epoch 42
    g = dm_gate_match_in(gates, 3, "DM_VK_IMG_DECL", 42u, NULL, 0, &reason);
    CHECK(!g && reason == DM_GATE_REASON_NONE, "baseline 42 adopts epoch 42");

    // Profile at baseline 42 with explicit hold keeps old default
    static const char *const holds[] = {"DM_VK_IMG_DECL"};
    g = dm_gate_match_in(gates, 3, "DM_VK_IMG_DECL", 42u, holds, 1, &reason);
    CHECK(g && !strcmp(g->old_default, "0") && reason == DM_GATE_REASON_HOLD, "baseline 42 with hold keeps old default");
    dm_gate_line(line, sizeof line, g, 42u, reason);
    CHECK(!strcmp(line, "[gate] DM_VK_IMG_DECL=0 because profile holds it (epoch 42)"), "hold line: %s", line);

    // Other switches unaffected by unrelated hold
    g = dm_gate_match_in(gates, 3, "DM_AUDREN_WAIT", 42u, holds, 1, &reason);
    CHECK(!g && reason == DM_GATE_REASON_NONE, "unrelated switch adopted");

    // Unknown switch returns NULL
    g = dm_gate_match_in(gates, 3, "DM_VK_NOT_A_GATE", 0u, NULL, 0, &reason);
    CHECK(!g && reason == DM_GATE_REASON_NONE, "unknown switch not gated");

    printf("t_gate: %s\n", fails ? "FAILED" : "ok");
    return fails != 0;
}
