"""The test-account lifecycle: marked by a secret header, erased after expiry, reported by health."""

from __future__ import annotations

from datetime import timedelta

import pytest
from conftest import PASSWORD, next_phone

from bhubezi_api.testaccounts import LEGACY_CUTOFF, count_stale, erase_stale, sweep_if_due
from bhubezi_api.util import utcnow

SECRET = "e2e-secret-" + "s" * 40


@pytest.fixture
def e2e_secret(monkeypatch):
    monkeypatch.setenv("E2E_SECRET", SECRET)
    return SECRET


async def _register(client, name: str = "E2E PASSENGER", header: str | None = None) -> dict:
    headers = {"X-Bhubezi-E2E": header} if header is not None else {}
    res = await client.post("/api/auth/register", json={"name": name, "phone": next_phone(), "password": PASSWORD}, headers=headers)
    assert res.status_code == 201, res.text
    return res.json()["user"]


async def test_only_the_right_secret_marks_a_test_account(client, database, e2e_secret):
    marked = await _register(client, header=e2e_secret)
    wrong = await _register(client, header="e2e-secret-" + "x" * 40)
    none = await _register(client)
    docs = {d["id"]: d async for d in database.users.find({}, {"_id": 0, "id": 1, "is_test": 1, "test_expires_at": 1})}
    assert docs[marked["id"]]["is_test"] is True
    assert timedelta(hours=1, minutes=59) < docs[marked["id"]]["test_expires_at"] - utcnow() <= timedelta(hours=2)
    assert "is_test" not in docs[wrong["id"]] and "is_test" not in docs[none["id"]]


async def test_no_account_is_marked_without_a_configured_secret(client, database, monkeypatch):
    monkeypatch.delenv("E2E_SECRET", raising=False)
    user = await _register(client, header="")
    monkeypatch.setenv("E2E_SECRET", "short")  # a weak secret is ignored too
    weak = await _register(client, header="short")
    assert await database.users.count_documents({"id": {"$in": [user["id"], weak["id"]]}, "is_test": True}) == 0


async def test_sweeper_erases_expired_test_accounts_but_never_unmarked_ones(client, database, e2e_secret):
    expired = await _register(client, header=e2e_secret)
    fresh = await _register(client, header=e2e_secret)
    real = await _register(client, name="E2E PASSENGER")  # same name, no header, created now
    await database.users.update_one({"id": expired["id"]}, {"$set": {"test_expires_at": utcnow() - timedelta(minutes=1)}})
    await database.users.update_one({"id": real["id"]}, {"$set": {"test_expires_at": utcnow() - timedelta(days=1)}})

    assert await count_stale(database) == 1
    assert await erase_stale(database) == 1
    remaining = {d["id"] async for d in database.users.find({}, {"id": 1})}
    assert expired["id"] not in remaining and {fresh["id"], real["id"]} <= remaining
    assert await count_stale(database) == 0


async def test_legacy_journey_leftovers_are_erased_only_before_the_cutoff(client, database):
    old = await _register(client, name="E2E DRIVER")
    lookalike = await _register(client, name="E2E DRIVER Mokoena")  # not an exact journey name
    new = await _register(client, name="E2E MARSHAL")
    before = LEGACY_CUTOFF - timedelta(days=30)
    await database.users.update_many({"id": {"$in": [old["id"], lookalike["id"]]}}, {"$set": {"created_at": before}})
    await database.users.update_one({"id": new["id"]}, {"$set": {"created_at": LEGACY_CUTOFF + timedelta(minutes=1)}})

    assert await count_stale(database) == 1
    await erase_stale(database)
    remaining = {d["id"] async for d in database.users.find({}, {"id": 1})}
    assert old["id"] not in remaining and {lookalike["id"], new["id"]} <= remaining


async def test_sweep_runs_at_most_once_every_ten_minutes(client, database, e2e_secret):
    first = await _register(client, header=e2e_secret)
    await database.users.update_one({"id": first["id"]}, {"$set": {"test_expires_at": utcnow() - timedelta(minutes=1)}})
    await database.housekeeping.delete_many({})
    assert await sweep_if_due(database) == 1

    second = await _register(client, header=e2e_secret)  # register also tries a sweep; it is not due
    await database.users.update_one({"id": second["id"]}, {"$set": {"test_expires_at": utcnow() - timedelta(minutes=1)}})
    assert await sweep_if_due(database) == 0
    assert await count_stale(database) == 1

    await database.housekeeping.update_one({"_id": "test-account-sweep"}, {"$set": {"next_at": utcnow() - timedelta(seconds=1)}})
    assert await sweep_if_due(database) == 1


async def test_health_reports_stale_test_accounts(client, database, e2e_secret):
    body = (await client.get("/api/health")).json()
    assert body["database"] == "ok" and body["stale_test_accounts"] == 0

    user = await _register(client, header=e2e_secret)
    await database.users.update_one({"id": user["id"]}, {"$set": {"test_expires_at": utcnow() - timedelta(minutes=1)}})
    await database.housekeeping.update_one(
        {"_id": "test-account-sweep"}, {"$set": {"next_at": utcnow() + timedelta(minutes=5)}}, upsert=True
    )
    assert (await client.get("/api/health")).json()["stale_test_accounts"] == 1  # sweep not due: reported

    await database.housekeeping.delete_many({})
    assert (await client.get("/api/health")).json()["stale_test_accounts"] == 0  # health swept it
    assert await database.users.find_one({"id": user["id"]}) is None


def test_legacy_cutoff_is_in_the_past():
    """A cutoff in the future would erase live journey accounts in the middle of a run."""
    assert utcnow() > LEGACY_CUTOFF
