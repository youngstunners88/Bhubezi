"""Test harness: a real MongoDB (MONGODB_URI, default localhost) and the real app.

Every test gets an empty database with the reference data seeded, and a fresh
rate limiter, so tests never depend on each other.
"""

from __future__ import annotations

import base64
import itertools
import os

import pytest
from httpx import ASGITransport, AsyncClient

os.environ.setdefault("MONGODB_URI", "mongodb://127.0.0.1:27017")
os.environ["DB_NAME"] = "bhubezi_test"
os.environ["APP_ENV"] = "test"
os.environ["JWT_SECRET"] = "test-secret-" + "x" * 40
os.environ["ADMIN_PHONES"] = "0820000000"

from bhubezi_api import security  # noqa: E402

security.BCRYPT_ROUNDS = 4  # fast hashes in tests; production keeps 12
from bhubezi_api.config import get_settings  # noqa: E402
from bhubezi_api.db import ensure_indexes, get_db, reset_for_tests  # noqa: E402
from bhubezi_api.main import create_app  # noqa: E402
from bhubezi_api.media import FakeMediaStore, LayeredMediaStore, LegacyMongoMedia, set_media  # noqa: E402
from bhubezi_api.seed import seed_reference_data  # noqa: E402

ADMIN_PHONE = "0820000000"
PASSWORD = "sharp-sharp-123"

# A real 1x1 PNG.
PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==")
PNG_DATA_URL = "data:image/png;base64," + base64.b64encode(PNG).decode()

_phones = itertools.count(1)


def next_phone() -> str:
    return f"0711{next(_phones):06d}"


@pytest.fixture(autouse=True)
async def database():
    get_settings.cache_clear()
    security.limiter.reset()
    db = get_db()
    await reset_for_tests(db)
    await ensure_indexes(db)
    await seed_reference_data(db)
    yield db


@pytest.fixture(autouse=True)
def blob():
    """Production's layout: new media in a Blob-like store, old media read from MongoDB."""
    fake = FakeMediaStore()
    set_media(LayeredMediaStore(fake, LegacyMongoMedia()))
    yield fake
    set_media(None)


@pytest.fixture
async def client(database):
    app = create_app()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as http:
        yield http


class Person:
    def __init__(self, http: AsyncClient, data: dict, phone: str):
        self.http = http
        self.token = data["accessToken"]
        self.user = data["user"]
        self.id = data["user"]["id"]
        self.phone = phone

    @property
    def headers(self) -> dict:
        return {"Authorization": f"Bearer {self.token}"}

    async def get(self, url, **kw):
        return await self.http.get(url, headers=self.headers, **kw)

    async def post(self, url, json=None, **kw):
        return await self.http.post(url, json=json, headers=self.headers, **kw)

    async def put(self, url, json=None, **kw):
        return await self.http.put(url, json=json, headers=self.headers, **kw)


@pytest.fixture
def register(client):
    async def make(role: str = "passenger", name: str | None = None, phone: str | None = None, **extra) -> Person:
        phone = phone or next_phone()
        body = {"name": name or f"Test {role}", "phone": phone, "password": PASSWORD, "role": role, **extra}
        if role == "driver":
            body.setdefault("vehicleBrand", "Toyota Quantum")
            body.setdefault("vehicleColor", "White")
        res = await client.post("/api/auth/register", json=body)
        assert res.status_code == 201, res.text
        return Person(client, res.json(), phone)

    return make


@pytest.fixture
async def admin(register):
    return await register("marshal", name="Admin Marshal", phone=ADMIN_PHONE)


@pytest.fixture
def verified_driver(register, admin, database):
    """A driver whose photo was approved by the admin."""

    async def make(name: str = "Verified Driver") -> Person:
        driver = await register("driver", name=name)
        assert (await driver.put("/api/auth/profile-image", {"image": PNG_DATA_URL})).status_code == 200
        res = await admin.post(f"/api/verification/drivers/{driver.id}/review", {"decision": "approve"})
        assert res.status_code == 200, res.text
        return driver

    return make
