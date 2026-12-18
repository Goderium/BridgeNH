"""Group public tools by intended use, independently of runtime permissions."""

from types import MappingProxyType


_GROUPS = {
    "survival": frozenset({"mcb_food", "mcb_survival_order", "mcb_survival_build"}),
    "shared_efficient": frozenset({
        "mcb_observe", "mcb_sequence", "mcb_action_chain", "mcb_wait_for", "mcb_approach", "mcb_navigate",
        "mcb_plan_visits", "mcb_chest_transfer", "mcb_transfer_whole_stack", "mcb_inventory_moves",
        "mcb_ae_configure", "mcb_ae_install", "mcb_ae_order", "mcb_ae_material_source", "mcb_recipe_once",
        "mcb_world_inspect_many", "mcb_world_tiles", "mcb_world_structure", "mcb_machine_inspect", "mcb_machine_watch",
        "mcb_blueprint_build", "mcb_placement_preflight", "mcb_plan_production", "mcb_recipe_query", "mcb_packdata", "mcb_nei_export",
    }),
    "creative": frozenset({"mcb_supply_items", "mcb_copy_block"}),
    "debug": frozenset({"mcb_machine_work", "mcb_teleport", "mcb_flight_check", "mcb_machine_capture",
                        "mcb_operation_check", "mcb_action_recovery"}),
}
_USAGE = MappingProxyType({tool: group for group, names in _GROUPS.items() for tool in names})


def usage_group(tool: str) -> str:
    if tool.startswith("mcb_qa_"):
        return "debug"
    return _USAGE.get(tool, "shared")
