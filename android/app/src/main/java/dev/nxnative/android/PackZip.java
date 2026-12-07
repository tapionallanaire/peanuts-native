package dev.nxnative.android;

import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.nio.channels.FileChannel;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.LinkOption;
import java.nio.file.StandardCopyOption;
import java.nio.file.StandardOpenOption;
import java.util.ArrayList;
import java.util.Enumeration;
import java.util.List;
import java.util.Locale;
import java.util.TreeMap;
import java.util.zip.CRC32;
import java.util.zip.ZipEntry;
import java.util.zip.ZipFile;
import java.util.zip.ZipOutputStream;

/**
 * A game's Export pack… and Import pack… (its Manage sheet, PackUi). No Android classes: the JVM test (PackZipJvmTest, run by
 * dm/tools/tests/test_android_packzip.py) runs it on the Mac.
 * <ul>
 * <li><b>Export</b> writes the pack folder (pack.tsv at the zip's root, the modules, shaders/…) as one zip, STORED (the library and the code do not compress, and a
 *     stored zip reads back fast), named peanuts-pack-&lt;title ID&gt;-&lt;version&gt;.zip, into &lt;name&gt;.partial first, which is read back (every entry's size and CRC
 *     against the pack's file) and only then gets its name. The pack is only read.</li>
 * <li><b>Import</b> takes such a zip (pack.tsv at its root, or in its one top folder) or a pack folder. The title in pack.tsv must be a game of this APK (Profile)
 *     and, from a game's sheet, that game's. The pack is unpacked (or copied) into &lt;packs&gt;/&lt;title ID&gt;.partial; an entry whose name would land outside it
 *     (an absolute path, "..", a backslash: zip slip) refuses the whole zip. The copy is checked: Pack.read (its format, every module's patched.bin), its code
 *     finished (Pack.unfinishedModule) and a shader library of some version in it (an older one goes through the usual restamp / shader update at Play). Only then
 *     is it swapped in (swapIn): data and directory entries are synced before publication; the old pack stays as &lt;title ID&gt;.replaced until the new name is durable.
 *     An interrupted, uncommitted swap is rolled back by recover using its .replace-pending journal.</li>
 * </ul>
 */
final class PackZip {
    static final String PARTIAL = ".partial", REPLACED = ".replaced";
    private static final String PENDING = ".replace-pending";

    @FunctionalInterface
    interface Durability { void sync(File file) throws IOException; }

    /** Real fsync, including directories on Android/Linux. Unsupported filesystems fail, never silently downgrade durability. */
    static void sync(File file) throws IOException {
        try (FileChannel channel = FileChannel.open(file.toPath(), StandardOpenOption.READ)) {
            channel.force(true);
        } catch (UnsupportedOperationException e) {
            throw new IOException("Native storage cannot durably sync " + file, e);
        }
    }

    static void directory(File dir) throws IOException {
        if (dir.isDirectory()) return;
        File parent = dir.getAbsoluteFile().getParentFile();
        if (parent == null) throw new IOException("cannot create " + dir);
        directory(parent);
        if (!dir.mkdir() && !dir.isDirectory()) throw new IOException("cannot create " + dir);
        sync(parent);
    }

    static void writeSynced(File file, byte[] bytes) throws IOException {
        writeSynced(file, bytes, PackZip::sync);
    }

    private static void writeSynced(File file, byte[] bytes, Durability durability) throws IOException {
        File parent = file.getAbsoluteFile().getParentFile();
        directory(parent);
        File tmp = new File(parent, file.getName() + ".tmp");
        try (FileOutputStream out = new FileOutputStream(tmp)) {
            out.write(bytes);
            out.getFD().sync();
        }
        Files.move(tmp.toPath(), file.toPath(), StandardCopyOption.ATOMIC_MOVE, StandardCopyOption.REPLACE_EXISTING);
        durability.sync(parent);
    }

