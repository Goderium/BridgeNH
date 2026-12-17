package com.Goderium.BridgeNH.common.bridge;

import com.Goderium.BridgeNH.util.BridgeException;
import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import java.util.ArrayDeque;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.TimeUnit;

import static com.Goderium.BridgeNH.common.bridge.NativeGoals.object;

/** Deterministic queue boundaries. No game or network access. */
final class GoalTasksSelfTest {
    private static int checks;
    private static void check(boolean ok) {
        checks++;
        if (!ok) throw new AssertionError("Native goal fixture " + checks);
    }
    interface Attempt { void run() throws Exception; }
    private static void denied(String code, Attempt attempt) throws Exception {
        try {
            attempt.run();
            throw new AssertionError("Expected " + code);
        } catch (BridgeException e) {
            check(code.equals(e.code));
        }
    }

    private static JsonObject declaration(String id) {
        return object("owner","fixture","requestId",id,"goal","move.arrive","x",1,"y",64,"z",5);
    }
    private static JsonObject command(String id, String op) {
        return object("owner","fixture","taskId",id,"goal","task."+op);
    }
    private static boolean is(JsonObject obj, String key, String value) {
        return value.equals(NativeGoals.text(obj,key));
    }
    static int run() throws Exception {
        checks = 0;
        ArrayDeque<Runnable> work = new ArrayDeque<>();
        ArrayDeque<String> executed = new ArrayDeque<>();
        GoalTasks jobs = new GoalTasks((a,job) -> {
            job.markWrite();
            String id = a.get("requestId").getAsString();
            executed.addLast(id);
            if ("uncertain".equals(id)) throw new BridgeException("sync_timeout","Missing acknowledgement.");
            if ("late".equals(id)) {
                job.readback=() -> object("screenOpen",true,"windowId",5,"cursorEmpty",true);
                job.stop("manual_override");
            }
            return object("serverConfirmed", true, "goal",a.get("goal"));
        }, work::addLast);
        GameQueue.Control guard = new GameQueue.Control();
        NativeGoals.validate(object("goal","nei.recipe","name","铁板","machine","fixture","bookmark",true));
        denied("invalid_args", () -> NativeGoals.validate(object("goal","nei.recipe","name","iron","meta",1)));
        GoalTasks queries = new GoalTasks((a,job) -> {
            boolean write = NativeGoals.flag(a,"bookmark");
            job.readback=() -> object("guiChanged",true,"bookmarkState",write?"unknown":"not_attempted");
            if (write) job.markWrite();
            RecipeGoals.requireOpened(object("opened",false));
            return object();
        }, Runnable::run);
        for (boolean write:new boolean[]{false,true}) {
            JsonObject miss=queries.submit(object("owner","fixture","requestId","query-"+write,
                "goal","nei.recipe","bookmark",write),new GameQueue.Control(),false);
            check(is(miss,"code","not_found") && is(miss,"status",write?"unknown":"failed"));
            check(miss.get("outcomeUnknown").getAsBoolean()==write && !miss.get("replayAllowed").getAsBoolean());
            check(miss.getAsJsonObject("partialObservation").get("guiChanged").getAsBoolean());
        }
        GoalTasks chain = new GoalTasks((a,job) -> {
            if (is(a,"goal","nei.recipe")) RecipeGoals.requireOpened(object("opened",false));
            job.markWrite();
            return object("serverConfirmed",true);
        },work::addLast);
        chain.submit(declaration("before-lookup"),new GameQueue.Control(),true);
        JsonObject lookup=command("before-lookup","insert");
        lookup.addProperty("requestId","after-move");
        lookup.add("next",object("goal","nei.recipe","name","missing","machine","fixture","bookmark",true));
        chain.control(lookup);
        work.removeFirst().run();
        JsonObject failed=chain.control(command("before-lookup","progress"));
        check(is(failed,"code","not_found") && !failed.get("outcomeUnknown").getAsBoolean());
        check(failed.get("completedSteps").getAsInt()==1 && !failed.get("replayAllowed").getAsBoolean());
        check(failed.getAsJsonArray("steps").get(0).getAsJsonObject().get("serverConfirmed").getAsBoolean());
        JsonObject first = declaration("a");
        JsonObject accepted = jobs.submit(first,guard,true);
        check(is(accepted,"status","running") && is(accepted,"taskId","a"));
        check(jobs.busy() && jobs.submit(first,guard,true).equals(accepted) && work.size()==1);
        JsonObject conflict = first.deepCopy();
        conflict.addProperty("z", 9);
        denied("request_conflict",() -> jobs.submit(conflict,guard,true));
        denied("busy",() -> jobs.submit(declaration("b"),guard,true));
        JsonObject foreign = command("a","progress");
        foreign.addProperty("owner","other");
        denied("unknown_task",() -> jobs.control(foreign));
        JsonObject insert = command("a","insert");
        insert.add("next",object("goal","move.arrive","x",3,"y",64,"z",0));
        insert.addProperty("requestId","a");
        denied("request_conflict", () -> jobs.control(insert));
        insert.addProperty("requestId","b");
        JsonObject wait = command("a","wait");
        wait.addProperty("revision",0);
        wait.addProperty("waitMs",3000);
        CompletableFuture<JsonObject> watching = CompletableFuture.supplyAsync(() -> {
            try { return jobs.control(wait); }
            catch (InterruptedException e) { throw new AssertionError(e); }
        });
        check(is(jobs.control(insert),"queued","1"));
        check(watching.get(1,TimeUnit.SECONDS).get("revision").getAsInt()==1);
        check(is(jobs.control(insert),"queued","1"));
        insert.getAsJsonObject("next").addProperty("z",4);
        denied("request_conflict", () -> jobs.control(insert));
        work.removeFirst().run();
        JsonObject done = jobs.control(command("a","progress"));
        check(is(done,"status","completed") && done.getAsJsonArray("steps").size()==2);
        check(!jobs.busy() && executed.size()==2 && "a".equals(executed.remove()) && "b".equals(executed.remove()));
        check(done.equals(jobs.submit(first,guard,false)) && work.isEmpty());
        denied("request_conflict", () -> jobs.submit(declaration("b"),guard,true));

        jobs.submit(declaration("cancel"),guard,true);
        check(is(jobs.control(command("cancel","stop")),"phase","stopping"));
        work.removeFirst().run();
        check(is(jobs.control(command("cancel","progress")),"status","cancelled") && executed.isEmpty());
        jobs.submit(declaration("release"),guard,true);
        jobs.interrupt("manual_override");
        work.removeFirst().run();
        check(is(jobs.control(command("release","progress")),"code","manual_override") && executed.isEmpty());
        GameQueue.Control changing = new GameQueue.Control();
        jobs.submit(declaration("changed"),changing,true);
        changing.guardExecution(() -> { throw new BridgeException("policy_changed","Policy changed."); });
        work.removeFirst().run();
        check(is(jobs.control(command("changed","progress")),"code","policy_changed") && executed.isEmpty());
        for (String id : new String[]{"uncertain","late"}) {
            jobs.submit(declaration(id),guard,true);
            work.removeFirst().run();
            JsonObject response = jobs.submit(declaration(id),guard,true);
            check(is(response,"code",id.equals("late") ? "manual_override" : "sync_timeout"));
            check(response.get("outcomeUnknown").getAsBoolean() && !response.get("replayAllowed").getAsBoolean());
            if ("late".equals(id)) {
                JsonObject partial=response.getAsJsonObject("partialObservation");
                check(partial.get("screenOpen").getAsBoolean() && partial.get("windowId").getAsInt()==5);
                check(partial.equals(jobs.control(command(id,"progress")).get("partialObservation")));
            }
            check(work.isEmpty() && executed.remove().equals(id) && executed.isEmpty());
        }
        for (int i=0; i<33; i++) {
            jobs.submit(declaration("extra"+i),guard,true);
            work.removeFirst().run();
        }
        check(is(jobs.submit(first,guard,true),"resultExpired","true") && work.isEmpty());
        primitives();
        inventory();
        mountedFaces();
        splitBarrier();
        delayedTransfers();
        acceptedWithoutPrediction();
        finalWindow();
        return checks;
    }

