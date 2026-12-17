"""Stable MCP names and thin envelopes. Only the child imports business schemas."""
from mcp import types

INSTRUCTIONS = (
    "BridgeNH: start with mcb_connection status; no default client. Bind with this chat's CODEX_THREAD_ID, "
    "current expectedBindingGeneration and fresh requestId. Check mcb_state and mcb_policy. "
    "Use flat goals first. For writes choose a unique requestId; use that ID with task progress after loss. "
    "Prefer mcb_interact(open), inventory(deliver), nei(recipe), ae(setup/craft). "
    "Use mcb_help(tool=...) for ops, tool + op for examples. Request detail=full only for secondary schemas. Pass legacy arguments inside args. "
    "Do not retry uncertain effects. Reconcile existing orders by ID. Respect manual release. "
    "Report required desktop input as a native interface gap."
)
# First operation in each group is the default. Args always undergo the original validator.
ROUTES = {
    "state": {"snapshot": "snapshot", "health": "health", "receipt": None},
    "observe": {"batch": "observe", "block": "world_inspect", "blocks": "world_inspect_many",
                "machine": "machine_inspect", "scan": "world_scan", "wait": "wait_for"},
    "move": {"approach": "approach", "tp": "teleport", "navigate": "navigate", "look": "look", "follow": "follow"},
    "interact": {"use": "interact", "approach": "approach", "entity": "entity_interact",
                 "place": "place_block", "mine": "mine", "eat": "food"},
    "gui": {"inspect": "gui", "widgets": "gui_widgets", "configure": "gui_widget_action",
            "slot": "slot_click", "close": "close_gui", "open": "open_inventory"},
    "inventory": {"inspect": "inventory", "move": "inventory_moves", "chest": "chest_transfer",
                  "transfer": "transfer_whole_stack", "select": "hotbar"},
    "nei": {"inspect": "nei", "open": "nei_open", "navigate": "nei_navigate", "view": "nei_view",
            "bookmarks": "nei_bookmarks", "bookmark": "nei_bookmark_action", "item": "nei_item_action"},
    "ae": {"inspect": "ae", "action": "ae_action", "order": "ae_order", "configure": "ae_configure",
           "install": "ae_install"},
    "task": {"status": "task_status", "cancel": "task_cancel", "sequence": "sequence",
             "chain": "action_chain", "order": "survival_order", "release": "background"},
}
_DESCRIPTIONS = {
    "state": "Player, session, world and input state. Use receipt + receiptId for saved diagnostics, never replay a write.",
    "observe": "Read one target, a batch, or a predicate. tool + args accepts read-only secondary operations.",
    "move": "Use approach for arrival and interaction. TP requires current tp policy and permission.",
    "interact": "Use a target, or approach and open with a native goal. Check the resulting state.",
    "gui": "Read the open window or apply a native control goal. Use configure with set_selected_many for a batch.",
    "inventory": "Read occupied slots or apply inventory moves. Chest count guards the observed source stack.",
    "nei": "Inspect live recipes and manage temporary bookmarks. Remove complete recipe groups after use.",
    "ae": "Inspect ME, configure a host or submit/resume an order with the same requestId.",
    "task": "Inspect or cancel by taskId, coordinate a batch/order, or release control.",
}
EXTRA = {"detail": {"enum": ["compact", "full"]}, "debug": {"type": "boolean"}}
TEXT = {"type": "string", "minLength": 1, "maxLength": 128}
REFS = dict.fromkeys(("targetRef", "windowRef", "stackRef"), TEXT)
MANAGEMENT = {"mcb_clients", "mcb_connection", "mcb_backend"}


