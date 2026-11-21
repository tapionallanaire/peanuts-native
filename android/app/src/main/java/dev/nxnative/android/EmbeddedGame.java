package dev.nxnative.android;

import android.app.Activity;
import android.content.Context;
import android.content.Intent;
import android.os.Environment;

import org.json.JSONException;
import org.json.JSONObject;

import java.io.File;
import java.io.IOException;
import java.io.InputStream;
import java.nio.channels.FileChannel;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.Callable;
import java.util.function.BiConsumer;

/** Strict, app-owned preparation and launch boundary for the embedding app. */
public final class EmbeddedGame {
    private static final String INDEX = "duet-prepared.json";
    private static long unpackedToolBytes = -1;
    private static final long TOOL_HEADROOM = 64L << 20;
    private static final String GENERATION = "[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}";

    private EmbeddedGame() {}
    public static void recoverSharedSaves(String accountPath, String devicePath) throws IOException {
        SaveStore.recoverShared(accountPath, devicePath);
    }

    public static String openPreparation(Context c, Intent request, String existingJobPath) throws IOException {
        Job j = existingJobPath != null ? controlJob(c, new File(existingJobPath))
                : newJob(c, request.getStringExtra("original_path"), request.getStringExtra("input_path"),
                        request.getStringExtra("title_id"), request.getLongExtra("version", -1), request.getStringExtra("content_key"),
                        request.getBooleanExtra("duet_force_recompile", false));
        request.removeExtra("duet_force_recompile"); // a restored activity reopens this generation, not another forced one
        return j.file.getPath();
    }

    public static String preparationStatus(Context c, String path) throws IOException {
        Job j = controlJob(c, new File(path));
        boolean cancelled = cancelled(j), live = alive(j), published = false;
        String validationError = "";
        try {
            if (!(cancelled && !live)) j = openJob(c, j.file);
            if (!cancelled) published = preparedResult(c, j) != null;
        } catch (IOException e) { validationError = e.getMessage() == null ? e.toString() : e.getMessage(); }
        try {
            return new JSONObject().put("state", cancelled ? "cancelled" : j.state()).put("updated", j.updated())
                    .put("alive", live).put("cancelled", cancelled).put("promoted", published)
                    .put("capture_pending", live && !cancelled && EmbeddedShaderCapture.pending(j))
                    .put("publication_started", j.control().publicationStarted())
                    .put("progress", Math.max(0, Math.min(1000, Math.round(j.overall() * 1000))))
                    .put("status", cancelled ? (live ? "Stopping preparation" : "Preparation cancelled") : j.statusText(live))
                    .put("detail", j.detailText()).put("error", validationError.isEmpty() ? j.error() : validationError)
                    .put("error_detail", validationError.isEmpty() ? j.errorDetail() : validationError)
                    .put("title_id", j.titleId()).put("version", j.version()).toString();
        } catch (JSONException e) { throw new IOException("Cannot read preparation status.", e); }
    }

    /** Called only by the resumed compilation screen, with the same explicit driver selection as Play. */
    public static boolean launchPendingCapture(Activity activity, String path, String driver) throws IOException {
        return EmbeddedShaderCapture.launchPending(activity, path, driver);
    }

    public static void startPreparation(Context c, String path) throws IOException {
        Job j = openJob(c, new File(path));
        checkJob(c, j);
        c.startForegroundService(new Intent(c, PackService.class).setAction(PackService.ACTION_START)
                .putExtra(PackService.EXTRA_JOB, j.file.getPath()).putExtra(PackService.EXTRA_FROM, "launcher"));
    }

    public static void cancelPreparation(Context c, String path) throws IOException {
        IOException failure = null;
        try { cancel(c, controlJob(c, new File(path))); } catch (IOException e) { failure = e; }
        try { c.startService(new Intent(c, PackService.class).setAction(PackService.ACTION_CANCEL)
                .putExtra(PackService.EXTRA_JOB, path).putExtra(PackService.EXTRA_FROM, "launcher")); }
        catch (RuntimeException e) { if (failure == null) failure = new IOException("Cannot notify the preparation worker.", e); else failure.addSuppressed(e); }
        if (failure != null) throw failure;
    }

    public static Intent preparationResult(Context c, String path) throws IOException {
        Job j = controlJob(c, new File(path));
        if (cancelled(j) || alive(j)) return null;
        Intent result = preparedResult(c, j);
        return cancelled(j) || alive(j) ? null : result;
    }

    /** Watch while the embedding activity is resumed; failures arrive once, after the game process ends. */
    public static void watchExits(Activity activity, BiConsumer<String, String> onFailure) {
        java.util.Objects.requireNonNull(onFailure);
        if (BuildConfig.NX_EMBEDDED) ExitWatch.resume(activity, onFailure);
    }

    public static void stopWatchingExits() {
        if (BuildConfig.NX_EMBEDDED) ExitWatch.pause();
    }
    /** State for this host launch only; an older run must not satisfy a new result callback. */
    public static String launchState(Context context, String launchToken) {
        if (launchToken == null || launchToken.isEmpty()) return "";
        Map<String, String> record = ExitWatch.read(context);
        return launchToken.equals(record.get("launch_token")) ? record.getOrDefault("state", "") : "";
    }

    public static boolean running(Context context) {
        return ExitWatch.alive(context, 0);
    }

    /** Install a user-selected driver without changing standalone/global driver preferences. */
    public static String prepareDriver(Context context, InputStream archive, String fallbackName) throws IOException {
        if (!BuildConfig.NX_EMBEDDED) throw new IOException("This driver bridge requires an embedded runtime.");
        return GpuDriver.installEmbedded(context, archive, fallbackName);
    }

    /** Register source ownership before the producer writes bytes; keep this lease open through real export. */
    public static java.io.Closeable beginInputExport(Context c, String original, String inputPath, String title, long version, String key)
            throws IOException {
        maintenanceTitle(original, title);
        supported(title, version, key);
        if (inputPath == null || inputPath.isEmpty()) throw new IOException("The native input export path is required.");
        return locked(c, () -> {
            File root = boundRoot(c), supplied = new File(inputPath);
            storage(c); // require the explicitly bound volume to be mounted; Begin must not create an unbound owner
            File input = CompiledFiles.plain(supplied).toFile();
            if (!supplied.isAbsolute() || !supplied.equals(input))
                throw new IOException("The native input export path must be canonical.");
            File[] known = new CompiledFiles(root, original).inputFiles(input, title, key);
            PrepareControl owner = inputControl(c, input);
            JSONObject identity = new JSONObject().put("format", 1).put("original_path", original).put("title_id", title)
                    .put("version", version).put("content_key", key).put("input_path", input.getPath());
            String serialized = identity.toString();
            if (owner.remembered()) {
                serialized = owner.identity();
                requireInputIdentity(new JSONObject(serialized), original, input, title, version, key);
            } else if (known[0].exists() || known[1].exists() || known[2].exists() || known[3].exists()) {
                if (!known[0].isFile() || !known[1].isFile() || known[2].exists() || known[3].exists())
                    throw new IOException("An unregistered partial or foreign input already occupies this generation.");
                input(c, input, title, version, key); // explicit Begin may enroll a checked immutable legacy export
            }
            return owner.beginInput(serialized);
        });
    }

