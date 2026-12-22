"""Passwords, tokens, request guards, rate limiting, moderation and upload checks."""

from __future__ import annotations

import base64
import binascii
import hashlib
import logging
import os
import re
import threading
import time
from collections import defaultdict, deque
from datetime import UTC, datetime, timedelta
from typing import Awaitable, Callable

import bcrypt
import jwt
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pymongo.errors import PyMongoError
from starlette.concurrency import run_in_threadpool

from .config import get_settings
from .db import get_db
from .models import Role
from .util import normalize_sa_phone, utcnow

logger = logging.getLogger("bhubezi.security")

# Roles that may publish rank conditions or answer fare questions.
TRUSTED_ROLES: tuple[Role, ...] = ("driver", "marshal")
VOUCHES_REQUIRED = 3  # a marshal needs this many verified drivers to vouch for them

# A valid hash of a discarded password. Used so that "unknown phone" and "wrong
# password" take the same time, which hides whether a phone number is registered.
_DUMMY_HASH = b"$2b$12$OzIS9NfC4t2T7L.1JTocNeuRgFW83RKLdI71Sd2yfvXVuENWwn9cC"


# 12 in every deployed environment; the test suite lowers it to stay fast.
BCRYPT_ROUNDS = 12


class AuthNotConfigured(RuntimeError):
    pass


# ---------- Passwords ----------


async def hash_password(plain: str) -> str:
    data = plain.encode("utf-8")
    if len(data) > 72:
        raise HTTPException(status_code=422, detail="Password must be 72 bytes or fewer")
    return (await run_in_threadpool(bcrypt.hashpw, data, bcrypt.gensalt(rounds=BCRYPT_ROUNDS))).decode("ascii")


async def verify_password(plain: str, hashed: str | bytes) -> bool:
    data = plain.encode("utf-8")
    if len(data) > 72:
        return False
    try:
        return bool(await run_in_threadpool(bcrypt.checkpw, data, hashed.encode("ascii") if isinstance(hashed, str) else hashed))
    except ValueError:  # malformed stored hash
        return False


# ---------- Tokens ----------


def _secret() -> str:
    secret = get_settings().jwt_secret
    if secret is None:
        raise AuthNotConfigured("JWT_SECRET is not configured")
    return secret


def create_access_token(user_id: str, password_changed_at: datetime) -> str:
    now = utcnow()
    payload = {
        "sub": user_id,
        "iat": now,
        "exp": now + timedelta(hours=get_settings().token_ttl_hours),
        "pwd": int(password_changed_at.timestamp()),
        "typ": "access",
    }
    return jwt.encode(payload, _secret(), algorithm="HS256")


def decode_access_token(token: str) -> dict:
    payload = jwt.decode(
        token,
        _secret(),
        algorithms=["HS256"],
        options={"require": ["exp", "sub", "iat", "pwd"]},
    )
    if payload.get("typ") != "access" or not isinstance(payload.get("sub"), str):
        raise jwt.InvalidTokenError("Unexpected token type")
    return payload


# ---------- Request guards ----------

_bearer = HTTPBearer(auto_error=False)


def client_ip(request: Request) -> str:
    """The caller's address, for rate limits. By default the first X-Forwarded-For entry,
    which Vercel and Traefik both overwrite. Behind a proxy that only appends to it (such
    as Cloudflare), set CLIENT_IP_HEADER to the header that proxy always overwrites, and
    make sure nothing can reach the server except through that proxy."""
    trusted = os.environ.get("CLIENT_IP_HEADER", "").strip()
    if trusted:
        value = request.headers.get(trusted, "").strip()
        return value or (request.client.host if request.client else "unknown")
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    real_ip = request.headers.get("x-real-ip")
    if real_ip:
        return real_ip.strip()
    return request.client.host if request.client else "unknown"


def avatar_url_for(user_id: str, version: datetime | None) -> str | None:
    if version is None:
        return None
    stamp = int(version.timestamp()) if version else 0
    return f"/api/images/avatar/{user_id}?v={stamp}"


def is_admin(user: dict) -> bool:
    try:
        return normalize_sa_phone(user.get("phone", "")) in get_settings().admin_phones
    except ValueError:
        return False


