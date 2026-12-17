package com.Goderium.BridgeNH.common.bridge;

import com.Goderium.BridgeNH.common.ae.AeSurvivalSource;
import com.Goderium.BridgeNH.common.bridge.GameBridge.NativeAwait;
import com.Goderium.BridgeNH.common.bridge.GameBridge.ReadAccess;
import com.Goderium.BridgeNH.common.bridge.GameBridge.ServerContext;
import com.Goderium.BridgeNH.common.inventory.InspectManyPlayerInventory;
import com.Goderium.BridgeNH.common.world.WorldInspectionAdapter;
import com.Goderium.BridgeNH.util.AdapterAccess;
import com.Goderium.BridgeNH.util.BridgeException;
import com.google.gson.JsonObject;
import java.util.UUID;
import java.util.concurrent.ExecutionException;
import java.util.concurrent.TimeUnit;
import net.minecraft.block.Block;
import net.minecraft.client.Minecraft;
import net.minecraft.entity.player.EntityPlayerMP;
import net.minecraft.inventory.Container;
import net.minecraft.item.ItemStack;
import net.minecraft.tileentity.TileEntity;
import net.minecraft.world.World;
import net.minecraftforge.common.DimensionManager;

/** Guarded client/server/client reads of actual owners, with cancellation and fresh AFTER evidence. */
final class OwnerObservations {
    private final ReadAccess owner;
    private final GameQueue clientQueue, serverQueue;
    private final NativeObservationWait nativeWaits;

    OwnerObservations(ReadAccess owner, GameQueue clientQueue, GameQueue serverQueue, NativeObservationWait nativeWaits) {
        this.owner = owner;
        this.clientQueue = clientQueue;
        this.serverQueue = serverQueue;
        this.nativeWaits = nativeWaits;
    }

