"""Every tool must carry a title, descriptions and complete ToolAnnotations."""

import asyncio
import json
import os
import subprocess
import sys

import pytest

LIST = """
import asyncio, json
from mcp_server_mastodon.server import mcp
out = []
for t in asyncio.run(mcp.list_tools()):
    a = t.annotations
    out.append(dict(name=t.name, title=t.title, description=t.description,
        hints=None if a is None else [a.read_only_hint, a.destructive_hint, a.idempotent_hint, a.open_world_hint],
        parameters=t.parameters))
print(json.dumps(out))
"""


def tools(**env):
    base = {k: v for k, v in os.environ.items() if not k.endswith("READ_ONLY")}
    # READ_ONLY comes from dotenv too, so every case sets a value explicitly
    result = subprocess.run([sys.executable, "-c", LIST], env={**base, **env}, capture_output=True, text=True, check=True)
    return json.loads(result.stdout)


ALL = tools(MASTODON_READ_ONLY="false")


@pytest.mark.parametrize("tool", ALL, ids=lambda t: t["name"])
def test_tool_metadata(tool):
    assert tool["title"] and tool["title"] != tool["name"]
    assert tool["description"]
    assert tool["hints"] and all(isinstance(h, bool) for h in tool["hints"])
    read_only, destructive = tool["hints"][:2]
    assert not (read_only and destructive)
    if tool["name"].startswith(("get_", "list_accounts_", "search")) or tool["name"].endswith("_get"):
        assert read_only or tool["name"].startswith("list_accounts_")
    if any(w in tool["name"] for w in ("delete", "remove")):
        assert destructive
    for name, schema in tool["parameters"].get("properties", {}).items():
        assert schema.get("description"), name


@pytest.mark.parametrize("env", [
    {"MASTODON_READ_ONLY": "true"},
    {"MASTODON_READ_ONLY": "true", "READ_ONLY": "false"},
    {"MASTODON_READ_ONLY": "", "READ_ONLY": "true"},
    {"MASTODON_READ_ONLY": "typo"},
])
def test_read_only_registers_no_write_tool(env):
    found = tools(**env)
    assert found and all(t["hints"][0] for t in found)


def test_legacy_read_only_name():
    assert len(tools(MASTODON_READ_ONLY="", READ_ONLY="false")) == len(ALL)
