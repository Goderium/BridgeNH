"""Offline folding keeps real variants available to precise lookups, comparison and planning."""
from collections import Counter
from contextlib import closing
import json
from pathlib import Path
import sqlite3

import pytest

from minecraft_codex_bridge import nei_capture, nei_folding as folding, packdata, packdata_updates, project_catalog
from minecraft_codex_bridge.application.receipts import project as compact, size
from minecraft_codex_bridge.bridge import BridgeError
from minecraft_codex_bridge.production_planner import Routes
from minecraft_codex_bridge.validation import validate_tool_arguments
from test_addon_origin import make_addon, publish_addon
from test_project_catalog import publish, sample, save

FIRE = folding.PREFIX + "FireworkRecipeHandler"
MOLD = "gt.recipe.category.tic_part_extruding"
SHAPED = folding.PREFIX + "ShapedRecipeHandler"
FACADE = "appeng.integration.modules.NEIHelpers.NEIFacadeRecipeHandler"


def stack(key, meta=0, n=1):
    return {"id": key, "meta": meta, "n": n}


def recipe(h, source="minecraft:paper", target="minecraft:fireworks", **fields):
    return {"h": h, "in": [stack(source)], "out": [stack(target)], **fields}


def setup(s, rows):
    counts = Counter(r["h"] for r in rows)
    s.info.update(pages=len(counts), recipes=len(rows))
    save(s.src / "meta.json", {"nei": s.info})
    save(s.src / "handlers.json", [{"key": h, "name": h, "recipes": n} for h, n in counts.items()])
    (s.src / "recipes.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


def search(s, **args):
    request = {"projectId": s.key, "action": "search", "kind": "recipe", **args}
    validate_tool_arguments("mcb_packdata", request)
    return project_catalog.lookup(s.conf, request)


def open_recipe(s, entry, **args):
    return search(s, action="get", id=entry["id"], **args)


def test_default_group_real_ids_paging_and_automatic_expansion(sample):
    s = sample
    rows = [recipe(FIRE, ticks=t) for t in range(5)]
    rows.insert(1, recipe("mod:craft", "minecraft:fireworks", "mod:lens"))
    rows.extend([recipe(h, target="mod:lens") for h in folding.DISPLAY])
    setup(s, rows)
    publish(s)
    page = search(s, limit=1)
    group, = page["results"]
    assert group["count"] == 5 and group["family"] == "fireworks" and "id" not in group
    assert search(s, query="FireworkRecipe")["results"] == [group]
    assert search(s, query="NoSuchHandler")["results"] == []
    direct, = search(s, limit=1, offset=page["nextOffset"])["results"]
    assert search(s, resource="mod:lens", metadata=0, direction="output")["results"] == [direct]
    assert len(search(s, resource="mod:lens")["results"]) == len(folding.DISPLAY) + 1
    all_rows = search(s, expand=True)["results"]
    assert [open_recipe(s, r)["record"] for r in all_rows] == rows
    details = search(s, groupId=group["groupId"], limit=2)
    others = search(s, groupId=group["groupId"], offset=details["nextOffset"])
    expected = details["results"] + others["results"]
    assert expected == search(s, resource="minecraft:fireworks", direction="output", metadata=0)["results"]
    assert len(expected) == 5 and others["nextOffset"] is None
    assert search(s, query=expected[-1]["id"])["results"] == [expected[-1]]
    assert search(s, query=expected[-1]["id"][:9])["results"] == [expected[-1]]
    lens = open_recipe(s, direct)
    producer, = lens["upstream"]
    assert producer["formula"] == open_recipe(s, producer)["record"] == rows[0]
    assert producer["id"] == expected[0]["id"]
    card = compact("mcb_packdata", lens, None)
    assert card["upstream"][0]["id"] == producer["id"] and size(card) <= 870
    related = search(s, action="related", resource="minecraft:fireworks", metadata=0, limit=12)
    assert [r["id"] for r in related["links"]["recipe"]["records"]] == [r["id"] for r in all_rows[:6]]
    assert search(s, kind="item")["results"][0]["title"] == "铁板"
    with pytest.raises(BridgeError, match="Unknown group"):
        search(s, groupId="f" * 32)


def test_equivalent_inputs_keep_conditions_and_device_pair_multiplicity(sample):
    s = sample
    ore = recipe("gt.recipe.hammer", "gregtech:gt.blockores", "mod:crushed", ticks=20, eut=4)
    twin = {**ore, "in": [stack("gregtech:gt.blockores", 1000)]}
    furnace = recipe(folding.FURNACES[0])
    blast = {**furnace, "h": folding.FURNACES[1], "other": [stack("minecraft:coal")]}
    rows = [ore, twin, {**ore, "ticks": 21}, {**ore, "out": [{**stack("mod:crushed"), "chance": 100}]},
            {**ore, "fake": True}, {**twin, "fin": [{"f": "water", "n": 50}]}, furnace, furnace, blast]
    setup(s, rows)
    publish(s)
    assert [r.get("count") for r in search(s)["results"]] == [2, None, None, None, None, 2, None]
    assert len(search(s, handler=folding.FURNACES[0])["results"]) == 2
    assert open_recipe(s, search(s, handler=folding.FURNACES[1])["results"][0])["record"] == blast
    assert search(s, query="BlastFurnaceRecipe")["results"] == search(s, handler=folding.FURNACES[1])["results"]
    assert [open_recipe(s, r)["record"] for r in search(s, expand=True)["results"]] == rows


def test_mixed_handlers_protect_regular_crafting_and_industrial_research(sample):
    style = recipe(SHAPED, target="Ztones:tile.test",
                   **{"in": [stack("Ztones:ofanix"), stack("Ztones:tile.test", 1)]})
    rows = [style, recipe(SHAPED, target="Ztones:tile.test"), style,
            recipe("gt.recipe.assemblyline", fake=True), recipe("gt.recipe.scanner", fake=True)]
    setup(sample, rows)
    publish(sample)
    group, *normal = search(sample)["results"]
    assert group["family"] == "block_style" and group["count"] == 2
    assert [open_recipe(sample, x)["record"] for x in normal] == [rows[i] for i in (1, 3, 4)]


def test_addon_evidence_real_trace_and_delta_survive_grouping(sample):
    s = sample
    rows = make_addon(s)
    setup(s, [{**r, "h": MOLD} for r in rows])
    publish_addon(s)
    opts = {"addon": "TST@1.2.3"}
    group, = search(s, **opts)["results"]
    assert group["count"] == len(rows) and "origin" not in group
    exact = search(s, **opts, origin="addon")["results"]
    assert exact and all("id" in r for r in exact)
    assert all("id" in r for r in search(s, **opts, delta="added")["results"])
    assert open_recipe(s, exact[0], **opts)["record"]["recipeOwner"] == rows[1]["recipeOwner"]
    assert len(search(s, **opts, groupId=group["groupId"])["results"]) == len(rows)
    with pytest.raises(BridgeError, match="Unknown group"):
        search(s, groupId=group["groupId"])


def test_compare_update_uses_both_real_bodies_and_invalidates_previous_group(sample):
    s = sample
    rows = [recipe(MOLD, ticks=t) for t in range(4)]
    setup(s, rows)
    dbfile = Path(publish(s)["path"]) / "catalog.sqlite3"
    # Work against a disposable catalog, never edit an immutable project snapshot.
    local = s.instance.parent / "copy.sqlite3"
    local.write_bytes(dbfile.read_bytes())
    group = search(s)["results"][0]
    setup(s, [*reversed(rows)])
    for mode in ("compare", "update"):
        report = packdata_updates.maintain(s.instance, {"nei": s.src}, catalog_path=local, mode=mode)
        assert not report["datasets"]["nei"].get("changes", {}).get("recipe")
    with pytest.raises(BridgeError, match="Unknown group"):
        packdata.query(local, {"action": "search", "kind": "recipe", "groupId": group["groupId"]})
    with closing(sqlite3.connect(local)) as db, db:
        db.execute("UPDATE nei_blocks SET body=x'0000'")
    rid = packdata.query(local, {"action": "search", "kind": "recipe", "expand": True})["results"][0]["id"]
    with pytest.raises(BridgeError, match="Invalid folded recipe"):
        packdata.query(local, {"action": "get", "kind": "recipe", "id": rid})


def test_offline_upgrade_keeps_export_and_previous_immutable(sample, monkeypatch):
    s = sample
    rows = [recipe(FACADE, ticks=i) for i in range(3)]
    setup(s, rows)
    with monkeypatch.context() as patch:
        patch.setattr(folding, "build", lambda *_: {})
        prior = Path(publish(s)["path"])
    digest = nei_capture.digest(prior / "catalog.sqlite3")
    assert len(search(s)["results"]) == 3
    with pytest.raises(BridgeError, match="Rebuild"):
        search(s, groupId="a" * 32)
    change = nei_capture.refold(s.root, "2.9.2")
    assert change["previous"] == prior.name and change["neiFolding"]["members"] == 3
    assert change["snapshotId"] == publish(s)["snapshotId"] != prior.name
    assert nei_capture.refold(s.root, "2.9.2")["alreadyIndexed"]
    assert nei_capture.digest(prior / "catalog.sqlite3") == digest
    assert search(s)["results"][0]["count"] == 3
    assert [open_recipe(s, r)["record"] for r in search(s, expand=True)["results"]] == rows


def test_planner_candidates_use_real_rows_and_recipe_pins(sample):
    s = sample
    rows = [recipe(MOLD, ticks=i, eut=4, recipeOwner={"owners": None}) for i in (1, 2)]
    setup(s, rows)
    path = Path(publish(s)["path"])
    with closing(sqlite3.connect(path / "catalog.sqlite3")) as db:
        routes = Routes(db, {"machines": []}, {"maps": []})
        routes.pools = {MOLD: {"tier": "LV"}}
        candidates = routes.candidates("minecraft:fireworks@0")
        assert [x["ticks"] for x in candidates] == [1, 2]
        assert [x["recipeId"] for x in candidates] == [x["id"] for x in search(s, expand=True)["results"]]
        routes.recipe_cache.clear()
        routes.pins = {"minecraft:fireworks@0": candidates[1]["recipeId"]}
        assert routes.candidates("minecraft:fireworks@0") == candidates[1:]


def test_group_schema_is_recipe_only():
    for extra in ({"expand": True}, {"groupId": "a" * 32}):
        validate_tool_arguments("mcb_packdata", {"action": "search", "kind": "recipe", **extra})
        with pytest.raises(BridgeError):
            validate_tool_arguments("mcb_packdata", {"action": "search", "kind": "item", **extra})


def test_localized_handler_and_compact_paging_do_not_skip_members(sample):
    s = sample
    rows = [recipe(FACADE, ticks=t) for t in range(16)]
    setup(s, rows)
    save(s.src / "handlers.json", [{"key": FACADE, "name": "伪装板", "recipes": len(rows)}])
    path = Path(publish(s)["path"]) / "catalog.sqlite3"
    group, = search(s, query="伪装板")["results"]
    assert group["count"] == len(rows)
    assert search(s, query="facade")["results"] == [group]
    args = {"action": "search", "kind": "recipe", "groupId": group["groupId"], "limit": 12}
    expected = search(s, expand=True, limit=16)["results"]
    offset, actual = 0, []
    while offset is not None:
        page = compact("mcb_packdata", packdata.query(path, {**args, "offset": offset}), None)
        assert page["results"] and size(page) <= 870
        actual.extend(page["results"])
        offset = page["nextOffset"]
    assert expected == actual


def test_upstream_fluid_alternatives_and_bounded_multi_block_reads(sample, monkeypatch):
    monkeypatch.setattr(folding, "BLOCK_SIZE", 100)
    s = sample
    src = [{"h": MOLD, "in": [stack("mod:ore", t)], "fout": [{"f": "melt", "mb": 144}]}
           for t in range(3)]
    use = {"h": "gt.recipe.caster", "fin": [{"f": "alt", "mb": 144, "alternatives": [{"f": "melt", "mb": 144}]}],
           "out": [stack("mod:part")]}
    setup(s, [*src, use])
    path = Path(publish(s)["path"]) / "catalog.sqlite3"
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("SELECT COUNT(*) FROM nei_blocks").fetchone()[0] == 3
    entry, = search(s, resource="mod:part", direction="output")["results"]
    result = open_recipe(s, entry)
    assert result["upstream"][0]["formula"] == src[0]
    producers = search(s, resource="fluid:melt", direction="output")
    assert [open_recipe(s, r)["record"] for r in producers["results"]] == src
    assert search(s, resource="fluid:melt", direction="input")["results"] == [entry]


def test_failed_upgrade_does_not_publish_partial_index(sample, monkeypatch):
    s = sample
    setup(s, [recipe(FIRE), recipe(FIRE, ticks=10)])
    with monkeypatch.context() as patch:
        patch.setattr(folding, "build", lambda *_: {})
        prior = Path(publish(s)["path"])
    monkeypatch.setattr(nei_capture, "digest", lambda _: "0" * 64)
    with pytest.raises(ValueError, match="integrity"):
        nei_capture.refold(s.root, "2.9.2")
    assert search(s)["snapshotId"] == prior.name
    assert list(prior.parent.iterdir()) == [prior]
