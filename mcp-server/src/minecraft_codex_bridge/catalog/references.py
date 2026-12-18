"""Offline execution database queries against a bound instance."""
from .common import ToolSpec, integer, obj

PACK_DATASETS = ["quests", "guide", "nei", "recex"]
PACK_KINDS = ["chapter", "quest", "guide", "recipe", "handler", "item", "structure", "carving", "block", "tooltip", "registry_recipe"]
PACK_REVISION = {"type": "string", "pattern": "^[0-9a-f]{64}$"}
PACK_TERM = {"type": "string", "minLength": 1, "maxLength": 256}
PACK_PAGE = {"offset": integer(0, 10000000), "limit": integer(1, 32)}
PROJECT_ID = {"type": "string", "pattern": "^[a-f0-9]{32}$", "maxLength": 32}
GTNH = {"type": "string", "pattern": r"^[0-9]+(?:\.[0-9]+){2,3}(?:[-.][a-zA-Z0-9_-]+)?$", "maxLength": 48}
ADDON = {"type": "string", "pattern": "^[A-Za-z0-9_-]+@[A-Za-z0-9_+.-]+$", "maxLength": 96}
PROJECT = {"projectId": PROJECT_ID, "gtnh": GTNH, "addon": ADDON}
PACK_TERMS = {"type": "array", "items": PACK_TERM, "minItems": 1, "maxItems": 8, "uniqueItems": True}


PACK_LOOKUP = ToolSpec("mcb_packdata", None,
    "Read offline by registered projectId, gtnh and optional addon (ID@version), or by bound instance. status reports indexed datasets and their last recorded input checks. related finds exact structured item "
    "references across datasets. For recipes use preview with inputs/outputs (item@meta, fluid:key or exact names), "
    "circuit or ids. Matching machines prefer large by default, prefer=small for early game. handler is strict. "
    "Search groupId, expand=true or resource for IDs, then get. Filter addon evidence by origin and differences by delta. "
    "update_status and changes report refresh history. Use live NEI to verify changed handlers or runtime behaviour. See mcb_help(topic=packdata).",
    {"oneOf": [
        obj({**PROJECT, "action": {"const": "status"}, "knownUpdateId": {"type":"string","minLength":1,"maxLength":128}}),
        obj({**PROJECT, "action": {"const": "update_status"}, **PACK_PAGE}, ["action"]),
        obj({**PROJECT, "action": {"const": "changes"}, "updateId": {"type":"string","minLength":1,"maxLength":128},
             "dataset":{"enum":PACK_DATASETS},"kind":{"enum":[*PACK_KINDS,"coverage"]},
             "change":{"enum":["added","removed","modified"]}, **PACK_PAGE}, ["action"]),
        obj({**PROJECT, "action":{"const":"related"}, "resource":PACK_TERM,"metadata":integer(0,65535),
             "kind":{"enum":["item","handler","recipe","quest","guide","structure","carving","block","tooltip","registry_recipe"]},
             "expectedRevisions": obj({dataset: PACK_REVISION for dataset in PACK_DATASETS}),
             "offset":integer(0,10000000),"limit":integer(1,12)}, ["action","resource"])
        | {"dependentRequired":{"offset":["kind"]}},
        obj({**PROJECT, "action":{"const":"preview"}, "kind":{"const":"recipe"},
             "inputs":PACK_TERMS, "outputs":PACK_TERMS, "ids":{**PACK_TERMS,"maxItems":32}, "circuit":integer(0,32767),
             "handler":PACK_TERM, "prefer":{"enum":["large","small"]}, "expand":{"type":"boolean"},
             "exactInputs":{"type":"boolean"},
             "origin":{"enum":["addon","related","display","unknown"]},
             "delta":{"enum":["added","changed","renamed","matched","ambiguous","unchecked"]},
             "expectedRevision":PACK_REVISION, **PACK_PAGE}, ["action"])
        | {"anyOf":[{"required":[k]} for k in ("inputs","outputs","ids")],
           "dependentRequired":{"origin":["projectId","addon"],"delta":["projectId","addon"],"exactInputs":["inputs"]}},
        obj({**PROJECT, "action": {"const": "search"}, "kind": {"enum": PACK_KINDS}, "query":PACK_TERM, "handler":PACK_TERM,
             "groupId": PROJECT_ID, "expand": {"type":"boolean"}, "prefer":{"enum":["large","small"]},
             "origin": {"enum":["addon","related","display","unknown"]},
             "delta": {"enum":["added","changed","renamed","matched","ambiguous","unchecked"]},
             "language":{"type":"string","maxLength":24}, "resource":PACK_TERM, "direction":{"enum":["input","output","other"]},
             "metadata":integer(0,65535), "expectedRevision":PACK_REVISION, **PACK_PAGE}, ["action","kind"])
        | {"dependentRequired":{"direction":["resource"],"metadata":["resource"],"prefer":["resource"],"origin":["projectId","addon"],"delta":["projectId","addon"]},
           "allOf":[{"if":{"required":["resource"]},"then":{"properties":{"kind":{"enum":["recipe","registry_recipe"]}}}},
                    {"if":{"anyOf":[{"required":[key]} for key in ("handler","groupId","expand","prefer")]},
                     "then":{"properties":{"kind":{"const":"recipe"}}}}]},
        obj({**PROJECT, "action":{"const":"get"}, "kind":{"enum":PACK_KINDS}, "id":{"type":"string","minLength":1,"maxLength":512},
             "expectedRevision":PACK_REVISION, "offset":integer(0,4194304)}, ["action","kind","id"])]}, True)

NEI_EXPORT = ToolSpec("mcb_nei_export", "nei.export",
    "Capture public NEI rows on the bound client into a fixed temporary folder. Use a fresh 32-hex exportId for start. "
    "Poll status or cancel with that ID. Publish separately with update_packdata.py project-nei. See packdata.",
    obj({"action": {"enum": ["start", "status", "cancel"]}, "exportId": PROJECT_ID,
         "expectedSessionId": {"type": "string", "minLength": 1, "maxLength": 128},
         "mode": {"enum": ["background", "dedicated"]},
         "handlers": {"type": "array", "minItems": 1, "maxItems": 64, "uniqueItems": True, "items": PACK_TERM}},
        ["action", "exportId"]) | {"if": {"properties": {"action": {"const": "start"}}},
        "then": {"required": ["expectedSessionId"]},
        "else": {"propertyNames": {"enum": ["action", "exportId"]}}}, idempotent=False)
