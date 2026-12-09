"""Bhubezi API entrypoint (Vercel: ``main:app``). Run locally with ``uvicorn main:app``."""

from bhubezi_api.main import app

__all__ = ["app"]
