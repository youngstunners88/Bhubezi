"""The media store: adapter choice, the Vercel Blob REST calls, and redirects that keep the old URLs."""

from __future__ import annotations

import io
import json

import pytest
from conftest import PNG, PNG_DATA_URL

from bhubezi_api import media as media_module
from bhubezi_api.media import BlobMediaStore, FakeMediaStore, MongoMediaStore, blob_pathname, get_media

TOKEN = "vercel_blob_rw_StoreAbc123_secretpart"


class FakeBlobHttp:
    """Records the requests BlobMediaStore makes and answers like the Blob API."""

    def __init__(self):
        self.requests = []
        self.stored: dict[str, bytes] = {}

    def __call__(self, request, timeout=None):
        headers = {k.lower(): v for k, v in request.header_items()}
        self.requests.append((request.get_method(), request.full_url, headers, request.data))
        url = request.full_url
        if request.get_method() == "PUT":
            self.stored[url.split("pathname=")[1]] = request.data
            return io.BytesIO(json.dumps({"url": "https://x"}).encode())
        if url.endswith("/delete"):
            return io.BytesIO(b"{}")
        path = url.split(".blob.vercel-storage.com/")[1]
        return io.BytesIO(self.stored.get(path.replace("/", "%2F"), b""))


@pytest.fixture
def blob():
    http = FakeBlobHttp()
    return BlobMediaStore(TOKEN, opener=http), http


def test_the_environment_chooses_the_adapter(monkeypatch):
    monkeypatch.delenv("BLOB_READ_WRITE_TOKEN", raising=False)
    assert isinstance(get_media(), MongoMediaStore)
    monkeypatch.setenv("BLOB_READ_WRITE_TOKEN", TOKEN)
    store = get_media()
    assert isinstance(store, BlobMediaStore) and store.store_id == "StoreAbc123"
    with pytest.raises(ValueError):
        BlobMediaStore("not-a-token")


def test_blob_paths_have_no_colons():
    assert blob_pathname("post:abc:front") == "media/post/abc/front"


async def test_blob_put_url_and_delete(blob, database):
    store, http = blob
    await store.put("avatar:user12345", PNG, "image/png")
    method, url, headers, body = http.requests[-1]
    assert method == "PUT" and url.startswith("https://vercel.com/api/blob/?pathname=media%2Favatar%2Fuser12345")
    assert headers["authorization"] == f"Bearer {TOKEN}" and headers["x-api-version"] == "13"
    assert headers["x-vercel-blob-access"] == "public" and headers["x-content-type"] == "image/png"
    assert headers["x-add-random-suffix"] == "0" and headers["x-allow-overwrite"] == "1" and body == PNG
    meta = await database.media.find_one({"_id": "avatar:user12345"})
    assert meta["size"] == len(PNG) and "data" not in meta  # metadata only: the bytes live in Blob

    url = await store.url("avatar:user12345")
    assert url.startswith("https://StoreAbc123.public.blob.vercel-storage.com/media/avatar/user12345?v=")

    await store.delete(["avatar:user12345", "post:missing"])
    method, url, _, body = http.requests[-1]
    assert method == "POST" and url == "https://vercel.com/api/blob/delete"
    assert json.loads(body) == {"urls": ["https://StoreAbc123.public.blob.vercel-storage.com/media/avatar/user12345"]}
    assert await database.media.count_documents({}) == 0


async def test_private_blob_media_never_gets_a_public_url(blob, database):
    store, http = blob
    await store.put("vehicle:user12345:front", PNG, "image/jpeg", private=True)
    assert http.requests[-1][2]["x-vercel-blob-access"] == "private"
    assert await store.url("vehicle:user12345:front") is None
    item = await store.get("vehicle:user12345:front")
    assert http.requests[-1][1] == "https://StoreAbc123.private.blob.vercel-storage.com/media/vehicle/user12345/front"
    assert http.requests[-1][2]["authorization"] == f"Bearer {TOKEN}"
    assert item is not None and item.content_type == "image/jpeg"


async def test_old_urls_redirect_when_the_store_is_public(client, register):
    fake = FakeMediaStore(public=True)
    media_module.set_media(fake)
    try:
        person = await register()
        assert (await person.put("/api/auth/profile-image", {"image": PNG_DATA_URL})).status_code == 200
        res = await client.get(f"/api/images/avatar/{person.id}")
        assert res.status_code == 302 and res.headers["location"] == f"https://fake-media.example/media/avatar/{person.id}"
        post = (await person.post("/api/posts", {"content": "photo", "image": PNG_DATA_URL})).json()
        assert (await client.get(f"/api/images/post/{post['id']}")).status_code == 302
    finally:
        media_module.set_media(None)


async def test_bytes_are_served_when_the_store_gives_no_url(client, register):
    fake = FakeMediaStore(public=False)
    media_module.set_media(fake)
    try:
        person = await register()
        await person.put("/api/auth/profile-image", {"image": PNG_DATA_URL})
        res = await client.get(f"/api/images/avatar/{person.id}")
        assert res.status_code == 200 and res.content == PNG
    finally:
        media_module.set_media(None)


async def test_an_unreachable_store_is_a_clean_503(client, register):
    class Broken(FakeMediaStore):
        async def get(self, key):
            raise media_module.MediaUnavailable("down")

    media_module.set_media(Broken())
    try:
        res = await client.get("/api/images/avatar/abcdefgh1234")
        assert res.status_code == 503 and "unavailable" in res.json()["detail"]
    finally:
        media_module.set_media(None)