    /** Probe this mounted volume before exporting inputs or compiling, not after a long build. */
    static void checkDurability(File volume) throws IOException {
        File probe = null, renamed = null;
        try {
            sync(volume);
            probe = Files.createTempDirectory(volume.toPath(), ".native-durability-").toFile();
            writeSynced(new File(probe, "probe"), new byte[] {1});
            renamed = new File(probe.getPath() + ".renamed");
            Files.move(probe.toPath(), renamed.toPath(), StandardCopyOption.ATOMIC_MOVE);
            sync(volume);
            Files.delete(new File(renamed, "probe").toPath());
            Files.delete(renamed.toPath());
            sync(volume);
        } catch (IOException | UnsupportedOperationException e) {
            throw new IOException("This native-data volume cannot provide durable pack publication. Choose a volume supporting file and directory fsync and atomic renames. " + e.getMessage(), e);
        } finally {
            if (probe != null) SaveStore.deleteTree(probe);
            if (renamed != null) SaveStore.deleteTree(renamed);
        }
    }

    private PackZip() {}

    /** peanuts-pack-&lt;title ID&gt;-&lt;version&gt;.zip */
    static String exportName(Pack p) { return "peanuts-pack-" + p.titleId + "-" + p.version.replaceAll("[^0-9A-Za-z._-]", "_") + ".zip"; }

    /** Every file under a folder by its relative path ("/" between names), sorted; a link or anything but files and folders is refused */
    static TreeMap<String, File> files(File dir) throws IOException {
        TreeMap<String, File> out = new TreeMap<>();
        files(dir, "", out);
        return out;
    }

    private static void files(File dir, String rel, TreeMap<String, File> out) throws IOException {
        String[] names = dir.list();
        if (names == null) throw new IOException("cannot list " + dir);
        for (String n : names) {
            File f = new File(dir, n);
            String r = rel.isEmpty() ? n : rel + "/" + n;
            if (Files.isSymbolicLink(f.toPath())) throw new IOException(r + " is a link: a pack holds files and folders only");
            if (Files.isDirectory(f.toPath(), LinkOption.NOFOLLOW_LINKS)) files(f, r, out);
            else if (Files.isRegularFile(f.toPath(), LinkOption.NOFOLLOW_LINKS)) out.put(r, f);
            else throw new IOException(r + " is neither a file nor a folder");
        }
    }

    private static long crc(File f) throws IOException {
        CRC32 c = new CRC32();
        try (InputStream in = new FileInputStream(f)) {
            byte[] b = new byte[1 << 16];
            int n;
            while ((n = in.read(b)) > 0) c.update(b, 0, n);
        }
        return c.getValue();
    }

    /** A name in dir not taken yet: name, else name-2.zip, name-3.zip… */
    static File freeFile(File dir, String name) {
        File f = new File(dir, name);
        String base = name.endsWith(".zip") ? name.substring(0, name.length() - 4) : name;
        for (int k = 2; f.exists() || new File(f.getPath() + PARTIAL).exists(); k++) f = new File(dir, base + "-" + k + ".zip");
        return f;
    }

    /** Exports the pack folder as a stored zip into outDir (see the class comment); returns the zip */
    static File export(File packDir, File outDir) throws IOException {
        Pack p = Pack.read(packDir);
        if (SaveStore.inside(outDir, packDir)) throw new IOException("the zip cannot go inside the pack folder " + packDir);
        if (!outDir.isDirectory() && !outDir.mkdirs()) throw new IOException("cannot create " + outDir);
        TreeMap<String, File> fl = files(packDir);
        File zip = freeFile(outDir, exportName(p)), tmp = new File(zip.getPath() + PARTIAL);
        TreeMap<String, long[]> want = new TreeMap<>();
        try {
            try (FileOutputStream fo = new FileOutputStream(tmp); ZipOutputStream z = new ZipOutputStream(fo)) {
                z.setMethod(ZipOutputStream.STORED);
                byte[] b = new byte[1 << 16];
                for (java.util.Map.Entry<String, File> e : fl.entrySet()) {
                    File f = e.getValue();
                    long size = f.length(), c = crc(f);
                    ZipEntry ze = new ZipEntry(e.getKey());
                    ze.setMethod(ZipEntry.STORED);
                    ze.setSize(size);
                    ze.setCompressedSize(size);
                    ze.setCrc(c);
                    ze.setTime(f.lastModified());
                    z.putNextEntry(ze);
                    long n = 0;
                    try (InputStream in = new FileInputStream(f)) {
                        int k;
                        while ((k = in.read(b)) > 0) { z.write(b, 0, k); n += k; }
                    }
                    if (n != size) throw new IOException(e.getKey() + " changed while it was written");   // ZipOutputStream checks the CRC too
                    z.closeEntry();
                    want.put(e.getKey(), new long[] {size, c});
                }
                z.finish();
                fo.getFD().sync();
            }
            // read back: the same entries, sizes and CRCs as the pack's files
            try (ZipFile zf = new ZipFile(tmp)) {
                int count = 0;
                for (Enumeration<? extends ZipEntry> en = zf.entries(); en.hasMoreElements(); ) {
                    ZipEntry ze = en.nextElement();
                    long[] w = want.get(ze.getName());
                    if (w == null || w[0] != ze.getSize() || w[1] != ze.getCrc()) throw new IOException("the zip does not match the pack at " + ze.getName());
                    count++;
                }
                if (count != want.size()) throw new IOException("the zip has " + count + " files, the pack " + want.size());
            }
            if (!tmp.renameTo(zip)) throw new IOException("cannot name the zip " + zip);
        } finally {
            if (tmp.exists()) tmp.delete();
        }
        return zip;
    }

