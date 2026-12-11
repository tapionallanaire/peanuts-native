# Emulator frontends

Peanuts Native starts a game for an emulator frontend (ES-DE, Daijisho, Beacon, Pegasus, or anything that runs `am start`). The frontend lists your `.nup` files ([NUP.md](NUP.md)) and sends the one you pick to the app. The app's component for this is:

```
dev.nxnative.android.peanuts/dev.nxnative.android.peanuts.Launch
```

`Launch` is an alias of `FrontendLaunch`, and its name follows the application ID. The alias, and `Open` for file managers, are the only exported parts of the app that start games.

## What the app accepts

| Form | Example |
|---|---|
| `ACTION_VIEW` with a storage (SAF) URI of the file, from a folder picked in the frontend | `content://com.android.externalstorage.documents/tree/primary%3AROMs/document/primary%3AROMs%2Fgame.nup` |
| `ACTION_VIEW` with a provider URI whose path carries the file's path (a FileProvider "root" path) | `content://<frontend>.fileprovider/root/storage/emulated/0/ROMs/game.nup` |
| `ACTION_VIEW` with a `file://` URI | `file:///storage/emulated/0/ROMs/game.nup` |
| The extra `game`: the file's path | `-e game /storage/emulated/0/ROMs/game.nup` |
| The extra `title_id`: a game that is already on Home | `-e title_id 040074A01BF12000` |

The extra `game` with the file's path is the most reliable form. The app opens games by path, so a URI is only turned back into a path (`PathUtil.documentToPath`, `Frontend.embeddedPath`). A provider URI that carries no path (Recent, a MediaStore number, a cloud file) is refused and the app says why. The `/sdcard` and `/storage/self/primary` aliases are the same files as `/storage/emulated/0` (`Frontend.normal`). A game folder works too, given by its path, but frontends list files, so `.nup` is the format for them. A frontend cannot choose the pack folder or the save folder: those extras are only adb's ([TESTING.md](TESTING.md)).

## What happens

1. When the game's card is ready to play, the game starts at once and nothing of the launcher is shown. That means the game is on Home, or its pack is found beside it as Add game finds it, and the pack fits: this game build, finished code, this app's shader library, no save backup or restore running. A new file that is ready gets its card added first. When you stop the game (the in-game panel › Stop the game, or Back on a failed start), the frontend comes back.
2. Anything that needs you opens Home with the game, as if you had tapped Play or picked it with Add game: no pack, Prepare, shaders to make or update, a pack that does not fit, All files access. After that, start it again from the frontend.

All files access must be on (the app asks for it on Home).

### Embedded host admission

Embedded gameplay attaches the host's private save-session capability before loading the native library. The host validates the launch token, program and `content_key`; Intent extras never supply writable save paths. Account and device mounts use the explicitly declared canonical parts, with only the selected account UID admitted. Binding, journal or storage failures stop launch rather than creating an isolated empty save. Shader capture remains isolated and standalone launch behavior is unchanged.

`EmbeddedGame.recoverSharedSaves(accountPath, devicePath)` recovers only the supplied parts under their existing per-save locks; the host must also hold its stable session guard. Embedded sync remains disabled. Device round-trip acceptance requires the handheld and has not been exercised offline.

### Embedded compiled-data controls

Call these blocking facade methods off the UI thread:

- `EmbeddedGame.beginInputExport(Context, String originalPath, String inputPath, String titleId, long version, String contentKey)` returns `java.io.Closeable`. Call it after `selectStorage` and input-path selection, before the real input export, and keep it open through the export (including final NUP/sidecar publication). It durably registers the exact original/title/content/canonical generation identity before any producer bytes, then holds an OS lease until close. It never creates the removable-volume generation directory, which remains the producer's exclusive reservation.
- `EmbeddedGame.compiledData(Context, String originalPath, String titleId)` returns JSON `{present, bytes, input_bytes, busy}`. `bytes` is the sum of regular-file lengths in authenticated prepared packs and generation-local compiler work; `input_bytes` separately includes registered NUP snapshots, sidecars and their owned partial files, even before a compiler job exists. These are logical file sizes, not promised reclaimed disk space (an immutable input may share a hard link with its source). An unbound engine reports zero without creating a data root or lease.
- `EmbeddedGame.deleteCompiledData(Context, String originalPath, String titleId)` deletes only those owned artifacts. It rejects a live runtime, input exporter, worker or inherited compiler lease, and an unresolved pack publication. The host must also serialize deletion with its input-export admission lock. Only registered `game.nup`, `game.nup.json`, `game.nup.part` and `game.nup.json.part` files are input deletion candidates, never an entire input-generation tree or arbitrary neighboring entries. A stale owned partial is counted and deletable once its actual OS export lease is gone. Symlinks, adopted/foreign caches, other titles, original game sources, saves and installed GPU drivers are never deletion candidates.
- Set boolean `duet_force_recompile` on the Intent returned by `EmbeddedGame.compile(...)`. `openPreparation` consumes it when creating the job; restoring that activity reopens its already-created generation. A forced request never resumes remembered compiler steps or caches: it gets a fresh generation while the previous verified pack remains available until checked durable promotion.

