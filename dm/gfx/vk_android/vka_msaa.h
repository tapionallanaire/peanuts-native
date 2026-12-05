// Unsupported MSAA sample count fallback (vka_tex.c img_create_): Mali GPUs (Bifrost v6/v7 and Valhall v9, both Arm's driver and PanVK) have no 2x MSAA mode
// (sampleCounts 1|4, 1|4|8 or 1|4|8|16, without VK_SAMPLE_COUNT_2_BIT). Promoting an unsupported count to the smallest higher supported count (2 -> 4) keeps the image
// multisampled so MSAA shader views, render passes and resolves stay valid; when no higher count is supported, falls back to the largest lower supported count (down to 1).
// Header only, no Vulkan headers: dm/host/tests/t_android_msaa.c tests it.
#ifndef VKA_MSAA_H
#define VKA_MSAA_H
#include <stdint.h>

static inline uint32_t vka_pick_samples(uint32_t want, uint32_t supported) {
    if (want <= 1 || !supported || (supported & want)) return want ? want : 1;
    for (uint32_t s = want << 1; s && s <= 64; s <<= 1)
        if (supported & s) return s;
    for (uint32_t s = want >> 1; s >= 1; s >>= 1)
        if (supported & s) return s;
    return 1;
}
#endif
