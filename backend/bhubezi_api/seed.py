"""Idempotent start-up seeding of reference data (ranks, routes, welcome post).

Everything uses fixed ids with upserts, so concurrent cold starts cannot create
duplicates and edits made in the database are never overwritten.
"""

from __future__ import annotations

import logging

from pymongo import UpdateOne
from pymongo.errors import PyMongoError

from .reference_data import RANKS, ROUTES, WELCOME_POST
from .util import utcnow

logger = logging.getLogger("bhubezi.seed")

WELCOME_POST_ID = "system-welcome"


async def seed_reference_data(db) -> None:
    rank_names = {rank_id: name for rank_id, name, *_ in RANKS}

    def label(origin_id: str, destination_id: str) -> str:
        # "Bree Street (Metro Mall) → Bara Taxi Rank (Chris Hani)"
        return f"{rank_names.get(origin_id, origin_id)} → {rank_names.get(destination_id, destination_id)}"

    try:
        if RANKS:
            await db.ranks.bulk_write(
                [
                    UpdateOne(
                        {"id": rank_id},
                        {
                            "$setOnInsert": {
                                "id": rank_id,
                                "name": name,
                                "location": location,
                                "category": category,
                                "coords": {"x": x, "y": y},
                            }
                        },
                        upsert=True,
                    )
                    for rank_id, name, location, category, x, y in RANKS
                ],
                ordered=False,
            )
        if ROUTES:
            await db.routes.bulk_write(
                [
                    UpdateOne(
                        {"id": route_id},
                        {
                            "$setOnInsert": {
                                "id": route_id,
                                "origin_id": origin_id,
                                "destination_id": destination_id,
                                "fare": fare,
                                "label": label(origin_id, destination_id),
                                "path": [{"x": x, "y": y} for x, y in path],
                            }
                        },
                        upsert=True,
                    )
                    for route_id, origin_id, destination_id, fare, path in ROUTES
                ],
                ordered=False,
            )
        await db.posts.update_one(
            {"id": WELCOME_POST_ID},
            {
                "$setOnInsert": {
                    "id": WELCOME_POST_ID,
                    "author_id": "system",
                    "author_name": "Bhubezi Bot",
                    "is_anonymous": False,
                    "content": WELCOME_POST,
                    "has_image": False,
                    "likes": 0,
                    "liked_by": [],
                    "replies": [],
                    "created_at": utcnow(),
                }
            },
            upsert=True,
        )
    except PyMongoError as exc:  # seeding must never crash start-up
        logger.error("Reference data seeding failed: %s", exc)
