"""Loss-aware NEI pages. Offsets refer to the first original row not delivered."""
from __future__ import annotations


def pick(value, fields):
    return {k: value[k] for k in fields.split() if k in value}


def stack(row, fields):
    item = row.get("stack") or row.get("item") or row
    result = pick(item, fields)
    if "displayName" in fields and not str(result.get("displayName") or "").strip():
        result["displayName"] = row.get("displayName") or result.get("registryName") or "?"
        result["nameUnavailable"] = True
    if item.get("hasTag"):
        result["hasTag"] = True
    return result


def recipe(row):
    gt = row.get("gregTech") or {}
    result = {**pick(row, "recipeIndex"), **pick(gt, "rawEUt rawDurationTicks enabled")}
    for side in ("inputs", "outputs"):
        group = (gt.get("items") or {}).get(side) or {}
        entries = group.get("entries") or row.get(side) or []
        result[side] = [{**stack(e, "registryName metadata count displayName"),
                         **pick(e, "chance alternativesTotal")} for e in entries[:6]]
        if len(entries) > 6 or group.get("truncated") or row.get("positionsTruncated"):
            result["truncated"] = True
        fluids = (gt.get("fluids") or {}).get(side) or {}
        liquid = fluids.get("entries") or []
        if liquid:
            result["fluid" + side.title()] = [pick(v.get("stack") or v, "fluid fluidName name amount displayName hasTag")
                                               for v in liquid[:3]]
            if len(liquid) > 3 or fluids.get("truncated"):
                result["truncated"] = True
    return result


def panel_row(row):
    if row.get("empty"):
        return pick(row, "empty slotIndex")
    return {**pick(row, "itemIndex neiItemId"), **stack(row, "registryName metadata displayName")}


def handler_row(row):
    entry = pick(row, "handlerIndex name")
    entry["machine"] = (row.get("handlerInfo") or {}).get("getHandlerName") or row.get("id")
    return entry


def page(value):
    section = value.get("section")
    body = value.get("data") or value
    key, convert = {"handlers": ("handlers", handler_row), "panel": ("entries", panel_row),
                    "recipes": ("recipes", recipe), "recipe": ("recipes", recipe)}[section]
    source = body.get(key)
    if not isinstance(source, list):
        return None
    card = pick(value, "section screenId contextToken status offset total nextOffset hasMore complete")
    card.update(pick(body, "handlerIndex scope"))
    if section == "recipe":
        if source:
            card["recipe"] = recipe(source[0])
        return card
    card[key] = [convert(v) for v in source[:12]]
    card["omitted"] = len(source) - len(card[key])
    if card["omitted"]:
        resume(card, key)
    return card


def resume(card, key):
    card.update(nextOffset=card.get("offset", 0) + len(card[key]), hasMore=True, complete=False)


def fit(output, size):
    """Trim complete rows first. Never split an identifier or advance past an unseen row."""
    card = output["data"]
    for key in ("handlers", "entries", "recipes", "candidates", "itemCandidates"):
        rows = card.get(key)
        if not isinstance(rows, list):
            continue
        while len(rows) > 1 and size(output) > 1024:
            rows.pop()
            card["omitted"] = card.get("omitted", 0) + 1
            if key in ("handlers", "entries", "recipes"):
                resume(card, key)
    if size(output) <= 1024:
        return
    if "recipe" in card or "candidates" in card:
        # Product or query identity remains available in the underlying receipt.
        card.pop("handler", None)
        if "recipe" in card:
            card.pop("resolvedItem", None)
        for key in ("queued", "completedSteps", "phase"):
            if size(output) > 1024:
                card.pop(key, None)
    recipes = card.get("recipes") or ([card["recipe"]] if "recipe" in card else [])
    for row in recipes:
        for side in ("inputs", "outputs"):
            for item in row.get(side, []):
                if size(output) <= 1024:
                    return
                if item.get("chance") == 10000:
                    item.pop("chance")
                if item.get("alternativesTotal") == 1:
                    item.pop("alternativesTotal")
        for side in ("inputs", "outputs", "fluidInputs", "fluidOutputs"):
            group = row.get(side, [])
            while len(group) > 1 and size(output) > 1024:
                group.pop()
                row["truncated"] = True
        for side in ("inputs", "outputs", "fluidInputs", "fluidOutputs"):
            for item in row.get(side, []):
                if size(output) <= 1024:
                    return
                if len(item.get("displayName", "")) > 30:
                    item["displayName"] = item["displayName"][:29] + "…"
                    row["truncated"] = True
    if size(output) > 1024:
        # Oversize single entry: require the full receipt at the same offset.
        for key in ("entries", "handlers", "recipes", "itemCandidates", "candidates"):
            if card.get(key):
                card["omitted"] += len(card[key])
                card[key] = []
                if key in ("entries", "handlers", "recipes"):
                    resume(card, key)
        card["detailsRequired"] = True
