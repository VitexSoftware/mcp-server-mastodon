"""Deprecated alias: use mcp_server_mastodon.server."""

import sys

from mcp_server_mastodon import server as _server

if __name__ == "__main__":
    _server.main()
else:
    sys.modules[__name__] = _server
