# The Elder Scrolls V: Skyrim (`01000A10041EA000`)

Update v393216 over the base game (base v0, SDK 3.4.0; the update replaces the whole RomFS, 195 files, 12.4 GB, and the code). SDK 14.3.0; its `sdk` module is the same build as Batman: Arkham Knight's (`2aef2cff…`). Bethesda's Creation Engine on NVN, Havok, Bink movies (`Data/Video`), Scaleform menus (`Data/Interface`). Modules `main sdk`.

## Status

Plays on Android with Turnip: New Game, the cart ride, character creation and Helgen's escape at a steady 30 fps, with sound. With the system driver (Qualcomm 512.676) it draws right only with two driver switches that are not in `dev` yet, #1794 and #1939 (see Open).

## Tested on

- AYN Odin 2 (Snapdragon 8 Gen 2, Adreno 740), Android build of this branch, base and v393216 dumps imported and prepared by the app. Version 1.1.404.0 (the System menu shows `1.1.404.0.8`).
  - Turnip 27.0.0-R2: New Game through the cart ride and character creation to player control, then 11.5 minutes in Helgen (to the keep, up the tower, down to the inn, the burning streets) and a quicksave. SurfaceFlinger over 843 s: 30.00 fps, every frame interval 33.3 ms at the median, p90 and p99, one of 66.7 ms. Game process 3.2 GB PSS (1.3 GB graphics). Sound: no underruns in play (4 at the first logo); the sound kept within 120 ms behind the frame timeline and never ahead (`peanuts: the sound follows the game's pace`), game pace 1.002 of real time.
  - System driver (Qualcomm 512.676.0): the quicksave loaded, then 10 minutes in Helgen's courtyard, the keep tower and the streets, at 30 fps: SurfaceFlinger over 783 s, 30.00 fps, every frame interval 33.3 ms. Game process 2.5 GB PSS. Sound: no underruns in play (4 at the first logo), within 35 ms of the frame timeline. Menus, HUD and smoke broken without #1794 / #1939 (Open).
- AYN Thor (Snapdragon 8 Gen 2, Adreno 740), system driver Qualcomm 512.676.53, builds with the two driver switches of Open (and the 60 fps rows of a later change), base and update imported and prepared by the app:
  - With `DM_VK_VIN_SCALED_CVT` (#1794): about 10 minutes of play in Helgen after the dragon (the keep tower, the inn, the courtyard, the alleys). Menus and HUD drawn; 53.4 fps median (the replay's fps line), no failed pipeline, no crash.
  - With it and `DM_VK_DEPTH_ONLY_SCRATCH` (#1939): about 11.5 minutes of play in Helgen (from a house by the keep tower, through the courtyard into the keep tower). Alpha-tested surfaces, bushes and smoke whole. 50.7 fps median (p10 41.9; the replay's fps line), no failed pipeline, no crash. Sound: tempo 0.99, about 200 ms ahead at the median, no underruns in play.

## Builds

| Version | main | sdk |
|---|---|---|
| v393216 | `0c0cac3fcf0f0beb9dcf79cb68e30739` | `2aef2cffb104ee7c9e212fd2f4c731e9` |

## Files and shaders

- RomFS: 195 files, 12.37 GB, nearly all in 89 Bethesda archives (`Data/*.bsa`, version 105, the Special Edition layout) beside the plugins (`.esm`, `.esl`).
- 23,132 shaders (3,468 vertex, 19,645 pixel, 19 compute). 23,080 come from one effect file, `shadersfx/shaders011.fxp` in `Data/Skyrim - Shaders.bsa`, stored uncompressed. It holds 23,082 records (two repeat a key) in groups `{u32 vertex count, u32 pixel count}` or `{u32 compute count}`. Each record is `{0x11223344, blob length, the stage's parameter block, {0x10, control length, code offset, code length, control section, code area}}`: `shader_split.py` `bsa_files` / `fxp_shaders`.
- 52 more (6 vertex, 46 pixel) are the movie player's programs in main, packed `{control section, code area}` back to back with the code area starting exactly at the control section's end: 3 records 0x9e1 apart at `main+0x20e0cf0` (two at unaligned offsets) and 48 at `main+0x21216c8` (`raw_shaders` with `flush_code`). The opening movie binds two of the vertex shaders (`c654c9273c80debb`, `8f865c34471ac9d7`, dumped with `DM_NVN_SHDUMP`). One compute control section, `main+0x20d0a60`, has three neighbours that all pass the checks and is left out.
- The technique tables that combine vertex and pixel shaders are not read. The shaders are single-stage programs (`#FXP@` in `SINGLE_STAGE`): every vertex shader is paired with a cover of one pixel shader.

## Memory

The NPDM declares 8 MB of system resource and main never sets a heap: the game reserves its own address regions before `nnMain` (`main+0xacf43c` in `nninitStartup`). With a 64 GB alias region (`DM_ALIAS_SIZE`) they were two of 2 GB, 600 MB, 1 GB and many of 64 MB, reaching +6.9 GB at the first screen. The provisional 4.375 GB alias region failed the third reservation, and the game called `exit` from `malloc`'s first use (`nn::diag` abort after `ExitProcess`, `sdk+0x8da18`). The profile has a 16 GB alias region (`mem_alias 0x400000000`, `mem_reserve 0x428000000`).

## Graphics

- The renderer ends each frame by yielding until the counter word of each of its timestamp reports reads 0 (`main+0xbffe2c`), as it does on the GPU. `render_cond` (on by default since #1933) writes 0 there, and the opening plays through to the title screen. With it off the host writes the time there: the movie player's frame end yielded for good and the opening movie stopped on its third frame (Bink, movie thread `main+0xc81db0`), with the main thread waiting on the job list and the job list on the movie thread.

## Open

- System driver (Qualcomm 512.676 on the Odin 2 and the Thor): the Scaleform menus and HUD draw their text but none of their shapes (frames, borders, button glyphs, the compass), alpha-tested surfaces (hair, thatch, planks) show a checkerboard of blocks that changes every frame, bushes draw as white shards and smoke as black blocks. Turnip draws all of it. No pipeline failed on either driver. Two driver switches, both on by `[auto]` for that driver, fix it: `DM_VK_VIN_SCALED_CVT` (#1794) the menu and HUD shapes, `DM_VK_DEPTH_ONLY_SCRATCH` (#1939) the checkerboard, bushes and smoke (Tested on). Until they are in `dev`, the system driver draws it as described here.
- One crash: a segmentation fault on the game's `LibAudioUpdate` thread at `main+0xabd5c8` (called from `main+0xac11bc`), reading through a garbage pointer, 6.5 minutes into a 30 fps run on the Odin 2 (a build with the 60 fps rows, set to Game owned) after two loads of the same quicksave in that session. On the Thor, one load of a save crashed once in a game job thread (a segmentation fault); the next loads of that save loaded. Not reproduced, not investigated.
- Not played past Helgen's keep.

