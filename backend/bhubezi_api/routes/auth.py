"""Accounts: register, sign in, profile photo, password change and reset, account deletion."""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Request
from pymongo.errors import DuplicateKeyError

from ..config import get_settings
from ..db import get_db
from ..erasure import erase_user
from ..identity import audit, get_channel
from ..media import get_media
from ..models import (
    MAX_NAME,
    AccountDeleteRequest,
    ImageUpdateRequest,
    LoginRequest,
    Message,
    PasswordChangeRequest,
    PasswordResetRequest,
    RecoveryCodeRequest,
    RecoveryCodeResponse,
    RegisterRequest,
    TokenResponse,
    UserProfile,
    Vehicle,
    VehiclePhotoRequest,
)
from ..referrals import record_referral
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
    require_roles,
    verify_password,
)
from ..serializers import own_profile
from ..testaccounts import is_test_registration, sweep_if_due, test_account_fields
from ..util import clean_text, new_id, normalize_sa_phone, utcnow

router = APIRouter(prefix="/api", tags=["auth"])

LAST_ACTIVE_THROTTLE_SECONDS = 300
SIGN_IN_DISABLED = "Sign-in is not configured on the server"


def _require_auth_configured() -> None:
    if get_settings().jwt_secret is None:
        raise HTTPException(status_code=503, detail=SIGN_IN_DISABLED)


def _token_response(user: dict, recovery_code: str | None = None) -> TokenResponse:
    try:
        token = create_access_token(user["id"], user.get("password_changed_at") or utcnow())
    except AuthNotConfigured as exc:
        raise HTTPException(status_code=503, detail=SIGN_IN_DISABLED) from exc
    return TokenResponse(access_token=token, user=own_profile(user), recovery_code=recovery_code)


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
    if is_test_registration(request):
        user.update(test_account_fields(now))
    try:
        await db.users.insert_one(user)
    except DuplicateKeyError as exc:
        raise HTTPException(status_code=400, detail="This phone number already has an account. Please sign in.") from exc
    user["referred_by"] = await record_referral(user, payload.referred_by)
    # The recovery code is shown once, right after sign-up, and stored only as a hash.
    code = await get_channel().issue(user, "recovery")
    await audit(request, "recovery_issued", user["id"])
    stored = await db.users.find_one({"id": user["id"]}, {"_id": 0, "recovery_code_hash": 1})
    user["recovery_code_hash"] = (stored or {}).get("recovery_code_hash")
    await sweep_if_due(db)
    return _token_response(user, code)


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
    await get_media().put(f"avatar:{user['id']}", raw, content_type)
    changes: dict = {"avatar_updated_at": now}
    if user["role"] == "driver" and user.get("verification_status") in ("not_submitted", "rejected"):
        changes["verification_status"] = "pending"
    await db.users.update_one({"id": user["id"]}, {"$set": changes})
    return own_profile({**user, **changes})


@router.put("/auth/vehicle-photo", response_model=UserProfile)
async def upload_vehicle_photo(
    payload: VehiclePhotoRequest,
    request: Request,
    user: dict = Depends(get_current_user),
):
    """A driver's taxi photo (front or side) for verification. Stored privately."""
    require_roles(user, "driver")
    await limit_user(request, "vehicle-photo", user["id"], max_events=12, window_seconds=3600)
    content_type, raw = decode_image(payload.image)
    await get_media().put(f"vehicle:{user['id']}:{payload.side}", raw, content_type, private=True)
    now = utcnow()
    await get_db().users.update_one({"id": user["id"]}, {"$set": {f"vehicle_photos.{payload.side}": now}})
    photos = {**(user.get("vehicle_photos") or {}), payload.side: now}
    return own_profile({**user, "vehicle_photos": photos})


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

    The work is done by `erasure.erase_user`, the only code that deletes a person.
    """
    await limit_user(request, "delete-account", user["id"], max_events=5, window_seconds=3600)
    db = get_db()
    stored = await db.users.find_one({"id": user["id"]}, {"password_hash": 1})
    if not stored or not await verify_password(payload.password, stored.get("password_hash") or ""):
        raise HTTPException(status_code=403, detail="Your password is incorrect")

    await erase_user(db, get_media(), user["id"])
    return Message(message="Your account and personal data have been deleted.")


@router.post("/auth/recovery-code", response_model=RecoveryCodeResponse)
async def new_recovery_code(
    payload: RecoveryCodeRequest,
    request: Request,
    user: dict = Depends(get_current_user),
):
    """Replace the recovery code. Needs the password, so a stolen session alone cannot do it."""
    await limit_user(request, "recovery-code", user["id"], max_events=5, window_seconds=3600)
    db = get_db()
    stored = await db.users.find_one({"id": user["id"]}, {"password_hash": 1})
    if not stored or not await verify_password(payload.password, stored.get("password_hash") or ""):
        raise HTTPException(status_code=403, detail="Your password is incorrect")
    code = await get_channel().issue(user, "recovery")
    await audit(request, "recovery_issued", user["id"])
    return RecoveryCodeResponse(recovery_code=code)


RESET_FAILED = "Invalid phone number or recovery code"


@router.post("/auth/password-reset", response_model=TokenResponse)
async def reset_password(payload: PasswordResetRequest, request: Request):
    """Forgot password: the recovery code proves who you are (it replaces the bearer token).

    Limited per connection and per phone; 5 wrong codes lock that phone for an hour.
    Unknown phones and wrong codes get the same answer in the same time. Success sets a
    new password, signs out every other session and issues a fresh recovery code.
    """
    _require_auth_configured()
    if not await limiter.allowed(f"reset:{client_ip(request)}", 10, 3600):
        raise HTTPException(status_code=429, detail="Too many reset attempts. Try again later.", headers={"Retry-After": "3600"})
    try:
        phone = normalize_sa_phone(payload.phone)
    except ValueError:
        phone = ""
    if phone and await limiter.blocked(f"reset-fail:{phone}", 5, 3600):
        raise HTTPException(
            status_code=429,
            detail="Too many wrong codes for this number. Try again in an hour.",
            headers={"Retry-After": "3600"},
        )

    db = get_db()
    user = await db.users.find_one({"phone": phone}, {"_id": 0}) if phone else None
    if not await get_channel().verify(user, "recovery", payload.secret):
        if phone:
            await limiter.allowed(f"reset-fail:{phone}", 5, 3600)
        await audit(request, "reset_failed", user["id"] if user else None)
        raise HTTPException(status_code=401, detail=RESET_FAILED)
    _reject_if_suspended(user)

    now = utcnow()
    new_hash = await hash_password(payload.new_password)
    await db.users.update_one({"id": user["id"]}, {"$set": {"password_hash": new_hash, "password_changed_at": now}})
    await audit(request, "reset_succeeded", user["id"])
    code = await get_channel().issue(user, "recovery")
    await audit(request, "recovery_issued", user["id"])
    fresh = await db.users.find_one({"id": user["id"]}, {"_id": 0, "password_hash": 0})
    return _token_response(fresh or {**user, "password_changed_at": now}, code)