def is_legit_marshal(user: dict) -> bool:
    return user.get("role") == "marshal" and len(user.get("vouches") or []) >= VOUCHES_REQUIRED


def is_trusted_driver(user: dict) -> bool:
    return user.get("role") == "driver" and bool(user.get("verified"))


def may_verify_drivers(user: dict) -> bool:
    return is_admin(user) or is_legit_marshal(user)


def require_roles(user: dict, *roles: str) -> None:
    if user.get("role") not in roles:
        raise HTTPException(status_code=403, detail="Your role is not allowed to do that")


async def _load_user(token: str) -> dict:
    try:
        payload = decode_access_token(token)
    except AuthNotConfigured as exc:
        raise HTTPException(status_code=503, detail="Sign-in is not configured on the server") from exc
    except jwt.PyJWTError as exc:
        raise HTTPException(status_code=401, detail="Your session is invalid or has expired. Please sign in again.") from exc

    try:
        user = await get_db().users.find_one({"id": payload["sub"]}, {"_id": 0, "password_hash": 0})
    except PyMongoError as exc:
        raise HTTPException(status_code=503, detail="Database unavailable") from exc
    if user is None:
        raise HTTPException(status_code=401, detail="Your session is no longer valid. Please sign in again.")

    # Tokens issued before the last password change are rejected.
    changed_at = user.get("password_changed_at")
    if changed_at is not None:
        if int(payload.get("pwd", 0)) < int(changed_at.timestamp()):
            raise HTTPException(status_code=401, detail="Password was changed. Please sign in again.")

    suspended_until = user.get("suspended_until")
    if suspended_until is not None and suspended_until > utcnow():
        raise HTTPException(
            status_code=403,
            detail="This account is suspended until " + suspended_until.strftime("%d %b %Y"),
        )
    user["is_admin"] = is_admin(user)
    user["is_legitimate"] = is_legit_marshal(user)
    return user


