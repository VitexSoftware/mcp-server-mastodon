import asyncio
import json
import socket

import pytest

from mcp_server_mastodon import security, server

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 20


def test_media_root(tmp_path):
    root = tmp_path / "media"
    root.mkdir()
    good = root / "a.png"
    good.write_bytes(PNG)
    outside = tmp_path / "b.png"
    outside.write_bytes(PNG)
    (root / "link.png").symlink_to(outside)
    (root / "secret.png").write_text("TOKEN=abcdefgh")
    assert security.read_media(str(good), str(root)) == (PNG, "image/png", "a.png")
    assert security.read_media("a.png", str(root))[0] == PNG
    (tmp_path / "outdir").mkdir()
    (tmp_path / "outdir" / "c.png").write_bytes(PNG)
    (root / "dirlink").symlink_to(tmp_path / "outdir")
    for path in (outside, root / "link.png", "../b.png", "secret.png", "missing.png", "dirlink/c.png", ""):
        with pytest.raises(ValueError):
            security.read_media(str(path), str(root))
    for bad_root in (None, "", "/", "relative"):
        with pytest.raises(ValueError):
            security.read_media(str(good), bad_root)


def test_instance():
    assert security.normalize_instance("mastodon.social") == "https://mastodon.social"
    assert security.normalize_instance("https://f.cz/") == "https://f.cz"
    for bad in ("http://f.cz", "https://u:p@f.cz", "file:///etc/passwd", "https://f.cz/x", "https://f.cz:x"):
        with pytest.raises(ValueError):
            security.normalize_instance(bad)


@pytest.mark.parametrize("address", ["127.0.0.1", "10.11.0.1", "169.254.169.254", "::1", "::ffff:10.0.0.1"])
def test_internal_addresses(monkeypatch, address):
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: [(0, 0, 0, "", (address, 443))])
    with pytest.raises(ValueError):
        security.require_public_host("https://example.org/")


def test_token_is_never_a_file(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "tokenfile").write_text("x")
    for bad in ("/etc/passwd", "tokenfile", "a\nb"):
        with pytest.raises(ValueError):
            security.check_token(bad)


def test_errors_do_not_contain_the_token(monkeypatch):
    monkeypatch.setenv("MASTODON_ACCESS_TOKEN", "s3cr3t-token")

    def boom():
        raise RuntimeError("bad s3cr3t-token")

    monkeypatch.setattr(server, "get_client", boom)
    with pytest.raises(Exception) as err:
        asyncio.run(server.mcp.call_tool("instance_info", {}))
    assert "s3cr3t-token" not in str(err.value) and "[redacted]" in str(err.value)


@pytest.mark.parametrize("data", [["x" * 100] * 5000, {"accounts": ["x" * 100] * 5000}, {"a": "x" * 500000}])
def test_output_cap(data):
    text = server.fmt(data)
    assert len(text) <= server.MAX_OUTPUT_CHARS
    assert json.loads(text)["truncated"] is True


def test_connected_peer_is_checked(monkeypatch):
    """DNS rebinding: the name passes the check, the connection goes inside."""
    listener = socket.create_server(("127.0.0.1", 0))
    monkeypatch.setattr(security, "require_public_host", lambda url: None)
    try:
        with pytest.raises(ValueError, match="non-public"):
            security.PublicOnlySession().get(f"https://127.0.0.1:{listener.getsockname()[1]}/", timeout=5)
    finally:
        listener.close()


def test_session_ignores_environment_and_plain_http():
    session = security.PublicOnlySession()
    assert session.trust_env is False
    with pytest.raises(Exception):
        session.get("http://example.org/")


@pytest.mark.parametrize("hashtag", ["../accounts", "a/b", "a?x=1", "a#b", "a%2fb", "a.b"])
def test_hashtag_cannot_change_the_path(monkeypatch, hashtag):
    monkeypatch.setattr(server, "get_client", lambda: pytest.fail("request sent"))
    with pytest.raises(Exception, match="pattern"):
        asyncio.run(server.mcp.call_tool("timeline_hashtag", {"hashtag": hashtag}))


def test_media_bytes_reach_the_library(monkeypatch, tmp_path):
    (tmp_path / "a.png").write_bytes(PNG)
    seen = {}

    class Client:
        def media_post(self, media, **kwargs):
            seen.update(kwargs, media=media)
            return {}

    monkeypatch.setenv("MASTODON_READ_ONLY", "false")
    monkeypatch.setenv("MASTODON_MEDIA_ROOT", str(tmp_path))
    monkeypatch.setattr(server, "get_client", Client)
    server.media_post("a.png")
    assert seen["media"] == PNG and seen["mime_type"] == "image/png" and seen["file_name"] == "a.png"
