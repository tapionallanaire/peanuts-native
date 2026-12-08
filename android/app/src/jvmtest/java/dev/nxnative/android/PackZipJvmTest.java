package dev.nxnative.android;

import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.util.Map;
import java.util.zip.ZipEntry;
import java.util.zip.ZipFile;
import java.util.zip.ZipOutputStream;

/**
 * PackZip (Export pack… / Import pack…) on the JVM: run by dm/tools/tests/test_android_packzip.py, which compiles this with PackZip, Pack, Nup, Profile, ShaderLibs,
 * SaveStore and a stub BuildConfig (chain "c0ffee", profile 040074A01BF12000). {@code <scratch folder>}: every case; prints "ok <n>" and exits 0, or the first
 * failure and exits 1.
 */
public final class PackZipJvmTest {
    private static int n;
    static final String ID = "040074A01BF12000";

    static void check(boolean ok, String what) {
        if (!ok) throw new AssertionError(what);
        n++;
    }

    static void write(File f, String s) throws IOException {
        f.getParentFile().mkdirs();
        Files.write(f.toPath(), s.getBytes(StandardCharsets.UTF_8));
    }

    static String read(File f) throws IOException { return new String(Files.readAllBytes(f.toPath()), StandardCharsets.UTF_8); }

    /** A pack folder like pack_android.py's: pack.tsv, a finished module, a library of this APK's version (or of lib) */
    static File pack(File dir, String id, String lib, String tag) throws IOException {
        write(new File(dir, "pack.tsv"), "format\t1\ntarget\tandroid\ntitle_id\t" + id + "\nname\tDonkey Kong Bananza\nversion\t458752\nromfs\tupdates/458752/romfs\n"
                + "modules\tmain\nshaders\tshaders\n");
        write(new File(dir, "main.patched.bin"), "code " + tag);
        write(new File(dir, "main.android.key"), "key");
        write(new File(dir, "shaders/v-" + lib + "/dmsh_vk.lib"), "library " + tag);
        write(new File(dir, "shaders/v-" + lib + "/inputs.tsv"), "inputs\tabcdef012345\n");
        return dir;
    }

    interface Io { void run() throws IOException; }

    static String error(Io r) {
        try { r.run(); return null; } catch (IOException e) { return e.getMessage(); }
    }

    static void zip(File f, Map<String, String> entries) throws IOException {
        try (ZipOutputStream z = new ZipOutputStream(new FileOutputStream(f))) {
            for (Map.Entry<String, String> e : entries.entrySet()) {
                z.putNextEntry(new ZipEntry(e.getKey()));
                z.write(e.getValue().getBytes(StandardCharsets.UTF_8));
                z.closeEntry();
            }
        }
    }

    public static void main(String[] args) throws Exception {
        if ("--lease-probe".equals(args[0])) {
            try (java.nio.channels.FileChannel channel = java.nio.channels.FileChannel.open(new File(args[1]).toPath(), java.nio.file.StandardOpenOption.WRITE);
                 java.nio.channels.FileLock lock = channel.tryLock()) {
                if (lock == null) System.exit(3);
            }
            return;
        }
        File t = new File(args[0]);
        roundTrip(new File(t, "round"));
        slip(new File(t, "slip"));
        wrongTitle(new File(t, "title"));
        damaged(new File(t, "damaged"));
        swap(new File(t, "swap"));
        durableSwap(new File(t, "durable"));
        privateCancellation(new File(t, "control"));
        compiledFiles(new File(t, "compiled"));
        preJobInputs(new File(t, "prejob-input"));
        System.out.println("ok " + n);
    }

    static boolean externalIdle(File worker) throws Exception {
        String java = new File(System.getProperty("java.home"), "bin/java").getPath();
        Process child = new ProcessBuilder(java, "-cp", System.getProperty("java.class.path"), PackZipJvmTest.class.getName(),
                "--lease-probe", worker.getPath()).inheritIO().start();
        int exit = child.waitFor();
        check(exit == 0 || exit == 3, "the independent JVM lease probe executes successfully");
        return exit == 0;
    }

