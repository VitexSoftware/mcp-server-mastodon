#!/usr/bin/env python3
"""
Mastodon MCP Server - Integration with Mastodon API using Mastodon.py

This server provides access to Mastodon social network functionality through
the Model Context Protocol (MCP), enabling AI assistants and other tools to
interact with Mastodon instances.

Author: Vítězslav Dvořák
License: MIT
"""

import argparse
import functools
import os
import json
import logging
from typing import Annotated, Any, Dict, List, Literal, Optional
from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from mastodon import Mastodon
from mcp.types import ToolAnnotations
from pydantic import Field
from dotenv import load_dotenv
from langdetect import detect, LangDetectException

from mcp_server_mastodon.security import (
    PublicOnlySession,
    check_token,
    normalize_instance,
    read_media,
)

load_dotenv()

logging.basicConfig(
    level=logging.INFO if os.getenv("DEBUG", "").lower() in ("true", "1", "yes") else logging.WARNING,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)

mcp = FastMCP("Mastodon MCP Server")

REQUEST_TIMEOUT = 30  # seconds
MAX_OUTPUT_CHARS = 100_000

READ_ONLY_ANNOTATIONS = ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=True)
CREATE_ANNOTATIONS = ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=False, open_world_hint=True)
ASSIGN_ANNOTATIONS = ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=True, open_world_hint=True)
MUTATE_ANNOTATIONS = ToolAnnotations(read_only_hint=False, destructive_hint=True, idempotent_hint=True, open_world_hint=True)
# Publishes or sends something that cannot be taken back reliably.
EXTERNAL_ANNOTATIONS = ToolAnnotations(read_only_hint=False, destructive_hint=True, idempotent_hint=False, open_world_hint=True)

# Not only digits: Pleroma/Akkoma IDs are alphanumeric. No "/" or ".", the
# value becomes part of the API path.
Id = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")]
Choice = Annotated[int, Field(ge=0, le=100)]
Visibility = Literal["public", "unlisted", "private", "direct"]
ReblogVisibility = Literal["public", "unlisted", "private"]
RepliesPolicy = Literal["followed", "list", "none"]
SearchType = Literal["accounts", "statuses", "hashtags"]
DirectoryOrder = Literal["active", "new"]

_client: Optional[Mastodon] = None


def get_client() -> Mastodon:
    global _client

    if _client is None:
        instance = os.getenv("MASTODON_INSTANCE")
        access_token = os.getenv("MASTODON_ACCESS_TOKEN")

        if not instance:
            raise ValueError("MASTODON_INSTANCE environment variable is required")
        if not access_token:
            raise ValueError("MASTODON_ACCESS_TOKEN environment variable is required")

        instance = normalize_instance(instance)
        logger.info("Connecting to Mastodon instance: %s", instance)
        _client = Mastodon(
            access_token=check_token(access_token),
            api_base_url=instance,
            session=PublicOnlySession(),
            request_timeout=REQUEST_TIMEOUT,
            ratelimit_method="throw",
        )
        logger.info("Mastodon client initialized")

    return _client


def is_read_only() -> bool:
    """True unless write operations were explicitly enabled.

    READ_ONLY is the deprecated name of MASTODON_READ_ONLY.
    """
    value = os.getenv("MASTODON_READ_ONLY") or os.getenv("READ_ONLY") or "true"
    return value.strip().lower() not in ("false", "0", "no", "off")


def validate_write() -> None:
    if is_read_only():
        raise ValueError("Server is in read-only mode - write operations are not allowed")


def redact(text: str) -> str:
    token = os.getenv("MASTODON_ACCESS_TOKEN")
    return text.replace(token, "[redacted]") if token else text


def tool(title: str, annotations: ToolAnnotations):
    """Register a tool; mutating tools are left out in read-only mode.

    The undecorated function is returned so it stays directly callable.
    """
    def decorate(fn):
        @functools.wraps(fn)
        def safe(*args, **kwargs):
            try:
                return fn(*args, **kwargs)
            except Exception as exc:
                logger.debug("%s failed: %s", fn.__name__, type(exc).__name__)
                raise ToolError(redact(str(exc))[:2000] or type(exc).__name__) from None

        if annotations.read_only_hint or not is_read_only():
            mcp.tool(title=title, annotations=annotations)(safe)
        return fn
    return decorate


def _dump(data: Any) -> str:
    return json.dumps(data, indent=2, default=str, ensure_ascii=False)


