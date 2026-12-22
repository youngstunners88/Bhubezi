"""The network: ranks, routes, rank conditions, fares and the app snapshot."""

from __future__ import annotations

import hashlib
import json
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import Response
from pymongo import ReturnDocument

from ..db import get_db
from ..models import (
    ActiveDriver,
    FareUpdateRequest,
    LeaderboardEntry,
    MarshalOut,
    Rank,
    RankStatus,
    RankStatusUpdateRequest,
    Route,
    Snapshot,
    Suggestion,
)
from ..security import get_current_user, get_optional_user, is_admin, is_trusted_driver, limit_user, may_verify_drivers
from ..serializers import (
    PEOPLE_PROJECTION,
    award_points,
    faq_out,
    load_people,
    own_profile,
    pending_user_out,
    ping_out,
    post_out,
    public_user,
)
from ..util import parse_capacity, utcnow
from .comms import is_recent, message_out, message_query

ONLINE_WINDOW_SECONDS = 900

router = APIRouter(prefix="/api", tags=["network"])


async def build_snapshot(user: dict | None) -> Snapshot:
    """Everything the app needs in one request.

    Signed-out visitors get reference data only. Personal content (pings, posts,
    questions, the leaderboard, profiles) is returned to signed-in users only.
    """
    db = get_db()
    rank_docs = await db.ranks.find({}, {"_id": 0}).sort("name", 1).to_list(500)
    route_docs = await db.routes.find({}, {"_id": 0}).sort("label", 1).to_list(200)
    status_docs = await db.rank_statuses.find({}, {"_id": 0}).sort("last_updated", -1).to_list(200)
    snapshot = Snapshot(
        ranks=[Rank.model_validate(doc) for doc in rank_docs],
        routes=[Route.model_validate(doc) for doc in route_docs],
        rank_statuses=[RankStatus.model_validate(doc) for doc in status_docs],
    )
    if user is None:
        return snapshot

    viewer_id = user["id"]
    # Passengers only see their own requests; drivers and marshals see what is waiting on the network.
    ping_query = {"status": "active", "passenger_id": viewer_id} if user["role"] == "passenger" else {"status": "active"}
    ping_docs = await db.pings.find(ping_query, {"_id": 0}).sort("created_at", -1).to_list(50)
    people_ids: list[str] = []
    for ping in ping_docs:
        people_ids.append(ping.get("passenger_id"))
        people_ids.extend(ping.get("accepted_driver_ids") or [])
    people = await load_people(people_ids)

    post_docs = await db.posts.find({}, {"_id": 0}).sort("created_at", -1).to_list(30)
    faq_docs = await db.faqs.find({}, {"_id": 0}).sort("created_at", -1).to_list(50)
    suggestion_docs = await db.suggestions.find({}, {"_id": 0}).sort("created_at", -1).to_list(50)
    board_docs = (
        await db.users.find({"role": {"$in": ["passenger", "driver", "marshal"]}}, PEOPLE_PROJECTION).sort("points", -1).to_list(50)
    )

    snapshot.pings = [ping_out(ping, people) for ping in ping_docs]
    snapshot.posts = [post_out(post, viewer_id) for post in post_docs]
    snapshot.faqs = [faq_out(faq, viewer_id) for faq in faq_docs]
    snapshot.suggestions = [Suggestion.model_validate(doc) for doc in suggestion_docs]
    snapshot.leaderboard = [
        LeaderboardEntry(
            id=person.id,
            name=person.name,
            role=person.role,
            points=person.points,
            verified=person.verified,
            avatar_url=person.avatar_url,
            average_rating=person.average_rating,
            review_count=person.review_count,
        )
        for person in (public_user(doc) for doc in board_docs)
    ]
    snapshot.me = own_profile(user)

    message_docs = await db.messages.find(message_query(user), {"_id": 0}).sort("created_at", -1).to_list(60)
    snapshot.messages = [message_out(doc) for doc in message_docs]

    marshal_docs = await db.users.find({"role": "marshal"}, PEOPLE_PROJECTION).sort("points", -1).to_list(100)
    snapshot.marshals = [
        MarshalOut(
            id=doc["id"],
            name=doc.get("name", ""),
            rank_id=doc.get("home_rank_id"),
            average_rating=public_user(doc).average_rating,
            review_count=int(doc.get("review_count") or 0),
            is_online=is_recent(doc.get("last_active"), ONLINE_WINDOW_SECONDS),
            verified=bool(doc.get("verified")),
        )
        for doc in marshal_docs
    ]

    since = utcnow() - timedelta(seconds=ONLINE_WINDOW_SECONDS)
    driver_docs = (
        await db.users.find(
            {"role": "driver", "on_duty": True, "last_active": {"$gte": since}},
            PEOPLE_PROJECTION,
        )
        .sort("last_active", -1)
        .to_list(50)
    )
    snapshot.active_drivers = [
        ActiveDriver(
            id=doc["id"],
            name=doc.get("name", ""),
            route_id=doc.get("current_route_id"),
            origin_rank_id=(doc.get("trip") or {}).get("origin_rank_id"),
            destination_rank_id=(doc.get("trip") or {}).get("destination_rank_id"),
            destination_name=(doc.get("trip") or {}).get("destination_name"),
            occupancy=doc.get("occupancy"),
            position=doc.get("position"),
            verified=bool(doc.get("verified")),
        )
        for doc in driver_docs
    ]

    if may_verify_drivers(user):
        drivers = (
            await db.users.find({"role": "driver", "verification_status": "pending"}, PEOPLE_PROJECTION).sort("created_at", 1).to_list(50)
        )
        snapshot.pending_drivers = [pending_user_out(doc, viewer_id) for doc in drivers]
    if is_trusted_driver(user) or is_admin(user):
        marshals = await db.users.find({"role": "marshal", "verified": {"$ne": True}}, PEOPLE_PROJECTION).sort("created_at", 1).to_list(50)
        snapshot.pending_marshals = [pending_user_out(doc, viewer_id) for doc in marshals]
    return snapshot


