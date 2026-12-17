package com.Goderium.BridgeNH.common.bridge;

import com.Goderium.BridgeNH.util.BridgeException;
import com.Goderium.BridgeNH.util.JsonData;
import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import java.util.ArrayDeque;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.concurrent.ExecutionException;
import java.util.concurrent.Executor;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;

/** Session-local single writer. Waiting callers never hold the admission or game queue locks. */
public final class GoalTasks {
    static final String RUN = "goal.v1.run", SUBMIT = "goal.v1.submit", CONTROL = "goal.v1.control", READ = "goal.v1.read";
    interface Runner { JsonObject execute(JsonObject declaration, Job job) throws Exception; }
    private final Runner runner;
    private final Executor executor;
    private final Map<String, Job> jobs = new LinkedHashMap<>();
    private final java.util.Set<String> inserted = new java.util.HashSet<>();
    private final ArrayDeque<Job> retained = new ArrayDeque<>();
    private volatile Job active;

    GoalTasks(Runner runner) {
        this(runner, Executors.newSingleThreadExecutor(r -> {
            Thread t = new Thread(r, "BridgeNH native goals");
            t.setDaemon(true);
            return t;
        }));
    }

    GoalTasks(Runner runner, Executor executor) {
        this.runner = runner;
        this.executor = executor;
    }

    static boolean handles(String op) {
        return RUN.equals(op) || SUBMIT.equals(op) || READ.equals(op) || CONTROL.equals(op);
    }

    static String id(JsonObject args, String key) {
        String id = JsonData.string(args, key);
        if (id.isEmpty() || id.length() > 96 || (id.indexOf('/') >= 0 && !"item".equals(key))) throw new BridgeException("invalid_args", "Invalid " + key);
        return id;
    }

    boolean busy() { return active != null; }

    void interrupt(String reason) {
        Job job = active;
        if (job != null) job.stop(reason);
    }

    JsonObject submit(JsonObject args, GameQueue.Control guard, boolean defer) throws InterruptedException {
        Job job;
        String key = id(args, "owner") + "/" + id(args, "requestId");
        synchronized (this) {
            job = jobs.get(key);
            if (job == null) {
                if (inserted.contains(key)) throw new BridgeException("request_conflict", "Step ID already reserved.");
                if (active != null && active.running()) throw new BridgeException("busy", "A native goal owns the action lane.");
                if (jobs.size() >= 1024) throw new BridgeException("goal_capacity", "Session task identity capacity reached.");
                job = new Job(args.deepCopy(), guard);
                jobs.put(key, job);
                active = job;
                Job submitted = job;
                executor.execute(() -> run(submitted));
            } else if (!job.args.equals(args)) {
                throw new BridgeException("request_conflict", "The requestId belongs to another declaration.");
            }
        }
        return job.observe(-1, defer ? 0 : 5000);
    }

    JsonObject control(JsonObject args) throws InterruptedException {
        String key = id(args, "owner") + "/" + id(args, "taskId");
        Job job;
        synchronized (this) { job = jobs.get(key); }
        if (job == null) throw new BridgeException("unknown_task", "Check taskId, binding and session. Do not resubmit.");
        switch (JsonData.string(args, "goal")) {
            case "task.progress": break;
            case "task.stop": job.stop("cancelled"); break;
            case "task.insert":
                synchronized (this) {
                    String step = id(args,"owner") + "/" + id(args,"requestId");
                    if (jobs.containsKey(step) || inserted.contains(step) && !job.inserts.containsKey(id(args,"requestId")))
                        throw new BridgeException("request_conflict", "Step identity already in use.");
                    job.insert(args);
                    inserted.add(step);
                }
                break;
            case "task.wait":
                return job.observe(JsonData.integer(args, "revision", 0, Integer.MAX_VALUE),
                    args.has("waitMs") ? JsonData.integer(args, "waitMs", 0, 4000) : 2000);
            default: throw new BridgeException("invalid_args", "Unknown task control.");
        }
        return job.observe(-1, 0);
    }

    private void run(Job job) {
        try {
            JsonObject goal = job.args;
            do {
                job.check();
                job.progress(JsonData.string(goal, "goal"));
                JsonObject result = runner.execute(goal, job);
                goal = job.completed(goal, result);
            } while (goal != null);
        } catch (Exception error) {
            job.reconcile();
            Throwable cause = error instanceof ExecutionException ? error.getCause() : error;
            job.fail(cause instanceof BridgeException ? (BridgeException) cause :
                new BridgeException("goal_failed", "Native step failed. Inspect state before further action."));
        } finally {
            synchronized (this) {
                job.readback = null;
                if (active == job) active = null;
                retained.addLast(job);
                if (retained.size() > 32) retained.removeFirst().discardResult();
            }
        }
    }

