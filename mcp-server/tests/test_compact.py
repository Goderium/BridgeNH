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

    async def call(tool_key, **args):
        params = {"name": "mcb_" + tool_key, "arguments": args, "compact": list(stamp)}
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


async def test_goal_rpc_budget_and_templates(compact_worker):
    worker, call, _, requests, replies = compact_worker
    h = replies["bridge.health"]
    h["nativeGoalVersion"] = 1
    h["operationPolicy"]["effective"] = {"machineRead": True}
    await call("state")
    requests.clear()
    for _ in range(41):
        help_result = await call("help", tool="mcb_nei_view")
        assert help_result["ok"] and not help_result["data"]["completeSchemas"]
        assert size(help_result) < 2048
    assert not requests
    template = await call("help", tool="mcb_inventory", op="deliver")
    assert "amount" in template["data"]["fields"] and not requests
    assert (await call("help", tool="mcb_nei_view", detail="full"))["data"]["completeSchemas"]
    requests.clear()
    target = dict(x=3, y=5, z=8)
    slot = {"slot": 0, "item": dict(registryName="minecraft:iron_ingot", metadata=0, count=64, hasTag=False)}
    steps = [
        ("interact", "open", dict(**target, stand={"x": 3.5, "y": 5, "z": 7.5}),
         dict(screenId="chest", windowId=9, slots=[slot], serverConfirmed=True)),
        ("inventory", "deliver", dict(item="minecraft:iron_ingot", take=8, amount=3, sources=[target],
                                        to=dict(x=5, y=5, z=8)), dict(moved=8, delivered=3, retained=5, serverConfirmed=True)),
        ("ae", "setup", dict(**target, priority=5, settings={"BLOCK": "YES"}),
         dict(after={"priority": 5, "settings": {"BLOCK": "YES"}}, serverConfirmed=True)),
        ("nei", "recipe", dict(item="minecraft:iron_ingot", machine="example", bookmark=True),
         dict(groupRef="r", recipes=[{"recipeIndex": 0, "gregTech": {"rawEUt": 8, "rawDurationTicks": 10}}])),
        ("ae", "craft", dict(**target, item="minecraft:planks", amount=2),
         dict(craftingId="job", amount=2, clientConfirmed=True, serverConfirmed=True)),
    ]
    for number, (name, op, arguments, receipt) in enumerate(steps):
        identifier = f"r{number}"
        replies["goal.v1.run"] = dict(status="completed", phase="done", taskId=identifier,
            result=dict(goal=name + "." + op, **receipt), revision=2, replayAllowed=False)
        answer = await call(name, op=op, requestId=identifier, **arguments)
        assert answer["ok"] and answer["data"]["status"] == "completed", answer
        assert size(answer) <= 1024 and answer.get("receiptId")
        assert answer["data"]["taskId"] == identifier
        assert len(requests) == number + 1
        assert requests[-1]["operation"] == "goal.v1.run"
        assert requests[-1]["referenceGuard"]["epoch"] == 4
        assert requests[-1]["expectedEmergencyReleaseCount"] == 0
        assert "expectedWorld" not in requests[-1]["args"]
        if number == 0:
            assert answer["data"]["slots"][0]["count"] == 64
        if number == 3:
            assert answer["data"]["recipe"]["rawEUt"] == 8 and answer["data"]["groupRef"] == "r"
    assert (await call("ae", op="craft", item="x", amount=1))["error"]["code"] == "INVALID_ARGUMENTS"
    assert len(requests) == 5
    replies["goal.v1.submit"] = {"status": "running", "taskId": "task-1", "revision": 0}
    submitted = await call("move", op="arrive", requestId="task-1", defer=True, **target)
    assert submitted["data"]["taskId"] == "task-1"
    replies["goal.v1.control"] = {"status": "unknown", "taskId": "task-1", "outcomeUnknown": True,
                                  "code": "sync_timeout", "phase": "deposit"}
    failed = await call("task", op="progress", taskId="task-1")
    assert not failed["ok"] and failed["automaticReplayAllowed"] is False
    assert failed["recovery"]["taskId"] == "task-1" and failed["receiptId"] and size(failed) <= 2048
    assert requests[-1]["operation"] == "goal.v1.control"
    assert sum(r["operation"] == "goal.v1.submit" for r in requests) == 1


