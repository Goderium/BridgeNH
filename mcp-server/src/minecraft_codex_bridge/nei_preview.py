"""Offline NEI recipe previews. Pair observed formulas, never whole machine pools."""
from __future__ import annotations

from collections import Counter, defaultdict, deque
import hashlib
import json

from . import nei_folding
from .bridge import BridgeError

VERSION = 1
DISPLAY = "NotEnoughItems:neiFluidDisplay"
CIRCUIT = "gregtech:gt.integrated_circuit"
# Only these counterparts are eligible. A pair still requires identical processing conditions.
PAIRS = {
    "gt.recipe.chemicalreactor": "gt.recipe.largechemicalreactor",
    "gt.recipe.mixer": "gt.recipe.multimixer",
    "gt.recipe.centrifuge": "gt.recipe.multicentrifuge",
    "gt.recipe.electrolyzer": "gt.recipe.multielectro",
    "gt.recipe.chemicaldehydrator": "gt.recipe.multidehydrator",
}
LARGE = {v: k for k, v in PAIRS.items()}


def _selector(s):
    return s.get("id") == CIRCUIT and s.get("n") == 0 and type(s.get("meta")) is int


def _signature(row):
    # Preserve order, quantity, alternatives, chances, special conditions and all unknown fields.
    if row.get("fake") or any(s.get("more") for k in ("in", "out", "fin", "fout") for s in row.get(k, [])):
        return None
    body = {k: v for k, v in row.items() if k not in ("h", "recipeOwner")}
    return hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).digest()


def build(db):
    """Build small lookup tables inside the import transaction. IDs and graph edges remain untouched."""
    db.execute("DROP TABLE IF EXISTS main.nei_variants")
    db.execute("DROP TABLE IF EXISTS main.nei_fluids")
    db.execute("""CREATE TABLE nei_variants(entry INTEGER PRIMARY KEY REFERENCES entries(id) ON DELETE CASCADE,
                peer INTEGER, circuit INTEGER, ingredients INTEGER NOT NULL, flexible INTEGER NOT NULL)""")
    db.execute("""CREATE TABLE nei_fluids(name TEXT COLLATE NOCASE, resource TEXT NOT NULL,
                PRIMARY KEY(name,resource)) WITHOUT ROWID""")
    db.execute("CREATE INDEX IF NOT EXISTS nei_item_names ON entries(title COLLATE NOCASE) WHERE kind='item'")
    names, cache, pending = set(), {}, defaultdict(deque)
    matches, counts, pairs = [], Counter(), Counter()

    def variants():
        for entry, ref, payload in db.execute("SELECT id,ref,payload FROM entries WHERE kind='recipe' ORDER BY id"):
            row = json.loads(nei_folding.resolve(db, ref, payload, cache))
            h = row["h"]
            for k in ("fin", "fout"):
                for fluid in row.get(k, []):
                    for variant in (fluid, *fluid.get("alternatives", [])):
                        if variant.get("f") and variant.get("name"):
                            names.add((variant["name"], "fluid:" + variant["f"]))
            if h in PAIRS or h in LARGE:
                counts[h] += 1
                sig = _signature(row)
                if sig is not None:
                    other = PAIRS.get(h) or LARGE[h]
                    if waiting := pending.get((other, sig)):
                        peer = waiting.popleft()
                        matches.extend(((peer, entry), (entry, peer)))
                        pairs[LARGE.get(h, h)] += 1
                    else:
                        pending[h, sig].append(entry)
            selectors = [s["meta"] for s in row.get("in", []) if _selector(s)]
            inputs = len(row.get("in", [])) + len(row.get("fin", [])) - len(selectors)
            flexible = any(s.get("ore") or s.get("any") or s.get("alternatives") or s.get("meta") == 32767
                           for k in ("in", "out", "fin", "fout") for s in row.get(k, []))
            yield entry, None, selectors[0] if len(selectors) == 1 else None, inputs, int(flexible)

    db.executemany("INSERT INTO nei_variants VALUES(?,?,?,?,?)", variants())
    db.executemany("UPDATE nei_variants SET peer=? WHERE entry=?", matches)
    db.executemany("INSERT OR IGNORE INTO nei_fluids VALUES(?,?)", sorted(names))
    return {"version": VERSION, "fluidNames": db.execute("SELECT COUNT(*) FROM nei_fluids").fetchone()[0],
            "pools": {small: {"large": big, "paired": pairs[small], "smallOnly": counts[small] - pairs[small],
                              "largeOnly": counts[big] - pairs[small]}
                      for small, big in PAIRS.items() if counts[small] or counts[big]}}