Preparation observers report `promoted` only after the same strict admission as `prepare`: active private publication ownership, exact generation/content/input, current APK/profile, verified code and shader coverage. The validated launch Intent carries `duet_native_generation`; result delivery rechecks cancellation and worker liveness after validation. An invalid publication is reported as unpromoted with its validation error, not treated as ready merely because an index generation matches.

Cancellation is not deletion: after durable promotion, Cancel records revocation of that job's automatic result/launch consent while retaining its checked pack. The cancelled job cannot return gameplay later, but a new explicit native-game choice may reuse the kept artifact through full `prepare` validation. Retirement is separate and always rejects artifact admission, even if an interrupted deletion leaves valid-looking pack files behind; a new explicit launch never clears retirement.

Maintenance requires a private input-export or legacy compiler-job identity and the exact original-source identity, but not a currently installed game profile. A moved/different original path produces an explicit ownership error instead of deleting old data. A checked complete immutable legacy export can be enrolled by explicit `beginInputExport`, never by a state query. Unregistered exports without a private source association, inputs outside this engine's selected `inputs/<title>/` tree, and packs without an owned embedded index are not adopted. Private identity, cancellation, publication and lease files remain after deletion; a durable retirement marker prevents queued jobs/service writes from recreating deleted work. Only a fresh explicit Begin can reactivate retired input ownership. Successful historical publication markers alone do not make the title busy.

The filesystem/lease boundary regression is `python -m unittest discover -s dm/tools/tests -p test_android_packzip.py` (JDK plus a filesystem supporting directory fsync, atomic renames and symbolic links; run on Linux). It covers separate byte accounting, complete and cancelled-partial pre-job exports, scoped deletion, source/foreign/title preservation, symlink refusal, whole-file maintenance leases, durable retirement and queued-write refusal. An independent child JVM checks that same-process status probes retain the real export OS lock until the returned capability closes. Runtime/device and forced-compiler end-to-end acceptance still require the real embedded build; no device result is implied by the JVM check.


## Home screen shortcuts

Home's game menu (tap or long-press its tile) has **Add to home screen**: the launcher pins a shortcut with the game's name and tile. It sends `title_id` to `FrontendLaunch`, so it behaves like the `title_id` form above (a ready game starts at once; anything that needs you opens Home), and it follows the card if the game or pack is moved. The menu entry shows only when the launcher supports pinning.

## In the frontend's own Switch list

A frontend needs no change of its own: each one lets you add an emulator by its component. Until a frontend ships Peanuts Native in its bundled emulator list, you add it once, by hand:

- ES-DE: a system in `custom_systems/es_systems.xml` with the same `<name>` as a bundled one (`switch`) replaces that system. Copy the bundled `switch` entry from ES-DE's own `es_systems.xml`, add `.nup` to its `<extension>` and add the Peanuts Native `<command>` lines below. Then Peanuts Native is one of the alternative emulators of the Switch system.
- Daijisho and Beacon: add a player to the existing Switch platform with the `am start` arguments below, and add `nup` to its extensions.

## ES-DE

ES-DE reads custom emulators from `ES-DE/custom_systems/es_find_rules.xml` and custom systems from `ES-DE/custom_systems/es_systems.xml`, in its application data folder. Add the emulator:

```xml
<?xml version="1.0"?>
<ruleList>
    <emulator name="PEANUTS-NATIVE">
        <rule type="androidpackage">
            <entry>dev.nxnative.android.peanuts/dev.nxnative.android.peanuts.Launch</entry>
        </rule>
    </emulator>
</ruleList>
```

