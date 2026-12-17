package com.Goderium.BridgeNH.common.bridge;

import com.Goderium.BridgeNH.common.structure.BogoCreativeInput;
import com.Goderium.BridgeNH.util.BridgeException;
import com.Goderium.BridgeNH.util.JsonData;
import com.google.gson.JsonElement;
import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import java.util.Arrays;
import java.util.HashSet;
import java.util.Set;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.inventory.GuiContainer;
import net.minecraft.entity.player.EntityPlayer;
import net.minecraft.inventory.Container;
import net.minecraft.inventory.ContainerChest;
import net.minecraft.inventory.IInventory;
import net.minecraft.inventory.Slot;
import net.minecraft.item.Item;
import net.minecraft.item.ItemStack;
import net.minecraft.tileentity.TileEntity;

import static com.Goderium.BridgeNH.common.bridge.NativeGoals.object;
import static com.Goderium.BridgeNH.common.bridge.NativeGoals.point;
import static com.Goderium.BridgeNH.common.bridge.NativeGoals.require;

/** Normal single chests only. Read both owners before advancing a split, never retry a click. */
final class ChestDelivery {
    private final NativeGoals nativeOps;
    private String item;
    private int meta;
    private JsonObject block;
    private int window;
    private String screen;
    private Frame confirmedClient;

    ChestDelivery(NativeGoals ops) { nativeOps = ops; }

    static void validate(JsonObject args) {
        require(args.has("to") && args.get("to").isJsonObject(), "Supply a destination.");
        int take = JsonData.integer(args,"take",1,2304);
        JsonData.integer(args,"amount",1,take);
        require(args.has("sources") && args.get("sources").isJsonArray()
            && args.getAsJsonArray("sources").size() > 0 && args.getAsJsonArray("sources").size() <= 8,
            "Supply one to eight source positions.");
        Set<JsonObject> seen = new HashSet<>();
        seen.add(point(args.getAsJsonObject("to")));
        for (JsonElement source : args.getAsJsonArray("sources"))
            require(source.isJsonObject() && seen.add(point(source.getAsJsonObject())), "Chest positions must be distinct.");
    }

    static final class Frame {
        final int[] counts;
        final String[] identities;
        final int split, cursor;
        Frame(int[] counts, String[] identities, int split, int cursor) {
            this.counts=counts; this.identities=identities; this.split=split; this.cursor=cursor;
        }
        int count(boolean player) {
            int n=0;
            for (int i=player?split:0;i<(player?counts.length:split);i++) n+=Math.max(0,counts[i]);
            return n;
        }
        boolean same(Frame other) {
            return cursor==other.cursor && sameSlots(other);
        }
        boolean sameSlots(Frame other) {
            return split==other.split && Arrays.equals(counts,other.counts)
                && Arrays.equals(identities,other.identities);
        }
    }

    private boolean exact(ItemStack value) {
        return value != null && !value.hasTagCompound() && value.getMetadata()==meta
            && item != null && item.equals(String.valueOf(Item.itemRegistry.getNameForObject(value.getItem())));
    }

    private Frame read(EntityPlayer player, boolean server) {
        Container container=player.openContainer;
        require(container != null && container.getClass()==ContainerChest.class && container.windowId==window,
            "Chest window changed.");
        IInventory lower=((ContainerChest)container).getLowerChestInventory();
        if (server) {
            require(lower instanceof TileEntity,"Only ordinary single chests are supported.");
            TileEntity tile=(TileEntity)lower;
            require(tile.getWorld()==player.worldObj && tile.xCoord==block.get("x").getAsInt()
                && tile.yCoord==block.get("y").getAsInt() && tile.zCoord==block.get("z").getAsInt()
                && player.worldObj.getTileEntity(tile.xCoord,tile.yCoord,tile.zCoord)==tile && container.canInteractWith(player),
                "Wrong chest or no longer in reach.");
        }
        int n=lower.getSizeInventory();
        require(n==27 && container.inventorySlots.size()==n+36,"Unsupported chest layout.");
        int[] counts=new int[n+36];
        String[] identities=new String[counts.length];
        for (int i=0;i<counts.length;i++) {
            Slot slot=container.getSlot(i);
            require(slot.slotNumber==i && slot.isHere(i<n ? lower : player.inventory,slot.getSlotIndex()),"Slot owner changed.");
            ItemStack stack=slot.getStack();
            if (stack==null) continue;
            identities[i]=String.valueOf(Item.itemRegistry.getNameForObject(stack.getItem()))+"@"+stack.getMetadata()+"/"+stack.stackSize
                + (stack.hasTagCompound() ? stack.getTagCompound().toString() : "");
            counts[i]=exact(stack) ? stack.stackSize : -1;
        }
        ItemStack cursor=player.inventory.getItemStack();
        return new Frame(counts,identities,n,cursor==null ? 0 : exact(cursor) ? cursor.stackSize : -1);
    }