    /** Independent vanilla pickup, split and shift-click model. */
    private static final class Chest implements ChestDelivery.Clicks {
        int clicks;
        @Override public ChestDelivery.Frame click(ChestDelivery.Frame f, int slot, int button, int mode,
                int expectedSlot, int expectedCursor, int player, int chest) {
            clicks++;
            int[] counts = f.counts.clone();
            int cursor = f.cursor;
            if (mode == 1) {
                int start = slot < f.split ? f.split : 0, end = slot < f.split ? counts.length : f.split;
                for (int pass=0; pass<2; pass++) for (int i=start; i<end && counts[slot]>0; i++) {
                    if (pass==0 ? counts[i]<=0 : counts[i]!=0) continue;
                    int n = Math.min(counts[slot],64-counts[i]);
                    counts[slot]-=n;
                    counts[i]+=n;
                }
            } else if (cursor==0) {
                cursor = button==0 ? counts[slot] : (counts[slot]+1)/2;
                counts[slot]-=cursor;
            } else {
                int n = button==0 ? cursor : 1;
                counts[slot]+=n;
                cursor-=n;
            }
            ChestDelivery.Frame observed = new ChestDelivery.Frame(counts,f.identities,f.split,cursor);
            check(counts[slot]==expectedSlot && cursor==expectedCursor
                && observed.count(true)==player && observed.count(false)==chest);
            return observed;
        }
    }

