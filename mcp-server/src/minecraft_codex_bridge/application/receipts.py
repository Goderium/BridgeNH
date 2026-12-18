"""Present semantic effects without losing order identities or original evidence."""
from __future__ import annotations

import json
from mcp import types

from .audit import recovery
from . import nei_receipts
from ..catalog.capabilities import capability, policy_discovery
from ..compact_protocol import argument_hint


def size(value):
    return len(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode())


def pick(value, fields):
    return {k: value[k] for k in fields.split() if k in value}


def bounded(rows, fields, budget, total=None):
    items = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        entry = pick(row, fields)
        if not entry:
            continue
        if len(items) >= 6 or size([*items, entry]) > budget:
            break
        items.append(entry)
    count = max(len(rows), total) if type(total) is int else len(rows)
    return {"candidates": items, "omitted": count - len(items)}


def goal_window(detail, refs):
    if type(detail.get("screenOpen")) is not bool:
        return {}
    if not detail["screenOpen"]:
        return {"screenOpen": False}
    card = pick(detail, "screenOpen screenKind screenId windowId supportedScopes")
    if (card.get("screenId") and type(card.get("windowId")) is int
            and detail.get("openContainerMatches") is True):
        ref = refs.issue("windowRef", pick(card, "screenId windowId"))
        if ref:
            card["windowRef"] = ref
    return card


def partial_card(value):
    card = pick(value, "readback screenId screenOpen screen windowId cursorEmpty sourceIndex confirmedTaken "
                       "clickCount serverCounts clientCounts guiOpened guiChanged bookmarksWritten bookmarkState groupRef recipeIndex unreadable")
    if any(k in value for k in ("serverCounts", "clientCounts", "observedWindow", "sourceIndex")):
        # Older bridges reported the local cursor alone, even after a server-side pickup.
        for side in ("client", "server"):
            counts = value.get(side + "Counts")
            amount = counts.get("cursor") if isinstance(counts, dict) else value.get(side + "Cursor")
            if type(amount) is int:
                card[side + "Cursor"] = amount
        client, server = card.get("clientCursor"), card.get("serverCursor")
        agreed = client is not None and client >= 0 and client == server
        card["cursorSynchronized"] = agreed and value.get("cursorSynchronized", True) is True
        card["inventorySynchronized"] = card["cursorSynchronized"] and value.get("inventorySynchronized") is True
        card["cursorEmpty"] = (card["inventorySynchronized"] and client == 0
                               and value.get("cursorEmpty", True) is True)
    if "lastClick" in value:
        card["lastClick"] = pick(value["lastClick"], "number windowId slot method expected predicted")
    if "parts" in value:
        card.update(bounded(value["parts"], "side registryName metadata", 670))
    if "resolvedItem" in value:
        card["resolvedItem"] = pick(value["resolvedItem"], "displayName registryName metadata")
    if "candidates" in value:
        card.update(bounded(value["candidates"], "machine name index", 520, value.get("handlerCount")))
    if "newEntryIds" in value:
        card["newEntryIds"] = value["newEntryIds"][:4]
        card["added"] = len(value["newEntryIds"])
    return card


def _recipe_previews(data):
    # Keep both machine-specific IDs, selection conditions and the actual continuation position.
    page = {**pick(data, "preview profile revision snapshotId nextOffset"), "results": []}
    for row in data["results"]:
        if size(page) + size(row) + 2 > 850:
            if page["results"]:
                break
            # Keep exact keys and quantities ahead of localized labels on long addon records.
            short = dict(row)
            for key in ("inputs", "outputs"):
                if key in row:
                    short[key] = [s[:2] if len(s) <= 3 else [*s[:2], None, *s[3:]] for s in row[key]]
            if size(page) + size(short) + 2 <= 850:
                row = short
            else:
                head = pick(row, "id handler also origin delta circuit eut ticks special fake")
                if size(page) + size(head) + 2 > 820:
                    head = pick(row, "id handler origin delta")
                row = {**head, "detailsRequired": True}
        page["results"].append(row)
    if len(page["results"]) < len(data["results"]):
        page["nextOffset"] = data.get("offset", 0) + len(page["results"])
    return page