    /** Actual retained file sizes; call off the UI thread. No data root or worker lease is created by a query. */
    public static String compiledData(Context c, String originalPath, String titleId) throws IOException {
        maintenanceTitle(originalPath, titleId);
        if (Prefs.open(c, "embedded_prepare").getString("storage", null) == null)
            return compiledState(null, running(c));
        return locked(c, () -> {
            CompiledInventory data = compiledInventory(c, originalPath, titleId);
            return compiledState(data.files, data.busy);
        });
    }

    /** Delete only authenticated title-owned compiler artifacts; cancellation/control history stays private and durable. */
    public static void deleteCompiledData(Context c, String originalPath, String titleId) throws IOException {
        maintenanceTitle(originalPath, titleId);
        if (Prefs.open(c, "embedded_prepare").getString("storage", null) == null) {
            if (running(c)) throw new IOException("Stop native gameplay before deleting compiled data.");
            return;
        }
        locked(c, () -> {
            CompiledInventory data = compiledInventory(c, originalPath, titleId);
            if (data.busy) throw new IOException("Native gameplay, an input export, a compiler descendant or pack publication still owns this data.");
            if (!data.files.present() && data.inputs.isEmpty()) return null;
            List<PrepareControl.IdleLease> leases = new java.util.ArrayList<>();
            try {
                for (PrepareControl input : data.inputs) {
                    PrepareControl.IdleLease lease = input.tryIdle();
                    if (lease == null) throw new IOException("A native input export is still running.");
                    leases.add(lease);
                }
                for (Job job : data.jobs) {
                    PrepareControl.IdleLease lease = job.control().tryIdle();
                    if (lease == null) throw new IOException("A native preparation worker or compiler descendant is still running.");
                    leases.add(lease);
                }
                if (running(c)) throw new IOException("Stop native gameplay before deleting compiled data.");
                for (PrepareControl input : data.inputs) input.retire();
                for (Job job : data.jobs) job.control().retire();
                data.files.delete();
            } finally {
                IOException failure = null;
                for (PrepareControl.IdleLease lease : leases) {
                    try { lease.close(); } catch (IOException e) { if (failure == null) failure = e; else failure.addSuppressed(e); }
                }
                if (failure != null) throw failure;
            }
            return null;
        });
    }

    private static void maintenanceTitle(String original, String title) throws IOException {
        if (!BuildConfig.NX_EMBEDDED || !"native".equals(BuildConfig.NX_PACK_ENGINE) || title == null
                || !title.matches("[0-9A-F]{16}") || original == null || original.isEmpty())
            throw new IOException("An owned native title and its original game identity are required.");
    }

    private static String compiledState(CompiledFiles files, boolean busy) throws IOException {
        try {
            return new JSONObject().put("present", files != null && files.present()).put("bytes", files == null ? 0 : files.bytes())
                    .put("input_bytes", files == null ? 0 : files.inputBytes()).put("busy", busy).toString();
        } catch (JSONException e) { throw new IOException("Cannot report native compiler data.", e); }
    }

    private static final class CompiledInventory {
        final CompiledFiles files;
        final List<Job> jobs = new java.util.ArrayList<>();
        final List<PrepareControl> inputs = new java.util.ArrayList<>();
        final java.util.Set<java.nio.file.Path> registeredInputs = new java.util.HashSet<>();
        boolean busy;
        CompiledInventory(CompiledFiles files, boolean busy) { this.files = files; this.busy = busy; }
    }

    private static File[] existingChildren(File directory) throws IOException {
        CompiledFiles.plain(directory);
        if (!directory.exists()) return new File[0];
        File[] children = directory.listFiles();
        if (children == null) throw new IOException("Cannot read owned native compiler storage: " + directory);
        return children;
    }

    private static JSONObject ownedJson(File file) throws IOException {
        CompiledFiles.plain(file);
        return json(file);
    }

    private static PrepareControl inputControl(Context c, File input) throws IOException {
        File directory = new File(c.getFilesDir().getCanonicalFile(), "native-peanuts-input-control/" + CompiledFiles.inputControlName(input));
        CompiledFiles.plain(directory);
        for (String marker : new String[] {"identity.json", "worker.lock", "retired"})
            CompiledFiles.plain(new File(directory, marker));
        return new PrepareControl(directory);
    }

    private static void requireInputIdentity(JSONObject identity, String original, File input, String title, long version, String key)
            throws IOException, JSONException {
        requireIdentity(identity, original, title, version, key);
        if (!input.getPath().equals(identity.getString("input_path")))
            throw new IOException("The registered input path differs from its private source identity.");
    }

    private static void checkRegisteredInput(Context c, String original, File input, String title, long version, String key, boolean requireIdle) throws IOException {
        PrepareControl owner = inputControl(c, input);
        if (!owner.remembered()) return; // preserve checked pre-registration jobs and existing strict caller inputs
        try { requireInputIdentity(new JSONObject(owner.identity()), original, input, title, version, key); }
        catch (JSONException e) { throw new IOException("The registered native input identity is invalid.", e); }
        if (owner.cancelled()) throw new IOException("This native input generation was deleted. Begin a fresh explicit input export.");
        if (requireIdle && owner.alive()) throw new IOException("The native input export has not finished yet.");
    }

    private static void inventoryRegisteredInputs(Context c, CompiledInventory data, File root, String original, String title)
            throws IOException, JSONException {
        File privateRoot = new File(c.getFilesDir().getCanonicalFile(), "native-peanuts-input-control");
        for (File directory : existingChildren(privateRoot)) {
            if (!directory.getName().matches("[0-9a-f]{64}")) continue;
            File identityFile = new File(directory, "identity.json");
            CompiledFiles.plain(identityFile);
            if (!identityFile.exists()) continue; // a failed private reservation cannot own producer bytes
            JSONObject identity = ownedJson(identityFile);
            if (!title.equals(identity.optString("title_id"))) continue;
            String source = identity.getString("original_path"), key = identity.getString("content_key");
            long version = identity.getLong("version");
            File input = new File(identity.getString("input_path"));
            if (!input.isAbsolute() || !input.getPath().equals(CompiledFiles.plain(input).toString())
                    || version < 0 || version > 0xffffffffL || !directory.getName().equals(CompiledFiles.inputControlName(input)))
                throw new IOException("The registered native input owner is invalid.");
            requireInputIdentity(identity, source, input, title, version, key);
            File[] known = new CompiledFiles(root, source).inputFiles(input, title, key);
            PrepareControl control = inputControl(c, input);
            boolean live = control.alive();
            if (!original.equals(source)) {
                for (File file : known) {
                    if (file.exists() || live) throw new IOException("A registered native input belongs to another original game path.");
                }
                continue;
            }
            data.inputs.add(control);
            data.registeredInputs.add(normalized(input));
            data.busy |= live;
            for (File file : known) {
                try { data.files.add(file, true); }
                catch (java.nio.file.NoSuchFileException e) { if (!live) throw e; } // publication may rename a live producer's partial
            }
        }
    }

