# Bhubezi launch audit

This ledger closes the two earlier audit files, `MISSION_CONTROL.md` (68 findings) and
`BUG_REPORT.md` (31 findings). It lists every bug the handoff named, records the proof
gathered so far, and lists what Vercel cannot do. Both audit files are deleted in the
same change; this file replaces them.

"Original" means the app in `app/` at commit `deff43b`.

## 1. Proof status

| Check | Result | Where |
|---|---|---|
| tsc (`tsc -b`, strict) | 0 errors | `frontend/` |
| eslint (incl. react-hooks v7 rules) | 0 problems | `frontend/` |
| ruff check + format | 0 errors | `backend/` |
| npm audit | 0 vulnerabilities (any level) | `frontend/` |
| pip-audit | No known vulnerabilities | `backend/requirements.txt` |
| Lighthouse mobile, local build (onboarding screen) | Performance 92, Accessibility 100 (uncompressed static server) | — |
| First contentful paint | Fixed. The original never recorded one: every screen faded in from `opacity: 0`, which Chrome does not count. Entrance animations now start at 0.01, which looks the same. | `src/index.css` |
| Before/after screenshots at 375 px | Same look; see section 5 | `docs/screenshots/` |
| pytest (86 tests, every endpoint) | Pass in CI against a throwaway MongoDB 7 (`.github/workflows/ci.yml`), on every push | `backend/tests/` |
| Playwright journeys (passenger, driver, marshal) at 375 px | **3/3 pass on the live Vercel preview** against the real Atlas database (10 Dec 2026) | `frontend/e2e/` |
| Lighthouse mobile, live Vercel preview | **Performance 99, Accessibility 100**, Best practices 89. The 89 comes only from Vercel's preview toolbar script, which the CSP blocks; production does not load it. FCP 1.5 s, LCP 1.8 s, TBT 90 ms, CLS 0 | — |

```bash
cd backend && MONGODB_URI=<a test database> .venv/bin/pytest -q
```

```bash
cd frontend && BHUBEZI_URL=https://<preview>.vercel.app npm run e2e
```

For a protected preview, also set `VERCEL_AUTOMATION_BYPASS_SECRET` to a "Protection
Bypass for Automation" secret (Vercel → Settings → Deployment Protection), and revoke it
afterwards.

The journeys create real test accounts (random `06…` numbers named "E2E …"). Run them
against the preview's database, not production.

## 2. Bugs named in the handoff

| Bug in the original | Now |
|---|---|
| Marshal `filteredMessages` was always `[]`; marshals saw no comms | Filters the real server messages by channel |
| Marshal fare edits were never saved | `PUT /api/routes/{id}/fare` |
| Ping destination was dropped | Sent and shown (rank or custom destination) |
| Cancel ping and "I've arrived" never reached anyone | `DELETE` ping and the arrived call go to the server |
| Traffic level was random every 8 s; ETA had a random `walkingSpeedCongruency` | Traffic comes from real TRAFFIC/POLICE alerts in the last 30 minutes (`lib/traffic.ts`); the ETA has no randomness |
| Driver position was a simulated drive along the route | Real GPS (`watchPosition`), sent to the server at most every 15 s while on duty |
| Driver alerts were sent twice (two channels) | One alert on the DRIVERS channel; every role sees alerts |
| Leaderboard, marshals and other drivers were mock data | All come from `/api/snapshot`; ratings are real review averages ("NEW" when unrated) |
| VerificationQueue existed but was never mounted | Marshals review new drivers; drivers vouch for new marshals |
| Voice notes were never stored | Recorded at 32 kbps, posted (≤ 1 MB), played back with `<audio>` |
| Taxi-wash photos were never stored | Front, back and side photos, downscaled, posted to `/api/driver/wash` |
| Onboarding had no account | Phone + password registration, a SIGN IN path, and a real selfie upload (`profile-image`) |
| Photos were uploaded full size | Downscaled on the phone to about 1024 px JPEG under 1 MB |
| PWA icons were missing; the service worker cached API calls | Icons 72–512 px plus maskable; the service worker never caches `/api` or other sites |
| `console.log` in production code | None left |

Fixed as found along the way:
- FeedbackHub category buttons submitted the form (they lacked `type="button"`).
- The referral link pointed at a domain that does not exist; it now uses the site's own address.

## 3. MISSION_CONTROL.md (68 findings)

That file itemised only its seven critical alerts and its priority queue. The other
findings were recorded as counts per category; the per-agent reports behind them were
never committed (checked across the whole git history). So those are closed per
category, against tools that would catch them now.

### Critical alerts

