package com.Goderium.BridgeNH.config;

import com.Goderium.BridgeNH.util.BridgeException;
import com.Goderium.BridgeNH.util.JsonData;
import com.Goderium.BridgeNH.common.bridge.RequestRegistry;
import com.google.gson.JsonPrimitive;

import com.google.gson.JsonObject;
import java.util.Arrays;
import java.util.HashSet;
import java.util.Set;

/** One policy boundary for authenticated RPC, independent of transport and GUI adapters. */
public final class OperationPolicyRules {
    private static Set<String> set(String text) { return new HashSet<String>(Arrays.asList(text.split(" "))); }
    private static final Set<String> CONTROL = set("bridge.health bridge.policy client.snapshot client.worlds client.load_world client.connect client.leave_world client.exit client.compaction_cursor client.background client.mouse client.unfocused client.diagnostics client.mods client.messages client.recording input.bindings world.scan_config agent.dialogue player.task");
    private static final Set<String> READ = set("registry.items registry.item registry.variants gui.inspect gui.tooltip gui.widgets inventory.inspect baubles.inspect nei.inspect nei.view nei.bookmarks research.read survival.gather_observe quest.progress survival.storage_count survival.storage_receipt waila.inspect ae.inspect state.diff client.screenshot world.inspect world.inspect_many world.scan world.entities world.spatial player.plan_approach player.flight_check");
    private static final Set<String> MACHINE = set("machine.inspect machine.capture world.structure world.tiles structure.goal ae.material_source");
    private static final Set<String> MOVE = set("player.remote_walk player.look player.hotbar player.navigate player.flight dev.teleport gui.open_inventory gui.open_pause_menu gui.open_baubles gui.close gui.pointer nei.open nei.navigate nei.preview_control");
    private static final Set<String> MUTATE = set("quest.step survival.storage_open survival.storage_move gui.chest_transfer player.world_mouse player.mine player.entity_interact player.interact player.place_block structure.survival_build gui.slot_click gui.transfer_whole_stack gui.virtual_mouse gui.click gui.key gui.widget_action ae.action nei.item_action nei.bookmark_action");
    private static final Set<String> CREATIVE_MUTATION = set("inventory.copy_block player.replace_owned_block");
    public static boolean control(String operation) { return CONTROL.contains(operation) || "client.window".equals(operation) || "client.window_action".equals(operation); }
    /** Reads and cleanup do not acquire input and may finish across a player handoff. */
    public static boolean observesOrReleases(String operation, JsonObject args) {
        if ("goal.v1.control".equals(operation) || "goal.v1.read".equals(operation)) return true;
        if ("player.flight_check".equals(operation)) return !"probe".equals(text(args, "action"));
        if (READ.contains(operation) || MACHINE.contains(operation) || RequestRegistry.readOnly(operation)) return true;
        switch (operation) {
            case "nei.export": return !"start".equals(text(args, "action"));
            case "client.recording": case "agent.dialogue": case "client.compaction_cursor": case "player.task": return true;
            case "ae.order": return "status".equals(text(args, "action"));
            case "world.scan_config": return args.entrySet().isEmpty();
            case "bridge.policy": case "player.follow":
                return !args.has("action") || "status".equals(text(args, "action"));
            case "gui.pointer": return "clear".equals(text(args, "action"));
            case "client.background": case "client.unfocused":
                return new JsonPrimitive(false).equals(args.get("enabled"));
            case "client.mouse": return new JsonPrimitive(true).equals(args.get("enabled"));
            default: return false;
        }
    }

