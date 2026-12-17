package com.Goderium.BridgeNH.common.bridge;

import com.Goderium.BridgeNH.client.lifecycle.WorldLifecycle;
import com.Goderium.BridgeNH.util.BridgeException;
import com.Goderium.BridgeNH.util.JsonData;
import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import java.util.concurrent.Callable;
import java.util.concurrent.ExecutionException;
import java.util.function.Predicate;
import net.minecraft.client.Minecraft;
import net.minecraft.entity.player.EntityPlayerMP;

/** Bounded client workflows. Only queue callbacks touch a live player or screen. */
final class NativeGoals {
    private final GameBridge bridge;
    final GoalTasks.Job job;
    final JsonObject context;

    NativeGoals(GameBridge bridge, GoalTasks.Job job) {
        this.bridge = bridge;
        this.job = job;
        context = job.args.getAsJsonObject("context");
    }

    static JsonObject object(Object... pairs) {
        JsonObject value = new JsonObject();
        for (int i = 0; i < pairs.length; i += 2) {
            String key = (String) pairs[i];
            Object part = pairs[i + 1];
            if (part instanceof JsonElement) value.add(key, (JsonElement) part);
            else if (part instanceof Boolean) value.addProperty(key, (Boolean) part);
            else if (part instanceof Number) value.addProperty(key, (Number) part);
            else value.addProperty(key, (String) part);
        }
        return value;
    }

    static void require(boolean ok, String reason) {
        if (!ok) throw new BridgeException("goal_precondition", reason);
    }

    static JsonObject point(JsonObject a) {
        return object("x", JsonData.integer(a,"x",-30000000,30000000),
            "y",JsonData.integer(a,"y",0,255),"z",JsonData.integer(a,"z",-30000000,30000000));
    }

    /** Called on the owning thread after the common policy and reference checks. */
    static void admit(Minecraft client, String op, JsonObject args, JsonObject reference, String session,
            long release, long epoch, long revision, boolean integrated) {
        if (!session.equals(GoalTasks.id(args,"session")))
            throw new BridgeException("stale_session","Client session changed.");
        GoalTasks.id(args,"owner");
        if (GoalTasks.CONTROL.equals(op)) return;
        if (reference == null || !op.equals(JsonData.string(reference,"operation"))
                || release != JsonData.nonnegativeLong(reference,"release"))
            throw new BridgeException("stale_reference","A verified context is required.");
        require(integrated && client.theWorld != null && client.thePlayer != null && !client.thePlayer.isDead,
            "Native goals require a live player in an integrated world.");
        if (!GoalTasks.READ.equals(op)) GoalTasks.id(args,"requestId");
        if (reference.has("block")) {
            JsonObject pos = point(reference.getAsJsonObject("block"));
            require(pos.equals(point(args)), "Goal coordinates differ from the observed block.");
        }
        JsonObject target = WorldLifecycle.target(client);
        args.add("context", object("expectedSessionId",session,"expectedWorld",JsonData.string(target,"expectedWorld"),
            "dimension",client.thePlayer.dimension,"actor",client.thePlayer.getUniqueID().toString(),
            "creative",client.thePlayer.capabilities.isCreativeMode,"epoch",epoch,"release",release,"policyRev",revision));
        args.add("guard",reference.deepCopy());
        validate(args);
    }

