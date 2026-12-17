"""Compact MCP protocol tests. Game responses are local fixtures only."""
import json
from pathlib import Path
import re
from threading import Event

import httpx
import jsonschema
import pytest
from mcp.shared.memory import create_connected_server_and_client_session

from minecraft_codex_bridge.application.audit import Audit
from minecraft_codex_bridge.application.references import References
from minecraft_codex_bridge.application.receipts import size
from minecraft_codex_bridge.backend_transport import fingerprint
from minecraft_codex_bridge.backend_worker import Worker
from minecraft_codex_bridge.bridge import BridgeClient, BridgeError, Configuration
from minecraft_codex_bridge.catalog.capabilities import capability, limits, MACHINE, MUTATE, SUPPLY
from minecraft_codex_bridge.compact_protocol import ROUTES
from minecraft_codex_bridge.connection_binding import binding_environment, initial_binding, client_id
from minecraft_codex_bridge.frontend import make_frontend
from minecraft_codex_bridge.guides import GUIDE_FILES, layered_help
from minecraft_codex_bridge.tools import TOOL_BY_NAME
from test_conversation_binding import conversation, games, bind_args


def policy(mode="survival_efficient", read_only=False, rev=1):
    return {"selected": {"mode": mode, "movement": "tp", "readOnly": read_only}, "revision": rev}


def health():
    return {"protocolVersion": 1, "referenceEpoch": 4, "sessionId": "session", "profile": "developer",
            "background": {"emergencyReleaseCount": 0}, "operationPolicy": policy(),
            "readiness": {"world": {"dimension": 0}, "localIntegratedServer": True},
            "lifecycleTarget": {"expectedWorld": "fixture"},
            "capabilities": ["bridge.health", "client.snapshot", "gui.inspect", "world.inspect", "inventory.inspect"]}


def test_operation_policy_alignment():
    root = Path(__file__).resolve().parents[2]
    source = (root / "src/main/java/com/Goderium/BridgeNH/config/OperationPolicyRules.java").read_text(encoding="utf8")
    groups = {name: set(words.split()) for name, words in re.findall(r'(\w+) = set\("([^"]+)"\)', source)}
    assert groups["MACHINE"] == MACHINE
    assert groups["CREATIVE_MUTATION"] | {"inventory.supply"} == SUPPLY
    assert groups["MUTATE"] | SUPPLY | {"survival.food", "machine.set_working"} == MUTATE
    for ops in ROUTES.values():
        for name in ops.values():
            assert name is None or "mcb_" + name in TOOL_BY_NAME
    assert len({capability(n) for n in TOOL_BY_NAME}) == len(TOOL_BY_NAME)


@pytest.mark.parametrize("mode", ["survival", "survival_efficient", "creative", "full"])
@pytest.mark.parametrize("ro", [True, False])
def test_policy_matrix(mode, ro):
    p = policy(mode, ro)
    get = lambda name: limits(TOOL_BY_NAME["mcb_" + name], p)
    assert (get("supply_items") is not None) == (not ro and mode in ("creative", "full"))
    assert (get("machine_work") is not None) == (not ro and mode == "full")
    assert (get("machine_capture") is not None) == (mode != "survival")
    assert all(get(name) is not None for name in ("task_cancel", "task_status", "background", "hotbar",
                                                  "close_gui", "qa_cancel", "nei_open", "teleport"))
    assert (get("nei_item_action") is None) == ro
    assert (get("blueprint_build") is None) == ro
    if not ro:
        can_supply = mode in ("creative", "full")
        allowed = jsonschema.Draft202012Validator(get("nei_item_action"))
        assert allowed.is_valid({"action": "search"})
        assert allowed.is_valid({"action": "take"}) == can_supply
        allowed = jsonschema.Draft202012Validator(get("blueprint_build"))
        assert allowed.is_valid({"actualSurvival": True, "generateMaterials": False})
        assert allowed.is_valid({"generateMaterials": True}) == can_supply
    assert jsonschema.Draft202012Validator(get("input")).is_valid({"keys": ["attack"]}) != ro
    assert jsonschema.Draft202012Validator(get("input")).is_valid({"keys": ["sneak"]})
    p["selected"]["movement"] = "path"
    assert get("teleport") is None


