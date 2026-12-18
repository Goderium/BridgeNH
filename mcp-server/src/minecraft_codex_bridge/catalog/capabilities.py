"""Business discovery by canonical operation, separate from actual game authorization."""
from copy import deepcopy
import json

from .usage import usage_group
from ..bridge import BridgeError

MACHINE = frozenset("machine.inspect machine.capture world.structure world.tiles structure.goal ae.material_source".split())
SUPPLY = frozenset("inventory.copy_block inventory.supply player.replace_owned_block".split())
MUTATE = frozenset(("quest.step survival.storage_open survival.storage_move gui.chest_transfer player.world_mouse "
    "player.mine player.entity_interact player.interact player.place_block structure.survival_build gui.slot_click "
    "gui.transfer_whole_stack gui.virtual_mouse gui.click gui.key gui.widget_action ae.action nei.item_action "
    "nei.bookmark_action survival.food machine.set_working").split()) | SUPPLY
COMPOSITE_WRITES = frozenset("interact_sample inventory_moves ae_install ae_configure ae_order recipe_once blueprint_build qa_test_once".split())
LEVELS = ("survival", "survival_efficient", "creative", "full")


def capability(name):
    return name.removeprefix("mcb_").replace("_", ".")


def limits(spec, policy):
    """Return None when hidden, otherwise only policy-specific schema constraints.

    The Java owner checks live authority, actual actor, QA ownership and each
    nested primitive at dispatch. Unbound discovery is explicitly unfiltered.
    """
    if policy is None:
        return {}
    selected = policy.get("selected") or {}
    effective = policy.get("effective") or {}
    mode = selected.get("mode")
    if mode not in LEVELS or policy.get("available") is False:
        return {} if spec.read_only or spec.name in {"mcb_policy", "mcb_task_cancel", "mcb_background",
            "mcb_mouse", "mcb_action_recovery", "mcb_qa_cancel", "mcb_survival_order"} else None
    rank = LEVELS.index(mode)
    machine = rank >= 1 and effective.get("machineRead", True)
    supply = rank >= 2 and effective.get("supply", True)
    direct = rank == 3 and effective.get("direct", True)
    ro = bool(selected.get("readOnly"))
    op, name = spec.operation, spec.name[4:]
    if op in MACHINE and not machine or op in SUPPLY and not supply or op == "machine.set_working" and not direct:
        return None
    if op == "dev.teleport" and (selected.get("movement") != "tp" or not effective.get("canTeleport", True)):
        return None
    if ro and (op in MUTATE or name in COMPOSITE_WRITES):
        return None
    props = {}
    if op == "nei.export" and ro:
        props["action"] = {"enum": ["status", "cancel"]}
    if op == "nei.item_action" and not supply:
        props["action"] = {"enum": ["search", "ghost_pick", "release"]}
    if name in ("blueprint_build", "recipe_once") and not supply:
        props.update(generateMaterials={"const": False}, actualSurvival={"const": True})
        if name == "blueprint_build":
            props["constructionOrder"] = {"const": "ports_first"}
            props["portGroups"] = {"items": {"properties": {"installPhase": {"const": "before_shell"}}}}
    if op == "server.observe" and not machine:
        props["kind"] = {"enum": ["status", "self"]}
    if op == "recipes.query" and not machine:
        props.update(x=False, machine=False, machinePosition=False, mode={"not": {"const": "backend_match"}})
    if op == "player.input" and ro:
        props["keys"] = {"items": {"not": {"enum": ["use", "attack"]}}}
    if op == "chat.send" and (ro or not direct):
        props["message"] = {"not": {"pattern": r"^\s*/(?![mM][cC][bB](?:\s|$)|[aA][gG][eE][nN][tT](?:\s|$)|[cC][oO][dD][eE][xX][bB][rR][iI][dD][gG][eE](?:\s|$))"}}
    if ro and name == "survival_order":
        props["action"] = {"enum": ["status", "cancel", "reconcile"]}
    if ro and name == "action_chain":
        props["action"] = {"enum": ["status", "cancel"]}
    if ro and name == "approach":
        props.update(openGui=False, interact={"const": False})
    if ro and name == "sequence":
        props["steps"] = {"items": {"properties": {"kind": {"enum": ["read", "wait"]}}}}
        props["cleanup"] = False
    if not machine and "nativeWait" in spec.schema.get("properties", {}):
        props["nativeWait"] = False
    qa = effective.get("qa") or {}
    if not qa.get("observe", selected.get("qa") != "off"):
        if name == "qa_catalog":
            return {"properties": {"section": {"const": "capabilities"}}, "required": ["section"]}
        if name in ("qa_status", "qa_results"):
            return {"required": ["runId"]}
    if name in ("qa_run", "qa_test_once") and (ro or not qa.get("test", rank >= 2)):
        return None
    if name == "qa_command" and (ro or not qa.get("manage", rank == 3)):
        # Keep discovery, owned status, stop and forget reachable after downgrade.
        choices = ["forget"]
        if not ro and qa.get("test", rank >= 2):
            choices.extend(["run", "clear"])
        props["command"] = {"enum": choices}
    constraint = {"properties": props} if props else {}
    if "actualSurvival" in props:
        constraint["required"] = ["actualSurvival"]
    return constraint


