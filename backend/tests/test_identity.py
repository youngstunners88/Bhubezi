"""Identity channel: recovery codes, password reset and the auth_events audit log."""

from __future__ import annotations

import asyncio

from conftest import PASSWORD, next_phone

from bhubezi_api.identity import CROCKFORD, normalise_code


async def _register_with_code(client, phone: str | None = None) -> tuple[dict, str, str]:
    phone = phone or next_phone()
    res = await client.post("/api/auth/register", json={"name": "Recovering", "phone": phone, "password": PASSWORD})
    assert res.status_code == 201, res.text
    body = res.json()
    return body, body["recoveryCode"], phone


async def test_sign_up_shows_a_recovery_code_once_and_stores_only_a_hash(client, database):
    body, code, phone = await _register_with_code(client)
    assert body["user"]["hasRecoveryCode"] is True
    raw = code.replace("-", "")
    assert len(raw) == 12 and all(ch in CROCKFORD for ch in raw) and code.count("-") == 2
    stored = await database.users.find_one({"id": body["user"]["id"]})
    assert raw not in str(stored) and stored["recovery_code_hash"].startswith("$2b$")
    # Signing in again never shows it.
    login = await client.post("/api/auth/login", json={"phone": phone, "password": PASSWORD})
    assert login.json().get("recoveryCode") is None and login.json()["user"]["hasRecoveryCode"] is True


async def test_password_reset_with_the_recovery_code(client):
    body, code, phone = await _register_with_code(client)
    old_headers = {"Authorization": f"Bearer {body['accessToken']}"}
    await asyncio.sleep(1.1)  # token timestamps have one-second resolution

    res = await client.post("/api/auth/password-reset", json={"phone": phone, "secret": code.lower(), "newPassword": "brand-new-pass"})
    assert res.status_code == 200, res.text
    fresh = res.json()
    assert fresh["recoveryCode"] and fresh["recoveryCode"] != code  # a used code is replaced
    assert (await client.get("/api/auth/me", headers=old_headers)).status_code == 401  # old sessions are signed out
    assert (await client.get("/api/auth/me", headers={"Authorization": f"Bearer {fresh['accessToken']}"})).status_code == 200
    assert (await client.post("/api/auth/login", json={"phone": phone, "password": "brand-new-pass"})).status_code == 200

    again = await client.post("/api/auth/password-reset", json={"phone": phone, "secret": code, "newPassword": "other-new-pass"})
    assert again.status_code == 401  # the old code no longer works


async def test_reset_does_not_reveal_whether_a_phone_is_registered(client):
    _, _, phone = await _register_with_code(client)
    wrong = await client.post(
        "/api/auth/password-reset", json={"phone": phone, "secret": "ABCD-EFGH-JKMN", "newPassword": "brand-new-pass"}
    )
    unknown = await client.post(
        "/api/auth/password-reset", json={"phone": "0799999999", "secret": "ABCD-EFGH-JKMN", "newPassword": "brand-new-pass"}
    )
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json() == {"detail": "Invalid phone number or recovery code"}


async def test_reset_locks_a_phone_after_five_wrong_codes(client):
    _, code, phone = await _register_with_code(client)
    for _ in range(5):
        res = await client.post(
            "/api/auth/password-reset", json={"phone": phone, "secret": "0000-0000-0000", "newPassword": "brand-new-pass"}
        )
        assert res.status_code == 401
    locked = await client.post("/api/auth/password-reset", json={"phone": phone, "secret": code, "newPassword": "brand-new-pass"})
    assert locked.status_code == 429 and "Retry-After" in locked.headers


async def test_reset_is_limited_per_connection(client):
    codes = []
    for i in range(11):
        res = await client.post(
            "/api/auth/password-reset", json={"phone": f"07988800{i:02d}", "secret": "0000-0000-0000", "newPassword": "brand-new-pass"}
        )
        codes.append(res.status_code)
    assert codes[:10] == [401] * 10 and codes[10] == 429


async def test_reset_validates_input(client):
    for body in [
        {"phone": "0712345678", "secret": "ABCD-EFGH-JKMN", "newPassword": "short"},
        {"phone": "0712345678", "secret": "", "newPassword": "brand-new-pass"},
        {"phone": "0712345678", "newPassword": "brand-new-pass"},
    ]:
        assert (await client.post("/api/auth/password-reset", json=body)).status_code == 422


async def test_new_recovery_code_needs_sign_in_and_the_password(client, register):
    person = await register()
    assert (await client.post("/api/auth/recovery-code", json={"password": PASSWORD})).status_code == 401
    assert (await person.post("/api/auth/recovery-code", {"password": "not-it-at-all"})).status_code == 403
    assert (await person.post("/api/auth/recovery-code", {})).status_code == 422
    res = await person.post("/api/auth/recovery-code", {"password": PASSWORD})
    assert res.status_code == 200
    code = res.json()["recoveryCode"]
    ok = await client.post("/api/auth/password-reset", json={"phone": person.phone, "secret": code, "newPassword": "brand-new-pass"})
    assert ok.status_code == 200


async def test_auth_events_record_without_secrets(client, database):
    body, code, phone = await _register_with_code(client)
    await client.post("/api/auth/password-reset", json={"phone": phone, "secret": "0000-0000-0000", "newPassword": "brand-new-pass"})
    await client.post("/api/auth/password-reset", json={"phone": phone, "secret": code, "newPassword": "brand-new-pass"})
    events = [doc async for doc in database.auth_events.find({"user_id": body["user"]["id"]}, {"_id": 0})]
    assert [e["event"] for e in events] == ["recovery_issued", "reset_failed", "reset_succeeded", "recovery_issued"]
    text = str(events)
    assert code.replace("-", "") not in text and phone[-9:] not in text and "brand-new-pass" not in text
    assert all(len(e["ip_hash"]) == 32 and e["at"] for e in events)
    indexes = await database.auth_events.index_information()
    assert indexes["auth_events_ttl"]["expireAfterSeconds"] == 180 * 24 * 3600


def test_codes_accept_what_people_type():
    assert normalise_code("abcd-efgh-jkmn") == "ABCDEFGHJKMN"
    assert normalise_code("O1IL 2345 6789") == "011123456789"
