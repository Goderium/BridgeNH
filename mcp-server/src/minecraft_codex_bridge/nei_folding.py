"""Reversible NEI browse groups. Group handles never replace a recipe identity or a planner edge."""
from __future__ import annotations

from collections import Counter
import hashlib
import json
import re
import struct
import zlib

from .bridge import BridgeError

VERSION = 1
BLOCK_SIZE = 256 * 1024
# Binary locators are unambiguous even if an exporter adds new JSON fields.
LOCATOR = struct.Struct(">QII")
MAX_BYTES = 4 * 1024 * 1024
PREFIX = "codechicken.nei.recipe."
FURNACES = (PREFIX + "FurnaceRecipeHandler", "ganymedes01.etfuturum.compat.nei.BlastFurnaceRecipeHandler")
FUEL = PREFIX + "FuelRecipeHandler"
DISPLAY = {PREFIX + "InformationHandler", "com.rwtema.extrautils.nei.InfoHandler",
           "vazkii.botania.client.integration.nei.recipe.RecipeHandlerLexicaBotania", FUEL}
HANDLERS = {
    "gt.recipe.category.tic_bolt_molding": "tool_molding",
    "gt.recipe.category.tic_part_extruding": "tool_extruding",
    "tconstruct.plugins.nei.RecipeHandlerToolMaterials": "tool_materials",
    "appeng.integration.modules.NEIHelpers.NEIFacadeRecipeHandler": "facades",
    "gt.recipe.industrialchisel": "chisel",
    "team.chisel.compat.nei.RecipeHandlerChisel": "chisel",
    "com.rwtema.extrautils.nei.FMPMicroBlocksHandler": "microblocks",
    "com.rwtema.extrautils.nei.MicroBlocksHandler": "microblocks",
    PREFIX + "RepairRecipeHandler": "repair",
    PREFIX + "FireworkRecipeHandler": "fireworks",
    "net.bdew.gendustry.nei.SamplerHandler": "gene_sampling",
    "net.bdew.gendustry.nei.ExtractorHandler": "gene_extraction",
    "com.gtnewhorizons.aspectrecipeindex.nei.arcaneworkbench.WandRecipeHandler": "wand",
    "dev.rndmorris.salisarcana.common.compat.nei.WandCoreSubstitutionHandler": "wand",
    "dev.rndmorris.salisarcana.common.compat.nei.WandCapSubstitutionHandler": "wand",
    **{h: "reference" for h in DISPLAY}, FUEL: "fuel",
}


def _key(row):
    """Return a display family and its grouping key. Unknown or mixed handlers fail open to real rows."""
    h = row["h"]
    inputs, outputs = row.get("in", []), row.get("out", [])
    first = inputs[0] if inputs else {}
    target = outputs[0] if len(outputs) == 1 else {}
    item = target.get("id", "")
    if h in HANDLERS:
        family = HANDLERS[h]
        if family in ("gene_sampling", "gene_extraction"):
            return family, (h, first.get("id"))
        return family, (h,)
    if h.startswith("gt.recipe.category.") and h.endswith("_recycling"):
        parts = h == "gt.recipe.category.alloy_smelter_recycling" and any(
            s.get("id", "").startswith("TGregworks:tGregToolPart") for s in inputs)
        return ("tool_recycling" if parts else "recycling"), (h,)
    if h == PREFIX + "ShapedRecipeHandler" and len(inputs) == 2 and item.startswith("Ztones:tile."):
        if {s.get("id") for s in inputs} == {"Ztones:ofanix", item}:
            return "block_style", (h, item)
    if h in (PREFIX + "ShapedRecipeHandler", PREFIX + "ShapelessRecipeHandler", "gt.recipe.assembler"):
        if item in ("gregtech:gt.metatool.01", "gregtech:gt.detrav.metatool.01"):
            return "gt_tool", (h, item, target.get("meta", 0))
    if h in ("gt.recipe.hammer", "gt.recipe.macerator") and len(inputs) == 1 and re.fullmatch(
            r"gregtech:gt\.blockores\d*", first.get("id", "")):
        # Keep chance, power, time, handler, slot order and all non-identity input conditions.
        body = {k: v for k, v in row.items() if k != "recipeOwner"}
        body["in"] = [{k: v for k, v in first.items() if k not in ("id", "meta")}]
        return "ore_variant", (body,)
    if h in FURNACES:
        # The two pages rotate an example fuel. Pair across devices only, preserving multiplicity.
        return "smelting", ({k: v for k, v in row.items() if k not in ("h", "other", "recipeOwner")},)
    return None


