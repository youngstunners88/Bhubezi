"""Referral rewards are real: +50 once per referred account that qualifies, capped per day."""

from __future__ import annotations

from conftest import PASSWORD, PNG_DATA_URL, next_phone

from bhubezi_api.referrals import DAILY_CAP

PING = {"originRankId": "bree", "destinationRankId": "bara"}


async def _points(person) -> int:
    return (await person.get("/api/auth/me")).json()["points"]


async def _referral_log(person) -> list[dict]:
    log = (await person.get("/api/auth/me")).json()["pointsLog"]
    return [entry for entry in log if entry["action"] == "Referred a new member"]


async def test_a_passenger_referral_pays_once_on_the_first_confirmed_trip(register, verified_driver):
    referrer = await register(name="Referrer")
    newcomer = await register(name="Newcomer", referredBy=referrer.id)
    driver = await verified_driver()
    assert await _referral_log(referrer) == []  # signing up alone earns nothing

    for _ in range(2):  # two trips: the reward lands only once
        ping = (await newcomer.post("/api/pings", PING)).json()
        assert (await driver.post(f"/api/pings/{ping['id']}/accept")).status_code == 200
        assert (await newcomer.post(f"/api/pings/{ping['id']}/confirm")).status_code == 200
    rewards = await _referral_log(referrer)
    assert len(rewards) == 1 and rewards[0]["points"] == 50


async def test_a_driver_referral_pays_only_when_verified(register, admin):
    referrer = await register(name="Referrer")
    driver = await register("driver", referredBy=referrer.id)
    assert (await driver.put("/api/auth/profile-image", {"image": PNG_DATA_URL})).status_code == 200
    assert await _referral_log(referrer) == []  # pending verification: nothing yet
    assert (await admin.post(f"/api/verification/drivers/{driver.id}/review", {"decision": "reject"})).status_code == 200
    assert await _referral_log(referrer) == []  # rejected: still nothing


async def test_a_verified_driver_referral_pays(register, admin):
    referrer = await register(name="Referrer")
    driver = await register("driver", referredBy=referrer.id)
    await driver.put("/api/auth/profile-image", {"image": PNG_DATA_URL})
    assert (await admin.post(f"/api/verification/drivers/{driver.id}/review", {"decision": "approve"})).status_code == 200
    assert len(await _referral_log(referrer)) == 1


async def test_a_marshal_referral_pays_when_legitimate(register, verified_driver):
    referrer = await register(name="Referrer")
    marshal = await register("marshal", referredBy=referrer.id)
    drivers = [await verified_driver(f"Driver {i}") for i in range(3)]
    for i, driver in enumerate(drivers):
        assert (await driver.post(f"/api/verification/marshals/{marshal.id}/vouch")).status_code == 200
        assert len(await _referral_log(referrer)) == (1 if i == 2 else 0)


async def test_unknown_or_malformed_referrers_are_ignored(client, register, database):
    for ref in ["no-such-user-123", "../../etc", "x" * 64]:
        res = await client.post(
            "/api/auth/register", json={"name": "Newcomer", "phone": next_phone(), "password": PASSWORD, "referredBy": ref}
        )
        assert res.status_code == 201  # a broken link never stops a sign-up
    assert await database.referrals.count_documents({}) == 0
    assert await database.users.count_documents({"referred_by": {"$nin": [None]}}) == 0
    too_long = {"name": "Newcomer", "phone": next_phone(), "password": PASSWORD, "referredBy": "x" * 65}
    assert (await client.post("/api/auth/register", json=too_long)).status_code == 422


async def test_referral_rewards_are_capped_per_day(register, verified_driver, database):
    referrer = await register(name="Busy Referrer")
    driver = await verified_driver()
    for _ in range(DAILY_CAP + 1):
        await database.rate_limits.delete_many({})  # sign-ups are limited per connection; not under test here
        newcomer = await register(referredBy=referrer.id)
        ping = (await newcomer.post("/api/pings", PING)).json()
        await driver.post(f"/api/pings/{ping['id']}/accept")
        assert (await newcomer.post(f"/api/pings/{ping['id']}/confirm")).status_code == 200
    assert len(await _referral_log(referrer)) == DAILY_CAP
    assert await database.referrals.count_documents({"status": "capped"}) == 1
