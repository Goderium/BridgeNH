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
            if ("late".equals(id)) job.stop("manual_override");
            return object("serverConfirmed", true, "goal",a.get("goal"));
        }, work::addLast);
        GameQueue.Control guard = new GameQueue.Control();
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
            check(work.isEmpty() && executed.remove().equals(id) && executed.isEmpty());
        }
        for (int i=0; i<33; i++) {
            jobs.submit(declaration("extra"+i),guard,true);
            work.removeFirst().run();
        }
        check(is(jobs.submit(first,guard,true),"resultExpired","true") && work.isEmpty());
        primitives();
        inventory();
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
            ChestDelivery.Frame partial = ChestDelivery.transfer(a,false,n,64,clicks);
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
        view.addProperty("hasMore",true);
        denied("goal_precondition", () -> RecipeGoals.handler(view,"two"));
    }
}
