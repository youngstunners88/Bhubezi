"""Erasure cannot drift: one function deletes a person, and nothing of them is left.

The full-journey test writes to every collection the app has, through the API, as
three people. It erases them, then scans every document of every collection for
their ids. It also fails when the app writes a collection that
`erasure.USER_REFERENCES` does not list, so a new feature cannot skip erasure.
"""

from __future__ import annotations

import base64

from bson import Binary
from conftest import PASSWORD, PNG, PNG_DATA_URL

from bhubezi_api.erasure import USER_REFERENCES, erase_user
from bhubezi_api.media import FakeMediaStore, get_media
from bhubezi_api.util import utcnow

WEBM_DATA_URL = "data:audio/webm;base64," + base64.b64encode(b"\x1aE\xdf\xa3" + b"\x00" * 64).decode()
PING = {"originRankId": "bree", "destinationRankId": "bara", "message": "At the main gate"}


async def _scan(database, ids: list[str]) -> list[str]:
    found = []
    for name in await database.list_collection_names():
        async for doc in database[name].find({}):
            text = str(doc)
            found += [f"{name}: {doc.get('_id')}" for uid in ids if uid in text]
    return found


async def test_erase_user_leaves_nothing_in_any_collection(client, register, verified_driver, admin, database, blob):
    driver = await verified_driver("Erased Driver")  # avatar, verification by the admin
    passenger = await register(name="Erased Passenger", referredBy=driver.id)  # a referral between them
    for side in ("front", "side"):
        assert (await driver.put("/api/auth/vehicle-photo", {"side": side, "image": PNG_DATA_URL})).status_code == 200
    # A photo from before the Blob switch-over, still in MongoDB until it is migrated.
    await database.images.insert_one(
        {"_id": f"avatar:{passenger.id}", "content_type": "image/png", "data": Binary(PNG), "updated_at": utcnow()}
    )
    other_passenger = await register(name="Stays Passenger")
    other_driver = await verified_driver("Stays Driver")
    marshal = await register("marshal", name="Stays Marshal")

    # Tavern: posts with a photo, a voice note and a wash; likes and replies on others' posts.
    own = (await driver.post("/api/posts", {"content": "Bree is flowing", "image": PNG_DATA_URL})).json()
    await driver.post("/api/posts", {"content": "Listen", "voiceNote": WEBM_DATA_URL})
    wash = {"front": PNG_DATA_URL, "back": PNG_DATA_URL, "side": PNG_DATA_URL}
    assert (await driver.post("/api/posts", {"content": "", "washPhotos": wash})).status_code == 201
    theirs = (await other_passenger.post("/api/posts", {"content": "Who is at Noord?"})).json()
    for person in (driver, passenger):
        assert (await person.post(f"/api/posts/{theirs['id']}/like")).status_code == 200
        assert (await person.post(f"/api/posts/{theirs['id']}/replies", {"content": "Sharp"})).status_code == 201
    await other_passenger.post(f"/api/posts/{own['id']}/like")

    # Pings: the passenger's own, and a quote the driver gave on someone else's.
    mine = (await passenger.post("/api/pings", PING)).json()
    assert (await driver.post(f"/api/pings/{mine['id']}/accept", {"price": 22})).status_code == 200
    other_ping = (await other_passenger.post("/api/pings", PING)).json()
    assert (await driver.post(f"/api/pings/{other_ping['id']}/accept", {"price": 25})).status_code == 200

    # Comms, reviews in both directions, a check-in.
    assert (await driver.post("/api/messages", {"content": "Bree loading", "channel": "drivers"})).status_code == 201
    assert (await passenger.post("/api/messages", {"content": "Is Bree busy?", "channel": "passengers"})).status_code == 201
    assert (await passenger.post("/api/reviews", {"targetId": driver.id, "rating": 4})).status_code == 201
    assert (await driver.post("/api/reviews", {"targetId": marshal.id, "rating": 5})).status_code == 201
    assert (await passenger.post("/api/auth/checkin")).status_code == 200

    # Feedback: questions (one answered, one not), an answer, a verification, a suggestion.
    asked = (await passenger.post("/api/faqs", {"question": "How much is Bree to Bara?"})).json()
    await passenger.post("/api/faqs", {"question": "Is Noord open late?"})
    assert (await driver.post(f"/api/faqs/{asked['id']}/answer", {"answer": "R22 from Bree"})).status_code == 200
    other_q = (await other_passenger.post("/api/faqs", {"question": "Bara to Noord fare?"})).json()
    assert (await other_driver.post(f"/api/faqs/{other_q['id']}/answer", {"answer": "R18"})).status_code == 200
    assert (await driver.post(f"/api/faqs/{other_q['id']}/verify")).status_code == 200
    assert (await passenger.post("/api/suggestions", {"content": "Add a night mode"})).status_code == 201

    # The network: a rank update, a fare, a vouch, a password reset attempt.
    assert (await driver.put("/api/rank-status/bree", {"capacity": "half_full", "loadEstimate": 40})).status_code == 200
    assert (await driver.put("/api/routes/noord-bara/fare", {"fare": 24})).status_code == 200
    assert (await driver.post(f"/api/verification/marshals/{marshal.id}/vouch")).status_code == 200
    reset = {"phone": passenger.phone, "secret": "0000-0000-0000", "newPassword": "brand-new-pass"}
    assert (await client.post("/api/auth/password-reset", json=reset)).status_code == 401

    collections = set(await database.list_collection_names())
    unlisted = collections - set(USER_REFERENCES)
    assert unlisted == set(), f"add these collections to erasure.USER_REFERENCES: {sorted(unlisted)}"

    # The scan must see them first, in every collection that holds people's data.
    before = {hit.split(":")[0] for hit in await _scan(database, [driver.id, passenger.id, admin.id])}
    expected = {
        "users",
        "posts",
        "pings",
        "messages",
        "reviews",
        "faqs",
        "suggestions",
        "rank_statuses",
        "routes",
        "images",
        "auth_events",
        "referrals",
    }
    assert expected <= before, expected - before

    media = get_media()
    for person in (driver, passenger, admin):
        assert await erase_user(database, media, person.id)
    assert await _scan(database, [driver.id, passenger.id, admin.id]) == []
    assert not [key for key in blob.items if any(uid in key for uid in (driver.id, passenger.id, admin.id))]

    # What stays, stays without them.
    marshal_doc = await database.users.find_one({"id": marshal.id})
    assert len(marshal_doc["vouches"]) == 1 and marshal_doc["review_count"] == 0 and marshal_doc["rating_total"] == 0
    answered = await database.faqs.find_one({"id": asked["id"]})
    assert answered["answered_by"] == "Former member" and answered["author_id"] is None
    survivor = (await other_passenger.get("/api/snapshot")).json()
    assert any(p["id"] == theirs["id"] and p["likes"] == 0 and p["replies"] == [] for p in survivor["posts"])
    assert (await other_passenger.get("/api/auth/me")).status_code == 200


