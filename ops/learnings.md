# Learnings

What broke, why, and the rule that now prevents it. One dated entry per lesson, newest
first. The `retro` skill (`.claude/skills/retro/SKILL.md`) adds entries at the end of a
task; the weekly review reads them to improve the `CONTEXT.md` files, skills and tests.

Each entry says where its rule lives. A rule that only lives here is not yet a rule:
move it into the right `CONTEXT.md`, a skill, a test or a script.

Format:

```markdown
## YYYY-MM-DD: <short title>

- **Broke:** what failed, as seen.
- **Why:** the cause.
- **Rule:** what to do from now on.
- **Lives in:** the file (CONTEXT.md, skill, test or script) that enforces or states it.
- **Source:** PR, commit or run that taught it.
```

---

## 2026-12-22: Running the stack outside Vercel

Found by running the Docker stack behind Traefik with a real S3 server; unit tests alone
had passed.

### A slow first health check takes the site down on every deploy

- **Broke:** for about 30 s after a deploy every page answered 404.
- **Why:** Traefik sends no traffic to a container until its first health check passes, and
  Docker waits one whole interval (30 s) before running it.
- **Rule:** health checks set `--start-period` and `--start-interval` (1–2 s).
- **Lives in:** `ops/dokploy/web.Dockerfile`, `ops/dokploy/api.Dockerfile`.
- **Source:** the local run for the Dokploy PR.

### A missing bucket looked like a missing file

- **Broke:** an upload answered 500 when the bucket did not exist.
- **Why:** S3 answers 404 to a PUT when there is no such bucket, and every 404 was read as
  "no such item".
- **Rule:** a 404 means "no such item" only when reading or deleting; on a write it is an
  unavailable store (503).
- **Lives in:** `backend/tests/test_media_s3.py::test_a_missing_bucket_is_a_clean_503`.
- **Source:** the local run for the Dokploy PR.

## 2026-12-11: Launch hygiene (R1–R5), what broke on the way

One lesson per residual, from PRs #7, #8 and #9.

### R5: a legacy cutoff in the future would have erased live journey accounts

- **Broke:** 4 tests failed when `testaccounts.LEGACY_CUTOFF` was set to the next day.
  Accounts named like journey accounts and created *today* counted as legacy leftovers.
  In production the sweeper would have erased the journeys' own accounts mid-run.
- **Why:** the cutoff was picked as "after the guard ships" instead of a moment already
  in the past when the code is written.
- **Rule:** a cutoff that decides what gets erased must be in the past when it ships.
- **Lives in:** `backend/tests/test_testaccounts.py::test_legacy_cutoff_is_in_the_past`,
  `backend/CONTEXT.md` (Gotchas).
- **Source:** youngstunners88/Bhubezi#7.

### R4: one new line on a protected screen moved the whole screen

- **Broke:** design-check failed onboarding step 2 with 46,395 new pixels when the POPIA
  consent line was added. The column is vertically centred, so one line shifted
  every field about 20 px.
- **Why:** the line was added to the layout flow of a centred column.
- **Rule:** put an addition to a protected screen out of the layout flow (for example
  `absolute top-full`), so only its own pixels change. Accept the mask only after the
  owner has seen the diff image. With that change the diff fell to 1,856 pixels, and the
  owner approved it.
- **Lives in:** `frontend/CONTEXT.md` (Rules), `ops/design-baseline/accepted.json`.
- **Source:** youngstunners88/Bhubezi#8.

### R4: a comma in a journey's name broke the residual check

- **Broke:** `residuals.py` reported the passenger journey as a missing test. Its name
  contained commas, and `Enforced by:` lists are split on commas.
- **Why:** test names are free text, but the decisions file has a comma-separated format.
- **Rule:** journey names have no commas.
- **Lives in:** `frontend/CONTEXT.md` (Rules); `residuals.py` fails loudly when it happens.
- **Source:** youngstunners88/Bhubezi#8.

### R2: the recovery-code dialog would block every journey

- **Broke:** after sign-up, the one-time recovery-code dialog (z-index above the guide)
  covers the dashboard, so the journeys' next click lands on the dialog.
- **Why:** a new modal on a flow that the journeys drive.
- **Rule:** journeys answer the recovery-code dialog (`saveRecoveryCode`) after every
  sign-up or reset. A new modal on a journey path needs its journey step in the same PR.
- **Lives in:** `frontend/e2e/helpers.ts`, `frontend/CONTEXT.md` (Rules).
- **Source:** youngstunners88/Bhubezi#8.