    static void roundTrip(File t) throws Exception {
        File src = pack(new File(t, "src/android-pack"), ID, "c0ffee", "a"), out = new File(t, "out"), packs = new File(t, "app/packs");
        File z = PackZip.export(src, out);
        check(z.getName().equals("peanuts-pack-" + ID + "-458752.zip"), "the zip's name: " + z.getName());
        check(!new File(z.getPath() + ".partial").exists(), "no .partial left");
        try (ZipFile zf = new ZipFile(z)) {
            check(zf.getEntry("pack.tsv") != null && zf.getEntry("shaders/v-c0ffee/dmsh_vk.lib") != null, "pack.tsv at the root, the library under shaders/");
            for (java.util.Enumeration<? extends ZipEntry> e = zf.entries(); e.hasMoreElements(); ) check(e.nextElement().getMethod() == ZipEntry.STORED, "every entry stored");
        }
        File z2 = PackZip.export(src, out);
        check(z2.getName().equals("peanuts-pack-" + ID + "-458752-2.zip") && z.isFile(), "a second export gets a new name, the first stays");
        Pack p = PackZip.stage(z, packs, ID);
        check(p.dir.equals(new File(packs, ID + ".partial")) && p.titleId.equals(ID), "staged into <id>.partial");
        File target = new File(packs, ID);
        PackZip.swapIn(p.dir, target);
        check(SaveStore.scan(target).diff(SaveStore.scan(src)) == null, "the imported pack is the exported one, file by file");
        check(!new File(packs, ID + ".partial").exists() && !new File(packs, ID + ".replaced").exists(), "nothing left beside it");
        check(Pack.read(target).library() != null, "its library is this APK's");
        // a folder import replaces it; the old one stays until the new one checks out
        File src2 = pack(new File(t, "src2"), ID, "c0ffee", "b");
        String e = error(() -> PackZip.stage(new File(t, "src2-missing"), packs, ID));
        check(e != null && read(new File(target, "main.patched.bin")).equals("code a"), "a missing source changes nothing");
        Pack p2 = PackZip.stage(src2, packs, null);
        check(read(new File(target, "main.patched.bin")).equals("code a"), "staging keeps the current pack");
        PackZip.swapIn(p2.dir, target);
        check(read(new File(target, "main.patched.bin")).equals("code b"), "the folder's pack is in");
        check(read(new File(src2, "main.patched.bin")).equals("code b"), "the source folder is only read");
        // an older library is taken (the restamp / shader update at Play makes this APK's)
        File old = pack(new File(t, "older"), ID, "0123456789ab", "c");
        Pack p3 = PackZip.stage(old, packs, ID);
        check(Pack.libraryOf(p3.dir) == null && Pack.libraryVersions(p3.dir).contains("0123456789ab"), "a pack with an older library stages");
        SaveStore.deleteTree(p3.dir);
        check(error(() -> PackZip.stage(target, packs, ID)) != null, "the app's own pack is not imported onto itself");
    }

    static void slip(File t) throws Exception {
        File packs = new File(t, "app/packs");
        String tsv = read(new File(pack(new File(t, "tpl"), ID, "c0ffee", "a"), "pack.tsv"));
        for (String bad : new String[] {"../evil.bin", "shaders/../../evil.bin", "/abs/evil.bin", "a\\..\\evil.bin", "C:/evil.bin"}) {
            File z = new File(t, "slip.zip");
            Map<String, String> m = new java.util.LinkedHashMap<>();
            m.put("pack.tsv", tsv);
            m.put("main.patched.bin", "code");
            m.put("main.android.key", "k");
            m.put("shaders/v-c0ffee/dmsh_vk.lib", "lib");
            m.put(bad, "evil");
            zip(z, m);
            String e = error(() -> PackZip.stage(z, packs, ID));
            check(e != null && e.contains("outside the pack"), bad + " refused: " + e);
            check(!new File(t, "evil.bin").exists() && !new File(t, "app/evil.bin").exists() && !new File("/abs/evil.bin").exists(), bad + ": nothing written outside");
            check(!new File(packs, ID + ".partial").exists() && !new File(packs, ID).exists(), bad + ": nothing staged");
        }
        // a zip with one top folder is taken
        File z = new File(t, "top.zip");
        Map<String, String> m = new java.util.LinkedHashMap<>();
        m.put("android-pack/pack.tsv", tsv);
        m.put("android-pack/main.patched.bin", "code");
        m.put("android-pack/main.android.key", "k");
        m.put("android-pack/shaders/v-c0ffee/dmsh_vk.lib", "lib");
        zip(z, m);
        Pack p = PackZip.stage(z, packs, ID);
        check(new File(p.dir, "shaders/v-c0ffee/dmsh_vk.lib").isFile(), "a zip with one top folder stages without it");
        SaveStore.deleteTree(p.dir);
    }