    private static void inventory() throws Exception {
        Chest clicks = new Chest();
        ChestDelivery.Frame a = new ChestDelivery.Frame(new int[]{64,0,0,0,0,0},new String[6],3,0);
        ChestDelivery.Frame b = ChestDelivery.transfer(a,false,64,64,clicks);
        check(b.count(false)==0 && b.count(true)==64 && b.cursor==0);
        b.counts[0]=64;
        ChestDelivery.Frame c = ChestDelivery.transfer(b,false,32,64,clicks);
        check(c.count(false)==32 && c.count(true)==96 && c.cursor==0);
        c.counts[0]=0;
        ChestDelivery.Frame d = ChestDelivery.transfer(c,true,37,64,clicks);
        check(d.count(false)==37 && d.count(true)==59 && d.cursor==0);
        check(clicks.clicks==11);
        for (int n=1; n<=64; n++) {
            int start=clicks.clicks;
            ChestDelivery.Frame partial = ChestDelivery.transfer(a,false,n,64,clicks);
            check(clicks.clicks-start<=33);
            check(partial.count(true)==n && partial.count(false)==64-n && partial.cursor==0);
        }
        int before = clicks.clicks;
        denied("goal_precondition", () -> ChestDelivery.transfer(a,false,64,1,clicks));
        check(clicks.clicks==before);
        denied("inventory_sync_unknown", () -> ChestDelivery.transfer(a,false,64,64,
            (frame,slot,button,mode,count,cursor,player,chest) -> {
                clicks.clicks++;
                throw new BridgeException("inventory_sync_unknown","No ack.");
            }));
        check(clicks.clicks==before+1);
    }

    private static void mountedFaces() throws Exception {
        JsonObject north=object("side",2,"registryName","example:panel","metadata",8);
        JsonObject south=object("side",3,"registryName","example:panel","metadata",9);
        JsonArray parts=new JsonArray(),terminals=new JsonArray();
        parts.add(object("side",6,"registryName","example:wire","metadata",1));
        parts.add(north);
        terminals.add(north);
        JsonObject inspected=object("parts",parts,"terminalParts",terminals);
        JsonObject goal=object("goal","ae.craft"), evidence=object();
        check(north.equals(AeGoals.resolvePart(goal,inspected,evidence,true).get("part")) && !goal.has("part"));
        check(north.equals(AeGoals.resolvePart(goal,inspected,evidence,false).get("part")));
        parts.add(south);
        denied("ambiguous_part",() -> AeGoals.resolvePart(goal,inspected,evidence,false));
        check(evidence.getAsJsonArray("parts").size()==2);
        check(north.equals(AeGoals.resolvePart(goal,inspected,evidence,true).get("part")));
        terminals.add(south);
        denied("ambiguous_part",() -> AeGoals.resolvePart(goal,inspected,evidence,true));
        goal.add("part",south);
        check(AeGoals.resolvePart(goal,inspected,evidence,true)==goal);
        terminals.remove(1);
        denied("stale_reference",() -> AeGoals.resolvePart(goal,inspected,evidence,true));
        denied("terminal_missing",() -> AeGoals.resolvePart(object(),object("parts",parts),evidence,true));
    }

