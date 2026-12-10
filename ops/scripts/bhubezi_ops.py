"""Shared helpers for the ops scripts: GitHub (through `gh api`, REST only), Vercel,
Sentry, the production health check and the e2e journeys.

Standard library only, so the scripts run with any Python 3.11+ and no venv.

Tokens are read from the environment and only ever sent in request headers. They are
never printed, logged or written to disk:
  VERCEL         Vercel API token (deployments)
  SENTRY_TOKEN   Sentry API token (issues)
  gh             uses its own login (GH_TOKEN or `gh auth login`)
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PRODUCTION_URL = "https://bhubezi-chi.vercel.app"
PRODUCTION_HOST = "bhubezi-chi.vercel.app"
DEFAULT_REPO = "youngstunners88/Bhubezi"
VERCEL_TEAM = "team_anmXBorYDzhpDK2q53XysQfZ"
VERCEL_PROJECT = "prj_X1sUAETbEkBMpavyMtCXEOPsyixt"
SENTRY_ORG = "gm-game"
SENTRY_PROJECT = "bhubezi"
SENTRY_API = "https://sentry.io/api/0"
VERCEL_API = "https://api.vercel.com"

# Files whose change can alter what a person sees or does in the app. A PR touching any
# of these is a "user-flow change", and the journeys must run against production.
USER_FLOW_PATTERNS = (
    r"^frontend/src/",
    r"^frontend/public/",
    r"^frontend/index\.html$",
    r"^frontend/package(-lock)?\.json$",
    r"^frontend/(vite|tailwind|postcss)\.config\.",
    r"^frontend/e2e/",
    r"^backend/main\.py$",
    r"^backend/bhubezi_api/",
    r"^api/",
    r"^vercel\.json$",
    r"^requirements\.txt$",
)


class OpsError(RuntimeError):
    """A step could not be completed. The message says what and why."""


def log(message: str) -> None:
    print(message, flush=True)


# --------------------------------------------------------------------------- HTTP


def _token(name: str) -> str:
    value = os.environ.get(name, "")
    if not value:
        raise OpsError(f"${name} is not set; it is needed for this step.")
    return value


def http_json(
    url: str, *, token_env: str | None = None, method: str = "GET", body: dict | None = None, timeout: float = 30
) -> tuple[int, object]:
    """Send a request and return (status, parsed JSON or text). Never raises on HTTP errors."""
    headers = {"Accept": "application/json", "User-Agent": "bhubezi-ops"}
    if token_env:
        headers["Authorization"] = f"Bearer {_token(token_env)}"
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            status, raw = response.status, response.read()
    except urllib.error.HTTPError as error:
        status, raw = error.code, error.read()
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        return 0, f"network error: {error}"
    text = raw.decode("utf-8", "replace")
    try:
        return status, json.loads(text)
    except json.JSONDecodeError:
        return status, text


# ------------------------------------------------------------------------- GitHub


def repo_slug() -> str:
    """owner/name from the git remote, or the default."""
    try:
        url = subprocess.run(
            ["git", "-C", str(ROOT), "remote", "get-url", "origin"], capture_output=True, text=True, check=True
        ).stdout.strip()
    except (subprocess.CalledProcessError, FileNotFoundError):
        return DEFAULT_REPO
    match = re.search(r"github\.com[:/]+([^/]+/[^/.]+?)(?:\.git)?/?$", url)
    if match:
        return match.group(1)
    match = re.search(r"/git/([^/]+/[^/.]+?)(?:\.git)?/?$", url)  # local git proxies
    return match.group(1) if match else DEFAULT_REPO


def gh(path: str, *, method: str = "GET", fields: dict[str, str] | None = None) -> object:
    """Call the GitHub REST API through `gh api`. Raises OpsError with gh's message on failure."""
    args = ["gh", "api", "-X", method, path]
    for key, value in (fields or {}).items():
        args += ["-f", f"{key}={value}"]
    result = subprocess.run(args, capture_output=True, text=True)
    if result.returncode != 0:
        detail = (result.stdout.strip() or result.stderr.strip())[:500]
        raise OpsError(f"gh api {method} {path} failed: {detail}")
    return json.loads(result.stdout) if result.stdout.strip() else {}


def gh_pages(path: str) -> list:
    """All pages of a list endpoint (per_page=100&page=N; --paginate can stop early)."""
    items: list = []
    sep = "&" if "?" in path else "?"
    for page in range(1, 50):
        batch = gh(f"{path}{sep}per_page=100&page={page}")
        if isinstance(batch, dict):  # check-runs wraps its list
            batch = batch.get("check_runs", [])
        items += batch
        if len(batch) < 100:
            return items
    return items


# ------------------------------------------------------------------------- Vercel


def vercel(path: str, **params: str) -> dict:
    query = urllib.parse.urlencode({"teamId": VERCEL_TEAM, **params})
    status, data = http_json(f"{VERCEL_API}{path}?{query}", token_env="VERCEL")
    if status != 200 or not isinstance(data, dict):
        raise OpsError(f"Vercel {path} answered {status}: {str(data)[:300]}")
    return data


