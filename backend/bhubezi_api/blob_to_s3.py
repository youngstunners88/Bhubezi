"""Copy photos and voice notes from Vercel Blob to the S3 bucket, for the move off Vercel.

    python -m bhubezi_api.blob_to_s3           # dry run: count what would be copied
    python -m bhubezi_api.blob_to_s3 --copy    # copy, verify and record each item

Run it on the new server, against the new server's own copy of the database, with
`BLOB_READ_WRITE_TOKEN` and the `S3_*` variables set. Never point it at the database that
Vercel still uses: it marks each item as living in S3, and Vercel would stop finding it.

Every copy is read back and compared (sha256) before it is recorded. Vercel Blob is only
read, so nothing is lost if it stops half-way: run it again and it carries on.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys

from .db import get_db
from .media import BlobMediaStore, MediaUnavailable, S3MediaStore, blob_pathname, s3_from_env
from .media_migration import sha256

# Items with bytes in Blob. (A failed legacy migration leaves records with no pathname.)
PENDING = {"store": {"$ne": "s3"}, "pathname": {"$exists": True}}


async def copy_all(db, blob: BlobMediaStore, s3: S3MediaStore, *, dry_run: bool = True) -> dict[str, int]:
    counts = {"pending": await db.media.count_documents(PENDING), "copied": 0, "failed": 0}
    if dry_run:
        return counts
    for meta in await db.media.find(PENDING).to_list(None):
        key = meta["_id"]
        try:
            item = await blob.get(key)
            if item is None:
                raise MediaUnavailable("not found in Blob")
            await s3.write_bytes(key, item.data, item.content_type)
            back = await s3.read_bytes(key)
            if back is None or sha256(back) != sha256(item.data):
                raise MediaUnavailable("the copy did not verify")
        except MediaUnavailable as exc:
            counts["failed"] += 1
            print(f"FAILED {key.split(':')[0]}: {exc}", file=sys.stderr)
            continue
        await db.media.update_one({"_id": key}, {"$set": {"store": "s3", "pathname": blob_pathname(key), "access": "private"}})
        counts["copied"] += 1
    return counts


async def _main(copy: bool) -> int:
    token = os.environ.get("BLOB_READ_WRITE_TOKEN", "").strip()
    s3 = s3_from_env()
    if not token or s3 is None:
        print("Set BLOB_READ_WRITE_TOKEN and the S3_* variables first.", file=sys.stderr)
        return 2
    blob = BlobMediaStore(token, access=os.environ.get("BLOB_ACCESS", "private").strip() or "private")
    counts = await copy_all(get_db(), blob, s3, dry_run=not copy)
    print(("copy: " if copy else "dry run: ") + ", ".join(f"{name} {n}" for name, n in counts.items()))
    return 1 if counts["failed"] else 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Copy media from Vercel Blob to S3.")
    parser.add_argument("--copy", action="store_true", help="copy (the default only counts)")
    sys.exit(asyncio.run(_main(parser.parse_args().copy)))
