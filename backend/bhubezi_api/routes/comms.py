"""The Comms Hub (role channels and alerts), reviews of drivers and marshals, and the daily check-in."""

from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Request
from pymongo import ReturnDocument

from ..db import get_db
from ..models import ChatMessageOut, ChatMessageRequest, Message, ReviewRequest, UserProfile
from ..security import enforce_moderation, get_current_user, limit_user
from ..serializers import award_points, own_profile
from ..util import clean_text, new_id, utcnow

router = APIRouter(prefix="/api", tags=["comms"])

JOZI = ZoneInfo("Africa/Johannesburg")
STREAK_BONUS = 10  # per day beyond the second, as in the original app

# Which channels each role may read and write. Alerts are visible to everyone.
# Passengers only see their own channel; drivers and marshals work across all three, as in the original Comms Hub.
READABLE: dict[str, tuple[str, ...]] = {
    "passenger": ("passengers",),
    "driver": ("drivers", "marshals", "passengers"),
    "marshal": ("drivers", "marshals", "passengers"),
}
WRITABLE = READABLE

ALERT_POINTS = {"police": 20, "traffic": 15, "alt_route": 25, "general": 25}


def message_query(user: dict) -> dict:
    return {"$or": [{"channel": {"$in": list(READABLE.get(user["role"], ()))}}, {"is_alert": True}]}


def message_out(doc: dict) -> ChatMessageOut:
    return ChatMessageOut.model_validate(doc)


@router.post("/messages", response_model=ChatMessageOut, status_code=201)
async def send_message(payload: ChatMessageRequest, request: Request, user: dict = Depends(get_current_user)):
    if payload.channel not in WRITABLE.get(user["role"], ()):
        raise HTTPException(status_code=403, detail="You cannot post in that channel")
    if payload.is_alert and user["role"] == "passenger":
        raise HTTPException(status_code=403, detail="Only drivers and marshals can send alerts")
    await limit_user(request, "message", user["id"], max_events=40, window_seconds=600)

    content = clean_text(payload.content, field="Message", max_length=300)
    rank_tag = clean_text(payload.rank_tag, field="Rank", max_length=80) if payload.rank_tag and payload.rank_tag.strip() else None
    await enforce_moderation(user, content)
    db = get_db()
    if payload.route_id and not await db.routes.find_one({"id": payload.route_id}, {"_id": 0, "id": 1}):
        raise HTTPException(status_code=404, detail="That route is not on the network")

    doc = {
        "id": new_id(),
        "sender_id": user["id"],
        "sender_name": user["name"],
        "role": user["role"],
        "content": content,
        "channel": payload.channel,
        "route_id": payload.route_id,
        "rank_tag": rank_tag,
        "is_alert": payload.is_alert,
        "alert_type": payload.alert_type,
        "created_at": utcnow(),
    }
    await db.messages.insert_one(doc)
    if payload.is_alert:
        await award_points(
            user["id"],
            "Sent a road alert",
            ALERT_POINTS[payload.alert_type],
            cooldown_field="alert_points_at",
            cooldown_seconds=900,
        )
    return message_out(doc)


@router.post("/reviews", response_model=Message, status_code=201)
async def submit_review(payload: ReviewRequest, request: Request, user: dict = Depends(get_current_user)):
    """One review per person per driver or marshal; a second review replaces the first."""
    if payload.target_id == user["id"]:
        raise HTTPException(status_code=422, detail="You cannot review yourself")
    await limit_user(request, "review", user["id"], max_events=20, window_seconds=3600)
    comment = clean_text(payload.comment, field="Comment", max_length=300) if payload.comment.strip() else ""
    await enforce_moderation(user, comment)

    db = get_db()
    target = await db.users.find_one({"id": payload.target_id, "role": {"$in": ["driver", "marshal"]}}, {"_id": 0, "id": 1})
    if target is None:
        raise HTTPException(status_code=404, detail="There is no driver or marshal with that id")

    previous = await db.reviews.find_one_and_update(
        {"reviewer_id": user["id"], "target_id": payload.target_id},
        {
            "$set": {"rating": payload.rating, "comment": comment, "updated_at": utcnow()},
            "$setOnInsert": {"id": new_id(), "reviewer_id": user["id"], "target_id": payload.target_id, "created_at": utcnow()},
        },
        upsert=True,
        return_document=ReturnDocument.BEFORE,
    )
    if previous is None:
        await db.users.update_one({"id": payload.target_id}, {"$inc": {"rating_total": payload.rating, "review_count": 1}})
        await award_points(user["id"], "Reviewed a driver or marshal", 15)
        return Message(message="Review submitted. Sharp!")
    delta = payload.rating - int(previous.get("rating") or 0)
    if delta:
        await db.users.update_one({"id": payload.target_id}, {"$inc": {"rating_total": delta}})
    return Message(message="Review updated.")


@router.post("/auth/checkin", response_model=UserProfile)
async def daily_checkin(user: dict = Depends(get_current_user)):
    """Count consecutive days in Jozi time. From day three, each day earns a growing bonus, once a day."""
    today = utcnow().astimezone(JOZI).date()
    last = user.get("last_checkin_date")
    if last == today.isoformat():
        return own_profile(user)
    yesterday = (today - timedelta(days=1)).isoformat()
    streak = int(user.get("current_streak") or 0) + 1 if last == yesterday else 1

    db = get_db()
    # Only one request per day can move the date forward, even if several arrive at once.
    result = await db.users.update_one(
        {"id": user["id"], "last_checkin_date": last},
        {"$set": {"last_checkin_date": today.isoformat(), "current_streak": streak}},
    )
    if result.modified_count and streak >= 3:
        await award_points(user["id"], f"Daily streak bonus ({streak} days)", (streak - 2) * STREAK_BONUS)
    fresh = await db.users.find_one({"id": user["id"]}, {"_id": 0, "password_hash": 0})
    return own_profile(fresh or user)


def is_recent(value, seconds: int) -> bool:
    return isinstance(value, datetime) and (utcnow() - value).total_seconds() <= seconds