    static void validate(JsonObject args) {
        String goal = JsonData.string(args,"goal");
        if (goal.equals("interact.open") || goal.equals("observe.at") || goal.startsWith("ae.")) point(args);
        if (goal.equals("inventory.deliver")) {
            ChestDelivery.validate(args);
            if (args.has("windowId") || args.has("slot")) {
                JsonObject guard = args.getAsJsonObject("guard");
                require(guard != null && args.has("screenId") && args.get("screenId").equals(guard.get("screenId"))
                    && args.has("windowId") && args.get("windowId").equals(guard.get("windowId"))
                    && (!args.has("slot") || args.get("slot").equals(guard.get("slot")) && guard.has("item")),
                    "Missing chest identity.");
                if (args.has("slot")) {
                    JsonObject stack = guard.getAsJsonObject("item");
                    require(args.has("item") && args.get("item").equals(stack.get("registryName"))
                        && args.has("meta") && args.get("meta").equals(stack.get("metadata")),
                        "Item differs from the referenced stack.");
                }
            }
        }
        if (goal.equals("ae.setup") || goal.equals("gui.set")) {
            require(args.has("settings") || args.has("priority"),"Supply settings or priority.");
            if (args.has("settings")) require(args.get("settings").isJsonObject(),"Expected a settings map.");
        }
        if (goal.equals("move.arrive") || args.has("stand")) {
            JsonObject feet = goal.equals("move.arrive") ? args : args.getAsJsonObject("stand");
            for (String axis : new String[]{"x", "y", "z"}) JsonData.number(feet, axis, -30000000, 30000000);
        }
        if (goal.equals("nei.remove")) GoalTasks.id(args,"groupRef");
        if (goal.equals("ae.craft")) JsonData.integer(args,"amount",1,64);
        if (goal.equals("nei.recipe") && args.has("name")) {
            if (args.has("item") || args.has("meta") || JsonData.string(args,"name").trim().isEmpty()
                    || JsonData.string(args,"name").length()>96)
                throw new BridgeException("invalid_args","Supply one localized name or item and meta.");
        } else if (goal.equals("ae.craft") || goal.equals("nei.recipe") || goal.equals("inventory.deliver")) {
            GoalTasks.id(args,"item");
            if (args.has("meta")) JsonData.integer(args,"meta",0,32767);
        }
        if (goal.equals("nei.recipe") && (args.has("machine") || flag(args,"bookmark"))) GoalTasks.id(args,"machine");
        if (args.has("part")) {
            require(args.get("part").isJsonObject(), "Expected an ME part identity.");
            JsonObject part=args.getAsJsonObject("part");
            JsonData.integer(part,"side",0,5);
            JsonData.string(part,"registryName");
            JsonData.integer(part,"metadata",0,32767);
        }
        if (goal.equals("gui.dismiss") || goal.equals("gui.set")) GoalTasks.id(args,"screenId");
    }

    <T> T client(Callable<T> read) throws ExecutionException, InterruptedException {
        return bridge.goalTick(job,false,read);
    }

    <T> T server(java.util.function.Function<EntityPlayerMP,T> read) throws ExecutionException, InterruptedException {
        return bridge.goalTick(job,true,() -> {
            EntityPlayerMP actor = bridge.goalServerPlayer();
            require(actor.getUniqueID().toString().equals(context.get("actor").getAsString())
                && actor.dimension == context.get("dimension").getAsInt() && !actor.isDead, "Server actor changed.");
            return read.apply(actor);
        });
    }

    JsonObject step(String operation, JsonObject args) throws ExecutionException, InterruptedException {
        return bridge.goalStep(job,operation,args);
    }

    JsonObject write(String operation, JsonObject args) throws ExecutionException, InterruptedException {
        job.markWrite();
        return step(operation,args);
    }

    JsonObject await(Callable<JsonObject> read, Predicate<JsonObject> ready) throws Exception {
        return await(read,ready,4500);
    }

    JsonObject await(Callable<JsonObject> read, Predicate<JsonObject> ready, int millis) throws Exception {
        long end = System.nanoTime() + millis * 1000000L;
        do {
            job.check();
            JsonObject value = read.call();
            if (ready.test(value)) return value;
            Thread.sleep(40);
        } while (System.nanoTime() < end);
        throw new BridgeException("sync_timeout", "No matching observation. Do not replay submitted actions.");
    }

    static boolean flag(JsonObject value, String key) {
        return value.has(key) && value.get(key).isJsonPrimitive() && value.get(key).getAsBoolean();
    }

    JsonObject executeRead(JsonObject args) throws ExecutionException, InterruptedException {
        String goal = JsonData.string(args, "goal");
        JsonObject result;
        switch (goal) {
            case "observe.at": result = step("world.inspect", point(args)); break;
            case "gui.window": result = gui(); break;
            case "inventory.slots": result = step("inventory.inspect",object()); break;
            case "ae.host": result = new AeGoals(this,args).configuration(); break;
            default: throw new BridgeException("invalid_args","Unknown read.");
        }
        result.addProperty("goal",goal);
        return result;
    }

    JsonObject bookmark(JsonObject action,Object handler) throws ExecutionException, InterruptedException {
        return bridge.bookmarkGoal(job,action,handler,effects);
    }