def test_all_guide_pages_and_capability_anchors():
    for lang in ("zh", "en"):
        assert size({"ok": True, "data": layered_help({"language": lang})}) <= 3072
        for topic in [*GUIDE_FILES, "compact"]:
            pages, offset = [], 0
            while offset is not None:
                result = layered_help(dict(topic=topic, language=lang, offset=offset))
                assert size({"ok": True, "data": result}) <= 4096
                for entry in result["entries"]:
                    page = layered_help(dict(topic=topic, language=lang, section=entry["section"]))
                    assert size({"ok": True, "data": page}) <= 6144
                    pages.append(page["markdown"])
                offset = result["nextOffset"]
            path = Path(__file__).resolve().parents[1] / "src/minecraft_codex_bridge/guides"
            assert "".join(pages) == (path / (topic + ("_zh" if lang == "zh" else "") + ".md")).read_text(encoding="utf-8-sig")
        for name in TOOL_BY_NAME:
            section = layered_help({"capability": capability(name), "language": lang})
            assert section["tool"] == name and name in section["markdown"]
            assert size(section) < 6144
    with pytest.raises(BridgeError):
        layered_help({"topic": "../../outside"})


async def test_real_compact_sdk_binding_schema_and_legacy_parity(conversation, games):
    game = games[0]
    conversation.environment.pop("MCB_TOOL_MODE", None)
    async with create_connected_server_and_client_session(make_frontend(conversation), raise_exceptions=True) as sdk:
        before = await sdk.list_tools()
        assert len(before.tools) == 17
        assert len(before.model_dump_json(exclude_none=True).encode()) <= 20480
        for tool in before.tools:
            assert len(tool.model_dump_json(exclude_none=True).encode()) <= 1536
            assert "oneOf" not in tool.inputSchema
        assert "mcb_compaction_cursor" in {t.name for t in before.tools}
        for args in ({}, {"topic": "nei"}, {"topic": "tools"}, {"tool": "mcb_sequence"}):
            answer = await sdk.call_tool("mcb_help", args)
            assert not answer.isError, answer
        assert not game.operations
        assert (await sdk.call_tool("mcb_state", {})).structuredContent["error"]["code"] == "CLIENT_NOT_BOUND"
        assert not (await sdk.call_tool("mcb_connection", bind_args(conversation, game))).isError
        assert before.tools == (await sdk.list_tools()).tools
        for name in ("mcb_observe", "mcb_call"):
            result = await sdk.call_tool(name, {"tool": "mcb_window"})
            assert result.structuredContent["data"]["instancePath"] == str(game.path)
            assert "mcpTiming" not in result.structuredContent
        full = await sdk.call_tool("mcb_call", {"tool": "mcb_window", "detail": "full"})
        assert "mcpTiming" in full.structuredContent
        for name, args in (("mcb_observe", {"tool": "mcb_interact"}), ("mcb_call", {"tool": "mcb_call"}),
                           ("mcb_call", {"tool": "mcb_sequence", "args": {"call": {}}})):
            assert (await sdk.call_tool(name, args)).isError
        assert "player.interact" not in game.operations
        assert (await sdk.call_tool("mcb_window", {})).isError
        status = (await sdk.call_tool("mcb_backend", {})).structuredContent["data"]
        fixture = conversation.root / "catalog/native.py"
        fixture.write_bytes(fixture.read_bytes() + b'\nfrom dataclasses import replace as _fixture_replace\n'
                            b'NATIVE_TOOLS.append(_fixture_replace(T_MCB_WINDOW, name="mcb_fixture_window"))\n')
        restart = await sdk.call_tool("mcb_backend", {"action": "restart", "requestId": "fixture-reload",
                                                      "expectedGeneration": status["generation"]})
        assert not restart.isError, restart
        schema = await sdk.call_tool("mcb_help", {"tool": "mcb_fixture_window"})
        assert schema.structuredContent["data"]["entries"][0]["readOnly"]
        assert not (await sdk.call_tool("mcb_observe", {"tool": "mcb_fixture_window"})).isError
        state = (await sdk.call_tool("mcb_backend", {})).structuredContent["data"]
        assert state["catalogNotification"]["notificationsSent"] == 0
        assert before.tools == (await sdk.list_tools()).tools
        assert not (await sdk.call_tool("mcb_call", {"tool": "mcb_window"})).isError
    async with create_connected_server_and_client_session(make_frontend(conversation, mode="legacy")) as sdk:
        assert len((await sdk.list_tools()).tools) == len(TOOL_BY_NAME) + 4 + 1  # injected fixture
        old = await sdk.call_tool("mcb_window", {})
        assert old.structuredContent["data"] == full.structuredContent["data"]