def deployment_sha(deployment: dict) -> str:
    return (deployment.get("meta") or {}).get("githubCommitSha", "")


def production_deployment() -> dict:
    """The deployment the production domain points at right now."""
    return vercel(f"/v13/deployments/{PRODUCTION_HOST}")


def production_deployments_for(sha: str) -> list[dict]:
    data = vercel("/v6/deployments", projectId=VERCEL_PROJECT, target="production", limit="20")
    return [d for d in data.get("deployments", []) if deployment_sha(d) == sha]


# -------------------------------------------------------------------------- Checks


@dataclass
class Check:
    name: str
    ok: bool | None  # None = not run
    detail: str
    lines: list[str] = field(default_factory=list)

    @property
    def mark(self) -> str:
        return {True: "PASS", False: "FAIL", None: "SKIP"}[self.ok]


def check_health(url: str = PRODUCTION_URL, attempts: int = 5, wait: float = 6) -> Check:
    """GET /api/health until it reports "database":"ok" and no stale test accounts.

    Retries cover a cold start, and each call lets the API sweep expired journey
    accounts (20 at a time), so a backlog clears within the attempts.
    """
    last = ""
    for attempt in range(1, attempts + 1):
        status, data = http_json(f"{url}/api/health", timeout=30)
        healthy = status == 200 and isinstance(data, dict) and data.get("database") == "ok"
        stale = data.get("stale_test_accounts") if isinstance(data, dict) else None
        if healthy and not stale:  # 0, or absent on a deployment older than the lifecycle guard
            return Check("health", True, f"{url}/api/health → {json.dumps(data, separators=(',', ':'))}")
        last = f"HTTP {status}: {json.dumps(data) if isinstance(data, dict) else str(data)[:200]}"
        if attempt < attempts:
            time.sleep(wait)
    if "stale_test_accounts" in last:
        return Check("health", False, f"{url}/api/health reports journey accounts past their expiry ({last})")
    return Check("health", False, f'{url}/api/health never reported "database":"ok" ({last})')


def run_journeys(url: str = PRODUCTION_URL) -> Check:
    """Run the Playwright journeys against a deployment. Each deletes the account it made."""
    frontend = ROOT / "frontend"
    if not (frontend / "node_modules" / "@playwright" / "test").exists():
        return Check("journeys", False, "frontend/node_modules is missing: run `npm ci` in frontend/ first")
    env = {**os.environ, "BHUBEZI_URL": url}
    log(f"Running the journeys against {url} ...")
    result = subprocess.run(
        ["npx", "playwright", "test", "--trace", "off", "--reporter=list"], cwd=frontend, env=env, capture_output=True, text=True
    )
    output = result.stdout + result.stderr
    sys.stdout.write(output)
    passed = re.search(r"(\d+) passed", output)
    failed = re.search(r"(\d+) failed", output)
    summary = f"{passed.group(1) if passed else 0} passed, {failed.group(1) if failed else 0} failed"
    return Check("journeys", result.returncode == 0, f"{summary} against {url}")


def sentry_issues(query: str) -> list[dict]:
    params = urllib.parse.urlencode({"query": query, "statsPeriod": "14d", "limit": "100"})
    url = f"{SENTRY_API}/projects/{SENTRY_ORG}/{SENTRY_PROJECT}/issues/?{params}"
    status, data = http_json(url, token_env="SENTRY_TOKEN")
    if status != 200 or not isinstance(data, list):
        raise OpsError(f"Sentry issues query answered {status}: {str(data)[:300]}")
    return data


def sentry_release_known(release: str) -> bool:
    url = f"{SENTRY_API}/projects/{SENTRY_ORG}/{SENTRY_PROJECT}/releases/{urllib.parse.quote(release, safe='')}/"
    status, _ = http_json(url, token_env="SENTRY_TOKEN")
    return status == 200


def check_sentry(release: str) -> Check:
    """New Sentry issues for a release: unresolved issues first seen in it. Any one fails."""
    known = sentry_release_known(release)
    new = sentry_issues(f"is:unresolved firstRelease:{release}")
    seen = sentry_issues(f"is:unresolved release:{release}")
    lines = [
        f"{i.get('shortId')}  {i.get('title')}  (events {i.get('count')}, first {i.get('firstSeen')})  {i.get('permalink')}" for i in new
    ]
    older = [i for i in seen if i.get("id") not in {n.get("id") for n in new}]
    lines += [f"(older, also seen in this release) {i.get('shortId')}  {i.get('title')}  {i.get('permalink')}" for i in older]
    short = release[:7]
    if not known:
        note = f"release {short} has no events or sessions in Sentry yet; 0 new issues"
    else:
        note = f"release {short}: {len(new)} new unresolved issue(s), {len(older)} older issue(s) seen in it"
    return Check("sentry", not new, note, lines)


def touches_user_flows(paths: list[str]) -> list[str]:
    return [p for p in paths if any(re.search(pattern, p) for pattern in USER_FLOW_PATTERNS)]


def print_checks(checks: list[Check]) -> None:
    for check in checks:
        log(f"  [{check.mark}] {check.name}: {check.detail}")
        for line in check.lines:
            log(f"         {line}")