    /** A zip entry's name as a path inside the pack (the top folder stripped when the zip has one); null for the top folder itself. Refuses zip slip */
    static String safeName(String name, String prefix) throws IOException {
        if (name.indexOf('\\') >= 0 || name.startsWith("/") || name.indexOf('\0') >= 0 || name.matches("^[A-Za-z]:.*"))
            throw new IOException("the zip has an entry outside the pack (" + name + "): it is not imported");
        for (String s : name.split("/", -1))
            if (s.equals("..") || s.equals(".")) throw new IOException("the zip has an entry outside the pack (" + name + "): it is not imported");
        if (!prefix.isEmpty()) {
            if (!name.startsWith(prefix)) throw new IOException("the zip has files beside its top folder (" + name + ")");
            name = name.substring(prefix.length());
        }
        while (name.endsWith("/")) name = name.substring(0, name.length() - 1);
        return name.isEmpty() ? null : name;
    }

    /** "" when pack.tsv is at the zip's root, "&lt;folder&gt;/" when it is in its one top folder; IOException when the zip has no pack.tsv there */
    static String prefix(ZipFile zf) throws IOException {
        if (zf.getEntry("pack.tsv") != null) return "";
        String top = null;
        for (Enumeration<? extends ZipEntry> en = zf.entries(); en.hasMoreElements(); ) {
            String n = en.nextElement().getName();
            int s = n.indexOf('/');
            String t = s < 0 ? null : n.substring(0, s + 1);
            if (t == null || top != null && !top.equals(t)) throw new IOException("the zip has no pack.tsv at its root");
            top = t;
        }
        if (top == null || zf.getEntry(top + "pack.tsv") == null) throw new IOException("the zip has no pack.tsv (it is not a pack made by Export pack…)");
        return top;
    }

    /** The title ID pack.tsv names (upper case), of a zip or a pack folder */
    static String titleOf(File source) throws IOException {
        byte[] tsv;
        if (source.isDirectory()) {
            File f = new File(source, "pack.tsv");
            if (!f.isFile()) throw new IOException(source + " has no pack.tsv: not a pack folder");
            tsv = Files.readAllBytes(f.toPath());
        } else {
            try (ZipFile zf = new ZipFile(source)) {
                ZipEntry e = zf.getEntry(prefix(zf) + "pack.tsv");
                try (InputStream in = zf.getInputStream(e)) { tsv = Streams.readAll(in); }   // PEANUTS: Android 12 (Streams: the same call from API 33)
            } catch (java.util.zip.ZipException e) {
                throw new IOException(source.getName() + " is not a zip file (" + e.getMessage() + ")");
            }
        }
        for (String l : new String(tsv, StandardCharsets.UTF_8).split("\n")) {
            if (l.startsWith("title_id\t")) return l.substring(9).trim().toUpperCase(Locale.ROOT);
        }
        throw new IOException("pack.tsv has no title_id");
    }

