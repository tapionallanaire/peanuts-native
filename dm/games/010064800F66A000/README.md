# Borderlands: Game of the Year Edition (`010064800F66A000`)

Base game 1.0.0 (`v0`, `main=10419d31af5cee2a7d2e47c2ba0667c6`, `sdk=230994acc1eb0f13878dd155361beff3`, SDK 9.3.0). Gearbox / Blind Squirrel Unreal Engine 3 (package version 595, licensee 58) on NVN. Modules `main` and `sdk`. Boots into gameplay at **60 fps** on Android (`POCO F7`, Snapdragon 8s Gen 4 / Adreno 825, Turnip `27.0.0-devel` `Turnip_Gen8_V39-patched`).

## What it needs

| Setting | Where | Why |
|---|---|---|
| `sys_resource 0x0`, `mem_used 0x6000000`, `mem_reserve 0x100000000`, `mem_alias 0x10000000`, `mem_stack 0x10000000`, `app_pool 0xCD500000` | [`game.tsv`](game.tsv) | `nninitStartup` (`main+0x1454180`) queries free memory (`total - used`), sets a 2 MiB-aligned heap (`0xC7400000`, 3.11 GiB) and passes it to `nn::mem::StandardAllocator::Initialize`; the two rewritten modules take 94 MiB (`0x5e00000`), above the 64 MiB default |
| `shader_key_skip 0x770+0x78` | [`game.tsv`](game.tsv) | deduplicates control sections that differ only in GLSLC compile info (`19,482` → `17,423` unique shaders) |
| `present_interval display` | [`game.tsv`](game.tsv) | the Switch build asks for present interval 2; display pacing runs gameplay at **60 fps** |
| Trailing zero-padding handling in `ue3_body` (`dm/gfx/tools/shader_split.py`) | `shader_split.py` | Gearbox `.xxx` packages are zero-padded to alignment boundaries after the final compressed chunk |
| `c1` gap allowed between VertexA and VertexB (`dm/gfx/tools/dmsh_build.py`) | `dmsh_build.py` | VertexA/VertexB programs (`006add9baa3e688a`) place `0x170` bytes of `c1` between part A (`0x30+0x890`) and part B (`0xa30+0xfd0`) |

## Files and shaders

- RomFS: 629 files, 6.02 GiB: `WillowGame/CookedSwitch/GlobalShaderCache-PC-NVN-SM5.bin` (215 global shaders) and 529 cooked `.xxx` packages (`17,423` unique shaders total: `16,313` pixel, `1,110` vertex; 8 `.xxx` archives had single Oodle blocks rejected by `unoodle` and are listed in `shader_files.tsv`).

## Not checked

- Extended gameplay across later areas, DLC / updates beyond `v0` (`1.0.0`), the Qualcomm system driver, Turnip `27.0.0-R2`, iOS, and macOS.
