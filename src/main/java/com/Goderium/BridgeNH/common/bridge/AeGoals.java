package com.Goderium.BridgeNH.common.bridge;

import com.Goderium.BridgeNH.util.BridgeException;
import com.Goderium.BridgeNH.client.gui.ExpandedGuiApi;
import com.Goderium.BridgeNH.common.ae.AePartAdapter;
import net.minecraft.client.Minecraft;
import com.Goderium.BridgeNH.util.JsonData;
import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import java.util.Map;

import static com.Goderium.BridgeNH.common.bridge.NativeGoals.flag;
import static com.Goderium.BridgeNH.common.bridge.NativeGoals.object;
import static com.Goderium.BridgeNH.common.bridge.NativeGoals.point;
import static com.Goderium.BridgeNH.common.bridge.NativeGoals.require;
import static com.Goderium.BridgeNH.common.bridge.NativeGoals.text;

/** Configuration and order transitions reuse the native GUI, preview, order ledger and listener. */
final class AeGoals {
    private final NativeGoals ops;
    private final JsonObject target;
    private final JsonObject owner;

    AeGoals(NativeGoals ops, JsonObject target) {
        this.ops=ops;
        this.target=target;
        owner=point(target);
        owner.add("dimension",ops.context.get("dimension"));
        if (target.has("part")) owner.add("part",target.get("part"));
    }

    JsonObject configuration() throws java.util.concurrent.ExecutionException, InterruptedException {
        JsonObject where=point(target);
        where.addProperty("includeAe",true);
        JsonObject data=ops.step("world.inspect",where);
        require("integrated_server".equals(text(data,"source")) && data.has("ae"),"No authoritative ME host.");
        for (String coordinate : new String[]{"x","y","z","dimension"})
            require(owner.get(coordinate).equals(data.get(coordinate)),"ME host position changed.");
        if (target.has("part")) {
            boolean exact = false;
            if (data.has("parts")) for (JsonElement part : data.getAsJsonArray("parts"))
                if (part.equals(target.get("part"))) exact=true;
            require(exact,"ME part identity changed.");
        }
        int side=target.has("part") ? JsonData.integer(target.getAsJsonObject("part"),"side",0,5) : -1;
        JsonObject result=null;
        for (JsonElement row:data.getAsJsonObject("ae").getAsJsonArray("hosts")) {
            JsonObject host=row.getAsJsonObject();
            int mounted=host.has("mountingSide") ? host.get("mountingSide").getAsInt() : -1;
            if (mounted==side) {
                require(result==null,"Ambiguous host.");
                result=host.getAsJsonObject("configuration");
            }
        }
        require(result!=null && flag(result,"complete"),"No complete configuration for target.");
        result.add("owner",owner);
        return result;
    }

    private JsonObject view(JsonObject gui,String scope) throws Exception {
        return ops.step("ae.inspect",object("screenId",gui.get("screenId"),"scope",scope,"limit",128));
    }

    private JsonObject verify(JsonObject gui) throws Exception {
        require(owner.equals(view(gui,"owner").getAsJsonObject("state").get("owner")),"ME screen owner changed.");
        return gui;
    }

    private JsonObject screen(String name) throws Exception {
        return verify(ops.await(ops::gui,v -> ("appeng.client.gui.implementations."+name).equals(text(v,"screen"))
            && flag(v,"openContainerMatches"),"GuiCraftConfirm".equals(name) ? 60000 : 4500));
    }

    private void action(JsonObject gui,JsonObject change) throws Exception {
        change.add("screenId",gui.get("screenId"));
        ops.write("ae.action",change);
    }

    static boolean matches(JsonObject current, JsonObject requested) {
        JsonObject settings=current.getAsJsonObject("settings");
        if (requested.has("priority") && !requested.get("priority").equals(current.get("priority"))) return false;
        if (requested.has("settings"))
            for (Map.Entry<String,JsonElement> e:requested.getAsJsonObject("settings").entrySet())
                if (settings==null || !e.getValue().equals(settings.get(e.getKey()))) return false;
        return true;
    }

    JsonObject configure() throws Exception {
        JsonObject before=configuration();
        JsonObject settings=target.has("settings") ? target.getAsJsonObject("settings") : object();
        require(settings.entrySet().size()<=8,"Too many settings.");
        if (target.has("priority")) {
            JsonData.integer(target,"priority",Integer.MIN_VALUE,Integer.MAX_VALUE);
            require(before.has("priority"),"No priority on this host.");
        }
        for (Map.Entry<String,JsonElement> value:settings.entrySet()) {
            String key=value.getKey();
            require(before.getAsJsonObject("settings").has(key),"Setting unavailable on host.");
            GoalTasks.id(settings,key);
        }
        if (!matches(before,target)) {
            JsonObject gui=verify(ops.open(target));
            for (Map.Entry<String,JsonElement> entry:settings.entrySet()) {
                String key=entry.getKey();
                JsonElement previous=before.getAsJsonObject("settings").get(key);
                if (entry.getValue().equals(previous)) continue;
                ops.job.progress("setting."+key);
                ops.await(() -> view(gui,"configuration"),v -> previous.equals(v.getAsJsonObject("state").getAsJsonObject("settings").get(key)));
                action(gui,object("action","host_setting","setting",key,"expectedValue",previous,"value",entry.getValue()));
                ops.await(this::configuration,v -> entry.getValue().equals(v.getAsJsonObject("settings").get(key)));
            }
            if (target.has("priority") && !target.get("priority").equals(before.get("priority"))) {
                ops.job.progress("priority");
                action(gui,object("action","priority_open"));
                action(screen("GuiPriority"),object("action","priority_set","priority",target.get("priority")));
            }
            ops.await(this::configuration,v -> matches(v,target));
            ops.close();
        }
        JsonObject reopened=verify(ops.open(target));
        ops.await(() -> view(reopened,"configuration"),v -> matches(v.getAsJsonObject("state"),object("settings",settings)));
        JsonObject after=configuration();
        require(matches(after,target),"Reopened configuration does not match.");
        ops.close();
        return object("before",before,"after",after,"serverConfirmed",true);
    }

