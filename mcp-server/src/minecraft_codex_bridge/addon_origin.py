"""Classify NEI evidence independently from an optional comparison with a saved base profile."""
from __future__ import annotations

from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import re
import zipfile

from . import packdata, packdata_inputs, packdata_updates
from .project_catalog import ADDON, _inside, current, profile


def identify(jar, selector, sha256):
    """Resolve the selected label to the Forge ID declared by a single additional JAR."""
    match = ADDON.fullmatch(selector)
    if not match:
        raise ValueError("Expected addon ID@version")
    name, version = match.groups()
    with zipfile.ZipFile(jar) as archive:
        record = archive.getinfo("mcmod.info")
        if record.file_size > 1024 * 1024:
            raise ValueError("Oversized addon metadata")
        mods = json.loads(archive.read(record).decode("utf-8-sig"))
    if isinstance(mods, dict):
        mods = mods.get("modList")
    if not isinstance(mods, list) or len(mods) != 1:
        raise ValueError("Expected one Forge addon in mcmod.info")
    mod_id = mods[0]["modid"]
    initials = "".join(c for c in mod_id if c.isupper())
    if not mod_id or name not in (mod_id, initials) or str(mods[0]["version"]) != version:
        raise ValueError("Selected addon ID or version differs from mcmod.info")
    return {"modId": mod_id, "name": mods[0].get("name") or mod_id, "version": version,
            "file": jar.name, "sha256": sha256}


def localized_names(jar, language):
    """Keep only unambiguous item-name keys in the captured language, never translated tooltips."""
    labels = defaultdict(set)
    with zipfile.ZipFile(jar) as archive:
        for entry in archive.infolist():
            if (entry.file_size > 4 * 1024 * 1024 or
                    not re.fullmatch(r"assets/[^/]+/lang/" + re.escape(language) + r"\.lang", entry.filename, re.I)):
                continue
            for line in archive.read(entry).decode("utf-8-sig", "replace").splitlines():
                key, _, value = line.partition("=")
                key = key.strip()
                value = re.sub("§.", "", value).strip()
                if key.endswith(".name") and not key.startswith(("#", "!")) and value:
                    labels[value].add(key)
    return {label: next(iter(keys)) for label, keys in labels.items() if len(keys) == 1}


def _classes(jar):
    with zipfile.ZipFile(jar) as archive:
        for entry in archive.namelist():
            if entry.endswith(".class") and not entry.startswith("META-INF/"):
                yield entry[:-6].replace("/", ".")


def unique_classes(instance, inputs, addon):
    """Drop shaded class names also present in other installed mod archives."""
    target = ".minecraft/mods/" + addon["file"]
    classes = set(_classes(instance / target))
    initial = len(classes)
    for name in inputs["datasets"]["nei"]["files"]:
        if name != target and name.startswith(".minecraft/mods/") and name.lower().endswith((".jar", ".zip")):
            classes.difference_update(_classes(instance / name))
    if not classes:
        raise ValueError("No distinguishable addon classes in the installed JAR")
    return classes, initial - len(classes)


def _callsite(frames, classes):
    for index, stack in enumerate(frames):
        for frame in stack:
            # Java 9+ may prefix a class loader and module before the binary class name.
            method = frame.partition("(")[0].rsplit("/", 1)[-1]
            if method.rpartition(".")[0] in classes:
                return {"frame": frame[:384], "traceIndex": index}
    return None


def _registry(item, mod_id):
    return item.partition(":")[0] == mod_id


def handler_hints(handlers, classes, addon):
    own = {row["key"] for row in handlers if row.get("class") in classes}
    displayed = {row["key"] for row in handlers if row.get("mod") in (addon["modId"], addon["name"])}
    machines = {}
    for handler in handlers:
        if handler["key"] in own or handler["key"] in displayed:
            for machine in handler.get("machines", []):
                machines.setdefault((machine["id"], machine.get("meta", 0)), handler["key"])
    return own, displayed, machines


def classify(kind, row, mod_id, classes, hints, labels):
    """No comparison input is available to this function. Display attribution alone is not a call site."""
    own_handlers, displayed, machines = hints
    if kind == "item":
        if _registry(row["id"], mod_id):
            return "addon", {"basis": "registry"}
        handler = machines.get((row["id"], row.get("meta", 0)))
        if handler:
            return "related", {"basis": "handler_machine", "handler": handler}
        name = re.sub("§.", "", row.get("name", "")).strip()
        if name in labels:
            return "related", {"basis": "localized_name", "key": labels[name]}
        return "unknown", {}
    if kind == "handler":
        if row["key"] in own_handlers:
            return "addon", {"basis": "handler_class", "class": row["class"]}
        if row["key"] in displayed:
            return "display", {"basis": "handler_display", "mod": row["mod"]}
        if any(_registry(machine.get("id", ""), mod_id) for machine in row.get("machines", [])):
            return "related", {"basis": "machine"}
        return "unknown", {}
    owner = row.get("recipeOwner") or {}
    display = [v["modId"] for v in owner.get("owners") or []]
    hit = _callsite(owner.get("registrationTraces") or [], classes)
    if hit:
        return "addon", {"basis": "registration_trace", **hit, "displayOwners": display}
    if mod_id in display:
        return "display", {"basis": "display_owner", "displayOwners": display}
    if row["h"] in own_handlers:
        return "related", {"basis": "handler_class"}
    if row["h"] in displayed:
        return "related", {"basis": "handler_display"}
    for direction, item, _ in packdata._ingredients(row):
        if _registry(item, mod_id):
            return "related", {"basis": "item_" + direction, "resource": item}
    return "unknown", {}