    /** Unpacks a zip into to (which must not exist), every entry checked by safeName */
    static void extract(File zip, File to) throws IOException {
        try (ZipFile zf = new ZipFile(zip)) {
            String prefix = prefix(zf);
            List<ZipEntry> all = new ArrayList<>();
            for (Enumeration<? extends ZipEntry> en = zf.entries(); en.hasMoreElements(); ) all.add(en.nextElement());
            for (ZipEntry e : all) safeName(e.getName(), prefix);   // the whole zip first: nothing is written from a zip with one bad name
            if (!to.mkdirs()) throw new IOException("cannot create " + to);
            String root = to.getCanonicalPath() + File.separator;
            byte[] b = new byte[1 << 16];
            for (ZipEntry e : all) {
                String n = safeName(e.getName(), prefix);
                if (n == null) continue;
                File f = new File(to, n);
                if (!f.getCanonicalPath().startsWith(root)) throw new IOException("the zip has an entry outside the pack (" + e.getName() + "): it is not imported");
                if (e.isDirectory()) { if (!f.isDirectory() && !f.mkdirs()) throw new IOException("cannot create " + f); continue; }
                File parent = f.getParentFile();
                if (!parent.isDirectory() && !parent.mkdirs()) throw new IOException("cannot create " + parent);
                if (f.exists()) throw new IOException("the zip has " + n + " twice");
                try (InputStream in = zf.getInputStream(e); OutputStream out = new FileOutputStream(f)) {   // ZipFile checks each entry's CRC as it reads
                    int k;
                    while ((k = in.read(b)) > 0) out.write(b, 0, k);
                    ((FileOutputStream) out).getFD().sync();
                }
            }
        } catch (java.util.zip.ZipException e) {
            throw new IOException(zip.getName() + " is not a whole zip file (" + e.getMessage() + ")");
        }
    }

    /**
     * Unpacks or copies a pack (a zip or a pack folder) into &lt;packs&gt;/&lt;title ID&gt;.partial and checks it (see the class comment). want: the title it must be,
     * null for any game of this APK. Returns the checked pack (its dir the .partial folder); nothing is left behind when it throws
     */
    static Pack stage(File source, File packs, String want) throws IOException {
        String id = titleOf(source);
        if (!id.matches("[0-9A-F]{16}")) throw new IOException("pack.tsv names the title " + id + ", not a title ID");
        String why = Profile.missing(id, null);
        if (why != null) throw new IOException(why);
        if (want != null && !want.equals(id)) throw new IOException("that pack is for " + id + ", not " + want);
        File target = new File(packs, id), part = new File(packs, id + PARTIAL);
        if (SaveStore.inside(source, packs) || SaveStore.inside(packs, source)) throw new IOException(source + " is the app's own pack folder (or holds it): nothing to import");
        directory(packs);
        recoverChecked(target); // recover before a new import can reuse the interrupted transaction's staging name
        if (part.exists()) SaveStore.deleteTree(part);   // an import that stopped: only this code writes there
        if (part.exists()) throw new IOException("cannot clear " + part);
        try {
            if (source.isDirectory()) {
                if (!part.mkdirs()) throw new IOException("cannot create " + part);
                for (java.util.Map.Entry<String, File> e : files(source).entrySet()) {
                    File f = new File(part, e.getKey());
                    if (!f.getParentFile().isDirectory() && !f.getParentFile().mkdirs()) throw new IOException("cannot create " + f.getParentFile());
                    SaveStore.copyTree(e.getValue(), f);
                }
            } else extract(source, part);
            Pack p = Pack.read(part);
            if (!p.titleId.equals(id)) throw new IOException("pack.tsv names " + p.titleId);
            if (p.simulated) throw new IOException("that pack is a placeholder of the simulated engine, not a pack to play");
            String m = p.unfinishedModule();
            if (m != null) throw new IOException("the pack's code is unfinished (" + m + " has no .android.key): prepare it again where it was made");
            if (Pack.guestVulkan(id)) {
                String problem = Pack.libraryProblem(part, id);
                if (problem != null) throw new IOException(problem);
            } else if (Pack.libraryOf(part) == null && Pack.libraryVersions(part).isEmpty()) throw new IOException("the pack has no shader library (shaders/v-<version>/dmsh_vk.lib)");
            return p;
        } catch (IOException | RuntimeException e) {
            SaveStore.deleteTree(part);
            throw e instanceof IOException ? (IOException) e : new IOException(e.getMessage(), e);
        }
    }

    private static void syncTree(File dir, Durability durability) throws IOException {
        File[] children = dir.listFiles();
        if (children == null) throw new IOException("cannot list " + dir);
        for (File child : children) {
            if (Files.isSymbolicLink(child.toPath())) throw new IOException("a pack cannot contain links: " + child);
            if (child.isDirectory()) syncTree(child, durability);
            else if (child.isFile()) durability.sync(child);
            else throw new IOException("a pack holds files and directories only: " + child);
        }
        durability.sync(dir);
    }

