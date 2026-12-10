# Working on Bhubezi

## Standing rule from the owner: commit, push and ship when clear

The owner has approved this permanently: when a piece of work is finished, take it all
the way to production without asking first.

1. **Commit** on the session's working branch (never directly on `main`).
2. **Push** the branch and open a pull request into `main`, or update the open one.
3. **Merge when clear.** Clear means all of these hold on the PR's current head:
   - CI (`.github/workflows/ci.yml`) is green: ruff, pytest, pip-audit, typecheck,
     eslint, build and npm audit;
   - the Vercel preview deployed successfully;
   - there is no merge conflict, and no review is requesting changes.
4. **Ship.** Merging into `main` makes Vercel deploy to production. Then verify:
   - `https://bhubezi-chi.vercel.app/api/health` returns `"database":"ok"`;
   - for changes to user flows, run the journeys against production (they delete the
     accounts they create): `cd frontend && BHUBEZI_URL=https://bhubezi-chi.vercel.app npm run e2e`.
5. Report what shipped, with the PR link and the production check.

**Not clear means stop and ask.** Never make it clear by skipping, disabling or
weakening a test or check, force-pushing, or merging over a failing or pending check.
If production fails its check after a merge, say so at once and fix it, or revert it.

Ask first, even under this rule:
- anything that deletes or rewrites production data (migrations included);
- changes to secrets or Vercel settings beyond what the task needs;
- anything that costs money or adds a new service or account.

## Project basics

- The app (React + Vite) is in `frontend/`; the API (FastAPI) is in `backend/`;
  `api/index.py` is the Vercel entry point; `vercel.json` holds routing and headers.
- Pinned Python packages are in the root `requirements.txt`, which is where Vercel reads them.
- At 375 px, screens must keep the original design (`app/` at commit `deff43b`).
- Never commit secrets. They live in Vercel's environment settings.
- `AUDIT.md` is the ledger of fixes, proof and Vercel limits. Keep it current.