    private boolean item(JsonObject stack) {
        return stack!=null && text(target,"item").equals(text(stack,"registryName"))
            && stack.get("metadata").getAsInt()==(target.has("meta") ? target.get("meta").getAsInt():0)
            && stack.has("hasTag") && !flag(stack,"hasTag");
    }

    private JsonObject resource(JsonObject gui, Map<String,Long> stock) throws Exception {
        stock.clear();
        JsonObject found=null;
        int offset=0;
        for (int i=0;i<32;i++) {
            JsonObject page=ops.step("ae.inspect",object("screenId",gui.get("screenId"),"scope","terminal","offset",offset,"limit",128));
            require(!flag(page,"scanTruncated"),"Terminal scan incomplete.");
            for (JsonElement e:page.getAsJsonArray("entries")) {
                JsonObject entry=e.getAsJsonObject();
                if (!entry.has("item") || !entry.get("item").isJsonObject()) continue;
                JsonObject stack = entry.getAsJsonObject("item");
                if (stack.has("hasTag") && !flag(stack,"hasTag") && stack.has("registryName") && stack.has("metadata")) {
                    String key = text(stack,"registryName") + "@" + text(stack,"metadata");
                    stock.put(key, entry.get("amount").getAsLong());
                }
                if (item(stack)) {
                    require(found==null,"Ambiguous terminal item.");
                    found=entry;
                }
            }
            if (!flag(page,"hasMore")) return found;
            int next=page.get("nextOffset").getAsInt();
            require(next>offset,"Incomplete terminal page.");
            offset=next;
        }
        throw new BridgeException("limit_exceeded","Narrow the terminal view.");
    }

    /** Differences in the synchronized terminal view. Other network users may also change stock. */
    static JsonObject changes(Map<String,Long> before, Map<String,Long> after) {
        JsonArray rows = new JsonArray();
        java.util.Set<String> union = new java.util.LinkedHashSet<>(before.keySet());
        union.addAll(after.keySet());
        int changed = 0;
        for (String key : union) {
            long was = before.getOrDefault(key,0L), now = after.getOrDefault(key,0L);
            if (was == now) continue;
            if (changed++ < 4) rows.add(object("item",key,"before",Long.toString(was),"after",Long.toString(now)));
        }
        return object("source","visible_untagged_terminal","rows",rows,"omitted",Math.max(0,changed-4));
    }

    private JsonObject order(String action, JsonObject extra) throws Exception {
        JsonObject args=ops.bound();
        args.add("requestId",target.get("requestId"));
        args.addProperty("action",action);
        for (Map.Entry<String,JsonElement> e:extra.entrySet()) args.add(e.getKey(),e.getValue());
        return action.equals("status") ? ops.step("ae.order",args) : ops.write("ae.order",args);
    }

    /** Resolve visible parts on the client admission tick. The existing ray and owner checks
     * still verify the resolved part before use and before order submission. */
    static JsonObject resolveAt(Minecraft client, JsonObject target, JsonObject effects) {
        boolean craft="ae.craft".equals(text(target,"goal"));
        if (!craft && !"interact.open".equals(text(target,"goal"))) return target;
        JsonObject pos=point(target);
        int x=pos.get("x").getAsInt(),y=pos.get("y").getAsInt(),z=pos.get("z").getAsInt();
        if (!client.theWorld.blockExists(x,y,z)) {
            if (!craft && target.has("stand")) return target;
            throw new BridgeException("chunk_unloaded","Observe the loaded target before selecting a face.");
        }
        JsonObject observed=new JsonObject();
        if (ExpandedGuiApi.is(client.theWorld.getTileEntity(x,y,z),AePartAdapter.HOST)) {
            JsonArray terminals=new JsonArray();
            observed.add("parts",AePartAdapter.parts(client.theWorld,x,y,z,terminals));
            observed.add("terminalParts",terminals);
        }
        return resolvePart(target,observed,effects,craft);
    }

