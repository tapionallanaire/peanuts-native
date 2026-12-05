<!-- PEANUTS: Peanuts-only profile for Borderlands 3 Ultimate Edition (update 1.0.3 / v196608). -->
# Borderlands 3 Ultimate Edition (`01009970122E4000`)

Update 1.0.3 (`v196608`, Switch build `2023.11.10_1.8.3413400_Shipping`); Unreal Engine 4.20 (Gearbox Software / Saber / Fractured Byte), NVN, SDK 16.2.3, Havok, Wwise, Bink 2.

## Status

Plays on Android at locked **30.0 fps** on **Turnip 27.0.0-R2** (`Vulkan 1.4.367`) through Title Screen, Main Menu, Character Select (all four Vault Hunters), Marcus's bus interior, 3D ECHO menus, and Covenant Pass (day and dusk), with **0 failed pipelines**, **0 runtime `[RED]` lines** (beyond the standard `mtl_*` Android stubs), and sharp full-mip textures with `ue_texture_pool 1000` and `sparse_plain_all on`.

| Driver | Result | Frame rate / pacing | GPU busy p50 / p90 | Memory (RSS / peak `VmHWM`) |
|---|---|---|---|---|
| Turnip 27.0.0-R2 (post-split, `ue_texture_pool 1000`) | Plays cleanly (41,700 frames across 277 five-second windows) | 30.00 fps median (29.88 mean across loads), `interval 2 100%` (277/277), 41,587 / 41,643 on-screen frames (`99.87%`) at 2 refreshes, 0 discarded | 19.2 ms / 31.9 ms (median 600 draws/frame, peak 914) | 3,959 MiB steady / 4,209 MiB peak |
| Turnip 27.0.0-R2 (200 MB Switch pool, pre-split) | Plays cleanly (13.7 min, 24,709 paced frames; low-mip textures in Covenant Pass) | 30.00 fps locked (`interval 2 100%`, 0 dropped / 0 discarded, p99 33.33 ms) | 14.7 ms / 20.9 ms (median 415 draws/frame) | 3,497-3,585 MiB |
| Qualcomm system driver (`1a285a84ae`, Vulkan 1.3.128) | Fails in gameplay (see Open) | ~30 fps on title/menu | 18.8 ms p50 | - |

Uncapped (`60 fps` cap) on Turnip 27.0.0-R2 holds ~59.6 fps on title/menus (GPU busy p50 14.9 ms) and ~45.5 fps in heavy Covenant Pass vistas (GPU busy p50 21.2 ms, ~890 draws/frame), so `fps_target 30` is the clean locked default.

## Tested on

- **AYN Odin 2** (Snapdragon 8 Gen 2 / Adreno 740, 16 GB RAM, Android 13 / SDK 33, docked 1920x1080).
- **Turnip 27.0.0-R2** (`Vulkan 1.4.367`, recommended) and **Qualcomm system GPU driver** (`Adreno (TM) 740, Vulkan 1.3.128`, Driver Build `1a285a84ae`).
- **On-device player path Import + Prepare** from base (`v0`, 6.68 GiB) + update (`v196608` / 1.0.3, 6.25 GiB) NSPs (post-split build `peanuts-native-0.1.9-dev`, `dev` `516f25fcd` + `#1157` + `#1158` + `#1159` + `#1110`, 0 `[RED]` lines):
  - Total Import + Prepare time: 15 min 27 s.
  - Rewrite: 2 min 3 s (`main` 69.7 s + `sdk` 24.2 s, parallel with split/shaders).
  - Targeted split (`libunoodle.so` ooz worker): 1 min 38 s, 66,477 shaders, byte-for-byte match with profile.
  - Shader translation: 66,477 / 66,477 OK, 0 refused, 0 missing.
  - Cold-cache first run prepared 22,572 GPL shader parts in 141.4 s; warm cache prewarmed 731 pipeline keys in 0.1 s.
- Verified `ue_texture_pool 1000` activates straight from `01009970122E4000.profile.bin` with no manual `DM_UE_TEXTURE_POOL` override (`main: Unreal r.Streaming.PoolSize (game thread) 200 -> 1000 MB (game profile ue_texture_pool)`).
- Build log zip, cold/1000 MB/profile-default Turnip logs, zipped `vk_pipelines.keys`, and before/after screenshots attached to `#1110`.
- Not run on macOS or iOS.

## Builds

| Version | `main` | `sdk` |
|---|---|---|
| 1.0.3 (`v196608`) | `ae2768797e3337ee209d7eab9574d475` | `835c229763ce5c1816a70f875bd70ccd` |

Base `v0` alone is not listed: only update 1.0.3 (`v196608`) was surveyed and played.

## Open

