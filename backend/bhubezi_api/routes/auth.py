"""Accounts: register, sign in, profile photo, password change, account deletion."""

from __future__ import annotations

from datetime import datetime

from bson import Binary
from fastapi import APIRouter, Depends, HTTPException, Request
from pymongo.errors import DuplicateKeyError

from ..config import get_settings
from ..db import get_db
from ..models import (
    MAX_NAME,
    AccountDeleteRequest,
    ImageUpdateRequest,
    LoginRequest,
    Message,
    PasswordChangeRequest,
    RegisterRequest,
    TokenResponse,
    UserProfile,
    Vehicle,
)
from ..security import (
    _DUMMY_HASH,
    AuthNotConfigured,
    client_ip,
    create_access_token,
    decode_image,
    get_current_user,
    hash_password,
    limit_user,
    limiter,
    verify_password,
)
from ..serializers import own_profile
from ..util import clean_text, new_id, normalize_sa_phone, utcnow

router = APIRouter(prefix="/api", tags=["auth"])

LAST_ACTIVE_THROTTLE_SECONDS = 300
SIGN_IN_DISABLED = "Sign-in is not configured on the server"


def _require_auth_configured() -> None:
    if get_settings().jwt_secret is None:
        raise HTTPException(status_code=503, detail=SIGN_IN_DISABLED)


def _token_response(user: dict) -> TokenResponse:
    try:
        token = create_access_token(user["id"], user.get("password_changed_at") or utcnow())
    except AuthNotConfigured as exc:
        raise HTTPException(status_code=503, detail=SIGN_IN_DISABLED) from exc
    return TokenResponse(access_token=token, user=own_profile(user))


def _reject_if_suspended(user: dict) -> None:
    until = user.get("suspended_until")
    if isinstance(until, datetime) and until > utcnow():
        reason = user.get("suspension_reason") or "Community rules"
        raise HTTPException(
            status_code=403,
            detail=f"This account is suspended until {until.strftime('%d %b %Y')}. Reason: {reason}",
        )


@router.post("/auth/register", response_model=TokenResponse, status_code=201)
async def register(payload: RegisterRequest, request: Request):
    _require_auth_configured()
    if not await limiter.allowed(f"register:{client_ip(request)}", 10, 3600):
        raise HTTPException(
            status_code=429,
            detail="Too many accounts created from this connection. Try again later.",
            headers={"Retry-After": "3600"},
        )

    try:
        phone = normalize_sa_phone(payload.phone)
    except ValueError:
        raise HTTPException(status_code=422, detail="Enter a valid South African phone number, e.g. 071 234 5678") from None
    name = clean_text(payload.name, field="Name", max_length=MAX_NAME, min_length=2)

    vehicle = None
    if payload.role == "driver":
        vehicle = Vehicle(
            brand=clean_text(payload.vehicle_brand or "", field="Vehicle brand", max_length=40, min_length=2),
            color=clean_text(payload.vehicle_color or "", field="Vehicle colour", max_length=30, min_length=2),
            plate=clean_text(payload.vehicle_plate, field="Number plate", max_length=12, min_length=4) if payload.vehicle_plate else None,
        )

    db = get_db()
    if await db.users.find_one({"phone": phone}, {"_id": 0, "id": 1}):
        raise HTTPException(status_code=400, detail="This phone number already has an account. Please sign in.")

    now = utcnow()
    user = {
        "id": new_id(),
        "name": name,
        "phone": phone,
        "role": payload.role,
        "password_hash": await hash_password(payload.password),
        "verified": payload.role == "passenger",
        "verification_status": "approved" if payload.role == "passenger" else "not_submitted",
        "vehicle": vehicle.model_dump() if vehicle else None,
        "points": 0,
        "points_log": [],
        "current_route_id": None,
        "occupancy": None,
        "created_at": now,
        "last_active": now,
        "password_changed_at": now,
        "warning_count": 0,
        "vouches": [],
        "age": payload.age,
        "gender": clean_text(payload.gender, field="Gender", max_length=20) if payload.gender and payload.gender.strip() else None,
        "trips_completed": 0,
        "review_count": 0,
        "rating_total": 0,
    }
    try:
        await db.users.insert_one(user)
    except DuplicateKeyError as exc:
        raise HTTPException(status_code=400, detail="This phone number already has an account. Please sign in.") from exc
    return _token_response(user)


