package com.Goderium.BridgeNH.client.packdata;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import net.minecraftforge.fluids.FluidRegistry;
import net.minecraftforge.fluids.FluidStack;

/** Read the inputs retained by TecTech's assembly backend before it empties mFluidInputs. */
public final class CondensateInputs {
    private static final Object KEY;
    private static final Method METADATA;
    private static final Field ALTERNATIVES;

    static {
        Object key = null;
        Method metadata = null;
        Field alternatives = null;
        try {
            key = Class.forName("gregtech.api.util.GTRecipeConstants").getField("CONDENSATE_INPUT").get(null);
            Class<?> recipe = Class.forName("gregtech.api.util.GTRecipe");
            metadata = recipe.getMethod("getMetadata", Class.forName("gregtech.api.recipe.RecipeMetadataKey"));
            alternatives = recipe.getField("mAltFluidInputs");
        } catch (ClassNotFoundException | NoSuchFieldException unavailable) {
            // Earlier GT versions may lack condensate metadata or alternative fluid slots.
        } catch (ReflectiveOperationException incompatible) {
            throw new ExceptionInInitializerError(incompatible);
        }
        KEY = key;
        METADATA = metadata;
        ALTERNATIVES = alternatives;
    }

    static void capture(JsonObject row, Object recipe) throws ReflectiveOperationException {
        if (METADATA == null || !METADATA.getDeclaringClass().isInstance(recipe)) return;
        FluidStack[] fluids = (FluidStack[]) METADATA.invoke(recipe, KEY);
        if (fluids == null) return;
        FluidStack[][] alternatives = ALTERNATIVES == null ? null : (FluidStack[][]) ALTERNATIVES.get(recipe);
        JsonArray inputs = new JsonArray();
        for (int i = 0; i < fluids.length; i++) {
            JsonObject input = stack(fluids[i]);
            if (alternatives != null && i < alternatives.length && alternatives[i] != null) {
                JsonArray choices = new JsonArray();
                boolean hasAlternative = false;
                for (FluidStack alternative : alternatives[i]) {
                    if (alternative == null) continue;
                    JsonObject choice = stack(alternative);
                    choices.add(choice);
                    if (!input.equals(choice)) hasAlternative = true;
                }
                if (hasAlternative) input.add("alternatives", choices);
            }
            input.addProperty("slot", i);
            inputs.add(input);
        }
        row.add("fin", inputs);
    }

    private static JsonObject stack(FluidStack stack) {
        String name = stack == null ? null : FluidRegistry.getFluidName(stack);
        if (name == null || name.isEmpty()) throw new IllegalStateException("Unregistered condensate fluid");
        JsonObject fluid = new JsonObject();
        fluid.addProperty("f", name);
        fluid.addProperty("mb", stack.amount);
        return fluid;
    }
}