def indexed(stamp):
    return stamp.get("neiPreview", {}).get("version") == VERSION

def _key(resource, meta):
    return resource if meta is None else f"{resource}@{meta}"


def _split(term):
    resource, sep, meta = term.rpartition("@")
    if sep and meta.isascii() and meta.isdigit() and resource and not term.startswith(("ore:", "fluid:")):
        if int(meta) > 65535:
            raise BridgeError("INVALID_ARGUMENTS", "Item metadata must be between 0 and 65535.")
        return resource, int(meta)
    return term, None


def resolve(db, term, meta=None):
    """Prefer explicit registry keys. Resolve display stacks only through exported fluid names."""
    resource, embedded = _split(term)
    if embedded is not None and meta is not None and embedded != meta:
        raise BridgeError("INVALID_ARGUMENTS", "Conflicting metadata in resource and metadata.")
    if embedded is not None:
        meta = embedded
    display = resource == DISPLAY and meta is not None
    if display:
        row = db.execute("SELECT title FROM entries WHERE kind='item' AND ref=?", (_key(resource, meta),)).fetchone()
        if not row:
            return resource, meta
        name = row[0]
    elif ":" in resource or meta is not None:
        return resource, meta
    else:
        name = resource
        if db.execute("SELECT 1 FROM ingredients WHERE resource=? LIMIT 1", (name,)).fetchone():
            return name, None
        if db.execute("SELECT 1 FROM ingredients WHERE resource=? LIMIT 1", ("fluid:" + name,)).fetchone():
            return "fluid:" + name, None
    keys = {r[0] for r in db.execute("SELECT resource FROM nei_fluids WHERE name=? COLLATE NOCASE LIMIT 12", (name,))}
    if not display:
        keys.update(r[0] for r in db.execute("""SELECT ref FROM entries WHERE kind='item'
                     AND title=? COLLATE NOCASE AND ref NOT LIKE 'NotEnoughItems:neiFluidDisplay@%'
                     ORDER BY id LIMIT 12""", (name,)))
    if len(keys) > 1:
        options = sorted(keys)[:8]
        raise BridgeError("PACKDATA_AMBIGUOUS", "Select an exact resource key from " + ", ".join(options),
                          candidates=options)
    return _split(keys.pop()) if keys else (resource, meta)


def normalize(db, args):
    if not args.get("resource"):
        return args
    resource, meta = resolve(db, args["resource"], args.get("metadata"))
    result = {**args, "resource": resource}
    if meta is None:
        result.pop("metadata", None)
    else:
        result["metadata"] = meta
    return result


def ingredient_sql(resource, direction, meta, params, *, ore_members=True):
    clause = ["resource=?"]
    params.append(resource)
    if direction:
        clause.append("direction=?")
        params.append(direction)
    if meta is not None:
        clause.append("meta IN (?,32767)")
        params.append(meta)
    selected = "SELECT entry FROM ingredients WHERE " + " AND ".join(clause)
    if ore_members and direction in (None, "input") and not resource.startswith(("ore:", "fluid:")):
        membership = "SELECT ore FROM item_ores WHERE resource=?"
        params.append(resource)
        if meta is not None:
            membership += " AND meta IN (?,32767)"
            params.append(meta)
        selected += f" UNION SELECT entry FROM ingredients WHERE direction='input' AND resource IN ({membership})"
    return selected


