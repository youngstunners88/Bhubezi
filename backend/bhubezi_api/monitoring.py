"""Error monitoring (Sentry). Off unless SENTRY_DSN is set.

Bodies (selfies, voice notes, phone numbers, passwords), user details, database query
values and stack-frame variables are never sent: only the error, its stack and the route.
"""

from __future__ import annotations

import os

import sentry_sdk

from . import __version__


def init_monitoring() -> bool:
    dsn = os.environ.get("SENTRY_DSN")
    if not dsn:
        return False
    sentry_sdk.init(
        dsn=dsn,
        environment=os.environ.get("VERCEL_ENV") or os.environ.get("APP_ENV") or "development",
        release=os.environ.get("VERCEL_GIT_COMMIT_SHA") or os.environ.get("APP_RELEASE") or __version__,
        traces_sample_rate=0.0,  # errors only: no performance tracing cost
        data_collection={
            "user_info": False,
            "http_bodies": [],
            "database_query_data": False,
            "stack_frame_variables": False,
        },
    )
    return True
