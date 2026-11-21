package dev.nxnative.android;

import java.io.File;
import java.io.IOException;
import java.io.RandomAccessFile;
import java.nio.file.Files;
import java.nio.file.LinkOption;

/** hle_glslc.c creates the content-named file before fwrite finishes. Existence is not completion. */
final class CapturedGlslc {
    private CapturedGlslc() {}

    static boolean complete(File file) throws IOException {
        if (!Files.isRegularFile(file.toPath(), LinkOption.NOFOLLOW_LINKS)) return false;
        try (RandomAccessFile in = new RandomAccessFile(file, "r")) {
            long size = in.length();
            if (size < 0x48 || size > (64L << 20) || Integer.reverseBytes(in.readInt()) != 0x19866891) return false;
            in.seek(0x44);
            if (Integer.reverseBytes(in.readInt()) != size) return false;
            in.seek(0);
            long hash = 0xcbf29ce484222325L;
            byte[] buf = new byte[8192];
            for (int n; (n = in.read(buf)) != -1; )
                for (int i = 0; i < n; i++) hash = (hash ^ (buf[i] & 255)) * 0x100000001b3L;
            return file.getName().equals(String.format(java.util.Locale.ROOT, "%016x.glslc", hash));
        }
    }
}
