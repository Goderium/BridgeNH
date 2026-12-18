"""Recipe preview contracts for machine choice, exact flow and offline attribution."""
import json
from pathlib import Path

import pytest
from mcp.shared.memory import create_connected_server_and_client_session

from minecraft_codex_bridge import nei_capture, nei_preview, packdata, project_catalog
from minecraft_codex_bridge.application.receipts import project as compact, size
from minecraft_codex_bridge.bridge import BridgeError
from minecraft_codex_bridge.frontend import make_frontend
from minecraft_codex_bridge.validation import validate_tool_arguments
from test_addon_origin import make_addon, publish_addon
from test_conversation_binding import conversation, games
from test_packdata_folding import setup, stack
from test_project_catalog import sample, save, publish

SMALL = "gt.recipe.chemicalreactor"
BIG = "gt.recipe.largechemicalreactor"


def route(handler, selector=9, **fields):
    return {"h": handler, "in": [stack("item:plate", 7), stack(nei_preview.CIRCUIT, selector, 0)],
            "fin": [{"f": "acid a", "name": "试剂", "mb": 2000}],
            "fout": [{"f": "product", "name": "产液", "mb": 2000}],
            "out": [stack("mod:slag")], "eut": 30, "ticks": 20, **fields}


def lookup(s, **args):
    request = {"projectId": s.key, "action": "preview", **args}
    validate_tool_arguments("mcb_packdata", request)
    return project_catalog.lookup(s.conf, request)


def matched(s, **args):
    return lookup(s, **{"inputs": ["铁板", "试剂"], **args})["results"]


def test_preferred_machine_never_creates_a_recipe_on_another_machine(sample):
    s = sample
    setup(s, [route(SMALL), route(BIG), route(SMALL, 2), route(BIG, 3)])
    publish(s)
    rows = matched(s)
    assert [(r["handler"], r["circuit"]) for r in rows] == [(BIG, 9), (BIG, 3), (SMALL, 2)]
    assert [x["handler"] for x in rows[0]["also"]] == [SMALL]
    assert all("also" not in x for x in rows[1:])
    early = matched(s, prefer="small")
    assert [x["handler"] for x in early] == [SMALL, SMALL, BIG]
    assert early[0]["id"] == rows[0]["also"][0]["id"]
    assert early[0]["also"][0]["id"] == rows[0]["id"]
    assert matched(s, prefer="small", circuit=3) == [rows[1]]
    assert matched(s, handler=SMALL, circuit=3) == []
    assert [r["circuit"] for r in matched(s, handler=SMALL)] == [9, 2]
    assert len(matched(s, expand=True)) == 4
    assert [r["id"] for r in lookup(s, ids=[early[0]["id"]])["results"]] == [early[0]["id"]]
    for prefer, first in (("large", BIG), ("small", SMALL)):
        found = lookup(s, action="search", kind="recipe", resource="item:plate", metadata=7,
                       direction="input", prefer=prefer)
        assert found["results"][0]["title"] == first and len(found["results"]) == 4
        assert found["previewArgs"]["prefer"] == prefer
        assert lookup(s, **found["previewArgs"])["results"][0]["handler"] == first


@pytest.mark.parametrize("small,big", nei_preview.PAIRS.items())
def test_pairing_is_one_to_one_with_repeated_registration(sample, small, big):
    s = sample
    setup(s, [route(small), route(small), route(big, recipeOwner={"owners": ["mod"]})])
    publish(s)
    pair, extra = matched(s)
    assert pair["handler"] == big and extra["handler"] == small
    assert pair["also"][0]["id"] != extra["id"] and "also" not in extra
    assert lookup(s, action="get", kind="recipe", id=pair["id"])["record"]["recipeOwner"]["owners"] == ["mod"]


