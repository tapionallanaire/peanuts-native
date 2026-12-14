package dev.peanuts.build;

import java.io.BufferedReader;
import java.io.File;
import java.io.IOException;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.RandomAccessFile;
import java.nio.charset.StandardCharsets;
import java.util.HashSet;
import java.util.HashMap;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.zip.ZipEntry;
import java.util.zip.ZipInputStream;

/** Reads the shipped profile without starting the packer's native engine in the launcher process. */
public final class RuntimeShaderMap {
    private RuntimeShaderMap() {}

    static boolean compilesAtRunTime(InputStream tools, String titleId) throws IOException {
        return !runtimeKeys(tools, titleId).isEmpty();
    }

    private static Set<Long> runtimeKeys(InputStream tools, String titleId) throws IOException {
        Set<Long> keys = new HashSet<>();
        String name = "dm/games/" + titleId + "/shader_map.tsv";
        String kitName = "dm/games/" + titleId + "/shader_map.tsv";   // kit format
        try (ZipInputStream zip = new ZipInputStream(tools)) {
            for (ZipEntry e; (e = zip.getNextEntry()) != null; ) {
                if (!name.equals(e.getName()) && !kitName.equals(e.getName())) continue;
                BufferedReader r = new BufferedReader(new InputStreamReader(zip, StandardCharsets.UTF_8));
                for (String line; (line = r.readLine()) != null; ) {
                    if (line.startsWith("#")) continue;
                    String[] cols = line.split("\t");
                    if (cols.length >= 5 && cols[4].startsWith("/glslc_capture/")) {
                        try { keys.add(Long.parseUnsignedLong(cols[3], 16)); }
                        catch (NumberFormatException ex) { throw new IOException("The app's list for this game is damaged. Install the app again, then tap Retry.\nInvalid run-time shader key in " + name, ex); }
                    }
                }
                return keys;
            }
        }
        throw new IOException("The app's list for this game is missing. Install the app again, then tap Retry.\n" + titleId);
    }

    /**
     * The profile's capture_keys row (game.tsv): the buttons a capture boot presses, in the host's DM_KEYS form, "" when the profile has none.
     * A capture boot starts on an empty save, and a game that then waits for a button before it compiles its shaders (Crash Team Racing Nitro-Fueled:
     * its Language Select screen) would never compile them (issue #111).
     */
    static String captureKeys(InputStream tools, String titleId) throws IOException {
        String name = "dm/games/" + titleId + "/game.tsv";
        String kitName = "dm/games/" + titleId + "/game.tsv";   // kit format
        try (ZipInputStream zip = new ZipInputStream(tools)) {
            for (ZipEntry e; (e = zip.getNextEntry()) != null; ) {
                if (!name.equals(e.getName()) && !kitName.equals(e.getName())) continue;
                BufferedReader r = new BufferedReader(new InputStreamReader(zip, StandardCharsets.UTF_8));
                for (String line; (line = r.readLine()) != null; ) {
                    String[] cols = line.split("\t");
                    if (cols.length < 2 || !cols[0].equals("capture_keys")) continue;
                    String keys = cols[1].trim();
                    // one environment line of button steps only: no touch of the env file's own syntax
                    if (!keys.matches("[A-Za-z0-9:+~*/.,-]{1,256}")) throw new IOException("The app's list for this game is damaged. Install the app again, then tap Retry.\nInvalid capture_keys in " + name);
                    return keys;
                }
                return "";
            }
        }
        return "";
    }

    // PEANUTS begin: shaders still missing after Build's capture start (issue #1764)
    /**
     * After Build's capture start and the job's second run (BuildService.stepRuntimeShaders): how many shaders to stop the build for, 0 to keep the pack. need: the count
     * missing before the capture; before: the capture files an earlier build had made; have: the files there now; left: the job's missing count after the second run;
     * runtimeLeft: the map's run-time shaders the pack still lacks.
     * Run-time shaders: kept when the folder holds at least as many files as are missing. RuntimeShaders.capture starts no game then, so a Retry could not get further;
     * the missing ones are compiled where the profile's capture_keys do not lead (ASTLIBRA Revision: 28 of its 31 in the 150 s, every time), and the host skips their draws. With
     * fewer files a Retry does start the game again (a start cut short: one of Fire Emblem: Three Houses' nine boot shaders), so the build stops.
     * Others (not made at run time: Mario Kart 8 Deluxe's 135 of another version): kept after a capture that made a difference, or whose files were there before
     */
    static int stillMissing(int need, int before, int have, int left, int runtimeLeft) {
        if (runtimeLeft > have) return runtimeLeft;
        return left > 0 && left >= need && before < need ? left : 0;
    }
    // PEANUTS end

