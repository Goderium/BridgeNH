package com.Goderium.BridgeNH.common.bridge;

import com.Goderium.BridgeNH.common.ae.AeOrderAdapter;
import com.Goderium.BridgeNH.common.bridge.GameBridge.NativeAwait;
import com.Goderium.BridgeNH.common.bridge.GameBridge.ReadAccess;
import com.Goderium.BridgeNH.common.bridge.GameBridge.ServerContext;
import com.Goderium.BridgeNH.common.qa.PrivateDimensionQaAdapter;
import com.Goderium.BridgeNH.util.BridgeException;
import com.Goderium.BridgeNH.util.CatalogData;
import com.google.gson.JsonObject;
import java.util.UUID;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.ExecutionException;
import java.util.concurrent.TimeUnit;
import net.minecraft.entity.player.EntityPlayerMP;
import net.minecraft.server.integrated.IntegratedServer;
import net.minecraft.world.World;

/** Register and recheck AE and QA status on the server queue. Only the worker waits. */
final class NativeStatusWaits {
    private final ReadAccess owner;
    private final GameQueue serverQueue;
    private final AeOrderAdapter aeOrders;

    NativeStatusWaits(ReadAccess owner, GameQueue serverQueue, AeOrderAdapter aeOrders) {
        this.owner = owner;
        this.serverQueue = serverQueue;
        this.aeOrders = aeOrders;
    }

    /** Reuse the native AE completion observer and the existing cancellable read/owner queues. */
    JsonObject dispatchAeOrderStatus(JsonObject args, GameQueue.Control control) throws ExecutionException, InterruptedException {
        final int requested = AeOrderAdapter.waitMillis(args);
        final long started = System.nanoTime(), deadline = started + TimeUnit.MILLISECONDS.toNanos(requested + 1500);
        final java.util.concurrent.atomic.AtomicReference<AeOrderAdapter.StatusWait> owned = new java.util.concurrent.atomic.AtomicReference<AeOrderAdapter.StatusWait>();
        Runnable cancellation = () -> { AeOrderAdapter.StatusWait wait = owned.get(); if (wait != null) wait.cancel(); };
        control.onReadCancellation(cancellation);
        try {
            owner.requireRunning();
            AeStatusRead binding = serverQueue.await(serverQueue.submit(() -> {
                EntityPlayerMP player = owner.orderPlayer(args);
                ServerContext context = owner.context();
                requireAeWaitContext(context, player);
                AeOrderAdapter.StatusWait wait = aeOrders.statusWait(player, args); owned.set(wait);
                if (control.isCancelled()) wait.cancel();
                return new AeStatusRead(context, player, owner.epoch(), wait);
            }, GameBridge.observationRemaining(deadline), control), GameBridge.observationRemaining(deadline));
            long effective = Math.min(requested, Math.max(1, GameBridge.observationRemaining(deadline) - 1000));
            final boolean signaled;
            try (NativeAwait wait = owner.measure(control)) { signaled = binding.wait.await(effective); }
            return serverQueue.await(serverQueue.submit(() -> {
                EntityPlayerMP player = owner.orderPlayer(args);
                ServerContext context = owner.context();
                requireAeWaitContext(context, player);
                if (player != binding.player || player.worldObj != binding.world || context.server != binding.server || owner.epoch() != binding.epoch)
                    throw new BridgeException("ae_context_changed", "The bound AE order actor or loaded world changed during status waiting.");
                JsonObject current = aeOrders.perform(player, args);
                JsonObject receipt = new JsonObject(); receipt.addProperty("version", 1);
                receipt.addProperty("requestedMillis", requested); receipt.addProperty("effectiveMillis", effective);
                receipt.addProperty("signaled", signaled); receipt.addProperty("windowExpired", !signaled);
                receipt.addProperty("terminal", !"running".equals(current.get("state").getAsString()));
                receipt.addProperty("readOnly", true); receipt.addProperty("finalStateFresh", true);
                receipt.addProperty("elapsedMillis", Math.max(0, System.nanoTime() - started) / 1000000D);
                receipt.addProperty("source", "native_ae_completion_listener"); current.add("statusWait", receipt);
                GameBridge.observationRemaining(deadline);
                return current;
            }, GameBridge.observationRemaining(deadline), control), GameBridge.observationRemaining(deadline));
        } finally {
            AeOrderAdapter.StatusWait wait = owned.get(); if (wait != null) wait.close();
            control.clearReadCancellation(cancellation);
        }
    }

    private static void requireAeWaitContext(ServerContext context, EntityPlayerMP player) {
        if (context.paused || System.nanoTime() - context.capturedAt > 1000000000L || player.isDead
                || player.dimension != context.dimension || player.worldObj == null || player.worldObj.isRemote
                || player.worldObj.provider == null || player.worldObj.provider.dimensionId != player.dimension)
            throw new BridgeException("ae_context_changed", "AE status waiting requires a fresh unpaused authoritative player/world context.");
    }

