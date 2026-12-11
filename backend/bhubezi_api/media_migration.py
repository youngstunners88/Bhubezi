"""Move legacy media from MongoDB's `images` collection to the Blob store.

The mode comes from the `MEDIA_MIGRATION` environment variable:

- unset or `dry-run` (the default): count what would move, copy nothing.
- `copy`: copy a small batch per run into the media store, read each copy back and
  compare its sha256 with the original. Only a verified copy is recorded as migrated.
  The MongoDB copy stays.
- `purge`: delete MongoDB copies whose verified Blob copy still matches. A separate step
  that the owner confirms first (decision `media-storage`), because it deletes data.

`run_if_due` runs from `/api/health` at most once per `INTERVAL` (a lock in
`housekeeping`), so a run never takes more than a few seconds of a request, and a
batch that was full lets the next call continue at once. It never raises.
"""

from __future__ import annotations

import hashlib
import logging
import os
import time
from datetime import timedelta

from .media import LayeredMediaStore, MediaStore, MediaUnavailable
from .util import utcnow

logger = logging.getLogger("bhubezi.media_migration")

LOCK_ID = "media-migration"
INTERVAL = timedelta(minutes=10)
BATCH = 10
TIME_BUDGET_S = 6.0
MODES = ("dry-run", "copy", "purge")


def mode() -> str:
    value = (os.environ.get("MEDIA_MIGRATION") or "dry-run").strip().lower()
    return value if value in MODES else "dry-run"


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


async def report(db) -> dict:
    """What is left in MongoDB, and how much of it has a verified Blob copy."""
    legacy = await db.images.count_documents({})
    verified = await db.media.count_documents({"migrated_sha256": {"$exists": True}})
    try:  # collection stats, so a health check never reads every image
        size = int((await db.command("collStats", "images")).get("size", 0))
    except Exception:  # noqa: BLE001 - an estimate only; some Atlas tiers refuse collStats
        size = None
    return {"mode": mode(), "legacy_items": legacy, "legacy_bytes": size, "verified_copies": verified}


async def copy_batch(db, store: MediaStore, limit: int = BATCH, budget_s: float = TIME_BUDGET_S) -> dict:
    """Copy up to `limit` legacy items that have no verified copy yet. Returns counts."""
    started = time.monotonic()
    done = await db.media.distinct("_id", {"migrated_sha256": {"$exists": True}})
    copied = failed = 0
    cursor = db.images.find({"_id": {"$nin": done}}).limit(limit)
    async for doc in cursor:
        if time.monotonic() - started > budget_s:
            break
        key, data = doc["_id"], bytes(doc["data"])
        digest = sha256(data)
        try:
            await store.put(key, data, doc.get("content_type", "application/octet-stream"), private=bool(doc.get("private")))
            back = await store.get(key)
        except MediaUnavailable:
            failed += 1
            break  # the store is down or over quota: stop, try again next run
        if back is None or sha256(back.data) != digest:
            failed += 1
            logger.warning("media copy of %s did not verify", key)
            await db.media.update_one(
                {"_id": key}, {"$set": {"migration_error": "copy did not verify", "migration_at": utcnow()}}, upsert=True
            )
            continue
        await db.media.update_one(
            {"_id": key},
            {"$set": {"migrated_sha256": digest, "migrated_at": utcnow()}, "$unset": {"migration_error": ""}},
            upsert=True,
        )
        copied += 1
    return {"copied": copied, "failed": failed}


async def purge_batch(db, store: MediaStore, limit: int = BATCH, budget_s: float = TIME_BUDGET_S) -> dict:
    """Delete MongoDB copies whose Blob copy is verified and still matches, byte for byte."""
    started = time.monotonic()
    purged = kept = 0
    async for meta in db.media.find({"migrated_sha256": {"$exists": True}}, {"_id": 1, "migrated_sha256": 1}):
        if purged + kept >= limit or time.monotonic() - started > budget_s:
            break
        doc = await db.images.find_one({"_id": meta["_id"]})
        if doc is None:
            continue
        try:
            back = await store.get(meta["_id"])
        except MediaUnavailable:
            break
        if back is None or sha256(back.data) != meta["migrated_sha256"] or sha256(bytes(doc["data"])) != meta["migrated_sha256"]:
            kept += 1
            continue
        await db.images.delete_one({"_id": meta["_id"]})
        purged += 1
    return {"purged": purged, "kept": kept}


async def _claim(db, now) -> bool:
    claimed = await db.housekeeping.find_one_and_update(
        {"_id": LOCK_ID, "$or": [{"next_at": {"$lte": now}}, {"next_at": {"$exists": False}}]},
        {"$set": {"next_at": now + INTERVAL}},
    )
    if claimed is not None:
        return True
    # First run ever: create the lock (a race here only means one extra small batch).
    if await db.housekeeping.count_documents({"_id": LOCK_ID}):
        return False
    await db.housekeeping.update_one({"_id": LOCK_ID}, {"$set": {"next_at": now + INTERVAL}}, upsert=True)
    return True


async def run_if_due(db, store: MediaStore) -> dict | None:
    """One bounded step of the migration, if due, then the report. Never raises."""
    if not isinstance(store, LayeredMediaStore):
        return None  # no Blob store configured: nothing to migrate to
    try:
        current = mode()
        result: dict = {}
        now = utcnow()
        if current != "dry-run" and await _claim(db, now):
            # Copies are written to and verified against Blob itself, never the fallback.
            if current == "copy":
                result = await copy_batch(db, store.primary)
                full = result["copied"] + result["failed"] >= BATCH
            else:
                result = await purge_batch(db, store.primary)
                full = result["purged"] + result["kept"] >= BATCH
            if full:  # more are waiting: let the next call continue at once
                await db.housekeeping.update_one({"_id": LOCK_ID}, {"$set": {"next_at": now}})
        return {**await report(db), **result}
    except Exception:  # noqa: BLE001 - housekeeping must never break the request that triggered it
        logger.warning("Media migration step failed")
        return None
