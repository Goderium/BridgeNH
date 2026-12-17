package com.Goderium.BridgeNH.common.bridge;

import com.Goderium.BridgeNH.client.gui.BaublesInventoryAdapter;
import com.Goderium.BridgeNH.client.gui.ExpandedGuiApi;
import com.Goderium.BridgeNH.client.gui.GuiDataAdapter;
import com.Goderium.BridgeNH.client.gui.VirtualGuiMouse;
import com.Goderium.BridgeNH.client.gui.ScreenSemantics;
import com.Goderium.BridgeNH.client.lifecycle.StartupScreenRecovery;
import com.Goderium.BridgeNH.common.ae.AeDataAdapter;
import com.Goderium.BridgeNH.common.inventory.PlayerSlotBinding;
import com.Goderium.BridgeNH.common.inventory.SlotAcceptance;
import com.Goderium.BridgeNH.common.machine.MachineSlotBinding;
import com.Goderium.BridgeNH.util.BridgeException;
import com.Goderium.BridgeNH.util.JsonData;
import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonNull;
import com.google.gson.JsonObject;
import com.google.gson.JsonPrimitive;
import java.util.List;
import java.util.Map;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.GuiButton;
import net.minecraft.client.gui.GuiScreen;
import net.minecraft.client.gui.inventory.GuiContainer;
import net.minecraft.client.gui.inventory.GuiContainerCreative;
import net.minecraft.inventory.Container;
import net.minecraft.inventory.Slot;

/** Client-thread observation shared by native goals, state diffs and legacy GUI reads. */
final class GuiSnapshot {
    private GuiSnapshot() {}

    /** Lightweight final screen identity without scanning buttons, slots or item stacks. */
    static JsonObject window(GuiScreen screen, String screenId, Container open) {
        JsonObject result = new JsonObject();
        result.addProperty("screen", screen == null ? "" : screen.getClass().getName());
        result.addProperty("screenId", screenId);
        ScreenSemantics.describe(result, screen);
        JsonArray scopes = AeDataAdapter.supportedScopes(screen);
        if (scopes.size() > 0) result.add("supportedScopes", scopes);
        if (screen instanceof GuiContainer) {
            Container container = ((GuiContainer) screen).inventorySlots;
            if (container != null) {
                result.addProperty("windowId", container.windowId);
                result.addProperty("openContainerMatches", open == container);
            }
        }
        return result;
    }

    static JsonObject inspect(Minecraft client, String screenId, List<?> buttons, JsonObject recovery) {
        GuiScreen screen = client.currentScreen;
        JsonObject result = window(screen, screenId, client.thePlayer == null ? null : client.thePlayer.openContainer);
        result.add("clientRecovery", recovery);
        if (StartupScreenRecovery.startupScreen(screen)) result.add("startupQuery", StartupScreenRecovery.describe(screen));
        result.add("virtualMouse",VirtualGuiMouse.INSTANCE.inspect());
        result.addProperty("width", screen == null ? client.displayWidth : screen.width);
        result.addProperty("height", screen == null ? client.displayHeight : screen.height);
        JsonArray buttonData = new JsonArray();
        if (screen != null) {
            for (Object entry : buttons) {
                if (!(entry instanceof GuiButton) || buttonData.size() >= 128) continue;
                GuiButton button = (GuiButton) entry;
                if (!button.visible) continue;
                JsonObject state = new JsonObject();
                state.addProperty("id", button.id);
                state.addProperty("text", JsonData.bounded(button.displayString, 512));
                state.addProperty("x", button.xPosition);
                state.addProperty("y", button.yPosition);
                state.addProperty("width", button.width);
                state.addProperty("height", button.height);
                state.addProperty("enabled", button.enabled);
                buttonData.add(state);
            }
        }
        result.add("buttons", buttonData);
        result.addProperty("buttonSource", "Current actual GuiScreen buttonList using fixed MCP/SRG field mapping, with Forge-init capture as fallback; unrelated custom widget systems may expose no buttons.");
        if (screen instanceof GuiContainer) {
            Container container = ((GuiContainer) screen).inventorySlots;
            result.addProperty("containerClass", container.getClass().getName());
            result.addProperty("containerSource", "current_client_gui");
            if (client.thePlayer != null) {
                result.add("cursorItem", JsonData.item(client.thePlayer.inventory.getItemStack()));
                result.addProperty("cursorSource", "current_client_player_inventory");
                result.addProperty("playerOpenWindowId", client.thePlayer.openContainer == null ? -1 : client.thePlayer.openContainer.windowId);
            }
            result.addProperty("totalSlots", container.inventorySlots.size());
            result.addProperty("slotCoordinates", "relative to container origin");
            JsonArray slots = new JsonArray();
            MachineSlotBinding.Context machineBindings = MachineSlotBinding.observe(client, container);
            result.add("wholeStackTransfer", machineBindings.wholeStackCapability());
            for (int i = 0; i < Math.min(container.inventorySlots.size(), 512); i++) {
                Slot slot = (Slot) container.inventorySlots.get(i);
                JsonObject state = new JsonObject();
                state.addProperty("slot", slot.slotNumber);
                state.addProperty("nativeContainerIndex", i);
                state.addProperty("slotClass", slot.getClass().getName());
                state.addProperty("inventoryIndex", slot.getSlotIndex());
                BaublesInventoryAdapter.describeSlot(state, slot);
                if (!(screen instanceof GuiContainerCreative)) {
                    PlayerSlotBinding.describe(state, slot, client.thePlayer == null ? null : client.thePlayer.inventory);
                    machineBindings.describe(state, slot);
                }
                state.addProperty("x", slot.xDisplayPosition);
                state.addProperty("y", slot.yDisplayPosition);
                state.add("inventoryClass", slot.inventory == null ? JsonNull.INSTANCE : new JsonPrimitive(slot.inventory.getClass().getName()));
                state.add("item", JsonData.item(slot.getStack()));
                SlotAcceptance.describe(state, slot, client.thePlayer == null ? null : client.thePlayer.inventory.getItemStack());
                if (ExpandedGuiApi.is(slot, "appeng.container.slot.SlotRestrictedInput")) {
                    try {
                        Object restriction = ExpandedGuiApi.call(slot, "getItemType");
                        if (restriction instanceof Enum<?>) state.addProperty("restrictionType", ((Enum<?>) restriction).name());
                    } catch (BridgeException error) { state.addProperty("restrictionUnavailable", error.code); }
                }
                slots.add(state);
            }
            result.add("slots", slots);
            result.addProperty("truncated", container.inventorySlots.size() > 512);
        }
        return GuiDataAdapter.inspect(client, screen, result,
                buttons);
    }

    static JsonElement withoutTimers(JsonElement value) {
        if (value.isJsonObject()) {
            JsonObject result = new JsonObject();
            for (Map.Entry<String, JsonElement> entry : value.getAsJsonObject().entrySet()) {
                if (!"budget".equals(entry.getKey()) && !"timing".equals(entry.getKey()) && !"elapsedNanos".equals(entry.getKey()))
                    result.add(entry.getKey(), withoutTimers(entry.getValue()));
            }
            return result;
        }
        if (value.isJsonArray()) {
            JsonArray result = new JsonArray();
            for (JsonElement entry : value.getAsJsonArray()) result.add(withoutTimers(entry));
            return result;
        }
        return value;
    }
}
