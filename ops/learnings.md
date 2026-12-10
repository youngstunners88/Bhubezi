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