- **Qualcomm system GPU driver (`Adreno (TM) 740, Vulkan 1.3.128`, Driver Build `1a285a84ae`)**: boots to the title screen at ~30 fps (0 failed pipelines, GPU busy p50 18.8 ms), but renders Amara's skin and clothing solid black on the main menu (leaving only her emissive Siren tattoos and sash) and hits a guest `Pure virtual function called!` abort (`main+0x4fa33bc`) while streaming into Covenant Pass. Use Turnip on Adreno 740.
- **First cold-cache Character Select with `DM_VK_PSO_ASYNC=2`**: on an empty pipeline cache, draws skipped while async pipelines compile (16,318 skipped draws) can temporarily leave Character Select Vault Hunter models dark/incomplete; once the cache warms up, all four Vault Hunters (Amara, FL4K, Zane, Moze) render cleanly in full color.
- **Scope not yet exercised**: DLC expansion NSPs, story chapters beyond Covenant Pass, and 8 GB RAM Android phones with `ue_texture_pool 1000` (peak `VmHWM` measured 4,209 MiB on 16 GB Odin 2).

## Memory and Allocator

`nninitStartup` reserves a 62 GB engine address region and creates `FMallocBinned3` (Unreal Engine 4.20, vtable `+0xc1af818`, `GetDescriptiveName` at slot 17, without `TryMalloc` / `TryRealloc`). The engine-wide rewriter hooks (`dm/tools/ue_region.py` and `dm/tools/ue_malloc.py` with `hle_uemalloc.c`'s `UE4_20` layout) scale the reservation to the alias region and back Unreal's heap with the host malloc zone.

Each frame allocates one empty-pool NVN command buffer; `dm/gfx/nvn/hle_nvn.c` (`hostseg_take`) reuses originless empty-pool command segments once they are 8 frames old while the host allocator uses the UE 4.20 layout (`dm_ue_malloc_ue4_20`), keeping the host well below the 1 GB segment cap.

## Shaders

Update 1.0.3 (`v196608`) ships 85 encrypted Unreal PAK version 6 archives (`uepak.py` `LEGACY = (4, 6, 7, 8, 9)` with compact 18-byte entry headers and 64 KiB Oodle compression blocks). Unlike base `v0` (which shipped `.ushaderbytecode` archives), update `v196608` stores global shaders in `Engine/GlobalShaderCache-GLSL_SWITCH.bin` and material shaders inline in cooked `.uexp` packages as `{u64 raw_size, u32 comp_size, Oodle stream}` records decompressing to `LSLG` binaries (`shader_split.py` `ue_inline_shaders`, v6 paks only).

A full split of update `v196608` extracts 66,477 shaders from 17 paks (8,032 pak members of 330,382): 531 compute, 3 geometry, 43,371 pixel, and 22,572 vertex shaders (22,572 pairs). All 531 compute shaders carry their control-section workgroup dimensions and shared-memory sizes in `shader_facts.tsv` (necessary for Unreal's SkyLight cubemap / diffuse irradiance compute passes; compiling them with default `LocalSize (1,1,1)` leaves 63/64ths of the irradiance buffer uninitialized and blows out 3D scene lighting). Targeted split (`DM_SPLIT_TARGETED=1`) reads only the mapped pak members and reproduces all four profile tables byte for byte.

## Streamed Landscape Textures (Android Vulkan)

Unreal Engine 4 streams landscape heightmaps (`BGRA8`, `0x9a`) and 2D-array material textures (`NVN_TEXTURE_TARGET_2D_ARRAY`, `BC5` / `ASTC`) into `NVN_TEXTURE_FLAGS_SPARSE` textures backed by CPU-accessible plain pools (`pf 0xa2`), reallocating them via `RHIAsyncReallocateTexture2D` (`CopyTextureToTexture` of resident tail mips followed by CPU mip-0 writes). With `sparse_plain_all on` in `game.tsv`, `dm/gfx/vk_android/vka_tex.c` tracks uncompressed `SPARSE` textures in plain pools (`storage_mode`) and mirrors both `2D` and `2D_ARRAY` mip copies (`mirror_mip_storage` / `vka_tex_mirror_mip`) without setting `gpu_owned`, keeping landscape geometry and materials intact.

## Texture Streaming Pool

`SwitchDeviceProfiles.ini` caps `r.Streaming.PoolSize` at `200 MB` (`main+0xdd848e8`, found by `dm/tools/ue_cvar.py`). At 200 MB Unreal drops top mips across Marcus's bus interior, Character Select, and Covenant Pass (leaving signs such as `WELCOME` / `Full Service`, license plates, props, and ground textures blurry). Setting `ue_texture_pool 1000` raises `r.Streaming.PoolSize` to `1000 MB` on both game and render threads (`hle_uecvar.c`), keeping full mip detail with steady ~3.9-4.1 GiB RSS on Android (tested on Odin 2).

## Frame Rate

`OakGame/Config/Switch/SwitchDeviceProfiles.ini` sets `rhi.SyncInterval=1` and `t.maxFPS=60` (`bUseFixedFrameRate=False`). The rewriter locates `t.MaxFPS` (`+0xdd857b0`) and `rhi.SyncInterval` (`+0xdc49da0`) via `dm/tools/ue_cvar.py`, so `hle_fpslock.c` controls the frame cap cleanly. The profile defaults to `fps_target 30` for locked 30 fps pacing on Android handhelds, while 60 fps remains selectable in Game settings.
