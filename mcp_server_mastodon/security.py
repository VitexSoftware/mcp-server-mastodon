"""Input and network safeguards of the Mastodon MCP server."""

import ipaddress
import os
import re
import socket
from pathlib import Path
from typing import Optional
from urllib.parse import urlsplit

import requests

MEDIA_MAX_BYTES = 100 * 1024 * 1024
_TOKEN = re.compile(r"^[A-Za-z0-9._~+=-]{8,512}$")


def normalize_instance(value: str) -> str:
    """Return https://host[:port] for a configured instance name or URL."""
    value = value.strip()
    if "://" not in value:
        value = "https://" + value
    try:
        parsed = urlsplit(value)
        port = parsed.port
    except ValueError:
        raise ValueError("MASTODON_INSTANCE is not a valid URL") from None
    if parsed.scheme != "https":
        raise ValueError("MASTODON_INSTANCE must use https")
    if "@" in parsed.netloc:
        raise ValueError("MASTODON_INSTANCE must not contain credentials")
    if not parsed.hostname or parsed.path not in ("", "/") or parsed.query or parsed.fragment:
        raise ValueError("MASTODON_INSTANCE must be a host name or https://host")
    host = f"[{parsed.hostname}]" if ":" in parsed.hostname else parsed.hostname
    return f"https://{host}" + (f":{port}" if port else "")


def check_token(token: str) -> str:
    """Reject values Mastodon.py would interpret as a file to read."""
    if not _TOKEN.match(token) or os.path.exists(token):
        raise ValueError("MASTODON_ACCESS_TOKEN is not a valid access token")
    return token


def require_public_host(url: str) -> None:
    """Refuse a URL that does not resolve exclusively to public addresses."""
    parsed = urlsplit(url)
    if parsed.scheme != "https" or not parsed.hostname:
        raise ValueError("Only https URLs are allowed")
    try:
        infos = socket.getaddrinfo(parsed.hostname, parsed.port or 443, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError):
        raise ValueError("The Mastodon host name cannot be resolved") from None
    for info in infos:
        address = ipaddress.ip_address(info[4][0].split("%")[0])
        address = getattr(address, "ipv4_mapped", None) or address
        if not address.is_global or address.is_multicast:
            raise ValueError("The Mastodon host resolves to a non-public address")


class PublicOnlySession(requests.Session):
    """Checks the target of every request, redirects included."""

    def send(self, request, **kwargs):
        require_public_host(request.url)
        return super().send(request, **kwargs)


def _is_media(head: bytes) -> bool:
    return (
        head.startswith((
            b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff", b"GIF87a", b"GIF89a",
            b"OggS", b"fLaC", b"ID3", b"\x1aE\xdf\xa3",
            b"\xff\xfb", b"\xff\xf3", b"\xff\xf2", b"\xff\xf1", b"\xff\xf9",
        ))
        or (head[:4] == b"RIFF" and head[8:12] in (b"WEBP", b"WAVE", b"AVI "))
        or head[4:8] == b"ftyp"
    )


def resolve_media(file_path: str, root: Optional[str]) -> str:
    """Return the real path of an uploadable media file under `root`."""
    if not root:
        raise ValueError("Media upload is disabled: MASTODON_MEDIA_ROOT is not set")
    base = Path(root)
    if not base.is_absolute():
        raise ValueError("MASTODON_MEDIA_ROOT must be an absolute path")
    base = base.resolve()
    if base == Path(base.anchor) or not base.is_dir():
        raise ValueError("MASTODON_MEDIA_ROOT must be an existing directory other than /")
    path = (base / file_path).resolve()
    if not path.is_relative_to(base):
        raise ValueError("The file is outside MASTODON_MEDIA_ROOT")
    if not path.is_file():
        raise ValueError("The media file does not exist")
    if path.stat().st_size > MEDIA_MAX_BYTES:
        raise ValueError("The media file is too large")
    # The content check matters as much as the root: MASTODON_MEDIA_ROOT can
    # come from a user's own configuration on a shared host.
    with path.open("rb") as handle:
        if not _is_media(handle.read(16)):
            raise ValueError("The file is not a supported image, video or audio file")
    return str(path)
