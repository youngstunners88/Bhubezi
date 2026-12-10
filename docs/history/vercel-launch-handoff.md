# Bhubezi — handoff prompt for the next session

Paste everything below the line into the new session.

---

You are taking over the job of taking Bhubezi (github.com/youngstunners88/Bhubezi) live on Vercel at pristine quality. Branch: `vercel-launch`. Repo root: `Bhubezi/` (on the original machine: `/home/kofibeatz/Work/Bhubezi`).

## The goal (agreed with the owner)

One Vercel project: the Vite frontend in `frontend/` plus the FastAPI backend in `backend/` as a Python function under `/api`, with MongoDB Atlas for data.

**Hard invariant:**
- At 375px, these screens must look the same as the original design (git commit `deff43b`, folder `app/`): onboarding, all 3 dashboards, Tavern (social feed), leaderboard and feedback hub. That design is taxi yellow, black borders with hard shadows, heavy black italic caps, and "SHO!" / "WOZA NABANGANE BAKHO".
- No feature the original app has may be lost.
- No secret may be committed.
- Auth checks must hold on every endpoint that changes data.

**Proof bar:**
- pytest covers every endpoint, including not-allowed, not-owner and bad-input cases.
- ruff, `tsc` and eslint report 0 errors; pip-audit and npm audit report 0 high or critical.
- Playwright runs the passenger, driver and marshal journeys on the live Vercel URL at mobile size.
- Lighthouse mobile scores are 90 or above for performance and accessibility.
- Before/after screenshots of the screens above show the look is unchanged.
- Anything Vercel can't do goes in a written limits list with the replacement used, and is never faked.

Ask the owner before committing, pushing or deploying to production.

## State: backend DONE (`backend/`)

- `bhubezi_api/` package; `backend/main.py` exports `app`. The app needs Python 3.12. Pinned dependencies are in `requirements.txt`, with dev tools in `requirements-dev.txt`.
- Run the tests (they need a reachable MongoDB):
  `cd backend && MONGODB_URI=<uri> .venv/bin/pytest -q`
  - The tests use the database `bhubezi_test`. `reset_for_tests` refuses any database whose name doesn't end in `_test`.
  - There are 84 tests, all passing, taking about 12 seconds.
- Lint: `.venv/bin/ruff check . && .venv/bin/ruff format --check .`
- Audit: `.venv/bin/pip-audit --path .venv/lib/python3.12/site-packages` reports no known vulnerabilities.
- `tests/test_platform.py::test_every_endpoint_is_exercised_by_a_test` fails if any endpoint has no test.
- Endpoints (31):
  - auth: register, login, me, profile-image, password, checkin
  - verification: pending-drivers, review a driver, pending-marshals, vouch for a marshal
  - network: snapshot, rank-status, route fare
  - pings: create, accept (with an optional price quote), confirm (collected), arrived (delivered safe), cancel; driver/status
  - social: posts, like, replies, post image (`?side=front|back|side` for taxi-wash photos), voice note at `/api/media/voice/{id}`
  - faqs: create, answer, verify; suggestions
  - comms: messages, reviews
  - images: avatar
- `/api/snapshot` is the one polling endpoint. It uses an ETag and returns 304 when nothing changed. Signed-out visitors get reference data only. Signed-in users also get pings, posts, faqs, suggestions, leaderboard, me, pending drivers and marshals, messages, marshals and active drivers.
- JSON fields are camelCase in responses; requests accept either camelCase or snake_case.
- Environment variables: `MONGODB_URI` (or `MONGO_URL`), `DB_NAME`, `JWT_SECRET` (32 bytes or more), `ADMIN_PHONES` (comma-separated SA numbers), `CORS_ORIGINS` (only needed for local split origins), `TOKEN_TTL_HOURS`, `VERCEL_ENV`.
  - In production, missing `JWT_SECRET` returns a clean 503 on sign-in, and the API docs are hidden.
- Trust model:
  - `ADMIN_PHONES` users, or a marshal with 3 vouches from verified drivers, can verify drivers.
  - Verified drivers can vouch for marshals.
  - Verified drivers, legitimate marshals and admins can edit fares.
- Comms channels: passengers read and write `passengers` only; drivers and marshals use all three channels. Alerts come from drivers and marshals only and are visible to everyone.
- Points are awarded only on the server, with cooldowns.
- Moderation: links get a 422; explicit words suspend the account for 13 days.

