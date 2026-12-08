// Unsupported MSAA sample count fallback (dm/gfx/vk_android/vka_msaa.h): Mali lacks 2x MSAA (1|4, 1|4|8, 1|4|8|16), Adreno keeps 2x, fallback down when no higher count exists
#include <stdio.h>
#include "../../gfx/vk_android/vka_msaa.h"

static int fails;
#define CHECK(c, ...) do { if (!(c)) { fails++; printf("FAIL %s:%d: ", __FILE__, __LINE__); printf(__VA_ARGS__); printf("\n"); } } while (0)

int main(void) {
    // Supported counts pass through unchanged (Adreno 1|2|4, Mali 1|4|8)
    CHECK(vka_pick_samples(1, 0x5) == 1, "1x on Mali 1|4");
    CHECK(vka_pick_samples(2, 0x7) == 2, "2x on Adreno 1|2|4 stays 2x");
    CHECK(vka_pick_samples(4, 0x5) == 4, "4x on Mali 1|4 stays 4x");
    CHECK(vka_pick_samples(8, 0xd) == 8, "8x on Mali 1|4|8 stays 8x");

    // Mali Valhall/Bifrost (no VK_SAMPLE_COUNT_2_BIT): 2x promotes to 4x
    CHECK(vka_pick_samples(2, 0x5) == 4, "2x on Mali 1|4 promotes to 4x");
    CHECK(vka_pick_samples(2, 0xd) == 4, "2x on Mali 1|4|8 promotes to 4x");
    CHECK(vka_pick_samples(2, 0x1d) == 4, "2x on Mali 1|4|8|16 promotes to 4x");

    // No higher supported count: falls back to largest lower supported count
    CHECK(vka_pick_samples(8, 0x5) == 4, "8x on Mali 1|4 falls back to 4x");
    CHECK(vka_pick_samples(16, 0xd) == 8, "16x on Mali 1|4|8 falls back to 8x");
    CHECK(vka_pick_samples(2, 0x1) == 1, "2x on 1x-only falls back to 1x");
    CHECK(vka_pick_samples(4, 0x1) == 1, "4x on 1x-only falls back to 1x");

    // Edge cases
    CHECK(vka_pick_samples(0, 0x5) == 1, "0 normalizes to 1");
    CHECK(vka_pick_samples(4, 0) == 4, "unknown supported mask keeps want");

    printf("t_android_msaa: %s\n", fails ? "FAILED" : "ok");
    return fails != 0;
}
