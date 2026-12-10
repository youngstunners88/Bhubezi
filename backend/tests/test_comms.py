"""Comms Hub channels, reviews, check-in streaks, voice notes and taxi-wash posts."""

from __future__ import annotations

import base64
from datetime import timedelta

from conftest import PNG, PNG_DATA_URL

from bhubezi_api.routes.comms import JOZI
from bhubezi_api.util import utcnow

WEBM = b"\x1aE\xdf\xa3" + b"\x00" * 60
WEBM_DATA_URL = "data:audio/webm;codecs=opus;base64," + base64.b64encode(WEBM).decode()


async def test_channels_are_segregated_by_role(register, verified_driver):
    passenger = await register()
    driver = await verified_driver()
    marshal = await register("marshal")

    assert (await passenger.post("/api/messages", {"content": "Is Bree busy?", "channel": "passengers"})).status_code == 201
    assert (await passenger.post("/api/messages", {"content": "hi drivers", "channel": "drivers"})).status_code == 403
    assert (await driver.post("/api/messages", {"content": "Drivers only chat", "channel": "drivers"})).status_code == 201
    assert (await driver.post("/api/messages", {"content": "Bree to Bara loading now", "channel": "passengers"})).status_code == 201
    alert = {"content": "Roadblock on Main Reef", "channel": "drivers", "isAlert": True, "alertType": "police", "rankTag": "Bree Street"}
    assert (await driver.post("/api/messages", alert)).status_code == 201

    seen_by_passenger = {m["content"] for m in (await passenger.get("/api/snapshot")).json()["messages"]}
    # Passengers see their own channel and alerts, never the drivers' channel.
    assert seen_by_passenger == {"Is Bree busy?", "Bree to Bara loading now", "Roadblock on Main Reef"}
    seen_by_marshal = {m["content"] for m in (await marshal.get("/api/snapshot")).json()["messages"]}
    assert seen_by_marshal == {"Is Bree busy?", "Bree to Bara loading now", "Drivers only chat", "Roadblock on Main Reef"}


async def test_passengers_cannot_send_alerts_and_messages_are_moderated(register):
    passenger = await register()
    alert = {"content": "fake alert", "channel": "passengers", "isAlert": True}
    assert (await passenger.post("/api/messages", alert)).status_code == 403
    assert (await passenger.post("/api/messages", {"content": "join t.me/scam", "channel": "passengers"})).status_code == 422
    assert (await passenger.post("/api/messages", {"content": "", "channel": "passengers"})).status_code == 422
    assert (await passenger.post("/api/messages", {"content": "hi", "channel": "everyone"})).status_code == 422
    bad_route = {"content": "hi", "channel": "passengers", "routeId": "nowhere"}
    assert (await passenger.post("/api/messages", bad_route)).status_code == 404


async def test_alert_points_have_a_cooldown(register):
    marshal = await register("marshal")
    alert = {"content": "Rank is full, use Noord", "channel": "passengers", "isAlert": True, "alertType": "alt_route"}
    for _ in range(3):
        await marshal.post("/api/messages", alert)
    assert (await marshal.get("/api/auth/me")).json()["points"] == 25


async def test_reviews_update_the_marshal_rating(register):
    marshal = await register("marshal")
    a = await register()
    b = await register()
    assert (await a.post("/api/reviews", {"targetId": marshal.id, "rating": 5, "comment": "Sharp marshal"})).status_code == 201
    assert (await b.post("/api/reviews", {"targetId": marshal.id, "rating": 3})).status_code == 201
    # A second review from the same person replaces the first and never double counts.
    assert (await a.post("/api/reviews", {"targetId": marshal.id, "rating": 4})).status_code == 201

    me = (await marshal.get("/api/auth/me")).json()
    assert me["reviewCount"] == 2 and me["averageRating"] == 3.5
    listed = next(m for m in (await a.get("/api/snapshot")).json()["marshals"] if m["id"] == marshal.id)
    assert listed["averageRating"] == 3.5 and listed["reviewCount"] == 2
    assert (await a.get("/api/auth/me")).json()["points"] == 15  # once per target


async def test_review_rules(register):
    passenger = await register()
    other = await register()
    marshal = await register("marshal")
    assert (await marshal.post("/api/reviews", {"targetId": marshal.id, "rating": 5})).status_code == 422
    assert (await passenger.post("/api/reviews", {"targetId": other.id, "rating": 5})).status_code == 404  # passengers are not reviewed
    assert (await passenger.post("/api/reviews", {"targetId": marshal.id, "rating": 6})).status_code == 422
    assert (await passenger.post("/api/reviews", {"targetId": marshal.id, "rating": 4, "comment": "www.spam.co.za"})).status_code == 422


