# Changelog

## 1.1.0 - 2026-11-25

- Add server.json: mcprack now shows and offers the configuration parameters.
- MASTODON_READ_ONLY (default true) replaces READ_ONLY, which still works; write tools are not registered in read-only mode. The companion sets MASTODON_READ_ONLY=true, which takes precedence over READ_ONLY=false and is set again on every upgrade; enable writing with MASTODON_READ_ONLY=false in a user override.
- Security: media_post uploads only real media files from MASTODON_MEDIA_ROOT (disabled when unset); the instance must be a public https host; an access token is never treated as a file name; request timeout, output limit, token redaction.
- Shared tool annotations, validated and described tool parameters.
- Rename module, binary and Python distribution to mcp-server-mastodon; the mastodon-mcp command and mastodon_mcp_server module remain as aliases.
- Require fastmcp 4.1.4.

## 1.0.6 - 2026-09-21

- Rename the package mastodon-mcp-server to mcp-server-mastodon.