    /** Check the pack itself: an adopted job may have lost its shaders_missing count (issue #81). Reads only the library's entry table. */
    static int missing(InputStream tools, String titleId, File library) throws IOException {
        return missingKeys(runtimeKeys(tools, titleId), titleId, library);
    }

    private static Map<String,String> shaderSets(String game) {
        Map<String,String> sets = new LinkedHashMap<>(), aliases = new LinkedHashMap<>();
        for (String line : game.split("\n")) {
            String[] c = line.trim().split("\t");
            if (c.length == 2 && c[0].equals("shader_versions"))
                for (String v : c[1].trim().split("\\s+")) if (v.matches("v[0-9]+")) sets.put(v, v);
            if (c.length == 3 && c[0].equals("shader_set_alias")) aliases.put(c[1], c[2]);
        }
        aliases.forEach((a, s) -> { if (sets.containsKey(a) && sets.containsKey(s)) sets.put(a, s); });
        return sets;
    }

    /** Canonical shader sets other than this registered version's, in declaration order. An unlisted version gets no exemptions. */
    public static List<String> otherVersions(String game, long version) {
        return otherVersions(shaderSets(game), "v" + version);
    }

    private static List<String> otherVersions(Map<String,String> sets, String version) {
        String selected = sets.get(version);
        if (selected == null) return new ArrayList<>();
        Set<String> others = new LinkedHashSet<>(sets.values());
        others.remove(selected);
        return new ArrayList<>(others);
    }

    /** Exact-version file applicability, shared with the on-device split checks. No capture or selected-set waiver. */
    public static Set<String> otherVersionKeys(String map, String game, long version) {
        return otherVersionKeys(map, game, "v" + version);
    }

    private static Set<String> otherVersionKeys(String map, String game, String version) {
        List<String> others = otherVersions(shaderSets(game), version);
        Set<String> keys = new HashSet<>(), applicable = new HashSet<>();
        if (others.isEmpty()) return keys;
        Map<String,Boolean> membership = new HashMap<>();
        for (String line : game.split("\n")) {
            if (!line.startsWith("shader_key_versions\t")) continue;
            String[] c = line.trim().split("\t");
            if (c.length < 4) continue;
            boolean belongs = false;
            for (int i = 2; i < c.length; i++) if (c[i].equals(version)) belongs = true;
            membership.put(c[1], belongs);
        }
        for (String line : map.split("\n")) {
            String[] c = line.split("\t", 6);
            if (c.length <= 4 || !c[0].endsWith(".bin")) continue;
            Boolean belongs = membership.get(c[3]);
            boolean other = belongs != null && !belongs;
            if (belongs == null) for (String v : others) {
                int at = c[4].indexOf("@" + v), end = at + v.length() + 1;
                if (c[4].startsWith("/" + v + "/") || at >= 0 && (end >= c[4].length() || !Character.isDigit(c[4].charAt(end)))) {
                    other = true; break;
                }
            }
            if (other) keys.add(c[3]); else applicable.add(c[3]);
        }
        keys.removeAll(applicable);
        return keys;
    }

    public static final class Coverage {
        public final int total, present;
        public final java.util.List<String> approvedOmissions;
        private Coverage(int total, java.util.List<String> omissions) {
            this.total = total;
            this.present = total - omissions.size();
            this.approvedOmissions = java.util.Collections.unmodifiableList(new java.util.ArrayList<>(omissions));
        }
        public String text() {
            return present + "/" + total + " native shaders"
                    + (approvedOmissions.isEmpty() ? " (complete)" : " with " + approvedOmissions.size() + " known exceptions: " + String.join(", ", approvedOmissions));
        }
    }

    /** Validate required shaders for the selected registered build; only the reviewed Hogwarts pair may fail translation. */
    public static Coverage coverage(InputStream tools, String titleId, long version, File library) throws IOException {
        return coverage(tools, titleId, version, library, false);
    }

