"""Present semantic effects without losing order identities or original evidence."""
from __future__ import annotations

import json
from mcp import types

from .audit import recovery
from ..catalog.capabilities import capability


def size(value):
    return len(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode())


def pick(value, fields):
    return {k: value[k] for k in fields.split() if k in value}


def project(name, data, refs):
    if not isinstance(data, dict):
        return data
    if name == "mcb_health":
        out = pick(data, "sessionId gameVersion modVersion profile clientTicks referenceEpoch")
        out["build"] = (data.get("executingBridge") or {}).get("buildFingerprint")
        out["readiness"] = pick(data.get("readiness", {}), "stage playerPresent worldReady world")
        out["policy"] = (data.get("operationPolicy") or {}).get("selected")
        return out
    if name == "mcb_snapshot":
        out = pick(data, "sessionId clientTicks worldLoaded screenId screenKind paused world inputTicksRemaining")
        out["player"] = pick(data.get("player") or {}, "x feetY z yaw pitch food health creative flying onGround selectedHotbarSlot")
        out["inputTask"] = pick(data.get("inputTask") or {}, "taskId owner status")
        out["background"] = pick(data.get("background") or {}, "enabled emergencyReleaseCount")
        return out
    if name == "mcb_policy":
        return {**pick(data, "available revision selected scopeKind scopeLabel"),
                "effective": pick(data.get("effective", {}), "supply direct machineRead canTeleport movement")}
    if name in ("mcb_gui", "mcb_open_inventory", "mcb_inventory"):
        out = pick(data, "screen screenId screenKind screenOpen windowId totalSlots truncated selectedHotbarSlot cursorItem")
        win = pick(data, "windowId screenId") if data.get("screenId") else {}
        if win and (ref := refs.issue("windowRef", win)):
            out["windowRef"] = ref
        slots = [s for s in data.get("slots", []) if s.get("item")]
        out["occupied"] = len(slots)
        out["slots"] = []
        for slot in slots:
            item = slot["item"]
            key = "index" if name == "mcb_inventory" else "slot"
            row = {key: slot[key], **pick(item, "registryName metadata count hasTag displayName")}
            if not item.get("hasTag", True) and (key == "index" or "windowId" in win):
                identity = pick(item, "registryName metadata count")
                if len(identity) == 3 and (ref := refs.issue("stackRef", {**win, "slot": slot[key], "item": identity})):
                    row["stackRef"] = ref
            if size(out) + size(row) > 745:
                out["slotsOmitted"] = len(slots) - len(out["slots"])
                break
            out["slots"].append(row)
        return out
    if name == "mcb_world_inspect":
        block = pick(data, "x y z registryName metadata")
        if isinstance(data.get("tileClass"), str):
            block["tileClass"] = data["tileClass"]
        gt = data.get("gregtech") or {}
        if type(gt.get("metaTileId")) is int:
            block["metaTileId"] = gt["metaTileId"]
        out = {**block, **pick(data, "dimension source metaTileId")}
        if (all(k in block for k in ("x", "y", "z", "registryName", "metadata"))
                and refs.current and data.get("dimension") == refs.current.dimension):
            out["targetRef"] = refs.issue("targetRef", block)
        hosts = (data.get("ae") or {}).get("hosts", [])
        if hosts:
            out["configuration"] = hosts[0].get("configuration")
        return out
    if name == "mcb_approach":
        out = pick(data, "status strategy readyTargetIndices movementDispatched interactionDispatched "
                         "interactionEffectConfirmed replayAllowed elapsedMs")
        out["player"] = pick(data.get("actualPlayer") or {}, "x feetY z yaw pitch")
        if isinstance(data.get("gui"), dict):
            out["gui"] = project("mcb_gui", data["gui"], refs)
        return out
    if name == "mcb_teleport":
        return pick(data, "state dimension after serverArrivalConfirmed clientSyncObserved automaticRetryAllowed elapsedMillis")
    if name in ("mcb_observe", "mcb_sequence"):
        out = pick(data, "status cleanupStatus elapsed_ms replayAllowed")
        out["steps"] = []
        for step in data.get("steps", []):
            row = pick(step, "id status dispatched")
            observation = step.get("observation")
            if observation and size(observation) + size(out) < 580:
                row["observation"] = observation
            elif observation:
                row["summarized"] = True
            out["steps"].append(row)
        return out
    if size(data) <= 725:
        return data
    out = pick(data, "status phase resultCode complete completed submitted confirmed serverConfirmed verified "
                     "source action screenId windowId taskId requestId orderId replayAllowed resumable "
                     "outcomeUnknown outcome_unknown partial stopped nextOffset hasMore truncated total")
    if isinstance(out.get("completed"), list):
        completed = out.pop("completed")
        out["completedCount"] = len(completed)
        if completed and isinstance(completed[-1], dict):
            out["last"] = pick(completed[-1], "index status after serverConfirmed verified")
    if name == "mcb_ae_order":
        native = data.get("native") or {}
        out.update(pick(native, "craftingId state amount completionEvidence"))
        out["delivery"] = pick(native.get("delivery") or {}, "slot amount serverConfirmed cursorEmpty")
        out["clientDelivery"] = pick(data.get("clientDelivery") or {}, "confirmed slot amount")
    elif name == "mcb_nei":
        recipes = data.get("recipes", [])
        if recipes:
            gt = recipes[0].get("gregTech") or {}
            out.update(pick(data, "handler recipeCount offset"))
            out["recipe"] = {**pick(recipes[0], "recipeIndex"), **pick(gt, "rawEUt rawDurationTicks enabled")}
            for side in ("inputs", "outputs"):
                entries = (gt.get("items") or {}).get(side, {}).get("entries", [])
                entries = entries or recipes[0].get(side, [])
                out["recipe"][side] = [{**pick(e.get("stack") or e.get("item") or {}, "registryName metadata count"),
                                       **pick(e, "chance alternativesTotal")} for e in entries[:3]]
                if len(entries) > 3:
                    out["recipe"]["truncated"] = True
    elif name == "mcb_ae":
        out["entries"] = [pick(e, "resourceId name amount craftable") for e in data.get("entries", [])[:4]]
        out["state"] = pick(data.get("state", {}), "settings owner")
    else:
        for k, v in data.items():
            if k not in out and len(k) < 50 and size(v) < 250 and size(out) + size(v) < 620:
                out[k] = v
    return out


