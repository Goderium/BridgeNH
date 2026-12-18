"""Acquire an NEI snapshot from a running BridgeNH client and verify its pack profile."""
from __future__ import annotations

import asyncio
from collections import Counter
from contextlib import ExitStack, closing
import hashlib
import json
from pathlib import Path
import re
import shutil
import sqlite3
import sys
import tempfile
import time
from uuid import uuid4
import zipfile

from . import addon_origin, nei_folding, nei_preview, packdata, packdata_inputs, packdata_updates
from .bridge import BridgeClient, Configuration
from .project_catalog import ID, _identity, _inside, current, profile

OPTIONAL_CLIENT = re.compile(r"mods/(?:CraftPresence|defaultserverlist|darkerer)-[^/]+\.jar", re.I)
EXPORT_FILES = ("meta.json", "handlers.json", "items.jsonl", "recipes.jsonl", "export.ok")


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def verify_pack(instance, proof, archive, version, addon=None):
    """The reference archive is supplied by the operator. Do not infer a baseline from a mod blacklist."""
    inputs = proof["datasets"]["nei"]["files"]
    actual = {k.removeprefix(".minecraft/"): v for k, v in inputs.items()
              if k.startswith((".minecraft/mods/", ".minecraft/scripts/"))}
    prefix = f"GT New Horizons {version}/.minecraft/"
    missing = []
    verified = 0
    dependency = None
    with zipfile.ZipFile(archive) as pack:
        for entry in pack.infolist():
            if entry.is_dir() or not entry.filename.startswith(prefix):
                continue
            name = entry.filename[len(prefix):]
            if not ((name.startswith("mods/") and name.lower().endswith((".jar", ".zip"))) or
                    (name.startswith("scripts/") and name.lower().endswith((".zs", ".json")))):
                continue
            if name not in actual and OPTIONAL_CLIENT.fullmatch(name):
                missing.append(name)
                continue
            with pack.open(entry) as stream:
                sha = hashlib.file_digest(stream, "sha256").hexdigest()
            if sha != actual.pop(name, None):
                raise ValueError(f"Pack input missing or changed: {name}")
            if name.startswith("mods/industrialcraft-2-"):
                with zipfile.ZipFile(instance / ".minecraft" / name) as ic2:
                    if "lib/EJML-core-0.26.jar" in ic2.namelist():
                        dependency = hashlib.sha256(ic2.read("lib/EJML-core-0.26.jar")).hexdigest()
            verified += 1
    if not verified:
        raise ValueError("Expected a matching GT New Horizons version in the official Prism ZIP")
    embedded = "mods/ic2/EJML-core-0.26.jar"
    if dependency and actual.get(embedded) == dependency:
        actual.pop(embedded)
    bridge = [name for name in actual if re.fullmatch(r"mods/BridgeNH[^/]*\.jar", name)]
    if len(bridge) != 1:
        raise ValueError("Expected one additional BridgeNH JAR")
    extras = {name: sha for name, sha in actual.items() if name not in bridge}
    selected = {}
    if addon:
        if len(extras) != 1 or not re.fullmatch(r"mods/[^/]+\.jar", next(iter(extras)), re.I):
            raise ValueError("Select exactly one additional addon JAR with the original pack and BridgeNH")
        name, sha = next(iter(extras.items()))
        selected["addon"] = addon_origin.identify(instance / ".minecraft" / name, addon, sha)
    elif extras:
        raise ValueError("Unmatched files in base capture: " + ", ".join(sorted(extras)[:8]))
    with zipfile.ZipFile(instance / ".minecraft" / bridge[0]) as jar:
        jar.getinfo("com/Goderium/BridgeNH/client/packdata/NeiExport.class")
    return {**selected, "pack": version, "archiveSha256": digest(archive), "verified": verified,
            "omittedClientMods": sorted(missing), "jarSha256": actual[bridge[0]]}


async def acquire(instance, capture, mode, timeout):
    client = BridgeClient(Configuration({"MCB_INSTANCE_PATH": str(instance)}))
    try:
        credentials = client.configuration.read()
        health = await client.call("bridge.health", {}, expected_credentials=credentials)
        if (Path(health["instancePath"]).resolve() != instance or "nei.export" not in health["capabilities"]
                or health.get("neiExportVersion") != 1):
            raise ValueError("Select a running instance with the BridgeNH NEI exporter")
        args = {"action": "start", "expectedSessionId": health["sessionId"], "mode": mode, "exportId": capture}
        deadline = time.monotonic() + timeout
        while True:
            response = await client.call("nei.export", args, expected_credentials=credentials)
            if response["exportId"] != capture:
                raise ValueError("NEI capture identity changed")
            if response["status"] == "completed":
                return health["executingBridge"]["buildFingerprint"]
            if response["status"] != "running":
                raise ValueError(f"Capture {capture}: {response['status']} {response.get('reason', '')}")
            if time.monotonic() >= deadline:
                raise TimeoutError(f"Check the existing capture {capture} with mcb_nei_export status before resuming")
            await asyncio.sleep(2)
            args = {"action": "status", "exportId": capture}
    finally:
        await client.aclose()


