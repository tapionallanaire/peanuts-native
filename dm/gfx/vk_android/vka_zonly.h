// PEANUTS: draws that write no colour on Qualcomm's own driver (docs/reference/rendering.md "Effects in 32x32 cells on Qualcomm's driver: a draw that
// writes no colour gets wrong pixel shader inputs"). The driver (512.676, Adreno 740) gives such a draw's pixel shader wrong inputs: every pixel of a 16x16
// block reads one stale value. With any colour channel written they are right. DM_VK_DEPTH_ONLY_BLEND (vka_pso.c pstate_fill) writes every channel of the
// targets chosen here through blend ZERO, ONE, which leaves them as they were.
// Header only, no Vulkan headers: dm/host/tests/t_android_zonly.c tests it.
#ifndef VKA_ZONLY_H
#define VKA_ZONLY_H
#include <stdint.h>
#include <stdlib.h>   // PEANUTS: vka_zonly_spv_out

// Unsigned normalized and sRGB colour formats (VkFormat numbers of the core 1.0 formats). Blending clamps their source to the format's range first,
// so ZERO times a NaN or infinite pixel shader output cannot reach the target; a float target would take the NaN. Not signed normalized: there blending
// ONE times the target turns -128 (-1.0) into -127, so a target meant to stay as it was could change by one code
static inline int vka_zonly_fixed(uint32_t f) {
    static const uint8_t fx[] = {1, 2, 3, 4, 5, 6, 7, 8, 9, 15, 16, 22, 23, 29, 30, 36, 37, 43, 44, 50, 51, 57, 58, 64, 70, 77, 84, 91};
    for (unsigned i = 0; i < sizeof fx; i++) if (f == fx[i]) return 1;
    return 0;
}

// The colour targets (bit per attachment) whose pixel shader output is of the float class (DMSH_VK_TYPE_FLOAT, 0, in fout_types' 2 bits per target), as the
// draw takes them (vka_draw.c out_cls): none with the DMSH_VK_MOD_UINT module (all_uint), not uint_mask's with DMSH_VK_MOD_UINT_MIXED. A target of another
// class has its mask set to 0 by the draw (Vulkan leaves the mismatch undefined), and blending it would be undefined too
static inline uint32_t vka_zonly_float_outs(uint32_t fout_types, uint32_t uint_mask, int all_uint) {
    uint32_t r = 0;
    if (all_uint) return 0;
    for (int i = 0; i < 8; i++) if (!(uint_mask >> i & 1) && (fout_types >> (2 * i) & 3) == 0) r |= 1u << i;
    return r;
}

// The colour targets (bit per attachment) to write through blend ZERO, ONE: none when any channel of any target is written; else each target with a format
// that is fixed point and blendable (blendable: bit per attachment, from the device) and that the pixel shader writes (fout_mask)
static inline uint32_t vka_zonly_targets(int ncolor, const uint32_t *fmt, const uint8_t *mask, uint32_t fout_mask, uint32_t blendable) {
    uint32_t r = 0;
    for (int i = 0; i < ncolor && i < 8; i++) {
        if (mask[i]) return 0;
        if (fmt[i] && (fout_mask >> i & 1) && (blendable >> i & 1) && vka_zonly_fixed(fmt[i])) r |= 1u << i;
    }
    return r;
}

// PEANUTS begin: DM_VK_DEPTH_ONLY_SCRATCH. A pass with no colour target at all is out of DM_VK_DEPTH_ONLY_BLEND's reach: an alpha-tested depth prepass (Skyrim's hair,
// thatch and planks) discards by stale inputs, a block at a time, and the colour pass that tests EQUAL against that depth
// draws the blocks. Such a pass gets a scratch colour target (vka_draw.c rp_begin), and its pipelines one too (vka_pso.c pstate_fill, the same test on the key): a pixel shader
// that discards or writes its depth writes it (mask 0xf), through an output at location 0 added when it has none (vka_zonly_spv_out). The scratch's content is never read.
// The pass and pipeline test: no colour format in any slot (unused slots are 0), and a depth or stencil target
static inline int vka_zonly_scratch(int ncolor, const uint32_t *fmt, uint32_t dfmt, uint32_t sfmt) {
    for (int i = 0; i < ncolor && i < 8; i++) if (fmt[i]) return 0;
    return dfmt || sfmt;
}
enum { VKZ_OpEntryPoint = 15, VKZ_OpTypeFloat = 22, VKZ_OpTypeVector = 23, VKZ_OpTypePointer = 32, VKZ_OpConstantNull = 46, VKZ_OpFunction = 54, VKZ_OpVariable = 59,
       VKZ_OpStore = 62, VKZ_OpDecorate = 71, VKZ_OpLabel = 248, VKZ_OpKill = 252, VKZ_OpLine = 8, VKZ_OpNoLine = 317, VKZ_OpTerminateInvocation = 4416,
       VKZ_OpDemoteToHelperInvocation = 5380, VKZ_DecBuiltIn = 11, VKZ_DecLocation = 30, VKZ_BIFragDepth = 22, VKZ_SCOutput = 3, VKZ_Fragment = 4 };
