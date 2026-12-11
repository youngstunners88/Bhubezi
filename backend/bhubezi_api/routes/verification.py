"""Who is allowed to trust whom.

The original app's rule: a marshal is legitimate once three verified drivers
vouch for them, and only a legitimate marshal (or an admin) can verify drivers.
Registering as a marshal therefore grants no trust on its own.
"""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Request
from fastapi.responses import Response

from ..db import get_db
from ..media import MediaUnavailable, get_media
from ..models import Api, Message, PendingUser
from ..referrals import reward_referral
from ..security import VOUCHES_REQUIRED, get_current_user, is_admin, is_trusted_driver, may_verify_drivers
from ..serializers import award_points, pending_user_out
from ..util import utcnow

router = APIRouter(prefix="/api/verification", tags=["verification"])

USER_PROJECTION = {"_id": 0, "password_hash": 0, "phone": 0, "recovery_code_hash": 0}


class ReviewRequest(Api):
    decision: Literal["approve", "reject"]


def _require_verifier(user: dict) -> None:
    if not may_verify_drivers(user):
        raise HTTPException(status_code=403, detail="Only a legitimate marshal or an admin can verify drivers")


def _require_voucher(user: dict) -> None:
    if not (is_trusted_driver(user) or is_admin(user)):
        raise HTTPException(status_code=403, detail="Only a verified driver can vouch for a marshal")


@router.get("/pending-drivers", response_model=list[PendingUser])
async def pending_drivers(user: dict = Depends(get_current_user)):
    _require_verifier(user)
    docs = (
        await get_db().users.find({"role": "driver", "verification_status": "pending"}, USER_PROJECTION).sort("created_at", 1).to_list(50)
    )
    return [pending_user_out(doc, user["id"]) for doc in docs]


@router.post("/drivers/{target_id}/review", response_model=Message)
async def review_driver(
    target_id: str,
    payload: ReviewRequest,
    request: Request,
    user: dict = Depends(get_current_user),
):
    _require_verifier(user)
    review = {"reviewed_by": user["id"], "reviewed_at": utcnow()}
    if payload.decision == "approve":
        changes = {"verified": True, "verification_status": "approved", **review}
    else:
        changes = {"verified": False, "verification_status": "rejected", **review}
    result = await get_db().users.update_one(
        {"id": target_id, "role": "driver", "verification_status": "pending"},
        {"$set": changes},
    )
    if result.modified_count == 0:
        raise HTTPException(status_code=404, detail="There is no driver waiting for verification with that id")
    if payload.decision == "approve":
        await reward_referral(target_id)
    verb = "verified" if payload.decision == "approve" else "rejected"
    return Message(message=f"Driver {verb}.")


@router.get("/pending-marshals", response_model=list[PendingUser])
async def pending_marshals(user: dict = Depends(get_current_user)):
    _require_voucher(user)
    docs = await get_db().users.find({"role": "marshal", "verified": {"$ne": True}}, USER_PROJECTION).sort("created_at", 1).to_list(50)
    return [pending_user_out(doc, user["id"]) for doc in docs]


@router.post("/marshals/{target_id}/vouch", response_model=Message)
async def vouch_for_marshal(target_id: str, request: Request, user: dict = Depends(get_current_user)):
    _require_voucher(user)
    db = get_db()
    if not await db.users.find_one({"id": target_id, "role": "marshal"}, {"_id": 0, "id": 1}):
        raise HTTPException(status_code=404, detail="There is no marshal with that id")
    result = await db.users.update_one(
        {"id": target_id, "role": "marshal", "vouches": {"$ne": user["id"]}},
        {"$addToSet": {"vouches": user["id"]}},
    )
    if result.modified_count == 0:
        raise HTTPException(status_code=409, detail="You have already vouched for this marshal")

    if user["role"] == "driver":
        await award_points(user["id"], "Vouched for a marshal", 50)

    target = await db.users.find_one({"id": target_id}, {"_id": 0, "vouches": 1, "verified": 1})
    vouches = len((target or {}).get("vouches") or [])
    if target and not target.get("verified") and vouches >= VOUCHES_REQUIRED:
        await db.users.update_one({"id": target_id}, {"$set": {"verified": True, "verification_status": "approved"}})
        await reward_referral(target_id)
        return Message(message="Sharp! This marshal now has enough vouches to run the rank.")
    remaining = max(0, VOUCHES_REQUIRED - vouches)
    return Message(message=f"Vouch recorded. {remaining} more needed before this marshal is legitimate.")


@router.get("/drivers/{target_id}/vehicle-photo/{side}")
async def vehicle_photo(
    side: Literal["front", "side"],
    target_id: str = Path(min_length=8, max_length=64, pattern=r"^[A-Za-z0-9_-]+$"),
    user: dict = Depends(get_current_user),
):
    """A driver's taxi photo: only for that driver, legitimate marshals and admins.

    Private media never gets a public URL; the bytes pass through this route after the
    check and are never cached by shared caches.
    """
    if user["id"] != target_id and not may_verify_drivers(user):
        raise HTTPException(status_code=403, detail="Only a legitimate marshal or an admin can see taxi photos")
    try:
        item = await get_media().get(f"vehicle:{target_id}:{side}")
    except MediaUnavailable as exc:
        raise HTTPException(status_code=503, detail="Photos are unavailable right now. Try again shortly.") from exc
    if item is None:
        raise HTTPException(status_code=404, detail="No taxi photo")
    return Response(content=item.data, media_type=item.content_type, headers={"Cache-Control": "private, max-age=300"})