@pytest.mark.parametrize("change", [
    {"eut": 32}, {"ticks": 21}, {"special": 2}, {"fake": True}, {"unknown": "constraint"},
    {"in": [stack("item:plate", 7, 2), stack(nei_preview.CIRCUIT, 9, 0)]},
    {"out": [{**stack("mod:slag"), "chance": 0.5}]},
    {"fin": [{"f": "acid a", "name": "试剂", "mb": 1000}]},
    {"fin": [{"f": "acid a", "name": "试剂", "mb": 2000, "alternatives": [{"f": "other"}]}]},
])
def test_differences_do_not_collapse(sample, change):
    setup(sample, [route(SMALL), route(BIG, **change)])
    publish(sample)
    a, b = matched(sample)
    assert "also" not in a and "also" not in b


def test_cell_is_not_interchangeable_and_additional_ingredients_are_optional_filters(sample):
    s = sample
    setup(s, [route(SMALL, fin=[], **{"in": [stack("item:plate", 7), stack("mod:cell")]}), route(BIG),
              route(BIG, **{"in": [*route(BIG)["in"], stack("mod:ore")]})])
    publish(s)
    assert len(matched(s, inputs=["item:plate@7"])) == 3
    assert len(matched(s)) == 2
    strict, = matched(s, exactInputs=True)
    assert strict["inputs"] == [["item:plate@7", 1, "铁板"], ["fluid:acid a", 2000, "试剂"]]
    assert "also" not in strict and strict["circuit"] == 9
    assert matched(s, handler=SMALL) == []
    assert len(matched(s, handler=SMALL, inputs=["mod:cell@0"])) == 1


def test_fluid_keys_display_stacks_and_name_ambiguity(sample):
    s = sample
    setup(s, [route(BIG)])
    s.info["items"] = 2
    save(s.src / "meta.json", {"nei": s.info})
    with (s.src / "items.jsonl").open("a", encoding="utf8") as file:
        file.write(json.dumps({"id": nei_preview.DISPLAY, "meta": 127, "name": "试剂"}) + "\n")
    publish(s)
    choices = ("acid a", "fluid:acid a", "试剂", nei_preview.DISPLAY + "@127")
    for key in choices:
        preview, = matched(s, inputs=[key], outputs=["产液"])
        found = lookup(s, action="search", kind="recipe", resource=key, direction="input")
        assert found["results"][0]["id"] == preview["id"]
        assert found["previewArgs"]["inputs"] == ["fluid:acid a"]
        assert lookup(s, action="related", kind="recipe", resource=key)["resource"] == "fluid:acid a"
    with pytest.raises(BridgeError, match="Conflicting"):
        lookup(s, action="search", kind="recipe", resource="item:plate@7", metadata=1)


def test_ambiguous_names_do_not_choose_between_fluids(sample):
    s = sample
    setup(s, [route(BIG), route(BIG, fin=[{"f": "acid b", "name": "试剂", "mb": 5}])])
    publish(s)
    with pytest.raises(BridgeError, match="fluid:acid a.*fluid:acid b"):
        matched(s)
    assert len(matched(s, inputs=["fluid:acid b"])) == 1


def test_interchangeable_stacks_cannot_satisfy_two_required_slots(sample):
    s = sample
    any_slot = {"any": [["item:plate", 7], ["mod:ore", 1]], "n": 1}
    setup(s, [route(BIG, **{"in": [any_slot]}),
              route(BIG, **{"in": [any_slot, stack("item:plate", 7)]}),
              route(SMALL, fin=[{"f": "acid a", "mb": 2000, "alternatives": [{"f": "acid b"}]}])])
    publish(s)
    hit, = matched(s, inputs=["item:plate@7", "mod:ore@1"])
    assert hit["detailsRequired"]
    assert matched(s, inputs=["fluid:acid a", "fluid:acid b"]) == []
    assert len(matched(s, inputs=["fluid:acid b"])) == 1


