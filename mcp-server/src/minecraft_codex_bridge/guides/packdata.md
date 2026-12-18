# Execution database

`mcb_packdata` queries a project or the bound Prism instance offline. Windows stores local registrations and instance indexes under `%LOCALAPPDATA%/MinecraftCodexBridge/packdata` by default. Set the same `MCB_PACKDATA_ROOT` for the importer and adapter when overriding it.

## Choose the source

| Task | Source |
| --- | --- |
| Survival materials, recipe discovery, quest definitions and manuals | Read the published catalog. Repeat planning against the recorded revision. For a finite order, supply the observed inventory and machine pools to [the production planner](planner.md). |
| A player's current progress, available items, energy, machine formation or delivery | Read the bound client or authorized server. Check actual consumption and output before advancing the order. |
| A changed recipe, GUI handler, modifier tooltip or discrepancy | Inspect [live NEI](nei.md) on the affected client with its actual scripts, display language and handler. Capture a new version for future offline work. |
| Creative and mod development | Compare exports before and after the change and test the affected behavior in the designated world. Creative supply and test fixtures use their existing explicit policy and actor requirements. |

## Look up records

`status` lists dataset revisions, original file hashes, handler coverage and the last recorded installation checks. Pass the previous `knownUpdateId` to see the five most recent new publications, including changes in other datasets. `hasMore` or an unknown ID directs the caller to the paginated history. `update_status` lists committed runs. `changes` reads their differences by update ID, kind or change, with before/after previews. Use the full JSONL audit for complete changed records. A new baseline identifies available coverage. A handler or optional dataset that stops reporting needs separate verification.

```json
{"action":"search","kind":"quest","query":"Motors","limit":5}
{"action":"related","resource":"gregtech:gt.blockmachines","metadata":201,"limit":3}
{"action":"search","kind":"recipe","handler":"gt.recipe.alloysmelter","resource":"gregtech:gt.metaitem.01","metadata":11300,"direction":"output"}
```

`related` returns exact item links from handlers, recipes, quest tasks and rewards, guide icons and item lists, structure controllers and materials, carving groups, blocks, tooltips and available RecEx records. Follow a handler ID with `search(kind="recipe", handler=...)`. Search text separately for mentions without a structured item identity. Use `get(kind,id,expectedRevision)` for full records. Follow `nextOffset` for long records or result pages. Use the returned dataset revisions as `expectedRevisions` when paging a related kind.

Recipe searches accept registry names, `fluid:<name>` or `ore:<key>`. NEI item input queries include known ore memberships and exported alternatives. Read quantities, probabilities, zero-count catalysts and handler-specific conditions in the original record. RecEx `registry_recipe` preserves the independent exporter’s registry row, source type and machine. Its coverage can differ from NEI.

## Batch recipe previews

Use `action="preview"` with `inputs`, `outputs` or a batch of recipe `ids`. All filters apply together. Each requested item or fluid must occupy a distinct slot. Alternatives in one slot count once. Set `exactInputs=true` to exclude additional ingredients and `circuit` to select a zero-count circuit setting.

```json
{"action":"preview","inputs":["fluid:hydrochloricacid_gt5u","fluid:nitricacid"],"outputs":["fluid:aqua regia"],"exactInputs":true}
{"action":"preview","outputs":["fluid:aqua regia"],"prefer":"small"}
{"action":"preview","outputs":["fluid:aqua regia"],"handler":"gt.recipe.mixer"}
```

Prefer `registryName@metadata` and `fluid:registryKey`. You can also use unique exact item or fluid names in this snapshot, bare fluid keys or an NEI fluid display stack with metadata. Select an exact key for ambiguous names. Check names and fluid numbers again when changing versions. Combine the `previewArgs` from a resource search with the original project and version selectors.

Large machines appear first for chemical reactors, mixers, centrifuges, electrolyzers and dehydrators. Use `prefer="small"` for early-game machines. Both rankings retain other routes. Set `handler` to restrict results to one machine. Only matching exported conditions on counterpart machines share a preview. The `also` field lists the other machine's actual recipe ID. Fluid and cell inputs, amounts, circuit settings, chances, time and power must agree. Set `expand=true` to show separate records.

Input and output slots list resource key, amount, optional display name, chance and the number of consecutive identical chance slots, in that order. Fluid amounts are in mB. Follow `nextOffset` in compact mode or set `detail="full"` on the outer call for batch results. If a preview marks `detailsRequired`, read the recipe by ID for alternatives or additional conditions.

## Recipe groups and dependencies

Browsing groups repetitive entries such as tool parts, facades, decorative variants, tool combinations, recycling and reference pages. Ore processing variants must agree on every condition except the input ore identity. Matching furnace and blast furnace rows pair across devices. Selecting a device lists its own recipes. Items retain separate records.

- Groups expose `groupId`, `family` and member `count`. Search recipes in the same profile with `groupId` to open one group or with `expand=true` to list all matches. Keep the filters and `expectedRevision` when paging. Repeat the search after a group expires.
- Filtering by `resource`, `origin` or `delta`, and looking up `related` records, returns actual IDs. Output searches exclude informational and illustrative fuel outputs. Select their handler to inspect those pages.
- A recipe lookup can show `upstream` examples for up to three direct inputs, including short formulas when space permits. Read longer records by ID. For all routes, search the ingredient registry name and metadata or fluid key with `direction="output"`. Check item tags, chances and machine conditions separately.

