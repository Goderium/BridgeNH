package com.Goderium.BridgeNH.client.packdata;

// NEI row conversion adapted from aruru-project/alu_gtnh_aiplayer, copyright 2026 oyaxira.
// Distributed under MIT. See META-INF/LICENSE-alu.txt.
import java.lang.reflect.Field;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import net.minecraft.item.Item;
import net.minecraft.item.ItemStack;
import net.minecraft.util.EnumChatFormatting;
import net.minecraftforge.fluids.FluidStack;
import net.minecraftforge.oredict.OreDictionary;
import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.google.gson.JsonPrimitive;
import codechicken.nei.PositionedStack;
import codechicken.nei.recipe.GuiRecipeTab;
import codechicken.nei.recipe.HandlerInfo;
import codechicken.nei.recipe.ICraftingHandler;
import codechicken.nei.recipe.IRecipeHandler;
import codechicken.nei.recipe.RecipeCatalysts;
import codechicken.nei.recipe.TemplateRecipeHandler;
import java.util.LinkedHashMap;

/** Accessed only on the game thread. Published rows contain detached values. */
final class RecipeRows {
    private static final int ALTERNATIVES_KEPT = 12;
    final Map<String, JsonObject> items = new LinkedHashMap<>();

    private static String plain(String s) {
        if (s == null) return "";
        String t = EnumChatFormatting.getTextWithoutFormattingCodes(s);
        return (t == null ? s : t).replace('\n', ' ')
            .trim();
    }

    private static String id(Item item) {
        Object name = Item.itemRegistry.getNameForObject(item);
        return name == null ? null : name.toString();
    }

    private static String displayName(ItemStack s) {
        try {
            return plain(s.getDisplayName());
        } catch (Throwable t) {
            return "";
        }
    }

    /** One line per item and damage value; a stack that differs only by its tag counts as a variant of that line. */
    JsonObject note(ItemStack s) {
        if (s == null || s.getItem() == null) return null;
        String id = id(s.getItem());
        if (id == null) return null;
        int meta = s.getMetadata();
        String key = id + "/" + meta;
        JsonObject o = items.get(key);
        if (o != null) {
            if (s.hasTagCompound() && !displayName(s).equals(
                o.get("name")
                    .getAsString())) {
                o.addProperty("variants", o.has("variants") ? o.get("variants").getAsInt() + 1 : 1);
            }
            return o;
        }
        o = new JsonObject();
        o.addProperty("id", id);
        o.addProperty("meta", meta);
        ItemStack sample = s;
        String name = "";
        if (meta == OreDictionary.WILDCARD_VALUE) {
            try {
                sample = new ItemStack(s.getItem(), 1, 0);
            } catch (Throwable ignored) {}
        }
        name = displayName(sample);
        o.addProperty("name", name);
        try {
            int[] ores = meta == OreDictionary.WILDCARD_VALUE ? new int[0] : OreDictionary.getOreIDs(s);
            if (ores.length > 0) {
                JsonArray a = new JsonArray();
                for (int ore : ores) a.add(new JsonPrimitive(OreDictionary.getOreName(ore)));
                o.add("ores", a);
            }
        } catch (Throwable ignored) {}
        items.put(key, o);
        return o;
    }
    private JsonObject stack(ItemStack s) {
        JsonObject known = note(s);
        if (known == null) return null;
        JsonObject o = new JsonObject();
        o.add("id", known.get("id"));
        o.add("meta", known.get("meta"));
        o.addProperty("n", s.stackSize);
        if (s.hasTagCompound()) {
            String name = displayName(s);
            if (!name.isEmpty() && !name.equals(
                known.get("name")
                    .getAsString()))
                o.addProperty("name", name);
        }
        return o;
    }

    private static JsonObject fluid(FluidStack f) {
        JsonObject o = new JsonObject();
        o.addProperty(
            "f",
            f.getFluid()
                .getName());
        String name;
        try {
            name = plain(f.getLocalizedName());
        } catch (Throwable t) {
            name = f.getFluid()
                .getName();
        }
        o.addProperty("name", name);
        o.addProperty("mb", f.amount);
        return o;
    }