@pytest.fixture
async def compact_worker(tmp_path):
    bind = initial_binding({"CODEX_THREAD_ID": "fixture"})
    bind.update(bindingId="binding", generation=2, clientId=client_id(tmp_path), instancePath=str(tmp_path))
    env = binding_environment({"CODEX_THREAD_ID": "fixture", "MCB_KNOWLEDGE_MODE": "off",
                               "MCB_KNOWLEDGE_PATH": str(tmp_path/"knowledge.db")}, bind)
    runtime = tmp_path / ".minecraft/config/codexbridge/runtime.json"
    runtime.parent.mkdir(parents=True)
    runtime.write_text(json.dumps(dict(protocolVersion=1, baseUrl="http://127.0.0.1:25671", token="fixture-private",
                                       instancePath=str(tmp_path), sessionId="session")), encoding="utf8")
    h = {**health(), "instancePath": str(tmp_path)}
    item = dict(registryName="minecraft:iron_ingot", metadata=0, count=64, hasTag=False)
    replies = {"bridge.health": h, "client.snapshot": {"worldLoaded": True, "sessionId": "session", "player": {"x": 9}},
               "world.inspect": dict(x=1, y=2, z=3, dimension=0, registryName="minecraft:chest", metadata=2),
               "gui.inspect": {"windowId": 4, "screenId": "win", "screenOpen": True,
                               "slots": [{"slot": 0, "item": item}], "coverage": {"fixture": "x" * 60000}},
               "inventory.inspect": {"slots": [{"index": 0, "item": item}]}}
    requests = []

    def respond(request):
        body = json.loads(request.content)
        requests.append(body)
        guard = body.get("referenceGuard")
        if guard and (guard["epoch"] != h["referenceEpoch"] or guard["policyRev"] != h["operationPolicy"]["revision"]):
            return httpx.Response(200, json={"requestId": body["requestId"], "ok": False,
                                 "error": {"code": "stale_reference", "message": "changed"}})
        return httpx.Response(200, json={"requestId": body["requestId"], "ok": True, "data": replies[body["operation"]]})

    worker = Worker(BridgeClient(Configuration(env), transport=httpx.MockTransport(respond)))
    worker.active = True
    worker.ready()
    stamp = ["fixture", "binding", 2, fingerprint(worker.contract)]

    async def call(name, **args):
        params = {"name": "mcb_" + name, "arguments": args, "compact": list(stamp)}
        out = await worker.dispatch("call_tool", params)
        assert json.loads(out["content"][0]["text"]) == out["structuredContent"]
        return out["structuredContent"]

    try:
        yield worker, call, stamp, requests, replies
    finally:
        if worker.compact:
            worker.compact.audit.close()
        await worker.client.aclose()


