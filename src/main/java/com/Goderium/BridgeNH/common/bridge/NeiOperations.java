package com.Goderium.BridgeNH.common.bridge;

import com.Goderium.BridgeNH.client.control.BackgroundControl;
import com.Goderium.BridgeNH.client.gui.ExpandedGuiApi;
import com.Goderium.BridgeNH.client.gui.LogicalGuiPointer;
import com.Goderium.BridgeNH.client.nei.NeiBookmarkAdapter;
import com.Goderium.BridgeNH.client.nei.NeiControlAdapter;
import com.Goderium.BridgeNH.client.nei.NeiDataAdapter;
import com.Goderium.BridgeNH.client.nei.NeiItemControlAdapter;
import com.Goderium.BridgeNH.client.nei.NeiModifierHold;
import com.Goderium.BridgeNH.client.nei.NeiNativeRenderProvider;
import com.Goderium.BridgeNH.client.nei.NeiOverlayAdapter;
import com.Goderium.BridgeNH.client.nei.NeiPreviewProvider;
import com.Goderium.BridgeNH.client.nei.NeiViewAdapter;
import com.Goderium.BridgeNH.client.nei.TooltipModifiers;
import com.Goderium.BridgeNH.util.BridgeException;
import com.Goderium.BridgeNH.util.JsonData;
import com.google.gson.JsonObject;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.GuiScreen;
import org.lwjgl.input.Keyboard;

/** NEI actions on an already validated screen. The bridge owns player, window and input admission. */
final class NeiOperations {
    private final String sessionId;
    private final BackgroundControl background;
    private final NeiBookmarkAdapter bookmarks;

    NeiOperations(String sessionId, BackgroundControl background, NeiBookmarkAdapter bookmarks) {
        this.sessionId = sessionId;
        this.background = background;
        this.bookmarks = bookmarks;
    }

    JsonObject read(String operation, Minecraft client, GuiScreen screen, JsonObject args) {
        switch (operation) {
            case "nei.inspect": return NeiDataAdapter.inspect(client, screen, args);
            case "nei.view": return NeiViewAdapter.inspect(client, screen, args, sessionId);
            case "nei.bookmarks": return bookmarks.inspect(screen, client.theWorld, args);
            default: throw new BridgeException("unsupported", "Unknown NEI read.");
        }
    }

    JsonObject control(String operation, Minecraft client, GuiScreen screen, JsonObject args, boolean developer) {
        switch (operation) {
            case "nei.bookmark_action": return bookmarks.perform(screen, client.theWorld, args);
            case "nei.item_action": return NeiItemControlAdapter.perform(client, screen, args, developer);
            case "nei.preview_control": return preview(client, screen, args);
            case "nei.navigate": return navigate(client, screen, args);
            default: throw new BridgeException("unsupported", "Unknown NEI control.");
        }
    }

    private JsonObject preview(Minecraft client, GuiScreen previewScreen, JsonObject args) {
        NeiViewAdapter.validateContext(previewScreen, args, sessionId);
        if ("preview_render_capture".equals(JsonData.string(args, "action"))) {
            JsonObject capture = NeiNativeRenderProvider.capture(previewScreen, args);
            capture.addProperty("action", "preview_render_capture");
            capture.addProperty("contextToken", NeiViewAdapter.refreshCaptureContext(previewScreen, args, sessionId));
            capture.addProperty("contextRefreshed", true); capture.addProperty("requiresViewRefresh", false);
            capture.addProperty("currentScreenChanged", client.currentScreen != previewScreen);
            return capture;
        }
        JsonObject previewControl = NeiPreviewProvider.control(previewScreen, args);
        previewControl.addProperty("currentScreenChanged", client.currentScreen != previewScreen);
        finishNeiPreviewControl(previewControl);
        return previewControl;
    }

    static void finishNeiPreviewControl(JsonObject result) {
        boolean invalidate = result.get("currentScreenChanged").getAsBoolean()
                || !("set_camera".equals(JsonData.string(result, "action")) || "unchanged".equals(JsonData.string(result, "status")));
        if (invalidate) NeiViewAdapter.invalidateRendered();
        result.addProperty("requiresViewRefresh", invalidate);
        result.addProperty("contextPreserved", !invalidate);
    }

    private JsonObject navigate(Minecraft client, GuiScreen neiNavigationScreen, JsonObject args) {
        NeiControlAdapter.validateNavigation(args);
        if ("pause".equals(JsonData.string(args, "action"))) {
            if (!background.active(client)) throw new BridgeException("background_required", "NEI Shift hold requires full background takeover.");
            TooltipModifiers.probe();
            if (!TooltipModifiers.diagnostics().get("hookObserved").getAsBoolean()) throw new BridgeException("unsupported", "Actual Keyboard.isKeyDown hook is unavailable; no Shift hold installed.");
            int recipe = JsonData.integer(args, "index", 0, 100000);
            NeiOverlayAdapter.findWidget(neiNavigationScreen, recipe);
            Object world = client.theWorld, handler = ExpandedGuiApi.call(neiNavigationScreen, "getHandler");
            String view = LogicalGuiPointer.viewMarker(neiNavigationScreen);
            return NeiModifierHold.arm(recipe, args.has("ttl_ms") ? JsonData.integer(args, "ttl_ms", 100, 60000) : 15000,
                    () -> client.currentScreen == neiNavigationScreen && client.theWorld == world && client.thePlayer != null && !client.thePlayer.isDead && background.active(client)
                            && handler == ExpandedGuiApi.call(neiNavigationScreen, "getHandler") && view.equals(LogicalGuiPointer.viewMarker(neiNavigationScreen)));
        }
        if ("bookmark".equals(JsonData.string(args, "action")) && args.has("taskId"))
            return bookmarks.addRecipe(neiNavigationScreen, client.theWorld, args);
        return NeiControlAdapter.navigate(client, neiNavigationScreen, args);
    }
}
