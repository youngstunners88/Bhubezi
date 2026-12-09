"""Vercel entry point: every /api/* request is served by the FastAPI app in backend/.

The backend stays a self-contained package (run it locally with
`uvicorn main:app` inside backend/); this file only puts it on the import path.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

from main import app  # noqa: E402

__all__ = ["app"]
