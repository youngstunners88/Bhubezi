"""MongoDB access that is safe inside serverless functions.

A Motor/PyMongo client binds to the event loop it was created on. Vercel may run
the same function instance on a new loop, so one client is cached per loop and
the entry disappears with the loop.
"""

from __future__ import annotations

import asyncio
import logging
import weakref

from pymongo import AsyncMongoClient
from pymongo.errors import OperationFailure

from .config import get_settings

logger = logging.getLogger("bhubezi.db")

_clients: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, AsyncMongoClient] = weakref.WeakKeyDictionary()


def get_client() -> AsyncMongoClient:
    settings = get_settings()
    if not settings.database_configured:
        raise RuntimeError("Database is not configured (MONGODB_URI is missing)")
    loop = asyncio.get_running_loop()
    client = _clients.get(loop)
    if client is None:
        client = AsyncMongoClient(
            settings.mongo_url,
            serverSelectionTimeoutMS=5000,
            connectTimeoutMS=5000,
            maxPoolSize=20,
            appName="bhubezi-api",
            tz_aware=True,  # dates come back as UTC-aware, so comparisons with utcnow() are valid
        )
        _clients[loop] = client
    return client


def get_db():
    return get_client()[get_settings().db_name]


async def ping() -> bool:
    try:
        await get_client().admin.command("ping")
    except Exception:  # noqa: BLE001 - any driver/network error means "not reachable"
        return False
    return True


async def ensure_indexes(db) -> None:
    """Unique keys. A legacy duplicate must not stop the API from starting."""
    try:
        await db.users.create_index("id", unique=True)
        await db.users.create_index("phone", unique=True, sparse=True)
        await db.ranks.create_index("id", unique=True)
        await db.routes.create_index("id", unique=True)
        await db.rank_statuses.create_index("rank_id", unique=True)
        await db.pings.create_index([("status", 1), ("created_at", -1)])
        await db.posts.create_index([("created_at", -1)])
        await db.faqs.create_index([("created_at", -1)])
        await db.messages.create_index([("channel", 1), ("created_at", -1)])
        # Chat is ephemeral: messages older than a week are removed by MongoDB itself.
        await db.messages.create_index("created_at", expireAfterSeconds=7 * 24 * 3600, name="messages_ttl")
        await db.reviews.create_index([("reviewer_id", 1), ("target_id", 1)], unique=True)
        # Shared rate-limit windows delete themselves once they no longer count.
        await db.rate_limits.create_index("expires_at", expireAfterSeconds=0, name="rate_limits_ttl")
        # Security events (recovery codes, resets) are kept 180 days, then removed by MongoDB.
        await db.auth_events.create_index("at", expireAfterSeconds=180 * 24 * 3600, name="auth_events_ttl")
        await db.auth_events.create_index("user_id")
        # The test-account sweeper finds expired journey accounts cheaply.
        await db.users.create_index("test_expires_at", sparse=True)
    except OperationFailure as exc:
        logger.error("Index creation failed (existing data needs cleaning): %s", exc)


async def reset_for_tests(db) -> None:
    """Test helper only: empty every application collection (indexes are kept)."""
    if not db.name.endswith("_test"):
        raise RuntimeError("reset_for_tests refuses to touch a non-test database")
    collections = ("users", "ranks", "routes", "rank_statuses", "pings", "posts", "faqs", "suggestions", "images", "messages", "reviews")
    housekeeping = ("rate_limits", "auth_events", "media", "referrals", "housekeeping")
    for name in (*collections, *housekeeping):
        await db[name].delete_many({})