    static void wrongTitle(File t) throws Exception {
        File packs = new File(t, "app/packs");
        File other = pack(new File(t, "other"), "0100000000010000", "c0ffee", "a");
        String e = error(() -> PackZip.stage(other, packs, null));
        check(e != null && e.contains("This app version does not include"), "a title without a profile of this APK is refused: " + e);
        File z = PackZip.export(other, new File(t, "out"));
        e = error(() -> PackZip.stage(z, packs, null));
        check(e != null && e.contains("This app version does not include"), "the same as a zip: " + e);
        File dkb = pack(new File(t, "dkb"), ID, "c0ffee", "a");
        e = error(() -> PackZip.stage(dkb, packs, "0400C3F00006E000"));
        check(e != null && e.contains("not 0400C3F00006E000"), "a pack of another game than the sheet's is refused: " + e);
        check(packs.list() == null || packs.list().length == 0, "nothing staged");
    }

    static void damaged(File t) throws Exception {
        File packs = new File(t, "app/packs");
        File src = pack(new File(t, "src"), ID, "c0ffee", "a");
        new File(src, "main.android.key").delete();
        String e = error(() -> PackZip.stage(src, packs, ID));
        check(e != null && e.contains("unfinished"), "unfinished code refused: " + e);
        new File(src, "main.android.key").createNewFile();
        SaveStore.deleteTree(new File(src, "shaders"));
        e = error(() -> PackZip.stage(src, packs, ID));
        check(e != null && e.contains("no shader library"), "no library refused: " + e);
        File junk = new File(t, "junk.zip");
        write(junk, "not a zip");
        e = error(() -> PackZip.stage(junk, packs, ID));
        check(e != null && e.contains("not a zip"), "not a zip refused: " + e);
        check(!new File(packs, ID + ".partial").exists(), "nothing staged");
    }

    static void swap(File t) throws Exception {
        File packs = new File(t, "packs"), target = new File(packs, ID);
        pack(target, ID, "c0ffee", "old");
        // a swap stopped after the old pack went aside: recover puts it back
        check(target.renameTo(new File(packs, ID + ".replaced")), "set up");
        PackZip.recover(target);
        check(read(new File(target, "main.patched.bin")).equals("code old"), "the old pack came back");
        // a stale .partial from a stopped import is cleared by the next one
        write(new File(packs, ID + ".partial/stale.bin"), "stale");
        Pack p = PackZip.stage(pack(new File(t, "new"), ID, "c0ffee", "new"), packs, ID);
        check(!new File(p.dir, "stale.bin").exists(), "the stale .partial was cleared");
        PackZip.swapIn(p.dir, target);
        check(read(new File(target, "main.patched.bin")).equals("code new") && !new File(packs, ID + ".replaced").exists(), "swapped in");
    }