def _signature(kind, row, grids):
    # Registration diagnostics and handler timing are independent of the actual transformation.
    if kind == "recipe":
        row.pop("recipeOwner", None)
        # A fluid's registry key survives localization changes. Item labels can still distinguish NBT variants.
        for field in ("in", "out", "other", "fin", "fout"):
            for slot in row.get(field, []):
                for fluid in (slot, *slot.get("alternatives", [])):
                    if fluid.get("f"):
                        fluid.pop("name", None)
    normalized = packdata_updates._normalize(kind, row, grids)
    return hashlib.sha256(packdata_updates._json(normalized).encode()).digest()


def _base(root, identity, proof, info, compare):
    if not compare:
        return None, "disabled"
    folder = profile(root, identity["gtnh"])
    base = current(folder, {**identity, "addon": None})
    if not base:
        return None, "missing"
    record = packdata._read(base.parent / "manifest.json")
    if any(record["proof"].get(k) != proof.get(k) for k in ("archiveSha256", "omittedClientMods", "gregtech", "nei")):
        return None, "different_pack"
    raw = _inside(base.parent, "nei")
    base_info = packdata._read(raw / "meta.json")["nei"]
    if base_info.get("lang") != info.get("lang"):
        return None, "different_language"
    if proof["addon"]["modId"] in base_info["mods"]:
        raise ValueError("The selected addon is already active in the base profile")
    for name in ("handlers.json", "items.jsonl", "recipes.jsonl", "meta.json"):
        with _inside(raw, name).open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != record["sha256"]["nei/" + name]:
                raise ValueError("Stored base capture failed integrity verification")
    return raw, "compared"


def _grids(handlers):
    return {h["key"] for h in handlers if h.get("grid")}


def _base_rows(raw, kind):
    if kind == "handler":
        for row in packdata._read(raw / "handlers.json"):
            yield row["key"], row
    elif kind == "item":
        for row in packdata._rows(raw / "items.jsonl"):
            yield f"{row['id']}@{row.get('meta', 0)}", row
    else:
        for line, row in enumerate(packdata._rows(raw / "recipes.jsonl"), 1):
            yield line, row


def _without_label(kind, row):
    if kind != "item":
        return None
    return _signature(kind, {k: v for k, v in row.items() if k != "name"}, set())


def _compare(db, kind, raw, base_grids):
    if raw is None:
        return {}
    by_signature = Counter()
    by_ref = {}
    for ref, row in _base_rows(raw, kind):
        by_signature[_signature(kind, row, base_grids)] += 1
        if kind != "recipe":
            by_ref[ref] = _without_label(kind, row)
    db.execute("CREATE TEMP TABLE IF NOT EXISTS base_sig (sig BLOB PRIMARY KEY, n INTEGER) WITHOUT ROWID")
    db.execute("DELETE FROM base_sig")
    db.executemany("INSERT INTO base_sig VALUES(?,?)", by_signature.items())
    db.execute("CREATE TEMP TABLE IF NOT EXISTS base_ref (ref TEXT PRIMARY KEY, body BLOB) WITHOUT ROWID")
    db.execute("DELETE FROM base_ref")
    db.executemany("INSERT INTO base_ref VALUES(?,?)", by_ref.items())
    db.execute("DROP TABLE IF EXISTS temp.delta_counts")
    db.execute("""CREATE TEMP TABLE delta_counts AS
        SELECT a.sig, COUNT(*) AS n, COALESCE(b.n,0) AS original
        FROM work_origin a LEFT JOIN base_sig b USING(sig) GROUP BY a.sig""")
    db.execute("CREATE UNIQUE INDEX delta_sig ON delta_counts(sig)")
    # For identical copies there is no way to tell which occurrence replaced an earlier one.
    db.execute("""UPDATE work_origin AS a SET delta = CASE
        WHEN d.original=0 AND a.body IS NOT NULL AND EXISTS(
            SELECT 1 FROM base_ref b WHERE b.ref=a.ref AND b.body=a.body) THEN 'renamed'
        WHEN d.original=0 AND EXISTS(SELECT 1 FROM base_ref WHERE ref=a.ref) THEN 'changed'
        WHEN d.original=0 THEN 'added'
        WHEN d.original<d.n THEN 'ambiguous'
        ELSE 'matched' END FROM delta_counts d WHERE a.sig=d.sig""")
    retained = db.execute("SELECT COALESCE(SUM(MIN(n,original)),0) FROM delta_counts").fetchone()[0]
    count = db.execute("SELECT COUNT(*) FROM work_origin").fetchone()[0]
    return {"baseRows": sum(by_signature.values()), "matchedRows": retained,
            "extraOccurrences": count - retained, "missingOccurrences": sum(by_signature.values()) - retained}


