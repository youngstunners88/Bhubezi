"""Profile photos, served as cacheable images (never inlined as base64 in JSON)."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Path
from fastapi.responses import Response

from ..db import get_db

router = APIRouter(prefix="/api/images", tags=["images"])


@router.get("/avatar/{user_id}")
async def avatar(
    user_id: str = Path(min_length=8, max_length=64, pattern=r"^[A-Za-z0-9_-]+$"),
):
    doc = await get_db().images.find_one({"_id": f"avatar:{user_id}"})
    if doc is None:
        raise HTTPException(status_code=404, detail="No profile photo")
    stamp = int(doc["updated_at"].timestamp()) if doc.get("updated_at") else 0
    return Response(
        content=bytes(doc["data"]),
        media_type=doc["content_type"],
        headers={"Cache-Control": "public, max-age=86400", "ETag": f'"a{stamp}"'},
    )
