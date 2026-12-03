![Packaging: deb](https://img.shields.io/badge/packaging-.deb-red?logo=debian&logoColor=white)
[![M8ven Score](https://m8ven.ai/badge/mcp/vitexsoftware-mastodon-mcp-server-1x4fu4)](https://m8ven.ai/mcp/vitexsoftware-mastodon-mcp-server-1x4fu4)


<p align="center">
  <img src="mastodon-mcp-server.svg" alt="mastodon-mcp-server" width="128">
</p>

# mcp-server-mastodon

A comprehensive MCP (Model Context Protocol) server for Mastodon integration. Enables AI assistants and other MCP clients to interact with Mastodon instances — read timelines, post statuses, manage accounts, search, and more.

## Features

- **Timelines**: home, local, public, hashtag
- **Statuses**: post, delete, favourite, reblog, bookmark
- **Accounts**: follow, unfollow, block, mute, relationships, profile update
- **Notifications**: read, dismiss individual or all
- **Search**: accounts, statuses, hashtags
- **Trending**: tags, statuses, links
- **Lists**: create, delete, manage members
- **Media**: upload attachments
- **Polls**: vote
- **Read-only mode**: safe browsing without write access
- **STDIO and HTTP transports**: works with any MCP-compatible client

## Installation

### Debian 13+ / Ubuntu 24+

```bash
apt install mcp-server-mastodon
apt install mcprack-mcp-server-mastodon   # optional: register in mcprack
```

### pip

```bash
pip install mcp-server-mastodon
```

### From source

```bash
git clone https://github.com/VitexSoftware/mcp-server-mastodon.git
cd mcp-server-mastodon
pip install -e .
```

## Configuration

Copy `.env.example` to `.env` and fill in your credentials:

```bash
cp .env.example .env
```

| Variable | Required | Secret | Default | Description |
|---|---|---|---|---|
| `MASTODON_INSTANCE` | yes | no | — | Mastodon instance: host name or https URL, e.g. https://mastodon.social |
| `MASTODON_ACCESS_TOKEN` | yes | yes | — | Access token of your account (Preferences > Development > New application) |
| `MASTODON_READ_ONLY` | no | no | true | Offer only reading tools; set to false to allow posting and other changes |
| `READ_ONLY` | no | no | — | Deprecated name of MASTODON_READ_ONLY, used only when that one is not set |
| `MASTODON_MEDIA_ROOT` | no | no | — | Absolute path of the directory media_post may upload from; unset disables uploads |
| `MASTODON_MCP_TRANSPORT` | no | no | stdio | MCP transport |
| `MASTODON_MCP_HOST` | no | no | 127.0.0.1 | Bind address of the HTTP transport |
| `MASTODON_MCP_PORT` | no | no | 8000 | Port of the HTTP transport |
| `MASTODON_MCP_STATELESS_HTTP` | no | no | false | Disable HTTP session state |
| `DEBUG` | no | no | false | Verbose logging to stderr |

The instance must be a public https host. In read-only mode (the default) write tools are not registered at all.

### Getting an Access Token

1. Go to your Mastodon instance → **Preferences → Development → New application**
2. Grant required scopes: `read`, `write`, `follow`
3. Copy the **Your access token** value

## Client Setup

### Claude Code (CLI)

```bash
claude mcp add --scope user mastodon /usr/bin/mcp-server-mastodon \
  -e MASTODON_INSTANCE=mastodon.social \
  -e MASTODON_ACCESS_TOKEN=your-token-here
```

### Claude Desktop

`~/.config/claude/claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "mastodon": {
      "command": "mcp-server-mastodon",
      "env": {
        "MASTODON_INSTANCE": "https://mastodon.social",
        "MASTODON_ACCESS_TOKEN": "your-token-here"
      }
    }
  }
}
```

### Warp Terminal

`~/.warp/mcp_config.json`:

```json
{
  "mcpServers": {
    "mastodon": {
      "command": "/usr/bin/mcp-server-mastodon",
      "args": [],
      "env": {
        "MASTODON_INSTANCE": "https://mastodon.social",
        "MASTODON_ACCESS_TOKEN": "your-token-here"
      }
    }
  }
}
```

### VSCode (GitHub Copilot / Continue)

`~/.config/Code/User/mcp.json`:

```json
{
  "servers": {
    "MastodonMCP": {
      "type": "stdio",
      "command": "/usr/bin/mcp-server-mastodon",
      "args": [],
      "env": {
        "MASTODON_INSTANCE": "https://mastodon.social",
        "MASTODON_ACCESS_TOKEN": "your-token-here"
      }
    }
  }
}
```

### Hermes (CLI)

If installed as a binary package

```bash
hermes mcp add mastodon --command /usr/bin/mastodon-mcp \
  --env MASTODON_INSTANCE=mastodon.social \
  --env MASTODON_ACCESS_TOKEN=your-token-here
```

If installed from source and for development purpose

```bash
hermes mcp add mastodon --command /fullpath/mastodon_mcp_server/.venv/bin/mastodon-mcp \
  --env MASTODON_INSTANCE=mastodon.social \
  --env MASTODON_ACCESS_TOKEN=your-token-here
```

or directly edit ~/.hermes/config.yaml and add the following to your configuration YAML in the section mcp_servers

```yaml
mcp_servers:
  mastodon:
    command: /usr/bin/mastodon-mcp
    args: []
    env:
      MASTODON_INSTANCE: "https://mastodon.social"
      MASTODON_ACCESS_TOKEN: "your-token-here"
    enabled: true
```

### Hermes Desktop

Add in the Settings > MCP a New server

* **Name**: mastodon-mcp

* **Server JSON**:
```json
{
  "command": "/usr/bin/mastodon-mcp",
  "args": [],
  "env": {
    "MASTODON_INSTANCE": "https://mastodon.social",
    "MASTODON_ACCESS_TOKEN": "your-token-here"
  },
  "disabled": false
}
```

### HTTP transport (any MCP client)

```bash
MASTODON_MCP_TRANSPORT=streamable-http mcp-server-mastodon
```

## Usage

```text
usage: mcp-server-mastodon [-h] [--version]

Model Context Protocol server for Mastodon integration.

options:
  -h, --help  show this help message and exit
  --version   show program's version number and exit

Environment variables:
  MASTODON_INSTANCE          Mastodon instance URL (required)
  MASTODON_ACCESS_TOKEN      OAuth access token (required)
  MASTODON_MCP_TRANSPORT     Transport mode: stdio (default) or streamable-http
  MASTODON_MCP_HOST          HTTP bind address (default: 127.0.0.1)
  MASTODON_MCP_PORT          HTTP port (default: 8000)
  MASTODON_MCP_STATELESS_HTTP  Disable HTTP session state (default: false)
  MASTODON_READ_ONLY         Register only read-only tools (default: true)
  READ_ONLY                  Deprecated name of MASTODON_READ_ONLY
  MASTODON_MEDIA_ROOT        Directory media_post may upload from (unset: disabled)
  DEBUG                      Enable verbose logging (default: false)
```

## Available Tools

### Instance

| Tool            | Description                                |
| --------------- | ------------------------------------------ |
| `instance_info` | Instance name, description, version, rules |

### Accounts

| Tool                                      | Description                                 |
| ----------------------------------------- | ------------------------------------------- |
| `account_verify`                          | Own profile                                 |
| `account_get`                             | Account by numeric ID                       |
| `account_search`                          | Search accounts by username or display name |
| `account_statuses`                        | Posts by an account                         |
| `account_followers` / `account_following` | Social graph                                |
| `account_follow` / `account_unfollow`     | Follow management                           |
| `account_block` / `account_unblock`       | Block management                            |
| `account_mute` / `account_unmute`         | Mute management                             |
| `account_relationships`                   | Relationship to one or more accounts        |
| `account_update`                          | Update own display name, bio, locked status |

### Timelines

| Tool               | Description                       |
| ------------------ | --------------------------------- |
| `timeline_home`    | Home timeline (followed accounts) |
| `timeline_local`   | Local instance public timeline    |
| `timeline_public`  | Federated public timeline         |
| `timeline_hashtag` | Statuses with a specific hashtag  |

### Statuses

| Tool                                           | Description                                               |
| ---------------------------------------------- | --------------------------------------------------------- |
| `status_get`                                   | Single status by ID                                       |
| `status_context`                               | Thread ancestors and descendants                          |
| `status_post`                                  | Post a new status (supports CW, visibility, media, polls) |
| `status_delete`                                | Delete own status                                         |
| `status_favourite` / `status_unfavourite`      | Favourite management                                      |
| `status_reblog` / `status_unreblog`            | Boost management                                          |
| `status_bookmark` / `status_unbookmark`        | Bookmark management                                       |
| `status_favourited_by` / `status_reblogged_by` | Who engaged with a status                                 |

### Notifications

| Tool                   | Description                             |
| ---------------------- | --------------------------------------- |
| `notifications_get`    | List notifications (filterable by type) |
| `notification_dismiss` | Dismiss a single notification           |
| `notifications_clear`  | Clear all notifications                 |

### Search & Discovery

| Tool                | Description                             |
| ------------------- | --------------------------------------- |
| `search`            | Search accounts, statuses, and hashtags |
| `trending_tags`     | Trending hashtags                       |
| `trending_statuses` | Trending statuses                       |
| `trending_links`    | Trending links/articles                 |
| `directory`         | Browse the instance profile directory   |

### Collections

| Tool         | Description             |
| ------------ | ----------------------- |
| `favourites` | Own favourited statuses |
| `bookmarks`  | Own bookmarked statuses |
| `mutes`      | Muted accounts          |
| `blocks`     | Blocked accounts        |

### Lists

| Tool                                         | Description             |
| -------------------------------------------- | ----------------------- |
| `lists_get`                                  | All lists               |
| `list_accounts`                              | Accounts in a list      |
| `list_create` / `list_delete`                | Create/delete lists     |
| `list_accounts_add` / `list_accounts_delete` | Add/remove list members |

### Polls

| Tool        | Description    |
| ----------- | -------------- |
| `poll_vote` | Vote in a poll |

### Follow Requests

| Tool                                                 | Description             |
| ---------------------------------------------------- | ----------------------- |
| `follow_requests`                                    | Pending follow requests |
| `follow_request_authorize` / `follow_request_reject` | Accept/reject requests  |

### Media

| Tool         | Description                         |
| ------------ | ----------------------------------- |
| `media_post` | Upload image/video/audio attachment |

## Tool annotation classes

| Class | Meaning | Tools |
|---|---|---|
| READ_ONLY | reads only | `instance_info`, `account_verify`, `account_get`, `account_search`, `account_statuses`, `account_followers`, `account_following`, `account_relationships`, `timeline_home`, `timeline_local`, `timeline_public`, `timeline_hashtag`, `status_get`, `status_context`, `status_favourited_by`, `status_reblogged_by`, `notifications_get`, `search`, `trending_tags`, `trending_statuses`, `trending_links`, `favourites`, `bookmarks`, `lists_get`, `list_accounts`, `follow_requests`, `mutes`, `blocks`, `directory` |
| ASSIGN | non-destructive, idempotent | `account_follow`, `account_mute`, `status_favourite`, `status_bookmark`, `list_accounts_add`, `follow_request_authorize` |
| CREATE | non-destructive, not idempotent | `list_create` |
| MUTATE | destructive, idempotent | `account_unfollow`, `account_unmute`, `account_block`, `account_unblock`, `account_update`, `status_delete`, `status_unfavourite`, `status_reblog`, `status_unreblog`, `status_unbookmark`, `notification_dismiss`, `notifications_clear`, `list_delete`, `list_accounts_delete`, `follow_request_reject` |
| EXTERNAL | destructive, not idempotent; confirm with the user | `status_post`, `poll_vote`, `media_post` |

## Future Tools (Mastodon.py ≥ 2.x / Mastodon server ≥ 3.5)

The following tools are implemented but commented out in `server.py`. Uncomment them when your distribution ships `python3-mastodon >= 2.0.1` (already available on Debian 13/trixie):

| Tool                         | Requirement                      |
| ---------------------------- | -------------------------------- |
| `status_update`              | Edit a status (server 3.5+)      |
| `status_history`             | Edit history (server 3.5+)       |
| `status_source`              | Plain-text source for editing    |
| `status_translate`           | Translate a status (server 4.0+) |
| `conversations`              | Direct-message conversations     |
| `scheduled_statuses`         | List scheduled posts             |
| `scheduled_status_update`    | Reschedule a post                |
| `scheduled_status_delete`    | Cancel a scheduled post          |
| `notifications_unread_count` | Unread notification count        |

## Testing

```bash
pytest

# Offline (tool registration + helper functions + version check)
python3 scripts/test_server.py

# With live instance (basic connectivity)
MASTODON_INSTANCE=https://mastodon.social \
MASTODON_ACCESS_TOKEN=your-token \
python3 scripts/test_server.py
```

### Live capability scenario

`tests/live_capability_scenario.py` exercises every registered read-only tool against a real Mastodon instance and verifies that write tools refuse with a clear error when `MASTODON_READ_ONLY=true` (the default).

```bash
# Env-based (recommended)
MASTODON_INSTANCE=https://f.cz \
MASTODON_ACCESS_TOKEN=your-token \
MASTODON_READ_ONLY=true \
  python3 tests/live_capability_scenario.py --json-out /tmp/mastodon-live.json

# Or pass credentials as flags
python3 tests/live_capability_scenario.py \
  --instance https://f.cz \
  --access-token "$MASTODON_ACCESS_TOKEN" \
  --json-out /tmp/mastodon-live.json
```

What it checks:

- MCP tool catalog registration (callable present for every tool)
- Annotation vs `validate_write()` consistency (`readOnlyHint=False` tools must guard writes)
- Every read-only tool against the live API (instance, account, timelines, statuses, search, trending, lists, mutes/blocks, directory, …)
- Every write tool under `MASTODON_READ_ONLY=true` (must raise / refuse; never mutate)

Exit code is `0` only when every non-skipped check passes. Use `--json-out` for a machine-readable report. `--allow-writes` skips the write guards (does not exercise mutating calls).

## Architecture

The server is built on [FastMCP](https://gofastmcp.com/) (`python3-fastmcp`) and [Mastodon.py](https://github.com/halcy/Mastodon.py). Tools are registered with MCP annotations (`readOnlyHint`, `destructiveHint`, `idempotentHint`, `openWorldHint`). Write tools call `validate_write()`, which refuses when `MASTODON_READ_ONLY` is enabled (default: `true`).

## Citation

This project is built on [Mastodon.py](https://github.com/halcy/Mastodon.py). If you use it in academic work, please cite:

```bibtex
@article{Diener2026,
  author  = {Diener, Lorenz and Delcourt, Corentin},
  title   = {Mastodon.py: A Python library for the Mastodon API},
  journal = {Journal of Open Source Software},
  year    = {2026},
  volume  = {11},
  number  = {120},
  pages   = {8946},
  doi     = {10.21105/joss.08946},
  url     = {https://doi.org/10.21105/joss.08946}
}
```

See [Mastodon.py's CITATION.cff](https://github.com/halcy/Mastodon.py/blob/master/CITATION.cff) for details.

## License

MIT — Vítězslav Dvořák <info@vitexsoftware.cz>

---
For AI agents contributing to this project, please refer to [AGENTS.md](AGENTS.md) for coding standards and development workflow.
