"""Translate a single public goal before the ordinary worker's execution envelope."""
from __future__ import annotations

from mcp import types

from . import goals

from .audit import Audit
from .receipts import present
from .references import References
from .results import _result
from ..backend_transport import fingerprint
from ..bridge import BridgeError, reference_scope
from ..catalog.capabilities import catalog
from ..compact_protocol import REFS, ROUTES, argument_hint, example
from ..guides import layered_help
from ..tools import TOOL_BY_NAME
from ..validation import validate_tool_arguments


def refuse(code, message):
    raise BridgeError(code, message, outcome_unknown=False, original_action_executed=False)


def resolve(name, args):
    if name == "mcb_call" or (name == "mcb_observe" and "tool" in args):
        if "op" in args:
            refuse("INVALID_ARGUMENTS", "Specify a tool or a goal.")
        target = args["tool"]
        payload = dict(args.get("args", {}))
        spec = TOOL_BY_NAME.get(target)
        if not spec or target in ("mcb_help", "mcb_compaction_cursor"):
            refuse("UNKNOWN_TOOL", "Use the current secondary catalog. Management and hooks stay direct.")
        if name == "mcb_observe" and not spec.read_only:
            refuse("READ_ONLY_REQUIRED", "A write cannot use the observation entrypoint.")
    elif name in ("mcb_policy", "mcb_dialogue"):
        target, payload = name, args
    else:
        choices = ROUTES.get(name[4:])
        if not choices:
            refuse("UNKNOWN_TOOL", "Choose a core tool or use mcb_call.")
        op = args.get("op", next(iter(choices)))
        if not choices.get(op):
            refuse("INVALID_ARGUMENTS", "Unknown operation.")
        target = "mcb_" + choices[op]
        payload = dict(args.get("args", {}))
        if target == "mcb_interact":
            payload.setdefault("action", "use")
        if target == "mcb_task_cancel":
            payload.setdefault("action", "cancel")
        if target == "mcb_background":
            if payload.get("enabled") is not None and payload["enabled"] is not False:
                refuse("INVALID_ARGUMENTS", "Release only disables takeover.")
            payload["enabled"] = False
    if target == "mcb_sequence" and "call" in payload:
        refuse("INVALID_ARGUMENTS", "Nested call envelopes are not accepted.")
    return target, payload