async def test_goal_references_and_session_changes(compact_worker):
    worker, call, stamp, req, replies = compact_worker
    replies["bridge.health"]["nativeGoalVersion"] = 1
    replies["goal.v1.read"] = dict(goal="observe.at", **replies["world.inspect"])
    answer = await call("observe", op="at", x=1, y=2, z=3)
    ref = answer["data"]["targetRef"]
    replies["bridge.health"]["referenceEpoch"] += 1
    denied = await call("interact", op="open", targetRef=ref, requestId="test")
    assert denied["error"]["code"] == "stale_reference" and size(denied) <= 2048
    assert req[-1]["args"]["x"] == 1 and req[-1]["referenceGuard"]["block"]["metadata"] == 2
    assert worker.compact.refs.current is None
    await call("help", tool="mcb_nei_view")
    assert req[-1]["operation"] == "bridge.health"


def test_goal_runtime_stat_cache_and_replacement(games):
    game = games[0]
    config = Configuration({"MCB_RUNTIME_FILE": str(game.runtime)})
    original = config.read()
    assert config.read() is original
    path = game.runtime.with_suffix(".replacement")
    contents = json.loads(game.runtime.read_text(encoding="utf8"))
    contents["sessionId"] = "changed"
    path.write_text(json.dumps(contents), encoding="utf8")
    path.replace(game.runtime)
    assert config.read().session_id == "changed"
    game.runtime.write_text("{}", encoding="utf8")
    with pytest.raises(BridgeError):
        config.read()


