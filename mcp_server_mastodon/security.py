"""Input and network safeguards of the Mastodon MCP server."""

import ipaddress
import os
import re
import socket
import stat
from pathlib import Path
from typing import Optional, Tuple
from urllib.parse import urlsplit

import requests
from requests.adapters import HTTPAdapter
from urllib3.connection import HTTPSConnection
from urllib3.connectionpool import HTTPSConnectionPool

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


def require_public_address(value: str) -> None:
    address = ipaddress.ip_address(value.split("%")[0])
    address = getattr(address, "ipv4_mapped", None) or address
    if not address.is_global or address.is_multicast:
        raise ValueError("The Mastodon host resolves to a non-public address")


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
        require_public_address(info[4][0])


class _PublicConnection(HTTPSConnection):
    """Checks the connected peer before TLS, so DNS rebinding does not help."""

    def _new_conn(self):
        sock = super()._new_conn()
        try:
            require_public_address(sock.getpeername()[0])
        except (OSError, ValueError):
            sock.close()
            raise
        return sock


class _PublicPool(HTTPSConnectionPool):
    ConnectionCls = _PublicConnection


class _PublicAdapter(HTTPAdapter):
    def init_poolmanager(self, *args, **kwargs):
        super().init_poolmanager(*args, **kwargs)
        self.poolmanager.pool_classes_by_scheme = {"https": _PublicPool}


class PublicOnlySession(requests.Session):
    """Session for public https hosts only, redirects included.

    Proxies and netrc from the environment are ignored: with a proxy the
    connected peer would not be the Mastodon host.
    """

    def __init__(self):
        super().__init__()
        self.trust_env = False
        self.adapters.clear()
        self.mount("https://", _PublicAdapter())

    def send(self, request, **kwargs):
        require_public_host(request.url)
        return super().send(request, **kwargs)


def _media_type(head: bytes) -> Optional[str]:
    for magic, mime in (
        (b"\x89PNG\r\n\x1a\n", "image/png"),
        (b"\xff\xd8\xff", "image/jpeg"),
        (b"GIF87a", "image/gif"),
        (b"GIF89a", "image/gif"),
        (b"OggS", "audio/ogg"),
        (b"fLaC", "audio/flac"),
        (b"ID3", "audio/mpeg"),
        (b"\x1aE\xdf\xa3", "video/webm"),
        (b"\xff\xfb", "audio/mpeg"),
        (b"\xff\xf3", "audio/mpeg"),
        (b"\xff\xf2", "audio/mpeg"),
        (b"\xff\xf1", "audio/aac"),
        (b"\xff\xf9", "audio/aac"),
    ):
        if head.startswith(magic):
            return mime
    if head[:4] == b"RIFF":
        return {b"WEBP": "image/webp", b"WAVE": "audio/wav", b"AVI ": "video/x-msvideo"}.get(head[8:12])
    if head[4:8] == b"ftyp":
        return {
            b"heic": "image/heic", b"heix": "image/heic", b"mif1": "image/heif",
            b"avif": "image/avif", b"M4A ": "audio/mp4", b"qt  ": "video/quicktime",
        }.get(head[8:12], "video/mp4")
    return None


def read_media(file_path: str, root: Optional[str]) -> Tuple[bytes, str, str]:
    """Return (content, mime type, file name) of a media file under `root`.

    The path is walked without following symlinks and everything is checked
    and read on one descriptor, so the file cannot be swapped in between.
    """
    if not root:
        raise ValueError("Media upload is disabled: MASTODON_MEDIA_ROOT is not set")
    if not os.path.isabs(root):
        raise ValueError("MASTODON_MEDIA_ROOT must be an absolute path")
    base = Path(root).resolve()
    if base == Path(base.anchor) or not base.is_dir():
        raise ValueError("MASTODON_MEDIA_ROOT must be an existing directory other than /")
    relative = Path(file_path)
    if relative.is_absolute():
        for prefix in (Path(root), base):
            if relative.is_relative_to(prefix):
                relative = relative.relative_to(prefix)
                break
        else:
            raise ValueError("The file is outside MASTODON_MEDIA_ROOT")
    if not relative.parts or ".." in relative.parts or "\0" in file_path:
        raise ValueError("The file is outside MASTODON_MEDIA_ROOT")

    directory = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
    fd = None
    try:
        fd = os.open(base.anchor, directory)
        for part in base.parts[1:] + relative.parts[:-1]:
            parent, fd = fd, None
            try:
                fd = os.open(part, directory, dir_fd=parent)
            finally:
                os.close(parent)
        parent, fd = fd, None
        try:
            fd = os.open(relative.parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC, dir_fd=parent)
        finally:
            os.close(parent)
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise ValueError("The media file is not a regular file")
        if info.st_size > MEDIA_MAX_BYTES:
            raise ValueError("The media file is too large")
        with os.fdopen(fd, "rb") as handle:
            fd = None  # closed by handle
            content = handle.read(MEDIA_MAX_BYTES + 1)
    except OSError:
        raise ValueError("The media file cannot be opened (missing, unreadable or a symlink)") from None
    finally:
        if fd is not None:
            os.close(fd)
    if len(content) > MEDIA_MAX_BYTES:
        raise ValueError("The media file is too large")
    # The content check matters as much as the root: MASTODON_MEDIA_ROOT can
    # come from a user's own configuration on a shared host.
    mime = _media_type(content[:16])
    if mime is None:
        raise ValueError("The file is not a supported image, video or audio file")
    return content, mime, relative.name
