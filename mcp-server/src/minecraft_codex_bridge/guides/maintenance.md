# BridgeNH maintenance and tool discovery

## Default catalog and worker reload

`compact` exposes 16 tools and `mcb_compaction_cursor`. Start with `mcb_help()`, request a topic index, then read the relevant `section`. `topic="tools"` consults the current policy when bound and returns an unfiltered directory when unbound. Page with `nextOffset`. Refresh after a policy or catalog change. Use `mcb_observe` for read-only tools and `mcb_call` for other business operations. The frontend supplies binding and catalog guards.

Read the generation with `mcb_backend(action="status",detail="full")`. Reload with `mcb_backend(action="restart",expectedGeneration=...,requestId=...,detail="full")`. Refresh affected schemas and check the actual operation. Secondary changes need no host list refresh. Reconnecting the frontend clears the binding. Reloading the worker expires short references. The direct tool names below apply to `MCB_TOOL_MODE=legacy`. Only the legacy compatibility call needs explicit guard fields.

## What can reload

| Change | Supported path | What remains to verify |
| --- | --- | --- |
| Compatible Python worker logic, tool additions/removals/schemas, packaged guide text/resources | Deploy the reviewed change to the registered runtime, then `mcb_backend(action="restart", ...)` (`legacy`: `mcb_backend_restart`). | Same frontend/binding, new worker, verified handoff, correct catalog/guide and actual relevant calls. |
| Stable MCP frontend/supervisor, initialization instructions, Python interpreter or dependencies | Reconnect the MCP service after the authorized update. Worker reload cannot replace its own frontend. | New frontend starts unbound; explicitly bind this chat again. MCP reconnection and a Codex application restart are different actions. |
| Java mod code or client runtime dependencies | Normally save/exit and restart only the selected authorized Minecraft client. | Observe new session, executing build/capabilities and real readiness; a replaced JAR on disk is insufficient. |
| Unsupported host tool rediscovery or host feature setting | Diagnose host support and configuration separately. | A server notification is not proof that the host exposes the tool. Respect any restriction on required host restarts. |

The frontend snapshots its own registered package directory. Editing another checkout does not update an installed wheel, and worker reload does not switch installations. Check the registration/runtime used by this connection before deployment. Keep source, installed runtime and distribution artifacts distinct; a documentation edit does not silently rebuild or reinstall a release.

Compatible reload preserves the conversation binding, AE order phases and unresolved action records. It makes no game RPC, requires no running Minecraft client and never resumes/replays game actions. A worker swap still requires a complete valid handoff; an active call must finish first. Binding a different client is a separate operation with separate guards.

## Perform and verify a worker hot restart

1. Validate the intended change and finish any active tool call. Read `mcb_backend(action="status", detail="full")` (`legacy`: `mcb_backend_status({})`). Retain `frontendPid`, `workerPid`, `generation`, the bound conversation/client identity and relevant pending-action state.
2. Invoke `mcb_backend(action="restart", expectedGeneration=..., requestId=..., detail="full")` (`legacy`: `mcb_backend_restart`) once with a fresh `requestId` and that current `expectedGeneration`. `timeout_ms` defaults to 30000 and allows 1000..45000. Optional `expectedSourceFingerprint` means the expected **candidate source** fingerprint; do not copy the old worker's fingerprint after changing its source.
3. Check the actual reply: `ok`, `state="running"`, `connectionPreserved=true`, unchanged frontend and binding, a different worker PID and advanced generation. Inspect transferred orders/failed-action counts and `catalogUpdate`. `gameReadiness="not_observed"` is normal: reload did not query the game.
4. For tool additions/removals/schema changes: in default `compact` mode, secondary worker catalog updates need no host tool-list refresh — re-query `mcb_help(topic="tools")` or `mcb_help(tool=..., detail="full")` and verify the actual call. In `legacy` mode, inspect `catalogGenerations` and a later status's `catalogNotification`; successful notification delivery and matching `lastListedGenerations.tools` show protocol progress, not model-visible availability.
5. In `legacy` mode, verify the host's actual native tool list/schema (including removals) and call the changed tool within the authorized scope. For guide-only work, read the changed `mcb_help` topic and its actual content without restarting a game.
6. Record activation, host rediscovery, actual call result and remaining limits separately. Remove any temporary acceptance probe and verify the original runtime/catalog are restored. Never inject a probe as a routine prerequisite for ordinary reloads.