    private static void splitBarrier() throws Exception {
        // A hotbar already holds 64. No server poll is possible until the callback drains the cursor.
        int[] values=new int[63];
        values[0]=64;
        values[62]=64;
        ChestDelivery.Frame before=new ChestDelivery.Frame(values,new String[63],27,0);
        Chest local=new Chest();
        ArrayDeque<ChestDelivery.Frame> frames=new ArrayDeque<>();
        ChestDelivery.Frame end=ChestDelivery.transfer(before,false,32,64,
            (f,slot,button,mode,count,cursor,player,chest) -> {
                check(mode==0 && (local.clicks==0 ? slot==0 && button==1 : slot==27 && button==0));
                ChestDelivery.Frame after=local.click(f,slot,button,mode,count,cursor,player,chest);
                frames.add(after);
                return after;
            });
        check(local.clicks==2 && frames.getFirst().cursor==32 && end.cursor==0);
        check(end.count(true)==96 && end.count(false)==32 && end.counts[27]==32 && end.counts[62]==64);
        check(!end.same(before) && !end.same(frames.getFirst()) && end.same(frames.getLast()));
        JsonObject pending=ChestDelivery.summary(frames.getFirst(),0);
        check(pending.get("cursor").getAsInt()==32 && pending.get("slotCount").getAsInt()==32);
        int[] different=end.counts.clone();
        different[27]=0; different[54]=32;
        check(!end.same(new ChestDelivery.Frame(different,end.identities,27,0)));
        // Abort immediately after pickup. Never drain by a second, unverified click.
        int[] attempts={0};
        denied("cancelled",() -> ChestDelivery.transfer(before,false,32,64,(f,s,b,m,n,c,p,h) -> {
            if (f.cursor!=0) throw new BridgeException("cancelled","Stop");
            attempts[0]++;
            return local.click(f,s,b,m,n,c,p,h);
        }));
        check(attempts[0]==1);
        Chest inverse=new Chest();
        ChestDelivery.Frame large=ChestDelivery.transfer(before,false,63,64,inverse);
        check(inverse.clicks==3 && large.count(true)==127 && large.count(false)==1 && large.cursor==0);
    }

    /** A server model with an independently delivered client frame. */
    private static final class DelayedChest {
        final Chest vanilla = new Chest();
        ChestDelivery.Frame server, visible;
        int reads, callbacks;
        boolean immediate;

        DelayedChest(int[] counts, boolean immediate) {
            server=visible=new ChestDelivery.Frame(counts,new String[counts.length],3,0);
            this.immediate=immediate;
        }

        ChestDelivery.Frame read() { reads++; return visible; }

        void send(ChestExchange.Step step) {
            server=vanilla.click(server,step.slot,step.button,step.mode,step.count,step.cursor,step.player,step.chest);
            if (immediate) visible=server;
        }

        void transfer(boolean deposit, int amount, boolean hideCursor) throws Exception {
            ChestExchange exchange=new ChestExchange(server,deposit,amount,64);
            int initial=vanilla.clicks;
            while (!exchange.complete()) {
                callbacks++;
                ChestDelivery.Frame old=visible;
                exchange.dispatch(this::read,step -> {},this::send);
                int sent=vanilla.clicks;
                check(sent>initial && sent-initial<=33);
                // Neither matching pre-click frames nor a delayed side proves success.
                check(!exchange.confirm(old,old));
                check(!exchange.confirm(server,old));
                check(!exchange.confirm(old,server));
                denied("goal_precondition",() -> exchange.dispatch(this::read,step -> {},this::send));
                check(vanilla.clicks==sent);
                if (server.cursor!=0) {
                    check(!exchange.confirm(server,new ChestDelivery.Frame(server.counts,server.identities,3,-1)));
                    visible=hideCursor ? new ChestDelivery.Frame(server.counts,server.identities,3,0) : server;
                } else {
                    check(!exchange.confirm(server,new ChestDelivery.Frame(server.counts,server.identities,3,1)));
                    visible=server;
                }
                if (hideCursor && server.cursor!=0) {
                    check(!exchange.confirm(server,visible));
                    check(exchange.refresh(server,server,visible,() -> visible=server));
                }
                check(exchange.confirm(server,visible));
            }
            denied("goal_precondition",() -> exchange.dispatch(this::read,step -> {},this::send));
            check(server.cursor==0 && server.same(visible));
        }
    }

