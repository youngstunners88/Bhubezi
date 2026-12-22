"""Cross-cutting guarantees: every endpoint is tested, config is safe, limits hold."""

from __future__ import annotations

import pathlib
import re

import pytest
from starlette.requests import Request

from bhubezi_api import security
from bhubezi_api.config import ConfigError, get_settings
from bhubezi_api.main import create_app
from bhubezi_api.util import normalize_sa_phone

TESTS = pathlib.Path(__file__).parent


def test_every_endpoint_is_exercised_by_a_test():
    """Adding an endpoint without a test fails the build.

    Each method of each path must be called with that method on that exact path, for
    example `.put(f"/api/posts/{post['id']}"` for PUT /api/posts/{post_id}. A longer
    path that only starts with it (/api/posts/{id}/like) does not count.
    """
    source = "\n".join(p.read_text() for p in TESTS.glob("test_*.py") if p.name != "test_platform.py")
    source += (TESTS / "conftest.py").read_text()
    segment = r"(?:\{[^}]*\}|[^/\s\"'?{}])+"  # a path parameter: a literal or an f-string {expression}
    missing = []
    for path, operations in create_app().openapi()["paths"].items():
        pattern = re.sub(r"\\\{[a-z_]+\\\}", lambda _: segment, re.escape(path))
        for method in operations:
            call = rf"(?:\.{method}\(|\.request\(\s*[\"']{method.upper()}[\"']\s*,)\s*f?[\"']{pattern}(?=[\"'?])"
            if not re.search(call, source):
                missing.append(f"{method.upper()} {path}")
    assert missing == []


def test_short_secret_is_refused(monkeypatch):
    monkeypatch.setenv("JWT_SECRET", "too-short")
    get_settings.cache_clear()
    with pytest.raises(ConfigError):
        get_settings()
    get_settings.cache_clear()


def test_production_without_secret_disables_sign_in(monkeypatch):
    monkeypatch.delenv("JWT_SECRET", raising=False)
    monkeypatch.delenv("SECRET_KEY", raising=False)
    monkeypatch.setenv("VERCEL_ENV", "production")
    get_settings.cache_clear()
    settings = get_settings()
    assert settings.jwt_secret is None and settings.docs_enabled is False
    get_settings.cache_clear()


async def test_production_hides_api_docs(monkeypatch):
    monkeypatch.setenv("VERCEL_ENV", "production")
    get_settings.cache_clear()
    app = create_app()
    assert app.docs_url is None and app.openapi_url is None
    get_settings.cache_clear()


async def test_sign_in_without_secret_is_a_clean_503(client, monkeypatch):
    monkeypatch.delenv("JWT_SECRET", raising=False)
    monkeypatch.setenv("VERCEL_ENV", "production")
    get_settings.cache_clear()
    res = await client.post("/api/auth/login", json={"phone": "0712345678", "password": "whatever1"})
    assert res.status_code == 503
    get_settings.cache_clear()


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("071 234 5678", "+27712345678"),
        ("+27 71 234 5678", "+27712345678"),
        ("27712345678", "+27712345678"),
        ("(011) 555-1234", "+27115551234"),
    ],
)
def test_phone_normalisation(raw, expected):
    assert normalize_sa_phone(raw) == expected


@pytest.mark.parametrize("raw", ["12345", "0712345678901", "+1 212 555 0100", "07a2345678"])
def test_phone_rejects(raw):
    with pytest.raises(ValueError):
        normalize_sa_phone(raw)


def test_rate_limiter_counts_correctly_across_a_sweep():
    """Regression: a sweep used to drop the queue being written, losing that event."""
    limiter = security.SlidingWindowLimiter()
    limiter._last_sweep = -1000.0  # force a sweep on the next call
    assert limiter.allowed("k", 1, 60)
    assert not limiter.allowed("k", 1, 60)


def test_rate_limiter_window():
    limiter = security.SlidingWindowLimiter()
    assert all(limiter.allowed("k", 3, 60) for _ in range(3))
    assert not limiter.allowed("k", 3, 60)
    assert limiter.blocked("k", 3, 60)
    assert limiter.allowed("other", 3, 60)


