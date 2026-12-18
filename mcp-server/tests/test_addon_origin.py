"""Synthetic Forge addon, isolated project, real SQLite and MCP contracts."""
import json
import zipfile

import pytest
from mcp.shared.memory import create_connected_server_and_client_session

from minecraft_codex_bridge import addon_origin, nei_capture, project_catalog
from minecraft_codex_bridge.bridge import BridgeError
from minecraft_codex_bridge.frontend import make_frontend
from test_conversation_binding import conversation, games
from test_project_catalog import sample, save, publish


def add_jar(path, name="TestSpaceTools", version="1.2.3", classes=("Pool", "Page", "Shared")):
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("mcmod.info", json.dumps({"modList": [{"modid": name, "version": version}]}))
        for classname in classes:
            archive.writestr(f"example/{classname}.class", b"fixture")


def make_addon(s, base=True):
    with zipfile.ZipFile(s.mods / "BridgeNH-client.jar", "a") as jar:
        jar.writestr("example/Shared.class", b"shared")
    # A real pack JAR can include classes which are shaded into the addon.
    with zipfile.ZipFile(s.mods / "pack.jar", "w") as jar:
        jar.writestr("base/Recipe.class", b"fixture")
    with zipfile.ZipFile(s.archive, "w") as pack:
        pack.write(s.mods / "pack.jar", "GT New Horizons 2.9.2/.minecraft/mods/pack.jar")
    if base:
        publish(s)
    add_jar(s.mods / "plugin.jar")
    s.info["mods"]["TestSpaceTools"] = "1.2.3"
    row = json.loads((s.src / "recipes.jsonl").read_bytes())
    trace = "loader//example.Pool.add(:17)"
    owner = {"owners": [{"modId": "unrelated", "name": "Other"}], "registrationTraces": [[trace]]}
    rows = [{**row, "recipeOwner": {"owners": [], "registrationTraces": [["base.Recipe.load(:3)"]]}},
            {**row, "recipeOwner": owner, "ticks": 100, "eut": 1920},
            {**row, "ticks": 20, "recipeOwner": {"owners": [{"modId": "TestSpaceTools"}]}},
            {**row, "ticks": 23, "recipeOwner": {"registrationTraces": [["example.Shared.add(:4)"]]}},
            {**row, "out": [{"id": "TestSpaceTools:plate", "meta": 7}]}]
    s.info.update(recipes=len(rows), pages=2, items=2)
    save(s.src / "meta.json", {"nei": s.info})
    save(s.src / "handlers.json", [{"key": "machine", "read": "gregtech", "recipes": len(rows)},
                                    {"key": "page", "class": "example.Page", "recipes": 0}])
    (s.src / "recipes.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    with (s.src / "items.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps({"id": "TestSpaceTools:plate", "name": "Plate"}) + "\n")
    return rows


def publish_addon(s, **kwargs):
    return nei_capture.refresh(s.root, s.instance, "2.9.2", s.archive, export_id=s.src.name,
                               addon="TST@1.2.3", **kwargs)


def lookup(s, **args):
    return project_catalog.lookup(s.conf, {"projectId": s.key, "addon": "TST@1.2.3", **args})