@router.post("/auth/login", response_model=TokenResponse)
async def login(payload: LoginRequest, request: Request):
    _require_auth_configured()
    if not await limiter.allowed(f"login:{client_ip(request)}", 20, 60):
        raise HTTPException(status_code=429, detail="Too many sign-in attempts. Try again in a minute.", headers={"Retry-After": "60"})

    try:
        phone = normalize_sa_phone(payload.phone)
    except ValueError:
        phone = ""
    if phone and await limiter.blocked(f"login-fail:{phone}", 5, 900):
        raise HTTPException(
            status_code=429,
            detail="Too many wrong attempts for this number. Try again in 15 minutes.",
            headers={"Retry-After": "900"},
        )

    db = get_db()
    user = await db.users.find_one({"phone": phone}) if phone else None
    stored_hash = user.get("password_hash") if user else None
    if stored_hash:
        password_ok = await verify_password(payload.password, stored_hash)
    else:
        # Unknown number: still run a hash so response time does not reveal it.
        await verify_password(payload.password, _DUMMY_HASH)
        password_ok = False

    if user is None or not password_ok:
        if phone:
            await limiter.allowed(f"login-fail:{phone}", 5, 900)
        raise HTTPException(status_code=401, detail="Wrong phone number or password")

    _reject_if_suspended(user)

    last_active = user.get("last_active")
    stale = not isinstance(last_active, datetime) or (utcnow() - last_active).total_seconds() > LAST_ACTIVE_THROTTLE_SECONDS
    if stale:
        await db.users.update_one({"id": user["id"]}, {"$set": {"last_active": utcnow()}})
    return _token_response(user)


@router.get("/auth/me", response_model=UserProfile)
async def read_me(user: dict = Depends(get_current_user)):
    return own_profile(user)


@router.put("/auth/profile-image", response_model=UserProfile)
async def upload_profile_image(
    payload: ImageUpdateRequest,
    request: Request,
    user: dict = Depends(get_current_user),
):
    """Store a profile photo. For drivers this also submits the photo for verification."""
    await limit_user(request, "profile-image", user["id"], max_events=10, window_seconds=3600)
    content_type, raw = decode_image(payload.image)
    now = utcnow()
    db = get_db()
    await db.images.update_one(
        {"_id": f"avatar:{user['id']}"},
        {"$set": {"content_type": content_type, "data": Binary(raw), "updated_at": now}},
        upsert=True,
    )
    changes: dict = {"avatar_updated_at": now}
    if user["role"] == "driver" and user.get("verification_status") in ("not_submitted", "rejected"):
        changes["verification_status"] = "pending"
    await db.users.update_one({"id": user["id"]}, {"$set": changes})
    return own_profile({**user, **changes})


@router.put("/auth/password", response_model=Message)
async def change_password(
    payload: PasswordChangeRequest,
    request: Request,
    user: dict = Depends(get_current_user),
):
    """Changing the password also signs out every other session."""
    await limit_user(request, "password", user["id"], max_events=5, window_seconds=3600)
    db = get_db()
    stored = await db.users.find_one({"id": user["id"]}, {"password_hash": 1})
    if not stored or not await verify_password(payload.current_password, stored.get("password_hash") or ""):
        raise HTTPException(status_code=403, detail="Your current password is incorrect")
    new_hash = await hash_password(payload.new_password)
    await db.users.update_one({"id": user["id"]}, {"$set": {"password_hash": new_hash, "password_changed_at": utcnow()}})
    return Message(message="Password updated. Sign in again on your other devices.")


@router.delete("/auth/me", response_model=Message)
async def delete_account(
    payload: AccountDeleteRequest,
    request: Request,
    user: dict = Depends(get_current_user),
):
    """Delete the account and the personal data tied to it (POPIA: the right to erasure).

    Removed: the profile and photo, the user's pings, posts (with their photos and voice
    notes), chat messages, suggestions, and reviews written by or about them. Community
    answers they gave stay, but no longer name them. Likes and trip acceptances are dropped.
    """
    await limit_user(request, "delete-account", user["id"], max_events=5, window_seconds=3600)
    db = get_db()
    stored = await db.users.find_one({"id": user["id"]}, {"password_hash": 1})
    if not stored or not await verify_password(payload.password, stored.get("password_hash") or ""):
        raise HTTPException(status_code=403, detail="Your password is incorrect")

    uid = user["id"]
    post_ids = [doc["id"] async for doc in db.posts.find({"author_id": uid}, {"id": 1})]
    media_suffixes = ("", ":front", ":back", ":side")
    media_ids = [f"post:{pid}{suffix}" for pid in post_ids for suffix in media_suffixes] + [f"voice:{pid}" for pid in post_ids]
    await db.images.delete_many({"_id": {"$in": [f"avatar:{uid}", *media_ids]}})
    await db.posts.delete_many({"author_id": uid})
    await db.posts.update_many({"liked_by": uid}, {"$pull": {"liked_by": uid}, "$inc": {"likes": -1}})
    await db.pings.delete_many({"passenger_id": uid})
    await db.pings.update_many({"accepted_driver_ids": uid}, {"$pull": {"accepted_driver_ids": uid}})
    await db.messages.delete_many({"sender_id": uid})
    await db.suggestions.delete_many({"user_id": uid})
    await db.reviews.delete_many({"$or": [{"reviewer_id": uid}, {"target_id": uid}]})
    await db.faqs.delete_many({"author_id": uid, "answer": None})
    await db.faqs.update_many({"answered_by_id": uid}, {"$set": {"answered_by": "Former member", "answered_by_id": None}})
    await db.faqs.update_many({"verified_by": uid}, {"$pull": {"verified_by": uid}})
    await db.users.delete_one({"id": uid})
    return Message(message="Your account and personal data have been deleted.")