@router.get("/snapshot")
async def read_snapshot(request: Request, user: dict | None = Depends(get_optional_user)):
    snapshot = await build_snapshot(user)
    body = json.dumps(jsonable_encoder(snapshot, by_alias=True), separators=(",", ":"), ensure_ascii=False)
    etag = '"' + hashlib.blake2b(body.encode("utf-8"), digest_size=16).hexdigest() + '"'
    headers = {"ETag": etag, "Vary": "Authorization", "Cache-Control": "no-store"}
    # A proxy that compresses replies (nginx) marks the ETag weak: W/"...". It still matches.
    if (request.headers.get("if-none-match") or "").removeprefix("W/") == etag:
        # Nothing changed since the last poll: an empty reply saves mobile data.
        return Response(status_code=304, headers=headers)
    return Response(content=body, media_type="application/json", headers=headers)


@router.put("/rank-status/{rank_id}", response_model=RankStatus)
async def update_rank_status(
    rank_id: str,
    payload: RankStatusUpdateRequest,
    request: Request,
    user: dict = Depends(get_current_user),
):
    if user["role"] not in ("driver", "marshal") or (user["role"] == "driver" and not user.get("verified")):
        raise HTTPException(status_code=403, detail="Verified drivers and marshals can update a rank")
    db = get_db()
    if not await db.ranks.find_one({"id": rank_id}, {"_id": 0, "id": 1}):
        raise HTTPException(status_code=404, detail="That rank is not on the network")
    await limit_user(request, "rank-status", user["id"], max_events=20, window_seconds=600)

    capacity = parse_capacity(payload.capacity)
    status = RankStatus(
        rank_id=rank_id,
        capacity=capacity,  # type: ignore[arg-type]
        load_estimate=payload.load_estimate,
        marshal_name=user["name"],
        last_updated=utcnow(),
    )
    document = {**status.model_dump(), "updated_by": user["id"]}
    if user["role"] == "marshal":
        await db.users.update_one({"id": user["id"]}, {"$set": {"home_rank_id": rank_id, "last_active": utcnow()}})
    previous = await db.rank_statuses.find_one_and_update({"rank_id": rank_id}, {"$set": document}, upsert=True)
    changed = previous is None or previous.get("capacity") != capacity or previous.get("load_estimate") != payload.load_estimate
    if changed:
        await award_points(user["id"], "Updated a rank", 30, cooldown_field="rank_points_at", cooldown_seconds=600)
    return status


@router.put("/routes/{route_id}/fare", response_model=Route)
async def update_fare(
    route_id: str,
    payload: FareUpdateRequest,
    request: Request,
    user: dict = Depends(get_current_user),
):
    if not (may_verify_drivers(user) or is_trusted_driver(user)):
        raise HTTPException(status_code=403, detail="Only verified drivers, legitimate marshals or an admin can change fares")
    db = get_db()
    if not await db.routes.find_one({"id": route_id}, {"_id": 0, "id": 1}):
        raise HTTPException(status_code=404, detail="That route is not on the network")
    await limit_user(request, "fare", user["id"], max_events=20, window_seconds=600)
    document = await db.routes.find_one_and_update(
        {"id": route_id},
        {"$set": {"fare": payload.fare, "fare_updated_by": user["id"], "fare_updated_at": utcnow()}},
        projection={"_id": 0},
        return_document=ReturnDocument.AFTER,
    )
    if document is None:
        raise HTTPException(status_code=404, detail="That route is not on the network")
    await award_points(user["id"], "Updated a fare", 25, cooldown_field="fare_points_at", cooldown_seconds=600)
    return Route.model_validate(document)
