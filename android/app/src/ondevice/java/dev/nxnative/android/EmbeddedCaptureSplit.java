package dev.nxnative.android;

import java.io.BufferedReader;
import java.io.File;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import java.util.TreeSet;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** Only the reviewed Three Houses boot rows may be absent, and only from the private capture boot. */
final class EmbeddedCaptureSplit {
    private static final Pattern RUNTIME = Pattern.compile("(?:vs_runtime\\.bin\\t[0-9]+\\tvertex|ps_runtime\\.bin\\t[0-9]+\\tpixel)\\t([0-9a-f]{16})\\t/glslc_capture/([0-9a-f]{16}\\.glslc)#GLSLC@0x0");
    private final Set<String> names = new HashSet<>();
    private final TreeSet<String> keys = new TreeSet<>();
    private final List<String> staticRows = new ArrayList<>();

    static boolean supported(String title, long version) { return "010055D009F78000".equals(title) && version == 327680; }

    private EmbeddedCaptureSplit(File profile) throws IOException {
        Set<String> all = new HashSet<>();
        for (String row : Files.readAllLines(profile.toPath(), StandardCharsets.UTF_8)) {
            if (row.startsWith("#")) continue;
            String[] cols = row.split("\t", 5);
            if (cols.length == 5 && cols[0].endsWith(".bin") && !all.add(cols[3]))
                throw new IOException("Duplicate shader ID in the Three Houses profile: " + cols[3]);
            if (cols.length != 5 || !cols[4].startsWith("/glslc_capture/")) { staticRows.add(row); continue; }
            Matcher m = RUNTIME.matcher(row);
            if (!m.matches() || !keys.add(m.group(1)) || !names.add(m.group(2)))
                throw new IOException("Invalid or duplicate boot shader in the Three Houses profile.");
        }
        if (keys.size() != 9) throw new IOException("The Three Houses profile must declare exactly nine boot shaders.");
    }

    static Set<String> captureNames(File profile) throws IOException { return new EmbeddedCaptureSplit(profile).names; }

    /** A static row must still match byte-for-byte, including package, index, stage, key and source. */
    static List<String> bootstrapKeys(File profile, File found) throws IOException {
        EmbeddedCaptureSplit expected = new EmbeddedCaptureSplit(profile);
        int i = 0;
        try (BufferedReader r = Files.newBufferedReader(found.toPath(), StandardCharsets.UTF_8)) {
            for (String row; (row = r.readLine()) != null; ) {
                if (row.startsWith("#")) continue;
                if (i == expected.staticRows.size() || !row.equals(expected.staticRows.get(i++))) return null;
            }
        }
        return i == expected.staticRows.size() ? new ArrayList<>(expected.keys) : null;
    }
}