async def test_real_worker_goal_controls_bypass_busy_lane(conversation, games):
    import asyncio
    import threading
    from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
    game = games[0]
    running, resume = Event(), Event()
    ops = []

    class Endpoint(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            operation = body["operation"]
            data = {**health(), "sessionId": game.session, "instancePath": str(game.path), "nativeGoalVersion": 1}
            if operation.startswith("goal."):
                op = body["args"]["goal"]
                ops.append(op)
                if op == "move.arrive":
                    running.set()
                    assert resume.wait(7)
                data = {"status": "running", "taskId": "job", "revision": len(ops)}
            raw = json.dumps({"ok": True, "requestId": body["requestId"], "data": data}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

    with ThreadingHTTPServer(("127.0.0.1", 0), Endpoint) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        runtime = json.loads(game.runtime.read_bytes())
        runtime["baseUrl"] = "http://127.0.0.1:" + str(server.server_port)
        game.runtime.write_text(json.dumps(runtime), encoding="utf8")
        try:
            async with create_connected_server_and_client_session(make_frontend(conversation, mode="compact"), raise_exceptions=True) as sdk:
                assert not (await sdk.call_tool("mcb_connection", bind_args(conversation, game))).isError
                main = asyncio.create_task(sdk.call_tool("mcb_move", dict(op="arrive", x=1, y=2, z=3, requestId="job")))
                try:
                    assert await asyncio.to_thread(running.wait, 5)
                    for op, fields in (("progress", {}), ("wait", {"revision": 0}), ("insert", {"requestId": "next",
                                       "next": {"goal": "move.arrive", "x": 1, "y": 2, "z": 4}}), ("stop", {}), ("handoff", {})):
                        args = {} if op == "handoff" else {"taskId": "job"}
                        reply = await asyncio.wait_for(sdk.call_tool("mcb_task", dict(op=op, **args, **fields)), 2)
                        assert not reply.isError, reply
                        assert not main.done()
                finally:
                    resume.set()
                assert not (await main).isError
                assert ops == ["move.arrive", "task.progress", "task.wait", "task.insert", "task.stop", "task.handoff"]
        finally:
            resume.set()
            server.shutdown()


async def test_insert_rejects_ambiguous_or_nested_calls(compact_worker):
    _, call, _, requests, _ = compact_worker
    for step in ({"goal": "task.handoff"}, {"goal": "gui.set"}, {"goal": "move.arrive", "owner": "other"},
                 {"goal": "ae.craft", "requestId": "other"}, {"goal": "ae.host"}, {"goal": []}):
        reply = await call("task", op="insert", taskId="running", requestId="step", next=step)
        assert reply["error"]["code"] == "INVALID_ARGUMENTS"
    assert not requests


async def test_open_chest_goal_passes_guarded_stack_to_delivery(compact_worker):
    worker, call, _, requests, replies = compact_worker
    replies["bridge.health"]["nativeGoalVersion"] = 1
    replies["goal.v1.run"] = {"taskId": "open", "status": "completed",
                             "result": dict(goal="interact.open", **replies["gui.inspect"])}
    chest = await call("interact", op="open", requestId="open", x=1, y=2, z=3)
    stack = chest["data"]["slots"][0]["stackRef"]
    args = dict(op="deliver", stackRef=stack, take=10, amount=7, requestId="deliver",
                sources=[dict(x=1, y=2, z=3)], to=dict(x=5, y=2, z=3))
    requests.clear()
    assert not (await call("inventory", item="minecraft:coal", **args))["ok"]
    assert not requests
    replies["goal.v1.run"] = {"taskId": "deliver", "status": "completed",
                              "result": dict(goal="inventory.deliver", moved=10, delivered=7, retained=3)}
    assert (await call("inventory", **args))["data"]["delivered"] == 7
    assert len(requests) == 1
    sent = requests[0]
    assert sent["referenceGuard"]["item"]["count"] == 64
    assert sent["args"]["item"] == "minecraft:iron_ingot" and sent["args"]["meta"] == 0
    assert sent["args"]["windowId"] == 4 and sent["args"]["slot"] == 0
    assert sent["referenceGuard"]["screenId"] == "win"
    worker.interrupted(dict(nativeGoal="inventory.deliver", name="mcb_inventory", arguments=args),
                       "BACKEND_REQUEST_CANCELLED")
    assert not worker.failed_actions


async def test_goal_overview_templates_and_revision_cache(compact_worker):
    worker, call, _, requests, replies = compact_worker
    h = replies["bridge.health"]
    h.update(nativeGoalVersion=1)
    h["operationPolicy"]["effective"] = {"machineRead": True}
    await call("state")
    requests.clear()
    for tool in ("ae", "mcb_gui", "inventory", "mcb_nei", "move", "task", "observe", "interact"):
        hint = await call("help", tool=tool, detail="full")
        assert hint["ok"] and size(hint) <= 1024
        assert hint["data"]["example"]["op"] in hint["data"]["ops"]
        assert hint["data"]["policyRev"] == 1
    shape = (await call("help", tool="ae", op="craft"))["data"]
    assert shape["partExample"]["side"] == 2 and "part" not in shape["example"]
    assert (await call("help", tool="inventory", op="deliver"))["data"]["example"]["sources"][0]["y"] == 64
    assert worker.compact.cached[2] == h["operationPolicy"]["revision"] and not requests
    h["operationPolicy"] = policy("survival", True, 2)
    await call("state")
    requests.clear()
    restricted = (await call("help", tool="inventory"))["data"]
    assert "deliver" not in restricted["ops"] and restricted["policyRev"] == 2
    assert not requests


async def test_ae_face_ref_and_bounded_candidates(compact_worker):
    worker, call, _, req, replies = compact_worker
    replies["bridge.health"]["nativeGoalVersion"] = 1
    part = dict(side=2, registryName="fixture:panel", metadata=7)
    center = {**part, "side": 6}
    replies["goal.v1.read"] = dict(goal="observe.at", parts=[center,part], terminalParts=[part],
                                   **replies["world.inspect"])
    reply = await call("observe", op="at", x=1, y=2, z=3)
    assert reply["data"]["parts"] == [{**part, "face": "north", "terminal": True}]
    ref = reply["data"]["targetRef"]
    req.clear()
    replies["goal.v1.run"] = dict(taskId="craft", status="completed", result={"goal":"ae.craft", "part":part})
    result = await call("ae", op="craft", requestId="craft", item="minecraft:planks", amount=2, targetRef=ref)
    assert result["ok"] and len(req)==1 and req[0]["args"]["part"] == part
    wrong = await call("ae", op="craft", requestId="other", item="minecraft:planks", amount=2,
                       part={**part, "side":3}, targetRef=ref)
    assert wrong["error"]["code"] == "stale_reference" and len(req)==1
    replies["goal.v1.run"] = dict(status="failed", code="ambiguous_part", taskId="faces",
        partialObservation={"parts":[part,{**part,"side":3}]}, outcomeUnknown=False)
    failed = await call("interact", op="open", requestId="faces", x=1, y=2, z=3)
    assert len(failed["observed"]["candidates"])==2 and size(failed)<=2048


async def test_goal_partial_and_expired_window_receipts(compact_worker):
    _, call, _, requests, replies = compact_worker
    h = replies["bridge.health"]
    h["nativeGoalVersion"] = 1
    opened = await call("gui")
    ref = opened["data"]["windowRef"]
    h["operationPolicy"] = policy("survival_efficient", False, 7)
    await call("state")
    requests.clear()
    denied = await call("gui", op="dismiss", requestId="fresh", windowRef=ref)
    assert "Policy" in denied["error"]["message"] and "window" in denied["help"]["next"] and not requests
    last = {"slot": 2, "method":"right", "expected": {"cursor": 32}, "predicted": {"cursor": 32}}
    replies["goal.v1.control"] = dict(status="cancelled", phase="withdraw", code="cancelled", taskId="partial",
        outcomeUnknown=True, partialObservation=dict(sourceIndex=1, screenOpen=True, windowId=3,
        lastClick=last, serverCounts={"cursor":0}, clientCounts={"cursor":0}, clicks=[last]*64))
    result = await call("task", op="progress", taskId="partial")
    assert not result["ok"] and not result["automaticReplayAllowed"] and size(result)<=2048
    assert result["observed"]["lastClick"]==last and result["observed"]["screenOpen"]
    assert "clicks" not in result["observed"]


@pytest.mark.parametrize("remote,local,matched,empty", [
    (32, 0, False, False), (0, 32, False, False), (None, 0, False, False),
    (32, 32, True, False), (0, 0, True, True), (-1, -1, False, False),
])
async def test_partial_chest_cursors_are_two_sided(compact_worker, remote, local, matched, empty):
    _, call, _, requests, replies = compact_worker
    replies["bridge.health"]["nativeGoalVersion"] = 1
    partial = dict(sourceIndex=1, confirmedTaken=64, windowId=3, clickCount=2,
                   cursorEmpty=True, screenOpen=True, inventorySynchronized=True,
                   serverCounts={"cursor":remote} if remote is not None else "unavailable",
                   clientCounts={"cursor":local}, lastClick=dict(method="right", slot=0))
    replies["goal.v1.control"] = dict(status="unknown", phase="withdraw",
        code="inventory_sync_unknown", taskId="split", outcomeUnknown=True,
        partialObservation=partial)
    result = await call("task", op="progress", taskId="split")
    assert not result["ok"] and not result["automaticReplayAllowed"] and size(result) <= 2048
    card = result["observed"]
    assert card["cursorEmpty"] is empty and card["cursorSynchronized"] is matched
    assert card["inventorySynchronized"] is matched
    assert card.get("serverCursor") == remote and card["clientCursor"] == local
    assert not any(r.get("operation") == "goal.v1.run" for r in requests)


def test_inventory_mismatch_keeps_window_open_even_if_cursors_look_empty():
    from minecraft_codex_bridge.application.receipts import partial_card
    for flag in (False, None):
        card = partial_card(dict(serverCounts={"cursor": 0}, clientCounts={"cursor": 0},
                                 inventorySynchronized=flag, cursorEmpty=True))
        assert card["cursorSynchronized"] and not card["inventorySynchronized"] and not card["cursorEmpty"]


def test_variant_and_handler_projection_preserve_candidates():
    from minecraft_codex_bridge.application.receipts import project
    variants = [dict(registryName="fixture:metal", metadata=i, displayName="plate"+str(i)) for i in range(99)]
    result = project("mcb_item_variants", {"items": variants}, References())
    assert result["candidates"][0] == variants[0] and result["omitted"]>=93 and size(result)<=730
    handlers = [{"name":"bender","handlerInfo":{"getHandlerName":"fixture.bender"}}]
    answer = project("mcb_nei_view", {"section":"handlers","data":{"handlers":handlers}}, References())
    assert answer["handlers"][0]["machine"]=="fixture.bender"


async def test_frontend_invalid_part_includes_example(conversation):
    conversation.environment.pop("MCB_TOOL_MODE", None)
    async with create_connected_server_and_client_session(make_frontend(conversation), raise_exceptions=True) as sdk:
        error = (await sdk.call_tool("mcb_ae", {"op":"craft","part":"north"})).structuredContent["error"]
        assert error["code"]=="INVALID_ARGUMENTS" and error["partExample"]["side"]==2
        assert "part" not in error["example"] and error["example"]["op"]=="craft"


@pytest.mark.parametrize("full", [False, True])
async def test_terminal_window_from_goal_can_be_dismissed_without_another_read(compact_worker, full):
    _, call, _, requests, replies = compact_worker
    replies["bridge.health"]["nativeGoalVersion"] = 1
    prior = (await call("gui"))["data"]["windowRef"]
    requests.clear()
    result = dict(goal="ae.craft", screenOpen=True, screenId="terminal", screenKind="ae",
                  windowId=18, openContainerMatches=True, supportedScopes=["terminal"],
                  craftingId="order", amount=4, serverConfirmed=True, clientConfirmed=True)
    replies["goal.v1.run"] = dict(taskId="new", status="completed", result=result)
    answer = await call("ae", op="craft", requestId="new", item="minecraft:planks", amount=4,
                        x=1, y=2, z=3, **({"detail": "full"} if full else {}))
    assert answer["ok"], answer
    data = answer["data"]["result"] if full else answer["data"]
    assert data["screenOpen"] and data["windowRef"] != prior and data["windowId"] == 18
    assert len(requests) == 1 and requests[0]["operation"] == "goal.v1.run"
    assert "windowRef" not in result
    replies["goal.v1.run"] = dict(status="completed", taskId="close",
                                  result=dict(goal="gui.dismiss", screenOpen=False))
    closed = await call("gui", op="dismiss", windowRef=data["windowRef"], requestId="close")
    assert closed["ok"] and len(requests) == 2
    assert requests[-1]["referenceGuard"]["screenId"] == "terminal"
    assert requests[-1]["referenceGuard"]["windowId"] == 18
    stale = await call("gui", op="dismiss", windowRef=prior, requestId="stale")
    assert stale["error"]["code"] == "stale_reference" and len(requests) == 2


@pytest.mark.parametrize("opened", [True, False])
async def test_configuration_reports_final_window_and_expires_previous_hint(compact_worker, opened):
    _, call, _, requests, replies = compact_worker
    replies["bridge.health"]["nativeGoalVersion"] = 1
    replies["bridge.health"]["operationPolicy"]["effective"] = {"machineRead": True}
    old = (await call("gui"))["data"]["windowRef"]
    requests.clear()
    window = dict(screenOpen=True, screenId="after", windowId=23, screenKind="ae",
                  openContainerMatches=True) if opened else dict(screenOpen=False, screenKind="none")
    replies["goal.v1.run"] = dict(taskId="set", status="completed", result=dict(
        goal="gui.set", after={"priority": 23}, serverConfirmed=True, **window))
    ans = await call("gui", op="set", windowRef=old, priority=23, requestId="set")
    assert ans["ok"] and size(ans) <= 1024 and ans["data"]["screenOpen"] is opened
    assert ("windowRef" in ans["data"]) is opened
    hint = (await call("help", tool="gui", op="dismiss"))["data"]
    assert hint.get("recentRefs", {}).get("windowRef") == ans["data"].get("windowRef") != old
    stale = await call("gui", op="dismiss", windowRef=old, requestId="stale")
    assert stale["error"]["code"] == "stale_reference" and len(requests) == 1


async def test_inconsistent_ae_container_is_not_actionable(compact_worker):
    _, call, _, _, replies = compact_worker
    replies["bridge.health"]["nativeGoalVersion"] = 1
    replies["goal.v1.run"] = dict(taskId="setup", status="completed", result=dict(
        goal="ae.setup", screenOpen=True, screenId="changing", windowId=1,
        openContainerMatches=False, after={"priority": 0}, serverConfirmed=True))
    ans = await call("ae", op="setup", x=1, y=2, z=3, priority=0, requestId="setup")
    assert ans["data"]["screenOpen"] and "windowRef" not in ans["data"]


async def test_recipe_display_name_and_native_candidate_total(compact_worker):
    _, call, _, _, replies = compact_worker
    replies["bridge.health"]["nativeGoalVersion"] = 1
    target = dict(item="example:plate", meta=2)
    rows = [dict(name="Machine " + str(i), machine="example." + str(i), index=i) for i in range(6)]
    def reply(rid, **fields):
        replies["goal.v1.run"] = dict(status="completed", taskId=rid,
                                     result=dict(goal="nei.recipe", **fields))
    reply("search", handlerCount=9, candidates=rows)
    result = await call("nei", op="recipe", requestId="search", **target)
    assert len(result["data"]["candidates"]) == 6 and result["data"]["omitted"] == 3
    rows[2]["name"] = "长" * 150
    reply("large", handlerCount=9, candidates=rows)
    reduced = await call("nei", op="recipe", requestId="large", **target)
    assert len(reduced["data"]["candidates"]) == 2 and reduced["data"]["omitted"] == 7
    product = dict(registryName="example:plate", metadata=2, displayName="铁板", count=1)
    items = dict(outputs=dict(entries=[dict(stack=product, chance=10000)]))
    reply("selected", recipes=[dict(recipeIndex=0, gregTech=dict(items=items, rawEUt=24))])
    chosen = await call("nei", op="recipe", requestId="selected", machine="example.0", **target)
    assert chosen["data"]["recipe"]["outputs"][0]["displayName"] == "铁板" and size(chosen) <= 1024
    replies["goal.v1.run"] = dict(status="failed", taskId="missing", code="not_found",
        partialObservation=dict(handlerCount=9, candidates=rows), outcomeUnknown=False)
    missing = await call("nei", op="recipe", requestId="missing", machine="unknown", **target)
    assert missing["observed"]["omitted"] + len(missing["observed"]["candidates"]) == 9


def nei_fixture(replies, *, guarded=True):
    h = replies["bridge.health"]
    h.update(nativeGoalVersion=1, guardedNeiReads=guarded)
    h["capabilities"] += ["nei.view", "nei.inspect", "nei.bookmarks", "nei.item_action", "client.background"]
    return h


async def test_nei_local_name_and_no_match(compact_worker):
    _, call, _, requests, replies = compact_worker
    nei_fixture(replies)
    hint = await call("help", tool="nei", op="recipe")
    assert hint["data"]["example"]["name"] and "name" in hint["data"]["fields"]
    requests.clear()
    for key in ("铁板", "Iron Plate"):
        replies["goal.v1.run"] = dict(status="failed", phase="nei.recipe", taskId="lookup", code="not_found",
            partialObservation=dict(guiChanged=True, bookmarksWritten=False, bookmarkState="not_attempted",
                                    newEntryIds=[]), outcomeUnknown=False)
        miss = await call("nei", op="recipe", requestId="lookup", name=key)
        assert requests[-1]["args"]["name"] == key and not miss["error"]["outcome_unknown"]
        assert miss["observed"]["guiChanged"] and not miss["observed"]["bookmarksWritten"]
        assert miss["observed"]["added"] == 0 and miss["error"]["code"] == "not_found"
        assert not miss["automaticReplayAllowed"] and size(miss) <= 2048
    assert [r["operation"] for r in requests] == ["goal.v1.run"] * 2
    assert not (await call("nei", op="recipe", name="Plate", meta=4, requestId="both"))["ok"]
    assert len(requests) == 2
    rows = [dict(displayName="材料铁板"+str(i), registryName="fixture:metal", metadata=i) for i in range(12)]
    replies["goal.v1.run"] = dict(status="completed", taskId="choose", completedSteps=1, revision=2,
        result=dict(goal="nei.recipe", match="substring", selectionRequired=True, guiChanged=False,
                    bookmarksWritten=False, bookmarkState="not_attempted", itemCount=32, itemCandidates=rows))
    response = await call("nei", op="recipe", name="铁", requestId="choose")
    card = response["data"]
    assert 4 <= len(card["itemCandidates"]) <= 12 and card["omitted"] + len(card["itemCandidates"]) == 32
    assert card["itemCandidates"] == rows[:len(card["itemCandidates"])] and not card["bookmarksWritten"]
    assert size(response) <= 1024 and card["selectionRequired"]


@pytest.mark.parametrize("section,total", [("handlers", 43), ("panel", 32)])
async def test_nei_compact_page_walk(compact_worker, section, total):
    _, call, _, requests, replies = compact_worker
    nei_fixture(replies)
    screen, token = "s"*36, "t"*36
    label = "handlers" if section == "handlers" else "entries"
    if section == "handlers":
        rows = [dict(handlerIndex=i, name="卷板机"+str(i), handlerInfo={"getHandlerName": "fixture.bender"})
                for i in range(total)]
    else:
        rows = [dict(displayName="", itemIndex=i, neiItemId="nei-item:" + str(i).zfill(36),
                     item=dict(registryName="fixture:metal", metadata=i, displayName="铁板"+str(i)))
                for i in range(total)]
    seen = []
    while len(seen) < total:
        offset = len(seen)
        replies["nei.view"] = dict(section=section, offset=offset, nextOffset=total, hasMore=False, complete=True,
                                  screenId=screen, contextToken=token, status="readable", total=total,
                                  data={label: rows[offset:]})
        result = await call("nei", op="view", args=dict(screenId=screen, section=section, offset=offset,
                                                       contextToken=token, limit=64))
        assert result["ok"] and size(result) <= 1024
        page = result["data"]
        assert page[label] and page["contextToken"] == token
        if not offset:
            assert len(page[label]) >= 4
        for row in page[label]:
            if section == "handlers":
                assert row["machine"] == "fixture.bender"
                seen.append(row["handlerIndex"])
            else:
                assert row["displayName"] and row["registryName"] == "fixture:metal"
                seen.append(row["metadata"])
        assert page["nextOffset"] == len(seen) and page["omitted"] == total - len(seen)
        assert page["hasMore"] == (len(seen) < total) and page["complete"] == (len(seen) == total)
    assert seen == list(range(total))
    assert sum(x["operation"] == "bridge.health" for x in requests) == 1


@pytest.mark.parametrize("section", ["recipe", "recipes"])
async def test_nei_compact_recipe_body(compact_worker, section):
    _, call, _, requests, replies = compact_worker
    nei_fixture(replies)
    slot = lambda i, title: dict(stack=dict(displayName=title, registryName="fixture:metal", metadata=i, count=1),
                                 chance=10000)
    items = dict(inputs=dict(entries=[slot(3,"铁锭"),slot(4,"电路")]), outputs=dict(entries=[slot(11,"铁板")]))
    row = dict(recipeIndex=5, gregTech=dict(rawEUt=24, rawDurationTicks=56, items=items), diagram="x"*5000)
    rows = [row] * (7 if section == "recipes" else 1)
    replies["nei.view"] = dict(section=section, status="readable", screenId="win", contextToken="token", offset=0,
                               total=len(rows), nextOffset=len(rows), hasMore=False, complete=True,
                               data=dict(handlerIndex=5, recipes=rows))
    args = dict(section=section, screenId="win", handlerIndex=5)
    if section == "recipe":
        args["recipeIndex"] = 5
    result = await call("nei", op="view", args=args)
    assert result["ok"] and size(result) <= 1024
    page = result["data"]
    recipe = page["recipe"] if section == "recipe" else page["recipes"][0]
    assert recipe["rawEUt"] == 24 and recipe["rawDurationTicks"] == 56
    assert [x["displayName"] for x in recipe["inputs"]] == ["铁锭","电路"]
    assert recipe["outputs"][0]["displayName"] == "铁板"
    if section == "recipes":
        assert page["hasMore"] and page["nextOffset"] == len(page["recipes"])
    full = await call("nei", op="view", args=args, detail="full")
    assert full["data"]["data"]["recipes"] == rows


async def test_nei_discovery_guards_and_no_retry(compact_worker):
    w, call, _, requests, replies = compact_worker
    h = nei_fixture(replies)
    replies["nei.view"] = dict(section="handlers", data={"handlers": []})
    args = dict(op="view", args={"screenId": "window", "section": "handlers"})
    await call("state")
    requests.clear()
    for _ in range(33):
        assert (await call("nei", **args))["ok"]
    assert len(requests) == 33 and all(r["operation"] == "nei.view" for r in requests)
    guard = requests[-1]["referenceGuard"]
    assert guard == dict(session="session", epoch=4, policyRev=1, dimension=0,
                         release=0, screenId="window", operation="nei.view")
    assert requests[-1]["expectedEmergencyReleaseCount"] == guard["release"]
    h["operationPolicy"] = policy(read_only=True, rev=2)
    stale = await call("nei", **args)
    assert stale["error"]["code"] == "stale_reference" and len(requests) == 34
    assert w.compact.refs.current is None
    assert (await call("nei", **args))["ok"]
    assert [r["operation"] for r in requests[-2:]] == ["bridge.health", "nei.view"]
    requests.clear()
    denied = await call("nei", op="item", args={"action": "release", "screenId": "window"})
    assert not denied["ok"] and [r["operation"] for r in requests] == ["bridge.health"]


async def test_nei_old_bridge_discovery_unchanged(compact_worker):
    _, call, _, requests, replies = compact_worker
    nei_fixture(replies, guarded=False)
    replies["nei.view"] = dict(section="handlers", data={"handlers": []})
    for _ in range(2):
        assert (await call("nei", op="view", args={"screenId":"window", "section":"handlers"}))["ok"]
    assert [r["operation"] for r in requests] == ["bridge.health", "nei.view"] * 2


@pytest.mark.parametrize("tool,op,action", [
    ("nei", "bookmarks", None), ("ae", "order", None), ("ae", "order", "resume"),
])
async def test_nested_examples_match_requested_operation(compact_worker, tool, op, action):
    worker, call, stamp, requests, replies = compact_worker
    target = "mcb_" + ROUTES[tool][op]
    invalid = {"action": action} if action else {}
    for public, selector in ((tool, {"op": op}), ("call", {"tool": target})):
        result = await call(public, **selector, args=invalid)
        assert not result["ok"] and size(result) <= 2048
        assert not result["recovery"]
        sample = result["help"]["example"]
        assert sample == {**selector, "args": sample["args"]}
        jsonschema.validate(sample["args"], TOOL_BY_NAME[target].schema)
        if tool == "ae":
            assert sample["args"]["action"] == (action or "start")
            if action == "resume":
                assert sample["args"]["requestId"] == "<original-id>"
    assert not requests
    hint = await call("help", tool="mcb_" + tool, op=op)
    assert hint["data"]["example"]["op"] == op
    jsonschema.validate(hint["data"]["example"]["args"], TOOL_BY_NAME[target].schema)


async def test_policy_switch_discovers_without_probing(compact_worker):
    worker, call, stamp, requests, replies = compact_worker
    h = replies["bridge.health"]
    h["capabilities"].append("bridge.policy")
    for i, (mode, ro) in enumerate([("creative", False), ("full", False), ("full", True),
                                    ("survival", False), ("survival_efficient", False)], 2):
        current = dict(policy(mode, ro, i), available=True, scopeLabel="world")
        replies["bridge.policy"] = current
        requests.clear()
        result = await call("policy", action="set", mode=mode, readOnly=ro)
        assert result["ok"] and size(result) <= 1024, result
        assert [r["operation"] for r in requests] == ["bridge.health", "bridge.policy"]
        hints = result["data"]["discovery"]
        for field in ("added", "visible", "changed"):
            assert all(limits(TOOL_BY_NAME[key], current) is not None for key in hints.get(field, []))
        if i == 2:
            assert "mcb_supply_items" in hints["added"] and "mcb_nei_item_action" in hints["changed"]
        if i == 3:
            assert "mcb_machine_work" in hints["added"]
        if ro:
            assert "mcb_supply_items" not in str(hints) and "mcb_ae_order" not in str(hints)
        h["operationPolicy"] = current