def _matches(slot, target, ores):
    key, meta = target
    if key.startswith("fluid:"):
        return any(s.get("f") == key[6:] for s in (slot, *slot.get("alternatives", [])))
    if ore := slot.get("ore"):
        if "ore:" + ore == key or "ore:" + ore in ores.get(target, ()):
            return True
    if slot.get("id") == key and (meta is None or slot.get("meta") in (meta, 32767)):
        return True
    return any(k == key and (meta is None or m in (meta, 32767)) for k, m in slot.get("any", []))


def _distinct(slots, targets, ores):
    """An interchangeable input may match many terms, but only occupies one slot."""
    assigned = {}

    def place(index, seen):
        for j, slot in enumerate(slots):
            if j in seen or not _matches(slot, targets[index], ores):
                continue
            seen.add(j)
            if j not in assigned or place(assigned[j], seen):
                assigned[j] = index
                return True
        return False

    return all(place(i, set()) for i in range(len(targets)))


def _summarize(db, row, names):
    """Slots use [resource, amount, name?, chance?, repetitions?]. Never sum chance outputs."""
    result = {k: row[k] for k in ("eut", "ticks", "special", "fake") if k in row}
    if row.keys() - {"h", "in", "out", "fin", "fout", "eut", "ticks", "special", "fake", "recipeOwner"}:
        result["detailsRequired"] = True
    for field, side in (("inputs", "in"), ("outputs", "out")):
        slots = []
        for slot in [*row.get(side, []), *row.get("f" + side, [])]:
            if side == "in" and _selector(slot) and "circuit" not in result:
                result["circuit"] = slot["meta"]
                continue
            if len(slots) >= 12:
                result["detailsRequired"] = True
                break
            if "f" in slot:
                key, count = "fluid:" + slot["f"], slot.get("mb")
            elif "id" in slot:
                key, count = _key(slot["id"], slot.get("meta")), slot.get("n")
            elif "ore" in slot:
                key, count = "ore:" + slot["ore"], slot.get("n")
            else:
                key, count = None, slot.get("n")
            name = slot.get("name")
            if not name and key and "id" in slot:
                if key not in names:
                    item = db.execute("SELECT title FROM entries WHERE kind='item' AND ref=?", (key,)).fetchone()
                    names[key] = item[0] if item and item[0] != key else None
                name = names[key]
            values = [key, count]
            if name or "chance" in slot:
                values.append(name)
            if "chance" in slot:
                values.append(slot["chance"])
            if not key or slot.keys() - {"id", "meta", "n", "f", "name", "mb", "chance", "ore"}:
                result["detailsRequired"] = True
            if (side == "out" and len(values) == 4 and slots and values == slots[-1][:4]
                    and not result.get("detailsRequired")):
                if len(slots[-1]) == 4:
                    slots[-1].append(1)
                slots[-1][4] += 1
            else:
                slots.append(values)
        result[field] = slots
    return result


def preference(args, params):
    preferred, other = (PAIRS, LARGE) if args.get("prefer") == "small" else (LARGE, PAIRS)
    marks = ",".join("?" for _ in preferred)
    params.extend((*preferred, *other))
    return f"CASE WHEN h.handler IN ({marks}) THEN 0 WHEN h.handler IN ({marks}) THEN 2 ELSE 1 END"


def _candidates(db, args, filters):
    where, params = [], []
    for direction, targets in filters.items():
        for key, meta in targets:
            selected = ingredient_sql(key, direction, meta, params)
            where.append("h.entry IN (" + selected + ")")
    if args.get("ids"):
        marks = ",".join("?" for _ in args["ids"])
        where.append(f"h.entry IN (SELECT id FROM entries WHERE kind='recipe' AND ref IN ({marks}))")
        params.extend(args["ids"])
    if args.get("handler"):
        where.append("h.handler=?")
        params.append(args["handler"])
    elif not args.get("ids"):
        marks = ",".join("?" for _ in nei_folding.DISPLAY)
        where.append(f"h.handler NOT IN ({marks})")
        params.extend(sorted(nei_folding.DISPLAY))
    if args.get("exactInputs"):
        where.append("v.ingredients=?")
        params.append(len(filters["input"]))
    if "circuit" in args:
        where.append("v.circuit=?")
        params.append(args["circuit"])
    for key in ("origin", "delta"):
        if key in args:
            where.append(f"h.entry IN (SELECT entry FROM addon_origin WHERE {key}=?)")
            params.append(args[key])
    # Sort only lightweight index rows. Read actual payloads for the selected page.
    sql = """SELECT h.entry, v.peer, v.flexible FROM recipe_handlers h
             JOIN nei_variants v ON v.entry=h.entry WHERE """ + " AND ".join(where)
    sql += " ORDER BY " + preference(args, params) + ", v.ingredients, h.entry"
    return db.execute(sql, params).fetchall()