    /** Admission only for the isolated compiler boot; never use this to admit a play session. */
    public static void requireCaptureBootstrap(InputStream tools, String titleId, long version, File library) throws IOException {
        if (!"010055D009F78000".equals(titleId) || version != 327680)
            throw new IOException("This game build has no embedded shader capture profile.");
        coverage(tools, titleId, version, library, true);
    }

    private static Coverage coverage(InputStream tools, String titleId, long version, File library, boolean captureBoot) throws IOException {
        String root = "dm/games/" + titleId + "/";
        java.util.Map<String, String> tables = new java.util.HashMap<>();
        try (ZipInputStream zip = new ZipInputStream(tools)) {
            for (ZipEntry e; (e = zip.getNextEntry()) != null; ) {
                if (!e.getName().startsWith(root)) continue;
                String name = e.getName().substring(root.length());
                if (!name.equals("shader_map.tsv") && !name.equals("game.tsv") && !name.equals("shader_optional.tsv") && !name.equals("vk_delta.tsv")) continue;
                if (tables.put(name, entryText(zip)) != null)
                    throw new IOException("Duplicate shader profile table: " + name);
            }
        }
        String map = tables.get("shader_map.tsv"), game = tables.get("game.tsv");
        if (map == null || game == null) throw new IOException("The exact-version shader profile is missing for " + titleId + ".");
        boolean registered = false;
        for (String line : game.split("\n")) {
            String[] c = line.trim().split("\t");
            if (c.length >= 4 && c[0].equals("build") && c[1].equals("v" + version)) registered = true;
        }
        if (!registered) throw new IOException("The selected shader version is not registered: " + version);
        Set<String> mayLack = otherVersionKeys(map, game, version);
        for (String line : tables.getOrDefault("shader_optional.tsv", "").split("\n"))
            if (!line.isEmpty() && !line.startsWith("#")) mayLack.add(line.split("\t", 2)[0]);
        Set<Long> keys = new HashSet<>();
        Set<Long> bootKeys = captureBoot ? new HashSet<>() : null;
        for (String line : map.split("\n")) {
            String[] c = line.split("\t");
            if (c.length < 5 || !c[0].endsWith(".bin")) continue;
            if (!c[3].matches("[0-9a-f]{16}")) throw new IOException("Invalid shader profile key: " + c[3]);
            if (!mayLack.contains(c[3])) keys.add(Long.parseUnsignedLong(c[3], 16));
            if (captureBoot && c[4].startsWith("/glslc_capture/")) bootKeys.add(Long.parseUnsignedLong(c[3], 16));
        }
        if (keys.isEmpty()) throw new IOException("The selected shader profile has no required keys.");
        Set<String> approved = new HashSet<>();
        if (titleId.equals("0100F7E00C70E000") && version == 327680) {
            approved.add("6d69c07dd8606f7e"); approved.add("d30cc1c32b57b33f");
            java.util.Map<String, String> identity = new java.util.HashMap<>();
            for (String line : game.split("\n")) {
                String[] c = line.trim().split("\t");
                if (c.length < 4 || !c[0].equals("build") || !c[1].equals("v327680")) continue;
                for (int i = 3; i < c.length; i++) {
                    String[] pair = c[i].split("=", 2);
                    if (pair.length == 2) identity.put(pair[0], pair[1]);
                }
            }
            if (identity.size() != 3 || !"0c00fc37b0610fbdb2cf73aed0cc73e7".equals(identity.get("main"))
                    || !"d0c48eef6dc2f1e7ac8b8dd5b5b03a60".equals(identity.get("subsdk0"))
                    || !"1ea0b9fe6cd6867b18e374a5d53d7950".equals(identity.get("sdk")))
                throw new IOException("The approved Hogwarts 1.0.5 module profile changed.");
            Set<String> declared = new HashSet<>(), manifestKeys = new HashSet<>();
            for (String line : tables.getOrDefault("vk_delta.tsv", "").split("\n")) {
                String[] c = line.trim().split("\t");
                if (c.length != 2 || !c[0].matches("[0-9a-f]{16}")) continue;
                if (!manifestKeys.add(c[0])) throw new IOException("Duplicate Hogwarts manifest key.");
                if (c[1].equals("-")) declared.add(c[0]);
            }
            Set<String> expected = new HashSet<>();
            for (long key : keys) expected.add(String.format(java.util.Locale.ROOT, "%016x", key));
            if (keys.size() != 65047 || !mayLack.isEmpty() || !expected.containsAll(approved)
                    || !declared.equals(approved) || !manifestKeys.equals(expected))
                throw new IOException("The approved Hogwarts 1.0.5 shader exception contract changed.");
        }
        int total = keys.size();
        missingCompleteKeys(keys, titleId, library);
        if (captureBoot) {
            if (total != 1372 || bootKeys.size() != 9 || !keys.equals(bootKeys))
                throw new IOException("Capture requires all 1363 static shaders and exactly nine missing runtime shaders.");
            for (long k : bootKeys) approved.add(String.format(java.util.Locale.ROOT, "%016x", k));
        }
        java.util.List<String> omissions = new java.util.ArrayList<>();
        for (long key : keys) omissions.add(String.format(java.util.Locale.ROOT, "%016x", key));
        java.util.Collections.sort(omissions);
        if (!approved.containsAll(omissions))
            throw new IOException("Native shader coverage is incomplete: " + omissions.size() + " required IDs missing: "
                    + omissions.subList(0, Math.min(32, omissions.size())) + " (at most 32 shown).");
        return new Coverage(total, omissions);
    }
    private static String entryText(ZipInputStream zip) throws IOException {
        InputStreamReader reader = new InputStreamReader(zip, StandardCharsets.UTF_8);
        StringBuilder text = new StringBuilder();
        char[] buffer = new char[8192];
        for (int n; (n = reader.read(buffer)) != -1; ) text.append(buffer, 0, n);
        return text.toString();
    }

