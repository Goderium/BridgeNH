package com.Goderium.BridgeNH.common.bridge;

import com.Goderium.BridgeNH.common.bridge.ChestDelivery.Frame;
import java.util.ArrayList;
import java.util.List;
import java.util.Objects;
import java.util.function.Consumer;
import java.util.function.Supplier;

import static com.Goderium.BridgeNH.common.bridge.NativeGoals.require;

/** One source stack. Issuing a click and observing its effects are separate transitions. */
final class ChestExchange {
    static final class Step {
        final int slot, button, mode, count, cursor, player, chest;
        final int[] layout;

        Step(int slot, int button, int mode, int count, int cursor, int player, int chest, int[] layout) {
            this.slot=slot; this.button=button; this.mode=mode; this.count=count;
            this.cursor=cursor; this.player=player; this.chest=chest; this.layout=layout;
        }

        boolean matches(Frame start, Frame actual, int limit) {
            if (actual.cursor!=cursor || actual.split!=start.split || actual.counts.length!=layout.length
                    || actual.count(true)!=player || actual.count(false)!=chest) return false;
            for (int i=0;i<layout.length;i++) {
                int value=actual.counts[i];
                if (start.counts[i]<0) {
                    if (value!=-1 || !Objects.equals(start.identities[i],actual.identities[i])) return false;
                } else if (mode==1 && (i<start.split)!=(slot<start.split)) {
                    // Shift-click chooses its own merge slots on the opposite side.
                    if (value<start.counts[i] || value>limit) return false;
                } else if (value!=layout[i]) return false;
            }
            return true;
        }
    }

    private final Frame start;
    private final int limit;
    private final List<Step> steps=new ArrayList<>();
    private int sent;
    private Frame ready;
    private Frame beforePending;
    private int refreshedThrough;
    private boolean complete;

    ChestExchange(Frame start, boolean deposit, int quantity, int limit) throws Exception {
        require(start.cursor==0 && quantity>0,"A transfer needs an empty cursor and a positive count.");
        this.start=start;
        this.ready=start;
        this.limit=limit;
        // Plan only. No inventory object or player state is changed by this simulation.
        ChestDelivery.transfer(start,deposit,quantity,limit,(prior,slot,button,mode,count,cursor,player,chest) -> {
            int[] layout=prior.counts.clone();
            layout[slot]=count;
            steps.add(new Step(slot,button,mode,count,cursor,player,chest,layout));
            return new Frame(layout,prior.identities,prior.split,cursor);
        });
        require(steps.get(steps.size()-1).cursor==0 && steps.size()<=33,"Invalid split gesture.");
        for (int i=0;i<steps.size()-1;i++)
            require(steps.get(i).cursor>0 && steps.get(i).mode==0,"Only one source stack per exchange.");
    }

    /** The optional GUI input hook must run before prediction, on the actual window. */
    void dispatch(Supplier<Frame> local, Consumer<Step> prepare, Consumer<Step> send) {
        require(ready!=null && !complete,"A transfer is already pending or complete.");
        prepare.accept(steps.get(sent));
        Frame before=local.get();
        require(before.same(ready),"Chest or cursor changed before click.");
        ready=null;
        while (sent<steps.size()) {
            beforePending=before;
            Step step=steps.get(sent++);
            send.accept(step);
            if (sent==steps.size()) return;
            before=local.get();
            if (!step.matches(start,before,limit)) return;
        }
    }

    private boolean expected(Frame server) {
        return ready==null && !complete && sent>0 && steps.get(sent-1).matches(start,server,limit);
    }

    /** A successful transaction can suppress slot updates even if local pickup was skipped.
     * Accept only the known before/after observations and never refresh an unrelated change. */
    boolean needsRefresh(Frame server, Frame client) {
        if (sent==refreshedThrough || !expected(server) || server.same(client)) return false;
        return (client.sameSlots(beforePending) || client.sameSlots(server))
            && (client.cursor==0 || client.cursor==beforePending.cursor || client.cursor==server.cursor);
    }

    /** Called on the integrated server after rechecking the bound container and transaction. */
    boolean refresh(Frame observed, Frame current, Frame client, Runnable resend) {
        if (!observed.same(current) || !needsRefresh(current,client)) return false;
        refreshedThrough=sent;
        resend.run();
        return true;
    }

    boolean confirm(Frame server, Frame client) {
        if (!expected(server) || !server.same(client)) return false;
        if (sent==steps.size()) complete=true;
        else ready=client;
        return true;
    }

    boolean complete() { return complete; }
}