async def test_checkin_streak(register, database):
    person = await register()
    first = await person.post("/api/auth/checkin")
    assert first.status_code == 200 and first.json()["currentStreak"] == 1
    assert (await person.post("/api/auth/checkin")).json()["currentStreak"] == 1  # same day: no change

    yesterday = (utcnow().astimezone(JOZI).date() - timedelta(days=1)).isoformat()
    await database.users.update_one({"id": person.id}, {"$set": {"last_checkin_date": yesterday, "current_streak": 2}})
    third = await person.post("/api/auth/checkin")
    assert third.json()["currentStreak"] == 3 and third.json()["points"] == 10  # (3 - 2) * 10

    old = (utcnow().astimezone(JOZI).date() - timedelta(days=5)).isoformat()
    await database.users.update_one({"id": person.id}, {"$set": {"last_checkin_date": old, "current_streak": 9}})
    assert (await person.post("/api/auth/checkin")).json()["currentStreak"] == 1  # broken streak restarts


async def test_voice_note_post(client, register):
    person = await register()
    res = await person.post("/api/posts", {"content": "Listen to this", "voiceNote": WEBM_DATA_URL})
    assert res.status_code == 201
    url = res.json()["voiceNoteUrl"]
    audio = await client.get(url)
    assert audio.status_code == 200 and audio.content == WEBM and audio.headers["content-type"] == "audio/webm"
    assert (await client.get("/api/media/voice/missing")).status_code == 404

    only_voice = await person.post("/api/posts", {"content": "", "voiceNote": WEBM_DATA_URL})
    assert only_voice.status_code == 201
    fake = "data:audio/webm;base64," + base64.b64encode(b"<html>" + b"0" * 40).decode()
    assert (await person.post("/api/posts", {"content": "x", "voiceNote": fake})).status_code == 422


async def test_taxi_wash_post(client, register, verified_driver):
    driver = await verified_driver()
    passenger = await register()
    photos = {"front": PNG_DATA_URL, "back": PNG_DATA_URL, "side": PNG_DATA_URL}

    assert (await passenger.post("/api/posts", {"washPhotos": photos})).status_code == 403
    res = await driver.post("/api/posts", {"washPhotos": photos, "isAnonymous": True})
    assert res.status_code == 201
    post = res.json()
    assert post["kind"] == "taxi_wash" and post["isAnonymous"] is False  # a wash is always credited
    for side in ("front", "back", "side"):
        image = await client.get(post["washPhotoUrls"][side])
        assert image.status_code == 200 and image.content == PNG
    assert (await driver.get("/api/auth/me")).json()["points"] == 100
    broken = {**photos, "side": "data:image/png;base64," + "A" * 40}
    assert (await driver.post("/api/posts", {"washPhotos": broken})).status_code == 422


async def test_active_drivers_and_trip_counts(register, verified_driver):
    driver = await verified_driver()
    passenger = await register()
    await driver.put("/api/driver/status", {"onDuty": True, "originRankId": "noord", "destinationRankId": "bara", "occupancy": 7})
    snap = (await passenger.get("/api/snapshot")).json()
    assert [d["id"] for d in snap["activeDrivers"]] == [driver.id]
    assert snap["activeDrivers"][0]["routeId"] == "noord-bara" and snap["activeDrivers"][0]["occupancy"] == 7

    ping = (await passenger.post("/api/pings", {"originRankId": "noord", "destinationRankId": "bara", "price": 22})).json()
    await driver.post(f"/api/pings/{ping['id']}/accept")
    await passenger.post(f"/api/pings/{ping['id']}/confirm")
    assert (await passenger.get("/api/auth/me")).json()["tripsCompleted"] == 1


async def test_age_and_gender_are_private(client, register):
    person = await register(age=31, gender="Female")
    assert person.user["age"] == 31 and person.user["gender"] == "Female"
    other = await register()
    assert "Female" not in (await other.get("/api/snapshot")).text
    young = await client.post("/api/auth/register", json={"name": "Kid", "phone": "0761234567", "password": "sharp-sharp-123", "age": 9})
    assert young.status_code == 422


async def test_verified_driver_can_update_fares(verified_driver, register):
    driver = await verified_driver()
    unverified = await register("driver")
    assert (await unverified.put("/api/routes/noord-bara/fare", {"fare": 24})).status_code == 403
    res = await driver.put("/api/routes/noord-bara/fare", {"fare": 24})
    assert res.status_code == 200 and res.json()["fare"] == 24