Then add a system that lists `.nup` files and uses it. Change `path` to your ROM folder:

```xml
<?xml version="1.0"?>
<systemList>
    <system>
        <name>peanuts</name>
        <fullname>Peanuts Native</fullname>
        <path>%ROMPATH%/peanuts</path>
        <extension>.nup .NUP</extension>
        <command label="Peanuts Native">%EMULATOR_PEANUTS-NATIVE% %ACTION%=android.intent.action.VIEW %DATA%=%ROMSAF%</command>
        <command label="Peanuts Native (path)">%EMULATOR_PEANUTS-NATIVE% %EXTRA_game%=%ROM%</command>
        <platform>switch</platform>
        <theme>switch</theme>
    </system>
</systemList>
```

`%ROMSAF%` needs ES-DE's ROM folder to be picked through its storage access. If it is not, pick the "(path)" command in the system's alternative emulators.

## Daijisho

Daijisho has no screen for adding a player by hand. Its platforms are JSON files: the bundled ones come from its repository (`TapiocaFox/Daijishou`, `platforms/NintendoSwitch.json`), and it imports a platform file you give it. A Switch platform with Peanuts Native in its player list is that file with these entries added at the top of `playerList` and `revisionNumber` raised by one:

```json
{
  "name": "switch - Peanuts Native",
  "uniqueId": "switch.dev.nxnative.android.peanuts",
  "description": "Supported extensions: nup.",
  "acceptedFilenameRegex": "^(.*)\\.(?:nup)$",
  "amStartArguments": "-n dev.nxnative.android.peanuts/dev.nxnative.android.peanuts.Launch\n -e game {file.path}",
  "killPackageProcesses": false,
  "killPackageProcessesWarning": false,
  "extra": ""
}
```

A second entry with `-a android.intent.action.VIEW\n -d {file.uri}` is the URI form, which is what Daijisho's other Switch players use. Import the file in Daijisho (Settings › Library › import a platform), then pick the player on the Switch platform. Once Daijisho's repository has the entry, every Daijisho user gets it with no import.

## Beacon, Pegasus and others

Any frontend that runs `am start` works with the same arguments. In Pegasus's `metadata.pegasus.txt`:

```
launch: am start -n dev.nxnative.android.peanuts/dev.nxnative.android.peanuts.Launch -e game "{file.path}"
```

From a computer, with the phone on adb:

```bash
adb shell am start -n dev.nxnative.android.peanuts/dev.nxnative.android.peanuts.Launch -e game /storage/emulated/0/ROMs/game.nup
```

## Opening a .nup from a file manager

A second alias, `<application ID>.Open`, shows the app in "Open with" for a file manager's `.nup`. That works when the file manager sends a path or a URI with one (see above).

## When the frontend says "Unable to find explicit activity class"

On Android 15, an explicit intent reaches an exported component that has intent filters only when the intent matches one of them, and an intent with no action matches none (adb's shell is exempt, so adb tests do not show it). Daijisho met both: its `-d {file.uri}` player sends `VIEW` with no MIME type, and its `-e game {file.path}` player sends no action. So the `Launch` alias has no intent filters at all, and takes every form. The "Open with" filter for file managers is on a second alias, `<application ID>.Open` (2026-11-04). If a frontend still gets this message, the log shows what it sent: `adb logcat | grep -E "AmStart args|START u0"`.

## Code

- `FrontendLaunch` (the alias's activity): reads the intent, checks the game as Play does (`ready`), then starts `GameActivity` with the extra `frontend`, or sends the game to Home (`MainActivity.fromFrontend`). It draws nothing (a translucent activity in a task of its own, not in Recents).
- `Frontend`: the plain-Java part (URIs, paths, cards, title IDs), checked on the JVM by `dm/tools/tests/test_android_frontend.py` (`FrontendJvmTest`).
- `GameActivity.backToFrontend`: when the game ends, the app's task goes behind the frontend instead of showing Home.

## Status

- 2026-11-04, Honor phone, test app: over adb, the extra `game` (with `/sdcard`), `ACTION_VIEW` of a `file://` URI and of a SAF document URI, and the extra `title_id` each start the game straight away; a missing file shows its dialog. From Daijisho, on its Switch platform imported with the Peanuts Native players, both players (`-e game {file.path}` and `-a VIEW -d {file.uri}`) start the game. ES-DE, Beacon and Pegasus are not tried.
