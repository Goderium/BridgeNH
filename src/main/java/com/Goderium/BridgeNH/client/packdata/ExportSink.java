package com.Goderium.BridgeNH.client.packdata;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import java.io.BufferedWriter;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardOpenOption;
import java.util.HashSet;
import java.util.Set;
import java.util.concurrent.ArrayBlockingQueue;
import java.util.concurrent.TimeUnit;

/** Bounded single producer queue. Only this writer touches the filesystem. */
final class ExportSink implements Runnable {
    private final Path directory;
    private final String id;
    private final ArrayBlockingQueue<JsonObject> rows = new ArrayBlockingQueue<>(512);
    private final JsonArray pages = new JsonArray();
    private final Set<String> seen = new HashSet<>();
    private int count;
    volatile int recipes, items, handlers;
    volatile String status = "running", reason = "";
    private volatile JsonObject manifest;
    private volatile boolean stopped;

    ExportSink(Path root, String id) {
        this.id = id;
        directory = root.resolve(id);
    }

    void start() {
        Thread writer = new Thread(this, "BridgeNH NEI writer");
        writer.setDaemon(true);
        writer.start();
    }

    boolean ready() { return !stopped && rows.remainingCapacity() > 0; }

    void row(JsonObject value) {
        if (value != null && !rows.offer(value)) throw new IllegalStateException("Export queue overflow");
    }

    void finish(JsonObject info) { manifest = info; }

    synchronized void stop(String cause, boolean error) {
        if (!"running".equals(status)) return;
        stopped = true;
        reason = cause;
        status = error ? "failed" : "cancelled";
    }

    private void file(String name, String value) throws IOException {
        Files.write(directory.resolve(name), value.getBytes(StandardCharsets.UTF_8), StandardOpenOption.CREATE_NEW);
    }

    private BufferedWriter open(String name) throws IOException {
        return Files.newBufferedWriter(directory.resolve(name), StandardCharsets.UTF_8, StandardOpenOption.CREATE_NEW);
    }

    @Override public void run() {
        try {
            Files.createDirectories(directory.getParent());
            if (!directory.getParent().toRealPath().equals(directory.getParent().toAbsolutePath().normalize()))
                throw new IOException("Unexpected export root");
            Files.createDirectory(directory);
            try (BufferedWriter data = open("recipes.jsonl"); BufferedWriter catalog = open("items.jsonl")) {
                while (!stopped) {
                    JsonObject row = rows.poll(50, TimeUnit.MILLISECONDS);
                    if (row == null) {
                        if (manifest != null && rows.isEmpty()) break;
                        continue;
                    }
                    if (row.has("h")) {
                        boolean distinct = row.remove("_distinct") != null;
                        String line = row.toString();
                        if (distinct && !seen.add(line)) continue;
                        data.write(line); data.newLine(); count++; recipes++;
                    } else if (row.has("key")) {
                        row.addProperty("recipes", count);
                        pages.add(row); handlers++; count = 0; seen.clear();
                    } else {
                        catalog.write(row.toString()); catalog.newLine(); items++;
                    }
                }
            }
            if (stopped) return;
            if (count != 0 || handlers == 0 || items == 0) throw new IOException("Incomplete NEI snapshot");
            JsonObject info = manifest;
            info.addProperty("recipes", recipes);
            info.addProperty("pages", handlers);
            info.addProperty("items", items);
            JsonObject meta = new JsonObject();
            meta.add("nei", info);
            file("handlers.json", pages.toString());
            file("meta.json", meta.toString());
            synchronized (this) {
                if (stopped) return;
                file("export.ok", id);
                status = "completed";
            }
        } catch (Exception failure) {
            stop("writer_" + failure.getClass().getSimpleName(), true);
        } finally {
            rows.clear();
            seen.clear();
        }
    }
}
