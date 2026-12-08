// Default gates (dm/gfx/vk_android/vka_gate.h): a game below a default gate's epoch keeps its old default, a game at or above the epoch takes the new one, a
// switch without a default gate is never touched, and the "[gate]" log line's form
#include <stdio.h>
#include <string.h>
#include "../../gfx/vk_android/vka_gate.h"

static int fails;
#define CHECK(c, ...) do { if (!(c)) { fails++; printf("FAIL %s:%d: ", __FILE__, __LINE__); printf(__VA_ARGS__); printf("\n"); } } while (0)

int main(void) {
    static const vka_gate t[] = {{"DM_VK_A", 2, 1}, {"DM_VK_B", 5, 0.5}};
    CHECK(vka_gate_of(t, 2, "DM_VK_A", 0) == &t[0], "baseline 0 is below epoch 2: the old default");
    CHECK(vka_gate_of(t, 2, "DM_VK_A", 1) == &t[0], "baseline 1 is below epoch 2");
    CHECK(vka_gate_of(t, 2, "DM_VK_A", 2) == NULL, "baseline 2 took epoch 2: the new default");
    CHECK(vka_gate_of(t, 2, "DM_VK_B", 4) == &t[1] && vka_gate_of(t, 2, "DM_VK_B", 9) == NULL, "each gate by its own epoch");
    CHECK(vka_gate_of(t, 2, "DM_VK_C", 0) == NULL && vka_gate_of(t, 2, "DM_VK_", 0) == NULL, "a switch without a gate");
    CHECK(vka_gate_of(t, 0, "DM_VK_A", 0) == NULL, "no gates");
    CHECK(VKA_NGATES >= 0 && vka_gates[VKA_NGATES].key == NULL, "the generated table ends with its stand-in row");
    for (int i = 0; i < VKA_NGATES; i++) CHECK(vka_gates[i].key && !strncmp(vka_gates[i].key, "DM_VK_", 6) && vka_gates[i].epoch >= 1, "generated row %d", i);

    char b[192];
    vka_gate_line(b, sizeof b, &t[1], 4);
    CHECK(!strcmp(b, "[gate] DM_VK_B=0.5: its default before epoch 5, which this game's baseline 4 has not taken"), "%s", b);
    if (fails) return 1;
    printf("t_android_gate: ok\n");
    return 0;
}
