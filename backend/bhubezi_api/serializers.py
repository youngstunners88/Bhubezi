"""Mongo documents in, safe API models out - plus the single points-award path."""

from __future__ import annotations

from datetime import datetime, timedelta

from .db import get_db
from .models import (
    FaqOut,
    PendingUser,
    PingOut,
    PointsEntry,
    PostOut,
    PublicUser,
    Quote,
    Reply,
    Suspension,
    UserProfile,
    Vehicle,
    VehiclePhotoUrls,
    WashPhotoUrls,
)
from .security import VOUCHES_REQUIRED, avatar_url_for, is_admin, utcnow
from .util import new_id

POINTS_LOG_SIZE = 50

# Never load credentials or phone numbers when we only need to display someone.
PEOPLE_PROJECTION = {"_id": 0, "password_hash": 0, "phone": 0, "recovery_code_hash": 0}


async def load_people(ids) -> dict[str, dict]:
    """Fetch the public records behind a list of user ids, keyed by id."""
    wanted = [user_id for user_id in dict.fromkeys(ids) if user_id]
    if not wanted:
        return {}
    docs = await get_db().users.find({"id": {"$in": wanted}}, PEOPLE_PROJECTION).to_list(len(wanted))
    return {doc["id"]: doc for doc in docs}


def public_user(doc: dict) -> PublicUser:
    """Strip everything that is not meant for other users."""
    vehicle = None
    if isinstance(doc.get("vehicle"), dict):
        vehicle = Vehicle.model_validate(doc["vehicle"])
    return PublicUser(
        id=doc.get("id", ""),
        name=doc.get("name", ""),
        role=doc.get("role", "passenger"),
        points=int(doc.get("points") or 0),
        verified=bool(doc.get("verified")),
        vehicle=vehicle,
        occupancy=doc.get("occupancy"),
        current_route_id=doc.get("current_route_id"),
        avatar_url=avatar_url_for(doc.get("id", ""), doc.get("avatar_updated_at")),
        average_rating=_rating(doc),
        review_count=int(doc.get("review_count") or 0),
        trips_completed=int(doc.get("trips_completed") or 0),
    )


def _rating(doc: dict) -> float | None:
    count = int(doc.get("review_count") or 0)
    if count <= 0:
        return None
    return round(float(doc.get("rating_total") or 0) / count, 1)


def own_profile(user: dict) -> UserProfile:
    profile = public_user(user)
    role = profile.role
    vouches = user.get("vouches") or []
    suspended_until = user.get("suspended_until")
    suspension = None
    if isinstance(suspended_until, datetime) and suspended_until > utcnow():
        suspension = Suspension(reason=user.get("suspension_reason") or "Suspended", until=suspended_until)
    return UserProfile(
        id=profile.id,
        name=profile.name,
        phone=user.get("phone", ""),
        role=role,
        verified=profile.verified or (role == "marshal" and len(vouches) >= VOUCHES_REQUIRED),
        verification_status=user.get("verification_status") or "not_submitted",
        is_admin=is_admin(user),
        is_legitimate=role == "marshal" and len(vouches) >= VOUCHES_REQUIRED,
        vouches_received=len(vouches),
        vouches_required=VOUCHES_REQUIRED if role == "marshal" else 0,
        vehicle=profile.vehicle,
        points=profile.points,
        points_log=[PointsEntry.model_validate(entry) for entry in (user.get("points_log") or []) if isinstance(entry, dict)],
        current_route_id=profile.current_route_id,
        occupancy=profile.occupancy,
        on_duty=bool(user.get("on_duty")),
        avatar_url=profile.avatar_url,
        created_at=user.get("created_at") if isinstance(user.get("created_at"), datetime) else None,
        suspension=suspension,
        age=user.get("age"),
        gender=user.get("gender"),
        trips_completed=profile.trips_completed,
        current_streak=int(user.get("current_streak") or 0),
        average_rating=profile.average_rating,
        review_count=profile.review_count,
        has_recovery_code=bool(user.get("recovery_code_hash")),
    )


async def award_points(
    user_id: str,
    action: str,
    points: int,
    *,
    cooldown_field: str | None = None,
    cooldown_seconds: int = 0,
) -> bool:
    """Add points and a log entry in one atomic update.

    With a cooldown the award only lands once per period, so repeatedly
    toggling a control cannot farm the leaderboard. Returns whether points were given.
    """
    if points <= 0:
        return False
    now = utcnow()
    entry = PointsEntry(id=new_id(), action=action, points=points, at=now).model_dump()
    update: dict = {"$inc": {"points": points}, "$push": {"points_log": {"$each": [entry], "$slice": -POINTS_LOG_SIZE}}}
    if cooldown_field:
        update["$set"] = {cooldown_field: now}
    query: dict = {"id": user_id}
    if cooldown_field:
        since = now - timedelta(seconds=cooldown_seconds)
        query["$or"] = [{cooldown_field: {"$lte": since}}, {cooldown_field: {"$exists": False}}]
    result = await get_db().users.update_one(query, update)
    return result.modified_count == 1


