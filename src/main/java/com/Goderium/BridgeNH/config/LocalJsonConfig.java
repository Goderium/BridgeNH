package com.Goderium.BridgeNH.config;

import com.Goderium.BridgeNH.util.BridgeException;

import com.google.gson.GsonBuilder;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.AccessDeniedException;
import java.nio.file.AtomicMoveNotSupportedException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.util.Arrays;
import com.google.gson.JsonObject;

/** Shared bounded, optimistic config replacement. Never overwrites an unseen disk edit. */
final class LocalJsonConfig {
    static byte[] read(Path path, int maximum) throws IOException {
        if (Files.size(path) > maximum) throw new IOException("Config exceeds size limit");
        byte[] bytes = Files.readAllBytes(path);
        if (bytes.length > maximum) throw new IOException("Config exceeds size limit");
        return bytes;
    }

    private static void checkCurrent(Path path, byte[] expected, int maximum) throws IOException {
        if (expected == null ? !Files.notExists(path) : !Files.exists(path) || !Arrays.equals(expected, read(path, maximum)))
            throw new BridgeException("config_changed", "Config changed on disk; reload before editing.");
    }

    interface Replacement {
        void move(Path temporary, Path target) throws IOException;
    }

    private static void replace(Path temporary, Path path) throws IOException {
        try { Files.move(temporary, path, StandardCopyOption.ATOMIC_MOVE, StandardCopyOption.REPLACE_EXISTING); }
        catch (AtomicMoveNotSupportedException unsupported) { Files.move(temporary, path, StandardCopyOption.REPLACE_EXISTING); }
    }

    static byte[] write(Path path, byte[] expected, JsonObject value, int maximum) {
        return write(path, expected, value, maximum, LocalJsonConfig::replace);
    }

    static byte[] write(Path path, byte[] expected, JsonObject value, int maximum, Replacement replacement) {
        Path temporary = null;
        try {
            if (path == null) throw new IOException("Config path unavailable");
            checkCurrent(path, expected, maximum);
            byte[] bytes = (new GsonBuilder().setPrettyPrinting().disableHtmlEscaping().create().toJson(value) + "\n").getBytes(StandardCharsets.UTF_8);
            if (bytes.length > maximum) throw new IOException("Config exceeds size limit");
            Files.createDirectories(path.toAbsolutePath().getParent());
            temporary = Files.createTempFile(path.toAbsolutePath().getParent(), "mcb-config-", ".tmp");
            Files.write(temporary, bytes);
            // A Windows reader can temporarily deny replacement. Keep the same
            // staged bytes and recheck the disk edit guard before every attempt.
            for (int delay = 2; ; delay *= 2) {
                checkCurrent(path, expected, maximum);
                try {
                    replacement.move(temporary, path);
                    return bytes;
                } catch (AccessDeniedException denied) {
                    if (delay > 8) throw denied;
                    try { Thread.sleep(delay); }
                    catch (InterruptedException interrupted) {
                        Thread.currentThread().interrupt();
                        throw denied;
                    }
                }
            }
        } catch (IOException failure) { throw new BridgeException("config_write_failed", "Config was not changed; the new value could not be saved."); }
        finally { if (temporary != null) try { Files.deleteIfExists(temporary); } catch (IOException ignored) { } }
    }
}
