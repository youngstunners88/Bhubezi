"""One media store for every photo and voice note.

Every upload goes through `get_media().put(...)`, every view through the existing GET
routes (which serve bytes or redirect to `url(...)`), and every erasure through
`delete(...)`. The adapter is chosen from the environment:

- `BLOB_READ_WRITE_TOKEN` set: `LayeredMediaStore`: new media goes to `BlobMediaStore`
  (Vercel Blob, through its REST API); media from before the switch-over is still read
  from the legacy `images` collection until `media_migration` has copied it.
- `BHUBEZI_MEDIA=memory`: an in-process store, for local development only.
- otherwise: `LegacyMongoMedia`, read-only. Uploads answer 503: MongoDB never receives
  media bytes again (residual R3).

The Blob store is private (decision `media-storage`): `BLOB_ACCESS` says how the store
was created and defaults to `private`. A private store's media is streamed by the API
after its own checks, so browsers never talk to Blob directly.

Tests swap in `FakeMediaStore` with `set_media(...)`.

Keys look like `avatar:<uid>`, `post:<pid>`, `post:<pid>:front`, `voice:<pid>` and
`vehicle:<uid>:front`. Sensitive media (taxi photos for verification) is stored with
`private=True`: it is never given a public URL and is only streamed through an
authorised API route.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol

from .db import get_db
from .util import utcnow

logger = logging.getLogger("bhubezi.media")

BLOB_API = "https://vercel.com/api/blob"
BLOB_API_VERSION = "13"  # the version @vercel/blob 2.9 sends (checked 10 Dec 2026)
BLOB_TIMEOUT_S = 8  # Vercel functions have 15 s in all


class MediaUnavailable(RuntimeError):
    """The media store could not be reached. Routes turn this into a 503."""


@dataclass(frozen=True)
class StoredMedia:
    content_type: str
    data: bytes
    updated_at: datetime | None = None


class MediaStore(Protocol):
    #: True when `url()` can hand the browser a direct link (so the API only redirects).
    public: bool

    async def put(self, key: str, data: bytes, content_type: str, *, private: bool = False) -> None: ...

    async def get(self, key: str) -> StoredMedia | None: ...

    async def url(self, key: str, ttl_s: int = 3600) -> str | None: ...

    async def delete(self, keys: list[str]) -> None: ...


def blob_pathname(key: str) -> str:
    """`post:abc:front` becomes `media/post/abc/front` (no colons in blob paths)."""
    return "media/" + "/".join(urllib.parse.quote(part, safe="-_") for part in key.split(":"))


# ---------------------------------------------------------------------------- Mongo


class LegacyMongoMedia:
    """Media from before the Blob switch-over, in MongoDB's `images` collection. Read and
    delete only: nothing writes media bytes to MongoDB any more."""

    public = False

    async def put(self, key: str, data: bytes, content_type: str, *, private: bool = False) -> None:
        raise MediaUnavailable("No media store is configured (BLOB_READ_WRITE_TOKEN is missing)")

    async def get(self, key: str) -> StoredMedia | None:
        doc = await get_db().images.find_one({"_id": key})
        if doc is None:
            return None
        return StoredMedia(doc["content_type"], bytes(doc["data"]), doc.get("updated_at"))

    async def url(self, key: str, ttl_s: int = 3600) -> str | None:
        return None  # always served as bytes by the API

    async def delete(self, keys: list[str]) -> None:
        if keys:
            await get_db().images.delete_many({"_id": {"$in": list(keys)}})
            # Migration records (`media_migration`) for these keys mean nothing once erased.
            await get_db().media.delete_many({"_id": {"$in": list(keys)}})


# ---------------------------------------------------------------------------- Fake


@dataclass
class FakeMediaStore:
    """For tests: keeps media in memory and records every put and delete."""

    public: bool = False
    items: dict[str, tuple[StoredMedia, bool]] = field(default_factory=dict)
    puts: list[str] = field(default_factory=list)
    deletes: list[str] = field(default_factory=list)

    async def put(self, key: str, data: bytes, content_type: str, *, private: bool = False) -> None:
        self.items[key] = (StoredMedia(content_type, data, utcnow()), private)
        self.puts.append(key)

    async def get(self, key: str) -> StoredMedia | None:
        item = self.items.get(key)
        return item[0] if item else None

    async def url(self, key: str, ttl_s: int = 3600) -> str | None:
        item = self.items.get(key)
        if not self.public or item is None or item[1]:
            return None
        return f"https://fake-media.example/{blob_pathname(key)}"

    async def delete(self, keys: list[str]) -> None:
        for key in keys:
            self.deletes.append(key)
            self.items.pop(key, None)


# ---------------------------------------------------------------------------- Vercel Blob


class BlobMediaStore:
    """Vercel Blob through its REST API (the same calls @vercel/blob makes).

    Metadata (content type, size, privacy, time) lives in the `media` collection; the
    bytes live only in Blob. Public media redirects to the store's public URL; private
    media is read with the token and streamed by the API after its own auth check.
    The token is never logged.
    """

    def __init__(self, token: str, *, access: str = "private", opener=None) -> None:
        parts = token.split("_")
        if len(parts) < 4 or not parts[3]:
            raise ValueError("BLOB_READ_WRITE_TOKEN is not in the expected form")
        if access not in ("private", "public"):
            raise ValueError("BLOB_ACCESS must be private or public")
        self._token = token
        self.store_id = parts[3]
        #: A Blob store is private or public as a whole, fixed when it is created.
        self.access = access
        self.public = access == "public"
        self._open = opener or urllib.request.urlopen

    def _host(self, access: str) -> str:
        return f"https://{self.store_id}.{access}.blob.vercel-storage.com"

    def _request(self, url: str, method: str, body: bytes | None = None, headers: dict | None = None) -> bytes:
        request = urllib.request.Request(url, data=body, method=method)
        request.add_header("authorization", f"Bearer {self._token}")
        request.add_header("x-api-version", BLOB_API_VERSION)
        request.add_header("x-vercel-blob-store-id", self.store_id)
        for name, value in (headers or {}).items():
            request.add_header(name, value)
        try:
            with self._open(request, timeout=BLOB_TIMEOUT_S) as response:
                return response.read()
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                raise FileNotFoundError(url.split("?")[0].rsplit("/", 1)[-1]) from None
            raise MediaUnavailable(f"Blob answered {exc.code}") from None
        except (urllib.error.URLError, TimeoutError) as exc:
            raise MediaUnavailable("Blob is unreachable") from exc

    async def put(self, key: str, data: bytes, content_type: str, *, private: bool = False) -> None:
        # A private store takes only private blobs; a public one keeps private media private
        # by never handing out its URL (see `url`).
        access = self.access
        pathname = blob_pathname(key)
        url = f"{BLOB_API}/?{urllib.parse.urlencode({'pathname': pathname})}"
        headers = {
            "x-vercel-blob-access": access,
            "x-content-type": content_type,
            "x-add-random-suffix": "0",
            "x-allow-overwrite": "1",
            "x-cache-control-max-age": "60",
        }
        await asyncio.to_thread(self._request, url, "PUT", data, headers)
        await get_db().media.update_one(
            {"_id": key},
            {
                "$set": {
                    "pathname": pathname,
                    "access": access,
                    "private": private,
                    "content_type": content_type,
                    "size": len(data),
                    "updated_at": utcnow(),
                }
            },
            upsert=True,
        )

    async def get(self, key: str) -> StoredMedia | None:
        meta = await get_db().media.find_one({"_id": key})
        if meta is None:
            return None
        url = f"{self._host(meta.get('access', 'public'))}/{meta['pathname']}"
        try:
            data = await asyncio.to_thread(self._request, url, "GET")
        except FileNotFoundError:
            return None
        return StoredMedia(meta["content_type"], data, meta.get("updated_at"))

    async def url(self, key: str, ttl_s: int = 3600) -> str | None:
        meta = await get_db().media.find_one({"_id": key})
        if meta is None or meta.get("access") != "public" or meta.get("private"):
            return None
        stamp = int(meta["updated_at"].timestamp()) if meta.get("updated_at") else 0
        return f"{self._host('public')}/{meta['pathname']}?v={stamp}"

    async def delete(self, keys: list[str]) -> None:
        if not keys:
            return
        metas = await get_db().media.find({"_id": {"$in": list(keys)}}).to_list(len(keys))
        urls = [f"{self._host(m.get('access', 'public'))}/{m['pathname']}" for m in metas]
        if urls:
            body = json.dumps({"urls": urls}).encode()
            await asyncio.to_thread(self._request, f"{BLOB_API}/delete", "POST", body, {"content-type": "application/json"})
        await get_db().media.delete_many({"_id": {"$in": list(keys)}})


# ---------------------------------------------------------------------------- layered


class LayeredMediaStore:
    """New media in `primary`; reads fall back to `legacy` until the migration copies it."""

    def __init__(self, primary: MediaStore, legacy: MediaStore) -> None:
        self.primary = primary
        self.legacy = legacy
        self.public = primary.public

    async def put(self, key: str, data: bytes, content_type: str, *, private: bool = False) -> None:
        await self.primary.put(key, data, content_type, private=private)

    async def get(self, key: str) -> StoredMedia | None:
        item = await self.primary.get(key)
        return item if item is not None else await self.legacy.get(key)

    async def url(self, key: str, ttl_s: int = 3600) -> str | None:
        return await self.primary.url(key, ttl_s)

    async def delete(self, keys: list[str]) -> None:
        await self.primary.delete(keys)
        await self.legacy.delete(keys)


# ---------------------------------------------------------------------------- choice

_dev_memory: FakeMediaStore | None = None

_override: MediaStore | None = None


def set_media(store: MediaStore | None) -> None:
    """Tests only: force an adapter (None goes back to the environment's choice)."""
    global _override
    _override = store


def get_media() -> MediaStore:
    if _override is not None:
        return _override
    global _dev_memory
    token = os.environ.get("BLOB_READ_WRITE_TOKEN", "").strip()
    if token:
        access = os.environ.get("BLOB_ACCESS", "private").strip() or "private"
        return LayeredMediaStore(BlobMediaStore(token, access=access), LegacyMongoMedia())
    if os.environ.get("BHUBEZI_MEDIA") == "memory":
        if _dev_memory is None:
            _dev_memory = FakeMediaStore()
        return LayeredMediaStore(_dev_memory, LegacyMongoMedia())
    return LegacyMongoMedia()