    private static long u32(RandomAccessFile f) throws IOException { return Integer.toUnsignedLong(Integer.reverseBytes(f.readInt())); }

    private static void range(long off, long count, long stride, long size) throws IOException {
        if (off < 128 || off > size || count > (size - off) / stride)
            throw new IOException("The shader library contains an incomplete table or blob.");
    }

    /** dmsh_abi_vk.h: validate every entry's modules, bindings and c1 ranges, not just a nonzero module-count byte. */
    private static void missingCompleteKeys(Set<Long> keys, String titleId, File library) throws IOException {
        try (RandomAccessFile f = new RandomAccessFile(library, "r")) {
            if (f.length() < 128 || u32(f) != 0x4B56534DL || u32(f) != 1)
                throw new IOException("Invalid native shader library header.");
            byte[] game = new byte[16]; f.seek(40); f.readFully(game);
            if (!titleId.equals(new String(game, StandardCharsets.US_ASCII))) throw new IOException("The shader library belongs to another game.");
            f.seek(72);
            long ec = u32(f), eo = u32(f), bc = u32(f), bo = u32(f), mc = u32(f), mo = u32(f);
            long blob = Long.reverseBytes(f.readLong()), bytes = Long.reverseBytes(f.readLong());
            range(eo, ec, 64, f.length()); range(bo, bc, 24, f.length()); range(mo, mc, 16, f.length());
            if (bytes < 0) throw new IOException("Invalid shader blob size.");
            range(blob, bytes, 1, f.length());
            if (eo + ec * 64 > bo || bo + bc * 24 > mo || mo + mc * 16 > blob)
                throw new IOException("Overlapping shader library tables.");
            long previous = 0;
            for (long i = 0; i < ec; i++) {
                long entry = eo + i * 64;
                f.seek(entry); long key = Long.reverseBytes(f.readLong());
                if (i > 0 && Long.compareUnsigned(previous, key) >= 0) throw new IOException("Unsorted or duplicate shader library keys.");
                previous = key;
                f.seek(entry + 17); int n = f.readUnsignedByte();
                f.seek(entry + 20); long first = u32(f), bind = u32(f);
                int bindings = Short.toUnsignedInt(Short.reverseBytes(f.readShort()));
                f.seek(entry + 44); long c1 = u32(f), len = u32(f);
                f.seek(entry + 56); c1 |= u32(f) << 32;
                if (n == 0 || first > mc || n > mc - first || bind > bc || bindings > bc - bind || c1 < 0 || c1 > bytes || len > bytes - c1)
                    throw new IOException("Invalid or zero-module shader entry: " + String.format(java.util.Locale.ROOT, "%016x", key));
                int variants = 0;
                for (int m = 0; m < n; m++) {
                    f.seek(mo + (first + m) * 16);
                    long off = u32(f), size = u32(f), stored = u32(f);
                    int variant = f.readUnsignedByte(), codec = f.readUnsignedByte();
                    off |= (long) Short.toUnsignedInt(Short.reverseBytes(f.readShort())) << 32;
                    if (size < 20 || size % 4 != 0 || stored < 4 || off > bytes || stored > bytes - off
                            || codec > 1 || codec == 0 && stored != size || m == 0 && variant != 0 || variant > 4 || (variants & (1 << variant)) != 0)
                        throw new IOException("Invalid or truncated shader module.");
                    variants |= 1 << variant;
                    f.seek(blob + off);
                    if (u32(f) != (codec == 0 ? 0x07230203L : 0xFD2FB528L))
                        throw new IOException("Invalid shader module payload.");
                }
                keys.remove(key);
            }
        }
    }