    private static CompiledInventory compiledInventory(Context c, String original, String title) throws IOException, JSONException {
        File root = new File(storage(c), "native/peanuts"); // deliberately not root(): inspection never creates it
        CompiledInventory data = new CompiledInventory(new CompiledFiles(root, original), running(c));
        Map<String, Job> generations = new LinkedHashMap<>();
        File privateRoot = new File(c.getFilesDir().getCanonicalFile(), "native-peanuts-control");
        for (File directory : existingChildren(privateRoot)) {
            if (!directory.getName().matches(GENERATION)) continue; // foreign control directories are never adopted
            CompiledFiles.plain(directory);
            File path = Job.fileOf(new File(root, "jobs/" + directory.getName()));
            PrepareControl control = control(c, path);
            if (!control.remembered()) continue;
            CompiledFiles.plain(new File(directory, "identity.json"));
            Job identity = Job.of(path, control.identity());
            if (identity == null || !title.equals(identity.titleId())) continue;
            Job job = ownedJob(c, path, false); // maintenance also admits obsolete profiles, never external job enrollment
            if (!original.equals(job.embeddedInfo().getString("original_path"))) {
                if (job.work().exists() || job.pack().exists() || job.dump().exists())
                    throw new IOException("The retained native data belongs to another original game path. It has not been adopted or deleted.");
                continue;
            }
            job.validateEmbeddedCaches();
            for (String marker : new String[] {"worker.lock", "cancelled", "publication", "retired"})
                CompiledFiles.plain(new File(directory, marker));
            data.jobs.add(job);
            generations.put(directory.getName(), job);
            data.busy |= alive(job);
            data.files.add(job.work(), false);
            data.files.add(job.pack(), false);
            if (job.control().artifactAllowed() && job.pack().exists()) data.busy = true;
        }
        File target = new File(root, "packs/" + title);
        for (File pack : new File[] {target, new File(target.getPath() + PackZip.REPLACED)}) {
            CompiledFiles.plain(pack);
            if (!pack.exists()) continue;
            JSONObject index = ownedJson(new File(pack, INDEX));
            Job owner = generations.get(index.optString("generation"));
            if (owner == null || !owner.control().publicationStarted())
                throw new IOException("This pack has no private engine-owned preparation identity; it has not been adopted or deleted.");
            if (!original.equals(owner.embeddedInfo().getString("original_path")))
                throw new IOException("The prepared pack belongs to another original game path. It has not been adopted or deleted.");
            JSONObject identity = owner.embeddedInfo();
            requireIdentity(index, identity.getString("original_path"), title, owner.version(), identity.getString("content_key"));
            if (!normalized(owner.dump()).equals(normalized(new File(index.getString("input_path")))))
                throw new IOException("The prepared pack's retained input differs from its owned identity.");
            data.files.add(pack, false);
        }
        for (String suffix : new String[] {".replace-pending", ".replace-pending.tmp"}) {
            File journal = new File(target.getPath() + suffix);
            CompiledFiles.plain(journal);
            if (journal.exists()) data.busy = true; // only publication recovery may resolve its transaction
        }
        inventoryRegisteredInputs(c, data, root, original, title);
        File inputs = new File(root, "inputs/" + title);
        for (File selection : existingChildren(inputs)) {
            if (!selection.getName().matches("[A-Za-z0-9_-]{43}")) continue;
            CompiledFiles.plain(selection);
            inventoryInput(data, selection, title, selection.getName());
            for (File generation : existingChildren(selection)) {
                if (generation.getName().matches("generation-" + GENERATION))
                    inventoryInput(data, generation, title, selection.getName());
            }
        }
        return data;
    }

    private static void inventoryInput(CompiledInventory data, File directory, String title, String selection)
            throws IOException, JSONException {
        CompiledFiles.plain(directory);
        File input = new File(directory, "game.nup"), sidecar = new File(input.getPath() + ".json");
        JSONObject identity = null;
        for (Job job : data.jobs) {
            if (normalized(job.dump()).equals(normalized(input))) identity = job.embeddedInfo();
        }
        if (identity == null || data.registeredInputs.contains(normalized(input))) return;
        CompiledFiles.plain(input);
        CompiledFiles.plain(sidecar);
        String key = identity.getString("content_key"), expected = CompiledFiles.selectionKey(key);
        if (!selection.equals(expected) || input.exists()
                && (identity.getLong("input_size") != input.length() || !identity.getString("nup_header").equals(headerKey(input))))
            throw new IOException("A retained input differs from its private title/source identity; it has not been adopted or deleted.");
        if (sidecar.exists()) {
            JSONObject record = ownedJson(sidecar);
            if (!title.equals(record.optString("title_id")) || !key.equals(record.optString("content_key"))
                    || identity.getLong("version") != record.optLong("version", -1)
                    || identity.getLong("input_size") != record.optLong("input_bytes", -1)
                    || !identity.getString("nup_header").equals(record.optString("nup_header")))
                throw new IOException("A retained input sidecar differs from its private title/source identity.");
        }
        data.files.add(input, true);
        data.files.add(sidecar, true);
    }


    /** Blocking validation; call off the UI thread. The original path is only a return identity, never compiler input. */
    public static Intent prepare(Context context, String originalPath, String titleId, long version, String contentKey)
            throws IOException {
        supported(titleId, version, contentKey);
        return locked(context, () -> {
            File directory = target(context, titleId);
            PackZip.recoverChecked(directory);
            JSONObject index = json(new File(directory, INDEX));
            requireIdentity(index, originalPath, titleId, version, contentKey);
            preparedOwner(context, titleId, index);
            JSONObject apk = Job.apk(), built = index.getJSONObject("apk");
            for (java.util.Iterator<String> it = apk.keys(); it.hasNext(); ) {
                String field = it.next();
                if (!apk.get(field).equals(built.get(field))) throw new IOException("The app's compiler or profile changed. Prepare this selection again.");
            }
            File input = new File(index.getString("input_path"));
            checkRegisteredInput(context, originalPath, input, titleId, version, contentKey, false);
            Map<String, String> modules = checkSnapshot(context, input, index);
            Pack pack = checkedPack(context, directory, input, titleId, version, modules);
            String coverage = shaderCoverage(context, pack, version, index, false);
            return new Intent(context, GameActivity.class)
                    .putExtra("title_id", titleId).putExtra("name", pack.name)
                    .putExtra("game", input.getPath()).putExtra("duet_game_path", originalPath)
                    .putExtra("pack", directory.getPath()).putExtra("native_shader_coverage", coverage)
                    .putExtra("content_key", contentKey).putExtra("duet_native_generation", index.getString("generation"));
        });
    }