    private static void delayedTransfers() throws Exception {
        DelayedChest shift=new DelayedChest(new int[]{64,0,0,0,0,0},false);
        shift.transfer(false,64,false);
        check(shift.reads==1 && shift.vanilla.clicks==1 && shift.server.count(true)==64);
        for (boolean hidden:new boolean[]{true,false}) {
            DelayedChest half=new DelayedChest(new int[]{64,0,0,0,0,64},false);
            half.transfer(false,32,hidden);
            check(half.callbacks==2 && half.vanilla.clicks==2 && half.server.count(true)==96 && half.server.count(false)==32);
            DelayedChest back=new DelayedChest(new int[]{0,0,0,32,0,64},false);
            back.transfer(true,32,hidden);
            back.transfer(true,5,hidden);
            check(back.server.count(false)==37 && back.server.count(true)==59 && back.vanilla.clicks==8);
            DelayedChest inverse=new DelayedChest(new int[]{64,0,0,0,0,0},false);
            inverse.transfer(false,63,hidden);
            check(inverse.vanilla.clicks==3 && inverse.server.count(false)==1 && inverse.server.count(true)==63);
        }
        for (int quantity=1;quantity<=64;quantity++) {
            DelayedChest fast=new DelayedChest(new int[]{64,0,0,0,0,0},true);
            fast.transfer(false,quantity,false);
            check(fast.callbacks==1 && fast.server.count(true)==quantity && fast.server.count(false)==64-quantity);
        }
        DelayedChest invalid=new DelayedChest(new int[]{64,0,-1,0,0,0},false);
        invalid.server.identities[2]="untouched";
        ChestExchange pending=new ChestExchange(invalid.server,false,64,64);
        pending.dispatch(invalid::read,step -> {},invalid::send);
        String[] changed=invalid.server.identities.clone();
        changed[2]="substituted";
        ChestDelivery.Frame wrong=new ChestDelivery.Frame(invalid.server.counts,changed,3,0);
        check(!pending.confirm(wrong,wrong));
        check(invalid.vanilla.clicks==1);
        // Shift may fill a different player slot than the fixture's first-fit model.
        ChestDelivery.Frame reverse=new ChestDelivery.Frame(new int[]{0,0,-1,0,0,64},invalid.server.identities,3,0);
        check(pending.confirm(reverse,reverse));
        // A hidden cursor may catch up between the server proof and the next callback.
        for (boolean changedCursor:new boolean[]{true,false}) {
            DelayedChest race=new DelayedChest(new int[]{64,0,0,0,0,0},false);
            ChestExchange plan=new ChestExchange(race.server,false,32,64);
            plan.dispatch(race::read,step -> {},race::send);
            ChestDelivery.Frame snapshot=race.server;
            check(!plan.confirm(snapshot,new ChestDelivery.Frame(snapshot.counts,snapshot.identities,3,0)));
            check(plan.confirm(snapshot,snapshot));
            race.visible=new ChestDelivery.Frame(snapshot.counts,snapshot.identities,3,changedCursor ? 31 : 32);
            if (changedCursor) {
                denied("goal_precondition",() -> plan.dispatch(race::read,step -> {},race::send));
                check(race.vanilla.clicks==1);
            } else {
                plan.dispatch(race::read,step -> {},race::send);
                check(plan.confirm(race.server,race.server) && plan.complete() && race.vanilla.clicks==2);
            }
        }
    }

