# The Elder Scrolls V: Skyrim (`01000A10041EA000`)

Update v393216 over the base game (base v0, SDK 3.4.0; the update replaces the whole RomFS, 195 files, 12.4 GB, and the code). SDK 14.3.0; its `sdk` module is the same build as Batman: Arkham Knight's (`2aef2cff…`). Bethesda's Creation Engine on NVN, Havok, Bink movies (`Data/Video`), Scaleform menus (`Data/Interface`). Modules `main sdk`.

## Status

Plays on Android with Turnip at 60 fps by default (Frame rate): New Game, the cart ride, character creation and Helgen, with sound; Game owned keeps the Switch's 30. With the system driver the menus and HUD lose their shapes (see Open).

## Tested on

- AYN Odin 2 (Snapdragon 8 Gen 2, Adreno 740), Android build of this branch, base and v393216 dumps imported and prepared by the app. Version 1.1.404.0 (the System menu shows `1.1.404.0.8`).
  - Turnip 27.0.0-R2: New Game through the cart ride and character creation to player control, then 11.5 minutes in Helgen (to the keep, up the tower, down to the inn, the burning streets) and a quicksave. SurfaceFlinger over 843 s: 30.00 fps, every frame interval 33.3 ms at the median, p90 and p99, one of 66.7 ms. Game process 3.2 GB PSS (1.3 GB graphics). Sound: no underruns in play (4 at the first logo); the sound kept within 120 ms behind the frame timeline and never ahead (`peanuts: the sound follows the game's pace`), game pace 1.002 of real time.
  - System driver (Qualcomm 676.0): the quicksave loaded, then 10 minutes in Helgen's courtyard, the keep tower and the streets, at 30 fps: SurfaceFlinger over 783 s, 30.00 fps, every frame interval 33.3 ms. Game process 2.5 GB PSS. Sound: no underruns in play (4 at the first logo), within 35 ms of the frame timeline. The menus and HUD lose their shapes and smoke shows black blocks (Open).
  - <!-- PEANUTS --> 60 fps mode, Turnip 27.0.0-R2 (Docked, 1600x900): New Game, the cart ride (SurfaceFlinger over 300 s: 58.7 fps, median and p90 16.7 ms, p99 33.3 ms, 2 intervals over 50 ms, longest 150 ms), character creation, then about 14 minutes of play in Helgen (the keep's tower and its hole, the courtyard and burning streets, pushing a basket) with a quicksave. SurfaceFlinger over the 20 minutes from the end of the cart ride: 59.4 fps, median, p90 and p99 16.7 ms, 12 intervals over 50 ms, longest 150 ms. GPU 8 to 15 ms a frame. Game process 3.66 GB PSS (1.28 GB graphics), device RAM 7.0 of 14.9 GB. Sound: no underruns and no renderer catch-ups in play; game pace 0.993 of real time (median), the sound within 50 ms of the frame timeline except once, after a hitch (350 ms ahead, drawn back under 50 ms in a minute at tempo 0.990). Hottest zone 93 to 95 C, GPU clock 680 MHz and the big core at 3187 MHz throughout (no throttling seen); battery 37 to 21 % while charging.
  - Same spot, same quicksave, 60 against Game owned (30): SurfaceFlinger 58.1 fps over 46 s (p99 33.3 ms) against 30.0 fps over 48 s (every interval 33.3 ms). Game speed: the in-game clock (Journal, timescale 20) moved 90 game minutes in 271 real seconds at 60 (90.3 expected) and 15 in 42 s at 30 (14.0 expected, the clock reads whole minutes); a 2.5 s walk forward from the quicksave ends at the same place at 30 (Turnip) and with the 60 cap (system driver, 41 to 51 fps there). Havok: a pushed basket settles against the wall without jitter at 60.
- Sound was checked in the logs only, not listened to.

## Builds

| Version | main | sdk |
|---|---|---|
| v393216 | `0c0cac3fcf0f0beb9dcf79cb68e30739` | `2aef2cffb104ee7c9e212fd2f4c731e9` |

## Files and shaders

- RomFS: 195 files, 12.37 GB, nearly all in 89 Bethesda archives (`Data/*.bsa`, version 105, the Special Edition layout) beside the plugins (`.esm`, `.esl`).
- 23,132 shaders (3,468 vertex, 19,645 pixel, 19 compute). 23,080 come from one effect file, `shadersfx/shaders011.fxp` in `Data/Skyrim - Shaders.bsa`, stored uncompressed. It holds 23,082 records (two repeat a key) in groups `{u32 vertex count, u32 pixel count}` or `{u32 compute count}`. Each record is `{0x11223344, blob length, the stage's parameter block, {0x10, control length, code offset, code length, control section, code area}}`: `shader_split.py` `bsa_files` / `fxp_shaders`.
- 52 more (6 vertex, 46 pixel) are the movie player's programs in main, packed `{control section, code area}` back to back with the code area starting exactly at the control section's end: 3 records 0x9e1 apart at `main+0x20e0cf0` (two at unaligned offsets) and 48 at `main+0x21216c8` (`raw_shaders` with `flush_code`). The opening movie binds two of the vertex shaders (`c654c9273c80debb`, `8f865c34471ac9d7`, dumped with `DM_NVN_SHDUMP`). Before that reader, the Big Ant reader paired 48 of them with a neighbour's code area: 32 failed to translate on the phone and the opening stalled on a grey screen. One compute control section, `main+0x20d0a60`, has three neighbours that all pass the checks and is left out.
- The technique tables that combine vertex and pixel shaders are not read. The shaders are single-stage programs (`#FXP@` in `SINGLE_STAGE`): every vertex shader is paired with a cover of one pixel shader.

## Frame rate

- <!-- PEANUTS --> **Android: 60 fps** (30 on the Switch; `present_interval display`, `fps_limit 60`, caps 60, 45, 40, 30, 20 and Game owned). The 30 is only the present interval: `iVSyncPresentInterval:Display` defaults to 2 (`main+0xbe3de8`), which the renderer reads once (`main+0x5da8bc`) and gives to `nvnWindowBuilderSetPresentInterval` when it makes the window (`main+0xbf3d08`); the game never calls `nvnWindowSetPresentInterval` or `nvnWindowGetPresentInterval`, so no game code sees the interval after that. `Skyrim.ini` does not set it.
- The game steps by the time that really passed. The frame timer (`main+0xac8190`) takes the system tick's milliseconds since the last frame and clamps a frame at 1/6 s; `iFPSClamp:General`, which would make the step a fixed 1000 / n ms (`main+0x5de7d8`), is 0 and not in `Skyrim.ini`. Havok gets that time each frame and steps it in steps of `fMaxTime:HAVOK` 1/60 s, at most `uMaxNumPhysicsStepsPerUpdate` 3 a frame, carrying the rest to the next frame (`main+0xc16728`): two steps a frame at 30 fps, one at 60, the same step size. No step to change, so no code plan. Caps above 60 are not offered: a frame would be shorter than Havok's step.
- Two FPSLocker Warehouse v4 rows (`01000A10041EA000/0C0CAC3FCF0F0BEB.yaml`, which marks this build working at other rates with only its dynamic resolution to adjust) scale the dynamic resolution's budgets with the cap: `fDecreaseDRMilliseconds:Display` (`main+0x3357fb0`, 33.0 in `Skyrim.ini`) and `fIncreaseDRMilliseconds:Display` (`main+0x3357fc8`, 30.0) become 0.99 and 0.9 × 1000 / fps, the shipped values at 30.
- On the Odin 2 with Turnip it holds 60 in Helgen (Tested on). The game clock and a timed walk run at the same speed at 30 and 60.

## Memory

The NPDM declares 8 MB of system resource and main never sets a heap: the game reserves its own address regions before `nnMain` (`main+0xacf43c` in `nninitStartup`). With a 64 GB alias region (`DM_ALIAS_SIZE`) they were two of 2 GB, 600 MB, 1 GB and many of 64 MB, reaching +6.9 GB at the first screen. The provisional 4.375 GB alias region failed the third reservation, and the game called `exit` from `malloc`'s first use (`nn::diag` abort after `ExitProcess`, `sdk+0x8da18`). The profile has a 16 GB alias region (`mem_alias 0x400000000`, `mem_reserve 0x428000000`).

## Graphics

- The renderer ends each frame by yielding until the counter word of each of its timestamp reports reads 0 (`main+0xbffe2c`), as it does on the GPU. Without `render_cond` the host writes the time there: the movie player's frame end yielded for good and the opening movie stopped on its third frame (Bink, movie thread `main+0xc81db0`), with the main thread waiting on the job list and the job list on the movie thread. With `render_cond on` the counter word is 0 and the opening plays through to the title screen.

## Open

- System driver (Qualcomm 512.676 on the Odin 2 and the Thor): the Scaleform menus and HUD lost their shapes, alpha-tested surfaces (hair, thatch, planks) showed a blocky checkerboard, bushes drew as white shards and smoke as black blocks. `DM_VK_VIN_SCALED_CVT` brings the shapes back and `DM_VK_DEPTH_ONLY_SCRATCH` the alpha-tested surfaces, bushes and smoke; both are on by `[auto]` for that driver. With both, about 11.5 minutes of Helgen on the Thor at 50.7 fps median (p10 41.9), no pipeline failures; sound about 150 to 200 ms ahead at tempo 0.99, no underruns in play. Turnip draws all of it without either switch.
- <!-- PEANUTS --> One crash: a segmentation fault on the game's `LibAudioUpdate` thread at `main+0xabd5c8` (called from `main+0xac11bc`), reading through a garbage pointer, 6.5 minutes into a Game owned (30 fps) run after two loads of the same quicksave in that session. Not reproduced, not investigated.
- Not played past Helgen's keep; the open world was not reached at 60.

