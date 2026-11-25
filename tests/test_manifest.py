import json
import re
from pathlib import Path

import pytest

from test_tool_annotations import ALL

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = json.loads((ROOT / "server.json").read_text(encoding="utf-8"))
EXT = MANIFEST["_meta"]["io.modelcontextprotocol.registry/publisher-provided"]["cz.vitexsoftware.mcp"]
ENV = {v["name"] for v in MANIFEST["packages"][0]["environmentVariables"]}


def test_valid():
    manifest = pytest.importorskip("mcprack.manifest")
    assert manifest.main(["validate", str(ROOT / "server.json")]) in (0, None)


def test_uuid_never_changes():
    assert EXT["uuid"] == "a776dc7f-bc8f-4c22-b2a7-4de53a4a20b3"


def test_tools():
    assert {t["name"] for t in EXT["tools"]} == {t["name"] for t in ALL}


def test_environment():
    source = (ROOT / "mcp_server_mastodon/server.py").read_text(encoding="utf-8")
    assert set(re.findall(r'getenv\("(\w+)"', source)) == ENV
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    for name in ENV:
        assert f"| `{name}` |" in readme


def test_size_readable_by_mcprack():
    assert (ROOT / "server.json").stat().st_size < 256 * 1024
