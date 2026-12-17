# BridgeNH operations

Check the conversation with `mcb_connection`. List Prism instances with `mcb_clients`, bind explicitly, then read `mcb_state` and `mcb_policy`. Permissions, actual game mode and policy apply independently. Observe again after changing clients, worlds or policy.

## Goals and arguments

Select a goal with `op` and place native arguments in `args`. Prefer combined arrival and interaction, batch settings, inventory moves and AE orders. Use `mcb_help(tool="mcb_inventory",op="chest")` for goal arguments or `mcb_help(topic="tools",query="chest")` for discovery. Use `mcb_observe` for read-only tools or `mcb_call` for other operations. Never nest call envelopes.

Read a block with `mcb_observe({"op":"block","args":{"x":8,"y":64,"z":8}})`. Use `mcb_gui({})` for window and stack references. Retrieve a saved result with `mcb_state({"op":"receipt","receiptId":"<id>"})`. Use `mcb_backend` for worker status and restart. Pass original guide names as secondary arguments, for example `mcb_observe({"tool":"mcb_window"})`.

## References and recovery

Observe again when references expire. Window slots and player inventory indices are distinct. Use `detail="full"` for the original result. Look up a capability ID for recovery guidance and a receipt ID for retained details. Stop writes after partial completion, unknown effects or manual release. Reconcile orders by their original ID. Reserve the virtual mouse for missing semantic gestures. Report and record any required desktop input immediately.