    private static void preparedOwner(Context context, String title, JSONObject index) throws IOException, JSONException {
        String generation = index.getString("generation");
        if (!generation.matches(GENERATION)) throw new IOException("Invalid prepared native generation.");
        Job owner = controlJob(context, Job.fileOf(new File(boundRoot(context), "jobs/" + generation)));
        JSONObject identity = owner.embeddedInfo();
        requireIdentity(index, identity.getString("original_path"), title, owner.version(), identity.getString("content_key"));
        if (!title.equals(owner.titleId()) || !owner.control().artifactAllowed()
                || !normalized(owner.dump()).equals(normalized(new File(index.getString("input_path")))))
            throw new IOException("The prepared pack no longer has an active private owner.");
        // The promoted index copies these fields from the private generation verbatim. Replacing the
        // removable snapshot, sidecar and index together must not rebind that generation to new bytes.
        for (String field : new String[]{"input_size", "input_modified", "nup_header", "enabled_dlc", "build_ids", "menu_build_ids"}) {
            if (field.equals("menu_build_ids") && EmbeddedInput.memberProgram(title) == 0) continue;
            if (!identity.get(field).toString().equals(index.get(field).toString()))
                throw new IOException("The prepared input's " + field + " differs from its private generation.");
        }
    }

    /** The caller's explicit Prepare consent. Reopening a stopped job still requires its Resume button. */
    public static Intent compile(Context context, String originalPath, String inputPath, String titleId,
                                 long version, String contentKey) throws IOException {
        supported(titleId, version, contentKey);
        if (originalPath == null || originalPath.isEmpty() || inputPath == null || inputPath.isEmpty())
            throw new IOException("The original game and its exported input are required.");
        return new Intent().setClassName(context, "org.yuzu.yuzu_emu.duo.nativeplay.NativeCompilationActivity")
                .putExtra("duet_native_engine", "peanuts")
                .putExtra("original_path", originalPath).putExtra("input_path", inputPath)
                .putExtra("title_id", titleId).putExtra("version", version).putExtra("content_key", contentKey);
    }

    /** JSON estimate for the host's pre-export storage check; rough figures, not guaranteed ceilings. */
    public static String estimate(Context context, String titleId, long inputBytes) throws IOException {
        Profile p = Profile.of(titleId);
        File storage = storage(context);
        PackZip.checkDurability(storage);
        boolean hogwarts = "0100F7E00C70E000".equals(titleId);
        long snapshot = Math.max(0, inputBytes);
        long additional = hogwarts ? (long) Math.ceil(26.2 * 1073741824.0) : dev.peanuts.build.SpaceEstimate.packBytes(snapshot);
        long required = additional < 0 || snapshot > Long.MAX_VALUE - additional ? Long.MAX_VALUE : snapshot + additional;
        long toolBytes = toolBytes(context), internalNeed = internalToolNeed(context, toolBytes);
        long internalFree = dev.peanuts.build.SpaceEstimate.freeBytes(context.getFilesDir());
        if (internalFree < internalNeed)
            throw new IOException("Native preparation needs " + dev.peanuts.build.SpaceEstimate.words(internalNeed)
                    + " free internal storage for its Python/compiler tools and headroom, separate from the selected-volume caches ("
                    + dev.peanuts.build.SpaceEstimate.words(internalFree) + " free).");
        String time = hogwarts ? "about 4 hours 10 minutes for a fresh compile on Odin 2; other devices vary" :
                p == null ? "time unknown for this profile" : ShaderLibs.jobMinutesText(p.shaderTotal);
        String compiler = hogwarts ? "about 26.2 GB additional compiler storage in an earlier measurement" :
                "roughly " + dev.peanuts.build.SpaceEstimate.words(additional) + " additional compiler storage (uncalibrated estimate)";
        String text = "Prepare: " + time + ". Keep the device charged; heat can extend this.\n"
                + "Retained input snapshot: about " + dev.peanuts.build.SpaceEstimate.words(snapshot)
                + ", separate from " + compiler + ". These estimates are not guaranteed storage ceilings. The existing prepared pack is kept until its replacement is checked.\n"
                + "Native input, packs and all bulk compiler caches: " + storage.getPath() + "\nFree now: "
                + dev.peanuts.build.SpaceEstimate.words(dev.peanuts.build.SpaceEstimate.freeBytes(storage)) + ".\n"
                + "Internal Python/compiler tools: " + dev.peanuts.build.SpaceEstimate.words(toolBytes)
                + " estimated unpacked footprint (4 KiB entry rounding), plus 64 MiB working headroom; "
                + dev.peanuts.build.SpaceEstimate.words(internalNeed) + " additional free internal storage required now ("
                + dev.peanuts.build.SpaceEstimate.words(internalFree) + " free). Multi-GB shader/decode/split caches stay on the selected volume.";
        if (hogwarts) text += "\nHogwarts Legacy 1.0.5 may prepare 65045/65047 native shaders with the two approved known exceptions "
                + "(6d69c07dd8606f7e, d30cc1c32b57b33f). Missing passes may affect rendering; no additional omissions or automatic gameplay capture are approved.";
        try { return new JSONObject().put("text", text).put("time_text", time).put("required_bytes", required).put("storage_path", storage.getPath())
                .put("internal_tool_bytes", toolBytes).put("internal_required_bytes", internalNeed)
                .put("internal_storage_path", context.getFilesDir().getPath()).toString(); }
        catch (JSONException e) { throw new IllegalStateException(e); }
    }

    /** The executable Python home must stay internal; measure the APK's actual tools, not the game's compiler caches. */
    private static synchronized long toolBytes(Context c) throws IOException {
        if (unpackedToolBytes >= 0) return unpackedToolBytes;
        long bytes = 0;
        for (String archive : new String[] {"pack/python.zip", "pack/tools.zip"})
            bytes = Math.addExact(bytes, toolArchiveBytes(c.getAssets().open(archive)));
        unpackedToolBytes = bytes;
        return bytes;
    }

    static long toolArchiveBytes(InputStream input) throws IOException {
        long bytes = 0;
        byte[] buffer = new byte[1 << 16];
        try (java.util.zip.ZipInputStream zip = new java.util.zip.ZipInputStream(input)) {
            java.util.zip.ZipEntry entry;
            while ((entry = zip.getNextEntry()) != null) {
                long size = 0;
                int n;
                while ((n = zip.read(buffer)) != -1) size = Math.addExact(size, n);
                // Include per-file/directory allocation rounding in the unpacked footprint.
                bytes = Math.addExact(bytes, Math.max(4096, Math.multiplyExact(Math.addExact(size, 4095) / 4096, 4096)));
            }
        } catch (ArithmeticException e) { throw new IOException("The internal compiler-tool footprint is too large.", e); }
        return bytes;
    }