    static final class Job {
        final JsonObject args;
        final GameQueue.Control guard;
        final long until = System.nanoTime() + TimeUnit.SECONDS.toNanos(120);
        private final ArrayDeque<JsonObject> queue = new ArrayDeque<>();
        private final Map<String, JsonObject> inserts = new LinkedHashMap<>();
        private volatile String status = "running";
        private String phase = "queued";
        private volatile String stopped;
        private int revision, completed;
        private boolean dispatched;
        private JsonObject result;
        private JsonArray steps = new JsonArray();
        private boolean expired;
        // Written only by the native worker. Publish one bounded observation on failure.
        java.util.concurrent.Callable<JsonObject> readback;
        private JsonObject partial;

        void reconcile() {
            if (readback == null) return;
            JsonObject observed;
            try { observed = readback.call(); }
            catch (Exception | LinkageError ignored) {
                observed = NativeGoals.object("readback", "unavailable");
                if (ignored instanceof InterruptedException) Thread.currentThread().interrupt();
            }
            synchronized (this) { partial = observed; }
        }

        synchronized void discardResult() {
            result = null;
            partial = null;
            steps = null;
            expired = true;
        }
        private BridgeException error;

        Job(JsonObject args, GameQueue.Control guard) {
            this.args = args;
            this.guard = guard;
        }

        void check() {
            guard.checkExecution();
            if (stopped != null) throw new BridgeException(stopped, "Native job stopped at a checked boundary.");
            if (System.nanoTime() >= until) throw new BridgeException("timeout", "Native goal deadline reached.");
        }

        synchronized void markWrite() { check(); dispatched = true; }
        synchronized void progress(String value) { phase = value; revision++; notifyAll(); }
        synchronized void stop(String code) {
            if (running() && stopped == null) {
                stopped = code;
                progress("stopping");
            }
        }
        boolean running() { return "running".equals(status); }

        synchronized void insert(JsonObject input) {
            String key = id(input, "requestId");
            JsonObject step = input.getAsJsonObject("next");
            if (step == null) throw new BridgeException("invalid_args", "Supply a next goal.");
            if (inserts.containsKey(key)) {
                if (!inserts.get(key).equals(step)) throw new BridgeException("request_conflict", "Insertion ID conflict.");
                return;
            }
            check();
            if (!running() || inserts.size() >= 8) throw new BridgeException("not_insertable", "Task ended or queue full.");
            String target = JsonData.string(step,"goal");
            switch (target) {
                case "move.arrive": case "interact.open": case "inventory.deliver": case "nei.recipe":
                case "nei.remove": case "ae.setup": case "ae.craft": break;
                default: throw new BridgeException("invalid_args", "Use an independent write goal.");
            }
            NativeGoals.validate(step);
            JsonObject next = step.deepCopy();
            if (next.has("requestId") || next.has("owner") || next.has("session") || next.has("context")
                    || next.has("guard") || next.has("windowId") || next.has("screenId") || next.has("slot"))
                throw new BridgeException("invalid_args", "Nested context is not accepted.");
            inserts.put(key, step.deepCopy());
            next.addProperty("requestId", key);
            queue.addLast(next);
            progress(phase);
        }

        synchronized JsonObject completed(JsonObject goal, JsonObject value) {
            check();
            result = value;
            if (!inserts.isEmpty()) {
                JsonObject receipt = NativeGoals.object("requestId",goal.get("requestId"),"goal",goal.get("goal"));
                for (String field : new String[]{"groupRef","craftingId","delivered","moved","retained","serverConfirmed"})
                    if (value.has(field)) receipt.add(field,value.get(field));
                steps.add(receipt);
            }
            completed++;
            if (!queue.isEmpty()) {
                check();
                // The completed write is accounted for in steps. A later lookup
                // miss must not inherit uncertainty from its confirmed predecessor.
                dispatched = false;
                readback = null;
                return queue.removeFirst();
            }
            status = "completed";
            progress("done");
            return null;
        }

        synchronized void fail(BridgeException cause) {
            error = stopped == null ? cause : new BridgeException(stopped, "The active task was stopped.");
            status = stopped != null ? "cancelled" : dispatched ? "unknown" : "failed";
            progress(phase);
        }

        synchronized JsonObject observe(int after, int millis) throws InterruptedException {
            long deadline = System.nanoTime() + TimeUnit.MILLISECONDS.toNanos(millis);
            while (running() && (after == -1 || revision == after)) {
                long left = deadline - System.nanoTime();
                if (left <= 0) break;
                TimeUnit.NANOSECONDS.timedWait(this, left);
            }
            JsonObject out = new JsonObject();
            out.add("taskId", args.get("requestId"));
            out.addProperty("revision", revision);
            out.addProperty("phase", phase);
            out.addProperty("status", status);
            out.addProperty("completedSteps", completed);
            out.addProperty("queued", queue.size());
            out.addProperty("replayAllowed", false);
            if (expired) out.addProperty("resultExpired",true);
            if (steps != null && steps.size() > 0) out.add("steps",steps.deepCopy());
            if (result != null) out.add("result", result.deepCopy());
            if (error != null) {
                if (partial != null) out.add("partialObservation", partial.deepCopy());
                out.addProperty("code", error.code);
                out.addProperty("message", error.getMessage());
                out.addProperty("outcomeUnknown", dispatched);
            }
            return out;
        }
    }
}
