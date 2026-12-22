# Ops workspace

How Bhubezi is built, deployed, configured and watched. This folder holds this note,
the ops scripts, the design baseline and the learnings log:

- `scripts/`: standard-library Python (3.11+) that works with or without Claude. Tokens
  come only from the environment (`VERCEL`, `SENTRY_TOKEN`, `gh`'s login) and are never
  printed. CI lints them with the backend's ruff rules: run
  `.venv/bin/ruff format --config pyproject.toml ../ops/scripts` from `backend/`, never
  ruff from the repo root (its default config reformats every script).
  - `ship.py <pr>`: the standing rule. Waits for CI and Vercel, merges only if clear,
    waits for production, then checks it. `--dry-run` never merges.
  - `prod_check.py`: health, the journeys and new Sentry issues for the live release.
  - `design_check.py` (with `design-capture.mjs`): the protected screens against the
    original at 375×812.
  - `signals.py --pr N` or `--days 7`: failed CI, review comments, new Sentry issues and
    recent learnings, for a retro or the weekly review.
  - `residuals.py [--max-open N]`: which of the five residual launch risks are still
    open, judged from code and `docs/decisions.md` (the `residual-check` skill).
  - `stack_check.py <url>`: any deployment against `vercel.json`: routes, headers,
    compression and the 304. Read-only. CI runs it on the Docker stack.
  - `bhubezi_ops.py`: shared helpers (GitHub REST via `gh api`, Vercel, Sentry).
- `design-baseline/`: one mask per protected screen of the pixels accepted to differ
  from the original, and `accepted.json` with the reasons. Changing them needs the
  owner's approval.
- `dokploy/`: the Docker stack for running outside Vercel (not production yet). Change a
  header or route in `vercel.json` and `dokploy/nginx.conf` together, or CI's **docker** job
  fails. A new API variable must also be listed in `dokploy/docker-compose.yml`. The guide
  is `docs/dokploy-migration.md`.
- `learnings.md`: dated lessons (what broke, why, the rule, where the rule lives). The
  `retro` skill adds to it.

The files it covers sit where their tools expect them:

- `vercel.json`: the build (`frontend/` → `frontend/dist`), the `/api` rewrite, the SPA
  fallback and the security headers (CSP, HSTS, frame-ancestors none).
- `api/index.py`: the Vercel Python entry point. It imports `backend/main.py:app`.
- `requirements.txt` (root): the pinned Python packages Vercel installs.
- `.python-version`: 3.12. `.vercelignore` keeps the venv, tests and node_modules out of
  the deployment.
- `.github/workflows/ci.yml`: the **backend** job runs ruff, then pytest against a Mongo 7
  service, then pip-audit. The **frontend** job runs npm ci, typecheck, lint, build and
  npm audit. The **docker** job builds and starts `ops/dokploy` and runs `stack_check.py`.

## Environments

- **Production:** https://bhubezi-chi.vercel.app. Every merge into `main` deploys here.
- **Preview:** each pushed branch gets a preview. Previews are behind Vercel
  Authentication. **Preview and production share one database.**
- **Variables** (set in Vercel, never in git):
  - `BHUBEZI_MONGODB_URI`: added by the Atlas integration.
  - `JWT_SECRET`: marked sensitive.
  - `ADMIN_PHONES`.
  - `SENTRY_DSN`.
  - `E2E_SECRET`: sensitive, production and preview. Marks journey accounts as test
    accounts. To run the journeys with it, the value has to be in your shell's
    environment; Vercel never shows a sensitive value again, so if it is lost, replace it.
  - `BLOB_READ_WRITE_TOKEN`: added by the private Blob store `bhubezi-media` (all three
    environments). Without it the API cannot store media at all (uploads answer 503):
    MongoDB never receives media bytes. `BLOB_ACCESS` (default `private`) must match how
    the store was created.
  - `MEDIA_MIGRATION` (production only, set by `ops/scripts/migrate_media.py`): `dry-run`
    (the default), `copy` or `purge`. See runbook item 9.
  - Optional: `DB_NAME`, `TOKEN_TTL_HOURS`. Locally, `BHUBEZI_MEDIA=memory` keeps media in
    the API process.
- **Monitoring:** Sentry project `bhubezi` collects API errors only, with no tracing.

## Runbook

1. **To ship a PR,** run `python3 ops/scripts/ship.py <pr>` (the `ship` skill). It does
   steps 2 and 3 for you after the merge.
2. **After every production deploy:** check that
   `https://bhubezi-chi.vercel.app/api/health` returns `"database":"ok"`. If it reports
   `"unavailable"`, the Mongo variable is missing or wrong. `python3 ops/scripts/prod_check.py`
   checks it, runs the journeys and lists new Sentry issues (the `prod-check` skill).
3. **For user-flow changes,** run the journeys from `frontend/`:
   `BHUBEZI_URL=https://bhubezi-chi.vercel.app npm run e2e -- --trace off`.
4. **To run the journeys against a protected preview,** create a temporary *protection
   bypass for automation* through the Vercel API. Pass it as
   `VERCEL_AUTOMATION_BYPASS_SECRET`, wait about 75 s for it to take effect, then revoke
   it when done. Never print it or commit it.
5. **If production breaks after a merge,** say so at once. Fix forward, or revert the
   merge commit with a new PR, then check again.
6. **Test accounts:** the journeys send `X-Bhubezi-E2E: $E2E_SECRET` on register (only
   when `E2E_SECRET` is set locally), which marks the account as a test account that
   the API erases two hours later, even if the journey crashed. Journey accounts left
   from before 10 Dec 2026 17:00 UTC are erased by the same sweeper (owner decision
   `test-pollution`). `/api/health` reports `stale_test_accounts`; prod-check fails
   when it is above 0. The code is `backend/bhubezi_api/testaccounts.py`.
7. **Lighthouse from a cloud session:** Chrome must be told about the proxy, as in
   `--chrome-flags="--headless --no-sandbox --proxy-server=$HTTPS_PROXY"`.
9. **Legacy media** (photos and voice notes from before 11 Dec 2026 still in MongoDB's
   `images`): `/api/health` reports `media_migration`. `python3 ops/scripts/migrate_media.py`
   prints it; `--mode copy` sets `MEDIA_MIGRATION=copy`, redeploys production and drives
   verified copies (sha256 read back from Blob; MongoDB keeps its copy). It stops if the
   items exceed the Hobby Blob quota. `--mode purge --yes` deletes only MongoDB copies whose
   Blob copy still verifies, and only after the owner confirms it. Set `--mode dry-run`
   when done. Reads fall back to MongoDB until an item is copied, so nothing breaks meanwhile.
8. **A cloud session starts** with `.claude/hooks/session-start.sh`. It installs the
   backend venv and `npm ci` in `frontend/` (only when their manifests change). It
   never starts MongoDB; pytest runs in CI.
9. **Weekly review:** the scheduled task "Bhubezi weekly review" (Mondays 06:43
   Johannesburg) runs `signals.py --days 7` and `prod_check.py`, then opens and ships
   a PR improving a test, skill or `CONTEXT.md` when something is actionable.

## Vercel limits

Vercel limits shape the design: polling instead of sockets, media under 1 MB, cold
starts and a 15 s function time. The full list, with what replaces each one, is in
`AUDIT.md` §6. Read it before proposing anything that needs a long-running process.

## Ask first

Ask the owner before you change secrets or Vercel settings beyond what the task needs,
add a service or account, or do anything that costs money.