    private Frame local() {
        Minecraft mc=Minecraft.getMinecraft();
        require(mc.currentScreen!=null && screen.equals(nativeOps.screen()),"Chest screen changed.");
        return read(mc.thePlayer,false);
    }

    private Frame sync(ChestExchange plan) throws Exception {
        long end=System.nanoTime()+3000000000L;
        do {
            Frame authority=nativeOps.server(p -> read(p,true));
            Frame observed=nativeOps.client(this::local);
            if (last!=null && last.get("windowId").getAsInt()==window) {
                last.add("server",summary(authority,lastSlot));
                last.add("client",summary(observed,lastSlot));
            }
            if (plan==null ? authority.cursor==0 && authority.same(observed) : plan.confirm(authority,observed)) {
                confirmedClient=observed;
                return authority;
            }
            if (plan!=null && plan.needsRefresh(authority,observed)) {
                boolean resent=nativeOps.server(player -> {
                    Frame current=read(player,true);
                    Container open=player.openContainer;
                    return !player.isChangingQuantityOnly && open.getCanCraft(player)
                        && plan.refresh(authority,current,observed,() -> player.sendContainerToPlayer(open));
                });
                if (resent) last.addProperty("containerResent",true);
            }
            Thread.sleep(35);
        } while (System.nanoTime()<end);
        throw new BridgeException("inventory_sync_unknown","No matching client/server inventory. Read back before continuing.");
    }

    private Frame bind(JsonObject target, JsonObject gui) throws Exception {
        block=point(target);
        lastSlot=-1;
        window=JsonData.integer(gui,"windowId",1,255);
        screen=JsonData.string(gui,"screenId");
        return sync(null);
    }

    JsonObject synchronizedWindow(JsonObject target, JsonObject gui) throws Exception {
        Frame confirmed=bind(target,gui);
        JsonObject result=nativeOps.gui();
        require(screen.equals(NativeGoals.text(result,"screenId")) && nativeOps.client(this::local).same(confirmed),
            "Chest changed while reading.");
        result.addProperty("serverConfirmed",true);
        return result;
    }

    private final JsonArray clicks = new JsonArray();
    private int sourceIndex = -1;
    private int clickIndex;
    private JsonObject last;
    private int lastSlot = -1;

    static JsonObject summary(Frame f, int slot) {
        JsonObject counts = object("player",f.count(true),"chest",f.count(false),"cursor",f.cursor);
        if (slot>=0 && slot<f.counts.length) counts.addProperty("slotCount",f.counts[slot]);
        return counts;
    }

    private Frame readServer(EntityPlayer player) {
        require(player.getUniqueID().toString().equals(nativeOps.context.get("actor").getAsString())
            && player.dimension==nativeOps.context.get("dimension").getAsInt() && !player.isDead, "Actor changed.");
        return read(player,true);
    }

    static void reportCursors(JsonObject result, Frame server, Frame client) {
        if (server!=null) result.addProperty("serverCursor",server.cursor);
        else result.remove("serverCursor");
        if (client!=null) result.addProperty("clientCursor",client.cursor);
        else result.remove("clientCursor");
        boolean matched=server!=null && client!=null && server.cursor>=0 && server.cursor==client.cursor;
        boolean synced=matched && server.sameSlots(client);
        result.addProperty("cursorSynchronized",matched);
        result.addProperty("inventorySynchronized",synced);
        result.addProperty("cursorEmpty",synced && server.cursor==0);
    }

    Frame reconcileServer() {
        JsonObject effects=nativeOps.effects;
        effects.addProperty("sourceIndex",sourceIndex);
        effects.addProperty("clickCount",clickIndex);
        if (last!=null && last.get("windowId").getAsInt()==window) effects.add("lastClick",last);
        effects.add("clicks",clicks);
        Frame authority=null;
        if (block!=null) {
            effects.add("chest",block);
            effects.addProperty("observedWindow",window);
            try {
                authority=nativeOps.observeChestServer(this::readServer);
                effects.add("serverCounts",summary(authority,lastSlot));
            } catch (Exception | LinkageError unavailable) {
                effects.addProperty("serverCounts","unavailable");
                if (unavailable instanceof InterruptedException) Thread.currentThread().interrupt();
            }
        }
        // Keep conservative flags even if the later client observation times out.
        reportCursors(effects,authority,null);
        return authority;
    }

