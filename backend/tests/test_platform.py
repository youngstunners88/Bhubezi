"""Cross-cutting guarantees: every endpoint is tested, config is safe, limits hold."""

from __future__ import annotations

import pathlib
import re

import pytest

from bhubezi_api import security
from bhubezi_api.config import ConfigError, get_settings
from bhubezi_api.main import create_app
from bhubezi_api.util import normalize_sa_phone

TESTS = pathlib.Path(__file__).parent


def test_every_endpoint_is_exercised_by_a_test():
    """Adding an endpoint without a test fails the build."""
    source = "\n".join(p.read_text() for p in TESTS.glob("test_*.py") if p.name != "test_platform.py")
    source += (TESTS / "conftest.py").read_text()
    missing = []
    for path, operations in create_app().openapi()["paths"].items():
        # /api/pings/{ping_id}/accept -> regex that matches the f-string or literal used in tests
        pattern = re.escape(path)
        pattern = re.sub(r"\\\{[a-z_]+\\\}", lambda _: r"[^/\s]+", pattern)
        if not re.search(pattern, source):
            missing.append(f"{','.join(operations).upper()} {path}")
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