def build(db, root, stage, identity, proof, info, classes, excluded, labels, compare=True):
    """Add a read-only side index. The original NEI rows and their IDs remain byte-for-byte reproducible."""
    mod_id = proof["addon"]["modId"]
    base, state = _base(root, identity, proof, info, compare)
    handlers = packdata._read(stage / "nei/handlers.json")
    hints = handler_hints(handlers, classes, proof["addon"])
    grids = _grids(handlers)
    base_grids = _grids(packdata._read(base / "handlers.json")) if base else set()
    report = {"format": 1, "addon": proof["addon"], "uniqueClasses": len(classes),
              "sharedClassesExcluded": excluded, "comparison": state,
              "baseSnapshot": base.parent.name if base else None, "counts": {}}
    db.execute("DROP TABLE IF EXISTS addon_origin")
    db.execute("""CREATE TABLE addon_origin(entry INTEGER PRIMARY KEY REFERENCES entries(id) ON DELETE CASCADE,
                  origin TEXT NOT NULL, delta TEXT NOT NULL, evidence TEXT NOT NULL)""")
    db.execute("""CREATE TEMP TABLE work_origin(entry INTEGER PRIMARY KEY, ref TEXT, sig BLOB, body BLOB, origin TEXT,
                  delta TEXT DEFAULT 'unchecked', evidence TEXT)""")
    for kind in ("handler", "item", "recipe"):
        db.execute("DELETE FROM work_origin")
        basis = Counter()
        trace_stats = Counter()

        def rows():
            cache = {}
            for entry, ref, payload in db.execute("SELECT id,ref,payload FROM entries WHERE kind=? ORDER BY id", (kind,)):
                if kind == "recipe":
                    payload = packdata.nei_folding.resolve(db, ref, payload, cache)
                row = json.loads(payload)
                origin, evidence = classify(kind, row, mod_id, classes, hints, labels)
                if evidence:
                    basis[evidence["basis"]] += 1
                if kind == "recipe" and "recipeOwner" in row:
                    owner = row["recipeOwner"]
                    trace_stats["gtRows"] += 1
                    if owner.get("owners"):
                        trace_stats["withOwner"] += 1
                    if owner.get("registrationTraces"):
                        trace_stats["withTrace"] += 1
                    if origin == "addon" and mod_id not in evidence["displayOwners"]:
                        trace_stats["traceWithoutMatchingDisplay"] += 1
                sig = _signature(kind, row, grids) if base else None
                body = _without_label(kind, row) if base else None
                yield entry, ref, sig, body, origin, packdata._json(evidence)

        db.executemany("INSERT INTO work_origin(entry,ref,sig,body,origin,evidence) VALUES(?,?,?,?,?,?)", rows())
        totals = _compare(db, kind, base, base_grids)
        db.execute("INSERT INTO addon_origin SELECT entry,origin,delta,evidence FROM work_origin")
        counts = defaultdict(dict)
        for origin, delta, n in db.execute("SELECT origin,delta,COUNT(*) FROM work_origin GROUP BY origin,delta"):
            counts[origin][delta] = n
        report["counts"][kind] = {"breakdown": dict(counts), "evidence": dict(basis), **totals, **trace_stats}
    db.execute("CREATE INDEX addon_evidence ON addon_origin(origin,entry)")
    db.execute("CREATE INDEX addon_difference ON addon_origin(delta,entry)")
    db.execute("CREATE TABLE IF NOT EXISTS addon_info(id INTEGER PRIMARY KEY, report TEXT NOT NULL)")
    # A portable list of references doubles as a review queue. Keep recipe bodies in their original file.
    listed = 0
    with (stage / "attribution.jsonl").open("x", encoding="utf-8", newline="\n") as stream:
        for kind, ref, title, handler, origin, delta, evidence in db.execute("""
            SELECT e.kind,e.ref,e.title,h.handler,a.origin,a.delta,a.evidence FROM addon_origin a
            JOIN entries e ON e.id=a.entry LEFT JOIN recipe_handlers h ON h.entry=a.entry
            WHERE a.origin!='unknown' OR a.delta IN ('added','changed','ambiguous') ORDER BY a.entry"""):
            record = {"kind": kind, "id": ref, "title": title, "origin": origin, "delta": delta}
            if handler is not None:
                record.update(handler=handler, line=int(ref.partition("-")[0]))
            if evidence != "{}":
                record["evidence"] = json.loads(evidence)
            stream.write(packdata._json(record) + "\n")
            listed += 1
    report["reviewRows"] = listed
    db.execute("INSERT OR REPLACE INTO addon_info VALUES(1,?)", (packdata._json(report),))
    packdata_inputs._write_json(stage / "attribution.json", report)
    return report
