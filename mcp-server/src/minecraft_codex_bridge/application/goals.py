"""Direct bounded goals. Only the named native contracts may use this route."""
from __future__ import annotations

from types import SimpleNamespace
from time import monotonic

from ..backend_transport import fingerprint
from ..bridge import BridgeError, reference_scope
from ..call_timing import timing_scope
from ..compact_protocol import GOALS, ROUTES, PART_EXAMPLE, example
from ..knowledge import capture_scope
from .receipts import present
from .results import _result

READ = {"observe.at", "inventory.slots", "gui.window", "ae.host"}
FIELDS = {
    "move.arrive": "x y z", "interact.open": "x y z stand part", "observe.at": "x y z",
    "inventory.slots": "", "inventory.deliver": "item meta take amount sources to",
    "gui.window": "", "gui.dismiss": "", "gui.set": "settings priority",
    "nei.recipe": "name item meta machine bookmark", "nei.remove": "groupRef",
    "ae.host": "x y z part", "ae.setup": "x y z part priority settings",
    "ae.craft": "x y z part item meta amount",
    "task.progress": "taskId", "task.wait": "taskId revision waitMs",
    "task.stop": "taskId", "task.insert": "taskId requestId next", "task.handoff": "",
}


def direct(name, args):
    key = name.removeprefix("mcb_")
    return key in GOALS and args.get("op") in GOALS[key][0]


def invalid(message):
    raise BridgeError("INVALID_ARGUMENTS", message, original_action_executed=False, outcome_unknown=False)


def template(tool, op, policy, refs):
    goal = tool.removeprefix("mcb_") + "." + op
    selected = (policy or {}).get("selected", {})
    if goal not in FIELDS:
        invalid("Unknown goal.")
    if (selected.get("readOnly") and goal not in READ and not goal.startswith("task.") or
            (goal.startswith("ae.") or goal == "gui.set") and policy and not policy.get("effective", {}).get("machineRead")):
        raise BridgeError("policy_denied", "Goal unavailable under the observed policy.", outcome_unknown=False)
    fields = FIELDS[goal].split()
    if goal not in READ and not goal.startswith("task."):
        fields.append("requestId")
    if goal in {"move.arrive", "interact.open", "inventory.deliver", "ae.setup", "ae.craft", "gui.set"} and selected and (selected.get("movement") != "tp" or policy.get("effective", {}).get("canTeleport") is False):
        raise BridgeError("policy_denied", "Arrival requires the selected tp policy.", outcome_unknown=False)
    if goal == "task.insert" and selected.get("readOnly"):
        raise BridgeError("policy_denied", "Read-only policy refuses new steps.", outcome_unknown=False)
    if goal in {"gui.set", "gui.dismiss"}:
        fields.append("windowRef")
    hints_extra = {"partExample": PART_EXAMPLE} if goal in ("ae.craft", "interact.open") else {}
    return {"tool": tool, "op": op, "fields": fields, "example": example(tool, op), **hints_extra, "policyRev": (policy or {}).get("revision"),
            "usage": GOALS[tool.removeprefix("mcb_")][2], **hints(refs)}


def overview(tool, policy, refs):
    from ..catalog.capabilities import limits
    from ..tools import TOOL_BY_NAME
    key = tool.removeprefix("mcb_")
    allowed = []
    for op in GOALS.get(key, ([],))[0]:
        try:
            template(tool, op, policy, refs)
        except BridgeError as e:
            if e.code != "policy_denied":
                raise
        else:
            allowed.append(op)
    routes = [op for op, name in ROUTES.get(key, {}).items() if name is None or
              limits(TOOL_BY_NAME["mcb_" + name], policy) is not None]
    data = {"tool": "mcb_" + key, "ops": allowed + routes, "native": allowed,
            "policyRev": (policy or {}).get("revision"), "unfiltered": policy is None,
            "usage": "Use tool + op for fields. Compatibility operations take args."}
    if allowed:
        data["example"] = example(tool, allowed[0])
    elif key in ("gui", "inventory", "ae", "nei", "state") and routes:
        data["example"] = {"op": routes[0], "args": {}}
    return data


def hints(refs):
    recent = {}
    for ref, (expires, kind, _) in reversed(refs.entries.items()):
        if expires > monotonic():
            recent.setdefault(kind, ref)
    return {"recentRefs": recent} if recent else {}