async def test_compact_identity_routing_audit_and_recovery(compact_worker):
    w, call, stamp, req, replies = compact_worker
    gui = await call("gui")
    assert gui["ok"] and size(gui) <= 1024 and "mcpTiming" not in gui
    assert gui["data"]["windowRef"] and gui["data"]["slots"][0]["stackRef"]
    details = await call("state", op="receipt", receiptId=gui["receiptId"])
    assert details["data"]["result"]["data"] == replies["gui.inspect"]
    assert (await call("gui", debug=True))["data"] == replies["gui.inspect"]
    guard = w.compact.refs.resolve({"stackRef": gui["data"]["slots"][0]["stackRef"]}, stamp[:3],
                                   TOOL_BY_NAME["mcb_chest_transfer"], payload := {})
    assert payload["count"] == 64 and guard["screenId"] == "win" and guard["item"]["count"] == 64
    response = await call("observe", op="block", args={"x": 1, "y": 2, "z": 3})
    target = response["data"]["targetRef"]
    assert (await call("call", tool="mcb_world_inspect", targetRef=target))["ok"]
    assert req[-1]["referenceGuard"]["block"] == {k: v for k, v in replies["world.inspect"].items() if k != "dimension"}
    assert (await call("call", tool="mcb_world_inspect", targetRef=target, args={"x": 2}))["error"]["code"] == "stale_reference"
    replies["bridge.health"]["operationPolicy"]["revision"] += 1
    stale = await call("gui", windowRef=gui["data"]["windowRef"])
    assert not stale["ok"] and stale["policyChange"]["revision"] == 2
    assert req[-1]["operation"] == "bridge.health"
    assert (await call("observe", op="block", targetRef=target))["error"]["code"] == "stale_reference"
    error = await call("call", tool="mcb_slot_click", args={"mode": -1})
    assert not error["ok"] and size(error) <= 2048 and error.get("receiptId"), error
    audit = Audit(w.adapter)
    assert audit.read(error["receiptId"])["tool"] == "mcb_slot_click"
    stamp[2] += 1
    assert (await call("state"))["error"]["code"] == "BINDING_OR_CATALOG_CHANGED"


async def test_no_replay_and_async_diagnostics(compact_worker, monkeypatch):
    w, call, stamp, req, replies = compact_worker
    blocker, entered = Event(), Event()
    def stall(*args):
        entered.set()
        blocker.wait(3)
    monkeypatch.setattr(w.adapter.run_log, "finish", stall)
    try:
        result = await call("state")
        assert result["ok"] and entered.wait(1) and not blocker.is_set()
    finally:
        blocker.set()
    def known_failure(*args):
        raise AssertionError("No replay allowed")
    w.remember_unknown("mcb_hotbar", {"slot": 1}, {"ok": False, "error": {"outcome_unknown": True}})
    monkeypatch.setattr(w.adapter, "call_tool", known_failure)
    denied = await call("call", tool="mcb_hotbar", args={"slot": 1})
    assert denied["error"]["code"] == "BACKEND_ACTION_REPLAY_REQUIRES_RECONCILIATION"
    assert denied["error"]["actionIds"] and not denied["automaticReplayAllowed"]


def test_reference_lifetime_and_conflicts():
    for key in ("sessionId", "referenceEpoch", "policy", "world", "dimension", "binding"):
        refs, h = References(), health()
        b = ("chat", "binding", 1)
        refs.observe(b, h)
        ref = refs.issue("windowRef", {"screenId": "win", "windowId": 5})
        if key == "binding":
            b = ("chat", "other", 2)
        elif key == "world":
            h["lifecycleTarget"]["expectedWorld"] = "other"
        elif key == "dimension":
            h["readiness"]["world"]["dimension"] = -1
        elif key == "policy":
            h["operationPolicy"]["revision"] += 1
        else:
            h[key] = "other"
        refs.observe(b, h)
        with pytest.raises(BridgeError):
            refs.resolve({"windowRef": ref}, b, TOOL_BY_NAME["mcb_slot_click"], {})


async def test_critical_persistence_is_immediate_and_separate(compact_worker, monkeypatch):
    from minecraft_codex_bridge.application.results import _result
    from minecraft_codex_bridge.application.receipts import present
    from minecraft_codex_bridge.application import audit as store
    w, call, *_ = compact_worker
    await call("state")
    audit = w.compact.audit
    # Stop processing routine jobs. Order and ambiguity records never depend on that thread.
    monkeypatch.setattr(audit, "enqueue", lambda job: None)
    monkeypatch.setattr(store, "MAX_ROWS", 2)
    for data in ({"status": "partial", "completed": [1]}, {"orderId": "order1", "status": "accepted"}):
        res = present(_result({"ok": True, "data": data}), "mcb_sequence", {"password": "private"},
                      w.compact.refs, audit)["structuredContent"]
        assert res["automaticReplayAllowed"] is False
        assert res["recovery"].get("partial") or res["recovery"].get("orderId")
        saved = res["receiptId"]
    for _ in range(3):
        failed = present(_result({"ok": False, "error": {"code": "invalid", "message": "fixture-private"}}, error=True),
                         "mcb_window", {}, w.compact.refs, audit)["structuredContent"]
    reader = Audit(w.adapter)
    assert reader.read(saved)["recovery"]["orderId"] == "order1"
    assert "password" not in reader.read(saved)["arguments"]
    assert "fixture-private" not in str(reader.read(failed["receiptId"]))
    monkeypatch.setattr(reader, "owner", lambda: "different-chat")
    with pytest.raises(BridgeError):
        reader.read(saved)