    /** Accepted C0E/S32, with a locally denied pickup and no spontaneous slot or cursor update. */
    private static void acceptedWithoutPrediction() throws Exception {
        DelayedChest box=new DelayedChest(new int[]{64,0,0,0,0,64},false);
        ChestDelivery.Frame original=box.visible;
        ChestExchange plan=new ChestExchange(original,false,32,64);
        int[] prepared={0}, refreshes={0};
        denied("input_busy",() -> plan.dispatch(box::read,step -> {
            throw new BridgeException("input_busy","held shortcut");
        },box::send));
        check(box.vanilla.clicks==0 && !plan.needsRefresh(original,original));
        plan.dispatch(box::read,step -> {
            check(step.slot==0 && step.button==1 && step.mode==0);
            prepared[0]++;
        },step -> {
            check(prepared[0]==1);
            box.send(step);
        });
        ChestDelivery.Frame held=box.server;
        check(held.cursor==32 && held.count(false)==32 && held.count(true)==64);
        check(!plan.needsRefresh(original,held));
        check(!plan.refresh(held,original,original,() -> refreshes[0]++));
        ChestDelivery.Frame foreign=new ChestDelivery.Frame(held.counts,held.identities,3,-1);
        check(!plan.needsRefresh(held,foreign));
        JsonObject partial=object();
        ChestDelivery.reportCursors(partial,held,box.visible);
        check(is(partial,"serverCursor","32") && is(partial,"clientCursor","0")
            && is(partial,"cursorSynchronized","false") && is(partial,"cursorEmpty","false")
            && is(partial,"inventorySynchronized","false"));
        // One resend is allowed. Even 60 seconds of lost replies cannot re-arm the click.
        for (int frame=0;frame<1200;frame++) {
            check(!plan.confirm(held,box.visible));
            check(plan.refresh(held,held,box.visible,() -> refreshes[0]++)==(frame==0));
        }
        denied("goal_precondition",() -> plan.dispatch(box::read,step -> prepared[0]++,box::send));
        check(box.vanilla.clicks==1 && refreshes[0]==1 && prepared[0]==1);
        // Window contents and cursor can be delivered in different packets.
        box.visible=new ChestDelivery.Frame(held.counts,held.identities,3,0);
        check(!plan.confirm(held,box.visible) && !plan.needsRefresh(held,box.visible));
        box.visible=held;
        check(plan.confirm(held,box.visible) && !plan.complete());
        ChestDelivery.reportCursors(partial,held,held);
        check(is(partial,"cursorSynchronized","true") && is(partial,"cursorEmpty","false"));
        plan.dispatch(box::read,step -> prepared[0]++,box::send);
        check(plan.refresh(box.server,box.server,box.visible,() -> { refreshes[0]++; box.visible=box.server; }));
        check(plan.confirm(box.server,box.visible) && plan.complete());
        check(refreshes[0]==2 && prepared[0]==2 && box.vanilla.clicks==2);
        check(box.server.count(true)==96 && box.server.count(false)==32 && box.server.cursor==0);
        ChestDelivery.reportCursors(partial,box.server,box.visible);
        check(is(partial,"cursorEmpty","true") && is(partial,"inventorySynchronized","true"));
        ChestDelivery.reportCursors(partial,box.server,original);
        check(is(partial,"cursorEmpty","false") && is(partial,"inventorySynchronized","false"));
        ChestDelivery.reportCursors(partial,foreign,foreign);
        check(is(partial,"cursorEmpty","false") && is(partial,"cursorSynchronized","false"));
        JsonObject missing=object("serverCursor",0,"cursorEmpty",true);
        ChestDelivery.reportCursors(missing,null,original);
        check(!missing.has("serverCursor") && is(missing,"cursorEmpty","false"));
        ChestDelivery.reportCursors(missing,held,null);
        check(!missing.has("clientCursor") && is(missing,"serverCursor","32") && is(missing,"cursorEmpty","false"));
    }

    private static void finalWindow() {
        JsonObject closed=GuiSnapshot.window(null,"",null);
        check(is(closed,"screenOpen","false") && !closed.has("windowId"));
        net.minecraft.inventory.Container container=new net.minecraft.inventory.Container() {
            public boolean canInteractWith(net.minecraft.entity.player.EntityPlayer player) { return true; }
        };
        container.windowId=17;
        net.minecraft.client.gui.inventory.GuiContainer screen=new net.minecraft.client.gui.inventory.GuiContainer(container) {
            protected void drawGuiContainerBackgroundLayer(float partialTicks,int x,int y) {}
        };
        JsonObject opened=GuiSnapshot.window(screen,"fresh",container);
        check(is(opened,"screenOpen","true") && is(opened,"screenId","fresh")
            && is(opened,"windowId","17") && is(opened,"openContainerMatches","true"));
        check(is(GuiSnapshot.window(screen,"stale",null),"openContainerMatches","false"));
    }