Gotchas already solved (don't undo):
- The Mongo client uses `tz_aware=True`. Without it, sign-in and suspensions crash.
- The rate limiter uses a `threading.Lock`, and the sweep runs before the queue is taken.
- Tests set `security.BCRYPT_ROUNDS = 4`; production keeps 12.
- FastAPI 0.166 wraps included routers lazily, so count endpoints with `app.openapi()["paths"]`, not `app.routes`.

## State: frontend NOT STARTED (`frontend/` = the original `app/`)

The original app keeps everything in local React state and mock data. Working tree changes already made (staged in git, not committed):
- Removed: the Caffeine frontend, `bhubezi_export/`, `deploy.zip`, `render.yaml`, the Render/Caffeine/Motoko files and the old `tests/` and `test_reports/`.
- `app/` was moved to `frontend/`.

To do:

1. **Clean up the frontend dependencies.**
   - Delete `src/components/ui/` and `src/lib/utils.ts`; no app file imports them.
   - Trim `package.json` to react, react-dom, lucide-react and leaflet, plus the build tooling and `tailwindcss-animate`.
   - Remove `kimi-plugin-inspect-react` from `vite.config.ts` and set `base: '/'`.
   - Import leaflet and its CSS from npm instead of unpkg; `RouteMap` currently uses `window.L`.
2. **Add `src/lib/api.ts`** (fetch, bearer token in localStorage, error `detail` shown to the user) and a snapshot hook that polls about every 5 seconds with If-None-Match. Map API data to the existing UI types so the components and their JSX/classes stay unchanged.
3. **Rewire `App.tsx` callbacks to the API.**
   - Make `addPoints` display-only; points come from `me.points` and `me.pointsLog` (the MONTHLY RECORD modal).
   - Call `POST /api/auth/checkin` once after sign-in, for streaks.
   - Header points come from the server.
   - The "switch" button becomes log out.
4. **Onboarding.**
   - Add phone and password to the details step, in the same style.
   - Add a "SIGN IN" path on step 1.
   - Drivers upload the selfie through `/api/auth/profile-image`, which submits them for verification.
   - Downscale photos on the client before upload (about 1024px JPEG, under 1 MB, because the Vercel body limit is 4.5 MB).
5. **Fix these bugs in the original:**
   - The marshal's `filteredMessages` is always `[]`.
   - The marshal's `handleUpdatePrice` never saves; use `PUT /api/routes/{id}/fare`.
   - The passenger ping never sends a destination; use `originRankId` or `originPoint`, plus `destinationRankId` or `customDestination`.
   - "CANCEL REQUEST" must call `/cancel`.
   - "DELIVERED SAFE" must call `/arrived`.
   - Remove the random traffic level and `walkingSpeedCongruency`. Derive traffic from recent traffic/police alerts, or remove it.
   - Remove the simulated driver movement. Use real GPS only when the driver turns tracking on, and send it as `position` in `PUT /api/driver/status`.
   - Driver alerts are sent twice (once per channel); send once.
   - Replace the mock leaderboard, marshals and "other drivers" with snapshot data.
   - Wire `VerificationQueue` (or an equivalent in the same style):
     - pending drivers, for admins and legitimate marshals;
     - pending marshals to vouch for, for verified drivers.
   - Voice notes must upload as a data URL (`voiceNote`, under 1 MB).
   - Taxi wash uses `washPhotos`.
6. **PWA.**
   - The icons referenced by `index.html` and `manifest.json` don't exist; create them from a yellow "B" on black (ImageMagick).
   - Rewrite `public/sw.js`: never cache `/api`, use network-first for navigation, cache-first for `/assets`.
   - Remove `console.log` calls.
7. **Write one `AUDIT.md` ledger** closing every finding in `MISSION_CONTROL.md` (68) and `BUG_REPORT.md`: each gets a test or a reason it no longer applies. Then delete those two files and refresh the README (it still says Flask) and `memory/PRD.md`.
8. **Set up Vercel.**
   - Add `vercel.json` with the build in `frontend/`, output `frontend/dist`, the Python function for `/api/*` (entry `backend/main.py:app`), and an SPA fallback.
   - Add security headers for static files: CSP that allows OpenStreetMap tiles, HSTS, frame-ancestors none.
   - The Vercel CLI is logged in as `youngstunners88` on the original machine.
   - Ask the owner to set `MONGODB_URI`, `JWT_SECRET` and `ADMIN_PHONES` in Vercel's settings; never paste secrets in chat or commit them.
   - Deploy a preview first.
9. **Verify:** Playwright E2E for the three roles on the preview URL, Lighthouse mobile, before/after screenshots against `git show deff43b:app/...`.

Domain notes: the Johannesburg minibus-taxi network (ranks such as Bree, Noord and Bara; Quantum minibuses; marshals run the ranks). Payment is cash only. The app must work on low data.