async def test_bounded_catalog_and_stable_recovery(compact_worker):
    _, call, _, requests, replies = compact_worker
    for mode in ("survival", "survival_efficient", "creative", "full"):
        replies["bridge.health"]["operationPolicy"] = policy(mode, True)
        offset = 0
        seen = set()
        while offset is not None:
            reply = await call("help", topic="tools", offset=offset, limit=25)
            assert size(reply) <= 4096
            page = reply["data"]
            for row in page["entries"]:
                assert row["name"] not in seen
                seen.add(row["name"])
            offset = page["nextOffset"]
        assert len(seen) == page["total"] and "mcb_nei_item_action" not in seen
        failure = await call("help", tool="mcb_nei_item_action")
        assert failure["error"]["code"] == "policy_denied"
    assert all(row["operation"] == "bridge.health" for row in requests)


async def test_denial_precedes_takeover_without_extra_discovery(compact_worker):
    _, call, _, requests, replies = compact_worker
    h = replies["bridge.health"]
    h["operationPolicy"] = policy("survival", True)
    h["capabilities"] += ["client.background", "nei.item_action"]
    result = await call("nei", op="item", args={"action": "release", "screenId": "window"})
    assert result["error"]["code"] == "policy_denied", result
    assert [r["operation"] for r in requests] == ["bridge.health"]
    assert result["help"] == {"capability": "nei.item.action"}


async def test_goal_schema_and_nested_failure(compact_worker):
    from minecraft_codex_bridge.application.results import completed_result
    from minecraft_codex_bridge.application.receipts import present
    w, call, _, requests, replies = compact_worker
    schema = (await call("help", tool="mcb_inventory", op="chest"))["data"]["entries"][0]
    assert schema["name"] == "mcb_chest_transfer" and schema["takeover"]
    assert "windowId" in schema["inputSchema"]["required"]
    replies["bridge.health"]["operationPolicy"] = policy("survival", True, 2)
    seq = (await call("help", tool="mcb_task", op="sequence"))["data"]["entries"][0]
    assert "call" not in seq["inputSchema"]["properties"]
    assert not jsonschema.Draft202012Validator(seq["limits"]).is_valid({"steps": [{"kind": "action"}]})
    result = completed_result({"status": "failed", "completedSteps": 2, "failedIndex": 2,
                               "error": {"code": "policy_changed", "message": "Changed"}})
    reply = present(result, "mcb_sequence", {}, w.compact.refs, w.compact.audit)["structuredContent"]
    assert reply["error"]["code"] == "policy_changed" and reply["progress"]["failedIndex"] == 2
    assert reply["recovery"]["partial"] and reply["automaticReplayAllowed"] is False
    assert Audit(w.adapter).read(reply["receiptId"])["result"]["data"]["completedSteps"] == 2


async def test_receipt_database_concurrent_first_use(compact_worker):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    worker, *_ = compact_worker
    first, second = Audit(worker.adapter), Audit(worker.adapter)
    barrier = Barrier(2)

    def publish(store, priority):
        result = []
        for n in range(20):
            body = {"ok": False, "error": {"code": "fixture", "requestId": f"{priority}-{n}"}}
            barrier.wait(timeout=5)
            identifier = store.save("mcb_sequence", {}, body, critical=priority)
            assert store.read(identifier)["result"] == body
            result.append(identifier)
        return result

    with ThreadPoolExecutor(max_workers=2) as pool:
        writers = [pool.submit(publish, first, 1), pool.submit(publish, second, 2)]
        keys = [key for writer in writers for key in writer.result()]
    assert len(set(keys)) == 40
    for n in range(20):
        first.save("mcb_window", {}, {"ok": True, "data": {"index": n}}, critical=0)
        identifier = second.save("mcb_window", {}, {"ok": False}, critical=1)
        assert first.read(identifier)["result"]["ok"] is False
    first.close()