# Flat fields belong only to the listed goals. Canonical routes keep the args envelope.
XYZ = dict.fromkeys("xyz", {"type": "integer"})
ID = {"type": "string", "minLength": 1, "maxLength": 96}
OBJ = {"type": "object"}
NUM = {"type": "integer"}
FLAG = {"type": "boolean"}
ITEM = {"item": ID, "meta": NUM}
WRITE = {"requestId": ID, "defer": FLAG}
GOALS = {
    "move": (["arrive"], {**dict.fromkeys("xyz", {"type": "number"}), **WRITE},
             "arrive: x,y,z feet via permitted tp."),
    "interact": (["open"], {**XYZ, "stand": OBJ, "part": OBJ, **WRITE},
                 "open: x,y,z block or targetRef; optional stand={x,y,z} feet, part={side,registryName,metadata} for multiple faces. Arrive, use, return synced slots."),
    "observe": (["at"], XYZ, "at: x,y,z or targetRef for a block."),
    "gui": (["window", "dismiss", "set"], {"settings": OBJ, "priority": NUM, **WRITE},
            "window reads slots; dismiss closes. set: ME settings map and/or priority. set/dismiss require windowRef. After set, use screenOpen and the returned windowRef."),
    "inventory": (["slots", "deliver"], {**ITEM, "sources": {"type": "array"}, "to": OBJ, "take": NUM,
                  "amount": NUM, **WRITE}, "slots reads player. deliver: sources=[{x,y,z}], to={x,y,z}, item=registry ID, meta=0 or first chest stackRef, take total, amount to deposit. Empty cursor."),
    "nei": (["recipe", "remove"], {**ITEM, "name": ID, "machine": ID, "bookmark": FLAG, "groupRef": ID, **WRITE},
            "recipe: name=localized output (exact or substring) OR item=registry ID + meta. Supply requestId. Omit machine for candidates. For a unique exact output use machine=map key or exact name with bookmark=true. remove: groupRef. view: follow nextOffset + contextToken; detail=full for variants."),
    "ae": (["host", "setup", "craft"], {**XYZ, **ITEM, "part": OBJ, "settings": OBJ, "priority": NUM,
             "amount": NUM, **WRITE}, "host/setup: x,y,z, optional part, priority, settings map. craft: terminal x,y,z, item=registry ID, meta, amount. Omit part for one terminal. Multiple faces: part={side,registryName,metadata}. After setup/craft check screenOpen and use the returned windowRef if open."),
    "task": (["progress", "wait", "insert", "stop", "handoff"],
             {"taskId": ID, "revision": NUM, "waitMs": NUM, "next": OBJ, "requestId": ID},
             "progress/wait/stop: taskId. wait: revision, waitMs<=4000. insert: taskId, requestId, next={goal,...flat fields}. handoff releases."),
}


# Small, valid argument shapes shared by the stdio validator and worker guidance.
_POINT = {"x": 1, "y": 64, "z": 2}
PART_EXAMPLE = {"side": 2, "registryName": "appliedenergistics2:item.ItemMultiPart", "metadata": 380}
_EXAMPLES = {
    "move.arrive": _POINT,
    "interact.open": {**_POINT, "stand": {"x": 1.5, "y": 64, "z": 3.5}},
    "observe.at": _POINT, "gui.window": {}, "inventory.slots": {},
    "inventory.deliver": {"sources": [_POINT], "to": {**_POINT, "x": 4}, "item": "minecraft:iron_ingot",
                          "take": 8, "amount": 3},
    "gui.dismiss": {"windowRef": "<windowRef>"},
    "gui.set": {"windowRef": "<windowRef>", "settings": {"BLOCK": "YES"}},
    "ae.host": _POINT, "ae.setup": {**_POINT, "priority": 0},
    "ae.craft": {**_POINT, "item": "minecraft:planks", "amount": 1},
    "nei.recipe": {"name": "Iron Plate"},
    "nei.remove": {"groupRef": "<groupRef>"},
    "task.wait": {"taskId": "<taskId>", "revision": 1, "waitMs": 1000},
    "task.progress": {"taskId": "<taskId>"}, "task.stop": {"taskId": "<taskId>"},
    "task.insert": {"taskId": "<taskId>", "next": {"goal": "move.arrive", **_POINT}},
    "task.handoff": {},
}


def _compat_example(route, payload):
    if route == "nei_bookmarks":
        return {"screenId": "<current-screenId>"}
    if route == "ae_order":
        context = {"expectedSessionId": "<sessionId>", "expectedWorld": "<world>", "dimension": 0}
        if isinstance(payload, dict) and payload.get("action") == "resume":
            return {**context, "action": "resume", "requestId": "<original-id>"}
        return {**context, "action": "start", "requestId": "<fresh-id>",
                "terminal": {**_POINT, "targetIdentity": {"registryName": "<observed-block>"}},
                "item": {"registryName": "minecraft:planks", "metadata": 0}, "amount": 1}


def example(tool, op=None, payload=None):
    key = tool.removeprefix("mcb_")
    goal = key + "." + (op or "")
    if goal in _EXAMPLES:
        data = {"op": op, **_EXAMPLES[goal]}
        if goal in ("move.arrive", "interact.open", "inventory.deliver", "gui.dismiss", "gui.set",
                    "ae.setup", "ae.craft", "nei.recipe", "nei.remove", "task.insert"):
            data["requestId"] = "<fresh-id>"
        return data
    if op in ROUTES.get(key, {}):
        native = _compat_example(ROUTES[key][op], payload)
        return {"op": op, "args": native} if native else None
    if key in GOALS:
        return example(tool, GOALS[key][0][0])
    return {"state": {"op": "snapshot"}, "policy": {"action": "status"},
            "help": {"topic": "tools", "limit": 12}, "call": {"tool": "mcb_inventory", "args": {}},
            "connection": {"action": "status"}, "backend": {"action": "status"}}.get(key)


