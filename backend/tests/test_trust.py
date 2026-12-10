"""Verification and the trust chain: admin -> drivers -> marshals -> drivers."""

from __future__ import annotations

from conftest import PNG_DATA_URL


async def test_only_admin_or_legit_marshal_sees_pending_drivers(register, admin):
    driver = await register("driver")
    await driver.put("/api/auth/profile-image", {"image": PNG_DATA_URL})
    passenger = await register()
    fresh_marshal = await register("marshal")

    assert (await passenger.get("/api/verification/pending-drivers")).status_code == 403
    assert (await fresh_marshal.get("/api/verification/pending-drivers")).status_code == 403
    res = await admin.get("/api/verification/pending-drivers")
    assert res.status_code == 200 and [p["id"] for p in res.json()] == [driver.id]
    assert "phone" not in res.json()[0]


async def test_review_driver_approve_reject_and_missing(register, admin):
    a = await register("driver")
    b = await register("driver")
    for d in (a, b):
        await d.put("/api/auth/profile-image", {"image": PNG_DATA_URL})

    assert (await admin.post(f"/api/verification/drivers/{a.id}/review", {"decision": "approve"})).status_code == 200
    assert (await admin.post(f"/api/verification/drivers/{b.id}/review", {"decision": "reject"})).status_code == 200
    assert (await a.get("/api/auth/me")).json()["verified"] is True
    me_b = (await b.get("/api/auth/me")).json()
    assert me_b["verified"] is False and me_b["verificationStatus"] == "rejected"

    # Already reviewed, unknown, and invalid decisions
    assert (await admin.post(f"/api/verification/drivers/{a.id}/review", {"decision": "approve"})).status_code == 404
    assert (await admin.post("/api/verification/drivers/nobody/review", {"decision": "approve"})).status_code == 404
    assert (await admin.post(f"/api/verification/drivers/{b.id}/review", {"decision": "maybe"})).status_code == 422


async def test_unverified_people_cannot_review_drivers(register):
    driver = await register("driver")
    await driver.put("/api/auth/profile-image", {"image": PNG_DATA_URL})
    marshal = await register("marshal")
    res = await marshal.post(f"/api/verification/drivers/{driver.id}/review", {"decision": "approve"})
    assert res.status_code == 403
    assert (await driver.post(f"/api/verification/drivers/{driver.id}/review", {"decision": "approve"})).status_code == 403


async def test_three_verified_drivers_make_a_marshal_legitimate(register, verified_driver):
    marshal = await register("marshal")
    drivers = [await verified_driver(f"Driver {i}") for i in range(3)]

    pending = await drivers[0].get("/api/verification/pending-marshals")
    assert pending.status_code == 200 and marshal.id in [p["id"] for p in pending.json()]

    for i, driver in enumerate(drivers):
        res = await driver.post(f"/api/verification/marshals/{marshal.id}/vouch")
        assert res.status_code == 200, res.text
        if i < 2:
            assert "more needed" in res.json()["message"]
    me = (await marshal.get("/api/auth/me")).json()
    assert me["isLegitimate"] is True and me["verified"] is True and me["vouchesReceived"] == 3

    # A legitimate marshal can now verify drivers.
    assert (await marshal.get("/api/verification/pending-drivers")).status_code == 200


async def test_vouching_rules(register, verified_driver):
    marshal = await register("marshal")
    driver = await verified_driver()
    unverified = await register("driver")
    passenger = await register()

    assert (await unverified.post(f"/api/verification/marshals/{marshal.id}/vouch")).status_code == 403
    assert (await passenger.post(f"/api/verification/marshals/{marshal.id}/vouch")).status_code == 403
    assert (await passenger.get("/api/verification/pending-marshals")).status_code == 403
    assert (await driver.post(f"/api/verification/marshals/{marshal.id}/vouch")).status_code == 200
    assert (await driver.post(f"/api/verification/marshals/{marshal.id}/vouch")).status_code == 409  # once only
    assert (await driver.post(f"/api/verification/marshals/{passenger.id}/vouch")).status_code == 404  # not a marshal