    <T> T observeChestServer(java.util.function.Function<EntityPlayerMP,T> remote)
            throws ExecutionException, InterruptedException {
        return bridge.goalObservation(job,true,() -> remote.apply(bridge.goalServerPlayer()));
    }

    final JsonObject effects = new JsonObject();
    ChestDelivery delivery;
    String recipeScreen;

    private JsonObject reconcile() {
        ChestDelivery.Frame authority = delivery == null ? null : delivery.reconcileServer();
        try {
            JsonObject observed = bridge.goalObservation(job, false, () -> {
                Minecraft mc = Minecraft.getMinecraft();
                String id = screen();
                JsonObject state = object("screenId",id,"screenOpen",!id.isEmpty());
                if (recipeScreen != null)
                    state.addProperty("guiChanged",flag(effects,"guiChanged") || !id.equals(recipeScreen));
                if (delivery == null) state.addProperty("cursorEmpty",mc.thePlayer.inventory.getItemStack()==null);
                else delivery.reconcileClient(state,authority);
                if (!id.isEmpty()) {
                    state.addProperty("screen",mc.currentScreen.getClass().getName());
                    if (mc.thePlayer.openContainer != null) state.addProperty("windowId",mc.thePlayer.openContainer.windowId);
                }
                return state;
            });
            for (java.util.Map.Entry<String,JsonElement> e:observed.entrySet()) effects.add(e.getKey(),e.getValue());
        } catch (Exception | LinkageError unavailable) {
            effects.addProperty("readback","unavailable");
            if (unavailable instanceof InterruptedException) Thread.currentThread().interrupt();
        }
        return effects;
    }

    JsonObject execute(JsonObject args) throws Exception {
        job.readback = this::reconcile;
        validate(args);
        args=bridge.startGoal(job,args,effects);
        String goal = JsonData.string(args,"goal");
        JsonObject result;
        switch (goal) {
            case "move.arrive": result = teleport(args); break;
            case "interact.open":
                if (args.has("stand")) {
                    close();
                    teleport(args.getAsJsonObject("stand"));
                    JsonObject moved=args;
                    args=client(() -> AeGoals.resolveAt(Minecraft.getMinecraft(),moved,effects));
                }
                result = open(args);
                if ("net.minecraft.client.gui.inventory.GuiChest".equals(text(result,"screen"))) {
                    delivery = new ChestDelivery(this);
                    result = delivery.synchronizedWindow(args, result);
                }
                break;
            case "gui.dismiss": result = write("gui.close", object("screenId",args.get("screenId"))); break;
            case "gui.set":
                JsonObject view = step("ae.inspect", object("screenId",args.get("screenId"),"scope","owner"));
                JsonObject host = view.getAsJsonObject("state").getAsJsonObject("owner").deepCopy();
                require(context.get("dimension").equals(host.get("dimension")), "Host dimension changed.");
                for (String key : new String[]{"priority", "settings"})
                    if (args.has(key)) host.add(key,args.get(key));
                result = new AeGoals(this,host).configure();
                break;
            case "inventory.deliver":
                delivery = new ChestDelivery(this);
                result = delivery.deliver(args);
                break;
            case "nei.recipe": case "nei.remove": result = new RecipeGoals(this).run(args); break;
            case "ae.setup": result = new AeGoals(this,args).configure(); break;
            case "ae.craft": result = new AeGoals(this,args).craft(); break;
            default: throw new BridgeException("invalid_args","Unknown write goal.");
        }
        if ("gui.set".equals(goal) || "ae.setup".equals(goal) || "ae.craft".equals(goal)) {
            // Reopening and pickup can both replace the original container. Never reuse its ID.
            try {
                JsonObject window=client(() -> {
                    Minecraft mc=Minecraft.getMinecraft();
                    return GuiSnapshot.window(mc.currentScreen,screen(),mc.thePlayer.openContainer);
                });
                for (java.util.Map.Entry<String,JsonElement> entry:window.entrySet())
                    result.add(entry.getKey(),entry.getValue());
            } catch (ExecutionException | BridgeException unavailable) {
                // Preserve a proven order or configuration if only the extra observation failed.
                job.check();
                result.addProperty("screenObservationUnavailable",true);
            }
        }
        if (args.has("part")) result.add("part",args.get("part"));
        result.addProperty("goal",goal);
        return result;
    }

