"""Moving legacy media out of MongoDB: a dry run by default, verified copies, a separate purge."""

from __future__ import annotations

from bson import Binary
from conftest import PNG

from bhubezi_api import media as media_module
from bhubezi_api import media_migration
from bhubezi_api.media import FakeMediaStore, LayeredMediaStore, LegacyMongoMedia, StoredMedia
from bhubezi_api.util import utcnow


async def _legacy(database, n: int, private_every: int = 0) -> list[str]:
    keys = [f"post:legacy{i:04d}" for i in range(n)]
    await database.images.insert_many(
        [
            {
                "_id": key,
                "content_type": "image/png",
                "data": Binary(PNG + bytes([i])),
                "updated_at": utcnow(),
                "private": bool(private_every and i % private_every == 0),
            }
            for i, key in enumerate(keys)
        ]
    )
    return keys


async def test_the_migration_is_a_dry_run_by_default(client, database, blob, monkeypatch):
    monkeypatch.delenv("MEDIA_MIGRATION", raising=False)
    await _legacy(database, 3)
    body = (await client.get("/api/health")).json()
    report = body["media_migration"]
    assert report["mode"] == "dry-run" and report["legacy_items"] == 3 and report["legacy_bytes"] is None or report["legacy_bytes"] > 0
    assert report["verified_copies"] == 0 and blob.items == {} and blob.puts == []
    assert await database.images.count_documents({}) == 3


async def test_copy_verifies_every_item_and_keeps_the_mongodb_copy(client, database, blob, monkeypatch):
    monkeypatch.setenv("MEDIA_MIGRATION", "copy")
    keys = await _legacy(database, 12, private_every=4)
    first = (await client.get("/api/health")).json()["media_migration"]
    assert first["copied"] == media_migration.BATCH  # a bounded batch per request
    second = (await client.get("/api/health")).json()["media_migration"]  # a full batch lets the next call go on
    assert second["copied"] == 2 and second["verified_copies"] == 12
    for i, key in enumerate(keys):
        stored, private = blob.items[key]
        assert stored.data == PNG + bytes([i]) and private == (i % 4 == 0)
        meta = await database.media.find_one({"_id": key})
        assert meta["migrated_sha256"] == media_migration.sha256(PNG + bytes([i]))
    assert await database.images.count_documents({}) == 12  # copy never deletes
    third = (await client.get("/api/health")).json()["media_migration"]
    assert "copied" not in third  # not due again for ten minutes, and nothing is left anyway


async def test_a_copy_that_does_not_verify_is_never_recorded_or_purged(database, monkeypatch):
    class Corrupting(FakeMediaStore):
        async def get(self, key):
            item = await super().get(key)
            return StoredMedia(item.content_type, item.data + b"!", item.updated_at) if item else None

    store = LayeredMediaStore(Corrupting(), LegacyMongoMedia())
    await _legacy(database, 2)
    result = await media_migration.copy_batch(database, store.primary)
    assert result == {"copied": 0, "failed": 2}
    assert await database.media.count_documents({"migrated_sha256": {"$exists": True}}) == 0
    assert await database.media.count_documents({"migration_error": "copy did not verify"}) == 2
    assert (await media_migration.purge_batch(database, store.primary))["purged"] == 0
    assert await database.images.count_documents({}) == 2


async def test_purge_is_a_separate_mode_and_deletes_only_verified_copies(client, database, blob, monkeypatch):
    keys = await _legacy(database, 3)
    monkeypatch.setenv("MEDIA_MIGRATION", "copy")
    (await client.get("/api/health")).json()
    assert await database.images.count_documents({}) == 3
    # One Blob copy changes after it was verified: its MongoDB original must stay.
    stored, private = blob.items[keys[0]]
    blob.items[keys[0]] = (StoredMedia(stored.content_type, b"changed", stored.updated_at), private)

    monkeypatch.setenv("MEDIA_MIGRATION", "purge")
    await database.housekeeping.update_one({"_id": media_migration.LOCK_ID}, {"$set": {"next_at": utcnow()}})
    report = (await client.get("/api/health")).json()["media_migration"]
    assert report["purged"] == 2 and report["kept"] == 1 and report["legacy_items"] == 1
    assert [doc["_id"] async for doc in database.images.find({})] == [keys[0]]
    # Purged media is still served, from Blob.
    assert (await client.get(f"/api/images/post/{keys[1].split(':')[1]}")).content == PNG + bytes([1])


async def test_without_a_blob_store_there_is_nothing_to_migrate(client, database, monkeypatch):
    monkeypatch.setenv("MEDIA_MIGRATION", "copy")
    media_module.set_media(LegacyMongoMedia())
    await _legacy(database, 1)
    body = (await client.get("/api/health")).json()
    assert "media_migration" not in body and await database.images.count_documents({}) == 1


def test_unknown_modes_fall_back_to_a_dry_run(monkeypatch):
    monkeypatch.setenv("MEDIA_MIGRATION", "delete-everything")
    assert media_migration.mode() == "dry-run"
