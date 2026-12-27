"""Fixed local guide mapping and strict bounds, using fixture Markdown files."""

import json
from collections import Counter
from pathlib import Path
import re

import pytest

from minecraft_codex_bridge import guides
from minecraft_codex_bridge.bridge import BridgeError
from minecraft_codex_bridge.server import Adapter


@pytest.fixture
def local_guides(tmp_path, monkeypatch):
    directory = tmp_path / "agent-guides"
    directory.mkdir()
    monkeypatch.setattr(guides, "AGENT_GUIDES_DIR", directory)
    for topic, filename in guides.GUIDE_FILES.items():
        (directory / filename).write_text(f"# {topic}\n\n中文指南: Minecraft 1.7.10.\n", encoding="utf-8-sig", newline="")
    return directory


class NoGameClient:
    async def invoke(self, *args):
        pytest.fail("Reading a local guide must not invoke the game or require runtime credentials")


@pytest.mark.parametrize("topic", list(guides.GUIDE_FILES))
async def test_help_returns_markdown_and_applicability_without_game(local_guides, topic):
    result = await Adapter(NoGameClient()).call_tool("mcb_help", {"topic": topic})
    assert not result.isError
    data = result.structuredContent["data"]
    assert data["topic"] == topic
    assert data["source"] == f"mcp-server/src/minecraft_codex_bridge/guides/{topic}_zh.md"
    assert data["markdown"].startswith(f"# {topic}\n")
    assert "中文指南" in data["markdown"]
    assert data["applicability"]["minecraft"] == "1.7.10"
    assert data["applicability"]["modpack"] == "GT New Horizons"
    assert len(json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")) <= guides.MAX_GUIDE_BYTES


async def test_help_defaults_to_overview(local_guides):
    result = await Adapter(NoGameClient()).call_tool("mcb_help", {})
    assert result.structuredContent["data"]["topic"] == "overview"


@pytest.mark.parametrize("arguments", [{"topic": "../secret"}, {"topic": "other"}, {"path": "secret.md"}, {"topic": True}])
async def test_help_rejects_arbitrary_paths_and_unknown_topics(local_guides, arguments):
    result = await Adapter(NoGameClient()).call_tool("mcb_help", arguments)
    assert result.isError and result.structuredContent["error"]["code"] == "INVALID_ARGUMENTS"


async def test_help_missing_and_invalid_utf8_are_clear_errors(local_guides):
    (local_guides / "overview.md").write_text("English reference", encoding="utf-8")
    (local_guides / guides.GUIDE_FILES["overview"]).unlink()
    missing = await Adapter(NoGameClient()).call_tool("mcb_help", {})
    assert missing.isError and missing.structuredContent["error"]["code"] == "GUIDE_UNAVAILABLE"
    (local_guides / guides.GUIDE_FILES["overview"]).write_bytes(b"\xff\xfeinvalid")
    invalid = await Adapter(NoGameClient()).call_tool("mcb_help", {})
    assert invalid.isError and invalid.structuredContent["error"]["code"] == "GUIDE_ENCODING_ERROR"


@pytest.mark.parametrize("content", [b"x" * (guides.MAX_GUIDE_BYTES + 1), b"\t" * 17_000], ids=["raw_limit", "encoded_limit"])
async def test_help_bounds_raw_read_and_serialized_response(local_guides, content):
    (local_guides / guides.GUIDE_FILES["overview"]).write_bytes(content)
    result = await Adapter(NoGameClient()).call_tool("mcb_help", {})
    assert result.isError and result.structuredContent["error"]["code"] == "GUIDE_TOO_LARGE"


def test_help_refuses_redirected_fixed_path(local_guides, monkeypatch):
    original_resolve = Path.resolve

    def redirected(path, **kwargs):
        if path == local_guides / guides.GUIDE_FILES["overview"]:
            return local_guides / "different.md"
        return original_resolve(path, **kwargs)

    monkeypatch.setattr(Path, "resolve", redirected)
    with pytest.raises(BridgeError) as error:
        guides.read_help({})
    assert error.value.code == "GUIDE_PATH_REFUSED"


def test_help_normalizes_virtualized_package_root(tmp_path, monkeypatch):
    alias = tmp_path / "virtual-install" / "minecraft_codex_bridge"
    installed = tmp_path / "actual-install" / "minecraft_codex_bridge"
    (installed / "guides").mkdir(parents=True)
    (installed / "guides" / guides.GUIDE_FILES["overview"]).write_text("Packaged guide", encoding="utf-8")
    original_resolve = Path.resolve

    def virtualized(path, **kwargs):
        if path == alias:
            return installed
        return original_resolve(path, **kwargs)

    monkeypatch.setattr(guides, "files", lambda _package: alias)
    monkeypatch.setattr(Path, "resolve", virtualized)
    monkeypatch.setattr(guides, "AGENT_GUIDES_DIR", guides._packaged_guides())
    assert guides.read_help({})["markdown"] == "Packaged guide"


def test_help_refuses_redirected_guide_directory(local_guides, monkeypatch):
    original_resolve = Path.resolve

    def redirected(path, **kwargs):
        if path.parent == local_guides:
            return local_guides.parent / "unrelated" / path.name
        return original_resolve(path, **kwargs)

    monkeypatch.setattr(Path, "resolve", redirected)
    with pytest.raises(BridgeError) as error:
        guides.read_help({})
    assert error.value.code == "GUIDE_PATH_REFUSED"


def test_bundled_capability_index_covers_every_public_tool_once():
    from minecraft_codex_bridge.application.descriptions import tool_descriptions
    from minecraft_codex_bridge.frontend import management_tools

    expected = Counter(tool.name for tool in [*tool_descriptions(), *management_tools()])
    assert all(count == 1 for count in expected.values())
    for filename in ("capabilities.md", "capabilities_zh.md"):
        content = guides._packaged_guides().joinpath(filename).read_text(encoding="utf-8")
        indexed = Counter(re.findall(r"^\| `(mcb_[a-z0-9_]+)` \|", content, re.MULTILINE))
        assert indexed == expected, filename


def _json_examples(markdown):
    examples = []
    decoder = json.JSONDecoder()
    for block in re.findall(r"^```json\s*\n(.*?)^```", markdown, re.M | re.S):
        remaining = block.strip()
        while remaining:
            value, end = decoder.raw_decode(remaining)
            examples.append(value)
            remaining = remaining[end:].lstrip()
    return examples


def _markdown_headings(markdown):
    """Return heading-level sequence (structural check; semantic parity stays in review)."""
    levels = []
    in_fence = False
    for line in markdown.replace("\r\n", "\n").splitlines():
        if line.strip().startswith("```"):
            in_fence = not in_fence
            continue
        if not in_fence and re.match(r"^(#{1,6})\s+", line):
            levels.append(len(line.split()[0]))
    return levels


@pytest.mark.parametrize("topic", [*guides.GUIDE_FILES, "compact"])
def test_bundled_chinese_help_and_english_reference_share_executable_examples(topic):
    directory = guides._packaged_guides()
    primary_raw = directory.joinpath(f"{topic}_zh.md").read_bytes()
    companion_raw = directory.joinpath(f"{topic}.md").read_bytes()
    primary = primary_raw.decode("utf-8-sig")
    companion = companion_raw.decode("utf-8-sig")
    if topic in guides.GUIDE_FILES:
        result = guides.read_help({"topic": topic})
        assert result["markdown"] == primary
    assert re.search(r"[\u4e00-\u9fff]", primary)
    assert primary != companion
    # Enforce the 32 KiB limit on both editions because layered_help reads both
    # zh and en through _read(), and Windows checkouts may use CRLF.
    for suffix, text in (("_zh.md", primary), (".md", companion)):
        windows_markdown = text.replace("\r\n", "\n").replace("\n", "\r\n")
        payload = {
            "topic": topic,
            "source": f"mcp-server/src/minecraft_codex_bridge/guides/{topic}{suffix}",
            "applicability": guides.APPLICABILITY.copy(),
            "markdown": windows_markdown,
        }
        assert len(windows_markdown.encode("utf-8")) <= guides.MAX_GUIDE_BYTES, f"{topic}{suffix} raw CRLF too large"
        assert guides.json_size(payload) <= guides.MAX_GUIDE_BYTES, f"{topic}{suffix} serialized CRLF too large"
    assert _markdown_headings(companion) == _markdown_headings(primary), f"{topic} EN/ZH heading mismatch"
    primary_lf = primary.replace("\r\n", "\n")
    companion_lf = companion.replace("\r\n", "\n")
    assert _json_examples(companion_lf) == _json_examples(primary_lf)
    if topic in {"packdata", "planner"}:
        assert re.findall(r"^python .+$", companion_lf, re.M) == re.findall(r"^python .+$", primary_lf, re.M)


def test_repository_markdown_links_and_anchors_resolve():
    """Check inline Markdown links and standard heading slugs across tracked docs."""
    from urllib.parse import unquote

    repo_root = Path(__file__).resolve().parents[2]
    md_files = [
        repo_root / "AGENTS.md",
        repo_root / "README.md",
        repo_root / "README_zh.md",
        repo_root / "INSTALL.md",
        repo_root / "INSTALL_zh.md",
        repo_root / "PROTOCOL.md",
        repo_root / "PROTOCOL_zh.md",
        *sorted((repo_root / "docs").glob("*.md")),
        *sorted(guides._packaged_guides().glob("*.md")),
    ]

    def slugify(heading):
        s = heading.strip().lower()
        s = re.sub(r"`([^`]*)`", r"\1", s)
        s = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", s)
        s = re.sub(r"[^\w\u4e00-\u9fff\s-]", "", s)
        return re.sub(r"\s+", "-", s.strip())

    anchors_cache = {}

    def anchors_for(path):
        if path not in anchors_cache:
            seen, result, in_fence = {}, set(), False
            for line in path.read_text(encoding="utf-8-sig").splitlines():
                if line.strip().startswith("```"):
                    in_fence = not in_fence
                    continue
                if not in_fence and re.match(r"^#{1,6}\s+", line):
                    base = slugify(re.sub(r"^#{1,6}\s+", "", line))
                    count = seen.get(base, 0)
                    seen[base] = count + 1
                    result.add(base if count == 0 else f"{base}-{count}")
            anchors_cache[path] = result
        return anchors_cache[path]

    broken = []
    for source in md_files:
        in_fence = False
        for lineno, line in enumerate(source.read_text(encoding="utf-8-sig").splitlines(), 1):
            if line.strip().startswith("```"):
                in_fence = not in_fence
                continue
            if in_fence:
                continue
            for match in re.finditer(r"\[[^\]]*\]\(([^)]+)\)", line):
                target = match.group(1).strip().strip("<>")
                if target.startswith(("http://", "https://", "mailto:", "minecraft-codex-bridge://")):
                    continue
                path_part, _, fragment = target.partition("#")
                dest = (source.parent / unquote(path_part)).resolve() if path_part else source.resolve()
                if not dest.exists():
                    broken.append(f"{source.relative_to(repo_root)}:{lineno} -> {target} (missing file)")
                elif fragment and dest.suffix.lower() == ".md":
                    slug = unquote(fragment).lower()
                    if slug not in anchors_for(dest):
                        broken.append(f"{source.relative_to(repo_root)}:{lineno} -> {target} (missing anchor {slug})")
    assert not broken, "\n".join(broken)