    private static long internalToolNeed(Context c, long bytes) throws IOException {
        String version;
        try (java.io.BufferedReader reader = new java.io.BufferedReader(new java.io.InputStreamReader(
                c.getAssets().open("pack/version.txt"), StandardCharsets.UTF_8))) {
            String line = reader.readLine();
            version = line == null ? "" : line.trim();
        }
        if (!version.matches("[0-9a-f]{16}")) throw new IOException("The packaged compiler-tool version is invalid.");
        return new File(c.getFilesDir(), "pack/" + version).isDirectory() ? TOOL_HEADROOM : Math.addExact(bytes, TOOL_HEADROOM);
    }

    private static void supported(String titleId, long version, String contentKey) throws IOException {
        if (!BuildConfig.NX_EMBEDDED || titleId == null || !titleId.matches("[0-9A-F]{16}") || Profile.of(titleId) == null)
            throw new IOException("Native play does not support this game.");
        if (version < 0 || version > 0xffffffffL || !Profile.of(titleId).buildMap().containsKey(version))
            throw new IOException("This exact game version is not supported for native play.");
        if (contentKey == null || !contentKey.matches("[0-9a-f]{64}"))
            throw new IOException("The game's exact effective-content identity is missing.");
        if (android.os.Build.VERSION.SDK_INT < 33) throw new IOException("Native play requires Android 13 or later.");
        if (!"native".equals(BuildConfig.NX_PACK_ENGINE)) throw new IOException("This app does not contain the real native preparation engine.");
    }

    /** Bind one mounted app-owned volume before writing an input or starting a worker. */
    public static void selectStorage(Context c, String path) throws IOException {
        locked(c, () -> {
            File selected = new File(path).getCanonicalFile();
            boolean owned = false;
            for (File candidate : c.getExternalFilesDirs(null)) {
                if (candidate != null && Environment.MEDIA_MOUNTED.equals(Environment.getExternalStorageState(candidate))
                        && candidate.getCanonicalFile().equals(selected)) owned = true;
            }
            if (!owned) throw new IOException("Native storage must be a mounted app-owned volume.");
            PackZip.checkDurability(selected);
            String old = Prefs.open(c, "embedded_prepare").getString("storage", null);
            // ponytail: one volume per engine; an explicit data migration is required before rebinding it.
            if (old != null && !old.equals(selected.getPath()))
                throw new IOException("Native data already belongs to another volume; it has not been moved or deleted.");
            if (!Prefs.open(c, "embedded_prepare").edit().putString("storage", selected.getPath()).commit())
                throw new IOException("Cannot remember the native storage volume.");
            return null;
        });
    }

    private static File storage(Context c) throws IOException {
        String selected = Prefs.open(c, "embedded_prepare").getString("storage", null);
        File best = null;
        for (File candidate : c.getExternalFilesDirs(null)) {
            if (candidate == null || !Environment.MEDIA_MOUNTED.equals(Environment.getExternalStorageState(candidate))) continue;
            candidate = candidate.getCanonicalFile();
            if (selected != null) {
                if (selected.equals(candidate.getPath())) return candidate;
            } else if (best == null || candidate.getUsableSpace() > best.getUsableSpace()) best = candidate;
        }
        if (selected != null) throw new IOException("The selected native-data volume is unavailable. Reconnect it or run emulated.");
        if (best == null) throw new IOException("App storage is unavailable.");
        return best;
    }

    static File root(Context c) throws IOException {
        File root = new File(storage(c), "native/peanuts");
        CompiledFiles.plain(root);
        PackZip.directory(root);
        return root;
    }

    static File target(Context c, String titleId) throws IOException {
        File target = new File(root(c), "packs/" + titleId);
        CompiledFiles.plain(target);
        return target;
    }

    // ponytail: one compiler transaction at a time, matching PackService; per-title locks if parallel preparation is introduced.
    static <T> T locked(Context c, Callable<T> action) throws IOException {
        return PrepareControl.locked(new File(c.getFilesDir(), "native-peanuts-prepare.lock"), action);
    }

    static JSONObject json(File file) throws IOException {
        if (!file.isFile() || file.length() > (1 << 20)) throw new IOException("Native preparation metadata is missing or invalid: " + file.getName());
        try { return new JSONObject(new String(Files.readAllBytes(file.toPath()), StandardCharsets.UTF_8)); }
        catch (JSONException e) { throw new IOException("Cannot read native preparation metadata: " + file.getName(), e); }
    }

    static void writeJson(File file, JSONObject value) throws IOException {
        PackZip.writeSynced(file, value.toString().getBytes(StandardCharsets.UTF_8));
    }

    private static boolean inside(File file, File directory) throws IOException {
        return directory != null && file.getCanonicalPath().startsWith(directory.getCanonicalPath() + File.separator);
    }