    /** The ore-dictionary name a set of interchangeable stacks stands for, when it is exactly one. */
    private static String oreOf(ItemStack[] options) {
        int[] first;
        try {
            first = OreDictionary.getOreIDs(options[0]);
        } catch (Throwable t) {
            return null;
        }
        String best = null;
        for (int ore : first) {
            String name = OreDictionary.getOreName(ore);
            List<ItemStack> members = OreDictionary.getOres(name);
            if (members.size() > options.length) continue;
            boolean all = true;
            for (ItemStack m : members) {
                boolean has = false;
                for (ItemStack o : options) {
                    if (o != null && o.getItem() == m.getItem()
                        && (m.getMetadata() == OreDictionary.WILDCARD_VALUE || m.getMetadata() == o.getMetadata())) {
                        has = true;
                        break;
                    }
                }
                if (!has) {
                    all = false;
                    break;
                }
            }
            if (!all) continue;
            boolean covers = true;
            for (ItemStack o : options) {
                boolean in = false;
                for (ItemStack m : members) {
                    if (o != null && o.getItem() == m.getItem()
                        && (m.getMetadata() == OreDictionary.WILDCARD_VALUE || m.getMetadata() == o.getMetadata())) {
                        in = true;
                        break;
                    }
                }
                if (!in) {
                    covers = false;
                    break;
                }
            }
            if (covers && (best == null || name.length() < best.length())) best = name;
        }
        return best;
    }

    private JsonObject slot(PositionedStack ps) {
        if (ps == null) return null;
        ItemStack[] options = ps.items;
        if (options == null || options.length == 0) options = new ItemStack[] { ps.item };
        if (options[0] == null) return null;
        if (options.length == 1) return stack(options[0]);
        JsonObject o = new JsonObject();
        o.addProperty("n", options[0].stackSize);
        String ore = oreOf(options);
        if (ore != null) o.addProperty("ore", ore);
        JsonArray any = new JsonArray();
        for (int i = 0; i < options.length && i < ALTERNATIVES_KEPT; i++) {
            JsonObject known = note(options[i]);
            if (known == null) continue;
            JsonArray pair = new JsonArray();
            pair.add(known.get("id"));
            pair.add(known.get("meta"));
            any.add(pair);
        }
        o.add("any", any);
        if (options.length > ALTERNATIVES_KEPT) o.addProperty("more", options.length - ALTERNATIVES_KEPT);
        return o;
    }

    JsonObject describe(ICraftingHandler h, String key) {
        JsonObject info = new JsonObject();
        info.addProperty("key", key);
        info.addProperty("name", plain(h.getRecipeName()));
        info.addProperty(
            "class",
            h.getClass()
                .getName());
        try {
            HandlerInfo hi = GuiRecipeTab.getHandlerInfo(h);
            if (hi != null && hi.getModName() != null) info.addProperty("mod", hi.getModName());
        } catch (Throwable ignored) {}
        try {
            JsonArray machines = new JsonArray();
            List<PositionedStack> catalysts = RecipeCatalysts.getRecipeCatalysts(h);
            if (catalysts != null) for (PositionedStack ps : catalysts) {
                JsonObject m = ps == null || ps.item == null ? null : stack(ps.item);
                if (m != null) {
                    m.remove("n");
                    machines.add(m);
                }
            }
            if (machines.size() > 0) info.add("machines", machines);
        } catch (Throwable ignored) {}

        return info;
    }

    static boolean isGregTech(ICraftingHandler h) {
        for (Class<?> type = h.getClass(); type != null; type = type.getSuperclass())
            if (type.getName().equals("gregtech.nei.GTNEIDefaultHandler")) return true;
        return false;
    }

    static List<?> gregTechCache(ICraftingHandler h) {
        try {
            Class<?> c = Class.forName("gregtech.nei.GTNEIDefaultHandler");
            if (!c.isInstance(h)) return null;
            return (List<?>) c.getMethod("getCache")
                .invoke(h);
        } catch (ClassNotFoundException e) {
            return null;
        } catch (Throwable t) {
            throw new IllegalStateException("Cannot inspect the GT recipe cache", t);
        }
    }