    /** Losing either directory fsync must not retire the verified old pack. */
    static void durableSwap(File t) throws Exception {
        File packs = new File(t, "packs"), target = pack(new File(packs, ID), ID, "c0ffee", "old");
        File part = pack(new File(packs, ID + ".generation.partial"), ID, "c0ffee", "new");
        write(new File(part, "duet-prepared.json"), "new index");
        PackZip.checkDurability(packs);
        for (boolean journalGone : new boolean[] {false, true}) {
            boolean[] sawPublication = {false};
            String failure = error(() -> PackZip.swapIn(part, target, f -> {
                if (!sawPublication[0] && f.equals(packs) && !part.exists()
                        && new File(packs, ID + ".replaced").exists()
                        && !new File(packs, ID + ".replace-pending").exists() == journalGone) {
                    sawPublication[0] = true;
                    throw new IOException("publication fsync failed");
                }
                PackZip.sync(f);
            }));
            check(failure != null && sawPublication[0], "both publication and journal-removal sync failures are reported");
            check(read(new File(target, "main.patched.bin")).equals("code old"), "failed publication restores the old pack");
            check(read(new File(part, "duet-prepared.json")).equals("new index"), "the replacement remains available to inspect");
        }
        check(error(() -> PackZip.swapIn(part, target, f -> { throw new IOException("sync unsupported"); })) != null,
                "unsupported sync cannot be accepted as success");
        check(read(new File(target, "main.patched.bin")).equals("code old"), "unsupported sync leaves the old target untouched");
        boolean[] data = {false}, index = {false}, durableName = {false};
        PackZip.swapIn(part, target, f -> {
            PackZip.sync(f);
            if (f.equals(new File(part, "main.patched.bin"))) data[0] = true;
            if (f.equals(new File(part, "duet-prepared.json"))) index[0] = true;
            if (f.equals(packs) && !part.exists() && new File(packs, ID + ".replaced").exists()) {
                check(data[0] && index[0], "new data and index sync before publication");
                check(read(new File(new File(packs, ID + ".replaced"), "main.patched.bin")).equals("code old"),
                        "the old data survives through the new name's directory sync");
                durableName[0] = true;
            }
        });
        check(durableName[0] && read(new File(target, "duet-prepared.json")).equals("new index"), "successful publication is durable");
        check(!new File(packs, ID + ".replaced").exists(), "only the durably published replacement retires the old pack");
        // A crash after both renames but before the journal's durable removal must roll back.
        File interrupted = pack(new File(packs, ID + ".interrupted.partial"), ID, "c0ffee", "interrupted");
        write(new File(packs, ID + ".replace-pending"), interrupted.getName() + "\nreplace");
        check(target.renameTo(new File(packs, ID + ".replaced")) && interrupted.renameTo(target), "set up interrupted replacement");
        PackZip.recoverChecked(target);
        check(read(new File(target, "main.patched.bin")).equals("code new"), "recovery restores the previous committed pack");
        check(read(new File(interrupted, "main.patched.bin")).equals("code interrupted"), "recovery retains the uncommitted generation");
        // A stopped import's staging folder may be cleaned before recovery; that must never hide the old target.
        write(new File(packs, ID + ".replace-pending"), interrupted.getName() + "\nreplace");
        SaveStore.deleteTree(interrupted);
        PackZip.recoverChecked(target);
        check(read(new File(target, "main.patched.bin")).equals("code new"), "a missing uncommitted stage cannot displace the old target");
    }

    /** Private cancellation and the actual OS lease work after the entire data volume disappears. */
    static void privateCancellation(File t) throws Exception {
        File volume = new File(t, "card"), privateRoot = new File(t, "private");
        File job = new File(volume, "jobs/00000000-0000-0000-0000-000000000001/ondevice/job.json");
        write(job, "owned job");
        PrepareControl control = PrepareControl.owned(privateRoot, volume, job);
        control.remember("owned job");
        check(!control.alive() && !control.workerFile().exists(), "an idle status query never creates a worker lease");
        try (java.nio.channels.FileChannel channel = control.workerChannel();
             java.nio.channels.FileLock ignored = channel.lock(0, 1, false)) {
            SaveStore.deleteTree(volume);
            check(control.cancel(), "removing the card cannot prevent durable cancellation");
            check(control.alive(), "cancellation cannot acknowledge a worker holding its real lease");
            check(error(control::beginPublication) != null, "a cancelled generation cannot publish later");
        }
        try (java.nio.channels.FileChannel channel = java.nio.channels.FileChannel.open(control.workerFile().toPath(),
                     java.nio.file.StandardOpenOption.READ, java.nio.file.StandardOpenOption.WRITE);
             java.nio.channels.FileLock ignored = channel.lock(1, 1, true)) {
            check(control.alive(), "a compiler-only byte-one lease still prevents cancellation acknowledgement after Java stops");
            check(control.tryIdle() == null, "maintenance cannot acquire data held only by a compiler descendant");
        }
        PrepareControl reopened = PrepareControl.owned(privateRoot, volume, job);
        check(reopened.cancelled() && !reopened.alive(), "private cancellation and stopped-worker acknowledgement survive reopening");
        check(reopened.identity().equals("owned job"), "owned identity is recoverable without any data-volume read");
        check(error(() -> PrepareControl.owned(privateRoot, volume, new File(t, "foreign/jobs/job.json"))) != null,
                "a foreign job cannot acquire this generation's controls");
        check(error(() -> PrepareControl.owned(privateRoot, volume,
                new File(volume, "jobs/00000000-0000-0000-0000-000000000001/ondevice/../../other/job.json"))) != null,
                "a path outside the exact owned generation cannot acquire its controls");
        PrepareControl committed = new PrepareControl(new File(t, "private/other-generation"));
        committed.remember("another owned job");
        File retained = pack(new File(t, "retained/" + ID), ID, "c0ffee", "kept");
        check(!committed.artifactAllowed(), "an unpublished generation never authorizes a retained artifact");
        committed.beginPublication();
        check(!committed.cancel() && committed.cancelled() && committed.artifactAllowed(),
                "late cancellation durably revokes the old result but retains admission for a new explicit launch");
        PrepareControl later = new PrepareControl(new File(t, "private/other-generation"));
        check(later.cancelled() && later.artifactAllowed() && read(new File(retained, "main.patched.bin")).equals("code kept"),
                "a later explicit launch can validate the unchanged retained pack without reviving old result consent");
        check(reopened.cancelled(), "one generation's publication cannot change another generation's cancellation");
        try (PrepareControl.IdleLease idle = reopened.tryIdle()) {
            check(idle != null && reopened.alive(), "maintenance holds every worker and inherited compiler lease byte");
            check(reopened.tryIdle() == null, "a second maintenance owner cannot race deletion");
        }
        File queued = new File(t, "deleted-job/ondevice/job.json");
        committed.saveJob(queued, "completed".getBytes(StandardCharsets.UTF_8));
        SaveStore.deleteTree(queued.getParentFile().getParentFile());
        committed.retire();
        check(committed.cancelled() && committed.publicationStarted(), "retiring a published generation preserves its durable publication identity");
        check(committed.retired() && !committed.artifactAllowed() && read(new File(retained, "main.patched.bin")).equals("code kept"),
                "retirement rejects retained-artifact admission even if a crash leaves the checked pack files intact");
        check(reopened.cancelled(), "retirement does not erase another generation's cancellation");
        check(error(() -> committed.saveJob(queued, new byte[] {1})) != null && !queued.getParentFile().exists(),
                "a queued service cannot recreate a retired generation after compiled-data deletion");
    }