    /** A first build may lack only boot-generated outputs; every file-based key must still be present. Null preserves normal failure handling. */
    public static java.util.List<String> missingRuntime(File profile, File found) throws IOException {
        Set<String> expected = new HashSet<>(), runtime = new HashSet<>(), have = new HashSet<>();
        for (File file : new File[] {profile, found}) {
            try (BufferedReader r = java.nio.file.Files.newBufferedReader(file.toPath(), StandardCharsets.UTF_8)) {
                for (String line; (line = r.readLine()) != null; ) {
                    String[] cols = line.split("\t");
                    if (cols.length < 5 || !cols[0].endsWith(".bin")) continue;
                    if (file == profile) {
                        expected.add(cols[3]);
                        if (cols[4].startsWith("/glslc_capture/")) runtime.add(cols[3]);
                    } else have.add(cols[3]);
                }
            }
        }
        if (!expected.containsAll(have)) return null;   // a changed or different build
        expected.removeAll(have);
        if (expected.isEmpty() || !runtime.containsAll(expected)) return null;
        return new java.util.ArrayList<>(new java.util.TreeSet<>(expected));
    }

    // PEANUTS begin: a profile whose shaders are all compiled by the game at run time (The Binding of Isaac: Afterbirth+, 43 GLSLC outputs at boot)
    /**
     * Whether every shader row of the profile's map (profileMap: dm/games/&lt;title ID&gt;/shader_map.tsv) is a GLSLC run-time capture (/glslc_capture/ source), and it has
     * one at least. Its game files hold no shader, so the first pass of an on-device build splits none: that pass builds an empty library and Build's capture boot
     * (RuntimeShaders) feeds the second pass (PackService.emptySplit, the shaders step; vk_android_delta.py package_keys). A map with one file-based row is not
     */
    public static boolean allRuntime(File profileMap) throws IOException {
        boolean any = false;
        try (BufferedReader r = java.nio.file.Files.newBufferedReader(profileMap.toPath(), StandardCharsets.UTF_8)) {
            for (String line; (line = r.readLine()) != null; ) {
                String[] cols = line.split("\t");
                if (cols.length < 5 || !cols[0].endsWith(".bin")) continue;
                if (!cols[4].startsWith("/glslc_capture/")) return false;
                any = true;
            }
        }
        return any;
    }
    // PEANUTS end

    static boolean matchesBuild(InputStream tools, String titleId, List<String> actual) throws IOException {
        return matchesBuild(tools, titleId, "", actual);
    }

    /** Check the pack's actual version and module IDs against a build covered by the shipped shader profile. */
    static boolean matchesBuild(InputStream tools, String titleId, String version, List<String> actual) throws IOException {
        String name = "dm/games/" + titleId + "/game.tsv", primary = null, game = "";
        try (ZipInputStream zip = new ZipInputStream(tools)) {
            for (ZipEntry e; (e = zip.getNextEntry()) != null; ) {
                if (!name.equals(e.getName())) continue;
                game = entryText(zip);
                break;
            }
        }
        Map<String, String[]> builds = new HashMap<>();
        for (String line : game.split("\n")) {
            String[] cols = line.split("\t");
            if (cols.length > 1 && cols[0].equals("package")) primary = cols[1];
            if (cols.length > 3 && cols[0].equals("build")) builds.put(cols[1], cols);
        }
        String selected = version.isEmpty() ? primary : "v" + version;
        if (selected == null || !selected.equals(primary) && !shaderSets(game).containsKey(selected)) return false;
        String[] expected = builds.get(selected);
        if (expected == null) return false;
        boolean checked = false;
        for (int i = 3; i < expected.length; i++) {
            String[] pair = expected[i].split("=", 2);
            if (pair.length != 2 || pair[1].length() < 32) continue;
            boolean found = false;
            for (String value : actual) {
                String[] a = value.split("=", 2);
                if (a.length == 2 && a[0].equals(pair[0]) && a[1].length() >= 32 && a[1].substring(0, 32).equalsIgnoreCase(pair[1].substring(0, 32))) found = true;
            }
            if (!found) return false;
            checked = true;
        }
        return checked;
    }

