# DOOM Eternal (0100B1A00D8CE000)

id Tech 7, SDK 12.3.1, NVN, Havok, Wwise. Shaders are NVN GLSLC outputs stored in Oodle Kraken-compressed `renderProgResource` entries inside `IDCL` v12 `.resources` archives (`base/gameresources.resources`, `base/gameresources_patch1.resources`, `base/gameresources_patch2.resources`; read by `dm/gfx/tools/shader_split.py`).

## Status

Plays on Turnip 27.0.0-R2 only (Odin 2 and Thor, Level 1, 21 minutes each): 60 fps in corridors and menus, 11.5 to 28 fps at the heaviest cathedral angles. The Qualcomm system driver does not play, and a run on `dev` with only #1371 to #1373 showed blank UI text and a CPU stall in open areas (Open).

## Tested on

- **AYN Odin 2** (Snapdragon 8 Gen 2, Adreno 740, 14.9 GiB RAM, Android 13, Turnip 27.0.0-R2 / Vulkan 1.4.367):
  - 3D Main Menu and lighter corridors: 59.8-60.2 fps locked (16.7 ms, 0 dropped frames).
  - Level 1 ("Hell on Earth") active gameplay: p50 59.4 fps across 217 gameplay pace windows (11.5-27.5 fps in heavy 2,000-6,518-draw cathedral angles, up to 60.2 fps in corridors); 21.0 continuous minutes (66,104+ frames), no crash or deadlock; steady Vulkan memory p50 880 MiB (max 923 MiB), completely flat `VmHWM` (3,447,276 kB from minute 2.5 through minute 21.0).
  - All 5 DLCs (`0100B1A00D8CF001`..`005`) mounted and detected.
  - On `dev` `9b0dfea13` with this PR and #1371, #1372 only (2026-12-12): the smoke route (`smoke.tsv`) reaches the street at frame 6,010, 121 s after start; the street spawn view runs 7 to 9 fps (GPU 93 ms, 8,100 draws), interiors 28 to 60 fps; 10.5 minutes played (walking, two deaths and respawns), no crash, no `[RED]` kinds beyond the two the earlier builds print. Menu and HUD text draw blank (see Open). Under the default `audio_clock frames` the clock line reads fps / 60 in the heavy views and sound drifts up to about 370 ms ahead there.
- **AYN Thor** (Snapdragon 8 Gen 2, Adreno 740, 12 GiB RAM, Android 13, Turnip 27.0.0-R2 / Vulkan 1.4.367):
  - 3D Main Menu and lighter corridors: 58.9-59.0 fps locked (16.96 ms, 0 dropped frames).
  - Level 1 ("Hell on Earth") active gameplay (Normal performance mode, `performance_mode=1`, default recommended profile with `DM_DOOM_HANDHELD_30=1`, zero manual env overrides):
    - Heavy opening spawn ledge (before: 19.9 fps, GPU busy p50/p90 44.5/65.3 ms, replay 45.7 ms / 32.1 ms CPU, 7,241 draws): **29.7-29.8 fps** locked at half-refresh on the 59.50 Hz panel (900/900 consecutive frames on 2 refreshes, 0 dropped frames, p99 33.62 ms), GPU busy p50 29.2 ms, recording start to GPU end p50/p90 32.3/32.8 ms, replay 19.0 ms (18.8 ms CPU), 4,204 draws.
    - Aggressive right-stick pans and open street combat below the ledge: **28.9-29.7 fps** (GPU busy p50 22.3-31.1 ms, 0 dropped frames in the 300-frame street steady window), 0 texture blinks across 400+ pan frames, and bounded image memory (510-870 MiB images with the 128 MiB cap on kept bindless-registered superseded targets, 1,099-1,319 MiB total Vulkan).
  - All 5 DLCs (`0100B1A00D8CF001`..`005`) mounted and detected.


## Dynamic resolution and game clock <!-- PEANUTS -->

- **Dynamic resolution (`DM_NVN_REPORT_VALUE_TS`, recommended on every phone).** The renderer times its GPU work with two `nvnCommandBufferReportValue` reports 16 bytes apart, at the start and end of a command list (main 1.15: issued at `0x3289658` and `0x328cd04`, summed at `0x3288c4c`), and subtracts the 64-bit words at +8. A value report wrote only its 32-bit value, so the scaler (`0x3274308`; `+set rs_showResolutionChanges 2` prints `GPU msec` and `resolutionScale`) read `GPU msec: 0.0` and kept the full 1280x720. With the option the value report also records the GPU time at +8: the game reads 12.8 ms on the title screen and 31 to 33 ms in heavy gameplay, and lowers the resolution to its floor (0.49, 896x504) when the GPU falls behind. AYN Odin 2, Turnip 27.0.0-R2, the same Level 1 combat area: about 22 fps without, 26 to 33 fps with.
- **Game clock (`audio_clock own`).** The game steps by measured time: its adaptive tick (`com_adaptiveTick`, immediate mode, `0xd3a4a4`) sets the game rate from the last frame's duration read with `nn::os::GetSystemTickOrdered`, clamped between the frame cap (`com_adaptiveTickMaxHz`, written by the `target_i32` row) and 15 Hz. Counted by frames, the audio follower took the game for slowed below the cap (16 fps at a 30 cap read as half speed) and the sound ran up to 382 ms ahead. With `audio_clock own` it reads 0.98 to 1.01 of real time and the sound stays within 37 ms (10.5 minutes, Odin 2).

