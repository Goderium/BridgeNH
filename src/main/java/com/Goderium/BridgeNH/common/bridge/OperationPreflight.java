package com.Goderium.BridgeNH.common.bridge;

import com.Goderium.BridgeNH.client.control.ReferenceGuard;
import com.Goderium.BridgeNH.client.gui.VirtualGuiMouse;
import com.Goderium.BridgeNH.client.navigation.PlayerNavigation;
import com.Goderium.BridgeNH.config.OperationPolicies;
import com.Goderium.BridgeNH.config.OperationPolicyRules;
import com.Goderium.BridgeNH.network.RemoteReadClient;
import com.Goderium.BridgeNH.util.BridgeException;
import com.Goderium.BridgeNH.util.JsonData;
import com.google.gson.JsonObject;
import java.util.function.BooleanSupplier;
import java.util.function.Supplier;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.GuiCommandBlock;

/** Client-thread admission and execution guards shared by direct operations and goal continuations. */
final class OperationPreflight {
    private final String sessionId;
    private final OperationPolicies policies;
    private final ReferenceGuard references;
    private final GoalTasks goals;

    OperationPreflight(String sessionId, OperationPolicies policies, ReferenceGuard references, GoalTasks goals) {
        this.sessionId = sessionId;
        this.policies = policies;
        this.references = references;
        this.goals = goals;
    }

    JsonObject check(Minecraft client, String operation, JsonObject supplied, GameQueue.Control control,
            long expectedReleaseCount, JsonObject reference, boolean continuation, boolean integrated,
            boolean walking, Supplier<String> screenId, BooleanSupplier canTeleport) {
        if (reference != null) {
            references.requireContext(reference, sessionId, policies.revision());
            control.guardExecution(() -> references.requireContext(reference, sessionId, policies.revision()));
            if (operation.equals(JsonData.string(reference, "operation")))
                ReferenceGuard.checkTarget(client, reference, screenId.get());
        }
        JsonObject args = supplied.deepCopy();
        if (walking && !GoalTasks.CONTROL.equals(operation) && !RequestRegistry.readOnly(operation) && !OperationPolicyRules.control(operation))
            throw new BridgeException("busy","Stop the active remote walk before issuing another control action.");
        boolean creative = client.thePlayer != null && client.thePlayer.capabilities.isCreativeMode;
        OperationPolicyRules.check(operation, args, policies, integrated || RemoteReadClient.INSTANCE.operatorReady(), creative, canTeleport.getAsBoolean() || RemoteReadClient.INSTANCE.operatorReady());
        if (GoalTasks.handles(operation)) {
            NativeGoals.admit(client, operation, args, reference, sessionId, expectedReleaseCount,
                references.epoch(), policies.revision(), integrated);
        } else if (!continuation && goals.busy() && !OperationPolicyRules.observesOrReleases(operation, args)
                && !"bridge.policy".equals(operation))
            throw new BridgeException("busy", "A native goal owns input. Use task control.");
        requireAvailableGuiInput(operation);
        if ((VirtualGuiMouse.OPERATION.equals(operation) || "gui.key".equals(operation) || "gui.click".equals(operation) || "gui.widget_action".equals(operation)) && client.currentScreen != null
                && (client.currentScreen instanceof net.minecraft.client.gui.GuiChat || client.currentScreen instanceof GuiCommandBlock))
            OperationPolicyRules.require(policies.permits("direct") && !policies.selected().get("readOnly").getAsBoolean(), "Chat/command GUI input requires full mutable policy.");
        if (PlayerNavigation.OPERATION.equals(operation) || "player.plan_approach".equals(operation)) {
            String key = PlayerNavigation.OPERATION.equals(operation) ? "strategy" : "movementStrategy";
            String chosen = policies.selected().get("movement").getAsString();
            String requested = args.has(key) ? args.get(key).getAsString() : chosen;
            if ("path".equals(requested) || "tp".equals(requested)) {
                OperationPolicyRules.require(requested.equals(chosen), "Change persistent movement with bridge.policy before requesting a different movement policy.");
                requested = OperationPolicyRules.execution(chosen, client.thePlayer != null && client.thePlayer.capabilities.allowFlying && client.thePlayer.capabilities.isFlying, canTeleport.getAsBoolean());
                if (args.has("goal") && "interaction".equals(JsonData.string(args.getAsJsonObject("goal"), "type"))) requested = "walking";
                args.addProperty(key, requested);
            }
            if ("developer_teleport".equals(requested)) OperationPolicyRules.require("tp".equals(chosen) && canTeleport.getAsBoolean(), "TP policy requires current normal tp permission.");
            if ("ability_flight".equals(requested)) OperationPolicyRules.require(client.thePlayer != null && client.thePlayer.capabilities.allowFlying, "Flight requires current real ability.");
        }
        if (!OperationPolicyRules.control(operation) && !GoalTasks.CONTROL.equals(operation) && !"chat.send".equals(operation)) {
            final long revision = policies.revision();
            control.guardExecution(() -> { if (policies.revision() != revision) throw new BridgeException("policy_changed", "Policy or world changed; queued operation stopped without replay."); });
        }
        return args;
    }

    static void requireAvailableGuiInput(String operation) {
        if (RequestRegistry.readOnly(operation) || VirtualGuiMouse.OPERATION.equals(operation) || "gui.close".equals(operation)) return;
        if (operation.startsWith("gui.") || operation.startsWith("ae.") || operation.startsWith("nei.")) VirtualGuiMouse.INSTANCE.requireIdle();
    }
}
