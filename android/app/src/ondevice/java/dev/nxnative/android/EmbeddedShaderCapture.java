package dev.nxnative.android;

import android.app.Activity;
import android.app.Application;
import android.content.Context;
import android.content.Intent;
import android.os.Build;
import android.os.Bundle;
import android.os.Process;
import android.os.SystemClock;
import android.view.SurfaceHolder;
import android.view.SurfaceView;
import android.view.WindowManager;
import android.widget.FrameLayout;

import dev.peanuts.build.GenericProfile;
import dev.peanuts.build.RuntimeShaderMap;
import dev.peanuts.build.ShaderCapture;

import java.io.File;
import java.io.IOException;
import java.io.InputStream;
import java.nio.channels.FileChannel;
import java.nio.channels.FileLock;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.NoSuchFileException;
import java.nio.file.StandardCopyOption;
import java.nio.file.StandardOpenOption;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import java.util.function.BooleanSupplier;

/** A compile-only boot in a dedicated process. Never opens the public pack, shared save, or player exit record. */
public final class EmbeddedShaderCapture {
    private EmbeddedShaderCapture() {}
    private static final long FOREGROUND_MS = 15 * 60_000L, START_MS = 30_000L, VERIFY_MS = 300_000L, BOOT_MS = 150_000L;
    private static final String REQUEST = "request", CLAIM = "launch", STARTED = "started", HOST = "host", ERROR = "error", OUTPUT = "glslc_capture";

    private static File work(Job j) throws IOException {
        return new File(j.control().workerFile().getParentFile(), "shader-capture");
    }

    private static boolean supported(Job j) {
        return BuildConfig.NX_EMBEDDED && j.embedded() && EmbeddedCaptureSplit.supported(j.titleId(), j.version());
    }

    private static String token(File work) throws IOException {
        File request = new File(work, REQUEST);
        if (!request.isFile()) return "";
        try {
            if (request.length() != 36) return "";
            String nonce = new String(Files.readAllBytes(request.toPath()), StandardCharsets.US_ASCII);
            return UUID.fromString(nonce).toString().equals(nonce) ? nonce : "";
        } catch (IllegalArgumentException | NoSuchFileException stale) { return ""; }
    }

    static boolean pending(Job j) throws IOException {
        if (!supported(j)) return false;
        File work = work(j);
        String nonce = token(work);
        return !nonce.isEmpty() && !new File(new File(work, nonce), CLAIM).exists();
    }

