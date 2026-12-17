package com.Goderium.BridgeNH.client.control;

import com.Goderium.BridgeNH.common.machine.GregTechAdapter;
import com.Goderium.BridgeNH.util.BridgeException;
import com.Goderium.BridgeNH.util.JsonData;
import com.google.gson.JsonObject;
import net.minecraft.block.Block;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.inventory.GuiContainer;
import net.minecraft.inventory.Container;
import net.minecraft.inventory.Slot;
import net.minecraft.item.Item;
import net.minecraft.item.ItemStack;
import net.minecraft.tileentity.TileEntity;

/** Resolves observations on the client thread. Never loads a chunk or opens a GUI. */
public final class ReferenceGuard {
    private Object world;
    private volatile long epoch;

    public void observe(Object current) {
        if (world != current) {
            world = current;
            epoch++;
        }
    }

    public long epoch() { return epoch; }

    private static void require(boolean condition) {
        if (!condition) throw new BridgeException("stale_reference", "Observe the current target again before acting.");
    }

    public void requireContext(JsonObject ref, String session, long policyRevision) {
        if (!session.equals(JsonData.string(ref,"session")) || epoch!=JsonData.nonnegativeLong(ref,"epoch"))
            throw new BridgeException("stale_reference","Session or world changed. Observe the target again.");
        if (policyRevision!=JsonData.nonnegativeLong(ref,"policyRev"))
            throw new BridgeException("stale_reference","Policy revision changed. Read the current policy and renew target or GUI references.");
    }

    public static void checkTarget(Minecraft client, JsonObject ref, String screenId) {
        require(client.theWorld != null && client.thePlayer != null
                && client.thePlayer.dimension == JsonData.integer(ref, "dimension", Integer.MIN_VALUE, Integer.MAX_VALUE));
        if (ref.has("screenId") && !screenId.equals(JsonData.string(ref,"screenId")))
            throw new BridgeException("stale_reference","Screen changed. Read mcb_gui op=window for a fresh windowRef.");
        if (ref.has("block")) {
            JsonObject b = ref.getAsJsonObject("block");
            int x = JsonData.integer(b, "x", -30000000, 30000000), y = JsonData.integer(b, "y", 0, 255);
            int z = JsonData.integer(b, "z", -30000000, 30000000);
            require(client.theWorld.blockExists(x, y, z));
            require(JsonData.string(b, "registryName").equals(Block.blockRegistry.getNameForObject(client.theWorld.getBlock(x, y, z)))
                    && client.theWorld.getBlockMetadata(x, y, z) == JsonData.integer(b, "metadata", 0, 15));
            if (b.has("tileClass") || b.has("metaTileId")) {
                TileEntity tile = client.theWorld.getTileEntity(x, y, z);
                require(tile != null && (!b.has("tileClass") || tile.getClass().getName().equals(JsonData.string(b, "tileClass"))));
                if (b.has("metaTileId")) {
                    JsonObject gt = GregTechAdapter.identity(tile);
                    require(gt != null && b.get("metaTileId").equals(gt.get("metaTileId")));
                }
            }
        }
        Container container = null;
        if (ref.has("windowId")) {
            require(client.currentScreen instanceof GuiContainer);
            container = ((GuiContainer) client.currentScreen).inventorySlots;
            if (container==null || container!=client.thePlayer.openContainer
                    || container.windowId!=JsonData.integer(ref,"windowId",0,32767))
                throw new BridgeException("stale_reference","Window changed. Read mcb_gui op=window and refresh stackRef.");
        }
        if (!ref.has("slot")) return;
        int index = JsonData.integer(ref, "slot", 0, 4095);
        ItemStack stack;
        if (container != null) {
            require(index < container.inventorySlots.size());
            stack = ((Slot) container.inventorySlots.get(index)).getStack();
        } else {
            require(index < client.thePlayer.inventory.getSizeInventory());
            stack = client.thePlayer.inventory.getStackInSlot(index);
        }
        JsonObject expected = ref.getAsJsonObject("item");
        require(stack != null && !stack.hasTagCompound()
                && JsonData.string(expected, "registryName").equals(Item.itemRegistry.getNameForObject(stack.getItem()))
                && stack.getMetadata() == JsonData.integer(expected, "metadata", 0, 32767)
                && stack.stackSize == JsonData.integer(expected, "count", 1, Integer.MAX_VALUE));
    }
}