    public static String execution(String movement, boolean flying, boolean canTp) {
        return "tp".equals(movement) && canTp ? "developer_teleport" : flying ? "ability_flight" : "walking";
    }
    public static void require(boolean allowed, String reason) {
        if (!allowed) throw new BridgeException("policy_denied", reason);
    }
    static boolean flag(JsonObject value, String key) { return value.has(key) && value.get(key).getAsBoolean(); }
    static String text(JsonObject value, String key) { return value.has(key) ? value.get(key).getAsString() : ""; }
    public static void check(String operation, JsonObject args, OperationPolicies policies, boolean authority, boolean creative, boolean canTp) {
        if("player.follow".equals(operation)) {
            if("start".equals(text(args,"action"))) check("player.navigate",args,policies,authority,creative,canTp);
            return;
        }
        if ("goal.v1.control".equals(operation)) {
            switch (JsonData.string(args, "goal")) {
                case "task.progress": case "task.wait": case "task.stop": case "task.handoff": return;
                case "task.insert":
                    if (!args.has("next") || !args.get("next").isJsonObject())
                        throw new BridgeException("invalid_args", "Expected an inserted declaration.");
                    check("goal.v1.run", args.getAsJsonObject("next"), policies, authority, creative, canTp);
                    return;
                default: throw new BridgeException("invalid_args", "Unknown native control.");
            }
        }
        if (operation.startsWith("goal.v1.")) {
            String goal = JsonData.string(args, "goal");
            boolean read = "goal.v1.read".equals(operation);
            require(read || "goal.v1.run".equals(operation) || "goal.v1.submit".equals(operation), "Unknown goal lane.");
            String primitive;
            switch (goal) {
                case "observe.at": primitive = "world.inspect"; break;
                case "gui.window": primitive = "gui.inspect"; break;
                case "inventory.slots": primitive = "inventory.inspect"; break;
                case "ae.host": primitive = "machine.inspect"; break;
                case "move.arrive": primitive = "dev.teleport"; break;
                case "interact.open": primitive = "player.interact"; break;
                case "gui.dismiss": primitive = "gui.close"; break;
                case "inventory.deliver": primitive = "gui.chest_transfer"; break;
                case "nei.recipe": case "nei.remove": primitive = "nei.bookmark_action"; break;
                case "gui.set": case "ae.setup": case "ae.craft":
                    check("machine.inspect", new JsonObject(), policies, authority, creative, canTp);
                    primitive = "ae.action"; break;
                default: throw new BridgeException("invalid_args", "Unknown native goal.");
            }
            require(read == (READ.contains(primitive) || MACHINE.contains(primitive)), "Goal lane mismatch.");
            if (!read) require(!flag(policies.selected(), "readOnly"), "Read-only policy refuses native write goals.");
            if ("interact.open".equals(goal) || "inventory.deliver".equals(goal) || "ae.setup".equals(goal)
                    || "ae.craft".equals(goal) || "gui.set".equals(goal))
                check("dev.teleport", new JsonObject(), policies, authority, creative, canTp);
            check(primitive, new JsonObject(), policies, authority, creative, canTp);
            return;
        }
        if (control(operation) || ("nei.export".equals(operation) && !"start".equals(text(args, "action")))) return;
        if (QaPolicy.discovery(operation, args)) return;
        require(policies.inspect().get("available").getAsBoolean(), "Fix and reload policies.json before world operations.");
        JsonObject selected = policies.selected();
        boolean readOnly = flag(selected, "readOnly");
        boolean supply = policies.permits("supply") && (creative || canTp);
        boolean direct = policies.permits("direct") && authority && (creative || canTp);
        if ("nei.export".equals(operation)) {
            require(!readOnly, "Read-only policy refuses new NEI file exports.");
            return;
        }
        boolean mutation = false;
        if (operation.startsWith("qa.")) {
            QaPolicy.check(operation, args, policies.qaLevel(), readOnly, text(selected, "movement"), authority,
                    authority && (creative || canTp), canTp);
            return;
        }
        if ("gui.inspect".equals(operation) && args.has("waitFor"))
            require(authority, "Native container synchronization requires access to the authoritative open container.");
        if (args.has("nativeWait")) require(policies.permits("machineRead") && authority, "Authoritative observation waits require enhanced observation.");
        if ("nei.item_action".equals(operation) && "take".equals(text(args, "action"))) require(supply, "NEI item generation requires creative/full policy and game authority.");
        if ("bridge.profile".equals(operation)) throw new BridgeException("unsupported", "Use bridge.policy; execution context is derived from the live connection.");
        if (READ.contains(operation) || MOVE.contains(operation)) {
            if ("dev.teleport".equals(operation)) require("tp".equals(text(selected, "movement")) && canTp, "TP requires selected tp movement and current normal tp command permission.");
        } else if (MACHINE.contains(operation)) require(policies.permits("machineRead") && authority, "This observation requires an authorized efficient-survival or higher policy.");
        else if ("server.observe".equals(operation)) {
            String kind = text(args, "kind");
            if (!kind.isEmpty() && !"status".equals(kind) && !"self".equals(kind))
                require(policies.permits("machineRead") && authority, "Authoritative server observations require the selected observation policy and current server permission.");
        } else if ("recipes.query".equals(operation)) {
            if (args.has("x") || args.has("machine") || args.has("machinePosition") || "backend_match".equals(text(args, "mode")))
                require(policies.permits("machineRead") && authority, "Machine recipe matching requires enhanced observation.");
        } else if ("inventory.supply".equals(operation)) {
            require(supply, "Supply requires creative/full policy and actual game authority."); mutation = true;
        } else if (CREATIVE_MUTATION.contains(operation)) {
            require(policies.permits("supply") && creative && authority, "Block copying and owned replacement require creative/full policy and actual creative mode.");
            mutation = true;
        } else if ("machine.set_working".equals(operation)) {
            require(direct, "Direct backend actions require full policy and actual game authority."); mutation = true;
        } else if ("ae.order".equals(operation)) {
            if ("status".equals(text(args, "action"))) require(policies.permits("machineRead") && authority, "Authoritative order status requires enhanced observation.");
            else mutation = true; // The existing adapter still binds the player's actual open terminal and native callbacks.
        } else if ("survival.food".equals(operation)) {
            require(!creative, "Food requires the actual actor to be in survival.");
            mutation = true;
        } else if ("player.input".equals(operation)) {
            String keys = args.toString(); mutation = keys.contains("\"attack\"") || keys.contains("\"use\"");
        } else if ("chat.send".equals(operation)) {
            String message = text(args, "message").trim();
            if (message.startsWith("/") && !message.matches("/(?i:mcb|codexbridge|agent)(?:\\s.*)?")) {
                require(direct, "Arbitrary game commands require full policy; use named native operations otherwise."); mutation = true;
            }
        } else if (MUTATE.contains(operation)) mutation = true;
        else throw new BridgeException("policy_unclassified", "Operation has no policy classification: " + operation);
        if (mutation) {
            require(!readOnly, "Read-only policy refuses mutations before submission.");
            require(!creative || policies.permits("supply"), "Actual creative mode cannot perform survival mutations; switch actual game mode or choose creative/full policy.");
        }
    }
}