def _independent(db, row, filters, ores):
    for direction, targets in filters.items():
        if len(targets) < 2:
            continue
        side = "in" if direction == "input" else "out"
        slots = [*row.get(side, []), *row.get("f" + side, [])]
        if direction == "input" and any(s.get("ore") for s in slots):
            for target in targets:
                if target not in ores:
                    key, meta = target
                    ores[target] = {r[0] for r in db.execute("""SELECT ore FROM item_ores
                        WHERE resource=? AND (? IS NULL OR meta IN (?,32767))""", (key, meta, meta))}
        if not _distinct(slots, targets, ores if direction == "input" else {}):
            return False
    return True


def preview(db, args, base, attributed):
    filters = {direction: [resolve(db, value) for value in args.get(direction + "s", [])]
               for direction in ("input", "output")}
    if not (any(filters.values()) or args.get("ids")):
        raise BridgeError("INVALID_ARGUMENTS", "Preview needs inputs, outputs or recipe IDs.")
    hits = _candidates(db, args, filters)
    # Both members must have survived every filter, including profile, provenance and explicit IDs.
    paired = {entry for entry, peer, _ in hits if peer is not None} if not args.get("expand") else set()
    offset, limit = args.get("offset", 0), args.get("limit", 12)
    names, cache, ores, seen, results = {}, {}, {}, set(), []
    skipped = used = 0
    multiple = any(len(targets) > 1 for targets in filters.values())
    overlap = any(len({k for k, m in targets}) < len(targets) for targets in filters.values())

    def fetch(entry):
        stored = db.execute("""SELECT e.ref,e.title,e.payload,h.handler FROM entries e
            JOIN recipe_handlers h ON h.entry=e.id WHERE e.id=?""", (entry,)).fetchone()
        card = {"id": stored[0], "handler": stored[3], "machine": stored[1]}
        if attributed:
            origin, delta = db.execute("SELECT origin,delta FROM addon_origin WHERE entry=?", (entry,)).fetchone()
            card.update(origin=origin, delta=delta)
        return card, stored[2]

    for entry, peer, flexible in hits:
        if entry in seen:
            continue
        if peer in paired:
            seen.add(peer)
        # Ordinary exact keys denote distinct slots. Interchangeable alternatives need a slot check.
        verify = multiple and (flexible or overlap)
        if not verify and skipped < offset:
            skipped += 1
            continue
        if len(results) >= limit and not verify:
            break
        card, payload = fetch(entry)
        row = json.loads(nei_folding.resolve(db, card["id"], payload, cache))
        if verify and not _independent(db, row, filters, ores):
            continue
        if skipped < offset:
            skipped += 1
            continue
        if len(results) >= limit:
            break
        if peer in paired:
            card["also"] = [fetch(peer)[0]]
        formula = _summarize(db, row, names)
        size = len(json.dumps(formula, ensure_ascii=False).encode())
        if size > 6000:
            card["detailsRequired"] = True
        else:
            card.update(formula)
        used += len(json.dumps(card, ensure_ascii=False).encode())
        if used > 24000 and results:
            break
        results.append(card)
    else:
        return {**base, "preview": True, "results": results, "offset": offset, "nextOffset": None}
    return {**base, "preview": True, "results": results, "offset": offset, "nextOffset": offset + len(results)}
