from __future__ import annotations

import asyncio

from conftest import PASSWORD, PNG, PNG_DATA_URL, next_phone

from bhubezi_api.security import create_access_token, decode_access_token
from bhubezi_api.util import utcnow


async def test_register_returns_token_and_private_profile(client):
    res = await client.post(
        "/api/auth/register",
        json={"name": "  Thabo   M  ", "phone": "+27 71 234 5678", "password": PASSWORD},
    )
    assert res.status_code == 201
    body = res.json()
    assert body["tokenType"] == "bearer"
    user = body["user"]
    assert user["name"] == "Thabo M"  # whitespace collapsed
    assert user["phone"] == "+27712345678"  # stored as E.164
    assert user["role"] == "passenger" and user["verified"] is True
    assert "passwordHash" not in user and "password_hash" not in user


async def test_register_rejects_duplicate_phone_in_any_format(client, register):
    await register(phone="0712345678")
    res = await client.post("/api/auth/register", json={"name": "Again", "phone": "+27 71 234 5678", "password": PASSWORD})
    assert res.status_code == 400


async def test_register_validates_input(client):
    bad = [
        {"name": "A", "phone": "0712345678", "password": PASSWORD},  # name too short
        {"name": "Sipho", "phone": "12345", "password": PASSWORD},  # phone
        {"name": "Sipho", "phone": "0712345678", "password": "short"},  # password
        {"name": "Sipho", "phone": "0712345678", "password": PASSWORD, "role": "admin"},  # no self-made admins
        {"name": "Sipho", "phone": "0712345678", "password": "é" * 40},  # > 72 bytes for bcrypt
    ]
    for body in bad:
        res = await client.post("/api/auth/register", json=body)
        assert res.status_code == 422, (body, res.text)


async def test_driver_needs_vehicle(client):
    res = await client.post("/api/auth/register", json={"name": "Driver", "phone": next_phone(), "password": PASSWORD, "role": "driver"})
    assert res.status_code == 422


async def test_new_driver_and_marshal_are_not_trusted(register):
    driver = await register("driver")
    marshal = await register("marshal")
    assert driver.user["verified"] is False and driver.user["verificationStatus"] == "not_submitted"
    assert marshal.user["verified"] is False and marshal.user["isLegitimate"] is False


async def test_login_success_and_uniform_failure(client, register):
    person = await register(phone="0723334444")
    ok = await client.post("/api/auth/login", json={"phone": "072 333 4444", "password": PASSWORD})
    assert ok.status_code == 200 and ok.json()["user"]["id"] == person.id

    wrong = await client.post("/api/auth/login", json={"phone": "0723334444", "password": "nope-nope"})
    unknown = await client.post("/api/auth/login", json={"phone": "0799999999", "password": "nope-nope"})
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()  # does not reveal whether the number is registered


async def test_login_locks_a_number_after_five_failures(client, register):
    await register(phone="0731112222")
    for _ in range(5):
        assert (await client.post("/api/auth/login", json={"phone": "0731112222", "password": "wrong-pass"})).status_code == 401
    locked = await client.post("/api/auth/login", json={"phone": "0731112222", "password": PASSWORD})
    assert locked.status_code == 429 and "Retry-After" in locked.headers


async def test_me_requires_a_valid_token(client, register):
    person = await register()
    assert (await client.get("/api/auth/me")).status_code == 401
    assert (await client.get("/api/auth/me", headers={"Authorization": "Bearer garbage"})).status_code == 401
    me = await person.get("/api/auth/me")
    assert me.status_code == 200 and me.json()["id"] == person.id


async def test_forged_and_expired_tokens_are_rejected(client, register):
    import jwt

    person = await register()
    forged = jwt.encode({"sub": person.id, "iat": utcnow(), "exp": utcnow(), "pwd": 0, "typ": "access"}, "wrong-key" * 5, "HS256")
    assert (await client.get("/api/auth/me", headers={"Authorization": f"Bearer {forged}"})).status_code == 401
    none_alg = jwt.encode({"sub": person.id, "typ": "access"}, None, algorithm="none")
    assert (await client.get("/api/auth/me", headers={"Authorization": f"Bearer {none_alg}"})).status_code == 401


async def test_token_round_trip():
    token = create_access_token("abc12345", utcnow())
    assert decode_access_token(token)["sub"] == "abc12345"