### R3: a Blob store is private or public as a whole

- **Broke:** PR 1's Blob adapter put public and private blobs into one store and
  redirected browsers to public URLs. Vercel's docs say access is fixed per store at
  creation, and the owner chose a private store, so public puts would have failed after
  the switch-over.
- **Why:** the adapter was written from the SDK's per-call `access` option, before the
  store existed.
- **Rule:** set the store's access once (`BLOB_ACCESS`, default private) and send it on
  every put. Smoke-test put, get and delete against the real store before shipping. A
  private store streams through the API, so the CSP needs no Blob host.
- **Lives in:** `backend/bhubezi_api/media.py`,
  `backend/tests/test_media.py::test_the_environment_chooses_the_adapter`,
  `backend/CONTEXT.md` (Gotchas).
- **Source:** youngstunners88/Bhubezi#9.

### R3: a hidden error in housekeeping, and a verification that could not fail

- **Broke:** the migration report never appeared, because async pymongo's `aggregate`
  was not awaited and the never-raise wrapper swallowed the error. Separately, verifying
  a copy through the layered store would have read MongoDB's original whenever Blob had
  nothing, so every copy would have "verified".
- **Why:** code that must never break a request also never shows its failures. And
  "read it back" went through a fallback.
- **Rule:** give never-raise housekeeping a test that asserts its output. Verify copies
  against the target store alone, with a test where the target corrupts data.
- **Lives in:** `backend/tests/test_media_migration.py`, `backend/CONTEXT.md` (Gotchas).
- **Source:** youngstunners88/Bhubezi#9.

### R1: a loop of sign-ups hit the register rate limit

- **Broke:** the referral-cap test registered 11 people and got 429 from the register
  limit.
- **Why:** rate limits are shared in MongoDB and are only reset per test.
- **Rule:** a test that registers more people than a limit allows clears `rate_limits`
  inside its loop. It never raises or removes the limit.
- **Lives in:** `backend/tests/test_referrals.py::test_referral_rewards_are_capped_per_day`.
- **Source:** youngstunners88/Bhubezi#8.

### Ops: ruff from the repo root reformats the ops scripts

- **Broke:** `ruff format ops/scripts` from the repo root rewrote 7 files with ruff's
  default config.
- **Why:** CI lints `ops/scripts` with `backend/pyproject.toml`.
- **Rule:** lint and format the ops scripts from `backend/` with `--config pyproject.toml`.
- **Lives in:** `ops/CONTEXT.md`.
- **Source:** this session.

## 2026-12-10: AUDIT.md described the media residual wrongly

- **Broke:** the launch-hygiene brief, which followed AUDIT.md §6.3, said media sat in
  MongoDB as base64 data URLs. The code decodes uploads and stores raw `Binary` bytes in
  the `images` collection, served by cacheable GET routes. A plan built on the brief would
  have designed the wrong migration and missed that the existing URLs can simply
  redirect.
- **Why:** the limit was described from memory of the upload format, not from the
  storage code. The five residuals were also tracked only as prose in AUDIT.md §6 and §7,
  so nothing showed whether one was really open or closed.
- **Rule:** describe a limit or residual from the code that causes it, and judge it closed
  only by evidence a script can check. `ops/scripts/residuals.py` decides R1–R5 from
  code and from `docs/decisions.md` entries that must name a test that exists. CI runs it
  as a ratchet (`--max-open N`): N only ever goes down.
- **Lives in:** `ops/scripts/residuals.py`, `.github/workflows/ci.yml`, `docs/decisions.md`,
  `.claude/skills/{launch-hygiene,owner-gate,residual-check}/SKILL.md`, AUDIT.md §6.3
  (corrected).
- **Source:** this session's survey for the launch-hygiene plan.

## 2026-12-10: The endpoint guard let an untested endpoint through

- **Broke:** in the add-endpoint dry run, a new `PUT /api/posts/{post_id}` with no test
  passed `test_every_endpoint_is_exercised_by_a_test`.
- **Why:** the guard searched the test files for the path without anchoring its end and
  ignored the HTTP method. The tested `/api/posts/{id}/like` contains
  `/api/posts/{id}`, so any new method on `/api/posts/{id}` looked tested.
- **Rule:** every method of every path needs a test that calls that method on that
  exact path, for example `.put(f"/api/posts/{post['id']}"`.
- **Lives in:** `backend/tests/test_platform.py` (the guard now checks method and exact
  path), `backend/CONTEXT.md` (Rules for code), `.claude/skills/add-endpoint/SKILL.md`.