def copy_completed(source, destination, capture, addon=None):
    if (source / "export.failed").exists() or (source / "export.ok").read_text(encoding="utf-8") != capture:
        raise ValueError("NEI export is incomplete or belongs to another job")
    destination.mkdir()
    for name in EXPORT_FILES:
        src = _inside(source, name)
        shutil.copyfile(src, destination / name)
    info = packdata._read(destination / "meta.json")["nei"]
    if (info.get("exporter") != "BridgeNH/nei-v1" or info.get("partial") is not False or info.get("selection") != []
            or not all(type(info.get(k)) is int and info[k] > 0 for k in ("recipes", "items", "pages"))):
        raise ValueError("Expected a full, completed BridgeNH NEI export")
    if addon and info["mods"].get(addon["modId"]) != addon["version"]:
        raise ValueError("The selected addon version was not active during NEI capture")
    if (not addon or addon["modId"].casefold() != "twistspacetechnology") and any(
            "twistspacetechnology" == key.casefold() for key in info["mods"]):
        raise ValueError("An addon collection cannot replace the base catalog")
    handlers = packdata._read(destination / "handlers.json")
    if (len(handlers) != info["pages"] or len({h["key"] for h in handlers}) != len(handlers)
            or any(h.get("failed") for h in handlers)):
        raise ValueError("Incomplete NEI handler list")
    return info


ORE_HANDLERS = {
    "gtneioreplugin.plugin.gregtech5.PluginGT5VeinStat": "vein",
    "gtneioreplugin.plugin.gregtech5.PluginGT5SmallOreStat": "small_ore",
}


def _category(handler):
    key = handler["key"]
    cls = handler.get("class", key.split("#", 1)[0])
    if cls in ORE_HANDLERS:
        return "ore-veins" if ORE_HANDLERS[cls] == "vein" else "small-ores"
    if handler.get("read") == "gregtech":
        return "gt-recipe-maps"
    if cls in {"codechicken.nei.recipe.ShapedRecipeHandler", "codechicken.nei.recipe.ShapelessRecipeHandler"}:
        return "crafting"
    if cls in {"codechicken.nei.recipe.FurnaceRecipeHandler", "codechicken.nei.recipe.FuelRecipeHandler",
               "ganymedes01.etfuturum.compat.nei.BlastFurnaceRecipeHandler",
               "ganymedes01.etfuturum.compat.nei.SmokerRecipeHandler"}:
        return "furnace"
    if key.startswith("neicustomdiagram.diagramgroup.") or cls == "codechicken.nei.recipe.InformationHandler":
        return "reference"
    if cls.startswith(("net.bdew.gendustry.", "forestry.", "net.bdew.neiaddons.forestry.", "hellfirepvp.beebetteratbees.")):
        return "forestry-and-genetics"
    if cls.startswith(("com.gtnewhorizons.aspectrecipeindex.", "thaumcraft.", "thaumic.tinkerer.", "vazkii.botania.")):
        return "magic"
    if cls.startswith("appeng."):
        return "applied-energistics"
    if cls.startswith("tconstruct."):
        return "tinkers-construct"
    if cls.startswith(("com.kuba6000.mobsinfo.", "eu.usrv.enhancedlootbags.")):
        return "mob-and-loot"
    return "other-nei"


def _classify(out, destination):
    """Copy each raw JSONL record verbatim into exactly one category. Publish the index with its files."""
    handlers = packdata._read(out / "handlers.json")
    by_handler = {h["key"]: _category(h) for h in handlers}
    destination = Path(destination)
    with tempfile.TemporaryDirectory(dir=destination.parent, prefix=".nei-categories-") as tmp:
        stage = Path(tmp) / "categories"
        stage.mkdir()
        counts = Counter()
        source_hash = hashlib.sha256()
        with ExitStack() as files, (out / "recipes.jsonl").open("rb") as rows:
            writers = {}
            for raw in rows:
                source_hash.update(raw)
                key = json.loads(raw)["h"]
                category = by_handler[key]
                if category not in writers:
                    writers[category] = files.enter_context((stage / (category + ".jsonl")).open("xb"))
                writers[category].write(raw)
                counts[key] += 1
        index = {"version": 1, "source": "recipes.jsonl", "sourceSha256": source_hash.hexdigest(),
                 "rows": sum(counts.values()), "categories": {}}
        for category in sorted(set(by_handler.values())):
            members = {key: counts[key] for key in sorted(by_handler) if by_handler[key] == category}
            file = stage / (category + ".jsonl")
            file.touch(exist_ok=True)
            index["categories"][category] = {"file": file.name, "rows": sum(members.values()),
                                             "handlers": members, "sha256": digest(file)}
        if any(h.get("recipes", 0) != counts[h["key"]] for h in handlers):
            raise ValueError("Category counts differ from the NEI handler manifest")
        packdata_inputs._write_json(stage / "index.json", index)
        try:
            stage.rename(destination)
        except OSError:
            if not destination.is_dir():
                raise
            if (packdata._read(destination / "index.json") != index or
                    any(digest(destination / g["file"]) != g["sha256"] for g in index["categories"].values())):
                raise ValueError("Existing NEI categories differ from this capture")
        return index