    void reconcileClient(JsonObject state, Frame authority) {
        Frame observed=null;
        if (block!=null) {
            try {
                observed=local();
                state.add("clientCounts",summary(observed,lastSlot));
            } catch (RuntimeException | LinkageError unavailable) {
                state.addProperty("clientCounts","unavailable");
            }
        }
        reportCursors(state,authority,observed);
    }

    private void prepare(ChestExchange.Step first) {
        Minecraft mc=Minecraft.getMinecraft();
        Container open=mc.thePlayer.openContainer;
        require(mc.currentScreen instanceof GuiContainer && ((GuiContainer)mc.currentScreen).inventorySlots==open
            && open.getClass()==ContainerChest.class && open.windowId==window && screen.equals(nativeOps.screen()),
            "Chest changed before input preparation.");
        GuiContainer current=(GuiContainer)mc.currentScreen;
        Slot slot=open.getSlot(first.slot);
        // Use the same neutral input path as gui.slot_click. Never write a mod's takeability flag.
        BogoCreativeInput.prepareSlotClick(current,slot,mc.thePlayer);
        require(mc.currentScreen==current && current.inventorySlots==open && mc.thePlayer.openContainer==open
            && open.windowId==window && open.getSlot(first.slot)==slot && slot.slotNumber==first.slot,
            "Chest changed during input preparation.");
        require(slot.canTakeStack(mc.thePlayer),"Chest slot is not ready for native input.");
    }

    private void dispatch(ChestExchange.Step step) {
        lastSlot=step.slot;
        last=object("number",++clickIndex,"sourceIndex",sourceIndex,"windowId",window,"slot",step.slot,
            "method",step.mode==1?"shift":step.button==1?"right":"left",
            "expected",object("slotCount",step.count,"cursor",step.cursor,"player",step.player,"chest",step.chest));
        if (clicks.size()==64) clicks.remove(0);
        clicks.add(last);
        Minecraft mc=Minecraft.getMinecraft();
        nativeOps.job.markWrite();
        mc.playerController.windowClick(window,step.slot,step.button,step.mode,mc.thePlayer);
    }

    private Frame exchange(Frame initial,boolean deposit,int quantity,int limit) throws Exception {
        ChestExchange plan=new ChestExchange(initial,deposit,quantity,limit);
        while (true) {
            nativeOps.client(() -> {
                int prior=clickIndex;
                plan.dispatch(() -> {
                    Frame observed=local();
                    if (clickIndex!=prior) last.add("predicted",summary(observed,lastSlot));
                    return observed;
                },this::prepare,this::dispatch);
                return null;
            });
            Frame confirmed=sync(plan);
            last.addProperty("serverConfirmed",true);
            if (plan.complete()) return confirmed;
        }
    }

    static int capacity(Frame frame, boolean deposit, int maxStack) {
        int capacity = 0;
        for (int i=deposit ? 0 : frame.split; i<(deposit ? frame.split : frame.counts.length); i++) {
            if (frame.counts[i]>=0) capacity += Math.max(0, maxStack-frame.counts[i]);
        }
        return capacity;
    }

    static int source(int[] slots, int start, int end, int needed) {
        int first=-1;
        for (int i=start;i<end;i++) {
            if (slots[i]>0 && slots[i]<=needed) return i;
            if (slots[i]>0 && first<0) first=i;
        }
        return first;
    }

    interface Clicks {
        Frame click(Frame before, int slot, int button, int mode, int expectedSlot, int expectedCursor,
                int expectedPlayer, int expectedChest) throws Exception;
    }

    private int stackLimit(int slot) throws Exception {
        return nativeOps.client(() -> {
            local();
            Slot source = Minecraft.getMinecraft().thePlayer.openContainer.getSlot(slot);
            require(exact(source.getStack()), "Source changed.");
            return Math.min(64, source.getStack().getMaxStackSize());
        });
    }

    private Frame move(Frame f, boolean deposit, int quantity) throws Exception {
        if (quantity == 0) return f;
        int slot = source(f.counts, deposit ? f.split : 0, deposit ? f.counts.length : f.split, quantity);
        require(slot >= 0, "Insufficient exact untagged items.");
        int limit=stackLimit(slot);
        require(capacity(f,deposit,limit)>=quantity,"Insufficient destination capacity.");
        for (int left=quantity; left>0;) {
            slot=source(f.counts,deposit ? f.split : 0,deposit ? f.counts.length : f.split,left);
            require(slot>=0,"Insufficient exact untagged items.");
            int part=Math.min(f.counts[slot],left);
            f=exchange(f,deposit,part,limit);
            left-=part;
        }
        return f;
    }

