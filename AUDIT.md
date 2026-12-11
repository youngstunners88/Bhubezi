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
| pytest (92 tests, every method of every endpoint) | Pass in CI against a throwaway MongoDB 7 (`.github/workflows/ci.yml`), on every push | `backend/tests/` |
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
Since 10 Dec 2026 `python3 ops/scripts/design_check.py` (the `design-check` skill) does
this on demand. It reproduces every count below, and the marshal screen now matches
at 213 pixels. Any difference outside the accepted masks in `ops/design-baseline/` fails it.

| Screen | Pixels changed | Why |
|---|---|---|
| Feedback hub | 0 | — |
| Passenger, Driver, Tavern | 213 (0.07 %) | The header's role-switch icon is now Sign out |
| Marshal | 213 (0.07 %) | Same header icon (463 in the first comparison, which also had small differences in the data shown) |
| Leaderboard | 2,821 (0.9 %) | "WEEKLY SPOTLIGHT" became "SPOTLIGHT", and titles come from real points; the data is not weekly |
| Onboarding step 1 | 31 % | Same styling; the required SIGN IN button makes the centred column taller, so everything sits about 40 px higher |
| Onboarding step 2 | 28 % | Same styling; the required PHONE and PASSWORD fields, and (11 Dec 2026, owner approved with the diff image) the POPIA consent line under NEXT: 1,856 pixels, out of the layout flow so the form does not move |

No colour, font, radius, border or shadow was changed.

## 6. What Vercel cannot do (limits)

These are real limits. None of them is hidden behind fake data.

1. **Rate limits are shared (resolved 10 Dec 2026).** Counts live in MongoDB
   (`rate_limits`, hashed keys, TTL-expired), so every Vercel instance enforces one
   limit. If the database is unreachable, each instance falls back to its own memory.
2. **No push or live sockets.** Vercel functions cannot hold WebSockets. The app polls
   `/api/snapshot` every 5 s (304 when nothing changed) and stops while the tab is hidden.
3. **Photos and voice notes live in a private Vercel Blob store (since 11 Dec 2026).**
   Uploads arrive as data URLs under 1 MB and go to `bhubezi-media`; the API streams them
   from the same URLs as before, cached a day by browsers and an hour by Vercel's CDN.
   Older media is read from MongoDB until `migrate_media.py` has copied it. Hobby
   includes 1 GB, 2,000 uploads and 10,000 reads a month; past that Blob pauses for 30 days
   (uploads and uncached views answer 503) and nothing is charged.
4. **Taxi photos from onboarding are stored privately (decided 10 Dec 2026).** The
   front and side photos go to `PUT /api/auth/vehicle-photo`, one per request, as
   private media. Only the driver and people who may verify drivers can load them, at
   `GET /api/verification/drivers/{id}/vehicle-photo/{side}`; the Security Queue shows them.
5. **Referral points are counted, with limits (decided 10 Dec 2026).** A `?ref=` link is
   kept until sign-up. The referrer gets +50 once the newcomer qualifies (a confirmed
   ride, an approved driver, or a marshal with three vouches), at most 10 per 24 hours,
   never for referring themselves. `backend/bhubezi_api/referrals.py`.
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
  accounts. Since 11 Dec 2026 it is in the app (points → Account & privacy → Delete my
  account) and goes through `erasure.erase_user`, which clears every collection in
  `USER_REFERENCES`; the passenger journey deletes its account that way.
- **Privacy notice (POPIA):** the owner-approved notice is in Account & privacy and
  linked from onboarding step 2.
- **Password reset:** a recovery code is shown once at sign-up (and on request);
  "Forgot password?" on the sign-in screen sets a new password with it. No SMS.

## 7. For the owner