    /** Register/check on game owners; only the HTTP worker awaits normal END-tick read readiness. */
    GuardedContext.Result dispatchNativeObservation(JsonObject args, GameQueue.Control control, GuardedContext guard,
            InspectManyPlayerInventory.Request inventoryRequest) throws ExecutionException, InterruptedException {
        if (inventoryRequest == null) throw new BridgeException("invalid_request", "Native waits require complete player inventory and AFTER context.");
        final NativeObservationWait.Request request = new NativeObservationWait.Request(args);
        final long deadline = System.nanoTime() + TimeUnit.MILLISECONDS.toNanos(8000);
        final java.util.concurrent.atomic.AtomicReference<NativeObservationWait.Job> owned = new java.util.concurrent.atomic.AtomicReference<NativeObservationWait.Job>();
        Runnable cancellation = () -> { NativeObservationWait.Job job = owned.get(); if (job != null) { job.cancel(); job.close(); } };
        control.onReadCancellation(cancellation);
        try {
            final NativeWaitClient clientBinding = clientQueue.await(clientQueue.submit(() -> {
                Minecraft client = Minecraft.getMinecraft(); owner.refresh(client);
                JsonObject current = owner.observe(client); guard.check(current); ServerContext context = owner.context();
                if (client.isGamePaused() || client.thePlayer.isDead || client.thePlayer.inventory.getItemStack() != null)
                    throw new BridgeException("native_wait_context_changed", "Native observation requires an unpaused living actor and empty cursor.");
                return new NativeWaitClient(context, client.theWorld, client.thePlayer.getEntityId(), client.thePlayer.inventory.currentItem, owner.epoch());
            }, GameBridge.qaWaitRemaining(deadline), control), GameBridge.qaWaitRemaining(deadline));
            final NativeWaitServer binding = serverQueue.await(serverQueue.submit(() -> {
                NativeWaitServer value = new NativeWaitServer(request, clientBinding);
                NativeObservationWait.Job job = nativeWaits.register(request, value, deadline); owned.set(job);
                if (control.isCancelled()) { job.cancel(); job.close(); }
                return value;
            }, GameBridge.qaWaitRemaining(deadline), control), GameBridge.qaWaitRemaining(deadline));
            NativeObservationWait.Job job = owned.get();
            final String status;
            try (NativeAwait measurement = owner.measure(control)) { status = job.await(Math.min(request.millis, Math.max(1, GameBridge.qaWaitRemaining(deadline) - 1500))); }
            final JsonObject data = serverQueue.await(serverQueue.submit(() -> {
                long observedAt = System.nanoTime();
                binding.check();
                binding.checkOwners();
                JsonObject fresh = WorldInspectionAdapter.inspectMany(binding.world, args, true);
                boolean matched = request.matches(fresh); binding.check();
                binding.checkOwners();
                if (System.nanoTime() >= deadline) throw new BridgeException("timeout", "Fresh final owner evidence arrived after the total read deadline.");
                String finalStatus = System.nanoTime() - observedAt >= NativeObservationWait.TICK_WORK_NANOS ? "partial" : status;
                fresh.add("nativeWait", job.receipt(finalStatus, matched)); return fresh;
            }, GameBridge.qaWaitRemaining(deadline), control), GameBridge.qaWaitRemaining(deadline));
            return clientQueue.await(clientQueue.submit(() -> {
                Minecraft client = Minecraft.getMinecraft(); owner.refresh(client); ServerContext context = owner.context();
                clientBinding.check(context);
                if (client.theWorld != clientBinding.world || client.thePlayer.getEntityId() != clientBinding.entityId
                        || client.thePlayer.isDead || client.thePlayer.inventory.currentItem != clientBinding.slot || client.thePlayer.inventory.getItemStack() != null)
                    throw new BridgeException("native_wait_context_changed", "The actual client actor or controls changed before final AFTER evidence.");
                GuardedContext.Result result = InspectManyPlayerInventory.after(inventoryRequest, data, () -> owner.inventory(client, inventoryRequest.allowPendingZero), () -> {
                    JsonObject current = owner.observe(client); current.getAsJsonObject("player").addProperty("playerId", client.thePlayer.getUniqueID().toString()); return current;
                }, guard);
                if (System.nanoTime() >= deadline) throw new BridgeException("timeout", "Complete owner/player AFTER evidence arrived after the total read deadline.");
                return result;
            }, GameBridge.qaWaitRemaining(deadline), control), GameBridge.qaWaitRemaining(deadline));
        } finally {
            control.clearReadCancellation(cancellation); NativeObservationWait.Job job = owned.get(); if (job != null) job.close();
        }
    }
    private final class NativeWaitClient {
        final Object server, world, screen; final UUID actor; final String screenId; final int dimension, entityId, slot; final long epoch;
        NativeWaitClient(ServerContext context, Object world, int entityId, int slot, long epoch) {
            server = context.server; this.world = world; screen = context.screenIdentity; screenId = context.screenId;
            actor = context.playerId; dimension = context.dimension; this.entityId = entityId; this.slot = slot; this.epoch = epoch;
        }
        void check(ServerContext context) {
            if (context.server != server || context.dimension != dimension || !actor.equals(context.playerId) || context.screenIdentity != screen
                    || !screenId.equals(context.screenId) || context.paused || !context.developer || owner.epoch() != epoch
                    || System.nanoTime() - context.capturedAt > 1000000000L)
                throw new BridgeException("native_wait_context_changed", "Actual world, actor, GUI or context changed during the bounded read.");
        }
    }
    private final class NativeWaitServer implements NativeObservationWait.Access {
        final NativeObservationWait.Request request; final NativeWaitClient client; final EntityPlayerMP player; final World world;
        final Container container; final int window; final ItemStack held; final Block[] blocks; final TileEntity[] tiles; final Object[] metas;
        private boolean ownersBound;
        final double x, y, z; final float yaw, pitch;
        NativeWaitServer(NativeObservationWait.Request request, NativeWaitClient client) {
            this.request = request; this.client = client; player = owner.player(); world = player.worldObj;
            container = player.openContainer; window = container == null ? -1 : container.windowId;
            held = player.getHeldItem() == null ? null : player.getHeldItem().copy(); x = player.posX; y = player.posY; z = player.posZ; yaw = player.rotationYaw; pitch = player.rotationPitch;
            blocks = new Block[request.owners.size()]; tiles = new TileEntity[request.owners.size()]; metas = new Object[request.owners.size()]; check();
            for (int i = 0; i < request.owners.size(); i++) {
                NativeObservationWait.Owner owner = request.owners.get(i); requireLoaded(owner);
                blocks[i] = world.getBlock(owner.x, owner.y, owner.z); tiles[i] = world.getTileEntity(owner.x, owner.y, owner.z);
                if (tiles[i] == null || tiles[i].isInvalid()) throw new BridgeException("native_wait_identity_changed", "The actual loaded owner tile is unavailable.");
                if (owner.metaClass != null) {
                    metas[i] = AdapterAccess.call(tiles[i], "getMetaTileEntity");
                    if (metas[i] == null || !owner.metaClass.equals(metas[i].getClass().getName()))
                        throw new BridgeException("native_wait_identity_changed", "The actual public GT meta object is unavailable.");
                }
                owner.check(WorldInspectionAdapter.block(world, owner.x, owner.y, owner.z, true));
            }
            ownersBound = true; check();
        }
        private void requireLoaded(NativeObservationWait.Owner owner) {
            if (owner.dimension != client.dimension || world.provider.dimensionId != owner.dimension
                    || !world.getChunkProvider().chunkExists(owner.x >> 4, owner.z >> 4) || !world.blockExists(owner.x, owner.y, owner.z))
                throw new BridgeException("chunk_unloaded", "Native observation reads only the declared already-loaded actual dimension.");
        }
        public void check() {
            client.check(owner.context());
            if (world == null || world.isRemote || DimensionManager.getWorld(client.dimension) != world || player.worldObj != world
                    || player.isDead || player.dimension != client.dimension || player.getEntityId() != client.entityId
                    || owner.player() != player || player.inventory.currentItem != client.slot || player.inventory.getItemStack() != null
                    || player.openContainer != container || container == null || container.windowId != window
                    || !ItemStack.areItemStacksEqual(held, player.getHeldItem()) || player.posX != x || player.posY != y || player.posZ != z
                    || player.rotationYaw != yaw || player.rotationPitch != pitch)
                throw new BridgeException("native_wait_context_changed", "Actual server player, world, container, selection, held stack or pose changed during the read.");
            if (ownersBound) checkOwners();
        }
        public JsonObject read(NativeObservationWait.Owner owner) {
            int index = request.owners.indexOf(owner); checkObject(index);
            JsonObject result = WorldInspectionAdapter.block(world, owner.x, owner.y, owner.z, true); checkObject(index); return result;
        }
        void checkOwners() {
            for (int i = 0; i < request.owners.size(); i++) {
                checkObject(i);
            }
        }
        private void checkObject(int index) {
            NativeObservationWait.Owner owner = request.owners.get(index); requireLoaded(owner);
            if (world.getBlock(owner.x, owner.y, owner.z) != blocks[index] || world.getBlockMetadata(owner.x, owner.y, owner.z) != owner.metadata
                    || world.getTileEntity(owner.x, owner.y, owner.z) != tiles[index] || tiles[index].isInvalid()
                    || owner.metaClass != null && (AdapterAccess.call(tiles[index], "getMetaTileEntity") != metas[index]
                        || AdapterAccess.call(metas[index], "getBaseMetaTileEntity") != tiles[index]))
                throw new BridgeException("native_wait_identity_changed", "An actual block, metadata, tile or public GT meta object changed during observation.");
        }
        public long worldTick() { return world.getTotalWorldTime(); }
    }

