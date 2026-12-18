package com.Goderium.BridgeNH.client.packdata;

import com.Goderium.BridgeNH.util.BridgeException;
import com.Goderium.BridgeNH.util.JsonData;
import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import cpw.mods.fml.common.Loader;
import cpw.mods.fml.common.ModContainer;
import java.nio.file.Path;
import java.time.Instant;
import java.util.LinkedHashSet;
import java.util.Set;
import net.minecraft.client.Minecraft;

/** One optional, client-local catalog capture. No GUI, key ownership or server queries. */
public final class NeiExport {
    interface Source {
        void progress(JsonObject result);
        boolean valid();
        boolean advance(ExportSink sink) throws Exception;
    }

    private ExportSink sink;
    private Source source;
    private JsonObject declaration;
    private String id, language, phase;
    private long epoch, revision, budget;
    private int slices;
    private Object world;
    private final Set<String> selected = new LinkedHashSet<>();

    public boolean running() { return sink != null && "running".equals(sink.status); }

    public void interrupt(String reason) {
        if (running()) sink.stop(reason, false);
        source = null;
        world = null;
    }

    private static String language(Minecraft client) {
        return client.getLanguageManager().getCurrentLanguage().getLanguageCode();
    }

    static Set<String> filters(JsonObject args) {
        Set<String> keys = new LinkedHashSet<>();
        if (args.has("handlers")) {
            if (!args.get("handlers").isJsonArray() || args.getAsJsonArray("handlers").size() > 64)
                throw new BridgeException("invalid_args", "Select at most 64 handlers.");
            for (JsonElement value : args.getAsJsonArray("handlers")) {
                if (!value.isJsonPrimitive() || !value.getAsJsonPrimitive().isString()
                        || value.getAsString().trim().isEmpty() || value.getAsString().length() > 256
                        || !keys.add(value.getAsString()))
                    throw new BridgeException("invalid_args", "Expected distinct NEI handler keys.");
            }
            if (keys.isEmpty()) throw new BridgeException("invalid_args", "Omit handlers to capture all.");
        }
        return keys;
    }

    public JsonObject command(Minecraft client, JsonObject args, String session, long currentEpoch, long policy) {
        String action = JsonData.string(args, "action"), key = JsonData.string(args, "exportId");
        if (!key.matches("[a-f0-9]{32}")) throw new BridgeException("invalid_args", "Expected a 32 digit lowercase hex exportId.");
        if (!"start".equals(action)) {
            if (!key.equals(id)) throw new BridgeException("unknown_task", "No such NEI capture in this session.");
            if ("cancel".equals(action)) interrupt("cancelled");
            else if (!"status".equals(action)) throw new BridgeException("invalid_args", "Expected start, status or cancel.");
            return status();
        }
        if (!session.equals(JsonData.string(args, "expectedSessionId")))
            throw new BridgeException("stale_session", "Check the selected client session.");
        if (key.equals(id)) {
            if (!declaration.equals(args)) throw new BridgeException("request_conflict", "Capture ID already used.");
            return status();
        }
        if (running()) throw new BridgeException("busy", "A NEI capture is already running.");
        if (client.theWorld == null || client.thePlayer == null)
            throw new BridgeException("not_ready", "Join a world before capturing NEI.");
        String mode = args.has("mode") ? JsonData.string(args, "mode") : "background";
        if (!"background".equals(mode) && !"dedicated".equals(mode))
            throw new BridgeException("invalid_args", "Unknown NEI capture mode.");
        Set<String> keys = filters(args);
        try {
            if (!NeiScan.ready()) throw new BridgeException("not_ready", "NEI item and recipe registration has not finished.");
            source = new NeiScan(keys);
        } catch (LinkageError unavailable) {
            throw new BridgeException("unsupported", "A compatible NEI client is required.");
        }
        Path root = client.mcDataDir.toPath().toAbsolutePath().normalize().resolve("config/codexbridge/tmp/nei");
        language = language(client);
        selected.clear();
        selected.addAll(keys);
        epoch = currentEpoch;
        revision = policy;
        world = client.theWorld;
        declaration = args.deepCopy();
        id = key;
        slices = 0;
        phase = "scan";
        budget = "dedicated".equals(mode) ? 15000000L : 1500000L;
        sink = new ExportSink(root, id);
        sink.start();
        return status();
    }

    private JsonObject status() {
        JsonObject result = new JsonObject();
        result.addProperty("exportId", id);
        result.addProperty("status", sink.status);
        result.addProperty("phase", phase);
        result.addProperty("handlers", sink.handlers);
        result.addProperty("recipes", sink.recipes);
        result.addProperty("items", sink.items);
        result.addProperty("ticks", slices);
        if (source != null) source.progress(result);
        if (!sink.reason.isEmpty()) result.addProperty("reason", sink.reason);
        return result;
    }

    private JsonObject manifest() {
        JsonObject info = new JsonObject();
        info.addProperty("format", 1);
        info.addProperty("exporter", "BridgeNH/nei-v1");
        info.addProperty("lang", language);
        info.addProperty("generatedAt", Instant.now().toString());
        info.addProperty("partial", !selected.isEmpty());
        JsonArray keys = new JsonArray();
        for (String key : selected) keys.add(key);
        info.add("selection", keys);
        JsonObject mods = new JsonObject();
        for (ModContainer mod : Loader.instance().getActiveModList())
            mods.addProperty(mod.getModId(), mod.getVersion());
        info.add("mods", mods);
        return info;
    }

    public void tick(Minecraft client, long currentEpoch, long policy) {
        if (!running()) { source = null; world = null; return; }
        try {
            if (world != client.theWorld || client.thePlayer == null || currentEpoch != epoch || policy != revision
                    || !language.equals(language(client)) || (source != null && !source.valid())) {
                interrupt("context_changed");
                return;
            }
            if (source == null) return;
            slices++;
            long until = System.nanoTime() + budget;
            while (sink.ready() && System.nanoTime() < until) {
                if (!source.advance(sink)) {
                    phase = "flush";
                    sink.finish(manifest());
                    source = null;
                    break;
                }
            }
        } catch (Exception | LinkageError failure) {
            String detail = failure.getClass().getSimpleName();
            if (failure instanceof IllegalArgumentException && failure.getMessage() != null
                    && failure.getMessage().startsWith("Unknown handler: ")) detail = "unknown_handler";
            sink.stop(detail, true);
            org.apache.logging.log4j.LogManager.getLogger("BridgeNH").warn("NEI export stopped", failure);
            source = null;
            world = null;
        }
    }
}