def _dt(value) -> datetime | None:
    return value if isinstance(value, datetime) else None


def post_out(doc: dict, viewer_id: str | None) -> PostOut:
    post_id = doc.get("id", "")
    author_id = doc.get("author_id") or ""
    if doc.get("is_anonymous") and author_id != viewer_id:
        author_id = ""  # an anonymous post must not be traceable to its author
    return PostOut(
        id=post_id,
        author_id=author_id,
        author_name="Anonymous" if doc.get("is_anonymous") else doc.get("author_name", ""),
        is_anonymous=bool(doc.get("is_anonymous")),
        content=doc.get("content", ""),
        kind="taxi_wash" if doc.get("kind") == "taxi_wash" else "general",
        image_url=f"/api/images/post/{post_id}" if doc.get("has_image") else None,
        voice_note_url=f"/api/media/voice/{post_id}" if doc.get("has_voice") else None,
        wash_photo_urls=WashPhotoUrls(
            front=f"/api/images/post/{post_id}?side=front",
            back=f"/api/images/post/{post_id}?side=back",
            side=f"/api/images/post/{post_id}?side=side",
        )
        if doc.get("kind") == "taxi_wash"
        else None,
        likes=max(0, int(doc.get("likes") or 0)),
        liked_by_me=bool(viewer_id) and viewer_id in (doc.get("liked_by") or []),
        replies=[Reply.model_validate(r) for r in (doc.get("replies") or []) if isinstance(r, dict)][-20:],
        created_at=_dt(doc.get("created_at")),
    )


def ping_out(doc: dict, people: dict[str, dict]) -> PingOut:
    passenger_id = doc.get("passenger_id", "")
    passenger_doc = people.get(passenger_id) or {
        "id": passenger_id,
        "name": doc.get("passenger_name", ""),
        "role": "passenger",
    }
    quotes = doc.get("quotes") or {}
    accepted = [people[i] for i in (doc.get("accepted_driver_ids") or []) if i in people]
    return PingOut(
        id=doc.get("id", ""),
        passenger=public_user(passenger_doc),
        origin_rank_id=doc.get("origin_rank_id"),
        origin_point=doc.get("origin_point"),
        destination_rank_id=doc.get("destination_rank_id"),
        custom_destination=doc.get("custom_destination"),
        price=doc.get("price"),
        message=doc.get("message", ""),
        accepted_drivers=[public_user(d) for d in accepted],
        quotes=[Quote(driver=public_user(d), price=quotes.get(d["id"])) for d in accepted],
        created_at=_dt(doc.get("created_at")),
        picked_up=bool(doc.get("picked_up")),
        arrived=bool(doc.get("arrived")),
        status=doc.get("status") or "active",
    )


def faq_out(doc: dict, viewer_id: str | None) -> FaqOut:
    return FaqOut(
        id=doc.get("id", ""),
        author_id=doc.get("author_id"),
        question=doc.get("question", ""),
        answer=doc.get("answer"),
        answered_by=doc.get("answered_by"),
        route_id=doc.get("route_id"),
        verified_by=list(doc.get("verified_by") or []),
        verified_by_me=bool(viewer_id) and viewer_id in (doc.get("verified_by") or []),
        created_at=_dt(doc.get("created_at")),
    )


def pending_user_out(doc: dict, viewer_id: str | None) -> PendingUser:
    profile = public_user(doc)
    vouches = doc.get("vouches") or []
    return PendingUser(
        id=profile.id,
        name=profile.name,
        avatar_url=profile.avatar_url,
        vehicle=profile.vehicle,
        created_at=_dt(doc.get("created_at")),
        vouches_received=len(vouches),
        vouches_required=VOUCHES_REQUIRED,
        vouched_by_me=viewer_id in vouches,
        vehicle_photo_urls=vehicle_photo_urls(doc),
    )


def vehicle_photo_urls(doc: dict) -> VehiclePhotoUrls | None:
    """Taxi photos are private: these URLs answer only the driver, verifiers and admins."""
    stamps = doc.get("vehicle_photos") or {}
    if not stamps:
        return None
    uid = doc.get("id", "")

    def url(side: str) -> str | None:
        stamp = stamps.get(side)
        return f"/api/verification/drivers/{uid}/vehicle-photo/{side}?v={int(stamp.timestamp())}" if stamp else None

    return VehiclePhotoUrls(front=url("front"), side=url("side"))
