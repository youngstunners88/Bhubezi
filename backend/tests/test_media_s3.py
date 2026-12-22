"""The S3 (Cloudflare R2) media store, and the copy from Vercel Blob that fills it."""

from __future__ import annotations

import io
import urllib.error
from datetime import UTC, datetime

import pytest
from conftest import PNG, PNG_DATA_URL

from bhubezi_api import media as media_module
from bhubezi_api.blob_to_s3 import copy_all
from bhubezi_api.media import LayeredMediaStore, LegacyMongoMedia, MediaUnavailable, S3MediaStore, StoredMedia, get_media, sign_v4
from bhubezi_api.util import utcnow

ENDPOINT = "https://account.r2.cloudflarestorage.com"


class FakeS3Http:
    def __init__(self):
        self.requests = []
        self.stored: dict[str, bytes] = {}
        self.corrupt = False

    def __call__(self, request, timeout=None):
        method, url = request.get_method(), request.full_url
        self.requests.append((method, url, {k.lower(): v for k, v in request.header_items()}))
        if method == "PUT":
            self.stored[url] = b"corrupt" if self.corrupt else request.data
        elif method == "DELETE":
            self.stored.pop(url, None)
        elif url not in self.stored:
            raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)
        return io.BytesIO(self.stored.get(url, b"") if method == "GET" else b"")


@pytest.fixture
def s3():
    http = FakeS3Http()
    return S3MediaStore(ENDPOINT, "bhubezi", "key", "secret", opener=http), http


def test_signature_matches_the_aws_example():
    """The "GET Object" example in the AWS Signature Version 4 documentation for S3."""
    headers = sign_v4(
        "GET",
        "https://examplebucket.s3.amazonaws.com/test.txt",
        {"Range": "bytes=0-9"},
        b"",
        region="us-east-1",
        key_id="AKIAIOSFODNN7EXAMPLE",
        secret="wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY",
        now=datetime(2013, 5, 24, tzinfo=UTC),
    )
    assert headers["authorization"].endswith("Signature=f0e8bdb87c964420e857bd35b5d6ed310bd44f0170aba48dd91039c6036bdb41")


async def test_put_get_and_delete(s3, database):
    store, http = s3
    await store.put("vehicle:user12345:front", PNG, "image/png", private=True)
    method, url, headers = http.requests[-1]
    assert method == "PUT" and url == f"{ENDPOINT}/bhubezi/media/vehicle/user12345/front"
    assert headers["content-type"] == "image/png" and "/auto/s3/aws4_request" in headers["authorization"]
    meta = await database.media.find_one({"_id": "vehicle:user12345:front"})
    assert meta["store"] == "s3" and meta["private"] is True and "data" not in meta
    assert (await store.get("vehicle:user12345:front")).data == PNG
    assert await store.url("vehicle:user12345:front") is None
    assert await store.get("avatar:missing") is None

    await store.delete(["vehicle:user12345:front", "post:missing"])
    assert http.stored == {} and await database.media.count_documents({}) == 0


async def test_a_missing_bucket_is_a_clean_503(register):
    def no_such_bucket(request, timeout=None):
        raise urllib.error.HTTPError(request.full_url, 404, "NoSuchBucket", {}, None)

    media_module.set_media(S3MediaStore(ENDPOINT, "typo", "key", "secret", opener=no_such_bucket))
    person = await register()
    assert (await person.put("/api/auth/profile-image", {"image": PNG_DATA_URL})).status_code == 503


async def test_a_failed_delete_keeps_the_record(database):
    def refuse(request, timeout=None):
        raise urllib.error.HTTPError(request.full_url, 500, "Error", {}, None)

    await database.media.insert_one({"_id": "avatar:user12345", "content_type": "image/png"})
    with pytest.raises(MediaUnavailable):
        await S3MediaStore(ENDPOINT, "bhubezi", "key", "secret", opener=refuse).delete(["avatar:user12345"])
    assert await database.media.count_documents({}) == 1


def test_the_environment_chooses_s3(monkeypatch):
    media_module.set_media(None)
    monkeypatch.setenv("BLOB_READ_WRITE_TOKEN", "vercel_blob_rw_StoreAbc123_secretpart")
    monkeypatch.setenv("S3_BUCKET", "bhubezi")
    with pytest.raises(ValueError):  # half-configured: say so, never fall back quietly
        get_media()
    monkeypatch.setenv("S3_ENDPOINT", ENDPOINT)
    monkeypatch.setenv("S3_ACCESS_KEY_ID", "key")
    monkeypatch.setenv("S3_SECRET_ACCESS_KEY", "secret")
    store = get_media()
    assert isinstance(store.primary, S3MediaStore) and isinstance(store.legacy, LegacyMongoMedia) and store.public is False


async def test_uploads_through_the_api_land_in_s3(s3, client, register, database):
    store, http = s3
    media_module.set_media(LayeredMediaStore(store, LegacyMongoMedia()))
    person = await register()
    assert (await person.put("/api/auth/profile-image", {"image": PNG_DATA_URL})).status_code == 200
    assert (await client.get(f"/api/images/avatar/{person.id}")).content == PNG
    assert len(http.stored) == 1 and await database.images.count_documents({}) == 0


class FakeBlob:
    async def get(self, key):
        return StoredMedia("image/png", PNG, None) if key != "post:gone" else None


async def test_copy_from_blob_verifies_and_resumes(s3, database):
    store, http = s3
    at = utcnow()
    for key in ("avatar:user12345", "post:gone"):
        await database.media.insert_one(
            {"_id": key, "pathname": "p", "access": "private", "private": False, "content_type": "image/png", "updated_at": at}
        )
    assert await copy_all(database, FakeBlob(), store) == {"pending": 2, "copied": 0, "failed": 0}
    assert http.requests == []  # a dry run by default

    http.corrupt = True
    assert await copy_all(database, FakeBlob(), store, dry_run=False) == {"pending": 2, "copied": 0, "failed": 2}
    assert await database.media.count_documents({"store": "s3"}) == 0

    http.corrupt = False
    assert await copy_all(database, FakeBlob(), store, dry_run=False) == {"pending": 2, "copied": 1, "failed": 1}
    assert (await store.get("avatar:user12345")).data == PNG
    assert (await copy_all(database, FakeBlob(), store))["pending"] == 1  # only the one Blob never had