async def get_optional_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
) -> dict | None:
    """Signed-in user when a token is present. An invalid token is still rejected."""
    if credentials is None:
        return None
    return await _load_user(credentials.credentials)


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
) -> dict:
    if credentials is None:
        raise HTTPException(
            status_code=401,
            detail="Please sign in to continue",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return await _load_user(credentials.credentials)


# ---------- Rate limiting ----------


class SlidingWindowLimiter:
    """Best-effort in-memory limiter (per function instance)."""

    def __init__(self) -> None:
        self._events: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()  # sync methods: a plain lock, never held across an await
        self._last_sweep = time.monotonic()

    def reset(self) -> None:
        with self._lock:
            self._events.clear()

    def _sweep(self, now: float) -> None:
        if now - self._last_sweep < 60:
            return
        self._last_sweep = now
        for key in [k for k, q in self._events.items() if not q]:
            del self._events[key]

    def allowed(self, key: str, limit: int, window_seconds: float) -> bool:
        now = time.monotonic()
        with self._lock:
            self._sweep(now)  # before taking the queue, so the sweep can never discard it mid-use
            queue = self._events[key]
            cutoff = now - window_seconds
            while queue and queue[0] <= cutoff:
                queue.popleft()
            if len(queue) >= limit:
                return False
            queue.append(now)
            return True

    def blocked(self, key: str, limit: int, window_seconds: float) -> bool:
        """Check without recording an event."""
        now = time.monotonic()
        with self._lock:
            queue = self._events.get(key, ())
            cutoff = now - window_seconds
            return len([t for t in queue if t > cutoff]) >= limit


class SharedLimiter:
    """Rate limits shared by every function instance, kept in MongoDB.

    Vercel runs several instances at once, so per-instance memory would let a client
    multiply every limit. Counts live in fixed windows; the decision weighs the previous
    window by how much of it still overlaps (a sliding-window estimate). Keys are hashed,
    so phone numbers and IP addresses are never stored. MongoDB removes old windows by
    itself (TTL index). If the database is unreachable, the per-instance limiter takes
    over rather than letting every request through.
    """

    COLLECTION = "rate_limits"

    def __init__(self) -> None:
        self.fallback = SlidingWindowLimiter()

    def reset(self) -> None:
        self.fallback.reset()

    @staticmethod
    def _doc_id(key: str, window_seconds: float, index: int) -> str:
        digest = hashlib.sha256(key.encode()).hexdigest()[:32]
        return f"{digest}:{int(window_seconds)}:{index}"

    async def _estimate(self, collection, key: str, window_seconds: float, now: float) -> tuple[float, int]:
        index = int(now // window_seconds)
        ids = [self._doc_id(key, window_seconds, index - 1), self._doc_id(key, window_seconds, index)]
        counts = {doc["_id"]: doc.get("n", 0) async for doc in collection.find({"_id": {"$in": ids}})}
        overlap = 1 - (now - index * window_seconds) / window_seconds
        return counts.get(ids[0], 0) * overlap + counts.get(ids[1], 0), index

    async def allowed(self, key: str, limit: int, window_seconds: float) -> bool:
        now = time.time()
        try:
            collection = get_db()[self.COLLECTION]
            estimate, index = await self._estimate(collection, key, window_seconds, now)
            if estimate >= limit:
                return False
            expires = datetime.fromtimestamp((index + 2) * window_seconds, tz=UTC)
            await collection.update_one(
                {"_id": self._doc_id(key, window_seconds, index)},
                {"$inc": {"n": 1}, "$setOnInsert": {"expires_at": expires}},
                upsert=True,
            )
            return True
        except Exception:  # noqa: BLE001 - never fail a request because the limiter's store is down
            logger.warning("Shared rate limiter unavailable; using the per-instance limiter")
            return self.fallback.allowed(key, limit, window_seconds)

    async def blocked(self, key: str, limit: int, window_seconds: float) -> bool:
        """Check without recording an event."""
        try:
            estimate, _ = await self._estimate(get_db()[self.COLLECTION], key, window_seconds, time.time())
            return estimate >= limit
        except Exception:  # noqa: BLE001
            return self.fallback.blocked(key, limit, window_seconds)


limiter = SharedLimiter()


def rate_limit(name: str, *, max_events: int, window_seconds: int) -> Callable[..., Awaitable[None]]:
    """Limit unauthenticated endpoints per client IP."""

    async def dependency(request: Request) -> None:
        if not await limiter.allowed(f"{name}:{client_ip(request)}", max_events, window_seconds):
            raise HTTPException(
                status_code=429,
                detail="Too many requests. Slow down and try again shortly.",
                headers={"Retry-After": str(window_seconds)},
            )

    return dependency


async def limit_user(request: Request, name: str, user_id: str, *, max_events: int, window_seconds: int) -> None:
    """Limit an action per signed-in user (await it inside the handler)."""
    if not await limiter.allowed(f"{name}:{user_id}", max_events, window_seconds):
        raise HTTPException(
            status_code=429,
            detail="You are doing that too often. Slow down and try again shortly.",
            headers={"Retry-After": str(window_seconds)},
        )


# ---------- Moderation (same rules as the original app) ----------

_LINK_PATTERN = re.compile(
    r"(?:https?://|www\.)\S+"
    r"|\b[a-z0-9][a-z0-9-]*\.(?:com|co\.za|org|net|io|app|za|africa)\b"
    r"|\b(?:t\.me|wa\.me|bit\.ly|tinyurl\.com)/\S*",
    re.IGNORECASE,
)
_EXPLICIT_PATTERN = re.compile(
    r"\b(?:nudes?|naked|porn|sex|xxx|explicit|nsfw|only\s?fans?)\b",
    re.IGNORECASE,
)
SUSPENSION_DAYS = 13

LINKS_REASON = "Links are not allowed. Keep the conversation on the rank, not on other sites."
EXPLICIT_REASON = "Explicit content is not allowed. Your account is suspended for 13 days."


def moderation_violation(text: str) -> str | None:
    """Return a reason string when the text breaks the community rules."""
    if _LINK_PATTERN.search(text):
        return LINKS_REASON
    if _EXPLICIT_PATTERN.search(text):
        return EXPLICIT_REASON
    return None


async def suspend_user(user_id: str, reason: str) -> datetime:
    until = utcnow() + timedelta(days=SUSPENSION_DAYS)
    await get_db().users.update_one(
        {"id": user_id},
        {"$set": {"suspended_until": until, "suspension_reason": reason}, "$inc": {"warning_count": 1}},
    )
    return until


# ---------- Uploads ----------

MAX_IMAGE_BYTES = 1024 * 1024
_DATA_URL_HEADER = re.compile(r"data:image/(png|jpe?g|webp);base64", re.IGNORECASE)


def decode_image(data_url: str) -> tuple[str, bytes]:
    """Strictly decode a base64 image and confirm the bytes really are that image type."""
    header, separator, payload = data_url.partition(",")
    match = _DATA_URL_HEADER.fullmatch(header.strip()) if separator else None
    if match is None:
        raise HTTPException(status_code=422, detail="Image must be a PNG, JPEG or WebP photo")
    kind = match.group(1).lower()
    try:
        raw = base64.b64decode(payload, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise HTTPException(status_code=422, detail="Image data is corrupt") from exc
    if len(raw) < 16:
        raise HTTPException(status_code=422, detail="Image data is corrupt")
    if len(raw) > MAX_IMAGE_BYTES:
        raise HTTPException(status_code=422, detail="Image must be under 1 MB")

    valid = {
        "png": raw.startswith(b"\x89PNG\r\n\x1a\n"),
        "jpeg": raw.startswith(b"\xff\xd8\xff"),
        "jpg": raw.startswith(b"\xff\xd8\xff"),
        "webp": raw[:4] == b"RIFF" and raw[8:12] == b"WEBP",
    }[kind]
    if not valid:
        raise HTTPException(status_code=422, detail="Image does not match its declared type")
    content_type = "image/jpeg" if kind in ("jpeg", "jpg") else f"image/{kind}"
    return content_type, raw


MAX_AUDIO_BYTES = 1024 * 1024
_AUDIO_HEADER = re.compile(r"data:audio/(webm|ogg|mp4|mpeg|aac|x-m4a)(?:;codecs=[\w.,-]+)?;base64", re.IGNORECASE)


def decode_audio(data_url: str) -> tuple[str, bytes]:
    """Strictly decode a recorded voice note (WebM, Ogg or MP4 audio, under 1 MB)."""
    header, separator, payload = data_url.partition(",")
    match = _AUDIO_HEADER.fullmatch(header.strip()) if separator else None
    if match is None:
        raise HTTPException(status_code=422, detail="Voice note must be WebM, Ogg or MP4 audio")
    try:
        raw = base64.b64decode(payload, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise HTTPException(status_code=422, detail="Voice note is corrupt") from exc
    if len(raw) < 16:
        raise HTTPException(status_code=422, detail="Voice note is corrupt")
    if len(raw) > MAX_AUDIO_BYTES:
        raise HTTPException(status_code=422, detail="Voice note must be under 1 MB (about a minute)")
    kind = match.group(1).lower()
    if raw.startswith(b"\x1aE\xdf\xa3"):
        content_type = "audio/webm"
    elif raw.startswith(b"OggS"):
        content_type = "audio/ogg"
    elif raw[4:8] == b"ftyp":
        content_type = "audio/mp4"
    elif kind in ("mpeg", "aac") and (raw[:3] == b"ID3" or raw[0] == 0xFF):
        content_type = "audio/mpeg" if kind == "mpeg" else "audio/aac"
    else:
        raise HTTPException(status_code=422, detail="Voice note does not match its declared type")
    return content_type, raw


async def enforce_moderation(user: dict, text: str) -> None:
    """Apply the community rules to user-generated text.

    Links are simply rejected. Explicit content suspends the author for 13 days
    (the original app's rule) - on the server, so it cannot be bypassed.
    """
    reason = moderation_violation(text)
    if reason is None:
        return
    if reason == EXPLICIT_REASON:
        await suspend_user(user["id"], reason)
    raise HTTPException(status_code=403 if reason == EXPLICIT_REASON else 422, detail=reason)
