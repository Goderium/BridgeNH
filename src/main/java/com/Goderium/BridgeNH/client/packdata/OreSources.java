package com.Goderium.BridgeNH.client.packdata;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import cpw.mods.fml.common.Loader;
import cpw.mods.fml.common.ModContainer;
import java.lang.reflect.Field;
import java.util.Collection;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.TreeSet;

/** Optional GT5U NEI integration. Page identity always comes from the handler's cached row. */
public final class OreSources {
    private static final String PREFIX = "gtneioreplugin.plugin.gregtech5.PluginGT5";
    private static final String[] ROLES = {"primary", "secondary", "between", "sporadic"};
    private static final String SOURCE_VERSION = "5.09.54.265";

    private static Object field(Object obj, String name) throws ReflectiveOperationException {
        return obj.getClass().getField(name).get(obj);
    }

    private static Number number(Object obj, String name) throws ReflectiveOperationException {
        return (Number) field(obj, name);
    }

    private static Object invoke(Object obj, String name) throws ReflectiveOperationException {
        return obj.getClass().getMethod(name).invoke(obj);
    }

    private static JsonObject material(Object ore) throws ReflectiveOperationException {
        JsonObject value = new JsonObject();
        Class<?> api = Class.forName("gregtech.api.interfaces.IOreMaterial");
        value.addProperty("name", (String) api.getMethod("getInternalName").invoke(ore));
        value.addProperty("id", (Number) api.getMethod("getId").invoke(ore));
        value.addProperty("type", ore.getClass().getName());
        return value;
    }

    private static void roles(JsonObject target, Object[] ores) throws ReflectiveOperationException {
        JsonObject result = new JsonObject();
        for (int i = 0; i < ROLES.length; i++) {
            if (ores[i] != null) result.add(ROLES[i], material(ores[i]));
        }
        target.add("roles", result);
    }

    public static JsonObject capture(JsonObject row, Object handler, int index) {
        if (row == null) return null;
        String type = handler.getClass().getName();
        boolean vein = type.equals(PREFIX + "VeinStat");
        if (!vein && !type.equals(PREFIX + "SmallOreStat")) return row;
        JsonObject source = new JsonObject();
        row.add("oreSource", source);
        source.addProperty("version", 1);
        source.addProperty("kind", vein ? "vein" : "small_ore");
        try {
            Object page = ((List<?>) field(handler, "arecipes")).get(index);
            Field cached = page.getClass().getDeclaredField(vein ? "oreVein" : "oreSmall");
            cached.setAccessible(true);
            Object entry = cached.get(page);
            String id = (String) field(entry, vein ? "veinName" : "oreGenName");
            source.addProperty("id", id);
            JsonObject nei = new JsonObject();
            source.add("nei", nei);
            nei.addProperty("height", (String) field(entry, "worldGenHeightRange"));
            if (vein) {
                nei.addProperty("weight", number(entry, "randomWeight"));
                nei.addProperty("density", number(entry, "density"));
                nei.addProperty("size", number(entry, "size"));
                roles(nei, (Object[]) field(entry, "ores"));
            } else {
                nei.addProperty("amount", number(entry, "amountPerChunk"));
                nei.add("material", material(field(entry, "material")));
            }
            Object generator = null;
            try {
                generator = registered(source, id, vein);
            } catch (ReflectiveOperationException | LinkageError unavailable) {
                source.remove("generator");
                source.addProperty("registration", "unavailable");
            }
            dimensions(source, entry, generator, vein);
        } catch (ReflectiveOperationException | RuntimeException | LinkageError incompatible) {
            source.addProperty("readError", incompatible.getClass().getSimpleName());
        }
        return row;
    }

    private static Object registered(JsonObject source, String id, boolean vein) throws ReflectiveOperationException {
        String type = vein ? "WorldgenGTOreLayer" : "WorldgenGTOreSmallPieces";
        Object match = null;
        for (Object value : (Iterable<?>) Class.forName("gregtech.common." + type).getField("sList").get(null)) {
            if (!id.equals(field(value, "mWorldGenName"))) continue;
            if (match != null) {
                source.addProperty("registration", "ambiguous");
                return null;
            }
            match = value;
        }
        source.addProperty("registration", match == null ? "not_found" : "matched");
        if (match == null) return null;
        JsonObject gen = new JsonObject();
        source.add("generator", gen);
        gen.addProperty("stoneSpecific", (Boolean) invoke(match, "isStoneSpecific"));
        String biome = (String) field(match, vein ? "mRestrictBiome" : "mBiome");
        if (biome != null && !biome.equals("None")) gen.addProperty("biome", biome);
        if (vein) {
            gen.addProperty("weight", number(match, "mWeight"));
            gen.addProperty("density", number(match, "mDensity"));
            gen.addProperty("size", number(match, "mSize"));
            roles(gen, new Object[]{field(match, "mPrimary"), field(match, "mSecondary"),
                field(match, "mBetween"), field(match, "mSporadic")});
        } else {
            gen.addProperty("amount", number(match, "mAmount"));
            gen.add("material", material(invoke(match, "getMaterial")));
        }
        return match;
    }

