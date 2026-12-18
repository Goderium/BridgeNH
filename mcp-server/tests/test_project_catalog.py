"""Versioned project snapshots, native capture and offline MCP isolation."""
import json
from pathlib import Path
import shutil
from types import SimpleNamespace
import zipfile

from mcp.shared.memory import create_connected_server_and_client_session
import pytest

from minecraft_codex_bridge import nei_capture as capture, project_catalog as project, packdata
from minecraft_codex_bridge.bridge import BridgeError
from minecraft_codex_bridge.frontend import make_frontend
from test_conversation_binding import conversation, games


def save(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False) + "\n", encoding="utf-8")


@pytest.fixture
def sample(tmp_path, monkeypatch):
    instance = tmp_path / "prism" / "test"
    game = instance / ".minecraft"
    mods = game / "mods"
    mods.mkdir(parents=True)
    (mods / "pack.jar").write_bytes(b"pack")
    with zipfile.ZipFile(mods / "BridgeNH-client.jar", "w") as jar:
        jar.writestr("com/Goderium/BridgeNH/client/packdata/NeiExport.class", b"test")
    archive = tmp_path / "pack.zip"
    with zipfile.ZipFile(archive, "w") as pack:
        for version in ["2.9.2", "2.9.3"]:
            pack.writestr(f"GT New Horizons {version}/.minecraft/mods/pack.jar", b"pack")
            pack.writestr(f"GT New Horizons {version}/.minecraft/mods/CraftPresence-1.jar", b"optional")
    root = tmp_path / "project"
    env = {"MCB_PACKDATA_ROOT": str(tmp_path / "offline")}
    monkeypatch.setenv("MCB_PACKDATA_ROOT", env["MCB_PACKDATA_ROOT"])
    key = project.initialize(root, env)["projectId"]
    src = game / "config/codexbridge/tmp/nei" / ("b" * 32)
    src.mkdir(parents=True)
    (src / "export.ok").write_text(src.name, encoding="utf-8")
    info = {"format": 1, "exporter": "BridgeNH/nei-v1", "partial": False, "selection": [],
            "lang": "zh_CN", "items": 1, "recipes": 1, "pages": 1,
            "mods": {"codexbridge": "0.1", "NotEnoughItems": "1.0", "gregtech": "2.0"}}
    save(src / "meta.json", {"nei": info})
    save(src / "handlers.json", [{"key": "machine", "read": "gregtech", "recipes": 1}])
    save(src / "items.jsonl", {"id": "item:plate", "name": "铁板", "meta": 7})
    save(src / "recipes.jsonl", {"h": "machine", "out": [{"id": "item:plate", "meta": 7}],
                                 "fin": [{"f": "a", "alternatives": [{"f": "b"}]}]})
    return SimpleNamespace(root=root, env=env, key=key, src=src, info=info, mods=mods,
                           instance=instance, archive=archive, conf=SimpleNamespace(environ=env))


def publish(s, version="2.9.2", src=None):
    return capture.refresh(s.root, s.instance, version, s.archive, export_id=(src or s.src).name)


def test_profile_identity_versions_and_immutable_revisions(sample):
    s = sample
    assert project.initialize(s.root, s.env)["projectId"] == s.key
    result = publish(s)
    assert result["proof"]["omittedClientMods"] == ["mods/CraftPresence-1.jar"]
    assert result["proof"]["inputCheck"] == "at_import"
    assert result["categories"] == {"gt-recipe-maps": 1}
    assert publish(s)["alreadyPublished"]
    first = Path(result["path"])
    assert (first / "nei/categories/gt-recipe-maps.jsonl").read_bytes() == (s.src / "recipes.jsonl").read_bytes()
    assert not list(first.glob("catalog.sqlite3-*"))
    args = {"projectId": s.key, "action": "search", "kind": "recipe", "resource": "fluid:b"}
    one = project.lookup(s.conf, args)
    assert one["profile"]["gtnh"] == "2.9.2" and len(one["results"]) == 1
    assert not project.lookup(s.conf, {"projectId": s.key, "addon": "TST@0.8.5", "gtnh": "2.9.2"})["available"]
    assert not project.lookup(s.conf, {"projectId": s.key, "gtnh": "2.9.3"})["available"]
    assert project.profile(s.root, "2.9.3", "TST@0.8.6") != project.profile(s.root, "2.9.3", "TST@0.8.5")
    publish(s, "2.9.3")
    assert project.lookup(s.conf, {"projectId": s.key})["versions"] == ["2.9.2", "2.9.3"]
    with pytest.raises(BridgeError, match="Select gtnh"):
        project.lookup(s.conf, args)
    second = s.src.with_name("c" * 32)
    shutil.copytree(s.src, second)
    (second / "export.ok").write_text(second.name, encoding="utf-8")
    save(second / "items.jsonl", {"id": "item:plate", "name": "新铁板", "meta": 7})
    publish(s, src=second)
    status = project.lookup(s.conf, {"projectId": s.key, "gtnh": "2.9.2", "knownUpdateId": result["updateId"]})
    assert status["lastUpdate"]["changedSinceKnown"] and status["snapshotId"] == second.name
    assert packdata.query(first / "catalog.sqlite3", {"action": "search", "kind": "item"})["results"][0]["title"] == "铁板"
    assert project.lookup(s.conf, {**args, "gtnh": "2.9.3"})["snapshotId"] == s.src.name


