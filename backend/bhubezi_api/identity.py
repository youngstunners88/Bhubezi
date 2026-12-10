"""One identity channel: how a person proves who they are without their password.

`IdentityChannel` is the interface; `RecoveryCodeChannel` is the adapter in use (no
cost, owner decision `identity-channel`, 10 Dec 2026). An SMS one-time-code adapter
can be added later behind the same interface: the routes and the audit log stay
the same, and only a provider key (through the environment) is new.

Recovery codes are 12 characters from Crockford's base32 alphabet, shown to the
person once, and stored only as a bcrypt hash. A used code is replaced at once.

Every issue, success and failure is written to `auth_events` with the user id, the
event, a hashed IP address and the time. MongoDB removes events after 180 days. No
code, password or phone number is ever stored there in clear.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
from typing import Literal, Protocol

from fastapi import Request

from .config import get_settings
from .db import get_db
from .security import client_ip, hash_password, verify_password
from .util import utcnow

Purpose = Literal["recovery"]
AuthEvent = Literal["recovery_issued", "reset_succeeded", "reset_failed"]

CROCKFORD = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
CODE_LENGTH = 12
AUTH_EVENTS_TTL_SECONDS = 180 * 24 * 3600


class IdentityChannel(Protocol):
    async def issue(self, user: dict, purpose: Purpose) -> str | None:
        """Create a secret for the person. Returns it only when it must be shown in the app."""

    async def verify(self, user: dict | None, purpose: Purpose, secret: str) -> bool:
        """Check the secret. Takes the same time whether or not the user exists."""


def normalise_code(raw: str) -> str:
    """Accept what people type: any case, spaces or dashes, and O/I/L for 0/1/1."""
    cleaned = raw.upper().replace("-", "").replace(" ", "")
    return cleaned.translate(str.maketrans({"O": "0", "I": "1", "L": "1"}))


def format_code(code: str) -> str:
    return "-".join(code[i : i + 4] for i in range(0, len(code), 4))


def new_recovery_code() -> str:
    return "".join(secrets.choice(CROCKFORD) for _ in range(CODE_LENGTH))


# A valid bcrypt hash of a discarded code, so an unknown phone costs the same time.
_DUMMY_CODE_HASH = "$2b$12$OzIS9NfC4t2T7L.1JTocNeuRgFW83RKLdI71Sd2yfvXVuENWwn9cC"


class RecoveryCodeChannel:
    async def issue(self, user: dict, purpose: Purpose = "recovery") -> str:
        code = new_recovery_code()
        await get_db().users.update_one(
            {"id": user["id"]},
            {"$set": {"recovery_code_hash": await hash_password(code), "recovery_code_issued_at": utcnow()}},
        )
        return format_code(code)

    async def verify(self, user: dict | None, purpose: Purpose, secret: str) -> bool:
        code = normalise_code(secret)
        stored = (user or {}).get("recovery_code_hash")
        if not stored or len(code) != CODE_LENGTH or any(ch not in CROCKFORD for ch in code):
            await verify_password("not-a-code", _DUMMY_CODE_HASH)  # same time either way
            return False
        return await verify_password(code, stored)


def get_channel() -> IdentityChannel:
    return RecoveryCodeChannel()


def hash_ip(request: Request) -> str:
    pepper = (get_settings().jwt_secret or "bhubezi").encode()
    return hmac.new(pepper, client_ip(request).encode(), hashlib.sha256).hexdigest()[:32]


async def audit(request: Request, event: AuthEvent, user_id: str | None) -> None:
    await get_db().auth_events.insert_one({"user_id": user_id, "event": event, "ip_hash": hash_ip(request), "at": utcnow()})