    /** Real filesystem accounting and deletion never follow a link or remove a source/foreign tree. */
    static void compiledFiles(File t) throws Exception {
        File root = new File(t, "owned"), pack = new File(root, "packs/" + ID), input = new File(root, "inputs/" + ID + "/input.nup");
        File original = new File(t, "original.nup"), foreign = new File(t, "foreign/cache");
        File save = new File(t, "private/saves/progress"), driver = new File(t, "private/drivers/libvulkan.so");
        write(save, "saved");
        write(driver, "driver");
        write(original, "original");
        write(foreign, "foreign");
        write(new File(pack, "code"), "12345");
        write(input, "1234567");
        write(new File(input.getPath() + ".json"), "{}");
        File other = new File(root, "packs/0400C3F00006E000/code");
        write(other, "other");
        CompiledFiles files = new CompiledFiles(root, original.getPath());
        files.add(pack, false);
        files.add(input, true);
        files.add(new File(input.getPath() + ".json"), true);
        check(files.present() && files.bytes() == 5 && files.inputBytes() == 9, "work and retained input bytes are counted once and separately");
        files.add(pack, false);
        check(files.bytes() == 5, "repeated references do not double-count a prepared pack");
        check(error(() -> files.add(foreign, false)) != null, "a foreign compiler tree is not adopted");
        check(error(() -> files.add(save, false)) != null && error(() -> files.add(driver, false)) != null,
                "save and installed driver paths cannot enter the engine data inventory");
        CompiledFiles source = new CompiledFiles(root, new File(pack, "code").getPath());
        check(error(() -> source.add(pack, false)) != null, "an original source nested in a candidate prevents deleting that tree");
        File missing = new File(t, "absent");
        CompiledFiles zero = new CompiledFiles(missing, original.getPath());
        zero.add(new File(missing, "packs/" + ID), false);
        check(!zero.present() && zero.bytes() == 0 && !missing.exists(), "displaying zero does not create storage");
        File link = new File(pack, "foreign-link");
        Files.createSymbolicLink(link.toPath(), foreign.toPath().toAbsolutePath());
        check(error(() -> new CompiledFiles(root, original.getPath()).add(pack, false)) != null, "symlinked compiler contents are refused");
        check(error(files::delete) != null && input.exists() && new File(pack, "code").exists(), "deletion preflights every tree before touching any file");
        Files.delete(link.toPath());
        File rootLink = new File(t, "linked-owned");
        Files.createSymbolicLink(rootLink.toPath(), root.toPath().toAbsolutePath());
        check(error(() -> new CompiledFiles(rootLink, original.getPath())) != null, "a symlinked engine root cannot be adopted");
        files.delete();
        check(!pack.exists() && !input.exists() && !new File(input.getPath() + ".json").exists(), "only selected owned artifacts are deleted");
        check(read(original).equals("original") && read(foreign).equals("foreign") && read(other).equals("other"), "source, foreign compiler and other title survive");
        check(read(save).equals("saved") && read(driver).equals("driver"), "saves and the installed native driver remain unchanged");
    }

