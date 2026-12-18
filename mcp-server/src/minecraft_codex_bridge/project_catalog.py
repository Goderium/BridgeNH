"""Project-local execution database. Only the local CLI can register a project path."""
from __future__ import annotations

import os
from pathlib import Path
import re
from uuid import uuid4

from . import packdata
from .bridge import BridgeError
from .packdata_inputs import _write_json

ID = re.compile("[a-f0-9]{32}")
VERSION = re.compile(r"[0-9]+(?:\.[0-9]+){2,3}(?:[-.][a-zA-Z0-9_-]+)?")
ADDON = re.compile(r"([A-Za-z0-9_-]+)@([A-Za-z0-9_+.-]+)")


def _inside(root, *parts):
    target = root.joinpath(*parts).resolve()
    if not target.is_relative_to(root.resolve()):
        raise ValueError("Project catalog path escapes the project")
    return target


def _identity(root):
    data = packdata._read(_inside(root, "database", "bridgenh.json"))
    if data.get("format") != 1 or not ID.fullmatch(data.get("projectId", "")):
        raise ValueError("Invalid BridgeNH project manifest")
    return data["projectId"]


def initialize(root, env):
    root = Path(root).resolve()
    marker = _inside(root, "database", "bridgenh.json")
    if not marker.exists():
        marker.parent.mkdir(parents=True, exist_ok=True)
        with marker.open("x", encoding="utf-8") as stream:
            stream.write(packdata._json({"format": 1, "projectId": uuid4().hex}) + "\n")
    key = _identity(root)
    registration = packdata.catalog_root(env) / "projects" / (key + ".json")
    if registration.exists() and Path(packdata._read(registration)["root"]).resolve() != root:
        raise ValueError("Project ID already registered at a different path")
    _write_json(registration, {"projectId": key, "root": str(root)})
    return {"projectId": key, "project": str(root)}


def profile(root, version, addon=None):
    if not isinstance(version, str) or len(version) > 48 or not VERSION.fullmatch(version):
        raise ValueError("Select an exact GTNH version")
    base = _inside(root, "database", "GTNH", version)
    if addon is None:
        return _inside(root, base, "base")
    match = ADDON.fullmatch(addon)
    if not match or len(addon) > 96 or match[2].endswith(".") or any(
            Path(part).is_reserved() for part in match.groups()):
        raise ValueError("Expected addon ID@version")
    return _inside(root, base, "addons", *match.groups())


def current(directory, identity):
    pointer = directory / "current.json"
    if not pointer.exists():
        return None
    snapshot = packdata._read(_inside(directory, "current.json"))
    if not ID.fullmatch(snapshot.get("revision", "")) or snapshot.get("profile") != identity:
        raise ValueError("Catalog revision does not match the selected profile")
    revision = _inside(directory, "revisions", snapshot["revision"])
    if packdata._read(_inside(revision, "manifest.json")) != snapshot:
        raise ValueError("Invalid project revision manifest")
    return _inside(revision, "catalog.sqlite3").resolve(strict=True)


def project_query(root, args):
    root = Path(root).resolve(strict=True)
    key = _identity(root)
    if key != args.get("projectId"):
        raise BridgeError("PACKDATA_PROJECT_UNKNOWN", "Register this project with project-init.")
    addon = args.get("addon")
    version = args.get("gtnh")
    if not version:
        versions = sorted(v.name for v in _inside(root, "database", "GTNH").glob("*")
                          if VERSION.fullmatch(v.name) and (profile(root, v.name, addon) / "current.json").is_file())
        if len(versions) != 1:
            if args.get("action", "status") == "status":
                return {"available": False, "projectId": key, "versions": versions[:32], "select": "gtnh"}
            raise BridgeError("PACKDATA_VERSION_REQUIRED", "Select gtnh from this project's status.")
        version = versions[0]
    identity = {"projectId": key, "gtnh": version, "addon": addon}
    path = current(profile(root, version, addon), identity)
    if path is None:
        if args.get("action", "status") == "status":
            return {"available": False, "profile": identity, "datasets": {}}
        raise BridgeError("PACKDATA_MISSING", "Publish the selected GTNH profile before querying it.")
    result = packdata.query(path, args)
    if "results" in result:
        result["offset"] = args.get("offset", 0)
    return {**result, "profile": identity, "snapshotId": path.parent.name}


def lookup(configuration, args):
    if "projectId" not in args:
        if "gtnh" in args or "addon" in args:
            raise BridgeError("PACKDATA_PROJECT_REQUIRED", "Provide projectId for versioned queries.")
        return packdata.query(packdata.bound_database(configuration), args)
    env = configuration.environ if configuration is not None else os.environ
    key = args["projectId"]
    if not ID.fullmatch(key):
        raise ValueError("Invalid project ID")
    file = packdata.catalog_root(env) / "projects" / (key + ".json")
    if not file.is_file():
        raise BridgeError("PACKDATA_PROJECT_UNKNOWN", "Register this project with project-init on this machine.")
    return project_query(packdata._read(file)["root"], args)
