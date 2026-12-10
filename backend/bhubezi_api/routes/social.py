"""The Tavern: posts, likes, replies and post photos."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from ..db import get_db
from ..media import get_media
from ..models import MAX_POST, MAX_REPLY, PostCreateRequest, PostOut, Reply, ReplyCreateRequest
from ..security import decode_audio, decode_image, enforce_moderation, get_current_user, limit_user
from ..serializers import award_points, post_out
from ..util import clean_text, new_id, utcnow
from .images import serve_media

router = APIRouter(prefix="/api", tags=["social"])

REPLIES_PER_POST = 50


def _post_not_found() -> HTTPException:
    return HTTPException(status_code=404, detail="That post is no longer in the Tavern")


async def _fetch_post(post_id: str, viewer_id: str) -> PostOut:
    doc = await get_db().posts.find_one({"id": post_id}, {"_id": 0})
    if doc is None:
        raise _post_not_found()
    return post_out(doc, viewer_id)


@router.post("/posts", response_model=PostOut, status_code=201)
async def create_post(payload: PostCreateRequest, request: Request, user: dict = Depends(get_current_user)):
    await limit_user(request, "post", user["id"], max_events=20, window_seconds=3600)
    content = clean_text(payload.content, field="Post", max_length=MAX_POST) if payload.content.strip() else ""
    is_wash = payload.wash_photos is not None
    if is_wash and user["role"] != "driver":
        raise HTTPException(status_code=403, detail="Only drivers can post a taxi wash")
    if not content and not payload.image and not payload.voice_note and not is_wash:
        raise HTTPException(status_code=422, detail="Write something, add a photo or record a voice note first")
    await enforce_moderation(user, content)

    # Decode everything before writing anything, so a bad file stores nothing.
    media: dict[str, tuple[str, bytes]] = {}
    if payload.image:
        media["post:{id}"] = decode_image(payload.image)
    if is_wash:
        for side in ("front", "back", "side"):
            media["post:{id}:" + side] = decode_image(getattr(payload.wash_photos, side))
    voice = decode_audio(payload.voice_note) if payload.voice_note else None

    post = {
        "id": new_id(),
        "author_id": user["id"],
        "author_name": user["name"],
        "is_anonymous": bool(payload.is_anonymous) and not is_wash,
        "content": content or ("Just washed my traansie! Clean for the passengers." if is_wash else ""),
        "kind": "taxi_wash" if is_wash else "general",
        "has_image": bool(payload.image),
        "has_voice": voice is not None,
        "likes": 0,
        "liked_by": [],
        "replies": [],
        "created_at": utcnow(),
    }
    db = get_db()
    store = get_media()
    for key, (content_type, raw) in media.items():
        await store.put(key.format(id=post["id"]), raw, content_type)
    if voice is not None:
        await store.put(f"voice:{post['id']}", voice[1], voice[0])
    await db.posts.insert_one(post)
    if is_wash:
        await award_points(user["id"], "Taxi wash", 100, cooldown_field="wash_points_at", cooldown_seconds=86400)
    else:
        await award_points(user["id"], "Posted in the Tavern", 10, cooldown_field="post_points_at", cooldown_seconds=300)
    return post_out(post, user["id"])


@router.post("/posts/{post_id}/like", response_model=PostOut)
async def toggle_like(post_id: str, request: Request, user: dict = Depends(get_current_user)):
    db = get_db()
    existing = await db.posts.find_one({"id": post_id}, {"_id": 0, "liked_by": 1})
    if existing is None:
        raise _post_not_found()

    if user["id"] in (existing.get("liked_by") or []):
        # Undo: the count and the list change together, so they can never disagree.
        await db.posts.update_one(
            {"id": post_id, "liked_by": user["id"]},
            {"$pull": {"liked_by": user["id"]}, "$inc": {"likes": -1}},
        )
    else:
        await limit_user(request, "like", user["id"], max_events=30, window_seconds=3600)
        await db.posts.update_one(
            {"id": post_id, "liked_by": {"$ne": user["id"]}},
            {"$addToSet": {"liked_by": user["id"]}, "$inc": {"likes": 1}},
        )
        # Points only for the first like of a post, so unlike/like cannot farm them.
        first = await db.posts.update_one(
            {"id": post_id, "ever_liked_by": {"$ne": user["id"]}},
            {"$addToSet": {"ever_liked_by": user["id"]}},
        )
        if first.modified_count:
            await award_points(user["id"], "Liked a post", 1)
    return await _fetch_post(post_id, user["id"])


@router.post("/posts/{post_id}/replies", response_model=PostOut, status_code=201)
async def reply_to_post(post_id: str, payload: ReplyCreateRequest, request: Request, user: dict = Depends(get_current_user)):
    await limit_user(request, "reply", user["id"], max_events=30, window_seconds=3600)
    content = clean_text(payload.content, field="Reply", max_length=MAX_REPLY)
    await enforce_moderation(user, content)

    reply = Reply(id=new_id(), author_id=user["id"], author_name=user["name"], content=content, created_at=utcnow())
    result = await get_db().posts.update_one(
        {"id": post_id},
        {"$push": {"replies": {"$each": [reply.model_dump()], "$slice": -REPLIES_PER_POST}}},
    )
    if result.matched_count == 0:
        raise _post_not_found()
    await award_points(user["id"], "Replied in the Tavern", 5, cooldown_field="reply_points_at", cooldown_seconds=60)
    return await _fetch_post(post_id, user["id"])


@router.get("/images/post/{post_id}")
async def post_image(post_id: str, side: Literal["front", "back", "side"] | None = Query(default=None)):
    key = f"post:{post_id}:{side}" if side else f"post:{post_id}"
    return await serve_media(key, "No photo")


@router.get("/media/voice/{post_id}")
async def voice_note(post_id: str):
    return await serve_media(f"voice:{post_id}", "No voice note")
