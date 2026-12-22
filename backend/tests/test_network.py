from __future__ import annotations

from bhubezi_api.reference_data import RANKS, ROUTES


async def test_health(client):
    res = await client.get("/api/health")
    assert res.status_code == 200 and res.json()["database"] == "ok"
    assert res.headers["x-content-type-options"] == "nosniff"
    assert res.headers["x-frame-options"] == "DENY"
    assert res.headers["cache-control"] == "no-store"


async def test_signed_out_snapshot_has_reference_data_only(client, register):
    await register()
    res = await client.get("/api/snapshot")
    assert res.status_code == 200
    body = res.json()
    assert len(body["ranks"]) == len(RANKS) and len(body["routes"]) == len(ROUTES)
    assert body["pings"] == body["posts"] == body["leaderboard"] == []
    assert body["me"] is None


async def test_snapshot_etag_saves_data(client):
    first = await client.get("/api/snapshot")
    again = await client.get("/api/snapshot", headers={"If-None-Match": first.headers["etag"]})
    assert again.status_code == 304 and again.content == b""
    # nginx marks the ETag weak when it compresses the reply; polls must still get a 304.
    weak = await client.get("/api/snapshot", headers={"If-None-Match": f"W/{first.headers['etag']}"})
    assert weak.status_code == 304


async def test_signed_in_snapshot_never_leaks_phones_or_hashes(register):
    a = await register(phone="0710000001")
    await register("driver", phone="0710000002")
    res = await a.get("/api/snapshot")
    body = res.text
    assert "0710000002" not in body and "+27710000002" not in body
    assert "password" not in body.lower()
    snap = res.json()
    assert snap["me"]["id"] == a.id and snap["me"]["phone"] == "+27710000001"  # own phone only
    assert any(p["authorName"] == "Bhubezi Bot" for p in snap["posts"])  # welcome post seeded


async def test_passenger_sees_only_own_pings_driver_sees_all(register, verified_driver):
    a = await register(name="Passenger A")
    b = await register(name="Passenger B")
    await a.post("/api/pings", {"originRankId": "bree", "destinationRankId": "bara", "price": 22})
    await b.post("/api/pings", {"originRankId": "noord", "destinationRankId": "bara", "price": 22})
    driver = await verified_driver()

    assert len((await a.get("/api/snapshot")).json()["pings"]) == 1
    assert len((await driver.get("/api/snapshot")).json()["pings"]) == 2


async def test_rank_status_permissions_and_points(register, verified_driver):
    marshal = await register("marshal")
    passenger = await register()
    unverified = await register("driver")
    body = {"capacity": "full-house", "loadEstimate": 80}

    assert (await passenger.put("/api/rank-status/bree", body)).status_code == 403
    assert (await unverified.put("/api/rank-status/bree", body)).status_code == 403
    assert (await marshal.put("/api/rank-status/nowhere", body)).status_code == 404
    assert (await marshal.put("/api/rank-status/bree", {"capacity": "chaos", "loadEstimate": 80})).status_code == 422
    assert (await marshal.put("/api/rank-status/bree", {"capacity": "empty", "loadEstimate": 101})).status_code == 422

    res = await marshal.put("/api/rank-status/bree", body)
    assert res.status_code == 200 and res.json()["capacity"] == "full_house"
    assert (await marshal.get("/api/auth/me")).json()["points"] == 30

    # Flipping back and forth cannot farm points (cooldown).
    await marshal.put("/api/rank-status/bree", {"capacity": "empty", "loadEstimate": 5})
    await marshal.put("/api/rank-status/bree", body)
    assert (await marshal.get("/api/auth/me")).json()["points"] == 30

    driver = await verified_driver()
    assert (await driver.put("/api/rank-status/noord", body)).status_code == 200
    statuses = (await driver.get("/api/snapshot")).json()["rankStatuses"]
    assert {s["rankId"] for s in statuses} == {"bree", "noord"}


async def test_fare_update_only_by_verifiers(register, admin):
    marshal = await register("marshal")
    route_id = ROUTES[0][0]
    assert (await marshal.put(f"/api/routes/{route_id}/fare", {"fare": 25})).status_code == 403
    assert (await admin.put("/api/routes/nope/fare", {"fare": 25})).status_code == 404
    assert (await admin.put(f"/api/routes/{route_id}/fare", {"fare": 0})).status_code == 422
    res = await admin.put(f"/api/routes/{route_id}/fare", {"fare": 25})
    assert res.status_code == 200 and res.json()["fare"] == 25


async def test_leaderboard_orders_by_points(register, admin):
    a = await register(name="Low")
    b = await register(name="High")
    await b.post("/api/suggestions", {"content": "More ranks in Tembisa please"})
    board = (await a.get("/api/snapshot")).json()["leaderboard"]
    assert board[0]["id"] == b.id and board[0]["points"] == 50
    assert board[0]["averageRating"] is None and board[0]["reviewCount"] == 0


async def test_leaderboard_shows_real_ratings(register):
    passenger = await register(name="Rider")
    marshal = await register("marshal", name="Rated Marshal")
    assert (await passenger.post("/api/reviews", {"targetId": marshal.id, "rating": 4})).status_code == 201
    board = (await passenger.get("/api/snapshot")).json()["leaderboard"]
    entry = next(row for row in board if row["id"] == marshal.id)
    assert entry["averageRating"] == 4.0 and entry["reviewCount"] == 1
    assert "phone" not in entry