    JsonObject bound() {
        return object("expectedSessionId",context.get("expectedSessionId"),"expectedWorld",context.get("expectedWorld"),
            "dimension",context.get("dimension"));
    }

    String screen() { return bridge.goalScreen(); }

    JsonObject gui() throws ExecutionException, InterruptedException {
        return step("gui.inspect",object());
    }

    static String text(JsonObject data, String key) {
        return data.has(key) && data.get(key).isJsonPrimitive() ? data.get(key).getAsString() : "";
    }

    void close() throws Exception {
        String screen = client(bridge::goalScreen);
        if (screen.isEmpty()) return;
        require(client(() -> Minecraft.getMinecraft().thePlayer.inventory.getItemStack() == null), "Cursor is occupied.");
        write("gui.close",object("screenId",screen));
        await(this::gui, value -> text(value,"screenId").isEmpty());
    }

    JsonObject teleport(JsonObject position) throws Exception {
        JsonObject args = bound();
        for (String key : new String[]{"x","y","z"}) args.addProperty(key,JsonData.number(position,key,-30000000,30000000));
        JsonObject result = write("dev.teleport",args);
        require(flag(result,"serverArrivalConfirmed") && flag(result,"clientSyncObserved"),"Teleport not confirmed.");
        return result;
    }

    private JsonObject plan(JsonObject target, boolean current) throws Exception {
        JsonArray targets = new JsonArray();
        targets.add(target);
        JsonObject args = target.deepCopy();
        args.add("targets",targets);
        args.add("expectedWorld",context.get("expectedWorld"));
        args.add("dimension",context.get("dimension"));
        args.addProperty("intent","use");
        args.addProperty("pattern","surround");
        args.addProperty("useNormalReach",true);
        args.addProperty("requireFlying",false);
        args.addProperty("maxDistance",32);
        args.addProperty("movementStrategy","tp");
        args.addProperty("currentOnly",current);
        JsonObject plan = step("player.plan_approach",args);
        require("ready".equals(text(plan,"status")) && plan.has("selected"),"No verified stand for target.");
        return plan.getAsJsonObject("selected");
    }

    JsonObject open(JsonObject target) throws Exception {
        close();
        int slot = client(() -> {
            net.minecraft.entity.player.InventoryPlayer inventory = Minecraft.getMinecraft().thePlayer.inventory;
            require(inventory.getItemStack() == null, "Cursor is occupied.");
            if (inventory.getCurrentItem() == null) return -1;
            for (int i=0;i<9;i++) if (inventory.getStackInSlot(i)==null) return i;
            throw new BridgeException("empty_hand_required","Prepare an empty hotbar slot.");
        });
        if (slot >= 0) write("player.hotbar",object("slot",slot));
        JsonObject block = point(target);
        effects.add("openTarget",block.deepCopy());
        if (target.has("part")) {
            JsonObject observed = step("world.inspect",point(target));
            JsonArray sides = new JsonArray();
            sides.add(JsonData.integer(target.getAsJsonObject("part"),"side",0,5));
            block.add("allowedSides", sides);
            block.add("targetIdentity",object("registryName",observed.get("registryName"),
                "metadata",observed.get("metadata"),"part",target.get("part")));
        }
        JsonObject chosen = plan(block,false);
        if (flag(chosen,"moveRequired")) {
            teleport(chosen.getAsJsonObject("feet"));
            chosen = plan(block,true);
            require(!flag(chosen,"moveRequired"), "Endpoint still out of reach.");
        }
        JsonObject view = chosen.getAsJsonArray("targetViews").get(0).getAsJsonObject();
        JsonObject use = point(target);
        use.addProperty("action","use");
        use.add("side",view.get("side"));
        if (target.has("part")) use.add("targetPart",target.get("part"));
        require(client(() -> Minecraft.getMinecraft().thePlayer.inventory.getCurrentItem()==null), "Hand changed.");
        write("player.interact",use);
        return await(this::gui, v -> !text(v,"screenId").isEmpty() && v.has("windowId") && flag(v,"openContainerMatches"));
    }
}