// 1 when a pixel module can discard (OpKill, OpTerminateInvocation, OpDemoteToHelperInvocation) or writes its depth (BuiltIn FragDepth): the draws whose depth depends on
// the pixel shader's inputs. Other pixel shaders in a depth-only pass write no depth of their own and keep the scratch target masked
static inline int vka_zonly_spv_kills(const uint32_t *w, size_t nw) {
    if (nw < 5 || w[0] != 0x07230203) return 0;
    for (size_t i = 5; i < nw;) {
        uint32_t op = w[i] & 0xffff, len = w[i] >> 16;
        if (!len || i + len > nw) return 0;
        if (op == VKZ_OpKill || op == VKZ_OpTerminateInvocation || op == VKZ_OpDemoteToHelperInvocation) return 1;
        if (op == VKZ_OpDecorate && len >= 4 && w[i + 2] == VKZ_DecBuiltIn && w[i + 3] == VKZ_BIFragDepth) return 1;
        i += len;
    }
    return 0;
}
// A pixel module with an output vec4 at location 0, written 0 at the start of its entry point. NULL (malloc'd words otherwise, *out_nw of them): not a pixel module, or
// it has an output at location 0 already (it writes the scratch target as it is), or it cannot be read
static inline uint32_t *vka_zonly_spv_out(const uint32_t *w, size_t nw, size_t *out_nw) {
    if (nw < 5 || w[0] != 0x07230203) return NULL;
    uint32_t bound = w[3], entry = 0, t_f = 0, t_v = 0, t_p = 0, loc0[16], nloc0 = 0; int model = -1;
    size_t first_dec = 0, first_fn = 0, at_store = 0; int in_entry = 0, labels = 0;
    for (size_t i = 5; i < nw;) {
        uint32_t op = w[i] & 0xffff, len = w[i] >> 16;
        if (!len || i + len > nw) return NULL;
        if (op == VKZ_OpEntryPoint && model < 0 && len >= 3) { model = (int)w[i + 1]; entry = w[i + 2]; }
        else if (op == VKZ_OpDecorate && !first_dec) first_dec = i;
        if (op == VKZ_OpDecorate && len >= 4 && w[i + 2] == VKZ_DecLocation && w[i + 3] == 0 && nloc0 < 16) loc0[nloc0++] = w[i + 1];
        if (!first_fn) {
            if (op == VKZ_OpTypeFloat && len >= 3 && w[i + 2] == 32 && !t_f) t_f = w[i + 1];
            else if (op == VKZ_OpTypeVector && len >= 4 && t_f && w[i + 2] == t_f && w[i + 3] == 4 && !t_v) t_v = w[i + 1];
            else if (op == VKZ_OpTypePointer && len >= 4 && t_v && w[i + 2] == VKZ_SCOutput && w[i + 3] == t_v && !t_p) t_p = w[i + 1];
            else if (op == VKZ_OpVariable && len >= 4 && w[i + 3] == VKZ_SCOutput) for (uint32_t k = 0; k < nloc0; k++) if (loc0[k] == w[i + 2]) return NULL;
        }
        if (op == VKZ_OpFunction) { if (!first_fn) first_fn = i; in_entry = len >= 3 && w[i + 2] == entry; labels = 0; }
        else if (in_entry && op == VKZ_OpLabel) labels++;
        else if (in_entry && labels == 1 && !at_store && op != VKZ_OpVariable && op != VKZ_OpLine && op != VKZ_OpNoLine) at_store = i;
        i += len;
    }
    if (model != VKZ_Fragment || !first_dec || !first_fn || !at_store) return NULL;
    uint32_t nid = bound, f = t_f ? t_f : nid++, v4 = t_v ? t_v : nid++, p = t_p ? t_p : nid++, c0 = nid++, var = nid++;
    uint32_t *o = (uint32_t *)malloc((nw + 32) * 4); size_t n = 0;
    if (!o) return NULL;
    for (size_t i = 0; i < 5; i++) o[n++] = w[i];
    o[3] = nid;
    for (size_t i = 5; i < nw;) {
        uint32_t op = w[i] & 0xffff, len = w[i] >> 16;
        if (i == first_dec) { o[n++] = 4u << 16 | VKZ_OpDecorate; o[n++] = var; o[n++] = VKZ_DecLocation; o[n++] = 0; }
        if (i == first_fn) {
            if (!t_f) { o[n++] = 3u << 16 | VKZ_OpTypeFloat; o[n++] = f; o[n++] = 32; }
            if (!t_v) { o[n++] = 4u << 16 | VKZ_OpTypeVector; o[n++] = v4; o[n++] = f; o[n++] = 4; }
            if (!t_p) { o[n++] = 4u << 16 | VKZ_OpTypePointer; o[n++] = p; o[n++] = VKZ_SCOutput; o[n++] = v4; }
            o[n++] = 3u << 16 | VKZ_OpConstantNull; o[n++] = v4; o[n++] = c0;
            o[n++] = 4u << 16 | VKZ_OpVariable; o[n++] = p; o[n++] = var; o[n++] = VKZ_SCOutput;
        }
        if (i == at_store) { o[n++] = 3u << 16 | VKZ_OpStore; o[n++] = var; o[n++] = c0; }
        for (uint32_t k = 0; k < len; k++) o[n++] = w[i + k];
        if (op == VKZ_OpEntryPoint && w[i + 2] == entry) { o[n++] = var; o[n - len - 1] = (len + 1) << 16 | VKZ_OpEntryPoint; }   // the interface takes it
        i += len;
    }
    *out_nw = n; return o;
}
// PEANUTS end
#endif