Done: the database (Atlas integration), `JWT_SECRET`, `ADMIN_PHONES`, `SENTRY_DSN`,
pytest in CI, the live journeys, live Lighthouse, and production
(https://bhubezi-chi.vercel.app, PRs #1 and #2).

The five residual launch risks (R1–R5) were closed on 10–11 Dec 2026, in PRs
youngstunners88/Bhubezi#7, #8 and #9, with the owner's decisions recorded in
`docs/decisions.md`. `ops/scripts/residuals.py` checks each one from the code and from a
named test, and CI fails if any reopens.

Still open for the owner:
1. **Legacy media: nothing to purge.** The dry run after the switch-over found 0 items
   in MongoDB's `images`: the only stored media belonged to old journey accounts, which
   the test-account sweeper erased. If any ever appear, copying is verified item by item,
   and deleting MongoDB originals (`migrate_media.py --mode purge --yes`) still waits for
   your confirmation.
2. **SMS** stays off. Recovery codes replace it until you approve a provider and the
   spend (Twilio listed US$0.1355 per SMS to a South African mobile on 10 Dec 2026).
3. **Hobby limits:** Blob includes 1 GB, 2,000 uploads and 10,000 uncached reads a month.
   Past that, Blob pauses for 30 days at no charge, and uploads answer 503. Hobby is for
   personal, non-commercial use.

## 7b. Launch hygiene closed (11 Dec 2026)

`python3 ops/scripts/residuals.py` on `main` at 1796af5, after PRs
youngstunners88/Bhubezi#7, #8 and #9 shipped:

```text
CLOSED  R1  Undecided product surfaces (onboarding taxi photos, referral rewards)
          + onboarding-taxi-photos: (a) Store the taxi front and side photos privately and show them to marshals with verification rights. (enforced by backend/tests/test_vehicle_photos.py::test_taxi_photos_are_stored_privately_and_shown_to_verifiers, backend/tests/test_vehicle_photos.py::test_taxi_photos_are_hidden_from_everyone_else, backend/tests/test_vehicle_photos.py::test_only_drivers_upload_taxi_photos_and_bad_input_is_refused)
          + referral-rewards: (a) Count +50 per referred account once it qualifies (driver/marshal verified, or a passenger's first confirmed trip), capped at 10 per referrer per day, no self-referral. (enforced by backend/tests/test_referrals.py::test_a_passenger_referral_pays_once_on_the_first_confirmed_trip, backend/tests/test_referrals.py::test_a_driver_referral_pays_only_when_verified, backend/tests/test_referrals.py::test_unknown_or_malformed_referrers_are_ignored, backend/tests/test_referrals.py::test_referral_rewards_are_capped_per_day)
CLOSED  R2  Identity channel (password reset / OTP)
          + identity-channel: (b) One-time recovery codes now, behind an IdentityChannel interface so SMS is a provider swap later. No SMS spend approved. (enforced by backend/tests/test_identity.py::test_password_reset_with_the_recovery_code, backend/tests/test_identity.py::test_reset_does_not_reveal_whether_a_phone_is_registered, backend/tests/test_identity.py::test_reset_locks_a_phone_after_five_wrong_codes, backend/tests/test_identity.py::test_auth_events_record_without_secrets)
CLOSED  R3  Media stored in MongoDB
          + no media bytes written to MongoDB
          + media-storage: (a) A new private-by-default Vercel Blob store connected to Bhubezi; old URLs keep working as redirects; purging Mongo copies is a separate confirmed step. (enforced by backend/tests/test_media.py::test_media_bytes_never_go_to_mongodb, backend/tests/test_media.py::test_the_environment_chooses_the_adapter, backend/tests/test_media.py::test_legacy_media_is_still_served_until_migrated, backend/tests/test_media_migration.py::test_the_migration_is_a_dry_run_by_default, backend/tests/test_media_migration.py::test_a_copy_that_does_not_verify_is_never_recorded_or_purged, backend/tests/test_media_migration.py::test_purge_is_a_separate_mode_and_deletes_only_verified_copies)
CLOSED  R4  Compliance (in-app account deletion, POPIA notice)
          + popia-notice: Approve the drafted POPIA notice and delete-account wording, shown on an Account & privacy screen; a one-line consent link at onboarding step 2 only after the owner sees the design diff. (enforced by backend/tests/test_erasure.py::test_delete_account_uses_the_erasure_path, backend/tests/test_erasure.py::test_erase_user_leaves_nothing_in_any_collection, frontend/e2e/journeys.spec.ts::passenger: register and ping a taxi then reset the password and delete the account in the app)
CLOSED  R5  Test pollution in production
          + test-pollution: (a) Erase legacy `E2E PASSENGER|DRIVER|MARSHAL` accounts created before the guard shipped through erase_user, and mark new journey accounts as test accounts (E2E_SECRET) that expire after 2 h. (enforced by backend/tests/test_testaccounts.py::test_sweeper_erases_expired_test_accounts_but_never_unmarked_ones, backend/tests/test_testaccounts.py::test_legacy_journey_leftovers_are_erased_only_before_the_cutoff, backend/tests/test_testaccounts.py::test_health_reports_stale_test_accounts, backend/tests/test_erasure.py::test_erase_user_leaves_nothing_in_any_collection)

0 of 5 residuals open (allowed: 0)
```

The same day, production passed prod-check (health `"database":"ok"`,
`stale_test_accounts` 0, `media_migration` with 0 legacy items; 3 of 3 journeys,
including resetting a password with the recovery code and deleting an account in the
app; no new Sentry issues). design-check passed 8 of 8 screens, with the owner-approved
POPIA mask on onboarding step 2. CI runs `residuals.py` with no allowance, so any
residual that reopens fails the build.

## 8. How the docs are organised

`CLAUDE.md` says what the project is and where each task goes. Each workspace
(`frontend/`, `backend/`, `ops/`, `docs/`) has a short `CONTEXT.md` with its rules,
gotchas and checks. The project skills and the learning loop are in §9. The launch brief and the rebrand log moved to `docs/history/`, and the
taxi-industry notes to `docs/domain/`.

## 9. Layer 3: project skills and the learning loop (10 Dec 2026)

Layer 1 is `CLAUDE.md` and Layer 2 is a `CONTEXT.md` per workspace. Layer 3 adds skills
that carry out the routine work, and a loop that feeds results back into the context
and the tests. Each skill is `.claude/skills/<name>/SKILL.md`. Its script in
`ops/scripts/` is standard-library Python that also works without Claude, and reads
tokens only from the environment.

| Part | What it does | How it was proved |
|---|---|---|
| `ship` (`ship.py`) | The standing rule: waits for CI and the Vercel preview, stops on anything red or pending, merges at the judged SHA, waits until production serves it, then runs the production checks | It judged a real failed commit (555cb1f, Vercel failure) red and f004dcd green, refused the merged PR #3, then shipped its own PR (the one that added it) |
| `prod-check` (`prod_check.py`) | Health, the three journeys (they delete their accounts) and new Sentry issues for the release production serves | Against production at ef1d366: health ok, journeys 3/3, 0 new Sentry issues. Pointed at release 3.0.0 it failed and listed BHUBEZI-1; with no token it failed rather than passing |
| `design-check` (`design_check.py`, `design-capture.mjs`) | The eight protected screens of both builds at 375×812 with the same data, fixed clock and no network; fails on any pixel outside the accepted masks | 8/8 pass against a fresh build, with the §5 counts reproduced. Changing the header to `bg-yellow-300` failed passenger and tavern (22,272 new pixels) and passed onboarding |
| `add-endpoint` | Model, route, auth, `await limit_user(...)`, moderation, account-deletion cleanup, and tests for success, not-allowed, not-owner and bad input | Dry run in a throwaway worktree with `PUT /api/posts/{post_id}` (not committed). Lint was clean and the tests were collected. It also found a gap, below |
| `retro` (`signals.py`) | Records what broke, why and the rule: the rule goes in a test, skill or `CONTEXT.md`, and a dated entry goes in `ops/learnings.md` | Used on the gap below. `signals.py --pr 1` found the launch's failed Vercel build; `--days 7` lists the week's CI, comments, Sentry issues and learnings |
| `ops/learnings.md` | The lessons log, seeded with eight launch lessons | Each entry names where its rule now lives |
| Session-start hook (`.claude/hooks/session-start.sh`) | Installs the backend venv and runs `npm ci` in `frontend/`, only when their manifests change; it never starts MongoDB | First run 15 s; second run skipped both (0.01 s); touching each manifest re-ran only its install |
| CI | Lints `ops/scripts/` with the backend's ruff rules | The backend job |

**Gap found and closed.** `test_every_endpoint_is_exercised_by_a_test` passed for the
untested dry-run endpoint, because it matched paths as prefixes and ignored methods
(`/api/posts/{id}/like` "covered" `PUT /api/posts/{id}`). It now requires a call with
the same method on the exact path. All 32 operations pass the stricter check, and the
untested endpoint failed it.

**Weekly review (approved by the owner, 10 Dec 2026):** a scheduled task, "Bhubezi
weekly review", runs every Monday at 06:43 Johannesburg time in a fresh cloud session.
It runs `signals.py --days 7` and `prod_check.py`, records lessons with the `retro`
skill and, if something is actionable, opens a PR that improves a test, a skill or a
`CONTEXT.md`, then ships it with `ship`. It never touches an ask-first item without
asking. It reads Sentry through `$SENTRY_TOKEN` in the environment, not a connector.
Product-level learning (wait times, busy-rank alerts, fare checks) waits on an owner
decision.