    @SuppressWarnings("unchecked")
    private static void dimensions(JsonObject source, Object entry, Object gen, boolean vein)
            throws ReflectiveOperationException {
        Set<String> listed = (Set<String>) field(entry, "allowedDimWithOrigNames");
        Set<String> allowed = gen == null ? null : (Set<String>) invoke(gen, "getAllowedDimensions");
        Set<String> keys = new TreeSet<>(listed);
        if (allowed != null) keys.addAll(allowed);
        Map<?, ?> abbreviations = (Map<?, ?>) Class.forName("gtneioreplugin.util.DimensionHelper")
            .getField("INTERNAL_TO_ABBR").get(null);
        String helper = vein ? "GT5OreLayerHelper" : "GT5OreSmallHelper";
        Class<?> api = Class.forName("gtneioreplugin.util." + helper);
        JsonArray dims = new JsonArray();
        source.add("dimensions", dims);
        for (String key : keys) {
            JsonObject dim = new JsonObject();
            dims.add(dim);
            dim.addProperty("key", key);
            dim.addProperty("neiListed", listed.contains(key));
            if (allowed != null) {
                dim.addProperty("generatorAllowed", allowed.contains(key));
                if (allowed.contains(key)) {
                    dim.addProperty("minY", (Number) gen.getClass().getMethod("getMinY", String.class).invoke(gen, key));
                    dim.addProperty("maxY", (Number) gen.getClass().getMethod("getMaxY", String.class).invoke(gen, key));
                }
            }
            String abbr = (String) abbreviations.get(key);
            if (abbr == null) continue;
            dim.addProperty("abbr", abbr);
            if (vein) {
                Object height = ((Map<?, ?>) field(entry, "dimWorldGenHeightRange")).get(abbr);
                if (height != null) dim.addProperty("neiHeight", (String) height);
            }
            if (!listed.contains(key)) continue;
            try {
                Object pool = api.getMethod(vein ? "getVeinByDim" : "getSmallOrebyDim", String.class).invoke(null, abbr);
                if (pool != null) {
                    JsonObject share = weightShare(pool, entry, vein);
                    if (share != null) dim.add("poolShare", share);
                }
            } catch (ReflectiveOperationException unavailable) {
                dim.addProperty("poolReadError", unavailable.getClass().getSimpleName());
            }
        }
    }

    static JsonObject weightShare(Object pool, Object entry, boolean vein) throws ReflectiveOperationException {
        String fieldName = vein ? "oreVeinToProbabilityInDimension" : "oreVeinProbabilities";
        Number direct = null;
        try {
            Map<?, ?> weights = (Map<?, ?>) field(pool, fieldName);
            if (weights != null) direct = (Number) weights.get(entry);
        } catch (NoSuchFieldException missing) {
            // The fallback requires the same version, pool members and unscaled weights.
        }
        JsonObject share = new JsonObject();
        share.addProperty("basis", vein ? "dimension_vein_weight" : "dimension_small_ore_amount");
        if (direct != null && Double.isFinite(direct.doubleValue()) && direct.doubleValue() >= 0 && direct.doubleValue() <= 1) {
            share.addProperty("value", direct);
            share.addProperty("source", "nei");
            return share;
        }
        ModContainer gt = Loader.instance().getIndexedModList().get("gregtech");
        if (gt == null || !SOURCE_VERSION.equals(gt.getVersion())) return null;
        return calculatedShare(pool, entry, vein, share);
    }

    private static JsonObject calculatedShare(Object pool, Object entry, boolean vein, JsonObject share)
            throws ReflectiveOperationException {
        Collection<?> members = (Collection<?>) field(pool, vein ? "oreVeins" : "smallOres");
        String weightField = vein ? "randomWeight" : "amountPerChunk";
        long total = 0;
        int matches = 0;
        for (Object member : members) {
            long weight = number(member, weightField).longValue();
            if (weight < 0) return null;
            total += weight;
            if (member == entry) matches++;
        }
        if (matches != 1 || total <= 0) return null;
        long numerator = number(entry, weightField).longValue();
        share.addProperty("value", (double) numerator / total);
        share.addProperty("source", "gt5u_source");
        share.addProperty("sourceVersion", SOURCE_VERSION);
        share.addProperty("numerator", numerator);
        share.addProperty("denominator", total);
        return share;
    }
}