@pytest.mark.parametrize("base,compare,status", [(True, True, "compared"), (False, True, "missing"), (True, False, "disabled")])
def test_trace_independent_of_display_and_base(sample, base, compare, status):
    s = sample
    rows = make_addon(s, base)
    report = publish_addon(s, compare=compare)["attribution"]
    assert report["comparison"] == status and report["sharedClassesExcluded"] == 1
    assert report["counts"]["recipe"]["traceWithoutMatchingDisplay"] == 1
    assert lookup(s)["attribution"] == report
    review = project_catalog.profile(s.root, "2.9.2", "TST@1.2.3") / "revisions" / s.src.name / "attribution.jsonl"
    refs = [json.loads(line) for line in review.read_text(encoding="utf-8").splitlines()]
    assert len(refs) == report["reviewRows"]
    assert [v["line"] for v in refs if v["kind"] == "recipe" and v["origin"] == "addon"] == [2]
    args = {"action": "search", "kind": "recipe", "handler": "machine"}
    results = lookup(s, **args)["results"]
    assert [r["origin"] for r in results] == ["unknown", "addon", "display", "unknown", "related"]
    assert [r["delta"] for r in results] == (["matched"] + ["added"] * 4 if status == "compared" else ["unchecked"] * 5)
    found = lookup(s, **args, origin="addon", direction="output", resource="item:plate")["results"]
    assert found == [results[1]]
    entry = lookup(s, action="get", kind="recipe", id=found[0]["id"])
    assert entry["record"] == rows[1]
    assert entry["evidence"]["frame"] == "loader//example.Pool.add(:17)"
    assert entry["evidence"]["displayOwners"] == ["unrelated"]
    assert lookup(s, action="search", kind="handler", origin="addon")["results"][0]["id"] == "page"
    assert lookup(s, action="search", kind="item", origin="addon")["results"][0]["id"] == "TestSpaceTools:plate@0"
    if base:
        assert len(project_catalog.lookup(s.conf, {**args, "projectId": s.key})["results"]) == 1
    with pytest.raises(BridgeError):
        project_catalog.lookup(s.conf, {**args, "projectId": s.key, "origin": "addon"})


