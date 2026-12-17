"""Read only the fixed packaged agent guides, independent of a game session."""

from importlib.resources import files
from pathlib import Path
from functools import lru_cache
import re
from typing import Any

from .bridge import BridgeError
from .conveniences import json_size

MAX_GUIDE_BYTES = 32_768


def _packaged_guides():
    # Windows app virtualization can alias the installed package's parent path.
    # Canonicalize that trusted package root once, then keep the guides directory
    # and individual filenames fixed so redirects below it remain refused.
    package = files("minecraft_codex_bridge")
    if isinstance(package, Path):
        package = package.resolve()
    return package.joinpath("guides")


AGENT_GUIDES_DIR = _packaged_guides()
GUIDE_FILES = {
    topic: f"{topic}_zh.md"
    for topic in (
        "overview", "survival", "capabilities", "maintenance", "workspace", "testing",
        "operations", "nei", "ae", "packdata", "planner", "food",
    )
}
GUIDE_RESOURCES = {f"minecraft-codex-bridge://agent-guides/{topic}": topic for topic in GUIDE_FILES}
APPLICABILITY = {
    "minecraft": "1.7.10", "modpack": "GT New Horizons",
    "variants": "GTNH builds of NEI and AE2. See the relevant guide for version-specific settings and controls.",
}


def read_help(arguments: dict[str, Any]) -> dict[str, Any]:
    topic = arguments.get("topic", "overview")
    if topic not in GUIDE_FILES:
        raise BridgeError("INVALID_ARGUMENTS", "Choose a fixed guide topic: " + ", ".join(GUIDE_FILES) + "; arbitrary guide paths are forbidden.")
    filename = GUIDE_FILES[topic]
    return _read(topic, filename)


def _read(topic, filename):
    path = AGENT_GUIDES_DIR / filename
    try:
        if isinstance(path, Path) and path.resolve(strict=True) != path:
            raise BridgeError("GUIDE_PATH_REFUSED", "The fixed guide path may not redirect to another file or directory.")
        with path.open("rb") as stream:
            raw = stream.read(MAX_GUIDE_BYTES + 1)
        if len(raw) > MAX_GUIDE_BYTES:
            raise BridgeError("GUIDE_TOO_LARGE", "The local agent guide exceeds the 32 KiB response limit.")
        markdown = raw.decode("utf-8-sig")
    except BridgeError:
        raise
    except UnicodeError:
        raise BridgeError("GUIDE_ENCODING_ERROR", "The local agent guide must be valid UTF-8 Markdown.") from None
    except OSError:
        raise BridgeError("GUIDE_UNAVAILABLE", "The fixed local agent guide is missing or cannot be read.", topic=topic) from None
    result = {"topic": topic, "source": f"mcp-server/src/minecraft_codex_bridge/guides/{filename}", "applicability": APPLICABILITY.copy(), "markdown": markdown}
    if json_size(result) > MAX_GUIDE_BYTES:
        raise BridgeError("GUIDE_TOO_LARGE", "The local agent guide exceeds the 32 KiB response limit.")
    return result


# The bilingual capability tables are the source of section membership. Tool
# identifiers remain stable across translation and changes in section order.
def capability_section(name):
    from .catalog.capabilities import capability
    return "capabilities." + capability(name)


@lru_cache(maxsize=32)
def _chapters(topic, language):
    if topic not in GUIDE_FILES and topic != "compact" or language not in ("zh", "en"):
        raise BridgeError("INVALID_ARGUMENTS", "Choose a packaged topic and language.")
    filename = topic + ("_zh.md" if language == "zh" else ".md")
    text = _read(topic, filename)["markdown"].replace("\r\n", "\n")
    pages = {}
    group, title, part, body, fence = 0, topic, 1, "", False

    def commit():
        if body.strip():
            pages[f"{topic}.{group}.{part}"] = (title[:52], body)

    for line in text.splitlines(keepends=True):
        if not fence and line.startswith("## "):
            commit()
            group, part, body, title = group + 1, 1, "", line[3:].strip()
        elif not fence and line.startswith("# "):
            title = line[2:].strip()
        if line.startswith("```"):
            fence = not fence
        # Split by complete lines where possible. Long examples retain all
        # original characters and can be reconstructed by joining the parts.
        while line:
            if json_size(body + line) <= 5280:
                body += line
                break
            if not body:
                size = min(len(line), 4800)
                while json_size(line[:size]) > 5280:
                    size = size * 3 // 4
                body, line = line[:size], line[size:]
            commit()
            body, part = "", part + 1
    commit()
    return pages


def layered_help(args):
    from .catalog.capabilities import capability
    from .tools import TOOL_BY_NAME
    language = args.get("language", "zh")
    section = args.get("section")
    identifier = args.get("capability")
    if not identifier and section and section.startswith("capabilities.") and not section.split(".")[1].isdigit():
        identifier = section.partition(".")[2]
    if identifier:
        name = next((n for n in TOOL_BY_NAME if capability(n) == identifier), None)
        if not name:
            raise BridgeError("UNKNOWN_CAPABILITY", "Look up the current operation with topic=tools.")
        row = next((line for _, page in _chapters("capabilities", language).values()
                    for line in page.splitlines() if line.startswith(f"| `{name}` |")), "")
        return {"level": 2, "capability": identifier, "section": capability_section(name), "tool": name,
                "markdown": row or TOOL_BY_NAME[name].description[:800],
                "schema": {"tool": name}, "recovery": {"topic": "compact", "section": "compact.2.1"}}
    topic = args.get("topic")
    if not topic and not section:
        return {"level": 0, "markdown": "".join(s for _, s in _chapters("compact", language).values()),
                "topics": ["compact", *GUIDE_FILES, "tools"], "read": {"topic": "operations"}}
    topic = topic or section.split(".")[0]
    pages = _chapters(topic, language)
    if section:
        if section not in pages:
            raise BridgeError("UNKNOWN_SECTION", "Read the topic index for current sections.")
        keys = list(pages)
        p = keys.index(section) + 1
        return {"level": 2, "topic": topic, "section": section, "markdown": pages[section][1],
                "nextSection": keys[p] if p < len(keys) else None}
    offset, limit = args.get("offset", 0), args.get("limit", 25)
    entries = []
    for key, (title, _) in list(pages.items())[offset:offset + limit]:
        entry = {"section": key, "title": title}
        if json_size(entries + [entry]) > 3550:
            break
        entries.append(entry)
    end = offset + len(entries)
    return {"level": 1, "topic": topic, "entries": entries, "total": len(pages),
            "nextOffset": end if end < len(pages) else None}
