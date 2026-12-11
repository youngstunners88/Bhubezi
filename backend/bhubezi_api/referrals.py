"""Referral rewards: "+50 per sign-up", counted for real (owner decision `referral-rewards`).

A sign-up through `?ref=<uid>` records who referred them. The referrer earns +50 once
per referred account, and only when that account qualifies:
- a driver: verified by a legitimate marshal or an admin;
- a marshal: legitimate (enough driver vouches);
- a passenger: their first confirmed trip.

The `referrals` document `referral:<new uid>` is the idempotency key, so the reward can
land only once. A referrer earns at most 10 rewards a day; a referral that qualifies
past the cap is marked `capped` and earns nothing. An unknown referrer id is ignored,
so a broken link never stops a sign-up.
"""

from __future__ import annotations

import re
from datetime import timedelta

from .db import get_db
from .serializers import award_points
from .util import utcnow

REFERRAL_POINTS = 50
DAILY_CAP = 10
_ID = re.compile(r"^[A-Za-z0-9_-]{8,64}$")


async def record_referral(new_user: dict, referrer_id: str | None) -> str | None:
    """Link a new account to its referrer. Returns the referrer id it accepted, if any."""
    if not referrer_id or not _ID.fullmatch(referrer_id) or referrer_id == new_user["id"]:
        return None
    db = get_db()
    if not await db.users.find_one({"id": referrer_id}, {"_id": 0, "id": 1}):
        return None
    await db.users.update_one({"id": new_user["id"]}, {"$set": {"referred_by": referrer_id}})
    await db.referrals.update_one(
        {"_id": f"referral:{new_user['id']}"},
        {"$setOnInsert": {"referrer_id": referrer_id, "referred_id": new_user["id"], "status": "pending", "created_at": utcnow()}},
        upsert=True,
    )
    return referrer_id


async def reward_referral(referred_id: str) -> bool:
    """Called when an account qualifies. Awards the referrer once, within the daily cap."""
    db = get_db()
    now = utcnow()
    claimed = await db.referrals.find_one_and_update(
        {"_id": f"referral:{referred_id}", "status": "pending"},
        {"$set": {"status": "qualifying", "qualified_at": now}},
    )
    if claimed is None:
        return False
    referrer_id = claimed["referrer_id"]
    today = await db.referrals.count_documents(
        {"referrer_id": referrer_id, "status": "awarded", "awarded_at": {"$gte": now - timedelta(days=1)}}
    )
    if today >= DAILY_CAP:
        await db.referrals.update_one({"_id": claimed["_id"]}, {"$set": {"status": "capped"}})
        return False
    await db.referrals.update_one({"_id": claimed["_id"]}, {"$set": {"status": "awarded", "awarded_at": now}})
    return await award_points(referrer_id, "Referred a new member", REFERRAL_POINTS)
