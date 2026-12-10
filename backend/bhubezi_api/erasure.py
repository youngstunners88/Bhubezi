"""The only code that deletes a person (POPIA: the right to erasure).

`erase_user` is used by `DELETE /api/auth/me`, by the test-account sweeper and by any
admin removal. `USER_REFERENCES` lists every collection the app writes, with the
fields that can hold a user id. `tests/test_erasure.py` seeds a user into every
collection, erases them, then scans every document for the id; it also fails when a
collection appears that this registry does not list. So erasure cannot drift as
features are added.

What happens to each kind of data:
- deleted: the profile, photos, taxi photos, pings, posts (with their media), chat
  messages, suggestions, reviews by or about them, unanswered questions, replies,
  security events and referral records;
- kept without the person: answers they gave ("Former member"), answered questions,
  rank updates and fares they set, and vouches (so a marshal keeps their standing).
"""

from __future__ import annotations

from .media import MediaStore
from .util import new_id

FORMER_MEMBER = "Former member"

#: Every collection the app writes, and the fields in it that can hold a user id.
USER_REFERENCES: dict[str, list[str]] = {
    "users": ["id", "vouches", "reviewed_by", "referred_by"],
    "posts": ["author_id", "liked_by", "ever_liked_by", "replies.author_id"],
    "pings": ["passenger_id", "accepted_driver_ids", "quotes.<uid>"],
    "messages": ["sender_id"],
    "suggestions": ["user_id"],
    "reviews": ["reviewer_id", "target_id"],
    "faqs": ["author_id", "answered_by_id", "verified_by"],
    "rank_statuses": ["updated_by"],
    "routes": ["fare_updated_by"],
    "images": ["_id (avatar:<uid>, vehicle:<uid>:*)"],
    "media": ["_id (avatar:<uid>, vehicle:<uid>:*)"],
    "auth_events": ["user_id"],
    "referrals": ["referrer_id", "referred_id", "_id (referral:<uid>)"],
    # No user ids: reference data, hashed rate-limit keys and housekeeping.
    "ranks": [],
    "rate_limits": [],
    "housekeeping": [],
}


def media_keys_for(uid: str, post_ids: list[str]) -> list[str]:
    keys = [f"avatar:{uid}", f"vehicle:{uid}:front", f"vehicle:{uid}:side"]
    for pid in post_ids:
        keys += [f"post:{pid}", f"post:{pid}:front", f"post:{pid}:back", f"post:{pid}:side", f"voice:{pid}"]
    return keys


async def erase_user(db, media: MediaStore, uid: str) -> bool:
    """Erase one person and everything tied to them. Returns whether they existed."""
    user = await db.users.find_one({"id": uid}, {"_id": 0, "id": 1})

    post_ids = [doc["id"] async for doc in db.posts.find({"author_id": uid}, {"id": 1})]
    await media.delete(media_keys_for(uid, post_ids))

    await db.posts.delete_many({"author_id": uid})
    await db.posts.update_many({"liked_by": uid}, {"$pull": {"liked_by": uid}, "$inc": {"likes": -1}})
    await db.posts.update_many({"ever_liked_by": uid}, {"$pull": {"ever_liked_by": uid}})
    await db.posts.update_many({"replies.author_id": uid}, {"$pull": {"replies": {"author_id": uid}}})

    await db.pings.delete_many({"passenger_id": uid})
    await db.pings.update_many(
        {"accepted_driver_ids": uid},
        {"$pull": {"accepted_driver_ids": uid}, "$unset": {f"quotes.{uid}": ""}},
    )

    await db.messages.delete_many({"sender_id": uid})
    await db.suggestions.delete_many({"user_id": uid})

    # Reviews they wrote no longer count towards the person they reviewed.
    async for review in db.reviews.find({"reviewer_id": uid}, {"target_id": 1, "rating": 1}):
        await db.users.update_one(
            {"id": review.get("target_id")},
            {"$inc": {"rating_total": -int(review.get("rating") or 0), "review_count": -1}},
        )
    await db.reviews.delete_many({"$or": [{"reviewer_id": uid}, {"target_id": uid}]})

    await db.faqs.delete_many({"author_id": uid, "answer": None})
    await db.faqs.update_many({"author_id": uid}, {"$set": {"author_id": None}})
    await db.faqs.update_many({"answered_by_id": uid}, {"$set": {"answered_by": FORMER_MEMBER, "answered_by_id": None}})
    await db.faqs.update_many({"verified_by": uid}, {"$pull": {"verified_by": uid}})

    await db.rank_statuses.update_many({"updated_by": uid}, {"$set": {"updated_by": None, "marshal_name": FORMER_MEMBER}})
    await db.routes.update_many({"fare_updated_by": uid}, {"$set": {"fare_updated_by": None}})

    # A vouch keeps counting, but no longer names the person who gave it.
    while (await db.users.update_one({"vouches": uid}, {"$set": {"vouches.$": f"former-{new_id()}"}})).modified_count:
        pass
    await db.users.update_many({"reviewed_by": uid}, {"$set": {"reviewed_by": None}})
    await db.users.update_many({"referred_by": uid}, {"$set": {"referred_by": None}})

    await db.auth_events.delete_many({"user_id": uid})
    await db.referrals.delete_many({"$or": [{"referrer_id": uid}, {"referred_id": uid}]})
    await db.users.delete_one({"id": uid})
    return user is not None
