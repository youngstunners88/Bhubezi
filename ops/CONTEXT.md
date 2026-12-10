# Ops workspace

How Bhubezi is built, deployed, configured and watched. This folder holds only this note.
The files it covers sit where their tools expect them:

- `vercel.json`: the build (`frontend/` → `frontend/dist`), the `/api` rewrite, the SPA
  fallback and the security headers (CSP, HSTS, frame-ancestors none).
- `api/index.py`: the Vercel Python entry point. It imports `backend/main.py:app`.
- `requirements.txt` (root): the pinned Python packages Vercel installs.
- `.python-version`: 3.12. `.vercelignore` keeps the venv, tests and node_modules out of
  the deployment.
- `.github/workflows/ci.yml`: the **backend** job runs ruff, then pytest against a Mongo 7
  service, then pip-audit. The **frontend** job runs npm ci, typecheck, lint, build and
  npm audit.

## Environments

- **Production:** https://bhubezi-chi.vercel.app. Every merge into `main` deploys here.
- **Preview:** each pushed branch gets a preview. Previews are behind Vercel
  Authentication. **Preview and production share one database.**
- **Variables** (set in Vercel, never in git):
  - `BHUBEZI_MONGODB_URI`: added by the Atlas integration.
  - `JWT_SECRET`: marked sensitive.
  - `ADMIN_PHONES`.
  - `SENTRY_DSN`.
  - Optional: `DB_NAME`, `TOKEN_TTL_HOURS`.
- **Monitoring:** Sentry project `bhubezi` collects API errors only, with no tracing.

## Runbook

1. **After every production deploy:** check that
   `https://bhubezi-chi.vercel.app/api/health` returns `"database":"ok"`. If it reports
   `"unavailable"`, the Mongo variable is missing or wrong.
2. **For user-flow changes,** run the journeys from `frontend/`:
   `BHUBEZI_URL=https://bhubezi-chi.vercel.app npm run e2e -- --trace off`.
3. **To run the journeys against a protected preview,** create a temporary *protection
   bypass for automation* through the Vercel API. Pass it as
   `VERCEL_AUTOMATION_BYPASS_SECRET`, wait about 75 s for it to take effect, then revoke
   it when done. Never print it or commit it.
4. **If production breaks after a merge,** say so at once. Fix forward, or revert the
   merge commit with a new PR, then check again.
5. **Leftover test accounts:** older journey runs left accounts named `E2E ...`. In
   Atlas, the filter `{ "name": { "$regex": "^E2E " } }` finds them. Deleting them is
   the owner's call.

## Vercel limits

Vercel limits shape the design: polling instead of sockets, media under 1 MB, cold
starts and a 15 s function time. The full list, with what replaces each one, is in
`AUDIT.md` §6. Read it before proposing anything that needs a long-running process.

## Ask first

Ask the owner before you change secrets or Vercel settings beyond what the task needs,
add a service or account, or do anything that costs money.