    /** Durable checked replacement, sharing the importer's existing .replaced recovery path. */
    static void swapIn(File part, File target) throws IOException { swapIn(part, target, PackZip::sync); }

    static void swapIn(File part, File target, Durability durability) throws IOException {
        File parent = target.getAbsoluteFile().getParentFile();
        if (!part.getAbsoluteFile().getParentFile().equals(parent) || !part.getName().endsWith(PARTIAL))
            throw new IOException("a replacement must be a .partial generation beside its target");
        File old = new File(target.getPath() + REPLACED), pending = new File(target.getPath() + PENDING);
        recoverChecked(target, durability);
        syncTree(part, durability);             // includes the embedded index and every shader/code file
        durability.sync(parent);               // retain the staging name as well as its contents
        durability.sync(parent.getParentFile()); // persist a newly created packs directory as well
        if (old.exists()) {
            syncTree(target, durability);       // a previous commit left only its cleanup behind
            durability.sync(parent);
            SaveStore.deleteTree(old);
            if (old.exists()) throw new IOException("cannot retire the previous pack " + old);
            durability.sync(parent);
        }
        boolean replacing = target.exists();
        writeSynced(pending, (part.getName() + "\n" + (replacing ? "replace" : "create")).getBytes(StandardCharsets.UTF_8), durability);
        try {
            if (replacing) {
                Files.move(target.toPath(), old.toPath(), StandardCopyOption.ATOMIC_MOVE);
                durability.sync(parent);
            }
            Files.move(part.toPath(), target.toPath(), StandardCopyOption.ATOMIC_MOVE);
            durability.sync(parent);           // old data is still intact until the new name is durable
            Files.delete(pending.toPath());
            durability.sync(parent);           // durable journal removal commits the replacement
        } catch (IOException | RuntimeException failure) {
            try { rollback(part, target, old, pending, replacing, durability); }
            catch (IOException | RuntimeException recovery) { failure.addSuppressed(recovery); }
            throw failure;
        }
        SaveStore.deleteTree(old);              // cleanup is not part of the commit; an interrupted delete is harmless
    }

    private static void rollback(File part, File target, File old, File pending, boolean replacing, Durability durability) throws IOException {
        File parent = target.getAbsoluteFile().getParentFile();
        if (old.exists()) {
            if (target.exists()) {
                if (part.exists()) throw new IOException("cannot restore the previous pack without overwriting " + part);
                Files.move(target.toPath(), part.toPath(), StandardCopyOption.ATOMIC_MOVE);
            }
            Files.move(old.toPath(), target.toPath(), StandardCopyOption.ATOMIC_MOVE);
        } else if (!replacing && !part.exists() && target.exists()) {
            Files.move(target.toPath(), part.toPath(), StandardCopyOption.ATOMIC_MOVE);
        }
        durability.sync(parent); // restore the old name even if another fsync fails; keep its journal until this succeeds
        Files.deleteIfExists(pending.toPath());
        durability.sync(parent);
    }

    static void recoverChecked(File target) throws IOException { recoverChecked(target, PackZip::sync); }

    private static void recoverChecked(File target, Durability durability) throws IOException {
        File old = new File(target.getPath() + REPLACED), pending = new File(target.getPath() + PENDING);
        if (pending.exists()) {
            if (!pending.isFile() || pending.length() > 255) throw new IOException("invalid pack publication journal " + pending);
            String[] record = new String(Files.readAllBytes(pending.toPath()), StandardCharsets.UTF_8).split("\n", -1);
            if (record.length != 2 || !record[0].matches("[0-9A-Za-z._-]+") || !record[0].endsWith(PARTIAL)
                    || record[0].equals(target.getName()) || !("replace".equals(record[1]) || "create".equals(record[1])))
                throw new IOException("invalid staging generation in " + pending);
            rollback(new File(target.getAbsoluteFile().getParentFile(), record[0]), target, old, pending, "replace".equals(record[1]), durability);
        } else if (!target.exists() && old.isDirectory()) {
            Files.move(old.toPath(), target.toPath(), StandardCopyOption.ATOMIC_MOVE);
            durability.sync(target.getAbsoluteFile().getParentFile());
        }
    }

    /** Standalone callers keep their API; recovery errors are no longer mistaken for success. */
    static void recover(File target) {
        try { recoverChecked(target); }
        catch (IOException e) { throw new java.io.UncheckedIOException(e); }
    }
}