```json
{"action":"search","kind":"recipe","groupId":"0123456789abcdef0123456789abcdef","limit":3}
{"action":"search","kind":"recipe","resource":"minecraft:fireworks","metadata":0,"direction":"output"}
```

## Maintain the database

Run the scripts from the source or extracted installer root with the adapter's Python environment. For quest and GuideNH capture use the pinned [Alu exporter](https://github.com/aruru-project/alu_gtnh_aiplayer/blob/2abfae1a423f407f36cd9f73c0ede81a01e9a706/tools/make-packdata.py). To compare or publish existing exports, supply their completed directories. Only the selected datasets are replaced.

```text
python scripts/update_packdata.py fetch --instance "<instance>" --exporter "<checkout>/tools/make-packdata.py" --language zh_CN --out "<workspace>/books" --no-publish
python scripts/update_packdata.py compare --instance "<instance>" --books "<workspace>/books"
python scripts/update_packdata.py update --instance "<instance>" --books "<workspace>/books"
python scripts/update_packdata.py get --instance "<instance>"
python scripts/update_packdata.py check --instance "<instance>" --nei "<export>"
python scripts/update_packdata.py compare --instance "<instance>" --nei "<export>" --audit-jsonl "<workspace>/preview.jsonl"
python scripts/update_packdata.py update --instance "<instance>" --nei "<export>" --audit-jsonl "<workspace>/changes.jsonl"
python scripts/update_packdata.py check-inputs --instance "<instance>" --datasets nei quests guide
```

The last command hashes the selected instance's static inputs on demand. It records additions, removals and changes relative to an export carrying an input manifest. Older exports report unverified inputs. NEI checks cover mod JARs, scripts, selected GT configuration and Prism component metadata. Server-side overrides and dynamic recipe providers require live checks. For example, the AE2 facade handler can return a different number of display recipes across launches with identical recorded inputs. Compare the affected handler and recipe before revising a production plan. Routine catalog queries only read the most recent check.

