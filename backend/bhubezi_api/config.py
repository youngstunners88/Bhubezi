"""Environment configuration.

Secrets are never hard-coded. If no JWT secret is configured the API refuses to
issue tokens (a readable 503 on the auth endpoints) instead of falling back to a
known key that anyone could use to forge logins. Only a local development run
(VERCEL_ENV unset) gets a throwaway random secret.
"""

from __future__ import annotations

import os
import secrets
from dataclasses import dataclass
from functools import lru_cache

from .util import normalize_sa_phone

MIN_SECRET_BYTES = 32


class ConfigError(RuntimeError):
    pass


def _list(value: str | None) -> tuple[str, ...]:
    if not value:
        return ()
    return tuple(item.strip() for item in value.split(",") if item.strip())


@dataclass(frozen=True)
class Settings:
    environment: str
    is_production: bool
    mongo_url: str
    db_name: str
    jwt_secret: str | None
    token_ttl_hours: int
    admin_phones: frozenset[str]
    cors_origins: tuple[str, ...]
    docs_enabled: bool

    @property
    def database_configured(self) -> bool:
        return bool(self.mongo_url)


def _resolve_secret(is_production: bool) -> str | None:
    # SECRET_KEY is the name the old Render blueprint used; keep accepting it.
    secret = os.environ.get("JWT_SECRET") or os.environ.get("SECRET_KEY") or ""
    if secret:
        if len(secret.encode("utf-8")) < MIN_SECRET_BYTES:
            raise ConfigError(f"JWT_SECRET must be at least {MIN_SECRET_BYTES} bytes. Generate one with: openssl rand -base64 48")
        return secret
    if is_production:
        return None
    return secrets.token_urlsafe(48)  # throwaway secret for local development


def _admin_phones() -> frozenset[str]:
    phones = set()
    for raw in _list(os.environ.get("ADMIN_PHONES")):
        try:
            phones.add(normalize_sa_phone(raw))
        except ValueError:
            continue
    return frozenset(phones)


# Names the connection string may arrive under: our own, the Vercel MongoDB Atlas
# integration's (prefixed with the project name), and the legacy local one.
MONGO_URL_NAMES = ("MONGODB_URI", "BHUBEZI_MONGODB_URI", "MONGO_URL")


def _mongo_url() -> str:
    return next((os.environ[name] for name in MONGO_URL_NAMES if os.environ.get(name)), "")


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    environment = os.environ.get("VERCEL_ENV") or os.environ.get("APP_ENV") or "development"
    is_production = environment == "production"
    return Settings(
        environment=environment,
        is_production=is_production,
        mongo_url=_mongo_url(),
        db_name=os.environ.get("DB_NAME") or "bhubezi",
        jwt_secret=_resolve_secret(is_production),
        token_ttl_hours=int(os.environ.get("TOKEN_TTL_HOURS") or 168),
        admin_phones=_admin_phones(),
        cors_origins=_list(os.environ.get("CORS_ORIGINS")),
        # Keep the interactive docs available locally, do not advertise the API surface in production.
        docs_enabled=not is_production,
    )