    /** Checks the exported version directly, never DumpLayout.find's older-build search or Try anyway. */
    static DumpCheck.Result input(Context c, File file, String titleId, long version, String contentKey) throws IOException {
        supported(titleId, version, contentKey);
        boolean owned = inside(file, c.getFilesDir()) || inside(file, c.getNoBackupFilesDir());
        for (File directory : c.getExternalFilesDirs(null)) {
            if (!owned && inside(file, directory)) owned = true;
        }
        if (!file.isFile() || !file.getName().endsWith(".nup") || !owned)
            throw new IOException("Prepare requires an immutable NUP snapshot in this app's own storage.");
        JSONObject exported = json(new File(file.getPath() + ".json"));
        try {
            if (!titleId.equals(exported.getString("title_id")) || !numberEquals(exported, "version", version) || !contentKey.equals(exported.getString("content_key")))
                throw new IOException("The exported input no longer matches the selected effective game content.");
            if (file.length() != exported.getLong("input_bytes") || !headerKey(file).equals(exported.getString("nup_header")))
                throw new IOException("The exported NUP's size or content-table identity changed.");
            Nup n = Nup.open(file);
            Nup.Pkg pkg = n.newest();
            int program = EmbeddedInput.memberProgram(titleId);
            boolean member = program != 0;
            if (member) EmbeddedInput.checkMember(n, titleId, version);
            else if (Profile.program(titleId) != 0 || pkg == null || pkg.titleId != Long.parseUnsignedLong(titleId, 16)
                    || pkg.kind != (version == 0 ? Nup.BASE : Nup.UPDATE) || pkg.version != version || DumpLayout.newest(file) != version ||
                    !titleId.equals(n.programId()) || !titleId.equals(DumpLayout.npdmTitle(file, version)))
                throw new IOException("The exported NUP has another title or update version; no older version will be selected.");
            org.json.JSONArray dlc = exported.getJSONArray("enabled_dlc");
            List<Nup.Pkg> addons = n.of(Nup.ADDON);
            if (n.of(Nup.BASE).size() + n.of(Nup.UPDATE).size() != 1 || n.packages.size() != 1 + dlc.length() || addons.size() != dlc.length())
                throw new IOException("The exported NUP does not contain exactly the selected application and enabled DLC.");
            for (int i = 0; i < addons.size(); i++) {
                Nup.Pkg addon = addons.get(i);
                JSONObject expected = dlc.getJSONObject(i);
                if (!String.format(java.util.Locale.ROOT, "%016X", addon.titleId).equalsIgnoreCase(expected.getString("title_id")) ||
                        !numberEquals(expected, "version", addon.version))
                    throw new IOException("The exported NUP's enabled DLC identity does not match: package " + (i + 1) + ".");
            }
            String tree = member ? "program/" + program + "/" : "";
            Map<String, String> actual = EmbeddedInput.modules(n, pkg, tree + "exefs");
            requireIds(exported.getJSONObject("build_ids"), actual);
            DumpCheck.Result r = new DumpCheck.Result();
            if (member) r.menuBuildIds = EmbeddedInput.modules(n, pkg, "exefs");
            if (member || exported.has("program_index") || exported.has("application_id") || exported.has("programs")) {
                String application = member ? EmbeddedInput.COLLECTION : titleId;
                org.json.JSONArray programs = exported.getJSONArray("programs");
                if (!application.equals(exported.getString("application_id")) || !numberEquals(exported, "program_index", program)
                        || programs.length() != (member ? 2 : 1)) throw new IOException("Wrong exported application/program selection.");
                if (member) requireProgram(programs.getJSONObject(0), 0, application, 0, r.menuBuildIds);
                requireProgram(programs.getJSONObject(member ? 1 : 0), program, titleId, version, actual);
            }
            EmbeddedInput.checkBuild(titleId, version, actual, Profile.of(titleId).buildMap().get(version));
            if (!DumpLayout.hasRomfs(file, version)) throw new IOException("The exported input has no effective RomFS.");
            String path = member ? Nup.spec(file, "base", tree + "romfs") : DumpCheck.versionPath(file, version, "romfs");
            String romfs = RomfsCheck.check(Profile.of(titleId), path, actual.get("main"), version);
            if (romfs != null) throw new IOException(romfs);
            r.dump = file; r.titleId = titleId; r.version = version; r.build = version;
            r.buildIds.putAll(actual); r.dlc = n.of(Nup.ADDON).size();
            return r;
        } catch (JSONException e) { throw new IOException("The exported input's exact identity is incomplete.", e); }
    }

    private static boolean numberEquals(JSONObject object, String field, long expected) throws JSONException {
        Object value = object.get(field);
        return (value instanceof Integer || value instanceof Long) && ((Number)value).longValue() == expected;
    }

    private static void requireIds(JSONObject ids, Map<String, String> actual) throws IOException, JSONException {
        if (ids.length() != actual.size()) throw new IOException("Incomplete exported module inventory.");
        for (Map.Entry<String, String> e : actual.entrySet()) {
            if (!e.getValue().equals(ids.get(e.getKey()))) throw new IOException("The full observed build ID does not match: " + e.getKey() + ".");
        }
    }

    private static void requireProgram(JSONObject row, int index, String title, long version, Map<String, String> modules)
            throws IOException, JSONException {
        if (!numberEquals(row, "index", index) || !title.equals(row.getString("title_id")) || !numberEquals(row, "version", version))
            throw new IOException("The exported program identity does not match: program " + index + ".");
        requireIds(row.getJSONObject("build_ids"), modules);
    }

    /** The fixed header commits the NUP's complete TOC; no whole-ROM hashing at launch. */
    private static String headerKey(File input) throws IOException {
        byte[] header = new byte[128];
        try (java.io.RandomAccessFile file = new java.io.RandomAccessFile(input, "r")) { file.readFully(header); }
        try {
            StringBuilder key = new StringBuilder(64);
            for (byte b : java.security.MessageDigest.getInstance("SHA-256").digest(header))
                key.append(String.format(java.util.Locale.ROOT, "%02x", b & 255));
            return key.toString();
        } catch (java.security.NoSuchAlgorithmException e) { throw new IllegalStateException(e); }
    }

    private static void requireIdentity(JSONObject data, String original, String title, long version, String key) throws IOException, JSONException {
        if (data.optInt("format") != 1 || !original.equals(data.getString("original_path")) || !title.equals(data.getString("title_id")) ||
                version != data.getLong("version") || !key.equals(data.getString("content_key")))
            throw new IOException("No prepared pack matches this exact game, update, DLC and mod selection. Prepare this selection first.");
    }

    private static Map<String, String> checkSnapshot(Context c, File file, JSONObject record) throws IOException, JSONException {
        if (!file.getCanonicalPath().equals(record.getString("input_path")) || file.length() != record.getLong("input_size") ||
                file.lastModified() != record.getLong("input_modified") || !headerKey(file).equals(record.getString("nup_header")))
            throw new IOException("The retained native input snapshot changed or went missing. Prepare again from the selected game.");
        DumpCheck.Result checked = input(c, file, record.getString("title_id"), record.getLong("version"), record.getString("content_key"));
        org.json.JSONArray retained = record.getJSONArray("enabled_dlc"), exported = json(new File(file.getPath() + ".json")).getJSONArray("enabled_dlc");
        if (retained.length() != exported.length()) throw new IOException("The retained input's enabled DLC selection changed.");
        for (int i = 0; i < retained.length(); i++) {
            JSONObject before = retained.getJSONObject(i), after = exported.getJSONObject(i);
            if (!before.getString("title_id").equals(after.getString("title_id")) || before.getLong("version") != after.getLong("version") ||
                    !before.getString("source").equals(after.getString("source")))
                throw new IOException("The retained input's enabled DLC source identity changed.");
        }
        requireIds(record.getJSONObject("build_ids"), checked.buildIds);
        if (checked.menuBuildIds != null) requireIds(record.getJSONObject("menu_build_ids"), checked.menuBuildIds);
        return checked.buildIds;
    }

    private static File boundRoot(Context c) throws IOException {
        String volume = Prefs.open(c, "embedded_prepare").getString("storage", null);
        if (volume == null) throw new IOException("The native-data volume has not been bound.");
        return new File(volume, "native/peanuts");
    }

    private static PrepareControl control(Context c, File path) throws IOException {
        return PrepareControl.owned(new File(c.getFilesDir().getCanonicalFile(), "native-peanuts-control"), boundRoot(c), path);
    }

    /** Opens only the private owned identity. Cancel/recovery must not need root(), the job file, or a mounted card. */
    static Job controlJob(Context c, File path) throws IOException { return ownedJob(c, path, true); }