@pytest.mark.parametrize("defect", ["partial", "count", "extra", "forged", "changed", "addon", "missing", "handler"])
def test_bad_capture_cannot_replace_current(sample, defect):
    s = sample
    old = publish(s)
    src = s.src.with_name("e" * 32)
    shutil.copytree(s.src, src)
    (src / "export.ok").write_text(src.name, encoding="utf-8")
    if defect == "partial":
        s.info["partial"] = True
    if defect == "count":
        s.info["recipes"] = 3
    if defect == "extra":
        (s.mods / "addon.jar").write_bytes(b"addon")
    if defect == "forged":
        (src / "export.ok").write_text("d" * 32, encoding="utf-8")
    if defect == "changed":
        (s.mods / "pack.jar").write_bytes(b"edited")
    if defect == "addon":
        s.info["mods"]["TwistSpaceTechnology"] = "sample"
    if defect == "missing":
        (src / "items.jsonl").unlink()
    if defect == "handler":
        save(src / "handlers.json", [{"key": "machine", "recipes": 0}])
    save(src / "meta.json", {"nei": s.info})
    with pytest.raises((ValueError, FileNotFoundError)):
        publish(s, src=src)
    assert project.lookup(s.conf, {"projectId": s.key})["snapshotId"] == old["snapshotId"]


def test_registration_and_path_guards(sample):
    s = sample
    for attack in ["..", "TST@..", "x@0/../a", "x@."]:
        with pytest.raises(ValueError):
            project.profile(s.root, "2.9.2", attack)
    with pytest.raises(ValueError):
        project.profile(s.root, "../2.9.2")
    with pytest.raises(BridgeError):
        project.lookup(s.conf, {"projectId": "a" * 32})
    with pytest.raises(BridgeError):
        project.lookup(s.conf, {"gtnh": "2.9.2"})
    with pytest.raises(ValueError):
        project.lookup(s.conf, {"projectId": "../directory"})
    with pytest.raises(ValueError):
        publish(s, "2.9.4")


@pytest.mark.parametrize("mode", ["compact", "legacy"])
async def test_offline_sdk_without_binding(sample, conversation, games, mode):
    s = sample
    publish(s)
    conversation.environment["MCB_TOOL_MODE"] = mode
    args = {"projectId": s.key, "action": "search", "kind": "item", "query": "铁板"}
    async with create_connected_server_and_client_session(make_frontend(conversation), raise_exceptions=True) as sdk:
        async def call(data):
            if mode == "legacy":
                return await sdk.call_tool("mcb_packdata", data)
            return await sdk.call_tool("mcb_call", {"tool": "mcb_packdata", "args": data})
        answer = await call(args)
        assert not answer.isError, answer.structuredContent
        assert answer.structuredContent["data"]["results"][0]["title"] == "铁板"
        assert (await call({})).structuredContent["error"]["code"] == "CLIENT_NOT_BOUND"
        assert not games[0].operations and not games[1].operations


async def test_live_start_once_and_poll_pins_credentials(sample, monkeypatch):
    calls = []
    pin = object()

    class Client:
        configuration = SimpleNamespace(read=lambda: pin)
        async def call(self, op, args, expected_credentials):
            assert expected_credentials is pin
            calls.append(args.get("action", op))
            if op == "bridge.health":
                return {"instancePath": str(sample.instance), "capabilities": ["nei.export"], "neiExportVersion": 1,
                        "sessionId": "fixture", "executingBridge": {"buildFingerprint": "test"}}
            assert op == "nei.export"
            if args["action"] == "start":
                assert args["expectedSessionId"] == "fixture"
            return {"exportId": args["exportId"], "status": "running" if args["action"] == "start" else "completed"}
        async def aclose(self):
            calls.append("close")

    async def instant(_):
        pass

    monkeypatch.setattr(capture, "BridgeClient", lambda _: Client())
    monkeypatch.setattr(capture.asyncio, "sleep", instant)
    assert await capture.acquire(sample.instance, sample.src.name, "dedicated", 60) == "test"
    assert calls == ["bridge.health", "start", "status", "close"]


def test_exact_localized_item_first_and_compact_paging(sample):
    from minecraft_codex_bridge.application.receipts import project as compact
    s = sample
    rows = [{"id": "mod:part", "meta": i, "name": f"铁板组件 {i}"} for i in range(37)]
    rows += [{"id": "mod:plate", "meta": i, "name": "铁板"} for i in (32, 42)]
    s.info["items"] = len(rows)
    save(s.src / "meta.json", {"nei": s.info})
    (s.src / "items.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    publish(s)
    args = {"action": "search", "kind": "item", "query": "铁板", "projectId": s.key, "limit": 32}
    found = []
    while True:
        result = compact("mcb_packdata", project.lookup(s.conf, args), None)
        found.extend(row["id"] for row in result["results"])
        if result["nextOffset"] is None:
            break
        assert result["nextOffset"] == len(found)
        args.update(offset=len(found), expectedRevision=result["revision"])
    assert found[:2] == ["mod:plate@32", "mod:plate@42"]
    assert len(found) == len(set(found)) == len(rows)