    /** Required file-based shaders: optional keys and deliberately selected libraries are not incomplete packs. */
    static int missingStatic(InputStream tools, String titleId, File library, String version) throws IOException {
        Set<Long> keys = new HashSet<>(), optional = new HashSet<>();
        String root = "dm/games/" + titleId + "/", game = "", map = null;
        try (ZipInputStream zip = new ZipInputStream(tools)) {
            for (ZipEntry e; (e = zip.getNextEntry()) != null; ) {
                String name = e.getName();
                if (name.equals(root + "shader_seen.tsv")) return 0;
                if (name.equals(root + "game.tsv")) game = entryText(zip);
                if (name.equals(root + "shader_map.tsv")) map = entryText(zip);
                if (!name.equals(root + "shader_optional.tsv")) continue;
                BufferedReader r = new BufferedReader(new InputStreamReader(zip, StandardCharsets.UTF_8));
                for (String line; (line = r.readLine()) != null; ) {
                    if (line.isEmpty() || line.startsWith("#")) continue;
                    try { optional.add(Long.parseUnsignedLong(line.split("\t", 2)[0], 16)); }
                    catch (NumberFormatException ex) { throw new IOException("Invalid shader key in " + name, ex); }
                }
            }
        }
        if (map == null) return 0;   // a generated profile may live only with its pack: no shipped map to compare
        String selected = "v" + version;
        if (version.isEmpty()) for (String line : game.split("\n")) {
            if (line.startsWith("package\t")) { selected = line.substring(8).trim(); break; }
        }
        Set<String> other = otherVersionKeys(map, game, selected);
        for (String line : map.split("\n")) {
            String[] c = line.split("\t", 6);
            if (c.length > 4 && c[0].endsWith(".bin") && !c[4].startsWith("/glslc_capture/") && !other.contains(c[3])) {
                try { keys.add(Long.parseUnsignedLong(c[3], 16)); }
                catch (NumberFormatException ex) { throw new IOException("Invalid shader key in " + root + "shader_map.tsv", ex); }
            }
        }
        keys.removeAll(optional);
        return missingKeys(keys, titleId, library);
    }

    /** Whether a map row's source is tagged with version v (shader_split.py: /v1507328/Common/..., main@v1507328), as ShaderLibs.otherVersionKeys reads it */
    private static boolean taggedWith(String source, String v) {
        int at = source.indexOf("@" + v), end = at + v.length() + 1;
        return source.startsWith("/" + v + "/") || at >= 0 && (end >= source.length() || !Character.isDigit(source.charAt(end)));
    }

    private static int missingKeys(Set<Long> keys, String titleId, File library) throws IOException {
        if (keys.isEmpty()) return 0;
        // dmsh_abi_vk.h: 128-byte header; entry_count/off at 72/76; 64-byte entries, key at 0 and module count at 17.
        try (RandomAccessFile f = new RandomAccessFile(library, "r")) {
            if (f.length() < 128 || Integer.reverseBytes(f.readInt()) != 0x4B56534D || Integer.reverseBytes(f.readInt()) != 1)
                throw new IOException("Cannot read the run-time shader library: " + library.getName());
            byte[] game = new byte[16]; f.seek(40); f.readFully(game);
            if (!titleId.equalsIgnoreCase(new String(game, StandardCharsets.US_ASCII)))
                throw new IOException("The shader library belongs to another game.");
            f.seek(72);
            long count = Integer.toUnsignedLong(Integer.reverseBytes(f.readInt()));
            long offset = Integer.toUnsignedLong(Integer.reverseBytes(f.readInt()));
            if (offset < 128 || offset > f.length() || count > (f.length() - offset) / 64)
                throw new IOException("The shader library's entry table is incomplete.");
            for (long i = 0; i < count && !keys.isEmpty(); i++) {
                f.seek(offset + i * 64);
                long key = Long.reverseBytes(f.readLong());
                f.seek(offset + i * 64 + 17);
                if (f.readUnsignedByte() != 0) keys.remove(key);
            }
        }
        return keys.size();
    }
}