async def test_erase_user_deletes_media_through_the_media_store(register, database):
    from bhubezi_api import media as media_module

    fake = FakeMediaStore()
    media_module.set_media(fake)
    try:
        person = await register()
        assert (await person.put("/api/auth/profile-image", {"image": PNG_DATA_URL})).status_code == 200
        post = (await person.post("/api/posts", {"content": "photo", "image": PNG_DATA_URL})).json()
        assert {f"avatar:{person.id}", f"post:{post['id']}"} <= set(fake.puts)
        assert await erase_user(database, fake, person.id)
        assert {f"avatar:{person.id}", f"post:{post['id']}", f"vehicle:{person.id}:front"} <= set(fake.deletes)
        assert fake.items == {}
    finally:
        media_module.set_media(None)


async def test_erasing_an_unknown_user_is_harmless(database):
    assert await erase_user(database, get_media(), "no-such-user") is False


async def test_delete_account_uses_the_erasure_path(client, register, database):
    person = await register()
    assert (await person.post("/api/messages", {"content": "Bree busy?", "channel": "passengers"})).status_code == 201
    gone = await client.request("DELETE", "/api/auth/me", json={"password": PASSWORD}, headers=person.headers)
    assert gone.status_code == 200
    assert await _scan(database, [person.id]) == []