    /** Keep the original task declaration immutable for deduplication. */
    static JsonObject resolvePart(JsonObject target, JsonObject inspected, JsonObject effects, boolean craft) {
        JsonArray mounted=new JsonArray();
        if (inspected.has("parts")) for (JsonElement e:inspected.getAsJsonArray("parts"))
            if (JsonData.integer(e.getAsJsonObject(),"side",0,6)<6) mounted.add(e);
        JsonArray terminals=inspected.getAsJsonArray("terminalParts");
        JsonArray options=craft ? (terminals==null ? new JsonArray() : terminals) : mounted;
        if (target.has("part")) {
            for (JsonElement e:options) if (e.equals(target.get("part"))) return target;
            throw new BridgeException("stale_reference",
                "Mounted part changed. Read observe.at and select a current part.");
        }
        if (options.size()==0) {
            if (craft && inspected.has("parts"))
                throw new BridgeException("terminal_missing","No mounted ME terminal at this position.");
            return target;
        }
        if (options.size()!=1) {
            effects.add("parts",options.deepCopy());
            throw new BridgeException("ambiguous_part",
                "Select one mounted face using part={side,registryName,metadata}. Observe the block for current identities.");
        }
        JsonObject resolved=target.deepCopy();
        resolved.add("part",options.get(0).deepCopy());
        return resolved;
    }

    JsonObject craft() throws Exception {
        int amount=JsonData.integer(target,"amount",1,64);
        JsonObject terminal=verify(ops.open(target));
        Map<String,Long> before = new java.util.LinkedHashMap<>();
        JsonObject resource=ops.await(() -> resource(terminal,before),v -> v!=null && flag(v,"craftable"));
        String key = text(target,"item")+"@"+(target.has("meta") ? target.get("meta").getAsInt() : 0);
        require(!flag(resource,"identityTruncated") && resource.has("identityNbt"),"Incomplete terminal identity.");
        action(terminal,object("action","craft_open","resourceId",resource.get("resourceId")));
        JsonObject amountGui=screen("GuiCraftAmount");
        action(amountGui,object("action","craft_request","amount",Integer.toString(amount),"autoStart",false));
        ops.job.progress("preview");
        JsonObject confirm=screen("GuiCraftConfirm");
        JsonObject preview=ops.await(() -> view(confirm,"preview").getAsJsonObject("state"),v -> flag(v,"startReady"),60000);
        JsonObject request=preview.getAsJsonObject("requested");
        require(request!=null && resource.get("identityNbt").equals(request.get("identityNbt"))
            && Integer.toString(amount).equals(text(request,"amount")),"Preview identity or quantity changed.");
        JsonObject start=object("windowId",confirm.get("windowId"),"owner",owner,"amount",amount,
            "identityNbt",request.get("identityNbt"),"selectedCpuSerial",preview.get("selectedCpuSerial"));
        ops.job.progress("crafting");
        JsonObject receipt=order("start",start);
        while ("running".equals(text(receipt,"state"))) {
            ops.job.check();
            receipt=order("status",object("waitMillis",1000));
        }
        require("crafted".equals(text(receipt,"state")),"Craft did not reach the delivery phase.");
        ops.job.progress("delivery");
        JsonObject pickup=verify(ops.open(target));
        receipt=order("take",object("windowId",pickup.get("windowId"),"owner",owner));
        require("completed".equals(text(receipt,"state")) && receipt.has("craftingId"),"Delivery not confirmed.");
        JsonObject delivery=receipt.getAsJsonObject("delivery");
        require(flag(delivery,"serverConfirmed") && flag(delivery,"fullNbtConservation") && flag(delivery,"cursorEmpty")
            && item(delivery.getAsJsonObject("item")) && delivery.get("amount").getAsInt()==amount,"Missing native delivery evidence.");
        int slot=JsonData.integer(delivery,"slot",0,35);
        ops.await(() -> ops.step("inventory.inspect",object()),inv -> {
            if (!inv.has("cursorItem") || !inv.get("cursorItem").isJsonNull()) return false;
            for (JsonElement raw:inv.getAsJsonArray("slots")) {
                JsonObject row=raw.getAsJsonObject();
                if (row.get("index").getAsInt()==slot && row.get("item").isJsonObject()) {
                    JsonObject stack=row.getAsJsonObject("item");
                    return item(stack) && stack.get("count").getAsInt()==amount;
                }
            }
            return false;
        });
        JsonObject changes;
        try {
            Map<String,Long> after = new java.util.LinkedHashMap<>();
            ops.await(() -> resource(pickup,after), v -> v!=null && before.get(key).equals(after.get(key)));
            changes = changes(before,after);
            changes.addProperty("outputBefore", Long.toString(before.get(key)));
            changes.addProperty("outputAfter", Long.toString(after.get(key)));
        } catch (BridgeException | java.util.concurrent.ExecutionException e) {
            // The order and delivery have already been proven. Optional telemetry cannot undo them.
            ops.job.check();
            changes = object("source","visible_untagged_terminal","unavailable",true);
        }
        return object("craftingId",receipt.get("craftingId"),"state","completed","amount",amount,"stockChanges",changes,
            "slot",slot,"selectedCpuSerial",preview.get("selectedCpuSerial"),"clientConfirmed",true,
            "serverConfirmed",true,"native",receipt,"preview",preview);
    }
}