- **Source:** this session's add-endpoint dry run (Layer 3 PR).

## 2026-12-10: The Vercel launch (seed entries)

These eight lessons come from taking Bhubezi live (youngstunners88/Bhubezi#1 and #2).

### Vercel cannot read `-r` includes in requirements

- **Broke:** the first Vercel preview failed at install.
- **Why:** Vercel's Python builder reads the root `requirements.txt` and cannot parse
  `-r` includes.
- **Rule:** pinned Python packages live in the root `requirements.txt`.
  `backend/requirements.txt` only includes it, for local tools.
- **Lives in:** `backend/CONTEXT.md` (Rules for code), `CLAUDE.md` (Project basics).
- **Source:** commit 813d14c.

### The Atlas integration names the variable `BHUBEZI_MONGODB_URI`

- **Broke:** the preview's health check reported the database unavailable after the
  Atlas integration was connected.
- **Why:** the integration adds the URI as `BHUBEZI_MONGODB_URI`, not `MONGODB_URI`.
- **Rule:** `config.py` accepts `MONGODB_URI`, `BHUBEZI_MONGODB_URI` and `MONGO_URL`;
  the first one set wins. Don't rename the Vercel variable.
- **Lives in:** `backend/CONTEXT.md` (config.py), `ops/CONTEXT.md` (Variables).
- **Source:** commit ba07a5c.

### A Vercel protection bypass takes about 75 s to work

- **Broke:** a freshly created bypass did not let the journeys past Vercel
  Authentication at first.
- **Why:** a new "Protection Bypass for Automation" secret takes about 75 s to take
  effect.
- **Rule:** create the bypass, wait about 75 s (or poll until a request with it returns
  200), run, then revoke it through the Vercel API.
- **Lives in:** `ops/CONTEXT.md` (Runbook step 3).
- **Source:** commit 5d16bc2.

### Lighthouse through the sandbox needs Chrome's `--proxy-server` flag

- **Broke:** Lighthouse in a cloud session could not load the site.
- **Why:** outbound HTTPS goes through the session's proxy, and the Chrome that
  Lighthouse starts does not use it unless told to.
- **Rule:** pass the proxy to Chrome: `--chrome-flags="--headless --no-sandbox
  --proxy-server=$HTTPS_PROXY"`.
- **Lives in:** `ops/CONTEXT.md` (Runbook).
- **Source:** the launch's live Lighthouse run (AUDIT.md §1).

### Opacity-0 entrance animations cause Lighthouse NO_FCP

- **Broke:** Lighthouse reported NO_FCP (no first contentful paint) for every screen.
- **Why:** each screen faded in from `opacity: 0`, and Chrome does not count content
  revealed only by an opacity animation from 0.
- **Rule:** entrance animations start at `opacity: 0.01`. It looks the same.
- **Lives in:** `frontend/src/index.css` (comments), `frontend/CONTEXT.md` (Rules).
- **Source:** AUDIT.md §1.

### A comms tab only renders when its panel is open

- **Broke:** the driver journey could not find the comms tab.
- **Why:** the comms tabs are only in the DOM while the comms panel is open.
- **Rule:** journeys assert on buttons that are always visible (for example
  `PING JOZI NETWORK`, `START TRIP`, `UPDATE STATUS`), or open the panel first.
- **Lives in:** `frontend/CONTEXT.md` (Checks).
- **Source:** `frontend/e2e/journeys.spec.ts`.

### Drivers register with `verified=false`

- **Broke:** nothing yet; it is a trap for tests and journeys that assume a new driver
  can act at once.
- **Why:** only passengers register verified (`verified = role == "passenger"`). Drivers wait for a marshal or an admin,
  and marshals need three vouches from verified drivers.
- **Rule:** the driver journey asserts `VERIFICATION PENDING`; the marshal journey
  asserts `LEGITIMACY PENDING`. Tests that need a verified driver verify one through an
  admin first.
- **Lives in:** `backend/CONTEXT.md` (Rules of the domain), `frontend/e2e/journeys.spec.ts`.
- **Source:** `backend/bhubezi_api/routes/auth.py` (register).

### The Mongo client needs `tz_aware=True`

- **Broke:** sign-in and suspension checks crashed comparing dates.
- **Why:** without `tz_aware=True`, pymongo returns naive datetimes, which can't be
  compared with the UTC-aware `utcnow()`.
- **Rule:** keep `tz_aware=True` on the client.
- **Lives in:** `backend/CONTEXT.md` (Gotchas), `backend/bhubezi_api/db.py`.
- **Source:** the launch (PR #1).