def project(name, data, refs):
    if not isinstance(data, dict):
        return data
    if name == "mcb_packdata" and ("profile" in data or "projectId" in data or
                                  data.get("kind") == "recipe" or "recipe" in data.get("links", {})):
        if size(data) <= 870:
            return data
        if data.get("preview"):
            return _recipe_previews(data)
        summary = pick(data, "available profile projectId snapshotId revision latestUpdateId refreshRecommended origin delta")
        if "evidence" in data:
            summary["evidence"] = pick(data["evidence"], "basis frame traceIndex displayOwners class resource")
            if size(summary) > 710:
                summary["evidence"] = pick(data["evidence"], "basis traceIndex")
        if "attribution" in data:
            summary["comparison"] = data["attribution"]["comparison"]
            summary["addonRows"] = {k: sum(v["breakdown"].get("addon", {}).values())
                                    for k, v in data["attribution"]["counts"].items()}
        if "results" in data:
            if "previewArgs" in data and size(data["previewArgs"]) < 175:
                summary["previewArgs"] = data["previewArgs"]
            summary["results"] = []
            for item in data["results"]:
                if size(summary) + size(item) > 740:
                    break
                summary["results"].append(item)
            summary["nextOffset"] = data.get("nextOffset")
            if len(summary["results"]) < len(data["results"]):
                if summary["results"]:
                    summary["nextOffset"] = data.get("offset", 0) + len(summary["results"])
                else:
                    summary.pop("nextOffset", None)
                    summary["detailsRequired"] = True
        elif "recipe" in data.get("links", {}) and data["links"]["recipe"].get("records"):
            page = data["links"]["recipe"]
            links = {**pick(page, "revision nextOffset"), "records": []}
            summary.update(links={"recipe": links}, detailsRequired=True)
            for item in page["records"]:
                if size(summary) + size(item) > 800:
                    if links["records"]:
                        links["nextOffset"] = data.get("offset", 0) + len(links["records"])
                    else:
                        links.pop("nextOffset", None)
                    break
                links["records"].append(item)
        elif "datasets" in data:
            if "lastUpdate" in data:
                summary["lastUpdate"] = pick(data["lastUpdate"], "id changedSinceKnown")
            summary["datasets"] = {key: pick(row, "counts revision") for key, row in data["datasets"].items()}
        else:
            summary["detailsRequired"] = True
            if data.get("kind") == "recipe":
                formula = dict(data.get("formula") or data.get("record") or {})
                formula.pop("recipeOwner", None)
                if formula and size({**summary, "formula": formula}) <= 850:
                    summary["formula"] = formula
                for entry in data.get("upstream", []):
                    choices = [entry]
                    if "formula" in entry:
                        choices.append(pick(entry, "id formula"))
                    choices.extend((pick(entry, "resource metadata id family"), pick(entry, "id")))
                    for candidate in choices:
                        batch = [*summary.get("upstream", []), candidate]
                        if size({**summary, "upstream": batch}) <= 850:
                            summary["upstream"] = batch
                            break
        if size(summary) > 850:
            return {**pick(data, "profile snapshotId"), "detailsRequired": True}
        return summary
    if name.startswith("mcb_goal_"):
        envelope = pick(data, "status taskId revision phase replayAllowed outcomeUnknown completedSteps queued requestId resultExpired")
        detail = data.get("result", data)
        if not isinstance(detail, dict):
            return envelope
        goal = detail.get("goal", "")
        if goal in ("interact.open", "gui.window", "inventory.slots", "observe.at"):
            kind = {"observe.at": "world_inspect", "inventory.slots": "inventory"}.get(goal, "gui")
            return {**envelope, **pick(detail, "part"), **project("mcb_" + kind, detail, refs)}
        if goal == "nei.recipe":
            envelope.update(pick(detail, "guiChanged bookmarksWritten bookmarkState resolvedItem"))
            if "itemCandidates" in detail:
                return {**envelope, **pick(detail, "selectionRequired match itemCount unreadable itemCandidates"),
                        "omitted": detail["itemCount"] - len(detail["itemCandidates"])}
            if "candidates" in detail:
                return {**envelope, **pick(detail, "screenId handlerCount bookmarkState"),
                        **bounded(detail["candidates"], "name machine index", 475, detail.get("handlerCount"))}
            card = project("mcb_nei", detail, refs)
            if isinstance(card.get("handler"), dict):
                card["handler"] = pick(card["handler"], "id")
            return {**envelope, **pick(card, "recipe handler recipeCount"),
                    **pick(detail, "groupRef savedItemCount machine bookmarkState")}
        if goal in ("ae.setup", "gui.set"):
            return {**envelope, **goal_window(detail, refs), **pick(detail, "serverConfirmed"),
                    **pick(detail.get("after", {}), "priority settings owner")}
        if goal == "ae.craft":
            envelope.update(goal_window(detail, refs))
        if goal == "move.arrive":
            return {**envelope, **pick(detail, "serverArrivalConfirmed clientSyncObserved"), "after": pick(detail.get("after", {}), "x y z")}
        return {**envelope, **pick(detail, "goal part enabled mouseGrabbed emergencyReleaseCount source moved delivered retained playerBefore playerAfter remaining withdrawals destinationBefore destinationAfter cursorEmpty clientCursor serverCursor cursorSynchronized inventorySynchronized stockChanges "
            "serverConfirmed clientConfirmed priority settings before after owner craftingId state delivery "
            "amount selectedCpuSerial slot groupRef deletedCount cleanupComplete selected afterArrival "
            "serverArrivalConfirmed clientSyncObserved screenId screenOpen changes")}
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
        if "supportedScopes" in data:
            out["supportedScopes"] = data["supportedScopes"]
        if "serverConfirmed" in data:
            out["serverConfirmed"] = data["serverConfirmed"]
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
        for field in ("parts", "terminalParts"):
            faces = [pick(x, "side registryName metadata") for x in data.get(field, [])
                     if isinstance(x, dict) and type(x.get("side")) is int and 0 <= x["side"] <= 5]
            if faces:
                block[field] = faces
        if "parts" in block:
            out["parts"] = []
            for face in block["parts"]:
                row = {**face, "face": ("down", "up", "north", "south", "west", "east")[face["side"]]}
                if face in block.get("terminalParts", []):
                    row["terminal"] = True
                if size(out) + size(row) > 690:
                    out["partsOmitted"] = len(block["parts"]) - len(out["parts"])
                    break
                out["parts"].append(row)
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
    if name in ("mcb_items", "mcb_item_variants") and isinstance(data.get("items"), list):
        return {**pick(data, "totalMatched nextOffset hasMore truncated registryName query"),
                **bounded(data["items"], "registryName metadata displayName", 530)}
    if name == "mcb_nei_view" and data.get("section") in ("handlers", "panel", "recipe", "recipes"):
        page = nei_receipts.page(data)
        if page is not None:
            return page
    if size(data) <= 725 and name != "mcb_nei":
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
            out.update(pick(data, "handler recipeCount offset"))
            out["recipe"] = nei_receipts.recipe(recipes[0])
    elif name == "mcb_ae":
        out["entries"] = [pick(e, "resourceId name amount craftable") for e in data.get("entries", [])[:4]]
        out["state"] = pick(data.get("state", {}), "settings owner priority")
    else:
        for k, v in data.items():
            if k not in out and len(k) < 50 and size(v) < 250 and size(out) + size(v) < 620:
                out[k] = v
    return out


