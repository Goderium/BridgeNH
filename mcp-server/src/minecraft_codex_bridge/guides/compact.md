# BridgeNH operations

Check `mcb_connection`, list instances with `mcb_clients`, bind explicitly, then read `mcb_state` and `mcb_policy`. After a switch, `discovery` suggests tools. Permissions, game mode and policy apply independently. Observe again after client, world or policy changes.

## Goals and arguments

Use flat fields and a unique `requestId` per write. `mcb_interact({"op":"open","requestId":"open-1","x":8,"y":64,"z":8})` combines arrival, interaction and slot verification. Use `targetRef` for observed blocks and `stand` for explicit feet coordinates.

- With `mcb_inventory` use `deliver` to withdraw `take` across `sources`, deposit `amount` in `to` and retain the rest. Use ordinary single chests and untagged items in an integrated world.
- Use `mcb_ae` with `setup` by coordinates or `mcb_gui` with `set` and `windowRef` to apply `settings` and `priority` and verify after reopening. Use `craft` for orders and pickup. Omit `part` for one terminal. For ambiguous faces select `side`, `registryName` and `metadata` from `observe.at`. Read only `supportedScopes`. After setup or pickup check `screenOpen` and use the new `windowRef` if open.
- Use `mcb_nei` with `recipe` and a localized `name` or an explicit `item` and `meta`. Omit `machine` for handlers. For an exact output and machine, set `bookmark=true`, verify `bookmarksWritten` and keep `groupRef` for `remove`. Select ambiguous matches by registry name and metadata.
- Set `defer=true` for long jobs. On `running`, use `mcb_task` with `wait`, `taskId` and `revision`. Use `insert` to append a step, `stop` to stop further actions and `handoff` to return control. Reconcile submitted orders separately.

Compatibility calls use `op` and `args`. Use `mcb_observe` or `mcb_call` for secondary tools. List operations with `mcb_help(tool="mcb_inventory")`. Request hints with `mcb_help(tool="mcb_inventory",op="deliver")` and retrieve the original receipt with `mcb_state({"op":"receipt","receiptId":"<id>"})`.

## References and recovery

Observe again when references expire. Window slots and player inventory indices are distinct. Use `detail="full"` for the original result. Look up a capability ID for recovery guidance and a receipt ID for retained details. Stop writes after partial completion, unknown effects or manual release. Reconcile orders by their original ID. Reserve the virtual mouse for missing semantic gestures. Report and record any required desktop input immediately.

Refresh the target and `windowRef` after policy or screen changes. After interrupted delivery compare `clientCursor` and `serverCursor` in `observed`. Keep the window open unless both inventories match and both cursors are empty. Never replay clicks.