def policy_discovery(current, previous=None):
    """Small selection from the same operation filters as the secondary catalog."""
    from ..tools import TOOL_BY_NAME
    hints = {"more": 'mcb_help(topic="tools")'}
    if not current.get("available", True) or (current.get("selected") or {}).get("mode") not in LEVELS:
        return hints
    visible, added, changed = [], [], []
    for key in ("supply_items", "copy_block", "machine_work", "machine_inspect", "place_block",
                "ae_order", "nei_item_action", "teleport", "qa_run", "nei_bookmarks"):
        spec = TOOL_BY_NAME["mcb_" + key]
        rule = limits(spec, current)
        if rule is None:
            continue
        visible.append(spec.name)
        if previous is not None:
            before = limits(spec, previous)
            if before is None:
                added.append(spec.name)
            elif before != rule:
                changed.append(spec.name)
    if added:
        hints["added"] = added
    if changed:
        hints["changed"] = changed
    if not added and not changed:
        hints["visible"] = visible[:5]
    return hints


def require_allowed(spec, args, health):
    """Validate the same parameter limits during the operation's first discovery."""
    import jsonschema
    policy = health.get("operationPolicy") or {}
    restriction = limits(spec, policy)
    if restriction is None or not jsonschema.Draft202012Validator(restriction).is_valid(args):
        raise BridgeError("policy_denied", "Choose an operation permitted by the current policy.",
                          outcome_unknown=False, original_action_executed=False)


def catalog(arguments, policy, revision):
    from ..tools import TOOLS
    from ..guides import capability_section
    query, group = arguments.get("query", "").casefold(), arguments.get("group")
    request = arguments.get("tool")
    entries = []
    for spec in TOOLS:
        if request and request != spec.name or query not in spec.name.casefold():
            continue
        usage = usage_group(spec.name)
        if group and group != usage:
            continue
        constraints = limits(spec, policy)
        if constraints is None:
            if request:
                raise BridgeError("policy_denied", "The current policy excludes this operation.", outcome_unknown=False)
            continue
        row = {"name": spec.name, "capability": capability(spec.name), "group": usage,
               "readOnly": spec.read_only, "section": capability_section(spec.name)}
        if spec.name in ("mcb_help", "mcb_compaction_cursor"):
            row["directOnly"] = True
        if constraints:
            row["limits"] = constraints
        if request:
            schema = deepcopy(spec.schema["else"] if spec.name == "mcb_sequence" and "else" in spec.schema else spec.schema)
            if constraints:
                schema.setdefault("allOf", []).append(constraints)
            row.update(inputSchema=schema, description=spec.description, takeover=spec.takeover,
                       destructive=spec.destructive, operation=spec.operation)
        entries.append(row)
    if request and not entries:
        raise BridgeError("UNKNOWN_TOOL", "Choose a business tool from mcb_help(topic=tools).")
    offset, limit = arguments.get("offset", 0), arguments.get("limit", 12)
    page = entries[offset:offset + limit]
    if not request:
        while len(page) > 1 and len(json.dumps(page, ensure_ascii=False, separators=(",", ":")).encode()) > 3500:
            page.pop()
    more = offset + len(page) < len(entries)
    return {"topic": "tools", "policy": policy.get("selected") if policy else None,
            "policyRev": policy.get("revision") if policy else None, "catalogFingerprint": revision,
            "total": len(entries), "entries": page, "nextOffset": offset + len(page) if more else None,
            "completeSchemas": bool(request), "unfiltered": policy is None}
