# Bhubezi

Bhubezi is a mobile web app (PWA) for Johannesburg's minibus-taxi network. Passengers
ping a taxi, drivers pick them up, and marshals run the ranks. Live at
https://bhubezi-chi.vercel.app.

This file says what the project is and where to go for each task. Each workspace has its
own `CONTEXT.md`. Read only the one your task needs.

## Tech stack

- Frontend: React 19, TypeScript (strict), Vite 7, Tailwind 3, Leaflet. It is a PWA.
- Backend: FastAPI on Python 3.12, with the async pymongo driver.
- Database: MongoDB Atlas, connected through Vercel's Atlas integration.
- Deploy: one Vercel project. The app is served as static files and the API runs as a
  Python function at `/api`. CI runs in GitHub Actions and errors go to Sentry.

## Workspaces

- `frontend/`: the app's screens, API client, service worker and end-to-end journeys.
- `backend/`: the API's routes, models, auth, rate limits and pytest suite.
- `ops/`: deploying, CI, the environment, monitoring and checks against production. The
  files it covers are `vercel.json`, `api/`, `.github/` and the root `requirements.txt`.
- `docs/`: product, domain and history docs, and design screenshots.

## Routing

| Task | Go to | Read | Skills |
|------|-------|------|--------|
| Change a screen, style or client behaviour | `frontend/` | `frontend/CONTEXT.md` | `design-check`, `/run`, `design:accessibility-review` |
| Add or change an API endpoint or data rule | `backend/` | `backend/CONTEXT.md` | `add-endpoint`, `/security-review` |
| A feature that spans app and API | `backend/` first, then `frontend/` | both `CONTEXT.md` files | `add-endpoint`, `design-check`, `/code-review` |
| Ship a finished PR to production | `ops/` | `ops/CONTEXT.md` | `ship` |
| Is production healthy? Deploy, CI, env vars, monitoring | `ops/` | `ops/CONTEXT.md` | `prod-check` |
| Finish a task: record what broke and the rule that prevents it | `ops/learnings.md` | the `CONTEXT.md` the rule belongs in | `retro` |
| Close a residual launch risk (photos, referral, reset, media, deletion, test accounts) | `backend/`, then `frontend/` | `docs/decisions.md`, both `CONTEXT.md` files | `launch-hygiene`, `owner-gate`, `residual-check` |
| An "Ask first" item or a cost or plan ceiling | `docs/decisions.md` | — | `owner-gate` |
| Understand the product or the taxi world | `docs/` | `docs/CONTEXT.md` | — |
| Record a fix, proof or limit | `AUDIT.md` | `docs/CONTEXT.md` | — |

Project skills (`ship`, `prod-check`, `design-check`, `add-endpoint`, `retro`, `launch-hygiene`,
`owner-gate`, `residual-check`) live in
`.claude/skills/<name>/SKILL.md`. The scripts they run are in `ops/scripts/` and also
work without Claude (`add-endpoint` is a code pattern, with no script). Other skills
are used only if the session offers them.

## Never break these

- At 375 px, the onboarding, all three dashboards, the Tavern, the leaderboard and the
  feedback hub must keep the original design (folder `app/` at commit `deff43b`).
- No feature of the original app may be lost.
- Every endpoint that changes data checks auth, and every endpoint has a test.
- No secret goes into git. Secrets live in Vercel's environment settings.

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

## Naming conventions

- React components: `PascalCase.tsx` in `frontend/src/components/`. A screen made of
  several files gets its own folder, for example `Onboarding/`.
- Hooks: `useThing.ts` in `frontend/src/hooks/`. Helpers: `lowercase.ts` in
  `frontend/src/lib/`.
- API routes: one module per area in `backend/bhubezi_api/routes/`, served at
  `/api/<area>/...`.
- Tests: `backend/tests/test_<area>.py`, and `frontend/e2e/<name>.spec.ts`.
- Docs: each workspace has a `CONTEXT.md`. Other docs use `kebab-case.md` in `docs/`.
  The root keeps only `README.md`, `CLAUDE.md` and `AUDIT.md`.
- Branches: `claude/<topic>`. Commit subjects describe the change in the imperative.

## Keeping these files current

The `CONTEXT.md` files are working notes. When a task teaches you something the next
session needs, such as a gotcha, a new rule or a moved file, add it to the right
`CONTEXT.md` in the same PR. At the end of a task, run the `retro` skill: it records
what broke, why and the rule in `ops/learnings.md`. Keep each one to about a page. When a workspace or a kind
of task is added, add a row to the routing table above.