    /** Three owning-queue read barriers; no force-loading, native mutation or client objects on the server thread. */
    GuardedContext.Result dispatchAeMaterialSource(AeSurvivalSource.InspectionRequest request, GuardedContext guard, GameQueue.Control control) throws ExecutionException, InterruptedException {
        final long deadline = System.nanoTime() + TimeUnit.MILLISECONDS.toNanos(8000);
        final AeSourceReadBinding binding = clientQueue.await(clientQueue.submit(() -> {
            Minecraft client = Minecraft.getMinecraft(); owner.refresh(client);
            JsonObject snapshot = owner.observe(client); guard.check(snapshot); ServerContext context = owner.context();
            if (!owner.session().equals(request.session)) throw new BridgeException("stale_session", "AE inspection expectedSessionId changed.");
            JsonObject worldArgs = new JsonObject(); worldArgs.addProperty("expectedWorld", request.world); owner.checkWorld(context, worldArgs);
            if (context.dimension != request.dimension || client.thePlayer.dimension != request.dimension || client.theWorld.provider.dimensionId != request.dimension)
                throw new BridgeException("DIMENSION_CHANGED", "AE source inspection only reads the actor's current actual dimension.");
            if (context.paused || client.thePlayer.isDead) throw new BridgeException("invalid_state", "AE source inspection requires an unpaused actual living actor.");
            return new AeSourceReadBinding(context, client.theWorld, owner.epoch());
        }, 8000, control), 8000);
        long remaining = GameBridge.qaWaitRemaining(deadline);
        JsonObject data = serverQueue.await(serverQueue.submit(() -> {
            ServerContext context = owner.context();
            if (context.server != binding.server || !context.playerId.equals(binding.actorId) || context.dimension != request.dimension
                    || context.paused || System.nanoTime() - context.capturedAt > 1000000000L || owner.epoch() != binding.epoch)
                throw new BridgeException("stale_world", "AE source inspection authoritative context changed before its read.");
            EntityPlayerMP player = owner.player();
            if (player.isDead || player.worldObj == null || player.worldObj.isRemote || player.dimension != request.dimension || player.worldObj.provider.dimensionId != request.dimension)
                throw new BridgeException("invalid_state", "AE source inspection actual authoritative actor/world is unavailable.");
            JsonObject result = AeSurvivalSource.inspect(player, request); result.addProperty("actorUuid", player.getUniqueID().toString());
            result.addProperty("actorEntityId", player.getEntityId()); return result;
        }, remaining, control), remaining);
        remaining = GameBridge.qaWaitRemaining(deadline);
        return clientQueue.await(clientQueue.submit(() -> {
            Minecraft client = Minecraft.getMinecraft(); owner.refresh(client); ServerContext context = owner.context();
            if (context.server != binding.server || !context.playerId.equals(binding.actorId) || client.theWorld != binding.clientWorld
                    || client.thePlayer.dimension != request.dimension || client.thePlayer.isDead || owner.epoch() != binding.epoch
                    || client.thePlayer.getEntityId() != data.get("actorEntityId").getAsInt())
                throw new BridgeException("stale_world", "AE source inspection actor/world changed before its AFTER receipt.");
            JsonObject snapshot = owner.observe(client); guard.check(snapshot); return guard.result(data, snapshot);
        }, remaining, control), remaining);
    }
    private static final class AeSourceReadBinding {
        final Object server, clientWorld;
        final UUID actorId;
        final long epoch;
        AeSourceReadBinding(ServerContext context, Object clientWorld, long epoch) {
            server = context.server; actorId = context.playerId; this.clientWorld = clientWorld; this.epoch = epoch;
        }
    }

}