    private static final class AeStatusRead {
        final EntityPlayerMP player;
        final World world;
        final IntegratedServer server;
        final long epoch;
        final AeOrderAdapter.StatusWait wait;
        AeStatusRead(ServerContext context, EntityPlayerMP player, long epoch, AeOrderAdapter.StatusWait wait) {
            this.player = player; world = player.worldObj; server = context.server; this.epoch = epoch; this.wait = wait;
        }
    }

    /** HTTP worker: server tickets register/check only; the normal game lifecycle keeps ticking during get(). */
    JsonObject dispatchQaStatus(JsonObject args, GameQueue.Control control) throws ExecutionException, InterruptedException {
        final int requested = PrivateDimensionQaAdapter.waitMillis(args);
        final String runId = CatalogData.text(args, "runId", 128, "");
        if (runId.isEmpty()) throw new BridgeException("invalid_args", "Status waiting requires one explicit run ID.");
        final long started = System.nanoTime(), deadline = started + TimeUnit.MILLISECONDS.toNanos(8000);
        owner.requireRunning();
        QaStatusWait wait = serverQueue.await(serverQueue.submit(() -> {
            ServerContext context = owner.context();
            EntityPlayerMP player = owner.player();
            if (player.isDead) throw new BridgeException("world_unavailable", "The authoritative server player is unavailable.");
            // Native HQA retains its existing global status and ownership semantics without a completion wait.
            if (player.dimension == 0 && player.worldObj != null && player.worldObj.provider.dimensionId == 0)
                return new QaStatusWait(owner.qaStatus(args));
            requireQaWaitContext(context, player);
            return new QaStatusWait(context, player, owner.epoch(), PrivateDimensionQaAdapter.completion(player, owner.session(), runId));
        }, GameBridge.qaWaitRemaining(deadline), control), GameBridge.qaWaitRemaining(deadline));
        if (wait.fallback != null) return wait.fallback;
        // Leave one second inside the existing eight-second dispatch deadline for a fresh owning-thread guard/read.
        long effective = Math.min(requested, Math.max(0, GameBridge.qaWaitRemaining(deadline) - 1000));
        String terminal;
        try (NativeAwait measurement = owner.measure(control)) { terminal = PrivateDimensionQaAdapter.awaitCompletion(wait.completion, effective); }
        if (terminal != null) PrivateDimensionQaAdapter.requireStatusRun(
                PrivateDimensionQaAdapter.response(terminal, owner.session(), wait.dimension, wait.provider), runId, true);
        return serverQueue.await(serverQueue.submit(() -> {
            ServerContext context = owner.context();
            EntityPlayerMP player = owner.player();
            requireQaWaitContext(context, player);
            if (context.server != wait.server || player.worldObj != wait.world || player.dimension != wait.dimension
                    || !context.playerId.equals(wait.playerId) || owner.epoch() != wait.epoch
                    || context.screenIdentity != wait.screen || !context.screenId.equals(wait.screenId))
                throw new BridgeException("qa_context_changed", "The actual QA player, world or client context changed during status waiting.");
            JsonObject current = owner.qaStatus(args);
            PrivateDimensionQaAdapter.requireStatusRun(current, runId, terminal != null);
            JsonObject receipt = new JsonObject(); receipt.addProperty("supported", true);
            receipt.addProperty("requestedMillis", requested); receipt.addProperty("effectiveMillis", effective);
            receipt.addProperty("completed", terminal != null); receipt.addProperty("timedOut", terminal == null);
            receipt.addProperty("elapsedMillis", Math.max(0, System.nanoTime() - started) / 1000000.0);
            receipt.addProperty("source", "normal_server_tick_completion"); current.add("statusWait", receipt);
            return current;
        }, GameBridge.qaWaitRemaining(deadline), control), GameBridge.qaWaitRemaining(deadline));
    }

    private void requireQaWaitContext(ServerContext context, EntityPlayerMP player) {
        if (context.paused || System.nanoTime() - context.capturedAt > 1000000000L || player.isDead
                || player.dimension != context.dimension || player.worldObj == null || player.worldObj.isRemote
                || player.worldObj.provider == null || player.worldObj.provider.dimensionId != player.dimension)
            throw new BridgeException("qa_context_changed", "QA status waiting requires a fresh unpaused authoritative player/world context.");
    }

    private static final class QaStatusWait {
        final JsonObject fallback;
        final CompletableFuture<?> completion;
        final Object server, world, screen;
        final UUID playerId;
        final int dimension;
        final String provider, screenId;
        final long epoch;
        QaStatusWait(JsonObject fallback) {
            this.fallback = fallback; completion = null; server = world = screen = null; playerId = null;
            dimension = 0; provider = screenId = ""; epoch = 0;
        }
        QaStatusWait(ServerContext context, EntityPlayerMP player, long epoch, CompletableFuture<?> completion) {
            fallback = null; this.completion = completion; server = context.server; world = player.worldObj;
            screen = context.screenIdentity; playerId = context.playerId; dimension = player.dimension;
            provider = player.worldObj.provider.getClass().getName(); screenId = context.screenId; this.epoch = epoch;
        }
    }
}