    private static Job ownedJob(Context c, File path, boolean currentProfile) throws IOException {
        PrepareControl control = control(c, path);
        if (!control.remembered()) {
            if (!currentProfile) throw new IOException("The native generation has no private owned identity.");
            return openJob(c, path); // enroll a pre-control job only after strict mounted-volume validation
        }
        Job j = Job.of(path, control.identity());
        if (j == null || !j.embedded()) throw new IOException("The owned native preparation identity is invalid.");
        try {
            JSONObject info = j.embeddedInfo();
            String title = j.titleId(), key = info.getString("content_key");
            if (title == null || !title.matches("[0-9A-F]{16}") || j.version() < 0 || j.version() > 0xffffffffL || !key.matches("[0-9a-f]{64}"))
                throw new IOException("The owned native preparation identity is invalid.");
            if (currentProfile) supported(title, j.version(), key);
            String generation = info.getString("generation");
            if (!generation.matches(GENERATION)) throw new IOException("Invalid native preparation generation.");
            File root = boundRoot(c), work = new File(root, "jobs/" + generation);
            File pack = new File(root, "packs/" + j.titleId() + "." + generation + ".partial");
            if (!normalized(path).equals(normalized(Job.fileOf(work))) || !normalized(j.work()).equals(normalized(work))
                    || !normalized(j.pack()).equals(normalized(pack)) || j.tryAnyway() || !j.modArgs().isEmpty())
                throw new IOException("The private identity is not an owned strict staging generation.");
            requireIdentity(info, info.getString("original_path"), j.titleId(), j.version(), info.getString("content_key"));
            j.control(control);
            return j;
        } catch (JSONException e) { throw new IOException("The owned native preparation identity is incomplete.", e); }
    }

    private static java.nio.file.Path normalized(File file) { return file.toPath().toAbsolutePath().normalize(); }

    static Job openJob(Context c, File path) throws IOException {
        File dataRoot = root(c); // report the unavailable selected volume, rather than an opaque missing job.json
        CompiledFiles.plain(path);
        Job j = Job.read(path);
        if (!j.embedded()) throw new IOException("This is not an embedded preparation job.");
        JSONObject info = j.embeddedInfo();
        try {
            supported(j.titleId(), j.version(), info.getString("content_key"));
            String generation = info.getString("generation");
            if (!generation.matches(GENERATION)) throw new IOException("Invalid native preparation generation.");
            File work = new File(dataRoot, "jobs/" + generation);
            File pack = new File(dataRoot, "packs/" + j.titleId() + "." + generation + ".partial");
            CompiledFiles.plain(work);
            CompiledFiles.plain(pack);
            if (!path.getCanonicalFile().equals(Job.fileOf(work).getCanonicalFile()) || !j.work().getCanonicalFile().equals(work.getCanonicalFile()) ||
                    !j.pack().getCanonicalFile().equals(pack.getCanonicalFile()) || j.tryAnyway() || !j.modArgs().isEmpty())
                throw new IOException("The native preparation job is not an owned strict staging generation.");
            j.validateEmbeddedCaches();
            requireIdentity(info, info.getString("original_path"), j.titleId(), j.version(), info.getString("content_key"));
            PrepareControl control = control(c, path);
            if (!control.remembered()) {
                control.remember(j.json());
                // One-time enrollment of an existing owned job; all later control reads stay private.
                if (new File(j.dir(), "cancelled.json").isFile()) control.cancel();
                else {
                    File index = new File(target(c, j.titleId()), INDEX);
                    boolean published = false;
                    try {
                        published = index.isFile() && generation.equals(json(index).optString("generation"));
                    } catch (IOException ignored) { /* an invalid older index must not prevent cancellation */ }
                    if (published) control.beginPublication();
                }
            }
            Job owned = controlJob(c, path);
            JSONObject identity = owned.embeddedInfo();
            requireIdentity(info, identity.getString("original_path"), owned.titleId(), owned.version(), identity.getString("content_key"));
            if (!normalized(j.dump()).equals(normalized(owned.dump())))
                throw new IOException("The job's retained input differs from its private owned identity.");
            j.embeddedInfo(identity);
            j.control(control);
            return j;
        } catch (JSONException e) { throw new IOException("The native preparation job identity is incomplete.", e); }
    }

    static Job newJob(Context c, String original, String path, String title, long version, String key) throws IOException {
        return newJob(c, original, path, title, version, key, false);
    }

    static Job newJob(Context c, String original, String path, String title, long version, String key, boolean force) throws IOException {
        supported(title, version, key);
        if (original == null || original.isEmpty() || path == null || path.isEmpty())
            throw new IOException("The original game and its exported input are required.");
        return locked(c, () -> {
            File volume = storage(c); // Resuming a remembered generation must not bypass the selected-card mount check.
            File file = new File(path).getCanonicalFile();
            checkRegisteredInput(c, original, file, title, version, key, true);
            if (force) {
                CompiledInventory data = compiledInventory(c, original, title);
                if (data.busy) throw new IOException("Stop native gameplay and preparation before forcing a fresh compilation.");
            }
            File remembered = Job.remembered(c);
            if (remembered != null) {
                Job old = force ? ownedJob(c, remembered, false) : controlJob(c, remembered);
                if (!force && remembered.isFile()) old = openJob(c, remembered);
                JSONObject info = old.embeddedInfo();
                boolean same = original.equals(info.optString("original_path")) && title.equals(old.titleId()) && version == old.version() && key.equals(info.optString("content_key"));
                if (!force && same && !cancelled(old) && !old.control().publicationStarted() && (!"done".equals(old.state()) || alive(old))) return old;
                if (alive(old) || (!force || !same) && !cancelled(old) && !old.control().publicationStarted()
                        && ("pending".equals(old.state()) || "running".equals(old.state())))
                    throw new IOException("Another native preparation is still stopping or running. Reopen it before preparing another game.");
                if (force && same && !old.control().publicationStarted()) {
                    try (PrepareControl.IdleLease lease = old.control().tryIdle()) {
                        if (lease == null) throw new IOException("The previous compiler generation is still running.");
                        old.control().cancel(); // a delayed queued worker must never revive the superseded generation
                    }
                }
            }
            PackZip.checkDurability(volume);
            if (!Prefs.open(c, "embedded_prepare").edit().putString("storage", volume.getPath()).commit())
                throw new IOException("Cannot remember the native storage volume.");
            DumpCheck.Result r = input(c, file, title, version, key);
            long internalNeed = internalToolNeed(c, toolBytes(c));
            if (dev.peanuts.build.SpaceEstimate.freeBytes(c.getFilesDir()) < internalNeed)
                throw new IOException("Insufficient internal storage for the packaged Python/compiler tools and 64 MiB headroom. Bulk compiler caches use the selected native-data volume.");
            if (dev.peanuts.build.SpaceEstimate.freeBytes(root(c)) < DumpCheck.NEED_BYTES)
                throw new IOException("Prepare needs at least 2 GB of free app storage for compiler work; the full estimate may be higher.");
            String generation = java.util.UUID.randomUUID().toString();
            r.work = new File(root(c), "jobs/" + generation);
            File stage = new File(root(c), "packs/" + title + "." + generation + ".partial");
            CompiledFiles.plain(r.work);
            CompiledFiles.plain(stage);
            PackZip.directory(stage.getParentFile());
            JSONObject info = new JSONObject().put("format", 1).put("generation", generation)
                    .put("original_path", original).put("title_id", title).put("version", version).put("content_key", key)
                    .put("input_path", file.getPath()).put("input_size", file.length()).put("input_modified", file.lastModified())
                    .put("nup_header", headerKey(file)).put("enabled_dlc", json(new File(file.getPath() + ".json")).getJSONArray("enabled_dlc"))
                    .put("build_ids", new JSONObject(r.buildIds));
            if (r.menuBuildIds != null) info.put("menu_build_ids", new JSONObject(r.menuBuildIds));
            Job j = Job.create(r, stage);
            j.embeddedInfo(info);
            j.save();
            PrepareControl control = control(c, j.file);
            control.remember(j.json());
            j.control(control);
            if (!Prefs.open(c, "ondevice").edit().putString("job", j.file.getPath()).commit())
                throw new IOException("Cannot persist the native preparation job.");
            return j;
        });
    }