async def test_password_change_signs_out_old_sessions(client, register):
    person = await register()
    bad = await person.put("/api/auth/password", {"currentPassword": "not-it-at-all", "newPassword": "brand-new-pass"})
    assert bad.status_code == 403

    await asyncio.sleep(1.1)  # token timestamps have one-second resolution
    ok = await person.put("/api/auth/password", {"currentPassword": PASSWORD, "newPassword": "brand-new-pass"})
    assert ok.status_code == 200
    assert (await person.get("/api/auth/me")).status_code == 401  # old token is dead

    login = await client.post("/api/auth/login", json={"phone": person.phone, "password": "brand-new-pass"})
    assert login.status_code == 200


async def test_profile_image_upload_and_serving(client, register):
    passenger = await register()
    res = await passenger.put("/api/auth/profile-image", {"image": PNG_DATA_URL})
    assert res.status_code == 200
    url = res.json()["avatarUrl"]
    assert url.startswith(f"/api/images/avatar/{passenger.id}")
    image = await client.get(url)
    assert image.status_code == 200 and image.content == PNG and image.headers["content-type"] == "image/png"


async def test_driver_photo_submits_for_verification(register):
    driver = await register("driver")
    res = await driver.put("/api/auth/profile-image", {"image": PNG_DATA_URL})
    assert res.json()["verificationStatus"] == "pending"


async def test_profile_image_rejects_lies_and_scripts(register):
    person = await register()
    for image in [
        "data:image/png;base64," + "A" * 64,  # not a PNG
        "data:image/svg+xml;base64,PHN2ZyBvbmxvYWQ9YWxlcnQoMSk+" + "A" * 16,  # SVG can carry script
        "data:text/html;base64," + "A" * 64,
        "data:image/jpeg;base64," + PNG_DATA_URL.split(",")[1],  # PNG bytes declared as JPEG
        "data:image/png;base64,@@@@" + "A" * 40,  # not base64
    ]:
        res = await person.put("/api/auth/profile-image", {"image": image})
        assert res.status_code == 422, image[:30]


async def test_missing_avatar_is_404_and_bad_ids_are_rejected(client):
    assert (await client.get("/api/images/avatar/abcdefgh1234")).status_code == 404
    assert (await client.get("/api/images/avatar/..%2F..%2Fetc")).status_code in (404, 422)


async def test_suspended_user_cannot_sign_in_or_use_token(client, register, database):
    person = await register()
    from datetime import timedelta

    await database.users.update_one(
        {"id": person.id}, {"$set": {"suspended_until": utcnow() + timedelta(days=2), "suspension_reason": "test"}}
    )
    assert (await person.get("/api/auth/me")).status_code == 403
    login = await client.post("/api/auth/login", json={"phone": person.phone, "password": PASSWORD})
    assert login.status_code == 403 and "suspended" in login.json()["detail"]


async def test_delete_account_removes_personal_data(client, register, database):
    person = await register()
    other = await register(name="Stays Here")
    assert (await person.put("/api/auth/profile-image", {"image": PNG_DATA_URL})).status_code == 200
    post = (await person.post("/api/posts", {"content": "Bree is flowing", "image": PNG_DATA_URL})).json()
    assert (await other.post(f"/api/posts/{post['id']}/like")).status_code == 200

    wrong = await client.request("DELETE", "/api/auth/me", json={"password": "not-it-at-all"}, headers=person.headers)
    assert wrong.status_code == 403
    assert (await person.get("/api/auth/me")).status_code == 200  # nothing happened

    gone = await client.request("DELETE", "/api/auth/me", json={"password": PASSWORD}, headers=person.headers)
    assert gone.status_code == 200, gone.text
    assert (await person.get("/api/auth/me")).status_code == 401
    login = await client.post("/api/auth/login", json={"phone": person.phone, "password": PASSWORD})
    assert login.status_code == 401
    assert await database.users.find_one({"id": person.id}) is None
    assert await database.posts.find_one({"author_id": person.id}) is None
    assert await database.images.count_documents({"_id": {"$in": [f"avatar:{person.id}", f"post:{post['id']}"]}}) == 0
    assert await database.users.find_one({"id": other.id}) is not None  # nobody else is touched
