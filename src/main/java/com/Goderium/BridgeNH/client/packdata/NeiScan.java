package com.Goderium.BridgeNH.client.packdata;

import codechicken.nei.ItemList;
import codechicken.nei.NEIClientConfig;
import codechicken.nei.recipe.GuiCraftingRecipe;
import codechicken.nei.recipe.ICraftingHandler;
import codechicken.nei.recipe.IRecipeHandler;
import codechicken.nei.recipe.ShapedRecipeHandler;
import codechicken.nei.recipe.ShapelessRecipeHandler;
import com.google.gson.JsonObject;
import java.lang.reflect.Field;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.Iterator;
import java.util.List;
import java.util.Set;
import net.minecraft.item.ItemStack;

/** Resumable NEI traversal. Each step visits at most one page, item or recipe. */
final class NeiScan implements NeiExport.Source {
    private final RecipeRows rows = new RecipeRows();
    private final Set<String> used = new HashSet<>(), missing;
    private final List<ItemStack> listed;
    private final List<ICraftingHandler> pages = new ArrayList<>(GuiCraftingRecipe.craftinghandlers);
    private final Object itemList = ItemList.items;
    private final boolean filtered;
    private Iterator<JsonObject> items;
    private int index, page, lookup, recipe, size;
    private ICraftingHandler handler;
    private IRecipeHandler loaded;
    private List<?> cache;
    private Field field;
    private JsonObject info;
    private String key;
    private boolean shaped, perItem;

    static boolean ready() {
        return ItemList.loadFinished && NEIClientConfig.isLoaded() && !ItemList.items.isEmpty()
            && (!GuiCraftingRecipe.craftinghandlers.isEmpty() || !GuiCraftingRecipe.serialCraftingHandlers.isEmpty());
    }

    NeiScan(Set<String> selection) {
        missing = new HashSet<>(selection);
        filtered = !missing.isEmpty();
        pages.addAll(GuiCraftingRecipe.serialCraftingHandlers);
        listed = new ArrayList<>(ItemList.items);
    }

    @Override public void progress(JsonObject result) {
        result.addProperty("availableHandlers", pages.size());
        result.addProperty("visitedHandlers", page);
        result.addProperty("listedItems", listed.size());
        result.addProperty("scannedItems", index);
        if (handler != null) {
            result.addProperty("handler", key);
            if (perItem) result.addProperty("searchedItems", lookup);
        }
    }

    @Override public boolean valid() {
        return ready() && itemList == ItemList.items && listed.size() == ItemList.items.size()
            && pages.size() == GuiCraftingRecipe.craftinghandlers.size() + GuiCraftingRecipe.serialCraftingHandlers.size();
    }

    private void open(ICraftingHandler next) {
        boolean gt = RecipeRows.isGregTech(next);
        String base = gt ? next.getOverlayIdentifier() : null;
        if (base == null || base.isEmpty()) base = next.getHandlerId();
        if (base == null || base.isEmpty()) base = next.getClass().getName();
        key = base;
        for (int i = 2; !used.add(key); i++) key = base + "#" + i;
        if (filtered && !missing.remove(key)) return;
        handler = next;
        info = rows.describe(handler, key);
        cache = gt ? RecipeRows.gregTechCache(handler) : null;
        loaded = cache == null ? RecipeRows.everything(handler) : null;
        perItem = cache == null && loaded == null;
        shaped = handler instanceof ShapedRecipeHandler;
        if (shaped || handler instanceof ShapelessRecipeHandler) info.addProperty("grid", true);
        info.addProperty("read", cache != null ? "gregtech" : perItem ? "per item" : "all");
        size = cache != null ? cache.size() : loaded != null ? loaded.numRecipes() : 0;
        lookup = recipe = 0;
        field = null;
    }

    @Override public boolean advance(ExportSink sink) throws Exception {
        if (index < listed.size()) {
            rows.note(listed.get(index++));
        } else if (handler != null) {
            if (recipe < size) {
                JsonObject value;
                if (cache != null) {
                    Object entry = cache.get(recipe++);
                    if (field == null) field = entry.getClass().getField("mRecipe");
                    value = rows.gregTech(field.get(entry));
                } else {
                    value = rows.generic(loaded, recipe++, shaped);
                }
                if (value != null) {
                    value.addProperty("h", key);
                    if (perItem) value.addProperty("_distinct", true);
                    sink.row(value);
                }
            } else if (perItem && lookup < listed.size()) {
                loaded = handler.getRecipeHandler("item", listed.get(lookup++));
                size = loaded == null ? 0 : loaded.numRecipes();
                recipe = 0;
            } else {
                sink.row(info);
                handler = null;
                loaded = null;
                cache = null;
            }
        } else if (page < pages.size()) {
            open(pages.get(page++));
        } else {
            if (!missing.isEmpty()) throw new IllegalArgumentException("Unknown handler: " + missing.iterator().next());
            if (items == null) items = rows.items.values().iterator();
            if (!items.hasNext()) return false;
            sink.row(items.next());
        }
        return true;
    }
}
