"""Per-worker evidence queue and bounded, conversation-scoped recovery records."""
from __future__ import annotations

from collections import OrderedDict
from contextlib import closing
from functools import partial
import json
import logging
from pathlib import Path
from queue import Full, Queue
import sqlite3
from threading import Lock, Thread
import uuid
import zlib

from ..backend_transport import fingerprint
from ..bridge import BridgeError
from ..run_log import _owned

# Each worker owns one binding. Serialize SQLite sidecar checks and transactions
# across its synchronous and queued paths, never logging or compression.
_STORE_GATE = Lock()
MAX_ROWS = 256
MAX_RECORD = 256 * 1024
MAX_DECODED = 4 * 1024 * 1024
IDENTITY = frozenset(("requestId", "orderId", "craftingId", "chainId", "taskId", "actionId", "actionIds", "ticketId",
                      "expectedSessionId", "expectedWorld", "sessionId", "dimension", "recoveryTool"))
SENSITIVE = frozenset(("token", "authorization", "password", "credentials", "access_token", "secret"))


def recovery(value):
    """Retain identifiers and uncertainty even if these occur inside a batch."""
    found = {}
    value_failed = isinstance(value, dict) and value.get("ok") is False
    error = value.get("error") if isinstance(value, dict) else None
    pending = [value]
    while pending:
        item = pending.pop()
        if isinstance(item, list):
            pending.extend(reversed(item))
        if not isinstance(item, dict):
            continue
        for key, child in item.items():
            if key in ("outcome_unknown", "outcomeUnknown") and child is True:
                found["outcomeUnknown"] = True
            if (key in ("partial", "partialCompletion", "partiallyCompleted", "partialResult") and bool(child)
                    or key in ("completed", "completedSteps", "dispatchedActionAttempts", "acknowledgedActions", "dispatchedActions") and child and value_failed
                    or key in ("status", "phase", "state") and isinstance(child, str)
                    and ("partial" in child.lower() or "unknown" in child.lower())):
                found["partial"] = True
            if key in IDENTITY and isinstance(child, (str, int, list)):
                found.setdefault(key, child)
            # Argument templates contain placeholders, never submitted order identities.
            if item is error and key in ("example", "partExample"):
                continue
            if isinstance(child, (dict, list)) and key not in ("localKnowledge", "mcpTiming", "agentRunLog"):
                pending.append(child)
    return found


def sanitized(value, token):
    if isinstance(value, dict):
        return {k: sanitized(v, token) for k, v in value.items() if k.lower() not in SENSITIVE}
    if isinstance(value, list):
        return [sanitized(v, token) for v in value]
    if isinstance(value, str) and token:
        return value.replace(token, "[redacted]")
    return value


class Audit:
    def __init__(self, adapter):
        self.adapter = adapter
        self.jobs = Queue(maxsize=64)
        self.thread = None
        self.dropped = 0
        self.recent = OrderedDict()

    def _run(self):
        while True:
            job = self.jobs.get()
            try:
                if job is None:
                    return
                job()
            except Exception:
                logging.getLogger(__name__).warning("Deferred local audit failed (details withheld).")
            finally:
                self.jobs.task_done()

    def enqueue(self, job):
        if self.thread is None:
            self.thread = Thread(target=self._run, name="mcb-audit", daemon=True)
            self.thread.start()
        try:
            self.jobs.put_nowait(job)
        except Full:
            self.dropped += 1

    def close(self):
        if self.thread is not None:
            try:
                self.jobs.put(None, timeout=2)
            except Full:
                logging.getLogger(__name__).warning("Audit worker still busy on shutdown.")
                return
            self.thread.join(timeout=4)

    def submit(self, name, captured, args, value, timing, read_only):
        # Objects are no longer mutated after Adapter's final render.
        if name != "mcb_run_log":
            self.enqueue(partial(self.adapter.run_log.finish, captured, args, value, timing))
        if name != "mcb_knowledge":
            self.enqueue(partial(self.adapter.knowledge.finish, captured, args, value, timing, read_only=read_only))

    def _db(self):
        root = self.adapter.run_log.root()
        path = _owned(root / "receipts.sqlite3", root)
        for suffix in ("-journal", "-wal", "-shm"):
            _owned(Path(str(path) + suffix), root)
        db = sqlite3.connect(path, timeout=1.0)
        try:
            db.execute("PRAGMA synchronous=FULL")
            db.execute("CREATE TABLE IF NOT EXISTS receipts(id TEXT PRIMARY KEY, owner TEXT, critical INT, body BLOB)")
            return db
        except Exception:
            db.close()
            raise

    def owner(self):
        b = self.adapter.client.configuration.conversation_binding or {}
        return fingerprint([b.get("clientId"), b.get("conversationId")])

    def _write(self, identifier, critical, body):
        with _STORE_GATE, closing(self._db()) as db, db:
            db.execute("INSERT INTO receipts VALUES (?,?,?,?)", (identifier, self.owner(), critical, body))
            # Routine details cannot evict the recovery ring.
            db.execute("DELETE FROM receipts WHERE rowid IN (SELECT rowid FROM receipts WHERE critical=? "
                       "ORDER BY rowid DESC LIMIT -1 OFFSET ?)", (critical, MAX_ROWS))

    def save(self, name, args, value, *, critical):
        identifier = uuid.uuid4().hex
        record = {"tool": name, "result": value}
        if critical:
            record["recovery"] = recovery([args, value])
            record["arguments"] = args
            self._write(identifier, int(critical), self._pack(record))
        else:
            # A lookup immediately following a reply must work even when the
            # journal thread has not consumed this job. No disk I/O on this path.
            self.recent[identifier] = record
            if len(self.recent) > 8:
                self.recent.popitem(last=False)
            self.enqueue(lambda: self._write(identifier, 0, self._pack(record)))
        return identifier

    def _pack(self, record):
        record = sanitized(record, self.adapter.run_log.token())
        raw = json.dumps(record, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()
        packed = zlib.compress(raw, 1) if len(raw) <= MAX_DECODED else b""
        if not packed or len(packed) > MAX_RECORD:
            trimmed = {"tool": record["tool"], "truncated": True, "recovery": record.get("recovery", {}),
                       "resultHash": fingerprint(record["result"])}
            if "arguments" in record:
                trimmed["argumentsHash"] = fingerprint(record["arguments"])
            packed = zlib.compress(json.dumps(trimmed, ensure_ascii=False).encode())
            if len(packed) > MAX_RECORD:
                raise ValueError("Recovery evidence exceeds the bounded store")
        return packed

    def read(self, identifier):
        try:
            record = self.recent.get(identifier)
            if record is not None:
                packed = self._pack(record)
            else:
                with _STORE_GATE, closing(self._db()) as db:
                    row = db.execute("SELECT body FROM receipts WHERE id=? AND owner=?", (identifier, self.owner())).fetchone()
                if not row:
                    raise ValueError()
                packed = row[0]
            if len(packed) > MAX_RECORD:
                raise ValueError()
            decoder = zlib.decompressobj()
            body = decoder.decompress(packed, MAX_DECODED + 1)
            if len(body) > MAX_DECODED or not decoder.eof:
                raise ValueError()
            return json.loads(body)
        except (OSError, sqlite3.Error, ValueError, zlib.error, BridgeError):
            raise BridgeError("RECEIPT_UNAVAILABLE", "Missing, expired or mismatched receipt. Do not replay.") from None