def present(result, name, args, refs, audit, *, full=False, event=None, unknown=False):
    value = result.structuredContent
    data = value.get("data", {})
    report = data if isinstance(data, dict) else {}
    error = value.get("error") or report.get("error") or {}
    if not isinstance(error, dict):
        error = {}
    ok = value.get("ok") is True
    evidence = recovery(value)
    urgent = bool(value.get("playerHandoff") or event or error.get("code") in
                  ("manual_override", "policy_changed", "stale_reference"))
    critical = (unknown or evidence.get("outcomeUnknown") or evidence.get("partial")
                or name in ("mcb_ae_order", "mcb_survival_order", "mcb_action_chain")
                or "orderId" in evidence or "craftingId" in evidence)
    if critical:
        evidence = {**recovery(args), **evidence}
    output = {"ok": ok}
    if not full:
        output["capability"] = capability(name)
        if ok:
            try:
                output["data"] = project(name, data, refs)
            except (KeyError, IndexError, AttributeError, TypeError, ValueError):
                # A version-specific optional field must not turn an acknowledged
                # action into an unknown transport failure. Keep the complete record.
                output["data"] = {"detailsRequired": True}
        else:
            output["error"] = pick(error, "code argument_path rule original_action_executed outcome_unknown "
                                          "outcomeUnknown replayAllowed recoveryTool actionIds")
            output["error"].setdefault("code", "OPERATION_INCOMPLETE")
            output["error"]["message"] = str(error.get("message", "Inspect the operation."))[:195]
            progress = pick(report, "status phase failedIndex failedPhase completedSteps dispatchedActions acknowledgedActions "
                                    "dispatchedActionAttempts resumable requestId orderId")
            if progress:
                output["progress"] = progress
            output["help"] = {"capability": capability(name)}
        if value.get("playerHandoff"):
            output["playerHandoff"] = value["playerHandoff"]
        if event:
            output["policyChange"] = event
        if critical or not ok:
            output["automaticReplayAllowed"] = False
            output["recovery"] = evidence
    else:
        output = dict(value)
        if event:
            output["policyChange"] = event
    projected = not full and (output.get("data") != data or ok and size(output) > 1024)
    if critical or not ok or projected:
        try:
            # An error or an ambiguous effect must be recoverable before delivery.
            output["receiptId"] = audit.save(name, args, value, critical=2 if critical else int(not ok))
        except Exception as exc:
            output["auditUnavailable"] = True
            output["storageError"] = type(exc).__name__
            if critical:
                output["automaticReplayAllowed"] = False
                output["recovery"] = {**recovery(args), **evidence}
                output["recoveryEvidence"] = {"data": data, "error": error}
    if not full:
        if projected:
            output["summarized"] = True
        if size(output) > (1024 if ok else 2048):
            if "data" in output and not output.get("auditUnavailable"):
                output["data"] = pick(output["data"] if isinstance(output["data"], dict) else {}, "screenId windowId windowRef targetRef status requestId "
                                                       "taskId phase serverConfirmed complete submitted")
            if not urgent and not critical and "error" in output:
                output["error"] = pick(output["error"], "code outcomeUnknown outcome_unknown original_action_executed")
    result.structuredContent = output
    result.content = [types.TextContent(type="text", text=json.dumps(output, ensure_ascii=False,
                      separators=(",", ":"), allow_nan=False)),
                      *[c for c in result.content if not isinstance(c, types.TextContent)]]
    return result.model_dump(mode="json", by_alias=True, exclude_none=True)
