package com.Goderium.BridgeNH.client.packdata;

import com.google.gson.JsonArray;
import com.google.gson.JsonNull;
import com.google.gson.JsonObject;
import com.google.gson.JsonPrimitive;
import cpw.mods.fml.common.ModContainer;
import java.util.List;

public final class RecipeOrigin {
    private static List<?> field(Object recipe, String name) throws IllegalAccessException {
        try {
            return (List<?>) recipe.getClass().getField(name).get(recipe);
        } catch (NoSuchFieldException unavailable) {
            return null;
        }
    }

    public static JsonObject capture(JsonObject row, Object recipe) throws ReflectiveOperationException {
        if (row == null) return null;
        CondensateInputs.capture(row, recipe);
        JsonObject evidence = new JsonObject();
        List<?> owners = field(recipe, "owners");
        JsonArray display = new JsonArray();
        if (owners != null) for (Object owner : owners) {
            ModContainer mod = (ModContainer) owner;
            JsonObject entry = new JsonObject();
            entry.addProperty("modId", mod.getModId());
            entry.addProperty("name", mod.getName());
            display.add(entry);
        }
        evidence.add("owners", owners == null ? JsonNull.INSTANCE : display);
        List<?> traces = field(recipe, "stackTraces");
        JsonArray calls = new JsonArray();
        if (traces != null) for (Object trace : traces) {
            JsonArray frames = new JsonArray();
            for (Object frame : (List<?>) trace) frames.add(new JsonPrimitive((String) frame));
            calls.add(frames);
        }
        evidence.add("registrationTraces", traces == null ? JsonNull.INSTANCE : calls);
        row.add("recipeOwner", evidence);
        return row;
    }
}