def fmt(data: Any) -> str:
    """Serialise a result as JSON, shortened to MAX_OUTPUT_CHARS.

    A shortened result stays valid JSON and carries "truncated": true.
    """
    text = _dump(data)
    if len(text) <= MAX_OUTPUT_CHARS:
        return text
    if isinstance(data, list):
        result = {"truncated": True, "total": len(data), "items": list(data)}
    elif isinstance(data, dict):
        result = {"truncated": True, **{k: list(v) if isinstance(v, list) else v for k, v in data.items()}}
    else:
        result = {}
    while len(text := _dump(result)) > MAX_OUTPUT_CHARS:
        lists = [v for v in result.values() if isinstance(v, list) and v]
        if not lists:
            break
        longest = max(lists, key=len)
        del longest[len(longest) // 2:]
    if result and len(text) <= MAX_OUTPUT_CHARS:
        return text
    return _dump({"truncated": True, "preview": _dump(data)[:MAX_OUTPUT_CHARS // 4]})


def detect_language(text: str) -> Optional[str]:
    """Best-effort ISO 639-1 language detection for status text.

    Returns None if detection isn't possible (empty input, or the
    detector's own failure) so callers can fall back to Mastodon's
    default behavior.
    """
    stripped = text.strip()
    if not stripped:
        return None
    try:
        return detect(stripped)
    except LangDetectException:
        return None


# ─── INSTANCE ────────────────────────────────────────────────────────────────

@tool("Instance Info", READ_ONLY_ANNOTATIONS)
def instance_info() -> str:
    """Get information about the connected Mastodon instance.

    Returns:
        str: JSON with instance name, description, version, rules, etc.
    """
    client = get_client()
    return fmt(client.instance())


# ─── ACCOUNT ─────────────────────────────────────────────────────────────────

@tool("Account Verify", READ_ONLY_ANNOTATIONS)
def account_verify() -> str:
    """Get the authenticated account's own profile.

    Returns:
        str: JSON with account id, username, display_name, followers_count, etc.
    """
    client = get_client()
    return fmt(client.account_verify_credentials())


@tool("Account Get", READ_ONLY_ANNOTATIONS)
def account_get(
    account_id: Annotated[Id, Field(description='Numeric account ID.')],
) -> str:
    """Get a Mastodon account by its numeric ID.

    Returns:
        str: JSON with account details.
    """
    client = get_client()
    return fmt(client.account(account_id))


@tool("Account Search", READ_ONLY_ANNOTATIONS)
def account_search(
    query: Annotated[str, Field(description='Search string (username or display name).', min_length=1, max_length=500)],
    limit: Annotated[int, Field(description='Maximum number of results (default 10, max 80).', ge=1, le=80)] = 10,
    resolve: Annotated[bool, Field(description='Whether to resolve non-local accounts (default False).')] = False,
) -> str:
    """Search for accounts by username or display name.

    Returns:
        str: JSON list of matching accounts.
    """
    client = get_client()
    return fmt(client.account_search(query, limit=limit, resolve=resolve))


@tool("Account Statuses", READ_ONLY_ANNOTATIONS)
def account_statuses(
    account_id: Annotated[Id, Field(description='Numeric account ID.')],
    limit: Annotated[int, Field(description='Maximum number of results (default 20, max 40).', ge=1, le=40)] = 20,
    only_media: Annotated[bool, Field(description='Only return statuses with media (default False).')] = False,
    exclude_replies: Annotated[bool, Field(description='Exclude replies (default False).')] = False,
    exclude_reblogs: Annotated[bool, Field(description='Exclude reblogs (default False).')] = False,
) -> str:
    """Get statuses posted by a specific account.

    Returns:
        str: JSON list of statuses.
    """
    client = get_client()
    return fmt(client.account_statuses(
        account_id,
        limit=limit,
        only_media=only_media,
        exclude_replies=exclude_replies,
        exclude_reblogs=exclude_reblogs,
    ))


@tool("Account Followers", READ_ONLY_ANNOTATIONS)
def account_followers(
    account_id: Annotated[Id, Field(description='Numeric account ID.')],
    limit: Annotated[int, Field(description='Maximum number of results (default 40, max 80).', ge=1, le=80)] = 40,
) -> str:
    """Get followers of an account.

    Returns:
        str: JSON list of follower accounts.
    """
    client = get_client()
    return fmt(client.account_followers(account_id, limit=limit))


@tool("Account Following", READ_ONLY_ANNOTATIONS)
def account_following(
    account_id: Annotated[Id, Field(description='Numeric account ID.')],
    limit: Annotated[int, Field(description='Maximum number of results (default 40, max 80).', ge=1, le=80)] = 40,
) -> str:
    """Get accounts that a given account follows.

    Returns:
        str: JSON list of followed accounts.
    """
    client = get_client()
    return fmt(client.account_following(account_id, limit=limit))


@tool("Account Follow", ASSIGN_ANNOTATIONS)
def account_follow(
    account_id: Annotated[Id, Field(description='Numeric account ID to follow.')],
) -> str:
    """Follow an account.

    Returns:
        str: JSON with the resulting relationship.
    """
    validate_write()
    client = get_client()
    return fmt(client.account_follow(account_id))


@tool("Account Unfollow", MUTATE_ANNOTATIONS)
def account_unfollow(
    account_id: Annotated[Id, Field(description='Numeric account ID to unfollow.')],
) -> str:
    """Unfollow an account.

    Returns:
        str: JSON with the resulting relationship.
    """
    validate_write()
    client = get_client()
    return fmt(client.account_unfollow(account_id))


@tool("Account Mute", ASSIGN_ANNOTATIONS)
def account_mute(
    account_id: Annotated[Id, Field(description='Numeric account ID to mute.')],
) -> str:
    """Mute an account.

    Returns:
        str: JSON with the resulting relationship.
    """
    validate_write()
    client = get_client()
    return fmt(client.account_mute(account_id))


@tool("Account Unmute", MUTATE_ANNOTATIONS)
def account_unmute(
    account_id: Annotated[Id, Field(description='Numeric account ID to unmute.')],
) -> str:
    """Unmute an account.

    Returns:
        str: JSON with the resulting relationship.
    """
    validate_write()
    client = get_client()
    return fmt(client.account_unmute(account_id))


@tool("Account Block", MUTATE_ANNOTATIONS)
def account_block(
    account_id: Annotated[Id, Field(description='Numeric account ID to block.')],
) -> str:
    """Block an account.

    Ask the user for confirmation first.

    Returns:
        str: JSON with the resulting relationship.
    """
    validate_write()
    client = get_client()
    return fmt(client.account_block(account_id))


@tool("Account Unblock", MUTATE_ANNOTATIONS)
def account_unblock(
    account_id: Annotated[Id, Field(description='Numeric account ID to unblock.')],
) -> str:
    """Unblock an account.

    Returns:
        str: JSON with the resulting relationship.
    """
    validate_write()
    client = get_client()
    return fmt(client.account_unblock(account_id))


@tool("Account Relationships", READ_ONLY_ANNOTATIONS)
def account_relationships(
    account_ids: Annotated[List[Id], Field(description='List of numeric account IDs.', min_length=1, max_length=100)],
) -> str:
    """Get the authenticated user's relationship to one or more accounts.

    Returns:
        str: JSON list of relationship objects.
    """
    client = get_client()
    return fmt(client.account_relationships(account_ids))


@tool("Account Update", MUTATE_ANNOTATIONS)
def account_update(
    display_name: Annotated[Optional[str], Field(description='New display name.', max_length=10000)] = None,
    note: Annotated[Optional[str], Field(description='New bio/note (profile description).', max_length=10000)] = None,
    bot: Annotated[Optional[bool], Field(description='Mark account as a bot (True/False).')] = None,
    locked: Annotated[Optional[bool], Field(description='Require approval for follow requests (True/False).')] = None,
) -> str:
    """Update the authenticated account's profile.

    Ask the user for confirmation first.

    Returns:
        str: JSON with updated account details.
    """
    validate_write()
    client = get_client()
    kwargs: Dict[str, Any] = {}
    if display_name is not None:
        kwargs["display_name"] = display_name
    if note is not None:
        kwargs["note"] = note
    if bot is not None:
        kwargs["bot"] = bot
    if locked is not None:
        kwargs["locked"] = locked
    return fmt(client.account_update_credentials(**kwargs))


# ─── TIMELINE ─────────────────────────────────────────────────────────────────

@tool("Timeline Home", READ_ONLY_ANNOTATIONS)
def timeline_home(
    limit: Annotated[int, Field(description='Maximum number of statuses (default 20, max 40).', ge=1, le=40)] = 20,
) -> str:
    """Get the authenticated user's home timeline.

    Returns:
        str: JSON list of statuses from followed accounts.
    """
    client = get_client()
    return fmt(client.timeline_home(limit=limit))


@tool("Timeline Local", READ_ONLY_ANNOTATIONS)
def timeline_local(
    limit: Annotated[int, Field(description='Maximum number of statuses (default 20, max 40).', ge=1, le=40)] = 20,
) -> str:
    """Get the local (instance) public timeline.

    Returns:
        str: JSON list of public statuses from the local instance.
    """
    client = get_client()
    return fmt(client.timeline_local(limit=limit))


@tool("Timeline Public", READ_ONLY_ANNOTATIONS)
def timeline_public(
    limit: Annotated[int, Field(description='Maximum number of statuses (default 20, max 40).', ge=1, le=40)] = 20,
    remote: Annotated[bool, Field(description='Only show remote statuses (default False).')] = False,
) -> str:
    """Get the federated public timeline.

    Returns:
        str: JSON list of public federated statuses.
    """
    client = get_client()
    return fmt(client.timeline_public(limit=limit, remote=remote))


@tool("Timeline Hashtag", READ_ONLY_ANNOTATIONS)
def timeline_hashtag(
    hashtag: Annotated[str, Field(description='Hashtag to search (without the # prefix).', pattern=r'^\w{1,200}$')],
    limit: Annotated[int, Field(description='Maximum number of statuses (default 20, max 40).', ge=1, le=40)] = 20,
    local: Annotated[bool, Field(description='Only show statuses from the local instance (default False).')] = False,
) -> str:
    """Get statuses with a specific hashtag.

    Returns:
        str: JSON list of statuses with the hashtag.
    """
    client = get_client()
    return fmt(client.timeline_hashtag(hashtag, limit=limit, local=local))


# ─── STATUSES ────────────────────────────────────────────────────────────────

@tool("Status Get", READ_ONLY_ANNOTATIONS)
def status_get(
    status_id: Annotated[Id, Field(description='Numeric status ID.')],
) -> str:
    """Get a single status by ID.

    Returns:
        str: JSON with status details.
    """
    client = get_client()
    return fmt(client.status(status_id))


@tool("Status Context", READ_ONLY_ANNOTATIONS)
def status_context(
    status_id: Annotated[Id, Field(description='Numeric status ID.')],
) -> str:
    """Get ancestors and descendants of a status (thread context).

    Returns:
        str: JSON with 'ancestors' and 'descendants' lists.
    """
    client = get_client()
    return fmt(client.status_context(status_id))


@tool("Status Post", EXTERNAL_ANNOTATIONS)
def status_post(
    status: Annotated[Optional[str], Field(description='Text content of the status (preferred argument name).', max_length=100000)] = None,
    content: Annotated[Optional[str], Field(description='Backward-compatible alias for status text.', max_length=100000)] = None,
    visibility: Annotated[Visibility, Field(description="'public', 'unlisted', 'private', or 'direct' (default 'public').")] = "public",
    spoiler_text: Annotated[Optional[str], Field(description='Content warning / spoiler text shown before the status.', max_length=10000)] = None,
    in_reply_to_id: Annotated[Optional[Id], Field(description='Numeric ID of the status to reply to.')] = None,
    sensitive: Annotated[bool, Field(description='Mark media as sensitive (default False).')] = False,
    language: Annotated[Optional[str], Field(description="ISO 639-1 language code (e.g. 'en', 'cs'). If omitted, the language is auto-detected from 'status'/'content'.", max_length=10000)] = None,
    media_ids: Annotated[Optional[List[Id]], Field(description='List of media attachment IDs to attach.')] = None,
) -> str:
    """Post a new status (toot).

    Ask the user for confirmation first.

    Returns:
        str: JSON with the newly created status.
    """
    validate_write()
    text = status if status is not None else content
    if not text:
        raise ValueError("Either 'status' or 'content' must be provided")

    if language is None:
        language = detect_language(text)

    client = get_client()
    return fmt(client.status_post(
        text,
        visibility=visibility,
        spoiler_text=spoiler_text,
        in_reply_to_id=in_reply_to_id,
        sensitive=sensitive,
        language=language,
        media_ids=media_ids,
    ))


@tool("Status Delete", MUTATE_ANNOTATIONS)
def status_delete(
    status_id: Annotated[Id, Field(description='Numeric ID of the status to delete.')],
) -> str:
    """Delete a status posted by the authenticated account.

    Ask the user for confirmation first.

    Returns:
        str: JSON with the deleted status.
    """
    validate_write()
    client = get_client()
    return fmt(client.status_delete(status_id))


@tool("Status Favourite", ASSIGN_ANNOTATIONS)
def status_favourite(
    status_id: Annotated[Id, Field(description='Numeric status ID.')],
) -> str:
    """Favourite (like) a status.

    Returns:
        str: JSON with the favourited status.
    """
    validate_write()
    client = get_client()
    return fmt(client.status_favourite(status_id))


@tool("Status Unfavourite", MUTATE_ANNOTATIONS)
def status_unfavourite(
    status_id: Annotated[Id, Field(description='Numeric status ID.')],
) -> str:
    """Remove a favourite from a status.

    Returns:
        str: JSON with the status.
    """
    validate_write()
    client = get_client()
    return fmt(client.status_unfavourite(status_id))


@tool("Status Reblog", MUTATE_ANNOTATIONS)
def status_reblog(
    status_id: Annotated[Id, Field(description='Numeric status ID.')],
    visibility: Annotated[ReblogVisibility, Field(description="Visibility of the reblog: 'public', 'unlisted', or 'private'.")] = "public",
) -> str:
    """Reblog (boost) a status.

    Ask the user for confirmation first.

    Returns:
        str: JSON with the reblog status.
    """
    validate_write()
    client = get_client()
    return fmt(client.status_reblog(status_id, visibility=visibility))


@tool("Status Unreblog", MUTATE_ANNOTATIONS)
def status_unreblog(
    status_id: Annotated[Id, Field(description='Numeric status ID.')],
) -> str:
    """Remove a reblog (unboost) of a status.

    Returns:
        str: JSON with the original status.
    """
    validate_write()
    client = get_client()
    return fmt(client.status_unreblog(status_id))


@tool("Status Bookmark", ASSIGN_ANNOTATIONS)
def status_bookmark(
    status_id: Annotated[Id, Field(description='Numeric status ID.')],
) -> str:
    """Bookmark a status.

    Returns:
        str: JSON with the bookmarked status.
    """
    validate_write()
    client = get_client()
    return fmt(client.status_bookmark(status_id))


@tool("Status Unbookmark", MUTATE_ANNOTATIONS)
def status_unbookmark(
    status_id: Annotated[Id, Field(description='Numeric status ID.')],
) -> str:
    """Remove a bookmark from a status.

    Returns:
        str: JSON with the status.
    """
    validate_write()
    client = get_client()
    return fmt(client.status_unbookmark(status_id))


@tool("Status Favourited By", READ_ONLY_ANNOTATIONS)
def status_favourited_by(
    status_id: Annotated[Id, Field(description='Numeric status ID.')],
) -> str:
    """Get accounts that favourited a status.

    Returns:
        str: JSON list of accounts.
    """
    client = get_client()
    return fmt(client.status_favourited_by(status_id))


@tool("Status Reblogged By", READ_ONLY_ANNOTATIONS)
def status_reblogged_by(
    status_id: Annotated[Id, Field(description='Numeric status ID.')],
) -> str:
    """Get accounts that reblogged a status.

    Returns:
        str: JSON list of accounts.
    """
    client = get_client()
    return fmt(client.status_reblogged_by(status_id))


# ─── NOTIFICATIONS ───────────────────────────────────────────────────────────

@tool("Notifications Get", READ_ONLY_ANNOTATIONS)
def notifications_get(
    limit: Annotated[int, Field(description='Maximum number of notifications (default 20, max 30).', ge=1, le=30)] = 20,
    exclude_types: Annotated[Optional[List[str]], Field(description="Types to exclude: 'follow', 'favourite', 'reblog', 'mention', 'poll', 'follow_request', 'update', 'status'.")] = None,
) -> str:
    """Get notifications for the authenticated account.

    Returns:
        str: JSON list of notification objects.
    """
    client = get_client()
    kwargs: Dict[str, Any] = {"limit": limit}
    if exclude_types:
        kwargs["exclude_types"] = exclude_types
    return fmt(client.notifications(**kwargs))


@tool("Notification Dismiss", MUTATE_ANNOTATIONS)
def notification_dismiss(
    notification_id: Annotated[Id, Field(description='Numeric notification ID.')],
) -> str:
    """Dismiss (clear) a single notification.

    Returns:
        str: JSON confirmation.
    """
    validate_write()
    client = get_client()
    client.notifications_dismiss(notification_id)
    return fmt({"success": True, "notification_id": notification_id})


@tool("Notifications Clear", MUTATE_ANNOTATIONS)
def notifications_clear() -> str:
    """Dismiss all notifications for the authenticated account.

    Ask the user for confirmation first.

    Returns:
        str: JSON confirmation.
    """
    validate_write()
    client = get_client()
    client.notifications_clear()
    return fmt({"success": True})


# ─── SEARCH ──────────────────────────────────────────────────────────────────

@tool("Search Mastodon", READ_ONLY_ANNOTATIONS)
def search(
    query: Annotated[str, Field(description='Search string.', min_length=1, max_length=500)],
    resolve: Annotated[bool, Field(description='Resolve non-local accounts/statuses (default False).')] = False,
    limit: Annotated[int, Field(description='Maximum results per category (default 20).', ge=1, le=80)] = 20,
    search_type: Annotated[Optional[SearchType], Field(description="Restrict to 'accounts', 'statuses', or 'hashtags'. None returns all types.")] = None,
) -> str:
    """Search Mastodon for accounts, statuses, and hashtags.

    Returns:
        str: JSON with 'accounts', 'statuses', and 'hashtags' lists.
    """
    client = get_client()
    kwargs: Dict[str, Any] = {"q": query, "resolve": resolve}
    if search_type:
        kwargs["result_type"] = search_type
    # Mastodon.py's search()/search_v2() has no `limit` parameter, even
    # though the underlying /api/v2/search endpoint accepts one, so results
    # are truncated client-side instead of being forwarded to the library.
    results = client.search(**kwargs)
    for category in ("accounts", "statuses", "hashtags"):
        if category in results:
            results[category] = results[category][:limit]
    return fmt(results)


# ─── TRENDING ─────────────────────────────────────────────────────────────────

@tool("Trending Tags", READ_ONLY_ANNOTATIONS)
def trending_tags(
    limit: Annotated[int, Field(description='Maximum number of tags (default 10).', ge=1, le=80)] = 10,
) -> str:
    """Get trending hashtags on the instance.

    Returns:
        str: JSON list of trending tag objects with name and history.
    """
    client = get_client()
    return fmt(client.trending_tags(limit=limit))


@tool("Trending Statuses", READ_ONLY_ANNOTATIONS)
def trending_statuses(
    limit: Annotated[int, Field(description='Maximum number of statuses (default 20).', ge=1, le=80)] = 20,
) -> str:
    """Get trending statuses on the instance.

    Returns:
        str: JSON list of trending statuses.
    """
    client = get_client()
    return fmt(client.trending_statuses(limit=limit))


@tool("Trending Links", READ_ONLY_ANNOTATIONS)
def trending_links(
    limit: Annotated[int, Field(description='Maximum number of links (default 10).', ge=1, le=80)] = 10,
) -> str:
    """Get trending links (articles) on the instance.

    Returns:
        str: JSON list of trending link card objects.
    """
    client = get_client()
    return fmt(client.trending_links(limit=limit))


# ─── FAVOURITES & BOOKMARKS ──────────────────────────────────────────────────

@tool("List Favourites", READ_ONLY_ANNOTATIONS)
def favourites(
    limit: Annotated[int, Field(description='Maximum number of results (default 20, max 40).', ge=1, le=40)] = 20,
) -> str:
    """Get statuses favourited by the authenticated account.

    Returns:
        str: JSON list of statuses.
    """
    client = get_client()
    return fmt(client.favourites(limit=limit))


@tool("List Bookmarks", READ_ONLY_ANNOTATIONS)
def bookmarks(
    limit: Annotated[int, Field(description='Maximum number of results (default 20, max 40).', ge=1, le=40)] = 20,
) -> str:
    """Get statuses bookmarked by the authenticated account.

    Returns:
        str: JSON list of statuses.
    """
    client = get_client()
    return fmt(client.bookmarks(limit=limit))


# ─── LISTS ───────────────────────────────────────────────────────────────────

@tool("Get Lists", READ_ONLY_ANNOTATIONS)
def lists_get() -> str:
    """Get all lists created by the authenticated account.

    Returns:
        str: JSON list of list objects with id and title.
    """
    client = get_client()
    return fmt(client.lists())


@tool("List Accounts", READ_ONLY_ANNOTATIONS)
def list_accounts(
    list_id: Annotated[Id, Field(description='Numeric list ID.')],
    limit: Annotated[int, Field(description='Maximum number of accounts (default 40).', ge=1, le=80)] = 40,
) -> str:
    """Get accounts in a specific list.

    Returns:
        str: JSON list of account objects.
    """
    client = get_client()
    return fmt(client.list_accounts(list_id, limit=limit))


@tool("List Create", CREATE_ANNOTATIONS)
def list_create(
    title: Annotated[str, Field(description='Title of the list.', max_length=10000)],
    replies_policy: Annotated[RepliesPolicy, Field(description="'followed', 'list', or 'none' (default 'list').")] = "list",
) -> str:
    """Create a new list.

    Returns:
        str: JSON with the newly created list.
    """
    validate_write()
    client = get_client()
    return fmt(client.list_create(title, replies_policy=replies_policy))


@tool("List Delete", MUTATE_ANNOTATIONS)
def list_delete(
    list_id: Annotated[Id, Field(description='Numeric list ID.')],
) -> str:
    """Delete a list.

    Ask the user for confirmation first.

    Returns:
        str: JSON confirmation.
    """
    validate_write()
    client = get_client()
    client.list_delete(list_id)
    return fmt({"success": True, "list_id": list_id})


@tool("List Accounts Add", ASSIGN_ANNOTATIONS)
def list_accounts_add(
    list_id: Annotated[Id, Field(description='Numeric list ID.')],
    account_ids: Annotated[List[Id], Field(description='List of numeric account IDs to add.', min_length=1, max_length=100)],
) -> str:
    """Add accounts to a list.

    Returns:
        str: JSON confirmation.
    """
    validate_write()
    client = get_client()
    client.list_accounts_add(list_id, account_ids)
    return fmt({"success": True, "list_id": list_id, "added": account_ids})


@tool("List Accounts Delete", MUTATE_ANNOTATIONS)
def list_accounts_delete(
    list_id: Annotated[Id, Field(description='Numeric list ID.')],
    account_ids: Annotated[List[Id], Field(description='List of numeric account IDs to remove.', min_length=1, max_length=100)],
) -> str:
    """Remove accounts from a list.

    Returns:
        str: JSON confirmation.
    """
    validate_write()
    client = get_client()
    client.list_accounts_delete(list_id, account_ids)
    return fmt({"success": True, "list_id": list_id, "removed": account_ids})


# ─── POLLS ───────────────────────────────────────────────────────────────────

@tool("Poll Vote", EXTERNAL_ANNOTATIONS)
def poll_vote(
    poll_id: Annotated[Id, Field(description='Numeric poll ID.')],
    choices: Annotated[List[Choice], Field(description='List of choice indices (0-based) to vote for.', min_length=1, max_length=100)],
) -> str:
    """Vote in a poll.

    Ask the user for confirmation first.

    Returns:
        str: JSON with updated poll.
    """
    validate_write()
    client = get_client()
    return fmt(client.poll_vote(poll_id, choices))


# ─── FOLLOW REQUESTS ─────────────────────────────────────────────────────────

@tool("Follow Requests", READ_ONLY_ANNOTATIONS)
def follow_requests(
    limit: Annotated[int, Field(description='Maximum number of results (default 40).', ge=1, le=80)] = 40,
) -> str:
    """Get pending follow requests for the authenticated account.

    Returns:
        str: JSON list of accounts that sent follow requests.
    """
    client = get_client()
    return fmt(client.follow_requests(limit=limit))


@tool("Follow Request Authorize", ASSIGN_ANNOTATIONS)
def follow_request_authorize(
    account_id: Annotated[Id, Field(description='Numeric account ID of the requester.')],
) -> str:
    """Approve a follow request.

    Returns:
        str: JSON with the resulting relationship.
    """
    validate_write()
    client = get_client()
    return fmt(client.follow_request_authorize(account_id))


@tool("Follow Request Reject", MUTATE_ANNOTATIONS)
def follow_request_reject(
    account_id: Annotated[Id, Field(description='Numeric account ID of the requester.')],
) -> str:
    """Reject a follow request.

    Ask the user for confirmation first.

    Returns:
        str: JSON with the resulting relationship.
    """
    validate_write()
    client = get_client()
    return fmt(client.follow_request_reject(account_id))


# ─── MUTES & BLOCKS ──────────────────────────────────────────────────────────

@tool("List Muted Accounts", READ_ONLY_ANNOTATIONS)
def mutes(
    limit: Annotated[int, Field(description='Maximum number of results (default 40).', ge=1, le=80)] = 40,
) -> str:
    """Get accounts muted by the authenticated account.

    Returns:
        str: JSON list of muted accounts.
    """
    client = get_client()
    return fmt(client.mutes(limit=limit))


@tool("List Blocked Accounts", READ_ONLY_ANNOTATIONS)
def blocks(
    limit: Annotated[int, Field(description='Maximum number of results (default 40).', ge=1, le=80)] = 40,
) -> str:
    """Get accounts blocked by the authenticated account.

    Returns:
        str: JSON list of blocked accounts.
    """
    client = get_client()
    return fmt(client.blocks(limit=limit))


# ─── MEDIA ───────────────────────────────────────────────────────────────────

@tool("Media Post", EXTERNAL_ANNOTATIONS)
def media_post(
    file_path: Annotated[str, Field(description='Path to the media file, inside MASTODON_MEDIA_ROOT (absolute, or relative to it).', max_length=10000)],
    description: Annotated[Optional[str], Field(description='Alt text / accessibility description for the media.', max_length=10000)] = None,
) -> str:
    """Upload a media file (image, video, audio) to Mastodon.

    Ask the user for confirmation first.

    Returns:
        str: JSON with the media attachment object including its ID.
             Use the returned 'id' in status_post's media_ids parameter.
    """
    validate_write()
    content, mime_type, file_name = read_media(file_path, os.getenv("MASTODON_MEDIA_ROOT"))
    client = get_client()
    return fmt(client.media_post(content, mime_type=mime_type, file_name=file_name, description=description))


# ─── DIRECTORY ───────────────────────────────────────────────────────────────

@tool("Profile Directory", READ_ONLY_ANNOTATIONS)
def directory(
    limit: Annotated[int, Field(description='Maximum number of accounts (default 20, max 80).', ge=1, le=80)] = 20,
    order: Annotated[DirectoryOrder, Field(description="'active' (recently active) or 'new' (recently joined).")] = "active",
    local: Annotated[bool, Field(description='Only show local accounts (default False).')] = False,
) -> str:
    """Browse the profile directory of the instance.

    Returns:
        str: JSON list of account objects.
    """
    client = get_client()
    return fmt(client.directory(limit=limit, order=order, local=local))


# ─── MASTODON.PY >= 2.0.1 (python3-mastodon >= 2.0.1, Debian 13 / trixie) ───
#
# The tools below require Mastodon.py 2.0.1+, available as python3-mastodon
# in Debian 13 (trixie). Ubuntu 24.04 (noble) ships Mastodon.py 1.8.x and
# does NOT have these methods. Uncomment once the target distribution provides
# python3-mastodon >= 2.0.1 and update debian/control accordingly:
#
#   python3-mastodon (>= 2.0.1)
#
# ─────────────────────────────────────────────────────────────────────────────

# @mcp.tool()
# def status_update(
#     status_id: str,
#     content: str,
#     spoiler_text: Optional[str] = None,
#     sensitive: Optional[bool] = None,
#     media_ids: Optional[List[str]] = None,
# ) -> str:
#     """Edit an existing status (requires Mastodon server 3.5+ and Mastodon.py 2.x).
#
#     Args:
#         status_id: Numeric ID of the status to edit.
#         content: New text content of the status.
#         spoiler_text: New content warning text (None keeps existing).
#         sensitive: Mark media as sensitive (None keeps existing).
#         media_ids: New list of media attachment IDs (None keeps existing).
#
#     Returns:
#         str: JSON with the updated status.
#     """
#     validate_write()
#     client = get_client()
#     return fmt(client.status_update(
#         status_id,
#         status=content,
#         spoiler_text=spoiler_text,
#         sensitive=sensitive,
#         media_ids=media_ids,
#     ))


# @mcp.tool()
# def status_history(status_id: str) -> str:
#     """Get the edit history of a status (requires Mastodon server 3.5+ and Mastodon.py 2.x).
#
#     Args:
#         status_id: Numeric status ID.
#
#     Returns:
#         str: JSON list of StatusEdit objects, oldest first.
#     """
#     client = get_client()
#     return fmt(client.status_history(status_id))


# @mcp.tool()
# def status_source(status_id: str) -> str:
#     """Get the plain-text source of a status for editing (Mastodon.py 2.x).
#
#     Args:
#         status_id: Numeric status ID.
#
#     Returns:
#         str: JSON with 'id', 'text', and 'spoiler_text' fields.
#     """
#     client = get_client()
#     return fmt(client.status_source(status_id))


# @mcp.tool()
# def status_translate(status_id: str, language: Optional[str] = None) -> str:
#     """Translate a status to another language (requires Mastodon server 4.0+ and Mastodon.py 2.x).
#
#     Args:
#         status_id: Numeric status ID.
#         language: Target ISO 639-1 language code (e.g. 'en', 'cs').
#                   Defaults to the authenticated account's language.
#
#     Returns:
#         str: JSON with translated 'content', 'detected_source_language', and 'provider'.
#     """
#     client = get_client()
#     return fmt(client.status_translate(status_id, lang=language))


# @mcp.tool()
# def conversations(limit: int = 20) -> str:
#     """Get direct-message conversations (Mastodon.py 2.x).
#
#     Args:
#         limit: Maximum number of conversations (default 20, max 40).
#
#     Returns:
#         str: JSON list of Conversation objects, each containing the last status
#              and a list of involved accounts.
#     """
#     client = get_client()
#     return fmt(client.conversations(limit=limit))


# @mcp.tool()
# def scheduled_statuses(limit: int = 20) -> str:
#     """Get statuses scheduled for future posting (Mastodon.py 2.x).
#
#     Args:
#         limit: Maximum number of results (default 20, max 40).
#
#     Returns:
#         str: JSON list of ScheduledStatus objects with 'id' and 'scheduled_at'.
#     """
#     client = get_client()
#     return fmt(client.scheduled_statuses(limit=limit))


# @mcp.tool()
# def scheduled_status_update(status_id: str, scheduled_at: str) -> str:
#     """Reschedule a scheduled status (Mastodon.py 2.x).
#
#     Args:
#         status_id: Numeric scheduled-status ID.
#         scheduled_at: New ISO 8601 datetime string (e.g. '2026-01-01T12:00:00Z').
#
#     Returns:
#         str: JSON with the updated ScheduledStatus object.
#     """
#     from datetime import datetime
#     validate_write()
#     client = get_client()
#     return fmt(client.scheduled_status_update(status_id, datetime.fromisoformat(scheduled_at)))


# @mcp.tool()
# def scheduled_status_delete(status_id: str) -> str:
#     """Cancel and delete a scheduled status (Mastodon.py 2.x).
#
#     Args:
#         status_id: Numeric scheduled-status ID.
#
#     Returns:
#         str: JSON confirmation.
#     """
#     validate_write()
#     client = get_client()
#     client.scheduled_status_delete(status_id)
#     return fmt({"success": True, "status_id": status_id})


# @mcp.tool()
# def notifications_unread_count() -> str:
#     """Get the number of unread notifications (Mastodon.py 2.x).
#
#     Returns:
#         str: JSON with 'count' field.
#     """
#     client = get_client()
#     return fmt(client.notifications_unread_count())


# ─── MAIN ────────────────────────────────────────────────────────────────────

def main():
    from importlib.metadata import version, PackageNotFoundError
    try:
        pkg_version = version("mcp-server-mastodon")
    except PackageNotFoundError:
        pkg_version = "unknown"

    parser = argparse.ArgumentParser(
        prog="mcp-server-mastodon",
        description="Model Context Protocol server for Mastodon integration.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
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

Examples:
  # Run as stdio MCP server (for use with AI clients):
  MASTODON_INSTANCE=https://mastodon.social MASTODON_ACCESS_TOKEN=<token> mcp-server-mastodon

  # Run as HTTP MCP server:
  MASTODON_MCP_TRANSPORT=streamable-http MASTODON_MCP_PORT=8080 \\
    MASTODON_INSTANCE=https://mastodon.social MASTODON_ACCESS_TOKEN=<token> mcp-server-mastodon
""",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {pkg_version}")
    parser.parse_args()

    transport = os.getenv("MASTODON_MCP_TRANSPORT", "stdio").lower()

    if transport == "streamable-http":
        host = os.getenv("MASTODON_MCP_HOST", "127.0.0.1")
        port = int(os.getenv("MASTODON_MCP_PORT", "8000"))
        stateless = os.getenv("MASTODON_MCP_STATELESS_HTTP", "false").lower() in ("true", "1", "yes")
        logger.info(f"Starting MCP server with HTTP transport on {host}:{port}")
        mcp.run(transport="streamable-http", host=host, port=port, stateless=stateless)
    else:
        logger.info("Starting MCP server with stdio transport")
        mcp.run()


if __name__ == "__main__":
    main()