    static Frame transfer(Frame f, boolean deposit, int quantity, int maxStack, Clicks clicks) throws Exception {
        require(capacity(f,deposit,maxStack)>=quantity,"Insufficient destination capacity.");
        int sign=deposit ? -1 : 1;
        for (int left=quantity;left>0;) {
            int slot=source(f.counts,deposit ? f.split : 0,deposit ? f.counts.length : f.split,left);
            require(slot>=0,"Insufficient exact untagged items.");
            int available=f.counts[slot], part=Math.min(left,available);
            int player=f.count(true), chest=f.count(false);
            if (part==available) {
                f=clicks.click(f,slot,0,1,0,0,player+sign*part,chest-sign*part);
            } else {
                // Reserve one empty destination before picking up. Put back the remainder once.
                int dst=-1;
                for (int i=deposit ? 0 : f.split;i<(deposit ? f.split : f.counts.length);i++)
                    if (f.counts[i]==0) { dst=i; break; }
                require(dst>=0,"A free destination slot is needed to split a stack.");
                boolean half=part==(available+1)/2;
                int cursor=half ? part : available;
                if (deposit) player-=cursor; else chest-=cursor;
                f=clicks.click(f,slot,half?1:0,0,available-cursor,cursor,player,chest);
                // For a large split return the smaller remainder to the source first.
                if (!half && available-part<part) {
                    int returned=0;
                    while (cursor>part) {
                        returned++; cursor--;
                        if (deposit) player++; else chest++;
                        f=clicks.click(f,slot,1,0,returned,cursor,player,chest);
                    }
                    if (deposit) chest+=part; else player+=part;
                    f=clicks.click(f,dst,0,0,part,0,player,chest);
                    left-=part;
                    continue;
                }
                int placed=0;
                while (placed<part) {
                    int count=half ? part : 1;
                    placed+=count; cursor-=count;
                    if (deposit) chest+=count; else player+=count;
                    f=clicks.click(f,dst,half?0:1,0,placed,cursor,player,chest);
                }
                if (cursor>0)
                    f=clicks.click(f,slot,0,0,cursor,0,player+(deposit?cursor:0),chest+(deposit?0:cursor));
            }
            left-=part;
        }
        return f;
    }

    JsonObject deliver(JsonObject args) throws Exception {
        item=GoalTasks.id(args,"item");
        meta=args.has("meta") ? JsonData.integer(args,"meta",0,32767) : 0;
        int take=args.get("take").getAsInt(), amount=args.get("amount").getAsInt();
        int moved=0, initial=-1, index=0;
        JsonArray withdrawals = new JsonArray();
        for (JsonElement source:args.getAsJsonArray("sources")) {
            JsonObject target=source.getAsJsonObject();
            sourceIndex=index;
            last=null; block=null;
            nativeOps.effects.addProperty("confirmedTaken",moved);
            nativeOps.job.progress("withdraw");
            Frame current;
            if (initial < 0 && args.has("windowId")) {
                current=bind(target,args);
                if (args.has("slot")) {
                    int slot=JsonData.integer(args,"slot",0,current.split-1);
                    require(current.counts[slot] == args.getAsJsonObject("guard").getAsJsonObject("item").get("count").getAsInt(),
                        "Referenced source stack changed.");
                }
            } else current=bind(target,nativeOps.open(target));
            if (initial<0) initial=current.count(true);
            require(current.count(true)==initial+moved,"Player inventory changed between sources.");
            int part=Math.min(take-moved,current.count(false));
            Frame after=move(current,false,part);
            withdrawals.add(object("source",index++,"before",current.count(false),"after",after.count(false),"taken",part));
            moved+=part;
            require(after.count(true)==initial+moved && after.cursor==0,"Withdrawal not balanced.");
            if (moved==take) break;
        }
        require(moved==take,"Sources exhausted. Reconcile collected items.");
        nativeOps.effects.addProperty("confirmedTaken",moved);
        sourceIndex=-1;
        last=null; block=null;
        nativeOps.job.progress("deposit");
        JsonObject target=args.getAsJsonObject("to");
        Frame before=bind(target,nativeOps.open(target));
        require(before.count(true)==initial+take,"Inventory changed before deposit.");
        Frame after=move(before,true,amount);
        require(after.count(false)==before.count(false)+amount && after.count(true)==initial+take-amount
            && after.cursor==0,"Delivery not balanced.");
        JsonObject result=object("moved",moved,"delivered",amount,"retained",take-amount,"playerBefore",initial,
            "playerAfter",after.count(true),"serverConfirmed",true,"clientConfirmed",true,
            "withdrawals",withdrawals,"clickCount",clickIndex,"clicks",clicks,"destinationBefore",before.count(false),"destinationAfter",after.count(false));
        reportCursors(result,after,confirmedClient);
        return result;
    }
}