def _publish(directory, identity, previous, stage, capture, manifest):
    """Publish the verified immutable directory first. Readers only follow the atomic pointer."""
    lock = _inside(directory, ".publish")
    lock.mkdir()
    try:
        if current(directory, identity) != previous:
            raise ValueError("Profile changed during import. Check current status before publishing.")
        dest = _inside(directory, "revisions", capture)
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.exists():
            raise ValueError("Capture ID has already been published")
        with tempfile.TemporaryDirectory(dir=dest.parent, prefix=".publish-") as temp:
            copy = Path(temp) / "revision"
            shutil.copytree(stage, copy)
            for name, expected in manifest["sha256"].items():
                if digest(copy / name) != expected:
                    raise ValueError("Project copy failed integrity verification")
            # Windows scanners can briefly hold files just after the integrity pass.
            for delay in (0.04, 0.1, 0.25, 0.5, None):
                try:
                    copy.rename(dest)
                    break
                except PermissionError as exc:
                    if delay is None or getattr(exc, "winerror", None) not in (5, 32, 33) or dest.exists():
                        raise
                    time.sleep(delay)
        packdata_inputs._write_json(directory / "current.json", manifest)
    finally:
        lock.rmdir()


def refold(project, version, addon=None):
    """Upgrade an immutable project index offline without recapturing or relabeling its recipes."""
    root = Path(project).resolve(strict=True)
    identity = {"projectId": _identity(root), "gtnh": version, "addon": addon}
    directory = profile(root, version, addon)
    previous = current(directory, identity)
    if not previous:
        raise ValueError("Publish the selected NEI profile before indexing it")
    manifest = packdata._read(previous.parent / "manifest.json")
    with closing(sqlite3.connect(packdata.readonly_uri(previous), uri=True)) as db:
        source = packdata._status(db)["nei"]
        old = source.get("neiFolding", {})
    if old.get("version") == nei_folding.VERSION and nei_preview.indexed(source):
        return {"profile": identity, "snapshotId": previous.parent.name, "alreadyIndexed": True,
                "neiFolding": old, "neiPreview": source["neiPreview"]}
    if old and old.get("version") != nei_folding.VERSION:
        raise ValueError("Unsupported grouping format. Import a complete NEI export to rebuild the index.")
    with tempfile.TemporaryDirectory(prefix="bridgenh-index-") as temp:
        stage = Path(temp)
        for name, expected in manifest["sha256"].items():
            source = _inside(previous.parent, name)
            target = _inside(stage, name)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
            if digest(target) != expected:
                raise ValueError("Source project failed integrity verification")
        dbfile = stage / "catalog.sqlite3"
        with closing(sqlite3.connect(dbfile)) as db:
            db.execute("PRAGMA foreign_keys=ON")
            with db:
                db.execute("BEGIN IMMEDIATE")
                stamp = json.loads(db.execute("SELECT info FROM sources WHERE dataset='nei'").fetchone()[0])
                if not old:
                    stamp["neiFolding"] = nei_folding.build(db, stamp["revision"])
                stamp["neiPreview"] = nei_preview.build(db)
                db.execute("UPDATE sources SET info=? WHERE dataset='nei'", (packdata._json(stamp),))
            db.execute("VACUUM")
            if db.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
                raise ValueError("Invalid project database")
            cache = {}
            count = 0
            for ref, payload in db.execute("SELECT ref,payload FROM entries WHERE kind='recipe' ORDER BY id"):
                nei_folding.resolve(db, ref, payload, cache)
                count += 1
            if count != stamp["counts"]["recipe"]:
                raise ValueError("Incomplete NEI recipe index")
        revision = uuid4().hex
        manifest.update(previous=previous.parent.name, revision=revision, indexChange="neiPreview" if old else "neiFolding")
        manifest["sha256"]["catalog.sqlite3"] = digest(dbfile)
        packdata_inputs._write_json(stage / "manifest.json", manifest)
        _publish(directory, identity, previous, stage, revision, manifest)
        return {"profile": identity, "snapshotId": revision, "previous": previous.parent.name,
                "previousBytes": previous.stat().st_size, "indexBytes": dbfile.stat().st_size,
                "neiFolding": stamp["neiFolding"], "neiPreview": stamp["neiPreview"], "counts": stamp["counts"]}


