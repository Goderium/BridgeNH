package com.Goderium.BridgeNH.client.packdata;

import com.Goderium.BridgeNH.util.BridgeException;
import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import java.nio.file.Files;
import java.nio.file.Path;

public final class ExportSelfTest {
    private static void require(boolean condition) {
        if (!condition) throw new AssertionError("Export contract violated");
    }

    public static int run() throws Exception {
        JsonObject selection = new JsonObject();
        require(NeiExport.filters(selection).isEmpty());
        JsonArray ids = new JsonArray();
        ids.add("gt.recipe.multimixer");
        selection.add("handlers", ids);
        require(NeiExport.filters(selection).size() == 1);
        ids.add("gt.recipe.multimixer");
        try {
            NeiExport.filters(selection);
            throw new AssertionError("Duplicate handler");
        } catch (BridgeException expected) { /* checked */ }
        Path root = Files.createTempDirectory("bridge-capture").toRealPath();
        Path output = root.resolve("selected");
        ExportSink sink = new ExportSink(root, "selected");
        JsonObject row = new JsonObject();
        row.addProperty("h", "page");
        sink.row(row.deepCopy());
        sink.row(row.deepCopy());
        row.addProperty("_distinct", true);
        sink.row(row.deepCopy());
        sink.row(row.deepCopy());
        JsonObject page = new JsonObject();
        page.addProperty("key", "page");
        sink.row(page);
        JsonObject item = new JsonObject();
        item.addProperty("id", "minecraft:stone");
        sink.row(item);
        sink.finish(new JsonObject());
        sink.run();
        require("completed".equals(sink.status));
        require(sink.recipes == 3 && sink.handlers == 1 && sink.items == 1);
        require(Files.readAllLines(output.resolve("recipes.jsonl")).size() == 3);
        require(page.get("recipes").getAsInt() == 3);
        ExportSink duplicate = new ExportSink(root, "selected");
        duplicate.run();
        require("failed".equals(duplicate.status));
        ExportSink cancelled = new ExportSink(root, "cancelled");
        cancelled.stop("context_changed", false);
        cancelled.run();
        require(!Files.exists(root.resolve("cancelled/export.ok")));
        require("cancelled".equals(cancelled.status));
        for (String name : new String[]{"selected", "cancelled"}) {
            Path dir = root.resolve(name);
            for (String file : new String[]{"meta.json", "handlers.json", "items.jsonl", "recipes.jsonl", "export.ok"})
                Files.deleteIfExists(dir.resolve(file));
            Files.delete(dir);
        }
        Files.delete(root);
        return 10;
    }
}