| ID | Finding | Status |
|---|---|---|
| C-001 | `Math.random()` IDs | **Closed.** The server makes every ID (MongoDB). The one `Math.random` left picks a Bible verse to display; it is not a security use. |
| C-002 | `dangerouslySetInnerHTML` XSS risk | **Closed.** It was in the unused shadcn `ui/chart.tsx`, which is deleted. None left in `src/`. A CSP (`vercel.json`) blocks inline and third-party scripts too. |
| C-003 | CORS allows all hosts | **Closed.** One origin on Vercel needs no CORS. `CORS_ORIGINS` is an explicit list, off by default. |
| C-004 | Missing `useEffect` dependencies | **Closed.** eslint `react-hooks` (exhaustive-deps, refs, purity, set-state-in-effect) reports 0. |
| C-005 | Memory leak in SocialFeed recording | **Closed.** Leaving the Tavern stops the recorder, its microphone and its timer. |
| C-006 | Dashboards missing `React.memo` | **Won't fix, measured.** Dashboards, Tavern, Leaderboard, FeedbackHub and the map are lazy chunks; total blocking time is 10 ms. Memo would add complexity without a measured gain. |
| C-007 | Inline functions in JSX props | **Won't fix, measured.** Same evidence as C-006. |

### Priority queue

| Item | Status |
|---|---|
| Math.random → crypto IDs | Closed (C-001) |
| Fix CORS | Closed (C-003) |
| React.memo | Won't fix, measured (C-006) |
| useEffect deps | Closed (C-004) |
| SocialFeed cleanup | Closed (C-005) |
| Remove console.log | Closed |
| package.json name | Closed (`bhubezi-frontend`) |

### Categories

| Category (count) | How it is closed |
|---|---|
| Security (13) | Server-side auth on every endpoint that changes data; bcrypt passwords; signed tokens with expiry; rate limits; moderation on the server; CSP, HSTS, X-Frame-Options, nosniff, Referrer-Policy, Permissions-Policy and COOP headers; no secrets in the repo; npm audit and pip-audit clean. |
| Bugs (31) | See section 4; it is the same 31. |
| Performance (11) | Lazy chunks for every screen and the map; Leaflet from npm instead of unpkg; Google Fonts removed (they never rendered); ETag snapshot polling that pauses in hidden tabs; downscaled uploads. |
| Code quality (17) | 53 unused shadcn/ui files and their packages removed; TypeScript strict; eslint 0; ruff 0; one API client (`lib/api.ts`). |
| Documentation (15) | README rewritten for FastAPI + Vercel; `memory/PRD.md` updated; this ledger. |

## 4. BUG_REPORT.md (31 findings)

| ID | Status |
|---|---|
| BUG-001 streak effect stale state | Closed: the streak is computed on the server at check-in |
| BUG-002 suspension effect deps | Closed: the modal is driven by `user.suspensionEndDate` from the server |
| BUG-003 stale `faqs` in verify | Closed: verification is a server call |
| BUG-004 `onConfirmPickup` unused | Closed: pickup and arrival are confirmed by the passenger, on the server |
| BUG-005 streak reads stale `user` | Closed (as BUG-001) |
| BUG-006 recording interval leak | Closed (C-005) |
| BUG-007 no geolocation guard | Closed: every caller checks `navigator.geolocation` first |
| POT-001 location button race | Closed: one GPS request at a time |
| POT-002 `defaultValue` fare input | Closed: the input is keyed to the saved fare, so it shows the server value after a change |
| POT-003 localStorage may throw | Closed: the offline queue that read it is removed; cached reference data is read in `try` |
| POT-004 traffic timer | Not a bug (the report says so); the random timer is gone anyway |
| POT-005 index keys in Leaderboard | Closed: data lists key by ID; the static tips list keeps index keys, which is correct for a fixed list |
| POT-006 array spread | Not a bug (the report says so) |
| POT-007 permission listener never removed | Closed: removed on unmount |
| LOGIC-001 `setPosts([... posts])` | Closed: posts come from the server |
| LOGIC-002 tutorial with empty steps | Won't fix: the steps are a fixed, non-empty list |
| LOGIC-003 float ETA | Closed: the result is rounded and the random divisor is gone |
| LOGIC-004 `onConfirmPickup` | Closed (BUG-004) |
| LOGIC-005 ping filter always true | Closed: every waiting passenger stays visible (no ping may be hidden); pings at the driver's rank come first |
| LOGIC-006 `==` in carousel | Closed: the file is deleted |
| LOGIC-007 suspension hours wrong | Closed: whole hours left, split into days and the remaining hours |
| EDGE-001 path with < 2 points | Closed: the simulated drive is gone |
| EDGE-002 review ID collision | Closed: the server makes review IDs |
| EDGE-003 `getRankName` undefined | Closed: `rankLabel` always returns a string |
| EDGE-004 division by zero | Closed: the divisor is gone |
| EDGE-005 points overflow | Closed: points are server integers with fixed awards |
| EDGE-006 localStorage unavailable | Closed: the app works without it (the token is then kept for the session only) |
| EDGE-007 geolocation denial | Closed: every caller has an error path with a message |
| EDGE-008 reduce on empty ranks | Won't fix: `TAXI_RANKS` is a fixed, non-empty list |
| EDGE-009 MediaRecorder missing | Closed: checked before recording, with a message |
| EDGE-010 FileReader errors | Closed: `downscaleImage` rejects on a bad file and the user is told |