If the restart response is lost or uncertain, inspect status first. Reusing the same request ID with the identical arguments retrieves that recorded restart result; it is not a second restart. A changed argument set with the same ID is refused. After a definite refusal and a corrected cause, a new attempt uses a new ID and fresh generation. This restart-specific result retrieval never authorizes repeating a game action.

## Discover and call current tools

The [capability index](capabilities.md) explains every shipped tool's purpose. The current worker remains the authority for its executable schemas:

```json
{"topic":"tools","query":"bookmark","limit":20}
```

Send that object to `mcb_help`. `query` filters tool names, case-insensitively. To look up a single tool by name, use the following request.

```json
{"topic":"tools","tool":"mcb_nei_bookmark_action"}
```

For `compact` mode (default):

- Page with returned `nextOffset` as `offset` until `nextOffset` is `null`, retaining the same query (`compact` `mcb_help` has no `expectedCatalogFingerprint` parameter; refresh from offset 0 after a policy, binding or catalog change).
- Large single-tool schemas (>2,500 chars, such as `mcb_nei_bookmark_action`) are trimmed by default; pass `detail="full"` (`{"topic":"tools","tool":"mcb_nei_bookmark_action","detail":"full"}`) for the complete uncropped schema. Compact entries do not guarantee full legacy `annotations`.
- Unbound catalog reads stay offline; when bound and the policy cache is cold or invalidated, `mcb_help(topic="tools" | tool=...)` may call `bridge.health` to filter by current policy.
- Secondary worker tools run directly through `mcb_observe` (catalog `readOnly=true`) or `mcb_call` (all other secondary tools — `mcb_knowledge` and `mcb_run_log` always use `mcb_call` even for queries) without manual `callGuards`, and secondary changes need no host tool-list refresh.

Frontend management tools (`mcb_clients`, `mcb_connection`, `mcb_backend`; `legacy`: `mcb_backend_status`, `mcb_backend_restart`, `mcb_clients`, `mcb_connection`) remain direct host tools outside this worker catalog; use their directly advertised schemas. The catalog is not a list of permissions or a guarantee of game support.

For `MCB_TOOL_MODE=legacy` only:

- Legacy catalog queries stay offline without invoking Minecraft, return full `inputSchema` and `annotations` on single-tool lookups, and page with `nextOffset`, `expectedCatalogFingerprint` (from `catalogFingerprint`) until `hasMore=false`; a catalog-change error requires restarting discovery from page 0.
- When a legacy host still exposes old native tool definitions, `mcb_sequence` supports **one guarded compatibility call** to a current public worker tool without claiming native host rediscovery (`compact` rejects nested `call` inside `mcb_sequence`):

1. Query that tool's complete current schema with `mcb_help(topic="tools",tool=...)` and validate the intended arguments.
2. Read `data.invocation.callGuards` from the reply. It is available only for a bound supervised connection. Use this chat's current binding; never invent IDs or substitute another chat's guards.
3. Supply those exact guard fields together with `call:{"tool":<returned tool name>,"args":<validated arguments>}` to `mcb_sequence`. This is a single-call envelope, not a normal `steps` plan. Do not mix the two forms.
4. Read the target's actual result/error and apply its normal acceptance and no-replay rules. Permissions, takeover, time limits, journaling and uncertainty remain in force. Frontend management tools cannot be routed this way; `mcb_sequence` cannot call itself.

The worker catalog fingerprint in `mcb_help` is **not interchangeable** with the supervisor's full contract fingerprint in `mcb_backend_status`. Copy the returned `callGuards` unchanged. After reload or rebinding, refresh them. `TOOL_CATALOG_CHANGED` or `BINDING_GENERATION_CHANGED` refuses before dispatch; an unknown target action outcome still requires reconciliation rather than a new call.

## Reconcile a returned creative placement

`BACKEND_ACTION_REPLAY_REQUIRES_RECONCILIATION` means this worker retains a matching action with unresolved effects. A new game session or worker restart does not clear it. Use `mcb_action_recovery` on the same bound MCP connection:

1. Call `{"action":"list"}` and select the original `actionId` by its tool and arguments. This step is offline. Other chats' records are not imported.
2. Call `action="inspect"` with that `actionId`, the current `expectedSessionId`, original `expectedWorld` and `dimension`. The original `expectedWorld` must match the current exact save folder; a display-name-only match is insufficient. It checks a healthy creative actor in that local world, idle input, empty cursor, complete matching client/server inventory including full NBT, an empty original target and its original adjacent support. It leaves the replay guard active.
3. Review the returned current `sourceItem` and intended new placement. Call `action="reconcile"` with the same guards, returned `evidenceFingerprint` and `acknowledgement="allow_new_placement_after_verified_reset"`. Fresh native reads must match the fingerprint; changed or incomplete evidence leaves protection active.
4. A `reconciled` receipt records permission for a separately requested new placement. Recovery performs no game mutation. Submit the intended placement explicitly through its ordinary tool and verify server effects. A later uncertain placement creates a new unresolved action, even if its arguments and receipt resemble the previous action.

This path supports a returned standalone creative ItemBlock callback with an initially empty target, no predicted source consumption, replacement, attack, air-use fallback or part/jump/exact-attachment semantics. Transport-unknown calls, survival consumption and other action types remain unsupported. The legacy receipt does not preserve the original item NBT: current inventory agreement establishes the current intended item, not historical item conservation or the original action's outcome. `originalOutcomeKnown=false` remains explicit. Reads are non-atomic and reconciliation is repeated observation, not a lock on future game state.

Reconciliation clears only that action's matching replay guard. It does not clear the worker's conservative unclassified-outcome flag, authorize a client switch or resolve other actions. Receipts survive compatible worker handoff; up to 64 records are retained, with reconciled entries eligible for eviction before new unknown actions. Do not edit internal records to recover an action.

## Diagnose the layer that failed

| Observation | Meaning and next step |
| --- | --- |
| `BACKEND_BUSY_NOT_DISPATCHED` | Another worker call is active. Let it complete and inspect status; do not interrupt or replay that call merely to reload. |
| `BACKEND_GENERATION_CHANGED` | The observed worker generation is stale. Read current status and reconcile what already activated before a new attempt. |
| `BACKEND_FRONTEND_RECONNECT_REQUIRED` or initialization/runtime incompatibility | The change crosses the stable boundary. Finish independent validation and use an authorized MCP reconnect; repeating worker reload cannot load a new frontend. |
| Candidate/schema/handoff validation fails | Inspect the precise refusal and actual current worker status. Do not claim activation, discard unresolved state or replay actions; correct the reviewed change first. |
| Restart succeeds but desired code/guide is unchanged | Verify which installed runtime was updated, its source fingerprint and actual loaded catalog/content. Editing a different source directory is not deployment. |
| `catalogUpdate` reports a change, but host tools remain old | Separate notification failure, a host that has not re-listed, and a host/model list that remains stale. Use current-schema discovery/guarded compatibility calls where supported; do not claim native refresh from the server receipt alone. |
| Game is offline after successful reload | This is not a reload failure. Continue offline guide/status work; launch only the explicitly selected client if needed and authorized. |

An existing frontend process may lack the catalog notification implementation. It needs one authorized MCP reconnect to load that frontend capability; worker reload cannot update that frontend implementation. Subsequent compatible worker/catalog changes can then use hot restart.

## Codex host configuration and disabled controls

Check effective configuration origin before concluding that MCB forces itself on. Some Codex desktop versions make **project-origin MCP entries read-only in their settings UI**, disabling both the settings gear and enable switch. User-level configuration and project-level overrides are separate from BridgeNH's per-chat client binding.

Within an authorized configuration repair, preserve the complete registration/options, remove the conflicting project override and update installer `installation.codexConfig` if moving the registration to user config. Back up and compare unrelated settings. Keep each chat explicitly bound; moving a registration does not choose a default Minecraft client or replace a running frontend.

Host support for `mcp_tool_list_changed` is separate from bridge support. Confirm the effective setting and loaded host behavior. A setting change or old host may require a host restart. If the task prohibits that restart, report the boundary and pause only the dependent step.

Do not assume a host Settings **Restart** button reconnects only one MCP server. In the inspected Codex UI it targets the host app-server. Respect other chats and the user's restart constraints; use `mcb_backend(action="restart", ...)` (`legacy`: `mcb_backend_restart`) for the supported single-connection worker operation.

## Client startup and binding

The launcher CLI accepts `--window-mode background|minimized|normal` (default `minimized`, retaining a taskbar button); it cannot be combined with `--status`. The selected client JAR must provide window-controls v2. Verify with `mcb_window` after startup. Prism-owned dialogs may still activate before the game window exists.