async def invoke(compact, params, stamp, supplied, refs, full):
    worker = compact.worker
    client = worker.client
    args = dict(supplied)
    name = params["name"]
    goal = name[4:] + "." + args.pop("op")
    control = goal.startswith("task.")
    read = goal in READ or goal in {"task.progress", "task.wait"}
    fields = set(FIELDS[goal].split())
    if not read and not control:
        fields.update(("requestId", "defer"))
    if args.keys() - fields:
        invalid("Use only the flat fields for " + goal)
    if ("requestId" in fields and not args.get("requestId")) or ("taskId" in fields and not args.get("taskId")):
        invalid("Provide the required requestId or taskId.")
    if goal == "nei.recipe" and "name" in args:
        if "item" in args or "meta" in args or not isinstance(args["name"], str) or not args["name"].strip():
            invalid("Use a localized name or an explicit item and meta, never both.")
    if goal == "task.insert":
        step = args.get("next")
        key = step.get("goal") if isinstance(step, dict) else None
        if (not isinstance(key, str) or key not in FIELDS or key in READ or key.startswith(("task.", "gui."))
                or step.keys() - {"goal", *FIELDS[key].split()} or args["taskId"] == args["requestId"]):
            invalid("Insert one flat write goal with a distinct ID. Window-bound goals require a fresh observation.")
    if control and refs:
        invalid("Control uses taskId.")
    delivery = goal == "inventory.deliver"
    allowed_refs = ({"windowRef", "stackRef"} if delivery else {"targetRef"} if "x" in fields
                    else {"windowRef"} if name == "mcb_gui" else set())
    if refs.keys() - allowed_refs:
        invalid("Reference kind does not match this goal.")
    if goal in ("gui.set", "gui.dismiss") and not refs:
        invalid("Read the current windowRef before changing the window.")
    op = "goal.v1.control" if control else "goal.v1.read" if read else "goal.v1.submit" if args.pop("defer", False) else "goal.v1.run"
    credentials = client.configuration.read()
    if not credentials.session_id:
        invalid("Native goals require a session-bound runtime.")
    event = None
    guard = None
    if not control:
        if compact.refs.current and compact.refs.current.session != credentials.session_id:
            compact.invalidate()
            raise BridgeError("SESSION_CHANGED", "Observe the new client session before continuing.", outcome_unknown=False)
        if not compact.refs.current:
            event = compact.observe(stamp, await client.call("bridge.health", {}, expected_credentials=credentials))
        if not compact.refs.current:
            raise BridgeError("stale_reference", "Observe a ready world first.", outcome_unknown=False)
        if delivery:
            fields.add("slot")
        spec = SimpleNamespace(operation=op, goal=goal, schema={"properties": dict.fromkeys(fields | {"screenId", "windowId"})})
        guard = compact.refs.resolve(refs, stamp, spec, args)
        if delivery and refs:
            if "windowId" not in guard or not guard.get("screenId"):
                invalid("A delivery reference must belong to the first open chest.")
            if "item" in guard:
                for key, field in (("item", "registryName"), ("meta", "metadata")):
                    observed = guard["item"][field]
                    if args.get(key, observed) != observed:
                        invalid("The delivery item conflicts with the observed stack.")
                    args[key] = observed
        if not compact.cached:
            raise BridgeError("UNSUPPORTED_OPERATION", "This client does not advertise native goals v1.", outcome_unknown=False)
    envelope = {"goal": goal, "owner": fingerprint(stamp[:3]), "session": credentials.session_id, **args}
    params.update(resolved=True, arguments=args, nativeGoal=goal, nativeRead=read)
    if not read:
        worker.mutation_seen = True
    with timing_scope() as timing, capture_scope(name, args) as captured:
        try:
            with reference_scope(guard):
                data = await client.call(op, envelope, expected_credentials=credentials)
            observed = data.get("result", data)
            if (isinstance(observed, dict) and goal in ("ae.setup", "gui.set", "ae.craft", "gui.dismiss")
                    and type(observed.get("screenOpen")) is bool):
                compact.refs.observe_window(observed.get("screenId") if observed["screenOpen"] else None,
                                            observed.get("windowId"))
                if not observed["screenOpen"]:
                    compact.screen, compact.interface = "none", None
            if isinstance(observed, dict) and "screenKind" in observed:
                compact.screen = observed["screenKind"]
                compact.interface = observed.get("supportedScopes")
            if data.get("code") in ("manual_override", "policy_changed", "policy_denied", "stale_reference"):
                compact.invalidate()
            if data.get("status") in {"failed", "cancelled", "unknown", "partial"}:
                value = {"ok": False, "data": data, "error": {"code": data.get("code", "GOAL_INCOMPLETE"),
                         "message": data.get("message", "Inspect the original task. Never replay an uncertain step."),
                         "outcome_unknown": data.get("outcomeUnknown", True)}}
            else:
                value = {"ok": True, "data": data}
        except BridgeError as exc:
            if exc.code in ("policy_changed", "policy_denied", "manual_override", "stale_reference", "SESSION_CHANGED"):
                compact.invalidate()
            value = {"ok": False, "error": exc.as_dict()}
        if not value["ok"] and (value["error"].get("code") in ("manual_override", "policy_changed")):
            if value["error"]["code"] == "manual_override":
                value["playerHandoff"] = {"stop": True, "sessionId": credentials.session_id}
            else:
                event = {"refreshRequired": True}
        if not value["ok"] and args.get("taskId"):
            value.setdefault("data", {}).setdefault("taskId", args["taskId"])
        if not value["ok"] and args.get("requestId"):
            value.setdefault("data", {}).setdefault("requestId", args["requestId"])
        report = timing.report()
        compact.audit.submit(name, captured, args, value, report, read)
        value = {**value, "mcpTiming": report}
        result = _result(value, error=not value["ok"])
        return present(result, "mcb_goal_" + goal.replace(".", "_"), args, compact.refs, compact.audit,
                       full=full, event=event, unknown=compact.uncertain(value))