def test_page_offsets_preview_chance_slots_and_default_receipts(sample):
    s = sample
    slots = [{**stack("mod:salt"), "chance": 0.1}] * 8 + [{**stack("mod:salt"), "chance": 0.15}]
    setup(s, [route(h, t, out=slots) for h in (BIG, SMALL) for t in range(6)])
    publish(s)
    offset, seen = 0, []
    while offset is not None:
        reply = lookup(s, inputs=["铁板"], offset=offset, limit=4)
        page = compact("mcb_packdata", reply, None)
        assert page["results"] and size(page) <= 870
        for r in page["results"]:
            assert r["also"][0]["handler"] == SMALL
            assert r["outputs"][:2] == [["mod:salt@0", 1, None, 0.1, 8], ["mod:salt@0", 1, None, 0.15]]
            seen.append(r["id"])
        offset = page["nextOffset"]
    assert seen == [x["id"] for x in matched(s)]
    with pytest.raises(BridgeError, match="replaced"):
        matched(s, expectedRevision="0" * 64)


def test_long_labels_in_compact_keep_resources_and_chance_slots():
    card = {"id": "42", "handler": BIG, "also": [{"id": "81", "handler": SMALL}],
            "inputs": [["fluid:acid a", 4000, "试剂" * 120]],
            "outputs": [["mod:part@0", 1, "零件" * 120, 0.1, 8]]}
    answer = compact("mcb_packdata", {"kind": "recipe", "preview": True, "results": [card]}, None)
    row, = answer["results"]
    assert row["inputs"] == [["fluid:acid a", 4000]]
    assert row["outputs"] == [["mod:part@0", 1, None, 0.1, 8]]
    assert row["also"] == card["also"] and card["inputs"][0][2] == "试剂" * 120


def test_addon_pair_must_respect_attribution_on_both_rows(sample):
    s = sample
    entries = make_addon(s)
    setup(s, [route(SMALL), route(BIG, recipeOwner=entries[1]["recipeOwner"])])
    publish_addon(s)
    pair, = matched(s, addon="TST@1.2.3")
    assert pair["origin"] == "addon" and pair["also"][0]["origin"] == "unknown"
    filtered, = matched(s, addon="TST@1.2.3", origin="addon")
    assert "also" not in filtered and filtered["id"] == pair["id"]
    assert lookup(s, outputs=["item:plate@7"])["results"][0]["handler"] == "machine"


def test_upgrade_from_folded_database_does_not_repack_or_change_ids(sample, monkeypatch):
    s = sample
    setup(s, [route(SMALL), route(BIG)])
    with monkeypatch.context() as patch:
        patch.setattr(nei_preview, "build", lambda *_: {})
        prior = Path(publish(s)["path"])
    with pytest.raises(BridgeError, match="project-fold"):
        matched(s)
    before = packdata.query(prior / "catalog.sqlite3", {"action": "search", "kind": "recipe", "expand": True})
    upgrade = nei_capture.refold(s.root, "2.9.2")
    assert upgrade["previous"] == prior.name
    assert nei_capture.refold(s.root, "2.9.2")["alreadyIndexed"]
    assert {r["id"] for r in matched(s, expand=True)} == {r["id"] for r in before["results"]}


@pytest.mark.parametrize("mode", ["compact", "legacy"])
async def test_preview_over_mcp_without_game(sample, conversation, games, mode):
    s = sample
    setup(s, [route(SMALL), route(BIG)])
    publish(s)
    conversation.environment["MCB_TOOL_MODE"] = mode
    args = {"projectId": s.key, "action": "preview", "inputs": ["铁板", "试剂"], "circuit": 9}
    async with create_connected_server_and_client_session(make_frontend(conversation), raise_exceptions=True) as sdk:
        if mode == "legacy":
            answer = await sdk.call_tool("mcb_packdata", args)
        else:
            answer = await sdk.call_tool("mcb_call", {"tool": "mcb_packdata", "args": args})
        assert not answer.isError, answer.structuredContent
        pair, = answer.structuredContent["data"]["results"]
        assert pair["handler"] == BIG and pair["also"][0]["handler"] == SMALL
        assert not games[0].operations and not games[1].operations