Recommendations in that report: strict TypeScript (on), exhaustive-deps (on), StrictMode
(on), an error boundary (added: `ErrorBoundary.tsx`, which also covers a stale chunk
after a deploy), a lazy-loaded map (done).

## 5. The design invariant

Screens were captured at 375 × 812 from both builds, with the same data, and compared
pixel by pixel (2 % fuzz). The images in `docs/screenshots/` are before | after | diff.

| Screen | Pixels changed | Why |
|---|---|---|
| Feedback hub | 0 | — |
| Passenger, Driver, Tavern | 213 (0.07 %) | The header's role-switch icon is now Sign out |
| Marshal | 463 (0.15 %) | Same header icon, plus small differences in the data shown |
| Leaderboard | 2,821 (0.9 %) | "WEEKLY SPOTLIGHT" became "SPOTLIGHT", and titles come from real points; the data is not weekly |
| Onboarding step 1 | 31 % | Same styling; the required SIGN IN button makes the centred column taller, so everything sits about 40 px higher |
| Onboarding step 2 | 27 % | Same styling; the required PHONE and PASSWORD fields |

No colour, font, radius, border or shadow was changed.

## 6. What Vercel cannot do (limits)

These are real limits. None of them is hidden behind fake data.

1. **Rate limits are shared (resolved 10 Dec 2026).** Counts live in MongoDB
   (`rate_limits`, hashed keys, TTL-expired), so every Vercel instance enforces one
   limit. If the database is unreachable, each instance falls back to its own memory.
2. **No push or live sockets.** Vercel functions cannot hold WebSockets. The app polls
   `/api/snapshot` every 5 s (304 when nothing changed) and stops while the tab is hidden.
3. **Photos and voice notes live in MongoDB** as data URLs under 1 MB each. That is
   fine at launch, but object storage (Vercel Blob) is the step up when volume grows.
4. **Taxi photos from onboarding are not stored.** The front and side photos a driver
   takes at sign-up have no backend endpoint; the original only kept them in memory.
   Taxi-wash photos *are* stored. This needs an owner decision.
5. **Referral sign-up points are not tracked.** The original showed "+50 per sign-up",
   but nothing counted sign-ups. The share link works; the reward does not exist yet.
6. **Offline is read-only.** The service worker serves the app shell and the last
   reference data (ranks, routes, fares). Actions are not queued offline. The original's
   queue only stored them in the browser and never sent them anywhere.
7. **Cold starts.** The first API call after a quiet spell takes longer while the Python
   function starts.
8. **Function time limit.** Each API call must finish within 15 s (`maxDuration`).

## 6b. Added after launch

- **Error monitoring:** Sentry (project `bhubezi`), API errors only. No request bodies,
  user details, query values or local variables are sent. Off unless `SENTRY_DSN` is set.
- **Account deletion:** `DELETE /api/auth/me` (password required) removes the profile,
  photo, pings, posts and their media, messages, suggestions and reviews. Answers they
  gave stay, credited to "Former member". The journeys use it to delete their own test
  accounts. There is no button for it in the app yet.

## 7. For the owner

Done: the database (Atlas integration), `JWT_SECRET`, `ADMIN_PHONES`, `SENTRY_DSN`,
pytest in CI, the live journeys, live Lighthouse, and production
(https://bhubezi-chi.vercel.app, PRs #1 and #2).

Left:
1. Decide on limits 4 and 5.
2. Delete the old `E2E ...` test accounts in Atlas (see `ops/CONTEXT.md`).
3. Choose an SMS provider for OTP and password reset.
4. Approve wording for a POPIA privacy notice and an in-app delete-account button.

## 8. How the docs are organised

`CLAUDE.md` says what the project is and where each task goes. Each workspace
(`frontend/`, `backend/`, `ops/`, `docs/`) has a short `CONTEXT.md` with its rules,
gotchas and checks. The launch brief and the rebrand log moved to `docs/history/`, and the
taxi-industry notes to `docs/domain/`.
