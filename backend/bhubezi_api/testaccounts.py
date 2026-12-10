"""The test-account lifecycle: journey accounts can never pile up in production.

- The journeys send `X-Bhubezi-E2E: <E2E_SECRET>`. Register compares it with the
  `E2E_SECRET` environment variable in constant time. Only a match marks the account
  `is_test` with `test_expires_at` two hours ahead. No header, or a wrong one, gives a
  normal account, so a real person can never be marked as a test account.
- `sweep_if_due` erases expired test accounts through `erase_user`, at most once every
  10 minutes (a lock document in `housekeeping`), from register and from /api/health.
- One-time legacy rule (owner decision `test-pollution`, 10 Dec 2026): accounts named
  exactly `E2E PASSENGER`, `E2E DRIVER` or `E2E MARSHAL` that were created before
  `LEGACY_CUTOFF` are journey leftovers from before this guard, and are erased too.
- /api/health reports `stale_test_accounts`, and prod-check fails when it is above 0.
"""

from __future__ import annotations

import hmac
import logging
import os
from datetime import UTC, datetime, timedelta

from fastapi import Request

from .erasure import erase_user
from .media import get_media
from .util import utcnow

logger = logging.getLogger("bhubezi.testaccounts")

HEADER = "x-bhubezi-e2e"
TEST_ACCOUNT_TTL = timedelta(hours=2)
SWEEP_EVERY = timedelta(minutes=10)
SWEEP_BATCH = 20  # erasures per sweep, so a sweep fits well inside the 15 s function limit
MIN_SECRET_LENGTH = 32

LEGACY_NAME_PATTERN = r"^E2E (PASSENGER|DRIVER|MARSHAL)$"
LEGACY_CUTOFF = datetime(2026, 12, 10, 17, 0, tzinfo=UTC)  # when the guard was built; must be in the past at ship time


def is_test_registration(request: Request) -> bool:
    expected = os.environ.get("E2E_SECRET", "")
    given = request.headers.get(HEADER, "")
    if len(expected) < MIN_SECRET_LENGTH or not given:
        return False
    return hmac.compare_digest(given.encode(), expected.encode())


def test_account_fields(now: datetime) -> dict:
    return {"is_test": True, "test_expires_at": now + TEST_ACCOUNT_TTL}


def stale_query(now: datetime) -> dict:
    return {
        "$or": [
            {"is_test": True, "test_expires_at": {"$lt": now}},
            {"name": {"$regex": LEGACY_NAME_PATTERN}, "created_at": {"$lt": LEGACY_CUTOFF}},
        ]
    }


async def count_stale(db) -> int:
    return await db.users.count_documents(stale_query(utcnow()))


async def erase_stale(db, limit: int = SWEEP_BATCH) -> int:
    """Erase up to `limit` expired test accounts and legacy journey leftovers."""
    now = utcnow()
    media = get_media()
    erased = 0
    async for doc in db.users.find(stale_query(now), {"_id": 0, "id": 1}).limit(limit):
        if await erase_user(db, media, doc["id"]):
            erased += 1
    return erased


async def sweep_if_due(db) -> int:
    """Run `erase_stale` if no sweep ran in the last 10 minutes. Never raises."""
    now = utcnow()
    try:
        claimed = await db.housekeeping.find_one_and_update(
            {"_id": "test-account-sweep", "$or": [{"next_at": {"$lte": now}}, {"next_at": {"$exists": False}}]},
            {"$set": {"next_at": now + SWEEP_EVERY}},
        )
        if claimed is None:
            # First run ever: create the lock (a race here only means one extra sweep).
            if await db.housekeeping.count_documents({"_id": "test-account-sweep"}):
                return 0
            await db.housekeeping.update_one({"_id": "test-account-sweep"}, {"$set": {"next_at": now + SWEEP_EVERY}}, upsert=True)
        erased = await erase_stale(db)
        if erased >= SWEEP_BATCH:  # more are waiting: let the next call continue at once
            await db.housekeeping.update_one({"_id": "test-account-sweep"}, {"$set": {"next_at": now}})
        return erased
    except Exception:  # noqa: BLE001 - housekeeping must never break the request that triggered it
        logger.warning("Test-account sweep failed")
        return 0
