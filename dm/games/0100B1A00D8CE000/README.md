# DOOM Eternal (0100B1A00D8CE000)

id Tech 7, SDK 12.3.1, NVN, Havok, Wwise. Shaders are NVN GLSLC outputs stored in Oodle Kraken-compressed `renderProgResource` entries inside `IDCL` v12 `.resources` archives (`base/gameresources.resources`, `base/gameresources_patch1.resources`, `base/gameresources_patch2.resources`; read by `dm/gfx/tools/shader_split.py`).

## Status

Plays on Turnip 27.0.0-R2 only (Odin 2 and Thor, Level 1, 21 minutes each): 60 fps in corridors and menus, 11.5 to 28 fps at the heaviest cathedral angles. The Qualcomm system driver does not play, and a run on `dev` with only #1371 to #1373 showed blank UI text and a CPU stall in open areas (Open).

## Tested on

- **AYN Odin 2** (Snapdragon 8 Gen 2, Adreno 740, 14.9 GiB RAM, Android 13, Turnip 27.0.0-R2 / Vulkan 1.4.367):
  - 3D Main Menu and lighter corridors: 59.8-60.2 fps locked (16.7 ms, 0 dropped frames).
  - Level 1 ("Hell on Earth") active gameplay: p50 59.4 fps across 217 gameplay pace windows (11.5-27.5 fps in heavy 2,000-6,518-draw cathedral angles, up to 60.2 fps in corridors); 21.0 continuous minutes (66,104+ frames), no crash or deadlock; steady Vulkan memory p50 880 MiB (max 923 MiB), completely flat `VmHWM` (3,447,276 kB from minute 2.5 through minute 21.0).
  - All 5 DLCs (`0100B1A00D8CF001`..`005`) mounted and detected.
- **AYN Thor** (Snapdragon 8 Gen 2, Adreno 740, 12 GiB RAM, Android 13, Turnip 27.0.0-R2 / Vulkan 1.4.367):
  - 3D Main Menu and lighter corridors: 58.9-59.0 fps locked (16.96 ms, 0 dropped frames).
  - Level 1 ("Hell on Earth") active gameplay: 18.5-28.0 fps in heavy 4,500-draw cathedral angles (GPU busy 34.7-51.6 ms, replay CPU 21.5-40.2 ms), up to 59.0 fps in corridors; 21.0 continuous minutes (70,400+ frames), zero crashes, zero graphical glitches, steady Vulkan memory 877-908 MiB (placed pools 430 MiB, images 352 MiB, scratch 96-112 MiB), process footprint ~2,485 MiB.
  - All 5 DLCs (`0100B1A00D8CF001`..`005`) mounted and detected.

## Builds

- `v983040` (1.15): `main=3aaa4d3e5a1a0f88aebdb473568ed36d`, `sdk=2217a4a3c1f3c883278de72f8b008224`.

## Open

- **Qualcomm system driver (`driverID 8`, Thor): not playable.** It boots to the 3D main menu (~47.5 fps) and enters Level 1 at ~9.5 fps. 5 `GMEM_MAP` compute pipelines fail to compile (`VkResult -13`), and volumetric fog shader `8feae373769d84fc` bindings 7/8 log `no view of shape 0x82 (storage)` on `80x45x48` `format 0x3f` (`B10G11R11`) 3D textures.
- **Heavy depth-prepass draw count on Turnip:** opening Level 1 angles submit ~3,000 depth-prepass draws (`507d6f7ae05c20f2`) with ~2,400 occlusion queries per frame (~29 ms GPU in sysmem mode), limiting those heavy angles to ~19-28 fps while lighter corridors and menus lock at 59-60 fps.
- **UI text and an open-area CPU stall:** on `dev` `95eabf40` with only #1371 to #1373, menu and HUD text drew blank and an open area ran at 4.3 fps, CPU-bound (reported on this PR, 2026-12-02). The runs above were made on a local build with changes that are not in this PR, on an older runtime.