def argument_hint(tool, args):
    op = args.get("op") if isinstance(args, dict) else None
    envelope = args if isinstance(args, dict) else {}
    native = envelope.get("tool")
    if tool in ("mcb_call", "mcb_observe") and isinstance(native, str) and not op:
        payload = _compat_example(native.removeprefix("mcb_"), envelope.get("args"))
        return {"example": {"tool": native, "args": payload}} if payload and not (
            tool == "mcb_observe" and native != "mcb_nei_bookmarks") else {}
    sample = example(tool, op if isinstance(op, str) else None, envelope.get("args"))
    if not sample:
        return {}
    hint = {"example": sample}
    if isinstance(args, dict) and "part" in args:
        hint["partExample"] = PART_EXAMPLE
    return hint


def definitions(client_schema, connection_schema, restart_schema, hook):
    tools = []

    def add(name, description, props, read=False, required=(), *, detail=True):
        schema = {"type": "object", "properties": {**props, **(EXTRA if detail else {})},
                  "additionalProperties": False}
        if required:
            schema["required"] = list(required)
        tools.append(types.Tool(name="mcb_" + name, description=description, inputSchema=schema,
            annotations=types.ToolAnnotations(readOnlyHint=read, destructiveHint=not read,
                                              idempotentHint=read, openWorldHint=False)))

    add("clients", "List Prism instances without selecting one. For truncated inventories use detail=full.", client_schema["properties"], True)
    connection = {k: {p: v for p, v in value.items() if p != "description"}
                  for k, value in connection_schema["properties"].items()}
    add("connection", "Status or explicit bind/unbind. Bind with prismRoot + instanceName or clientId, "
        "and expectedConversationId, expectedBindingGeneration, requestId.", connection)
    add("policy", "Inspect or explicitly update the current policy. Policy does not grant game permissions.",
        {"action": {"enum": ["status", "set", "reload"]}, "scope": {"enum": ["current", "defaults"]},
         "mode": {"enum": ["survival", "survival_efficient", "creative", "full"]},
         "movement": {"enum": ["path", "tp"]}, "readOnly": {"type": "boolean"},
         "terrainChanges": {"type": "boolean"}, "qa": {"enum": ["auto", "off", "observe", "test", "manage"]}})
    add("help", "Quick start, topic index, or one stable section. topic=tools lists policy-visible operations. "
        "Use tool for available ops, tool + op for arguments. Use tool + detail=full for exact secondary schemas.",
        {"topic": TEXT, "section": TEXT, "tool": TEXT, "op": TEXT, "capability": TEXT, "query": TEXT, "group": TEXT,
         "offset": {"type": "integer", "minimum": 0}, "limit": {"type": "integer", "minimum": 1, "maximum": 25},
         "language": {"enum": ["zh", "en"]}}, True)
    add("backend", "Inspect the worker or explicitly reload with expectedGeneration and requestId.",
        {"action": {"enum": ["status", "restart"]}, **restart_schema["properties"]})
    for name, operations in ROUTES.items():
        fields = {"op": {"enum": list(operations), "default": next(iter(operations))}, "args": {"type": "object"}}
        if name == "state":
            fields["receiptId"] = TEXT
        else:
            fields.update(REFS)
        if name == "observe":
            fields["tool"] = TEXT
        description = _DESCRIPTIONS[name] + " Put native arguments in args."
        if name in GOALS:
            goals, direct, intro = GOALS[name]
            fields["op"]["enum"] += goals
            fields.update(direct)
            description = intro + (" Writes: unique requestId; defer returns taskId." if "defer" in direct else "") + " Other ops use args."
        add(name, description, fields, name in ("observe", "state"))
    add("dialogue", "Control the dialogue relay. Relay text is attributed player input.",
        {"action": {"enum": ["start", "status", "stop", "reply"]}, "replyChannel": TEXT, "replyTo": TEXT,
         "messageId": TEXT, "channel": TEXT, "text": {"type": "string", "maxLength": 4096}}, required=("action",))
    add("call", "Run one secondary tool by its original name and args. Inspect mcb_help(tool=...) first. "
        "Potentially mutating. Prefer mcb_observe for reads. Never replay unknown writes.",
        {"tool": TEXT, "args": {"type": "object"}, **REFS}, required=("tool",))
    tools.append(types.Tool.model_validate(hook))
    return tools