New MCP frontends start unbound, and explicit binding authenticates live client health. A stopped client therefore cannot complete its first live bind. Installation profiles and recently used instances remain inventory, not default bindings.

For an authorized first startup, use the installed shared launcher CLI `python -m minecraft_codex_bridge.launcher_cli` with the registered runtime's Python and explicit `--prism`, `--instance` and `--runtime` paths from the selected Prism instance. The source wrapper is `scripts/launch_client.py`. This is the same bounded fixed-instance launcher used by `mcb_launch`; it performs no login automation, OS keyboard/mouse input or world creation. Do not guess paths or select another client.

After one launch dispatch, continue only its read-only `--status --timeout-ms 30000` path if readiness is unresolved. When live health is ready, bind with this chat's actual ID and current binding generation, then observe `mcb_health`. An existing binding survives normal client stop/start and credential rotation; use its `mcb_launch(action="status")` or authorized launch without switching instances. A scheduled load/leave/exit still needs its own completion evidence.

## Keep help current when maintaining tools

For a new or changed tool, update its [capabilities](capabilities.md) row and detailed guide in both editions. Follow the repository's [documentation standards](../../../../docs/DOC_STANDARDS.md) for style, scope, shared rules and examples. Preserve tool-specific prerequisites and verification limits.

Validate the public index against the loaded catalog including frontend tools, local links, UTF-8, redaction, offline guide reads, EN/ZH section parity and the 32 KiB raw and serialized size limit for both Chinese and English guides. Use existing relevant regressions. After an authorized installed guide update, hot-reload this connection and read the actual revised topic. Source editing, runtime deployment, distribution packaging and publication are separate checkpoints; report exactly which ones were completed.

## Server logs and runtime observations

Use `mcb_server_observe(kind="status",expectedSessionId=...)` to obtain the authenticated server connection and advertised read capabilities. For `logs`, `diagnostics` and `mods`, supply the current `expectedSessionId`, `expectedConnectionId` and `dimension`. Both endpoints need compatible BridgeNH versions; the handshake advertises `serverLogsVersion=1`, `serverDiagnosticsVersion=1` and `serverModsVersion=1`. These reads require the enhanced-observation policy and actual server OP level 2. Player permission groups do not grant OP.

| Kind | Arguments and result |
| --- | --- |
| `logs` | `log="latest"` (default) or `"fml-server-latest"`; `level="WARN"` (default), `"ERROR"` or `"ANY"`; optional literal, case-insensitive `query` up to 256 characters; `limit` 1..128, default 128. Reads only the named file under the server process's `logs/` directory. Use `ANY` for unlabelled stack-trace lines. |
| `diagnostics` | Server version/brand, player and mod counts, JVM memory/uptime, existing native tick durations, bounded loaded-world metadata and log-reader queue counts. `estimatedTpsIfSustained` estimates capacity from execution time; it is not measured wall-clock TPS. |
| `mods` | Loaded FML mod IDs, names and versions; `offset` 0..10000 and `limit` 1..64, default 16. Continue with `nextOffset` while `hasMore`; inspect `byteLimited` and per-row `fieldsTruncated`. |

```json
{"kind":"logs","expectedSessionId":"<current-session>","expectedConnectionId":"<current-connection>","dimension":0,"log":"latest","level":"WARN","limit":32}
```

Log reads use one background worker with at most 16 queued jobs. Each read examines at most 64 KiB and returns at most 24,000 bytes of JSON data; lines are limited to 2,048 characters. Sensitive lines are redacted before query matching. File paths are fixed, and redirected paths are refused. Permissions and connection identity are checked again before delivery. Inspect `bytesRead`, `truncated`, `byteLimited`, timestamps and coverage: a missing match does not prove absence, and rotation/concurrent writes can change the file during a read.

An integrated server shares its logs, JVM and loaded mod list with the client; `sharedClientServerLog` and `jvm.sharedWithClient` identify this scope. A dedicated server supplies its own process data through the existing Forge connection. Missing fixed log files return `log_unavailable`. `mcb_logs` continues to read the selected client's logs. Server diagnostics inspect at most 256 world-array entries and return at most 64 rows, without loading chunks or traversing entities. Read `samplingMillis` and `backgroundReadMillis` as individual request measurements. Read on demand; no continuous monitor is installed.
