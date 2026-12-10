"""Fare questions, community answers and improvement suggestions."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request

from ..db import get_db
from ..models import MAX_ANSWER, AnswerRequest, FaqOut, QuestionRequest, Suggestion, SuggestionRequest
from ..security import enforce_moderation, get_current_user, is_admin, is_trusted_driver, limit_user
from ..serializers import award_points, faq_out
from ..util import clean_text, new_id, utcnow

router = APIRouter(prefix="/api", tags=["feedback"])


def _may_answer(user: dict) -> bool:
    return is_trusted_driver(user) or user.get("role") == "marshal" or is_admin(user)


@router.post("/faqs", response_model=FaqOut, status_code=201)
async def ask_question(payload: QuestionRequest, request: Request, user: dict = Depends(get_current_user)):
    await limit_user(request, "question", user["id"], max_events=20, window_seconds=3600)
    question = clean_text(payload.question, field="Question", max_length=200)
    await enforce_moderation(user, question)

    db = get_db()
    if payload.route_id and not await db.routes.find_one({"id": payload.route_id}, {"_id": 0, "id": 1}):
        raise HTTPException(status_code=404, detail="That route is not on the network")

    faq = {
        "id": new_id(),
        "author_id": user["id"],
        "question": question,
        "answer": None,
        "answered_by": None,
        "answered_by_id": None,
        "route_id": payload.route_id,
        "verified_by": [],
        "created_at": utcnow(),
    }
    await db.faqs.insert_one(faq)
    await award_points(user["id"], "Asked a fare question", 15, cooldown_field="question_points_at", cooldown_seconds=600)
    return faq_out(faq, user["id"])


async def _fetch_faq(faq_id: str) -> dict:
    faq = await get_db().faqs.find_one({"id": faq_id}, {"_id": 0})
    if faq is None:
        raise HTTPException(status_code=404, detail="That question is no longer on the network")
    return faq


@router.post("/faqs/{faq_id}/answer", response_model=FaqOut)
async def answer_question(faq_id: str, payload: AnswerRequest, request: Request, user: dict = Depends(get_current_user)):
    if not _may_answer(user):
        raise HTTPException(status_code=403, detail="Verified drivers and marshals can answer fare questions")
    await limit_user(request, "answer", user["id"], max_events=30, window_seconds=3600)
    answer = clean_text(payload.answer, field="Answer", max_length=MAX_ANSWER)
    await enforce_moderation(user, answer)

    faq = await _fetch_faq(faq_id)
    changes: dict = {"answer": answer, "answered_by": user["name"], "answered_by_id": user["id"]}
    changed = faq.get("answer") != answer or faq.get("answered_by_id") != user["id"]
    if changed:
        # A new answer needs fresh verification from the community.
        changes["verified_by"] = []
    await get_db().faqs.update_one({"id": faq_id}, {"$set": changes})
    if changed:
        await award_points(user["id"], "Answered a fare question", 25)
    return faq_out(await _fetch_faq(faq_id), user["id"])


@router.post("/faqs/{faq_id}/verify", response_model=FaqOut)
async def verify_answer(faq_id: str, request: Request, user: dict = Depends(get_current_user)):
    """Confirm that an answer matches the real fare. One verification per person."""
    await limit_user(request, "verify", user["id"], max_events=60, window_seconds=3600)
    faq = await _fetch_faq(faq_id)
    if not faq.get("answer"):
        raise HTTPException(status_code=422, detail="There is no answer to verify yet")
    if faq.get("answered_by_id") == user["id"]:
        raise HTTPException(status_code=409, detail="You cannot verify your own answer")

    was_first = not faq.get("verified_by")
    result = await get_db().faqs.update_one(
        {"id": faq_id, "verified_by": {"$ne": user["id"]}},
        {"$addToSet": {"verified_by": user["id"]}},
    )
    if result.modified_count == 0:
        raise HTTPException(status_code=409, detail="You have already verified this answer")
    # The first verifier gets the big reward (50), later verifiers get 10.
    await award_points(user["id"], "Verified a fare", 50 if was_first else 10)
    return faq_out(await _fetch_faq(faq_id), user["id"])


@router.post("/suggestions", response_model=Suggestion, status_code=201)
async def submit_suggestion(payload: SuggestionRequest, request: Request, user: dict = Depends(get_current_user)):
    await limit_user(request, "suggestion", user["id"], max_events=5, window_seconds=3600)
    content = clean_text(payload.content, field="Suggestion", max_length=MAX_ANSWER)
    await enforce_moderation(user, content)

    suggestion = {
        "id": new_id(),
        "user_id": user["id"],
        "user_name": user["name"],
        "content": content,
        "kind": payload.kind,
        "created_at": utcnow(),
    }
    await get_db().suggestions.insert_one(suggestion)
    await award_points(user["id"], "Shared a suggestion", 50, cooldown_field="suggestion_points_at", cooldown_seconds=86400)
    return Suggestion.model_validate(suggestion)
