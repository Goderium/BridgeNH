# BridgeNH operations

Check the conversation with `mcb_connection`. List Prism instances with `mcb_clients`, bind explicitly, then read `mcb_state` and `mcb_policy`. Permissions, actual game mode and policy apply independently. Observe again after changing clients, worlds or policy.

## Goals and arguments

Use flat fields for native goals and a unique `requestId` for every write. For example, `mcb_interact({"op":"open","requestId":"open-1","x":8,"y":64,"z":8})` combines arrival, interaction and slot verification. Substitute an observed `targetRef` for block coordinates. Supply `stand` for explicit feet coordinates.

- With `mcb_inventory` use `deliver` to withdraw `take` across `sources`, deposit `amount` in `to` and retain the rest. Use ordinary single chests and untagged items in an integrated world.
- With `mcb_ae` use `setup` at the host coordinates to apply `settings` and `priority` and verify after reopening. Use `mcb_gui` with `set` and `windowRef` on the open ME host. Use `craft` for terminal orders and pickup. Omit `part` for a single terminal. For ambiguous faces select `side`, `registryName` and `metadata` from `observe.at`. Choose reads from the screen's `supportedScopes`.
- With `mcb_nei` use `recipe` with `item`, `meta` and `machine`. Omit `machine` to list candidates without bookmarking. When `bookmark=true`, retain `groupRef` and use `remove` to clear the temporary recipe group after use.
- Set `defer=true` for long jobs. On `running`, use `mcb_task` with `wait`, `taskId` and `revision`. Use `insert` to append a step, `stop` to stop further actions and `handoff` to return control. Reconcile submitted orders separately.

Compatibility calls use `op` and `args`. Use `mcb_observe` or `mcb_call` for secondary tools. List operations with `mcb_help(tool="mcb_inventory")`. Request hints with `mcb_help(tool="mcb_inventory",op="deliver")` and retrieve the original receipt with `mcb_state({"op":"receipt","receiptId":"<id>"})`.

## References and recovery

Observe again when references expire. Window slots and player inventory indices are distinct. Use `detail="full"` for the original result. Look up a capability ID for recovery guidance and a receipt ID for retained details. Stop writes after partial completion, unknown effects or manual release. Reconcile orders by their original ID. Reserve the virtual mouse for missing semantic gestures. Report and record any required desktop input immediately.

Refresh the target and `windowRef` after policy or screen changes. After interruption check `observed` for the window, cursor and counts on both sides. Dispatched actions can still take effect. Never replay them.
