from __future__ import annotations

PING = {"originRankId": "bree", "destinationRankId": "bara", "price": 22, "message": "At the main gate"}


async def test_ping_lifecycle(register, verified_driver):
    passenger = await register()
    driver = await verified_driver()

    created = await passenger.post("/api/pings", PING)
    assert created.status_code == 201
    ping = created.json()
    assert ping["passenger"]["id"] == passenger.id and "phone" not in ping["passenger"]

    accepted = await driver.post(f"/api/pings/{ping['id']}/accept")
    assert accepted.status_code == 200 and [d["id"] for d in accepted.json()["acceptedDrivers"]] == [driver.id]
    assert (await driver.post(f"/api/pings/{ping['id']}/accept")).status_code == 409  # once

    confirmed = await passenger.post(f"/api/pings/{ping['id']}/confirm")
    assert confirmed.status_code == 200 and confirmed.json()["status"] == "completed"
    assert (await driver.post(f"/api/pings/{ping['id']}/confirm")).status_code == 409  # already closed
    assert (await passenger.post(f"/api/pings/{ping['id']}/cancel")).status_code == 409


async def test_only_passengers_ping_and_only_verified_drivers_accept(register):
    driver = await register("driver")
    marshal = await register("marshal")
    passenger = await register()
    assert (await driver.post("/api/pings", PING)).status_code == 403
    assert (await marshal.post("/api/pings", PING)).status_code == 403

    ping = (await passenger.post("/api/pings", PING)).json()
    assert (await driver.post(f"/api/pings/{ping['id']}/accept")).status_code == 403  # unverified
    assert (await passenger.post(f"/api/pings/{ping['id']}/accept")).status_code == 403
    assert (await marshal.post("/api/pings/missing/accept")).status_code == 403


async def test_ping_validation(register):
    passenger = await register()
    bad = [
        {**PING, "originRankId": "atlantis"},
        {**PING, "destinationRankId": "bree"},  # same rank
        {"destinationRankId": "bara"},  # no origin and no location
        {"originRankId": "bree"},  # no destination
        {**PING, "message": "x" * 201},
    ]
    for body in bad:
        assert (await passenger.post("/api/pings", body)).status_code == 422, body


async def test_ping_links_are_blocked_and_explicit_text_suspends(register):
    passenger = await register()
    assert (await passenger.post("/api/pings", {**PING, "message": "call me wa.me/27710000000"})).status_code == 422
    res = await passenger.post("/api/pings", {**PING, "message": "send nudes"})
    assert res.status_code == 403
    assert (await passenger.get("/api/auth/me")).status_code == 403  # now suspended


async def test_max_three_active_pings(register):
    passenger = await register()
    for _ in range(3):
        assert (await passenger.post("/api/pings", PING)).status_code == 201
    assert (await passenger.post("/api/pings", PING)).status_code == 429


async def test_strangers_cannot_confirm_or_cancel(register, verified_driver):
    owner = await register()
    stranger = await register()
    other_driver = await verified_driver("Other")
    ping = (await owner.post("/api/pings", PING)).json()
    assert (await stranger.post(f"/api/pings/{ping['id']}/confirm")).status_code == 403
    assert (await other_driver.post(f"/api/pings/{ping['id']}/confirm")).status_code == 403  # did not accept
    assert (await stranger.post(f"/api/pings/{ping['id']}/cancel")).status_code == 403
    assert (await owner.post("/api/pings/missing/cancel")).status_code == 404
    assert (await owner.post(f"/api/pings/{ping['id']}/cancel")).status_code == 200


async def test_accepting_driver_can_confirm(register, verified_driver):
    owner = await register()
    driver = await verified_driver()
    ping = (await owner.post("/api/pings", PING)).json()
    await driver.post(f"/api/pings/{ping['id']}/accept")
    assert (await driver.post(f"/api/pings/{ping['id']}/confirm")).status_code == 200


async def test_driver_status(register):
    driver = await register("driver")
    passenger = await register()
    assert (await passenger.put("/api/driver/status", {"occupancy": 3})).status_code == 403
    assert (await driver.put("/api/driver/status", {"routeId": "nope"})).status_code == 404
    assert (await driver.put("/api/driver/status", {"originRankId": "atlantis"})).status_code == 404
    assert (await driver.put("/api/driver/status", {"occupancy": 23})).status_code == 422
    start = {"onDuty": True, "originRankId": "noord", "destinationRankId": "bara", "occupancy": 9, "position": {"x": 50.04, "y": 48}}
    res = await driver.put("/api/driver/status", start)
    body = res.json()
    assert res.status_code == 200 and body["onDuty"] is True and body["currentRouteId"] == "noord-bara" and body["points"] == 20
    for _ in range(3):  # stopping and starting cannot farm points
        await driver.put("/api/driver/status", {"onDuty": False})
        await driver.put("/api/driver/status", start)
    assert (await driver.get("/api/auth/me")).json()["points"] == 20
    off = (await driver.put("/api/driver/status", {"onDuty": False})).json()
    assert off["onDuty"] is False and off["currentRouteId"] is None


async def test_custom_pickup_destination_quotes_and_arrival(register, verified_driver):
    passenger = await register()
    driver = await verified_driver()
    ping = (await passenger.post("/api/pings", {"originPoint": {"x": 40.123, "y": 60}, "customDestination": "Maponya Mall"})).json()
    assert ping["originPoint"] == {"x": 40.1, "y": 60.0} and ping["customDestination"] == "Maponya Mall" and ping["price"] is None
    quoted = (await driver.post(f"/api/pings/{ping['id']}/accept", {"price": 25})).json()
    assert quoted["quotes"][0]["price"] == 25 and quoted["quotes"][0]["driver"]["id"] == driver.id
    assert (await passenger.post(f"/api/pings/{ping['id']}/arrived")).status_code == 409  # not collected yet
    await passenger.post(f"/api/pings/{ping['id']}/confirm")
    assert (await driver.post(f"/api/pings/{ping['id']}/arrived")).status_code == 403
    arrived = await passenger.post(f"/api/pings/{ping['id']}/arrived")
    assert arrived.status_code == 200 and arrived.json()["arrived"] is True
    assert (await passenger.post(f"/api/pings/{ping['id']}/arrived")).status_code == 409


async def test_rank_trip_uses_board_fare(register):
    passenger = await register()
    ping = (await passenger.post("/api/pings", {"originRankId": "noord", "destinationRankId": "bara"})).json()
    assert ping["price"] == 22
