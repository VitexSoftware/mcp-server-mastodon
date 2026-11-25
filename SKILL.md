---
name: mastodon
description: Read and post on Mastodon through the mcp-server-mastodon MCP server. Use for timelines, searching accounts or hashtags, notifications, posting a status, and managing follows, lists, mutes or blocks.
---

# Mastodon

- Read first: `account_verify` tells whose account is connected, `status_context` shows a thread before replying.
- IDs come from other tools (`account_search`, `search`, timelines); never guess them.
- Write tools exist only when the server runs with `MASTODON_READ_ONLY=false`. If they are missing, say so instead of working around it.
- Show the exact text and visibility and get the user's confirmation before `status_post`, `status_reblog`, `poll_vote`, and any deletion, block or profile change.
- To attach media call `media_post` first (with alt text), then pass its `id` in `media_ids`. Files must be inside `MASTODON_MEDIA_ROOT`.
- A result with `"truncated": true` is incomplete; ask for a lower `limit`.