def present(result, name, args, refs, audit, *, full=False, event=None, unknown=False, prior_policy=None):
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
    critical = (name.startswith("mcb_goal_") and ("taskId" in evidence or "requestId" in evidence) or unknown or evidence.get("outcomeUnknown") or evidence.get("partial")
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
                if (name == "mcb_policy" and args.get("scope") != "defaults"
                        and (event or args.get("action") in ("set", "reload"))):
                    output["data"]["discovery"] = policy_discovery(data, prior_policy)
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
            if report.get("partialObservation"):
                output["observed"] = partial_card(report["partialObservation"])
            if error.get("code") in ("INVALID_ARGUMENTS", "invalid_args", "goal_precondition"):
                if name.startswith("mcb_goal_"):
                    key, op = name.removeprefix("mcb_goal_").split("_", 1)
                    output["help"].update(argument_hint(key, {**args, "op": op}))
                else:
                    output["help"].update(pick(error, "example partExample"))
            if error.get("code") == "not_found" and name == "mcb_goal_nei_recipe":
                output["help"]["next"] = "Check observed candidates. Use name for localized output or item + meta with a new requestId."
            if error.get("code") in ("stale_reference", "stale_screen"):
                output["help"]["next"] = "Read the current target or mcb_gui op=window. Discard old references."
        if value.get("playerHandoff"):
            output["playerHandoff"] = value["playerHandoff"]
        if event:
            output["policyChange"] = event
        if critical or not ok:
            output["automaticReplayAllowed"] = False
            output["recovery"] = evidence
    else:
        output = dict(value)
        if ok and name.startswith("mcb_goal_"):
            detail = report.get("result", report)
            if isinstance(detail, dict) and detail.get("goal") in ("gui.set", "ae.setup", "ae.craft"):
                window = goal_window(detail, refs)
                if "windowRef" in window:
                    enriched = {**detail, "windowRef": window["windowRef"]}
                    output["data"] = {**report, "result": enriched} if "result" in report else enriched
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
            if name == "mcb_policy" and ok:
                card = output.get("data", {})
                card.pop("scopeLabel", None)
                if size(output) > 1024 and "discovery" in card:
                    card["discovery"] = {"more": card["discovery"]["more"]}
            if name.startswith("mcb_goal_") and ok and not output.get("auditUnavailable"):
                card = output.get("data", {})
                if "slots" in card:
                    while card["slots"] and size(output) > 1024:
                        card["slots"].pop()
                        card["slotsOmitted"] = card.get("slotsOmitted", 0) + 1
                if card.get("windowRef") and size(output) > 1024:
                    card.pop("supportedScopes", None)
                    if size(output) > 1024:
                        card.pop("screenId", None)
            if (ok and not output.get("auditUnavailable") and isinstance(output.get("data"), dict)
                    and (name in ("mcb_nei", "mcb_nei_view")
                         or name.startswith("mcb_goal_") and ("bookmarkState" in output["data"] or "recipe" in output["data"]))):
                nei_receipts.fit(output, size)
            if size(output) > (1024 if ok else 2048) and "data" in output and not output.get("auditUnavailable"):
                output["data"] = pick(output["data"] if isinstance(output["data"], dict) else {}, "screenOpen screenKind screenId windowId windowRef targetRef status requestId "
                                                       "taskId revision phase serverConfirmed clientConfirmed complete submitted groupRef craftingId amount slot moved delivered clientCursor serverCursor cursorSynchronized inventorySynchronized cursorEmpty outcomeUnknown guiChanged bookmarksWritten bookmarkState detailsRequired")
            if not ok and "observed" in output and not output.get("auditUnavailable"):
                card = output["observed"]
                for field in ("candidates", "newEntryIds", "screen", "lastClick"):
                    if size(output) <= 2048:
                        break
                    card.pop(field, None)
            if not urgent and not critical and "error" in output:
                output["error"] = pick(output["error"], "code outcomeUnknown outcome_unknown original_action_executed")
    result.structuredContent = output
    result.content = [types.TextContent(type="text", text=json.dumps(output, ensure_ascii=False,
                      separators=(",", ":"), allow_nan=False)),
                      *[c for c in result.content if not isinstance(c, types.TextContent)]]
    return result.model_dump(mode="json", by_alias=True, exclude_none=True)
