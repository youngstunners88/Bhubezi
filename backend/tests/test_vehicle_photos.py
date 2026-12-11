"""Taxi photos from driver onboarding are stored privately and shown only to verifiers."""

from __future__ import annotations

from conftest import PNG, PNG_DATA_URL

from bhubezi_api import media as media_module
from bhubezi_api.media import FakeMediaStore


async def test_taxi_photos_are_stored_privately_and_shown_to_verifiers(client, register, admin):
    fake = FakeMediaStore(public=True)
    media_module.set_media(fake)
    try:
        driver = await register("driver")
        for side in ("front", "side"):
            res = await driver.put("/api/auth/vehicle-photo", {"side": side, "image": PNG_DATA_URL})
            assert res.status_code == 200, res.text
            assert fake.items[f"vehicle:{driver.id}:{side}"][1] is True  # stored as private
        await driver.put("/api/auth/profile-image", {"image": PNG_DATA_URL})

        queue = (await admin.get("/api/verification/pending-drivers")).json()
        urls = next(p for p in queue if p["id"] == driver.id)["vehiclePhotoUrls"]
        assert urls["front"].startswith(f"/api/verification/drivers/{driver.id}/vehicle-photo/front")

        seen = await admin.get(f"/api/verification/drivers/{driver.id}/vehicle-photo/front")
        assert seen.status_code == 200 and seen.content == PNG  # streamed, never redirected to a public URL
        assert seen.headers["cache-control"].startswith("private")
        assert (await driver.get(f"/api/verification/drivers/{driver.id}/vehicle-photo/side")).status_code == 200
    finally:
        media_module.set_media(None)


async def test_taxi_photos_are_hidden_from_everyone_else(client, register):
    driver = await register("driver")
    await driver.put("/api/auth/vehicle-photo", {"side": "front", "image": PNG_DATA_URL})
    other_driver = await register("driver")
    marshal = await register("marshal")  # not legitimate yet
    passenger = await register()
    for person in (other_driver, marshal, passenger):
        assert (await person.get(f"/api/verification/drivers/{driver.id}/vehicle-photo/front")).status_code == 403
    assert (await client.get(f"/api/verification/drivers/{driver.id}/vehicle-photo/front")).status_code == 401


async def test_only_drivers_upload_taxi_photos_and_bad_input_is_refused(register, admin):
    passenger = await register()
    assert (await passenger.put("/api/auth/vehicle-photo", {"side": "front", "image": PNG_DATA_URL})).status_code == 403
    driver = await register("driver")
    assert (await driver.put("/api/auth/vehicle-photo", {"side": "back", "image": PNG_DATA_URL})).status_code == 422
    assert (await driver.put("/api/auth/vehicle-photo", {"side": "front", "image": "data:image/png;base64," + "A" * 64})).status_code == 422
    assert (await admin.get(f"/api/verification/drivers/{driver.id}/vehicle-photo/front")).status_code == 404