    private static void primitives() throws Exception {
        JsonObject target=object("x",1,"y",64,"z",5);
        JsonArray sources=new JsonArray();
        sources.add(target);
        JsonObject transfer=object("take",80,"amount",27,"sources",sources,"to",target);
        denied("goal_precondition", () -> ChestDelivery.validate(transfer));
        transfer.add("to",object("x",4,"y",64,"z",6));
        ChestDelivery.validate(transfer);
        int[] counts={64,16,-1,0,22,0};
        ChestDelivery.Frame frame=new ChestDelivery.Frame(counts,new String[6],3,0);
        check(frame.count(false)==80 && frame.count(true)==22);
        check(ChestDelivery.capacity(frame,false,64)==170 && ChestDelivery.capacity(frame,true,64)==48);
        check(ChestDelivery.source(counts,0,3,27)==1 && ChestDelivery.source(counts,0,3,9)==0);
        check(!frame.same(new ChestDelivery.Frame(counts,new String[6],3,1)));
        check(!frame.same(new ChestDelivery.Frame(new int[]{0,16,-1,64,22,0},new String[6],3,0)));
        check(frame.same(new ChestDelivery.Frame(counts.clone(),new String[6],3,0)));
        JsonObject changed=AeGoals.changes(java.util.Collections.singletonMap("a@0",16L),java.util.Collections.singletonMap("a@0",15L));
        check(changed.getAsJsonArray("rows").size()==1 && is(changed.getAsJsonArray("rows").get(0).getAsJsonObject(),"after","15"));
        JsonObject host=object("settings",object("A","OFF","B","ON"),"priority",12);
        check(AeGoals.matches(host,object("settings",object("A","OFF"),"priority",12)));
        check(!AeGoals.matches(host,object("settings",object("B","OFF"))));
        check(!AeGoals.matches(host,object("priority",10)));
        JsonArray entries=new JsonArray();
        entries.add(object("stack",object("registryName","fixture:plate","metadata",2)));
        JsonObject recipe=object("gregTech",object("items",object("outputs",object("entries",entries))));
        RecipeGoals.verifyOutput(recipe,object("item","fixture:plate","meta",2));
        denied("recipe_mismatch", () -> RecipeGoals.verifyOutput(recipe,object("item","fixture:plate","meta",4)));
        JsonArray handlers=new JsonArray();
        handlers.add(object("id","one","name","machine","index",4));
        JsonObject view=object("handlers",handlers);
        check(RecipeGoals.handler(view,"one")==4 && RecipeGoals.handler(view,"machine")==4);
        denied("not_found", () -> RecipeGoals.handler(view,"absent"));
        handlers.add(object("id","two","name","machine","index",5,"recipeMap","gt.recipe.example"));
        check(RecipeGoals.handler(view,"gt.recipe.example")==5);
        denied("goal_precondition", () -> RecipeGoals.handler(view,"machine"));
        check(RecipeGoals.handler(view,"two")==5);
        check(RecipeGoals.candidates(view,"example").get(0).getAsJsonObject().get("index").getAsInt()==5);
        String group=RecipeGoals.groupKey("owner",1,"id");
        check(group.equals(RecipeGoals.groupKey("owner",1,"id")));
        check(!group.equals(RecipeGoals.groupKey("owner",2,"id")) && !group.equals(RecipeGoals.groupKey("other",1,"id")));
        JsonArray visible=new JsonArray();
        JsonObject page=object("visibleRecipeIndices",visible);
        check(!RecipeGoals.visible(page,7));
        visible.add(new com.google.gson.JsonPrimitive(7));
        check(RecipeGoals.visible(page,7) && !RecipeGoals.visible(page,0));
        view.addProperty("hasMore",true);
        denied("goal_precondition", () -> RecipeGoals.handler(view,"two"));
    }
}