    /** Source-bound ownership precedes all bytes; no compiler job is needed to account for or remove an export. */
    static void preJobInputs(File t) throws Exception {
        String key = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa";
        File root = new File(t, "owned"), original = new File(t, "original.nsp");
        File input = new File(root, "inputs/" + ID + "/_-BU_nrgy23GXDr5th1SCfQ5hR20PQulmXM33xVGaOs/"
                + "generation-00000000-0000-0000-0000-000000000001/game.nup");
        File controlDir = new File(t, "private/native-peanuts-input-control/" + CompiledFiles.inputControlName(input));
        PrepareControl control = new PrepareControl(controlDir);
        write(original, "source");
        CompiledFiles files = new CompiledFiles(root, original.getPath());
        File[] known = files.inputFiles(input, ID, key);
        String identity = "owned input from original.nsp, title " + ID;
        try (PrepareControl.IdleLease lease = control.beginInput(identity)) {
            check(!input.getParentFile().exists() && control.identity().equals(identity), "private original-source ownership is durable before creating any export bytes");
            check(control.alive() && error(() -> control.beginInput(identity)) != null, "a live pre-job exporter excludes another producer or maintenance lease");
            check(control.tryIdle() == null, "deletion cannot acquire the live input export lease");
            check(!externalIdle(control.workerFile()), "same-process status and exclusion probes must not release the real OS export lease");
            write(input, "1234567");
            write(new File(input.getPath() + ".json"), "{}");
            for (File file : known) files.add(file, true);
            check(files.bytes() == 0 && files.inputBytes() == 9, "a completed export is accounted for before any compiler job exists");
        }
        check(externalIdle(control.workerFile()), "closing the export capability releases its OS lease to an independent process");
        File foreign = new File(input.getParentFile(), "foreign.keep");
        write(foreign, "foreign");
        PrepareControl reopened = new PrepareControl(controlDir);
        try (PrepareControl.IdleLease lease = reopened.tryIdle()) {
            check(lease != null && !new File(root, "jobs").exists(), "a process-death/reopened pre-job export is maintainable without a compiler job");
            reopened.retire();
            files.delete();
        }
        check(!input.exists() && !new File(input.getPath() + ".json").exists() && read(foreign).equals("foreign"),
                "registered complete input and sidecar are deleted without adopting the surrounding generation tree");
        check(reopened.cancelled() && reopened.identity().equals(identity), "deletion preserves the source identity and durably retires pre-job ownership");
        try (PrepareControl.IdleLease lease = reopened.beginInput(identity)) {
            check(!reopened.cancelled(), "only fresh explicit Begin reactivates the retired input owner");
            write(new File(input.getPath() + ".part"), "1234");
            write(new File(input.getPath() + ".json.part"), "{}");
        }
        check(!reopened.alive(), "stale partial filenames do not impersonate a live exporter");
        CompiledFiles partial = new CompiledFiles(root, original.getPath());
        for (File file : partial.inputFiles(input, ID, key)) partial.add(file, true);
        check(partial.inputBytes() == 6, "cancelled pre-job NUP and metadata partials have real byte accounting");
        try (PrepareControl.IdleLease lease = reopened.tryIdle()) {
            check(lease != null, "stale owned partials permit maintenance");
            reopened.retire();
            partial.delete();
        }
        check(!new File(input.getPath() + ".part").exists() && !new File(input.getPath() + ".json.part").exists()
                && read(original).equals("source") && read(foreign).equals("foreign"), "cancelled partial cleanup preserves original source and arbitrary neighboring files");
        check(error(() -> files.inputFiles(new File(root, "inputs/" + ID + "/wrong/game.nup"), ID, key)) != null,
                "input registration refuses a different content-key directory");
        CompiledFiles overlap = new CompiledFiles(root, new File(input.getPath() + ".part").getPath());
        check(error(() -> overlap.inputFiles(input, ID, key)) != null, "registration protects the original even when it aliases a future partial path");
        write(new File(input.getPath() + ".part/foreign"), "keep");
        check(error(() -> files.inputFiles(input, ID, key)) != null, "a registered partial filename can never authorize recursive deletion of a directory");
    }
}