    JsonObject gregTech(Object r) throws Exception {
        Class<?> c = r.getClass();
        if (!c.getField("mEnabled")
            .getBoolean(r)
            || c.getField("mHidden")
                .getBoolean(r))
            return null;
        JsonObject o = new JsonObject();
        JsonArray in = new JsonArray();
        ItemStack[] inputs = (ItemStack[]) c.getField("mInputs")
            .get(r);
        if (inputs != null) for (ItemStack s : inputs) {
            JsonObject j = s == null ? null : stack(s);
            if (j != null) in.add(j);
        }
        o.add("in", in);
        JsonArray out = new JsonArray();
        ItemStack[] outputs = (ItemStack[]) c.getField("mOutputs")
            .get(r);
        int[] chances = (int[]) c.getField("mOutputChances")
            .get(r);
        if (outputs != null) for (int i = 0; i < outputs.length; i++) {
            JsonObject j = outputs[i] == null ? null : stack(outputs[i]);
            if (j == null) continue;
            if (chances != null && i < chances.length && chances[i] < 10000) j.addProperty("chance", chances[i] / 10000.0);
            out.add(j);
        }
        o.add("out", out);
        FluidStack[] fin = (FluidStack[]) c.getField("mFluidInputs")
            .get(r);
        if (fin != null && fin.length > 0) {
            JsonArray a = new JsonArray();
            for (FluidStack f : fin) if (f != null && f.getFluid() != null) a.add(fluid(f));
            if (a.size() > 0) o.add("fin", a);
        }
        FluidStack[] fout = (FluidStack[]) c.getField("mFluidOutputs")
            .get(r);
        if (fout != null && fout.length > 0) {
            JsonArray a = new JsonArray();
            for (FluidStack f : fout) if (f != null && f.getFluid() != null) a.add(fluid(f));
            if (a.size() > 0) o.add("fout", a);
        }
        if (out.size() == 0 && !o.has("fout") && in.size() == 0 && !o.has("fin")) return null;
        o.addProperty(
            "eut",
            c.getField("mEUt")
                .getInt(r));
        o.addProperty(
            "ticks",
            c.getField("mDuration")
                .getInt(r));
        int special = c.getField("mSpecialValue")
            .getInt(r);
        if (special != 0) o.addProperty("special", special);
        if (c.getField("mFakeRecipe")
            .getBoolean(r)) o.addProperty("fake", true);
        return RecipeOrigin.capture(o, r);
    }

    /** The page with all of its recipes loaded, for the pages that can do that. */
    static IRecipeHandler everything(ICraftingHandler h) {
        List<String> asks = new ArrayList<>();
        try {
            String overlay = h.getOverlayIdentifier();
            if (overlay != null) asks.add(overlay);
        } catch (Throwable ignored) {}
        if (h instanceof TemplateRecipeHandler) {
            try {
                Field rects = TemplateRecipeHandler.class.getField("transferRects");
                for (Object rect : (Iterable<?>) rects.get(h)) {
                    Field f = rect.getClass()
                        .getDeclaredField("outputId");
                    f.setAccessible(true);
                    Object id = f.get(rect);
                    if (id instanceof String && !asks.contains(id)) asks.add((String) id);
                }
            } catch (Throwable ignored) {}
        }
        IRecipeHandler best = null;
        for (String ask : asks) {
            try {
                IRecipeHandler loaded = h.getRecipeHandler(ask);
                if (loaded != null && loaded.numRecipes() > 0
                    && (best == null || loaded.numRecipes() > best.numRecipes())) best = loaded;
            } catch (Throwable ignored) {}
        }
        return best;
    }
    JsonObject generic(IRecipeHandler h, int i, boolean shaped) {
        JsonObject o = new JsonObject();
        JsonArray in = new JsonArray();
        List<PositionedStack> ingredients = h.getIngredientStacks(i);
        if (ingredients != null) for (PositionedStack ps : ingredients) {
            JsonObject j = slot(ps);
            if (j == null) continue;
            if (shaped) {
                // NEI draws the crafting grid from (25, 6) in steps of 18.
                int col = Math.round((ps.relx - 25) / 18f), row = Math.round((ps.rely - 6) / 18f);
                if (col >= 0 && col < 3 && row >= 0 && row < 3) j.addProperty("g", row * 3 + col);
            }
            in.add(j);
        }
        o.add("in", in);
        JsonArray out = new JsonArray();
        PositionedStack result = h.getResultStack(i);
        if (result != null) {
            JsonObject j = slot(result);
            if (j != null) out.add(j);
        }
        o.add("out", out);
        List<PositionedStack> others = h.getOtherStacks(i);
        if (others != null && !others.isEmpty()) {
            JsonArray a = new JsonArray();
            for (PositionedStack ps : others) {
                JsonObject j = slot(ps);
                if (j != null) a.add(j);
            }
            if (a.size() > 0) {
                o.add("other", a);
                // This handler's CachedTradeRecipe.getOtherStacks returns Trade.toItems, not catalysts.
                // Keep 'other' for old readers; publish the real products for the recipe index as well.
                if (h.getClass().getName().equals("com.cubefury.vendingmachine.integration.nei.NeiRecipeHandler")) o.add("out", a);
            }
        }
        if (in.size() == 0 && out.size() == 0 && !o.has("other")) return null;
        return OreSources.capture(o, h, i);
    }
}