## Adreno 740 (Snapdragon 8 Gen 2): 30 fps by default <!-- PEANUTS -->

On the Snapdragon 8 Gen 2 the frame rate cap defaults to 30 (`recommend ... fps_cap=30`); 60 stays selectable. Occlusion queries are off, shader preambles are off, and the handheld 30 fps detail profile (`DM_DOOM_HANDHELD_30`) is on by default on Turnip there. AYN Odin 2, Turnip 27.0.0-R2, GPU at 680 MHz, each pair at the same spot:

| Change | Off | On |
|---|---|---|
| `DM_VK_NO_OCCLUSION` (spawn hall, Level 1; "off" here had `DM_VK_OQ_SYSMEM=1`, not the default) | 16.0 fps, GPU 60.4 ms | 17.7 fps |
| `DM_VK_IR3_NOPREAMBLE` (same spot, occlusion off) | 17.7 fps | 21.8 fps, GPU 44.3 ms |
| `DM_NVN_REPORT_VALUE_TS` (off: a view past the 171 m marker; on: combat views, not the same spot) | 22.1 fps, scale 1.0 | 26 to 33 fps, scale 0.49 |

AYN Thor, Normal performance mode (`performance_mode=1`), Turnip 27.0.0-R2, GPU at 680 MHz, Level 1 spawn ledge (7,241 baseline draws):

| Change | Off | On |
|---|---|---|
| `DM_VK_NO_OCCLUSION` (with default `DM_VK_OQ_SYSMEM=0`) | 15.7 fps, GPU 57.2/90.6 ms | 19.9 fps, GPU 44.5/65.3 ms |
| `DM_DOOM_HANDHELD_30` (on top of the replay CPU fixes and the two options above) | 19.9 fps, GPU 44.5/65.3 ms, 7,241 draws | 29.7-29.8 fps (locked half-refresh on 59.50 Hz panel), GPU 29.2 ms, 4,204 draws |

`DM_DOOM_HANDHELD_30` attaches 10 reviewed `option_fpslocker` memory rows for `main` 1.15 (`3aaa4d3e5a1a0f88aebdb473568ed36d`): `r_umbraMinContributionSize` (`0x7659f98/0xc`, 56.0), `r_lodScale` (`0x76a7f40/0xc`, 0.18), `r_skipShadows` (`0x7699cb8/0x8`, 1), `r_skipGeoDecals` (`0x769a348/0x8`, 1), `r_lightDistanceFadeMultiplier` (`0x78dd008/0xc`, 0.25), `r_lightScattering` (`0x788c200/0x8`, 0), `r_skipGPUParticles` (`0x7882a88/0x8`, 1), `r_dof` (`0x78d11b0/0x8`, 0), `rs_minimumResolutionScale_Docked` (`0x78da440/0xc`, 0.36), and `rs_maximumResolutionScale_Docked` (`0x78da530/0xc`, 0.56). Players who prefer stock detail can turn **Handheld 30 fps profile** off in Game settings. The system driver is not covered (Open).

## Builds

- `v983040` (1.15): `main=3aaa4d3e5a1a0f88aebdb473568ed36d`, `sdk=2217a4a3c1f3c883278de72f8b008224`.

## Open

- **Qualcomm system driver (`driverID 8`, Thor): not playable.** It boots to the 3D main menu (~47.5 fps) and enters Level 1 at ~9.5 fps. 5 `GMEM_MAP` compute pipelines fail to compile (`VkResult -13`), and volumetric fog shader `8feae373769d84fc` bindings 7/8 log `no view of shape 0x82 (storage)` on `80x45x48` `format 0x3f` (`B10G11R11`) 3D textures.
- **Heavy depth-prepass draw count on Turnip:** opening Level 1 angles submit ~3,000 depth-prepass draws (`507d6f7ae05c20f2`) with ~2,400 occlusion queries per frame (~29 ms GPU in sysmem mode), limiting those heavy angles to ~19-28 fps while lighter corridors and menus lock at 59-60 fps.
- **UI text and an open-area CPU stall:** on `dev` `95eabf40` with only #1371 to #1373, menu and HUD text drew blank and an open area ran at 4.3 fps, CPU-bound (reported on this PR, 2026-12-02). The runs above were made on a local build with changes that are not in this PR, on an older runtime.