def test_identical_variant_multiplicity_and_renamed_item(sample):
    s = sample
    rows = make_addon(s)
    rows[1].pop("ticks")
    rows[1].pop("eut")
    (s.src / "recipes.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    items = s.src / "items.jsonl"
    items.write_text(items.read_text(encoding="utf-8").replace("铁板", "更名"), encoding="utf-8")
    report = publish_addon(s)["attribution"]
    assert report["counts"]["recipe"]["extraOccurrences"] == 4
    assert len(lookup(s, action="search", kind="recipe", delta="ambiguous")["results"]) == 2
    assert lookup(s, action="search", kind="item", delta="renamed")["results"][0]["title"] == "更名"


@pytest.mark.parametrize("defect", ["missing_mod", "wrong_version", "different_jar", "extra", "changed_script", "base_only"])
def test_wrong_profiles_never_published(sample, defect):
    s = sample
    make_addon(s, False)
    if defect == "missing_mod":
        s.info["mods"].pop("TestSpaceTools")
    if defect == "wrong_version":
        s.info["mods"]["TestSpaceTools"] = "2.0"
    if defect == "different_jar":
        add_jar(s.mods / "plugin.jar", name="Unrelated")
    if defect == "extra":
        add_jar(s.mods / "second.jar", name="Other")
    if defect == "changed_script":
        (s.mods.parent / "scripts").mkdir()
        (s.mods.parent / "scripts/extra.zs").write_text("recipe", encoding="utf-8")
    if defect == "base_only":
        (s.mods / "plugin.jar").unlink()
    save(s.src / "meta.json", {"nei": s.info})
    with pytest.raises(ValueError):
        publish_addon(s)
    assert not lookup(s)["available"]


def test_frame_match_requires_full_binary_class():
    keys = {"example.Pool"}
    assert addon_origin._callsite([["example.PoolHelper.add()"]], keys) is None
    assert addon_origin._callsite([["another.example.Pool.add()"]], keys) is None
    assert addon_origin._callsite([[], ["example.Pool.load(:5)"]], keys)["traceIndex"] == 1


async def test_sdk_filters_and_reports_evidence_without_binding(sample, conversation, games):
    s = sample
    rows = make_addon(s)
    rows[1]["recipeOwner"]["registrationTraces"][0].extend(["other.Mod.add(:21)"] * 360)
    (s.src / "recipes.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    publish_addon(s)
    conversation.environment.pop("MCB_TOOL_MODE", None)
    selector = {"projectId": s.key, "gtnh": "2.9.2", "addon": "TST@1.2.3"}
    async with create_connected_server_and_client_session(make_frontend(conversation), raise_exceptions=True) as sdk:
        async def call(**query):
            response = await sdk.call_tool("mcb_call", {"tool": "mcb_packdata", "args": {**selector, **query}})
            assert not response.isError, response.structuredContent
            return response.structuredContent["data"]
        result = await call(action="search", kind="recipe", origin="addon", delta="added")
        assert len(result["results"]) == 1
        details = await call(action="get", kind="recipe", id=result["results"][0]["id"])
        assert details["origin"] == "addon" and details["evidence"]["basis"] == "registration_trace"
        assert details["formula"]["eut"] == 1920 and "recipeOwner" not in details["formula"]
        assert not games[0].operations and not games[1].operations


@pytest.mark.parametrize("always_block", [True, False])
def test_windows_publish_lock_only_retries_file_rename(sample, monkeypatch, always_block):
    from pathlib import Path
    import shutil
    s = sample
    old = publish(s)
    src = s.src.with_name("3" * 32)
    shutil.copytree(s.src, src)
    (src / "export.ok").write_text(src.name, encoding="utf-8")
    calls = []
    original = Path.rename

    def rename(self, target):
        if self.name == "revision":
            calls.append(target)
            if len(calls) == 1 or always_block:
                error = PermissionError("fixture")
                error.winerror = 5
                raise error
        return original(self, target)

    monkeypatch.setattr(Path, "rename", rename)
    if always_block:
        with pytest.raises(PermissionError):
            publish(s, src=src)
        assert len(calls) == 5
        assert project_catalog.lookup(s.conf, {"projectId": s.key})["snapshotId"] == old["snapshotId"]
    else:
        assert publish(s, src=src)["snapshotId"] == src.name
        assert len(calls) == 2


def test_shared_handler_and_translated_names_are_only_hints(tmp_path):
    jar = tmp_path / "sample.jar"
    with zipfile.ZipFile(jar, "w") as archive:
        archive.writestr("assets/sample/lang/zh_CN.lang",
                         "machine.1.name=§d虹炉\nmachine.2.name=炉\nother.name=炉\ntooltip=额外说明")
        archive.writestr("assets/sample/lang/en_US.lang", "machine.1.name=Furnace")
    labels = addon_origin.localized_names(jar, "zh_CN")
    assert labels == {"虹炉": "machine.1.name"}
    page = {"key": "shared", "class": "external.Page", "mod": "Sample Addon",
            "machines": [{"id": "gt:machine", "meta": 3}]}
    hints = addon_origin.handler_hints([page], set(), {"modId": "SampleAddon", "name": "Sample Addon"})

    def check(kind, row):
        return addon_origin.classify(kind, row, "SampleAddon", set(), hints, labels)

    assert check("handler", page)[0] == "display"
    assert check("recipe", {"h": "shared"})[0] == "related"
    assert check("item", {"id": "gt:machine", "meta": 3})[1]["basis"] == "handler_machine"
    assert check("item", {"id": "gt:machine", "meta": 4, "name": "炉"})[0] == "unknown"
    assert check("item", {"id": "gt:machine", "name": "虹炉"}) == (
        "related", {"basis": "localized_name", "key": "machine.1.name"})
    assert check("item", {"id": "SampleAddon:furnace", "name": "虹炉"})[0] == "addon"


def test_keyed_fluids_ignore_translations_but_keep_alternatives_and_quantities():
    def signature(key="molten.a", name="熔融甲", amount=144, alt="molten.b", label="乙", item_name="蜂种"):
        row = {"h": "machine", "fin": [{"f": key, "name": name, "mb": amount,
                                        "alternatives": [{"f": alt, "name": label, "mb": 72}]}],
               "out": [{"id": "other:bee", "name": item_name}]}
        return addon_origin._signature("recipe", row, set())
    assert signature() == signature(name="Molten A", label="B")
    assert signature() != signature(amount=72)
    assert signature() != signature(key="molten.c")
    assert signature() != signature(alt="molten.a")
    assert signature() != signature(item_name="不同蜂种")