def resolve(db, ref, payload, cache=None, schema="main"):
    """Resolve one original record. A cache belongs to a single transaction and one database."""
    if isinstance(payload, str):
        return payload
    try:
        block, offset, length = LOCATOR.unpack(payload)
        if cache is not None and block in cache:
            data = cache[block]
        else:
            packed = db.execute(f"SELECT body FROM {schema}.nei_blocks WHERE id=?", (block,)).fetchone()
            if not packed:
                raise ValueError("Missing recipe block")
            decoder = zlib.decompressobj()
            data = decoder.decompress(packed[0], MAX_BYTES + 1)
            if len(data) > MAX_BYTES or not decoder.eof or decoder.unused_data:
                raise ValueError("Invalid recipe block")
            if cache is not None:
                cache.clear()
                cache[block] = data
        raw = data[offset:offset + length]
        if len(raw) != length or ref.partition("-")[2] != hashlib.sha256(raw).hexdigest()[:20]:
            raise ValueError("Recipe identity changed")
        return raw.decode("utf-8")
    except (TypeError, ValueError, struct.error, zlib.error) as exc:
        raise BridgeError("PACKDATA_INVALID", "Invalid folded recipe. Rebuild the index from the original export.") from exc


def _tables(db):
    # Do not use executescript here: the caller owns the publication transaction.
    for name in ("nei_members", "nei_groups", "nei_blocks"):
        db.execute(f"DROP TABLE IF EXISTS main.{name}")
    db.execute("""CREATE TABLE nei_groups(first_id INTEGER PRIMARY KEY REFERENCES entries(id) ON DELETE CASCADE,
                token TEXT UNIQUE NOT NULL, family TEXT NOT NULL, label TEXT NOT NULL, n INTEGER NOT NULL)""")
    db.execute("""CREATE TABLE nei_members(entry INTEGER PRIMARY KEY REFERENCES entries(id) ON DELETE CASCADE,
                first_id INTEGER NOT NULL)""")
    db.execute("""CREATE TABLE nei_blocks(id INTEGER PRIMARY KEY REFERENCES entries(id) ON DELETE CASCADE,
                body BLOB NOT NULL)""")


