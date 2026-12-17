package com.Goderium.BridgeNH.client.nei;

import com.Goderium.BridgeNH.util.BridgeException;
import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import java.lang.reflect.Field;
import java.util.HashSet;
import java.util.List;
import java.util.Locale;
import java.util.Set;
import java.util.regex.Pattern;
import net.minecraft.item.Item;
import net.minecraft.item.ItemStack;
import net.minecraft.util.StatCollector;

/** One bounded pass over NEI's loaded variants. All stack access stays on the client thread. */
public final class NeiItemSearch {
    private static final Pattern FORMAT = Pattern.compile("§[0-9a-fk-or]", Pattern.CASE_INSENSITIVE);
    private static final int PAGE = 12;
    private final String query;
    private final boolean english;
    private final Set<String> seen = new HashSet<>();
    private final JsonArray exact = new JsonArray(), related = new JsonArray();
    private int exactCount, relatedCount, offset, size, unreadable;
    private List<?> items;
    private Field catalog, loaded;
    private long language;

    public NeiItemSearch(String name) {
        query = normalize(name);
        if (query.isEmpty() || name.length() > 96)
            throw new BridgeException("invalid_args", "Supply a nonempty localized item name up to 96 characters.");
        english = query.chars().allMatch(c -> c < 128);
    }

    private static String normalize(String name) {
        return FORMAT.matcher(name).replaceAll("").trim().toLowerCase(Locale.ROOT);
    }

    /** The caller yields to the game queue between slices, including while NEI is loading. */
    public boolean advance() {
        try {
            if (catalog == null) {
                Class<?> type = Class.forName("codechicken.nei.ItemList", false, getClass().getClassLoader());
                catalog = type.getField("items");
                loaded = type.getField("loadFinished");
            }
            if (!loaded.getBoolean(null)) {
                if (items == null) return false;
                throw new BridgeException("stale_context", "NEI reloaded during name resolution.");
            }
            Object source = catalog.get(null);
            if (!(source instanceof List<?>)) throw new BridgeException("unsupported", "NEI item list is unavailable.");
            if (items == null) {
                items = (List<?>) source;
                size = items.size();
                language = StatCollector.getLastTranslationUpdateTimeInMilliseconds();
            }
            if (source != items || items.size() != size || language != StatCollector.getLastTranslationUpdateTimeInMilliseconds())
                throw new BridgeException("stale_context", "NEI variants or language changed during name resolution.");
            long until = System.nanoTime() + 3000000L;
            int end = Math.min(size, offset + 8192);
            while (offset < end) {
                Object value = items.get(offset++);
                if (value instanceof ItemStack) {
                    try { visit((ItemStack) value); }
                    catch (RuntimeException | LinkageError badStack) { unreadable++; }
                }
                if (System.nanoTime() >= until) break;
            }
            return offset == size;
        } catch (ReflectiveOperationException | LinkageError unavailable) {
            throw new BridgeException("unsupported", "NEI loaded item variants are unavailable.");
        }
    }

    private void visit(ItemStack stack) {
        // Display hooks may modify their argument. Keep NEI's shared variant untouched.
        ItemStack view = stack.copy();
        String display = view.getDisplayName();
        String name = normalize(display);
        boolean equal = name.equals(query);
        if (!equal && !name.contains(query)) {
            if (!english || name.isEmpty()) return;
            String key = view.getUnlocalizedName() + ".name";
            String fallback = StatCollector.translateToFallback(key);
            if (key.equals(fallback) || !name.equals(normalize(StatCollector.translateToLocal(key)))) return;
            String alias = normalize(fallback);
            if (!alias.contains(query)) return;
            equal = alias.equals(query);
        }
        String registry = Item.itemRegistry.getNameForObject(stack.getItem());
        if (registry != null) record(display, registry, stack.getMetadata(), stack.hasTagCompound(), equal);
    }

    private void record(String display, String registry, int meta, boolean tagged, boolean equal) {
        // A registry template cannot reproduce NBT. Never turn such a match into an untagged query.
        if (!tagged && !seen.add(registry + "/" + meta)) return;
        JsonArray list = equal ? exact : related;
        if (equal) exactCount++; else relatedCount++;
        if (list.size() >= PAGE) return;
        JsonObject row = new JsonObject();
        row.addProperty("displayName", display);
        row.addProperty("registryName", registry);
        row.addProperty("metadata", meta);
        if (tagged) row.addProperty("hasTag", true);
        list.add(row);
    }

    public JsonObject result(boolean bookmark) {
        JsonObject result = new JsonObject();
        boolean precise = exactCount > 0;
        JsonArray candidates = precise ? exact : related;
        int count = precise ? exactCount : relatedCount;
        result.add("itemCandidates", candidates);
        result.addProperty("itemCount", count);
        result.addProperty("match", precise ? "exact" : count == 0 ? "none" : "substring");
        if (unreadable > 0) result.addProperty("unreadable", unreadable);
        if (count == 1 && (precise || !bookmark)) {
            JsonObject item = candidates.get(0).getAsJsonObject();
            int meta = item.get("metadata").getAsInt();
            if (!item.has("hasTag") && meta >= 0 && meta < 32767)
                result.add("resolvedItem", item);
        }
        return result;
    }
}
