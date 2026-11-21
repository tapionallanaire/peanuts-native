package dev.nxnative.android;

import java.io.File;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;

/** Run with the shipped Three Houses shader_map.tsv as the sole argument. */
public final class EmbeddedCaptureSplitJvmTest {
    public static void main(String[] args) throws Exception {
        String title = "010055D009F78000";
        if (!EmbeddedCaptureSplit.supported(title, 327680) || EmbeddedCaptureSplit.supported(title, 0)
                || EmbeddedCaptureSplit.supported("010055D009F78001", 327680)) throw new AssertionError("wrong capture scope");
        File profile = new File(args[0]), split = File.createTempFile("embedded-split", ".tsv");
        try {
            List<String> rows = new ArrayList<>(), runtime = new ArrayList<>();
            for (String row : Files.readAllLines(profile.toPath(), StandardCharsets.UTF_8)) {
                if (row.contains("\t/glslc_capture/")) runtime.add(row);
                else if (!row.startsWith("#")) rows.add(row);
            }
            Files.write(split.toPath(), rows, StandardCharsets.UTF_8);
            List<String> nine = Arrays.asList("21d619d21b2553d1", "3017b4224ccdda26", "410ba696bd135501", "43d79ffbcbdab40d",
                    "6c1d95def647986d", "9e38bb3e85c83afd", "cd76be64f0b3a97f", "ebd91dbe6e6bcc4d", "f1baf72b74fae2a4");
            if (!nine.equals(EmbeddedCaptureSplit.bootstrapKeys(profile, split))) throw new AssertionError("expected exactly the nine boot keys");
            rows.add(runtime.get(0));  // neither a partial capture nor a completed split starts another capture
            reject(profile, split, rows);
            if (EmbeddedCaptureSplit.bootstrapKeys(profile, profile) != null) throw new AssertionError("already complete");
            rows.remove(rows.size() - 1);
            rows.add("ps_other.bin\t0\tpixel\t1111111111111111\tmain");
            reject(profile, split, rows);
            rows.remove(rows.size() - 1);
            String last = rows.remove(rows.size() - 1);
            reject(profile, split, rows);  // a static shader is missing too
            rows.add(last + "-changed-source");
            reject(profile, split, rows);  // the keys alone are not the strict split contract
        } finally { Files.deleteIfExists(split.toPath()); }
    }

    private static void reject(File profile, File split, List<String> rows) throws Exception {
        Files.write(split.toPath(), rows, StandardCharsets.UTF_8);
        if (EmbeddedCaptureSplit.bootstrapKeys(profile, split) != null) throw new AssertionError("unsafe provisional split");
    }
}
