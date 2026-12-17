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

    /** Never resubmit a pending step. Continue in this callback only on an exact split prediction. */
    void dispatch(Supplier<Frame> local, Consumer<Step> send) {
        require(ready!=null && !complete,"A transfer is already pending or complete.");
        Frame before=local.get();
        require(before.same(ready) || (sent>0 && before.sameSlots(ready) && before.cursor==steps.get(sent-1).cursor),
            "Chest or cursor changed before click.");
        ready=null;
        while (sent<steps.size()) {
            Step step=steps.get(sent++);
            send.accept(step);
            // The last click (including every Shift) always goes straight to the two-sided barrier.
            if (sent==steps.size() || !step.matches(start,local.get(),limit)) return;
        }
    }

    /** Poll observations only. The server must prove the held quantity even on a client
     * that has received the slot changes but has not rendered the intermediate cursor. */
    boolean confirm(Frame server, Frame client) {
        if (ready!=null || complete || sent==0) return false;
        Step step=steps.get(sent-1);
        if (!step.matches(start,server,limit) || !server.sameSlots(client)) return false;
        if (sent==steps.size()) {
            if (client.cursor!=0) return false;
            complete=true;
        } else {
            if (client.cursor!=server.cursor && client.cursor!=0) return false;
            ready=client;
        }
        return true;
    }

    boolean complete() { return complete; }
}
