#!/bin/bash
# Session start: install what the checks need, so ruff, pytest, typecheck, lint, build
# and the e2e journeys can run at once. It never starts a database: pytest needs
# MongoDB, and CI provides one (see backend/CONTEXT.md).
set -euo pipefail

if [ "${CLAUDE_CODE_REMOTE:-}" != "true" ]; then
  exit 0
fi

cd "${CLAUDE_PROJECT_DIR:-.}"
hook=.claude/hooks/session-start.sh

# Backend: a Python 3.12 venv in backend/.venv (git-ignored) with the dev requirements.
# requirements-dev.txt includes backend/requirements.txt, which includes the root one.
py_hashes=backend/.venv/.session-start.sha256
if ! sha256sum --check --status "$py_hashes" 2>/dev/null; then
  rm -f "$py_hashes"
  python3.12 -m venv backend/.venv
  backend/.venv/bin/python -m pip install --quiet --upgrade pip
  backend/.venv/bin/python -m pip install --quiet -r backend/requirements-dev.txt pip-audit
  sha256sum "$hook" backend/requirements-dev.txt backend/requirements.txt requirements.txt \
    > "$py_hashes" || rm -f "$py_hashes"
fi

# Frontend: the same clean install CI runs, into frontend/node_modules (git-ignored).
js_hashes=frontend/node_modules/.session-start.sha256
if ! sha256sum --check --status "$js_hashes" 2>/dev/null; then
  rm -f "$js_hashes"
  (cd frontend && npm ci --no-audit --no-fund --loglevel=error)
  sha256sum "$hook" frontend/package.json frontend/package-lock.json \
    > "$js_hashes" || rm -f "$js_hashes"
fi