def build(db, revision):
    """Index once on import or offline migration. Source files and stable references are unchanged."""
    _tables(db)
    groups, members, pairs = {}, [], Counter()
    families = Counter()
    raw_count = 0
    for entry, payload in db.execute("SELECT id,payload FROM entries WHERE kind='recipe' ORDER BY id"):
        row = json.loads(payload)
        raw_count += 1
        result = _key(row)
        if not result:
            continue
        family, identity = result
        key = json.dumps([family, identity], sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        if family == "smelting":
            pairs[row["h"], key] += 1
            key += "#" + str(pairs[row["h"], key])
        if key not in groups:
            label = ""
            if family in ("gt_tool", "gene_sampling", "gene_extraction", "block_style"):
                label = "@".join(map(str, identity[1:]))[:160]
            elif family in ("ore_variant", "smelting") and row.get("out"):
                product = row["out"][0]
                label = (product.get("id", "") + "@" + str(product.get("meta", 0)))[:160]
            token = hashlib.sha256((revision + key).encode()).hexdigest()[:32]
            groups[key] = [entry, token, family, label, 0]
        group = groups[key]
        group[4] += 1
        members.append((entry, group[0]))
    # Singletons remain unmodified and can be opened by ID without an extra selection.
    many = {v[0]: v for v in groups.values() if v[4] > 1}
    db.executemany("INSERT INTO nei_groups VALUES(?,?,?,?,?)", many.values())
    db.executemany("INSERT INTO nei_members VALUES(?,?)", (v for v in members if v[1] in many))
    db.execute("CREATE INDEX nei_group_members ON nei_members(first_id,entry)")
    for _, _, family, _, n in many.values():
        families[family] += n

    block = bytearray()
    pending = []
    raw_bytes = packed_bytes = 0

    def flush():
        if not pending:
            return 0
        packed = zlib.compress(block, 4)
        db.execute("INSERT INTO nei_blocks VALUES(?,?)", (pending[0][1], packed))
        db.executemany("UPDATE entries SET payload=? WHERE id=?", pending)
        pending.clear()
        block.clear()
        return len(packed)

    # Walk a separate table while replacing payloads. Keep only one bounded block in memory.
    for entry, ref, payload in db.execute("""SELECT m.entry,e.ref,e.payload FROM nei_members m
            JOIN entries e ON e.id=m.entry ORDER BY m.entry"""):
        raw = payload.encode()
        if len(raw) > MAX_BYTES or ref.partition("-")[2] != hashlib.sha256(raw).hexdigest()[:20]:
            raise ValueError("Cannot pack a recipe with an invalid identity")
        if len(block) + len(raw) > BLOCK_SIZE:
            packed_bytes += flush()
        pending.append((LOCATOR.pack(pending[0][1] if pending else entry, len(block), len(raw)), entry))
        block.extend(raw)
        raw_bytes += len(raw)
    packed_bytes += flush()
    count = sum(families.values())
    return {"version": VERSION, "groups": len(many), "members": count, "visible": raw_count - count + len(many),
            "rawBytes": raw_bytes, "packedBytes": packed_bytes + LOCATOR.size * count, "families": dict(families)}


def term_filter(db, query, cond, params):
    """Resolve localized handler text once. Avoid scanning every recipe body over network storage."""
    term = query.casefold()
    if re.fullmatch(r"\d+-[a-f0-9]{20}", term):
        cond.append("e.ref=?")
        params.append(term)
    elif re.fullmatch(r"[0-9]+-[a-f0-9]*", term):
        # An ID prefix may match individual members, including non-representatives.
        cond.append("e.ref GLOB ?")
        params.append(term + "*")
    else:
        keys = [key for key, title in db.execute("SELECT ref,title FROM entries WHERE kind='handler'")
                if term in (title + " " + key).casefold()]
        if keys:
            marks = ",".join("?" for _ in keys)
            cond.append(f"e.id IN (SELECT entry FROM recipe_handlers WHERE handler IN ({marks}))")
            params.extend(keys)
        else:
            cond.append("0")


def browse(db, args, stamp, cond, params):
    """Apply grouping before pagination. Narrow queries always return ordinary recipe IDs."""
    indexed = stamp.get("neiFolding", {}).get("version") == VERSION
    if token := args.get("groupId"):
        if not indexed:
            raise BridgeError("PACKDATA_REINDEX_REQUIRED", "Rebuild this NEI index before opening groups.")
        group = db.execute("SELECT first_id FROM nei_groups WHERE token=?", (token,)).fetchone()
        if not group:
            raise BridgeError("PACKDATA_CHANGED", "Unknown group in this snapshot. Repeat the recipe search.")
        cond.append("e.id IN (SELECT entry FROM nei_members WHERE first_id=?)")
        params.append(group[0])
        return False
    if (not indexed or args.get("expand") or args.get("resource") or "origin" in args or "delta" in args
            or args.get("handler") in FURNACES or re.fullmatch(r"[0-9]+-[a-fA-F0-9]*", args.get("query", ""))):
        return False
    # A handler-name filter may match only one member of a cross-device pair.
    if args.get("query") and not args.get("handler"):
        cond.append("NOT EXISTS (SELECT 1 FROM nei_members m JOIN nei_groups g ON g.first_id=m.first_id "
                    "WHERE m.entry=e.id AND m.first_id<>m.entry AND g.family<>'smelting')")
    else:
        cond.append("NOT EXISTS (SELECT 1 FROM nei_members m WHERE m.entry=e.id AND m.first_id<>m.entry)")
    return True


def upstream(db, ref, recipe):
    """One concrete folded producer per input, with bounded fan-out. Never recursively expand loops."""
    if recipe["h"] in DISPLAY:
        return []
    inputs = {}
    for slot in recipe.get("in", []):
        if "id" in slot:
            inputs[slot["id"], slot.get("meta", 0)] = None
        for key, meta, *_ in slot.get("any", [])[:2]:
            inputs[key, meta] = None
    for slot in recipe.get("fin", []):
        for fluid in [slot, *slot.get("alternatives", [])[:2]]:
            if "f" in fluid:
                inputs["fluid:" + fluid["f"], -1] = None
    links = []
    for resource, meta in list(inputs)[:12]:
        if meta == 32767:
            continue
        row = db.execute("""SELECT e.ref,e.payload,g.family FROM ingredients i
                JOIN nei_members m ON m.entry=i.entry JOIN nei_groups g ON g.first_id=m.first_id
                JOIN entries e ON e.id=m.entry
                WHERE i.resource=? AND i.direction='output' AND i.meta=? AND e.ref<>?
                AND g.family NOT IN ('reference','fuel','recycling','tool_recycling','repair','block_style','chisel')
                ORDER BY i.entry LIMIT 1""", (resource, meta, ref)).fetchone()
        if row:
            link = {"resource": resource, "id": row[0], "family": row[2]}
            if meta >= 0:
                link["metadata"] = meta
            producer = json.loads(resolve(db, row[0], row[1]))
            producer.pop("recipeOwner", None)
            if len(json.dumps(producer, ensure_ascii=False, separators=(",", ":")).encode()) <= 1024:
                link["formula"] = producer
            links.append(link)
            if len(links) == 3:
                break
    return links