class Compact:
    def __init__(self, worker, uncertain):
        self.uncertain = uncertain
        self.worker = worker
        self.audit = Audit(worker.adapter)
        self.refs = References()
        self.policy = None
        self.nei_discovery = None
        self.cached = None
        self.screen = None
        self.interface = None
        self.revision = None

    def invalidate(self):
        self.cached = self.policy = self.screen = self.interface = self.nei_discovery = None
        self.refs.observe(None, {})

    def observe(self, binding, health):
        event = self.policy_event(health.get("operationPolicy"))
        self.refs.observe(binding, health)
        revision = (self.policy or {}).get("revision")
        self.cached = ((tuple(binding), health.get("sessionId"), revision)
                       if health.get("nativeGoalVersion") == 1 and type(revision) is int else None)
        self.nei_discovery = None
        if (self.cached and self.refs.current and health.get("guardedNeiReads") is True
                and (health.get("readiness") or {}).get("localIntegratedServer") is True):
            credentials = self.worker.client.configuration.read()
            if credentials.session_id == self.cached[1]:
                self.nei_discovery = (credentials, health)
        if self.screen != (health.get("readiness") or {}).get("screenKind"):
            self.interface = None
        self.screen = (health.get("readiness") or {}).get("screenKind")
        return event

    def policy_event(self, current):
        if not isinstance(current, dict):
            return None
        previous, self.policy = self.policy, current
        if previous is not None:
            def signature(policy):
                effective = policy.get("effective") or {}
                return (policy.get("revision"), policy.get("selected"), policy.get("available"),
                        *(effective.get(key) for key in ("machineRead", "direct", "supply", "canTeleport", "qa")))
            if signature(current) != signature(previous):
                self.refs.clear("Policy changed. Observe the target or read mcb_gui op=window again.")
                self.cached = self.nei_discovery = None
                return {"previous": previous.get("revision"), "revision": current.get("revision"),
                        "selected": current.get("selected"), "available": current.get("available")}
        return None

    async def invoke(self, params):
        worker, adapter = self.worker, self.worker.adapter
        binding = worker.client.configuration.conversation_binding or {}
        stamp = [binding.get(k) for k in ("conversationId", "bindingId", "generation")]
        if self.revision is None:
            self.revision = fingerprint(worker.contract)
        public = name = params["name"]
        args = dict(params["arguments"])
        full = args.pop("detail", None) == "full"
        full = args.pop("debug", False) or full
        handoff = event = None
        prior_policy = self.policy
        params["resolved"] = False
        try:
            if params["compact"] != [*stamp, self.revision]:
                refuse("BINDING_OR_CATALOG_CHANGED", "Refresh the binding and tool directory.")
            bound = binding.get("instancePath") is not None
            if name == "mcb_help":
                core = args.get("tool", "")
                direct = goals.direct(core, args)
                if "op" in args and not direct:
                    routes = ROUTES.get(args.get("tool", "").removeprefix("mcb_"), {})
                    if not routes.get(args["op"]):
                        refuse("INVALID_ARGUMENTS", "Choose a goal with native arguments.")
                    args["tool"] = "mcb_" + routes[args["op"]]
                if "tool" in args or args.get("topic") == "tools":
                    policy = None
                    if (bound and self.cached and self.cached[0] == tuple(stamp)
                            and self.cached[2] == (self.policy or {}).get("revision")
                            and self.cached[1] == worker.client.configuration.read().session_id):
                        policy = self.policy
                    elif bound:
                        health = await worker.client.invoke("bridge.health", {})
                        event = self.observe(stamp, health)
                        count = (health.get("background") or {}).get("emergencyReleaseCount")
                        if type(count) is int and count > 0 and health.get("sessionId"):
                            handoff = adapter.observe_handoff((health["sessionId"], count))
                        policy = health.get("operationPolicy") or {}
                    if args.get("tool") in TOOL_BY_NAME:
                        name = args["tool"]
                    key = core.removeprefix("mcb_")
                    if "op" not in args and key in ROUTES:
                        data = goals.overview(core, policy, self.refs)
                    elif "op" not in args and key in {"policy", "backend", "connection", "help", "call", "clients", "dialogue", "compaction_cursor"}:
                        choices = {"policy": ["status","set","reload"], "backend": ["status","restart"],
                                   "connection": ["status","bind","unbind"]}
                        data = {"tool": "mcb_" + key, "actions": choices.get(key, []), "example": example(core)}
                    elif direct:
                        data = goals.template(core, args["op"], policy, self.refs)
                        if self.screen:
                            data["screen"] = self.screen
                        if self.interface is not None and core in {"mcb_gui", "mcb_ae"}:
                            data["supportedScopes"] = self.interface
                    else:
                        data = catalog(args, policy, self.revision)
                        if args.get("tool") and data["entries"] and not full:
                            entry = data["entries"][0]
                            if "op" in args and (sample := example(core, args["op"])):
                                data["example"] = sample
                            schema = entry.get("inputSchema", {})
                            data.update(goals.hints(self.refs), screen=self.screen)
                            if core == "mcb_ae" and self.interface is not None:
                                data["supportedScopes"] = self.interface
                            if len(str(schema)) > 2500:
                                props = schema.get("properties", {})
                                required = schema.get("required", [])
                                entry["inputSchema"] = {"type": "object", "required": required,
                                    "properties": {k: {a: v[a] for a in ("type", "const") if a in v}
                                        for k, v in props.items() if k in required or k in ("action", "section", "scope", "screenId")}}
                                entry["fields"] = list(props)[:24]
                                entry["description"] = entry.get("description", "")[:145]
                                data.update(completeSchemas=False, exact="detail=full")
                else:
                    data = layered_help(args)
                response = {"ok": True, "data": data}
                if handoff:
                    response["playerHandoff"] = handoff
                if event:
                    response["policyChange"] = event
                return _result(response).model_dump(mode="json", by_alias=True, exclude_none=True)
            offline = (public in ("mcb_call", "mcb_observe") and args.get("tool") == "mcb_packdata"
                       and isinstance(args.get("args"), dict) and "projectId" in args["args"])
            if not bound and not offline:
                refuse("CLIENT_NOT_BOUND", "Bind this conversation to an explicit client first.")
            if name == "mcb_state" and args.get("op") == "receipt":
                if not args.get("receiptId"):
                    refuse("INVALID_ARGUMENTS", "Provide receiptId.")
                data = self.audit.read(args["receiptId"])
                return _result({"ok": True, "data": data}).model_dump(mode="json", by_alias=True, exclude_none=True)
            refs = {key: args.pop(key) for key in REFS if key in args}
            if public == "mcb_task" and args.get("op") == "release" and not args.get("args") and self.cached:
                args["op"] = "handoff"
            if goals.direct(public, args):
                return await goals.invoke(self, params, stamp, args, refs, full)
            if public[4:] in ROUTES and args.keys() - {"args", "op", "tool"}:
                refuse("INVALID_ARGUMENTS", "Flat fields require a direct goal.")
            name, args = resolve(public, args)
            spec = TOOL_BY_NAME.get(name)
            if not spec:
                refuse("UNKNOWN_TOOL", "The worker does not provide this operation.")
            guard = self.refs.resolve(refs, stamp, spec, args) if refs else None
            if name in ("mcb_task_status", "mcb_task_cancel") and "expectedSessionId" not in args:
                # Status may discover a session, cancellation must identify the observed one.
                if self.refs.current:
                    args["expectedSessionId"] = self.refs.current.session
                elif name == "mcb_task_status":
                    health = await worker.client.invoke("bridge.health", {})
                    event = self.observe(stamp, health)
                    args["expectedSessionId"] = health["sessionId"]
            validate_tool_arguments(name, args)
            # From this point cancellation, replay checks, validation, telemetry and
            # checkpoints all identify the underlying operation, never the alias.
            params.update(name=name, arguments=args, resolved=True)
            discovery = None
            if (self.nei_discovery and self.cached and self.refs.current and spec.read_only
                    and spec.operation in ("nei.view", "nei.inspect", "nei.bookmarks")
                    and self.cached == (tuple(stamp), self.refs.current.session, self.refs.current.policy)
                    and self.nei_discovery[0] == worker.client.configuration.read()):
                guard = guard or self.refs.resolve({}, stamp, spec, args)
                if args.get("screenId"):
                    guard["screenId"] = args["screenId"]
                discovery = self.nei_discovery
            adapter.last_health = None
            adapter.audit = self.audit
            try:
                with reference_scope(guard, discovery):
                    result = types.CallToolResult.model_validate(await worker.dispatch("call_tool", params))
            finally:
                adapter.audit = None
            value = result.structuredContent
            if adapter.last_health:
                event = self.observe(stamp, adapter.last_health) or event
            if discovery and not value.get("ok"):
                self.invalidate()
            if value.get("ok") and isinstance(value.get("data"), dict):
                state = value["data"]
                if "screenKind" in state:
                    self.interface = state.get("supportedScopes")
                    self.screen = state["screenKind"]
            if name == "mcb_policy" and value.get("ok"):
                if adapter.last_health and adapter.last_health.get("operationPolicy"):
                    prior_policy = adapter.last_health["operationPolicy"]
                change = self.policy_event(value["data"])
                event = change or event
                if change:
                    self.cached = None
        except BridgeError as error:
            failure = error.as_dict()
            if error.code in ("INVALID_ARGUMENTS", "invalid_args"):
                failure.update(argument_hint(public, params["arguments"]))
            result = _result({"ok": False, "error": failure}, error=True)
        if handoff:
            result.structuredContent["playerHandoff"] = handoff
        return present(result, name, args, self.refs, self.audit, full=full, event=event,
                       prior_policy=prior_policy, unknown=self.uncertain(result.structuredContent))
