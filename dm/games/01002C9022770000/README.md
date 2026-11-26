# Trails in the Sky 1st Chapter (`01002C9022770000`)

**Android: 1.0.4 player-tested through Elize Highway on Flip 2; 1.0.7 tested through Elize Highway with save and reload on Thor.** [game.tsv](game.tsv) registers Switch updates 1.0.4 (`v196608`, SDK 19.3.13), 1.0.7 (`v393216`, SDK 21.4.4) and 1.0.8 (`v458752`, SDK 21.4.4). The base game contains 16,268 loose `.nvn` files under `asset/nx/shader`; this is an input-file count, not a count of translated shaders or a rendering result.

The merged 1.0.4 split yielded 6,600 distinct shader keys. All 6,600 translated and were read back from the Android Vulkan library (`f20f62a0ebfb`) with no missing or extra keys. The pair tables are static matches, not a record of draws made on a handheld.

The shader map contains the 6,611-key union, with 6,591 keys common to all three versions. The 1.0.7 and 1.0.8 splits each yielded 6,602 keys, but they are different sets: 1.0.7 shares three version-specific keys with 1.0.4 and eight with 1.0.8. The profile records these overlaps separately from the map's source locations, and Prepare still requires every key belonging to the selected version. These are lookup tables, not shader programs or a gameplay result for 1.0.8.

`nninitStartup` (1.0.4 `main+0x467710`) subtracts `0x48200000` from available memory rounded down to 2 MiB, then calls `SetMemoryHeapSize`. With a `0xCD500000` application pool the upper bound is `0x85200000`. Separately, the allocator requests ten times `0x48200000` bytes of virtual address space; the block size is set at `main+0x46a240` on 1.0.4 and `main+0x56c0d4` on 1.0.7. The profile leaves 2.25 GiB for the heap and 16 GiB for alias mappings. These are virtual reservations, not measured physical RAM usage.

On a Flip 2 (Adreno 650, Turnip v27.0.0-R1), a fresh save reached “Head to the City of Rolent”. The original build showed one-frame ground flicker. The first chapter’s `e356305a9fe7e4de` and the second chapter’s `eb824d256484ca7f` translate to the same 3,008-byte shadow-depth shader, so the Turnip D16 pass split recognizes both. The player reported clean graphics on the patched build. The recorded route did not reproduce the original camera view; this is not an all-scenes or all-devices claim.

For the opening route, launch with an empty isolated save and `DM_KEYS=@<path-to-new-game.keys>`. [new-game.keys](new-game.keys) contains 232 physical input changes plus the title-menu confirm at frame 3100 (observed window 3000–3194). All 233 steps loaded on the patched run, but the controller also supplied physical input, so it was not an unattended replay.

## Android on the AYN Thor

Tested with update 1.0.7 and its 29 add-ons on an AYN Thor (Adreno 740) with Turnip v26.2.0-R5. New Game on Normal reached player control in the Bright Family House, the move outdoors and Elize Highway; a manual save was written and loaded again after a restart. The game held 60 FPS in the field at 8 to 11 ms of GPU time. In 1,316 recorded frames on Elize Highway no single frame darkened the road.

Frame rate: the game steps by elapsed time. A two-second walk ends at the same place at the game's own 60 FPS and at a cap of 30 (held exactly; a cap of 20 also held exactly, its walk was not measured), so Game settings offers caps up to 60 as experimental display pacing. The game limits itself to 60; the FPSLocker Warehouse patch for this build (`8963A531FA7F27A5`) changes a minimum frame delta and a resolution scale that the host rows cannot yet write, so 90 and 120 are not offered.

First launch: `vk_prewarm.bin` holds pipeline keys from a 1.0.7 Turnip run. In that capture, a cold start prepared the shader parts of 1,271 programs in about 8 seconds, and the first scenes drew without pipelines made late; the next start took about 1 second. Coverage and timing for the other versions were not measured.

System driver: the stock Qualcomm driver starts the game and draws the title screen, menus and HUD, but the 3D field stays black, also on a second start. Use Turnip.

## Full resolution 3D (game option)

The game draws its 3D scene with a dynamic resolution: it moves between a floor and a 1600x900 maximum and scales the result to its 1920x1080 output. Under Peanuts Native it stays at the floor, 800x450 docked, even with GPU time to spare: on an AYN Odin 2 (Adreno 740, Turnip 27.0.0-R2) the field ran at 60 fps with the GPU busy 7.7 ms a frame while the scene pass drew an 800x450 viewport in its 1600x900 targets (`DM_VK_RT_LOG=1600x900`). Characters and ground look soft, and Resolution scale does not change it, since the game draws into a part of its targets.

The function at `main+0x8540` sets up the resolution and stores the floor from a table by console mode at `main+0x87a4` and `main+0x87a8`. The option **Full resolution 3D** (`DM_SKY1_FULL_RES`) replaces the two instructions that read that table (`main+0x8794`, `main+0x879c`) with loads of the maximum, so floor and maximum are both 1600x900 and the scene is always drawn at 1600x900. The code is the same in 1.0.7 and 1.0.8 apart from addresses outside these instructions; the rows are pinned to each update's main build ID.

Measured with Turnip 27.0.0-R2, docked, Resolution scale 1x. On an AYN Odin 2 (Adreno 740) with update 1.0.7, the option made the scene pass draw a 1600x900 viewport; the field held 60 fps (SurfaceFlinger, every frame 16.7 ms) with the GPU busy 13.4 ms, and in about 44 minutes of play through Rolent and the first dungeon 94 % of the 5 second pace windows were at 59.5 fps or more, while battles with large effects dropped a frame now and then (33 to 50 ms). On an AYN Thor (Adreno 740) with 1.0.7 and 1.0.8, the scene pass drew 800x450 without the option and 1600x900 with it, at the 60 fps pacing of its 117.9 Hz panel (58.9 fps), with the GPU busy 14.0 ms in Rolent (1.0.7) and 11.6 ms in the Rolent Sewers (1.0.8); about 7 minutes of 1.0.8 in the sewers (field, the treasure chest and its scene) stayed at 57.8 fps or more in every 5 second pace window. It is off by default because a slower GPU may not hold 60 at 1600x900.