    /** Android may silently suppress an activity launched from a background service. Only the resumed front end calls this. */
    static boolean launchPending(Activity activity, String path, String driver) throws IOException {
        if (activity.isFinishing() || activity.isDestroyed()) return false;
        Job j = EmbeddedGame.controlJob(activity, new File(path));
        if (!supported(j) || EmbeddedGame.cancelled(j) || !EmbeddedGame.alive(j)) return false;
        File work = work(j);
        String nonce = token(work);
        if (nonce.isEmpty()) return false;
        File attempt = new File(work, nonce);
        try {
            if (!new File(attempt, CLAIM).createNewFile()) return false;
        } catch (IOException e) { if (!nonce.equals(token(work))) return false; throw e; }
        try {
            if (driver == null || driver.isEmpty()) throw new IOException("Graphics setup requires Duet's explicit GPU driver selection.");
            activity.startActivity(new Intent(activity, Boot.class).putExtra("job", path).putExtra("attempt", nonce)
                    .putExtra("duet_gpu_driver", driver).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_NO_ANIMATION));
            return true;
        } catch (IOException | RuntimeException e) {
            recordError(attempt, e);
            throw new IOException("Android could not start native graphics setup: " + e.getMessage(), e);
        }
    }

    // One capture process across all generations. Keep its lease inode outside disposable work; death releases it.
    private static FileChannel bootChannel(File work) throws IOException {
        return FileChannel.open(new File(work.getParentFile().getParentFile(), "capture.lock").toPath(), StandardOpenOption.CREATE, StandardOpenOption.WRITE);
    }

    private static boolean stopped(File work) throws IOException {
        try (FileChannel channel = bootChannel(work); FileLock lock = channel.tryLock()) { return lock != null; }
    }

    private static void revoke(File work) throws IOException {
        Files.deleteIfExists(new File(work, REQUEST).toPath());
        long deadline = SystemClock.elapsedRealtime() + 10_000;
        while (!stopped(work)) {
            if (SystemClock.elapsedRealtime() >= deadline) throw new IOException("The previous graphics setup has not stopped; its files were kept.");
            SystemClock.sleep(100);
        }
    }

    private static void remove(File tree) throws IOException {
        SaveStore.deleteTree(tree); // never follows DLC symlinks
        if (tree.exists()) throw new IOException("Cannot clear prior graphics setup: " + tree);
    }

    private static void recordError(File attempt, Throwable e) {
        if (attempt != null && attempt.isDirectory()) {
            try { Files.write(new File(attempt, ERROR).toPath(), String.valueOf(e.getMessage()).getBytes(StandardCharsets.UTF_8)); }
            catch (IOException ignored) { /* the worker also observes native process death and its own deadline */ }
        }
    }

    static void run(Context c, Job j, File work, BooleanSupplier cancelled) throws IOException {
        if (!supported(j) || !work.equals(work(j)) || !Application.getProcessName().equals(c.getPackageName() + ":peanuts_pack"))
            throw new IOException("Not an owned Fire Emblem 1.2.0 graphics setup.");
        CompiledFiles.plain(work);
        revoke(work);
        remove(work);
        if (cancelled.getAsBoolean()) throw new IOException("Graphics setup cancelled.");
        Set<String> names = EmbeddedCaptureSplit.captureNames(new File(PackNative.repo(), "dm/games/" + j.titleId() + "/shader_map.tsv"));
        String nonce = UUID.randomUUID().toString();
        File attempt = new File(work, nonce), outputs = new File(attempt, OUTPUT), error = new File(attempt, ERROR);
        Files.createDirectories(outputs.toPath());
        try {
            try {
                PackZip.writeSynced(new File(work, REQUEST), nonce.getBytes(StandardCharsets.US_ASCII));
                long begin = SystemClock.elapsedRealtime(), launched = 0, started = 0, host = 0;
                Set<String> missing = new HashSet<>(names);
                while (!missing.isEmpty()) {
                    if (cancelled.getAsBoolean() || Thread.currentThread().isInterrupted()) throw new IOException("Graphics setup cancelled.");
                    if (error.isFile()) throw new IOException("Graphics setup failed: " + new String(Files.readAllBytes(error.toPath()), StandardCharsets.UTF_8));
                    long now = SystemClock.elapsedRealtime();
                    if (launched == 0 && new File(attempt, CLAIM).isFile()) launched = now;
                    if (started == 0 && new File(attempt, STARTED).isFile()) started = now;
                    if (host == 0 && new File(attempt, HOST).isFile()) host = now;
                    if (started != 0) {
                        if (stopped(work)) throw new IOException("The native graphics setup process ended before all nine shaders were captured.");
                        if (host != 0) {
                            for (var it = missing.iterator(); it.hasNext(); ) if (CapturedGlslc.complete(new File(outputs, it.next()))) it.remove();
                            if (!missing.isEmpty() && now - host >= BOOT_MS) throw new IOException("Timed out waiting for game-generated graphics: " + missing);
                        } else if (now - started >= VERIFY_MS) throw new IOException("Timed out checking the native capture pack and driver.");
                    } else if (launched != 0 && now - launched >= START_MS) throw new IOException("The graphics setup activity did not start.");
                    else if (launched == 0 && now - begin >= FOREGROUND_MS) throw new IOException("Open Duet's native preparation screen and retry to finish graphics setup.");
                    if (!missing.isEmpty()) SystemClock.sleep(250);
                }
            } finally { revoke(work); }
            if (cancelled.getAsBoolean()) throw new IOException("Graphics setup cancelled.");
            File verified = new File(attempt, "verified");
            Files.createDirectory(verified.toPath());
            for (String name : names) Files.move(new File(outputs, name).toPath(), new File(verified, name).toPath());
            Files.move(verified.toPath(), new File(work, OUTPUT).toPath(), StandardCopyOption.ATOMIC_MOVE);
        } finally {
            if (stopped(work)) remove(attempt);
        }
    }

    /** A non-exported, one-boot native host. The only inputs from Duet are an owned job path, fresh nonce and driver. */
    public static final class Boot extends Activity implements SurfaceHolder.Callback {
        private Job job;
        private File attempt;
        // Keep the channel and lock alive until the process exits, not just until the Java Activity is destroyed.
        private static FileLock lease;
        private volatile boolean ending;
        private boolean bootStarted;

        @Override protected void onCreate(Bundle saved) {
            super.onCreate(saved);
            if (!Application.getProcessName().equals(getPackageName() + ":peanuts_capture")) { finish(); return; }
            try {
                String jobPath = getIntent().getStringExtra("job"), nonce = getIntent().getStringExtra("attempt");
                if (jobPath == null || nonce == null || nonce.isEmpty()) throw new IOException("Missing capture session.");
                job = EmbeddedGame.controlJob(this, new File(jobPath));
                File work = work(job);
                if (!supported(job) || !nonce.equals(token(work))) throw new IOException("Stale graphics setup.");
                FileChannel channel = bootChannel(work);
                lease = channel.tryLock();
                if (lease == null) { channel.close(); throw new IOException("Another native graphics setup is running."); }
                if (!nonce.equals(token(work)) || EmbeddedGame.cancelled(job) || !EmbeddedGame.alive(job)) throw new IOException("Graphics setup was revoked.");
                attempt = new File(work, nonce);
                if (saved != null || !new File(attempt, STARTED).createNewFile()) throw new IOException("The previous graphics setup process ended. Retry preparation.");
                new Thread(() -> watch(work, nonce), "capture-owner").start();
                GpuDriver.pinEmbedded(this, job.titleId(), getIntent().getStringExtra("duet_gpu_driver"));
                Native.load(job.titleId());
                ShaderCapture.configure(getIntent(), new File(attempt, OUTPUT), new File(attempt, "save"), "");
                getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
                FrameLayout root = new FrameLayout(this);
                SurfaceView surface = new SurfaceView(this);
                surface.getHolder().addCallback(this);
                root.addView(surface);
                ShaderCapture.cover(this, root, this::onBackPressed);
                setContentView(root);
            } catch (IOException | RuntimeException e) { fail(e); }
        }

        private void watch(File work, String nonce) {
            try {
                while (!ending && nonce.equals(token(work)) && !EmbeddedGame.cancelled(job) && EmbeddedGame.alive(job)) SystemClock.sleep(250);
            } catch (IOException ignored) { /* revoked or no longer owned */ }
            ending = true;
            runOnUiThread(this::finishAndRemoveTask);
            // The GPU or the main thread can be stuck. Kill only ourselves; the worker waits for our kernel lease.
            SystemClock.sleep(500);
            Process.killProcess(Process.myPid());
        }

        @Override public void surfaceCreated(SurfaceHolder surface) {
            Native.setSurface(surface.getSurface());
            if (!bootStarted && !ending) {
                bootStarted = true;
                new Thread(() -> { try { startHost(); } catch (IOException | RuntimeException e) { fail(e); } }, "capture-boot").start();
            }
        }
        @Override public void surfaceChanged(SurfaceHolder surface, int format, int w, int h) { Native.setSurface(surface.getSurface()); }
        @Override public void surfaceDestroyed(SurfaceHolder surface) { Native.setSurface(null); }

        private void startHost() throws IOException {
            String id = job.titleId();
            List<String> env = new ArrayList<>();
            GpuDriver.embeddedEnv(this, id, env);
            env.add("DM_VK_HOOKDIR=" + EmbeddedHooks.directory(this));
            Map<String,String> facts = Readiness.merge(Native.readiness(env.toArray(new String[0])), ReadinessActivity.ramGib(this), Build.VERSION.SDK_INT);
            List<Readiness.Check> checks = GameActivity.startupChecks(Profile.of(id), facts);
            if (!Readiness.of(checks, Readiness.Status.FAIL).isEmpty()) throw new IOException(Readiness.summary(id, facts, checks));
            // Recheck here, not when foreground access was requested: the selected storage volume may have changed since then.
            Pack pack = EmbeddedGame.checkedPack(this, job.pack(), job.dump(), id, job.version(), EmbeddedGame.checkJob(this, job));
            try (InputStream tools = getAssets().open("pack/tools.zip")) {
                RuntimeShaderMap.requireCaptureBootstrap(tools, id, job.version(), pack.library());
            }
            String romfs = pack.romfsPath(job.dump());
            if (romfs == null) throw new IOException("The exact capture build has no mounted RomFS.");
            File temp = new File(attempt, "temp"), root = new File(attempt, "root"), aoc = new File(attempt, "aoc");
            for (File dir : List.of(temp, root, aoc)) Files.createDirectory(dir.toPath());
            ShaderCapture.save(this);
            List<String> skipped = new ArrayList<>();
            Map<String,String> mounts = pack.aocLinks(job.dump(), skipped);
            if (!skipped.isEmpty()) throw new IOException("Cannot mount the selected capture add-ons: " + skipped);
            for (var link : mounts.entrySet()) Files.createSymbolicLink(new File(aoc, link.getKey()).toPath(), new File(link.getValue()).toPath());
            env.addAll(List.of("DM_ROMFS=" + romfs, "DM_TEMP=" + temp, "TMPDIR=" + temp, "DM_ROOT=" + root,
                    "DM_AOC_DIR=" + aoc, "HOME=" + attempt));
            env.addAll(GenericProfile.envLines(this, id)); // only the exact packaged profile, never a player override
            try (InputStream font = getAssets().open(GameFonts.ASSET)) {
                File fonts = new File(attempt, "fonts");
                GameFonts.place(fonts, GameFonts.STANDARD, font.readAllBytes());
                env.add(GameFonts.envLine(fonts));
            }
            ShaderCapture.environment(this, env);
            if (ending || EmbeddedGame.cancelled(job)) throw new IOException("Graphics setup cancelled.");
            Files.createFile(new File(attempt, HOST).toPath());
            int rc = Native.start(new String[] {"nxhost", job.pack().getPath()}, env.toArray(new String[0]), new File(attempt, "host.log").getPath(), attempt.getPath());
            if (rc != 0) throw new IOException("The native capture host could not start (" + rc + ").");
        }

        private void fail(Throwable error) {
            recordError(attempt, error);
            ending = true;
            runOnUiThread(this::finishAndRemoveTask);
        }

        @Override public void onBackPressed() {
            try {
                if (attempt != null && attempt.getName().equals(token(attempt.getParentFile())) && EmbeddedGame.alive(job))
                    EmbeddedGame.cancelPreparation(this, job.file.getPath());
            } catch (IOException e) { recordError(attempt, e); }
            ending = true;
            finishAndRemoveTask();
        }

        @Override protected void onDestroy() {
            ending = true;
            super.onDestroy();
            if (Application.getProcessName().equals(getPackageName() + ":peanuts_capture")) Process.killProcess(Process.myPid());
        }
    }
}
