"""Passenger requests ("pings") and the driver trip status."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request

from ..db import get_db
from ..models import MAX_MESSAGE, DriverStatusRequest, Message, PingAcceptRequest, PingCreateRequest, PingOut, UserProfile
from ..referrals import reward_referral
from ..security import enforce_moderation, get_current_user, limit_user
from ..serializers import award_points, load_people, own_profile, ping_out
from ..util import clean_text, new_id, utcnow

router = APIRouter(prefix="/api", tags=["pings"])

MAX_ACTIVE_PINGS = 3


async def _rank_exists(rank_id: str | None) -> bool:
    return bool(rank_id) and bool(await get_db().ranks.find_one({"id": rank_id}, {"_id": 0, "id": 1}))


async def _route_fare(origin_id: str | None, destination_id: str | None) -> int | None:
    if not origin_id or not destination_id:
        return None
    route = await get_db().routes.find_one({"origin_id": origin_id, "destination_id": destination_id}, {"_id": 0, "fare": 1})
    return int(route["fare"]) if route and route.get("fare") else None


@router.post("/pings", response_model=PingOut, status_code=201)
async def create_ping(payload: PingCreateRequest, request: Request, user: dict = Depends(get_current_user)):
    if user["role"] != "passenger":
        raise HTTPException(status_code=403, detail="Only passengers can request a taxi")
    await limit_user(request, "ping", user["id"], max_events=10, window_seconds=3600)

    if payload.origin_rank_id:
        if not await _rank_exists(payload.origin_rank_id):
            raise HTTPException(status_code=422, detail="Choose a rank from the network")
    elif payload.origin_point is None:
        raise HTTPException(status_code=422, detail="Choose your rank or share your location")

    custom_destination = None
    if payload.destination_rank_id:
        if not await _rank_exists(payload.destination_rank_id):
            raise HTTPException(status_code=422, detail="Choose a destination rank from the network")
        if payload.destination_rank_id == payload.origin_rank_id:
            raise HTTPException(status_code=422, detail="Pick a different destination rank")
    elif payload.custom_destination and payload.custom_destination.strip():
        custom_destination = clean_text(payload.custom_destination, field="Destination", max_length=80, min_length=2)
    else:
        raise HTTPException(status_code=422, detail="Choose where you are going")

    message = clean_text(payload.message, field="Note", max_length=MAX_MESSAGE) if payload.message.strip() else ""
    await enforce_moderation(user, f"{message} {custom_destination or ''}")

    db = get_db()
    active = await db.pings.count_documents({"passenger_id": user["id"], "status": "active"}, limit=MAX_ACTIVE_PINGS)
    if active >= MAX_ACTIVE_PINGS:
        raise HTTPException(status_code=429, detail=f"You already have {MAX_ACTIVE_PINGS} active requests. Cancel one first.")

    point = payload.origin_point
    ping = {
        "id": new_id(),
        "passenger_id": user["id"],
        "passenger_name": user["name"],
        "origin_rank_id": payload.origin_rank_id,
        # Rounded so a pin shows the area on the network map, not a doorstep.
        "origin_point": {"x": round(point.x, 1), "y": round(point.y, 1)} if point and not payload.origin_rank_id else None,
        "destination_rank_id": payload.destination_rank_id,
        "custom_destination": custom_destination,
        "price": await _route_fare(payload.origin_rank_id, payload.destination_rank_id),
        "message": message,
        "accepted_driver_ids": [],
        "quotes": {},
        "created_at": utcnow(),
        "picked_up": False,
        "arrived": False,
        "status": "active",
    }
    await db.pings.insert_one(ping)
    await award_points(user["id"], "Requested a taxi", 15, cooldown_field="ping_points_at", cooldown_seconds=600)
    return ping_out(ping, await load_people([user["id"]]))


async def _fetch_ping(ping_id: str) -> dict:
    ping = await get_db().pings.find_one({"id": ping_id}, {"_id": 0})
    if ping is None:
        raise HTTPException(status_code=404, detail="That request is no longer on the network")
    return ping


async def _ping_view(ping_id: str) -> PingOut:
    ping = await _fetch_ping(ping_id)
    return ping_out(ping, await load_people([ping.get("passenger_id"), *(ping.get("accepted_driver_ids") or [])]))


@router.post("/pings/{ping_id}/accept", response_model=PingOut)
async def accept_ping(
    ping_id: str,
    request: Request,
    payload: PingAcceptRequest | None = None,
    user: dict = Depends(get_current_user),
):
    """A verified driver offers to collect the passenger, optionally quoting a price."""
    if user["role"] != "driver":
        raise HTTPException(status_code=403, detail="Only drivers can accept requests")
    if not user.get("verified"):
        raise HTTPException(status_code=403, detail="Get verified by a marshal before accepting requests")
    await limit_user(request, "accept", user["id"], max_events=30, window_seconds=3600)

    ping = await _fetch_ping(ping_id)  # 404 before anything else
    price = (payload.price if payload else None) or ping.get("price")
    result = await get_db().pings.update_one(
        {"id": ping_id, "status": "active", "accepted_driver_ids": {"$ne": user["id"]}},
        {"$addToSet": {"accepted_driver_ids": user["id"]}, "$set": {f"quotes.{user['id']}": price}},
    )
    if result.modified_count == 0:
        raise HTTPException(status_code=409, detail="This request is closed or you already accepted it")
    await award_points(user["id"], "Accepted a request", 20, cooldown_field="accept_points_at", cooldown_seconds=300)
    return await _ping_view(ping_id)


@router.post("/pings/{ping_id}/confirm", response_model=PingOut)
async def confirm_pickup(ping_id: str, user: dict = Depends(get_current_user)):
    """Collected. Only the passenger who made the request or a driver who accepted it can confirm."""
    ping = await _fetch_ping(ping_id)
    is_owner = ping.get("passenger_id") == user["id"]
    is_driver = user["role"] == "driver" and user["id"] in (ping.get("accepted_driver_ids") or [])
    if not (is_owner or is_driver):
        raise HTTPException(status_code=403, detail="Only the passenger or an accepting driver can confirm this trip")
    if ping.get("status") != "active":
        raise HTTPException(status_code=409, detail="This request is already closed")

    result = await get_db().pings.update_one({"id": ping_id, "status": "active"}, {"$set": {"picked_up": True, "status": "completed"}})
    if result.modified_count == 0:
        raise HTTPException(status_code=409, detail="This request is already closed")
    await get_db().users.update_one({"id": user["id"]}, {"$inc": {"trips_completed": 1}})
    await award_points(user["id"], "Collected by a taxi" if is_owner else "Collected a passenger", 20)
    if is_owner:
        await reward_referral(user["id"])  # a passenger qualifies on their first confirmed trip
    return await _ping_view(ping_id)


@router.post("/pings/{ping_id}/arrived", response_model=PingOut)
async def confirm_arrival(ping_id: str, user: dict = Depends(get_current_user)):
    """The passenger confirms they were delivered safely (after being collected)."""
    ping = await _fetch_ping(ping_id)
    if ping.get("passenger_id") != user["id"]:
        raise HTTPException(status_code=403, detail="Only the passenger can confirm a safe arrival")
    result = await get_db().pings.update_one(
        {"id": ping_id, "status": "completed", "arrived": {"$ne": True}},
        {"$set": {"arrived": True, "arrived_at": utcnow()}},
    )
    if result.modified_count == 0:
        raise HTTPException(status_code=409, detail="Confirm your collection first, or this arrival is already recorded")
    await award_points(user["id"], "Delivered safely", 15)
    return await _ping_view(ping_id)


@router.post("/pings/{ping_id}/cancel", response_model=Message)
async def cancel_ping(ping_id: str, user: dict = Depends(get_current_user)):
    ping = await _fetch_ping(ping_id)
    if ping.get("passenger_id") != user["id"]:
        raise HTTPException(status_code=403, detail="Only the passenger who made this request can cancel it")
    result = await get_db().pings.update_one({"id": ping_id, "status": "active"}, {"$set": {"status": "cancelled"}})
    if result.modified_count == 0:
        raise HTTPException(status_code=409, detail="This request is already closed")
    return Message(message="Request cancelled.")


@router.put("/driver/status", response_model=UserProfile)
async def update_driver_status(payload: DriverStatusRequest, request: Request, user: dict = Depends(get_current_user)):
    """Start, update or finish a trip. Positions are only accepted while the driver is on duty."""
    if user["role"] != "driver":
        raise HTTPException(status_code=403, detail="Only drivers can update a trip")
    await limit_user(request, "driver-status", user["id"], max_events=240, window_seconds=3600)

    db = get_db()
    changes: dict = {"last_active": utcnow()}
    starting = payload.on_duty is True and not user.get("on_duty")
    if payload.on_duty is False:
        changes.update(on_duty=False, current_route_id=None, occupancy=None, position=None, trip=None)
    else:
        if payload.on_duty:
            changes["on_duty"] = True
        for field in ("origin_rank_id", "destination_rank_id"):
            value = getattr(payload, field)
            if value is not None and not await _rank_exists(value):
                raise HTTPException(status_code=404, detail="That rank is not on the network")
        if payload.route_id is not None:
            if not await db.routes.find_one({"id": payload.route_id}, {"_id": 0, "id": 1}):
                raise HTTPException(status_code=404, detail="That route is not on the network")
            changes["current_route_id"] = payload.route_id
        if payload.origin_rank_id or payload.destination_rank_id or payload.destination_name:
            name = payload.destination_name
            trip = {
                "origin_rank_id": payload.origin_rank_id,
                "destination_rank_id": payload.destination_rank_id,
                "destination_name": clean_text(name, field="Destination", max_length=80) if name and name.strip() else None,
            }
            if trip["destination_name"]:
                await enforce_moderation(user, trip["destination_name"])
            changes["trip"] = trip
            if payload.route_id is None:
                route = await db.routes.find_one(
                    {"origin_id": payload.origin_rank_id, "destination_id": payload.destination_rank_id}, {"_id": 0, "id": 1}
                )
                changes["current_route_id"] = route["id"] if route else None
        if payload.occupancy is not None:
            changes["occupancy"] = payload.occupancy
        if payload.position is not None and (user.get("on_duty") or payload.on_duty):
            changes["position"] = {"x": round(payload.position.x, 1), "y": round(payload.position.y, 1)}

    await db.users.update_one({"id": user["id"]}, {"$set": changes})
    if starting:
        # At most one award per five minutes, so stopping and starting cannot farm points.
        await award_points(user["id"], "Started a trip", 20, cooldown_field="trip_points_at", cooldown_seconds=300)
    fresh = await db.users.find_one({"id": user["id"]}, {"_id": 0, "password_hash": 0})
    return own_profile(fresh or {**user, **changes})