    static FileChannel workerChannel(Job j) throws IOException { return j.control().workerChannel(); }

    static boolean alive(Job j) throws IOException { return j.control().alive(); }

    static boolean cancelled(Job j) { return j.control().cancelled(); }

    /** Cancel and publication arbitrate under one private commit lock; no removable-volume reads are allowed here. */
    static boolean cancel(Context c, Job j) throws IOException {
        return locked(c, () -> controlJob(c, j.file).control().cancel());
    }

    static boolean promoted(Context c, Job j) throws IOException { return preparedResult(c, j) != null; }

    /** Validate with the public launch boundary outside the preliminary generation-check lock. */
    private static Intent preparedResult(Context c, Job j) throws IOException {
        if (cancelled(j) || !j.control().publicationStarted()) return null;
        boolean matches = locked(c, () -> {
            File target = target(c, j.titleId());
            PackZip.recoverChecked(target);
            File index = new File(target, INDEX);
            return index.isFile() && j.embeddedInfo().optString("generation").equals(json(index).optString("generation"));
        });
        if (!matches) return null;
        try {
            JSONObject info = j.embeddedInfo();
            Intent result = prepare(c, info.getString("original_path"), j.titleId(), j.version(), info.getString("content_key"));
            return !cancelled(j) && info.getString("generation").equals(result.getStringExtra("duet_native_generation")) ? result : null;
        } catch (JSONException e) { throw new IOException("The promoted native preparation identity is incomplete.", e); }
    }

    static Map<String, String> checkJob(Context c, Job j) throws IOException {
        if (cancelled(j)) throw new IOException("Native preparation was cancelled. A new Prepare request is required.");
        if (j.control().publicationStarted()) throw new IOException("Native pack publication was interrupted. Prepare a new generation.");
        openJob(c, j.file);
        try {
            JSONObject info = j.embeddedInfo();
            checkRegisteredInput(c, info.getString("original_path"), j.dump(), j.titleId(), j.version(), info.getString("content_key"), false);
            return checkSnapshot(c, j.dump(), info);
        }
        catch (JSONException e) { throw new IOException("The preparation snapshot identity is incomplete.", e); }
    }

    static Pack checkedPack(Context c, File directory, File input, String title, long version, Map<String, String> modules) throws IOException {
        Pack p = Pack.read(directory, true);
        EmbeddedInput.checkPack(p, input, title, version, modules, Profile.of(title).buildMap().get(version));
        String problem = PackCheck.blocking(c, p, input);
        if (problem == null) problem = PackCheck.shaders(directory, title);
        if (problem != null) throw new IOException(problem);
        if (!Boolean.TRUE.equals(PackCheck.code(c, p, input)))
            throw new IOException("The completed native code could not be verified for this app build.");
        return p;
    }

    /** The checked pack already passed Pack.libraryProblem, including the byte-range digest for an embedded SPIR-V bank. */
    private static String shaderCoverage(Context c, Pack pack, long version, JSONObject index, boolean publish) throws IOException {
        try {
            JSONObject proof = publish ? new JSONObject() : index.getJSONObject("shader_coverage");
            if (publish) index.put("shader_coverage", proof);
            if (Pack.guestVulkan(pack.titleId)) {
                String bank = Profile.of(pack.titleId).shaderInputs;
                if (publish) proof.put("embedded_spirv", bank);
                else if (proof.length() != 1 || !bank.equals(proof.getString("embedded_spirv")))
                    throw new IOException("The prepared embedded SPIR-V bank no longer matches this profile.");
                return "Verified embedded SPIR-V bank in the rewritten main.";
            }
            File library = pack.library();
            if (library == null) throw new IOException("Missing native shader library.");
            try (InputStream tools = c.getAssets().open("pack/tools.zip")) {
                dev.peanuts.build.RuntimeShaderMap.Coverage coverage = dev.peanuts.build.RuntimeShaderMap.coverage(
                        tools, pack.titleId, version, library);
                org.json.JSONArray omissions = new org.json.JSONArray(coverage.approvedOmissions);
                if (publish) proof.put("required", coverage.total).put("present", coverage.present).put("approved_omission_keys", omissions);
                else if (proof.length() != 3 || proof.getInt("required") != coverage.total || proof.getInt("present") != coverage.present
                        || !proof.getJSONArray("approved_omission_keys").toString().equals(omissions.toString()))
                    throw new IOException("The prepared shader coverage metadata no longer matches this pack.");
                return coverage.text();
            }
        } catch (JSONException e) { throw new IOException("Incomplete native shader proof.", e); }
    }

    /** Called by the compiler worker, never the observer. The metadata index and pack become visible in the same checked swap. */
    static void promote(Context c, Job j) throws IOException {
        Map<String, String> modules = checkJob(c, j);
        Pack pack = checkedPack(c, j.pack(), j.dump(), j.titleId(), j.version(), modules);
        JSONObject info = j.embeddedInfo();
        shaderCoverage(c, pack, j.version(), info, true);
        locked(c, () -> {
            checkJob(c, j);
            if (j.apkChanged()) throw new IOException("The app's compiler profile changed during preparation. Prepare again.");
            info.put("apk", Job.apk());
            writeJson(new File(j.pack(), INDEX), info);
            j.control().beginPublication();
            PackZip.swapIn(j.pack(), target(c, j.titleId()));
            return null;
        });
    }
}
