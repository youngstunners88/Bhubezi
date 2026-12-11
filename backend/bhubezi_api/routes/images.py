"""Photos and voice notes, served by stable URLs (never inlined as base64 in JSON).

The URLs stay the same whichever media store holds the bytes: the API either streams
the bytes or redirects to the store's own URL (`media.url`). Public media only here;
private media (taxi photos for verification) has its own authorised route.
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Path
from fastapi.responses import RedirectResponse, Response

from ..media import MediaUnavailable, get_media

router = APIRouter(prefix="/api/images", tags=["images"])

# Browsers keep media a day; Vercel's CDN an hour (it saves Blob reads, and erased media
# leaves the CDN within the hour).
PUBLIC_CACHE = "public, max-age=86400, s-maxage=3600"
REDIRECT_TTL_S = 3600


async def serve_media(key: str, missing: str, *, cache: str = PUBLIC_CACHE) -> Response:
    store = get_media()
    try:
        if store.public:
            url = await store.url(key, REDIRECT_TTL_S)
            if url:
                return RedirectResponse(url, status_code=302, headers={"Cache-Control": "public, max-age=300"})
        item = await store.get(key)
    except MediaUnavailable as exc:
        raise HTTPException(status_code=503, detail="Photos are unavailable right now. Try again shortly.") from exc
    if item is None:
        raise HTTPException(status_code=404, detail=missing)
    stamp = int(item.updated_at.timestamp()) if item.updated_at else 0
    return Response(content=item.data, media_type=item.content_type, headers={"Cache-Control": cache, "ETag": f'"m{stamp}"'})


@router.get("/avatar/{user_id}")
async def avatar(
    user_id: str = Path(min_length=8, max_length=64, pattern=r"^[A-Za-z0-9_-]+$"),
):
    return await serve_media(f"avatar:{user_id}", "No profile photo")
