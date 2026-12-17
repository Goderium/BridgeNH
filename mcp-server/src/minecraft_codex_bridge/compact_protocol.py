"""Stable MCP names and thin envelopes. Only the child imports business schemas."""
from mcp import types

INSTRUCTIONS = (
    "BridgeNH: start with mcb_connection status; no default client. Bind with this chat's CODEX_THREAD_ID, "
    "current expectedBindingGeneration and fresh requestId. Check mcb_state and mcb_policy. "
    "Use mcb_help() for the quick start, topic for sections, topic=tools for available operations, "
    "tool for exact arguments. Pass legacy arguments inside args. Prefer native batch goals. "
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
        "Request tool + op for goal arguments, tool for a canonical schema, or capability for recovery help.",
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
        add(name, _DESCRIPTIONS[name] + " Put native arguments in args.", fields, name in ("observe", "state"))
    add("dialogue", "Control the dialogue relay. Relay text is attributed player input.",
        {"action": {"enum": ["start", "status", "stop", "reply"]}, "replyChannel": TEXT, "replyTo": TEXT,
         "messageId": TEXT, "channel": TEXT, "text": {"type": "string", "maxLength": 4096}}, required=("action",))
    add("call", "Run one secondary tool by its original name and args. Inspect mcb_help(tool=...) first. "
        "Potentially mutating. Prefer mcb_observe for reads. Never replay unknown writes.",
        {"tool": TEXT, "args": {"type": "object"}, **REFS}, required=("tool",))
    tools.append(types.Tool.model_validate(hook))
    return tools