async def test_shared_limiter_counts_across_instances(database):
    """Two instances share one count: the limit is global, not per function instance."""
    first, second = security.SharedLimiter(), security.SharedLimiter()
    assert await first.allowed("shared-key", 2, 60)
    assert await second.allowed("shared-key", 2, 60)
    assert not await first.allowed("shared-key", 2, 60)
    assert await second.blocked("shared-key", 2, 60)
    assert await first.allowed("another-key", 2, 60)


async def test_shared_limiter_stores_no_raw_keys(database):
    await security.SharedLimiter().allowed("login-fail:+27821234567", 5, 900)
    doc = await database.rate_limits.find_one({})
    assert "27821234567" not in str(doc)
    assert doc["expires_at"] is not None


async def test_shared_limiter_falls_back_when_the_database_fails(monkeypatch):
    limiter = security.SharedLimiter()

    def broken_db():
        raise RuntimeError("database down")

    monkeypatch.setattr(security, "get_db", broken_db)
    assert await limiter.allowed("k", 1, 60)  # the per-instance limiter answers
    assert not await limiter.allowed("k", 1, 60)


async def test_registration_is_rate_limited_per_connection(client):
    codes = []
    for i in range(11):
        res = await client.post("/api/auth/register", json={"name": f"Bot {i}", "phone": f"07900000{i:02d}", "password": "sharp-sharp-123"})
        codes.append(res.status_code)
    assert codes[:10] == [201] * 10 and codes[10] == 429


@pytest.mark.parametrize(
    "text,blocked",
    [
        ("Bree is full, use Noord", False),
        ("check https://evil.example", True),
        ("www.taxi.co.za", True),
        ("bit.ly/abc", True),
        ("Sex", True),
        ("Essex Street rank", False),  # word boundary: no false positive
    ],
)
def test_moderation(text, blocked):
    assert (security.moderation_violation(text) is not None) is blocked


async def test_validation_errors_are_short_and_do_not_echo_input(client):
    res = await client.post("/api/auth/login", json={"phone": "<script>", "password": ""})
    assert res.status_code == 422
    assert "<script>" not in res.text


def test_mongo_url_accepts_the_vercel_atlas_integration_name(monkeypatch):
    from bhubezi_api import config

    for name in config.MONGO_URL_NAMES:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("BHUBEZI_MONGODB_URI", "mongodb+srv://integration.example")
    assert config._mongo_url() == "mongodb+srv://integration.example"
    monkeypatch.setenv("MONGODB_URI", "mongodb://own.example")
    assert config._mongo_url() == "mongodb://own.example"  # our own name wins


def test_monitoring_is_off_without_a_dsn(monkeypatch):
    from bhubezi_api import monitoring

    monkeypatch.delenv("SENTRY_DSN", raising=False)
    assert monitoring.init_monitoring() is False


def test_monitoring_never_sends_bodies_or_user_details(monkeypatch):
    from bhubezi_api import monitoring

    seen = {}
    monkeypatch.setenv("SENTRY_DSN", "https://public@o0.ingest.sentry.io/0")
    monkeypatch.setattr(monitoring.sentry_sdk, "init", lambda **kwargs: seen.update(kwargs))
    assert monitoring.init_monitoring() is True
    assert seen["data_collection"]["http_bodies"] == []
    assert seen["data_collection"]["user_info"] is False
    assert seen["data_collection"]["stack_frame_variables"] is False


def test_client_ip_can_come_from_a_trusted_proxy_header(monkeypatch):
    def ip(headers):
        raw = [(k.encode(), v.encode()) for k, v in headers.items()]
        return security.client_ip(Request({"type": "http", "headers": raw, "client": ("10.0.0.9", 1)}))

    monkeypatch.delenv("CLIENT_IP_HEADER", raising=False)
    assert ip({"x-forwarded-for": "1.1.1.1, 2.2.2.2"}) == "1.1.1.1"
    monkeypatch.setenv("CLIENT_IP_HEADER", "CF-Connecting-IP")
    assert ip({"x-forwarded-for": "6.6.6.6", "cf-connecting-ip": "3.3.3.3"}) == "3.3.3.3"
    assert ip({"x-forwarded-for": "6.6.6.6"}) == "10.0.0.9"  # never a header the caller can forge