For the legacy `fetch-nei` path, use a stopped, isolated Windows Prism instance with the target pack, a JDK supporting `javac --release 8` and a production-remapped Alu JAR containing `alu.aiplayer.export.NeiExport`. Build the provider from the version listed in the [upstream export instructions](https://github.com/aruru-project/alu_gtnh_aiplayer/blob/2abfae1a423f407f36cd9f73c0ede81a01e9a706/docs/PACKDATA.md). The script launches that instance, loads a temporary world, captures the registered handlers and archives the world on exit. Use a new output directory for each capture. To review changes before publishing, run:

```text
python scripts/update_packdata.py fetch-nei --instance "<instance>" --provider-jar "<alu-exporter.jar>" --out "<workspace>/nei-new" --no-publish
python scripts/update_packdata.py fetch-tooltips --instance "<instance>" --nei-base "<workspace>/nei-new" --tooltip-item "gregtech:gt.blockmachines@140" --out "<workspace>/nei-sampled" --no-publish
python scripts/update_packdata.py compare --instance "<instance>" --nei "<workspace>/nei-sampled" --audit-jsonl "<workspace>/samples-preview.jsonl"
python scripts/update_packdata.py update --instance "<instance>" --nei "<workspace>/nei-sampled"
```

`fetch-nei` also accepts repeated `--tooltip-item` options in the same launch. `fetch-tooltips` enriches a complete baseline whose instance and installation inputs still match. Select up to 32 registry names with metadata. The default samples normal, Shift and Ctrl views in the client language and reports unavailable views. Other sampled items and modes are retained. Structure, carving and block exports are indexed when supplied. If launch acknowledgement is uncertain, retain the output directory. After the selected process exits, use `finish-nei --instance <instance> --out <output> --no-publish` to verify and finalize a completed run. For an incomplete run, `cleanup-nei` with the same selectors restores that run’s temporary files.

The temporary export world runs while the window is unfocused. The runner may close its initial vanilla pause menu once if the window has stayed in the background. Bringing the window to the foreground leaves any subsequent pause menu under player control. On exit the runner restores the focus setting. After an interruption, `cleanup-nei` restores the backed-up options and window mode once the selected client has stopped.

For an independent [RecEx](https://github.com/GTNewHorizons/RecEx) export, install the adapter's `recex` extra and supply the completed JSON file.

```text
python -m minecraft_codex_bridge.recex_packdata --instance "<instance>" --source "<export>/recipes.json" --mode compare
python -m minecraft_codex_bridge.recex_packdata --instance "<instance>" --source "<export>/recipes.json" --mode update
```

## Project NEI catalog

Keep the database in a project directory outside the game. Run these commands from the source or extracted distribution with the adapter's Python environment. Register the directory once on each machine. Enter a world in the target client and wait for NEI to load before collecting.

```text
python scripts/update_packdata.py project-init --project "<project>"
python scripts/update_packdata.py project-nei --project "<project>" --gtnh 2.9.2 --pack-zip "<official-prism.zip>" --instance "<instance>"
python scripts/update_packdata.py project-get --project "<project>" --gtnh 2.9.2
```

`project-init` returns the local registration ID stored in `database/bridgenh.json`. In compact mode pass this ID to `mcb_call`. Offline project queries work without a game binding. Exact item names appear first. Use registry names and metadata to distinguish identical display names. Use `detail="full"` on the outer call for long recipes and audit records.

```json
{"tool":"mcb_packdata","args":{"projectId":"0123456789abcdef0123456789abcdef","gtnh":"2.9.2","action":"search","kind":"item","query":"铁板","limit":3}}
```

The base profile resides under `database/GTNH/<version>/base`. The same lookup accepts `addon="ID@version"` for an independent profile in `addons/<ID>/<version>`. Omitting the addon selects only the base. Omit `gtnh` when exactly one version matches. Otherwise read `status` to select a version. A missing profile never falls back to another version or the bound instance.

By default `project-nei` publishes a base profile. Supply the original Prism ZIP for the selected version. The importer compares mod and script hashes, permits BridgeNH, the matching IC2 library and omission of CraftPresence, defaultserverlist and darkerer. It records the archive hash, client mod versions, language and static input hashes. Use a clean pack configuration. The comparison cannot certify server overrides or runtime changes.

The command prints an `exportId`. The default background mode spreads work over client ticks. Use `--mode dedicated` for a larger tick budget on a collection client. Keep the world, policy and language unchanged. If the caller stops waiting, query `mcb_nei_export` with `action="status"` and the same ID. Use `cancel` to stop the current job. After completion, add `--export-id <id>` to the original command to import without another scan. A capture started separately has only an import-time input check.

For a selective export use `mcb_nei_export` with `action="start"`, a fresh 32-character lowercase hexadecimal `exportId`, `expectedSessionId` and up to 64 exact `handlers` keys. The client writes to `config/codexbridge/tmp/nei/<exportId>`. Only complete, unfiltered captures can replace a project catalog. Each revision contains the SQLite index, change summary and original NEI records with categorized copies. Queries follow `current.json` after verification.

New captures automatically index groups. For an existing project, run `python scripts/update_packdata.py project-fold --project "<project>" --gtnh 2.9.2` offline. Add `--addon TST@0.8.6` for the addon profile. The first conversion retains the previous snapshot and raw export and switches to the new index. Read `datasets.nei.neiFolding` in the full `status` response for group, member and visible entry counts.

## Single-addon attribution

Use a separate collection client with the base pack, BridgeNH and one additional mod JAR. Before launching, enable `B:NEIRecipeOwner=true` and `B:NEIRecipeOwnerStackTrace=true` in `config/GregTech/Client.cfg` to retain GT registration evidence. The settings affect newly registered recipes and increase memory and export size. A missing trace stays unknown.

```text
python scripts/update_packdata.py project-nei --project "<project>" --instance "<instance>" --pack-zip "<official-prism.zip>" --gtnh 2.9.2 --addon TST@0.8.6 --mode dedicated
```

The addon selector accepts the exact Forge ID or its uppercase initials, followed by the version. The importer checks the single mod entry in `mcmod.info`, the installed JAR and the active mod list. Keep the selected spelling for lookup. A complete addon snapshot includes the pack records visible alongside the addon. One scan suffices. If a compatible base snapshot already exists, the importer also compares it offline. Use `--no-base` to omit comparison.

```json
{"tool":"mcb_packdata","args":{"projectId":"0123456789abcdef0123456789abcdef","gtnh":"2.9.2","addon":"TST@0.8.6","action":"search","kind":"recipe","origin":"addon","limit":3}}
```

Use `origin` and `delta` separately or together when searching items, handlers and recipes. Read `get` for evidence and `status` with full detail for counts and the base revision. The snapshot’s `attribution.jsonl` lists evidence and differences for review, omitting items with only a name change and no addon evidence. Recipe line numbers are one-based.

| Field | Interpretation |
| --- | --- |
| `origin=addon` | Item namespace, handler implementation, or an addon class in the GT registration stack. Classes shared with another installed mod archive are excluded. A stack frame proves participation and may belong to a callback or a copied recipe. |
| `origin=display` | GT or the handler names the addon without a matching registration frame or handler class. |
| `origin=related` | An item, machine, handler or unique name key in the addon language file links to the addon. This alone cannot identify the registering mod. |
| `origin=unknown` | No addon evidence was found. Generic handlers and shared registry IDs often omit the contributor. |
| `delta` | `added` for an unmatched row, `changed` for a changed item or handler with the same ID, `renamed` for an item with only a display name change, `matched` for a base match, `ambiguous` for indistinguishable surplus copies and `unchecked` without comparison. |

Recipe comparison preserves multiplicity and ignores ownership diagnostics, rotating furnace illustrations and display labels on keyed fluids. Fluid amounts and alternatives remain significant. Differences can reflect generated alternatives or display changes. Check the original row and its registration evidence before assigning authorship.
