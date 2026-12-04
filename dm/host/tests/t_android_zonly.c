// PEANUTS: draws that write no colour on Qualcomm's driver (dm/gfx/vk_android/vka_zonly.h): which colour targets DM_VK_DEPTH_ONLY_BLEND writes through blend ZERO, ONE
#include <stdio.h>
#include <stdlib.h>   // PEANUTS: free
#include "../../gfx/vk_android/vka_zonly.h"

static int fails;
#define CHECK(c, ...) do { if (!(c)) { fails++; printf("FAIL %s:%d: ", __FILE__, __LINE__); printf(__VA_ARGS__); printf("\n"); } } while (0)

enum { RGBA8_SNORM = 38, R16_SNORM = 71, RGBA8 = 37, SRGB8 = 43, BGRA8 = 44, A2B10G10R10 = 64, RGBA8UI = 41, RGBA16F = 97, R32F = 100, B10G11R11 = 122 };

int main(void) {
    uint32_t w;
    // Naruto x Boruto's reduction draw: two RGBA8 targets, masks 0, the pixel shader writes both
    w = vka_zonly_targets(2, (const uint32_t[]){RGBA8, RGBA8}, (const uint8_t[]){0, 0}, 3, 3);
    CHECK(w == 3, "both RGBA8 targets written through the blend (%#x)", w);
    // any channel written: the draw is drawn as asked
    w = vka_zonly_targets(2, (const uint32_t[]){RGBA8, RGBA8}, (const uint8_t[]){0, 8}, 3, 3);
    CHECK(w == 0, "a target with a channel written: none (%#x)", w);
    // float targets would take ZERO times a NaN output; integer targets cannot blend
    w = vka_zonly_targets(4, (const uint32_t[]){RGBA16F, R32F, B10G11R11, RGBA8UI}, (const uint8_t[]){0, 0, 0, 0}, 0xf, 0xf);
    CHECK(w == 0, "float and integer targets: none (%#x)", w);
    w = vka_zonly_targets(3, (const uint32_t[]){RGBA16F, SRGB8, A2B10G10R10}, (const uint8_t[]){0, 0, 0}, 7, 7);
    CHECK(w == 6, "only the fixed-point ones among float targets (%#x)", w);
    // a target the pixel shader does not write (its output undefined), one the device cannot blend, an unused slot
    w = vka_zonly_targets(3, (const uint32_t[]){RGBA8, BGRA8, RGBA8}, (const uint8_t[]){0, 0, 0}, 5, 3);
    CHECK(w == 1, "written by the shader and blendable only (%#x)", w);
    w = vka_zonly_targets(8, (const uint32_t[]){RGBA8, 0, 0, 0, 0, 0, 0, 0}, (const uint8_t[]){0, 0, 0, 0, 0, 0, 0, 0}, 0xff, 0xff);
    CHECK(w == 1, "undefined slots left out (%#x)", w);
    CHECK(vka_zonly_targets(0, NULL, NULL, 0xff, 0xff) == 0, "no colour target: none");
    // signed normalized targets: ONE times -128 gives -127, so they are left out
    w = vka_zonly_targets(3, (const uint32_t[]){RGBA8_SNORM, R16_SNORM, RGBA8}, (const uint8_t[]){0, 0, 0}, 7, 7);
    CHECK(w == 4, "signed normalized targets left out (%#x)", w);
    // the pixel shader's output classes (2 bits per target: 0 float, 1 sint, 2 uint)
    CHECK(vka_zonly_float_outs(0, 0, 0) == 0xff, "all float outputs (%#x)", vka_zonly_float_outs(0, 0, 0));
    CHECK(vka_zonly_float_outs(2u << 2 | 1u << 4, 0, 0) == 0xf9, "uint output 1 and sint output 2 left out (%#x)", vka_zonly_float_outs(2u << 2 | 1u << 4, 0, 0));
    CHECK(vka_zonly_float_outs(0, 0x5, 0) == 0xfa, "the mixed module's unsigned targets left out (%#x)", vka_zonly_float_outs(0, 0x5, 0));
    CHECK(vka_zonly_float_outs(0, 0, 1) == 0, "the unsigned module: none");
    // a uint output into an RGBA8 target (the draw masked it): not blended
    w = vka_zonly_targets(2, (const uint32_t[]){RGBA8, RGBA8}, (const uint8_t[]){0, 0}, 3 & vka_zonly_float_outs(2u, 0, 0), 3);
    CHECK(w == 2, "the uint output's target left out (%#x)", w);

    // PEANUTS begin: DM_VK_DEPTH_ONLY_SCRATCH. The pass and pipeline test: no colour format in any slot, a depth or stencil target
    CHECK(vka_zonly_scratch(0, NULL, 129, 0), "no colour target, D24S8: scratch");
    CHECK(vka_zonly_scratch(2, (const uint32_t[]){0, 0}, 0, 127), "two unused colour slots, stencil: scratch");
    CHECK(!vka_zonly_scratch(2, (const uint32_t[]){0, RGBA8}, 129, 0), "a colour target: none");
    CHECK(!vka_zonly_scratch(0, NULL, 0, 0), "no target at all: none");
    // A pixel shader that only discards (its input at location 0 is no output): OpCapability Shader, OpMemoryModel, OpEntryPoint Fragment %7 "main" %6,
    // OpExecutionMode OriginUpperLeft, OpDecorate %6 Location 0, void %1, fn %2, float %3, vec4 %4, Input pointer %5, %6 input, %7 main, %8 label, OpKill
    uint32_t m[] = {0x07230203, 0x00010000, 0, 9, 0, 2u << 16 | 17, 1, 3u << 16 | 14, 0, 1, 6u << 16 | 15, 4, 7, 0x6e69616d, 0, 6, 3u << 16 | 16, 7, 7,
                    4u << 16 | 71, 6, 30, 0, 2u << 16 | 19, 1, 3u << 16 | 33, 2, 1, 3u << 16 | 22, 3, 32, 4u << 16 | 23, 4, 3, 4, 4u << 16 | 32, 5, 1, 4,
                    4u << 16 | 59, 5, 6, 1, 5u << 16 | 54, 1, 7, 0, 2, 2u << 16 | 248, 8, 1u << 16 | 252, 1u << 16 | 56};
    size_t nm = sizeof m / 4, on = 0;
    CHECK(vka_zonly_spv_kills(m, nm), "it discards");
    uint32_t *o = vka_zonly_spv_out(m, nm, &on);
    CHECK(o && on == nm + 19 && o[3] == 12, "an output added: %zu words, bound %u", on, o ? o[3] : 0);
    if (o) {
        int dec = 0, var = 0, ptr = 0, store = 0, iface = 0, nul = 0;
        for (size_t i = 5; i < on;) { uint32_t op = o[i] & 0xffff, len = o[i] >> 16; if (!len) break;
            if (op == 71 && o[i + 1] == 11 && o[i + 2] == 30 && o[i + 3] == 0) dec = 1;
            if (op == 32 && o[i + 1] == 9 && o[i + 2] == 3 && o[i + 3] == 4) ptr = 1;
            if (op == 46 && o[i + 1] == 4 && o[i + 2] == 10) nul = 1;
            if (op == 59 && o[i + 1] == 9 && o[i + 2] == 11 && o[i + 3] == 3) var = 1;
            if (op == 15 && len == 7 && o[i + 6] == 11) iface = 1;
            if (op == 62 && o[i + 1] == 11 && o[i + 2] == 10 && (o[i - 2] >> 16) == 2 && (o[i - 2] & 0xffff) == 248) store = 1;   // right after the label
            i += len; }
        CHECK(dec && ptr && nul && var && iface && store, "location 0 output: decorated %d, pointer %d, null %d, variable %d, interface %d, stored %d", dec, ptr, nul, var, iface, store);
        free(o);
    }
    uint32_t q[sizeof m / 4]; for (size_t i = 0; i < nm; i++) q[i] = m[i];
    q[50] = 1u << 16 | 253;   // OpReturn in place of OpKill
    CHECK(!vka_zonly_spv_kills(q, nm), "no discard: not one of them (%d)", vka_zonly_spv_kills(q, nm));
    for (size_t i = 0; i < nm; i++) q[i] = m[i];
    q[37] = 3; q[42] = 3;   // the pointer and the variable at location 0 made Output
    CHECK(!vka_zonly_spv_out(q, nm, &on), "an output at location 0 already: none added");
    CHECK(!vka_zonly_spv_kills((const uint32_t[]){1, 2, 3, 4, 5}, 5) && !vka_zonly_spv_out((const uint32_t[]){1, 2, 3, 4, 5}, 5, &on), "not SPIR-V: none");
    // PEANUTS end

    printf("t_android_zonly: %s\n", fails ? "FAILED" : "ok");
    return fails != 0;
}