def refresh(project, instance, version, archive, *, export_id=None, mode="background", timeout=7200,
            addon=None, compare=True):
    root = Path(project).resolve(strict=True)
    instance = Path(instance).resolve(strict=True)
    key = _identity(root)
    identity = {"projectId": key, "gtnh": version, "addon": addon}
    directory = profile(root, version, addon)
    if directory.is_relative_to(instance):
        raise ValueError("Keep the project outside the game instance")
    previous = current(directory, identity)
    capture = export_id or uuid4().hex
    if not ID.fullmatch(capture) or timeout <= 0:
        raise ValueError("Invalid export ID or timeout")
    if previous and (previous.parent.name == capture or
                     packdata._read(previous.parent / "manifest.json")["proof"].get("exportId") == capture):
        return {"profile": identity, "snapshotId": previous.parent.name, "alreadyPublished": True}
    source = _inside(instance, ".minecraft", "config", "codexbridge", "tmp", "nei", capture)
    inputs = packdata_inputs.capture_inputs(instance, ["nei"])
    proof = verify_pack(instance, inputs, archive, version, addon)
    if addon and previous:
        old = packdata._read(previous.parent / "manifest.json")
        if old["proof"]["addon"]["modId"] != proof["addon"]["modId"]:
            raise ValueError("This profile already refers to a different Forge addon ID")
    pending = _inside(directory, "pending", capture + ".json")
    if export_id is None:
        packdata_inputs._write_json(pending, {"inputs": inputs, "proof": proof})
        print(f"NEI exportId={capture}", file=sys.stderr, flush=True)
        proof["buildFingerprint"] = asyncio.run(acquire(instance, capture, mode, timeout))
        proof["inputCheck"] = "before_and_after_export"
    elif pending.is_file():
        if packdata._read(pending) != {"inputs": inputs, "proof": proof}:
            raise ValueError("Pack inputs changed since this capture was started")
        proof["inputCheck"] = "before_and_after_export"
    else:
        proof["inputCheck"] = "at_import"
    with tempfile.TemporaryDirectory(prefix="bridgenh-project-") as temp:
        stage = Path(temp)
        raw = stage / "nei"
        info = copy_completed(source, raw, capture, proof.get("addon"))
        if addon:
            classes, excluded = addon_origin.unique_classes(instance, inputs, proof["addon"])
            jar = instance / ".minecraft" / "mods" / proof["addon"]["file"]
            labels = addon_origin.localized_names(jar, info.get("lang", ""))
        mods = info["mods"]
        proof.update(source="BridgeNH", exporter=info["exporter"], exportId=capture,
                     version=mods["codexbridge"], nei=mods["NotEnoughItems"], gregtech=mods["gregtech"])
        packdata_inputs._write_json(raw / "nei-provenance.json", proof)
        packdata_inputs.write_export_inputs(raw, inputs, packdata_inputs.capture_inputs(instance, ["nei"]))
        index = _classify(raw, raw / "categories")
        dbfile = stage / "catalog.sqlite3"
        if previous:
            shutil.copyfile(previous, dbfile)
        report = packdata_updates.maintain(instance, {"nei": raw}, preserve_coverage=True, catalog_path=dbfile)
        attribution = {}
        with closing(sqlite3.connect(dbfile)) as db:
            if addon:
                with db:
                    attribution = addon_origin.build(db, root, stage, identity, proof, info, classes, excluded, labels, compare)
            db.execute("VACUUM")
            db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            if db.execute("PRAGMA journal_mode=DELETE").fetchone() != ("delete",) or (
                    db.execute("PRAGMA quick_check").fetchall() != [("ok",)]):
                raise ValueError("Invalid project database")
        packdata_inputs._write_json(stage / "update.json", report)
        manifest = {"format": 1, "profile": identity, "revision": capture,
                    "previous": previous.parent.name if previous else None, "proof": proof,
                    "sha256": {path.relative_to(stage).as_posix(): digest(path)
                               for path in stage.rglob("*") if path.is_file()}}
        packdata_inputs._write_json(stage / "manifest.json", manifest)
        directory.mkdir(exist_ok=True, parents=True)
        _publish(directory, identity, previous, stage, capture, manifest)
        pending.unlink(missing_ok=True)
        return {"profile": identity, "snapshotId": capture, "updateId": report["updateId"],
                "path": str(directory / "revisions" / capture), "counts": {k: info[k] for k in ("items", "recipes", "pages")},
                "categories": {name: data["rows"] for name, data in index["categories"].items()},
                "proof": proof, "changes": report["datasets"]["nei"].get("changes", {}),
                **({"attribution": attribution} if addon else {})}
