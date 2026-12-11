# Trails in the Sky 1st Chapter (`01002C9022770000`)

**Android: 1.0.4 player-tested through Elize Highway on Flip 2; 1.0.7 tested through Elize Highway with save and reload on Thor.** [game.tsv](game.tsv) registers Switch updates 1.0.4 (`v196608`, SDK 19.3.13), 1.0.7 (`v393216`, SDK 21.4.4) and 1.0.8 (`v458752`, SDK 21.4.4). The base game contains 16,268 loose `.nvn` files under `asset/nx/shader`; this is an input-file count, not a count of translated shaders or a rendering result.

1.0.8's tables come from a full split of its RomFS and main. Its NPDM, the allocator's `0x48200000` block size (at `main+0x56ced4`) and the shadow stitch key are unchanged from 1.0.7. 1.0.8 was played on an AYN Odin 2 (Adreno 740) with Turnip v27.0.0-R1. Prepare ran on the handheld: 6,602 shaders in 5 min 4 s. The title screen reads Ver.1.08, a save written by an earlier update loaded in the City of Rolent, and about five minutes of field play through the streets, Melders' Orbal Factory and Elger's weapon shop held 60 FPS. A save made in 1.0.8 loaded again from the title screen. No battle was reached. The other Android results below are 1.0.7's.

The merged 1.0.4 split yielded 6,600 distinct shader keys. All 6,600 translated and were read back from the Android Vulkan library (`f20f62a0ebfb`) with no missing or extra keys. The pair tables are static matches, not a record of draws made on a handheld.

The shader map contains the 6,611-key union, with 6,591 keys common to all three versions. The 1.0.7 and 1.0.8 splits each yielded 6,602 keys, but they are different sets: 1.0.7 shares three version-specific keys with 1.0.4 and eight with 1.0.8. The profile records these overlaps separately from the map's source locations, and Prepare still requires every key belonging to the selected version. These are lookup tables, not shader programs or a gameplay result for 1.0.8.

`nninitStartup` (1.0.4 `main+0x467710`) subtracts `0x48200000` from available memory rounded down to 2 MiB, then calls `SetMemoryHeapSize`. With a `0xCD500000` application pool the upper bound is `0x85200000`. Separately, the allocator requests ten times `0x48200000` bytes of virtual address space; the block size is set at `main+0x46a240` on 1.0.4 and `main+0x56c0d4` on 1.0.7. The profile leaves 2.25 GiB for the heap and 16 GiB for alias mappings. These are virtual reservations, not measured physical RAM usage.

On a Flip 2 (Adreno 650, Turnip v27.0.0-R1), a fresh save reached “Head to the City of Rolent”. The original build showed one-frame ground flicker. The first chapter’s `e356305a9fe7e4de` and the second chapter’s `eb824d256484ca7f` translate to the same 3,008-byte shadow-depth shader, so the Turnip D16 pass split recognizes both. The player reported clean graphics on the patched build. The recorded route did not reproduce the original camera view; this is not an all-scenes or all-devices claim.

For the opening route, launch with an empty isolated save and `DM_KEYS=@<path-to-new-game.keys>`. [new-game.keys](new-game.keys) contains 232 physical input changes plus the title-menu confirm at frame 3100 (observed window 3000–3194). All 233 steps loaded on the patched run, but the controller also supplied physical input, so it was not an unattended replay.

## Android on the AYN Thor

Tested with update 1.0.7 and its 29 add-ons on an AYN Thor (Adreno 740) with Turnip v26.2.0-R5. New Game on Normal reached player control in the Bright Family House, the move outdoors and Elize Highway; a manual save was written and loaded again after a restart. The game held 60 FPS in the field at 8 to 11 ms of GPU time. In 1,316 recorded frames on Elize Highway no single frame darkened the road.

Frame rate: the game steps by elapsed time. A two-second walk ends at the same place at the game's own 60 FPS and at a cap of 30 (held exactly; a cap of 20 also held exactly, its walk was not measured), so Game settings offers caps up to 60 as experimental display pacing. The game limits itself to 60; the FPSLocker Warehouse patch for this build (`8963A531FA7F27A5`) changes a minimum frame delta and a resolution scale that the host rows cannot yet write, so 90 and 120 are not offered.

First launch: `vk_prewarm.bin` holds pipeline keys from a 1.0.7 Turnip run. In that capture, a cold start prepared the shader parts of 1,271 programs in about 8 seconds, and the first scenes drew without pipelines made late; the next start took about 1 second. Coverage and timing for the other versions were not measured.

System driver: with 1.0.7 the stock Qualcomm driver starts the game and draws the title screen, menus and HUD, but the 3D field stays black, also on a second start. With 1.0.8 on an AYN Odin 2 (Qualcomm 512.676) the title screen and a save load, then the GPU hangs a few seconds into the field, in 2 of 2 runs (`vk: GPU hang: no progress; fence ... not reached in 6.1 s`). Use Turnip.
<!-- PEANUTS: #783 (update 1.0.8 next to 1.0.7) -->

## Found on this game

<!-- PEANUTS: #822 (segment GPU timestamps for the dynamic resolution) -->

- [GPU timestamps per submission segment](../../../peanuts-docs/reference/frame-rate.md#gpu-timestamps-per-submission-segment): the dynamic resolution reads the GPU time between the frame's timestamp reports, which span submissions; with one time per submission it held the scene at 800x450 of the 1600x900 targets, which the game upscaled into a blurred picture with dark smears around foliage and painted-looking rock faces (Eden on the same Thor drew them sharp). `gpu_timestamps segment` in the profile (the host's default for every game since 0.1.11; the row went then): 1600x900, GPU p50 8.3 ms / p95 17.9 ms, frame time p95 17.7 ms, 60 fps held in the field on the Thor with Turnip T30 (resolved, 2026-11-24). Found by dumping the scene's targets (the scene filled their top-left quarter), after the textures' mip levels and samplers were ruled out.
