---
name: launch-hygiene
description: Close Bhubezi's five residual launch risks as one system rather than five tickets. The five are undecided taxi photos and referral rewards, no password reset or OTP channel, media bytes in MongoDB, no in-app account deletion or POPIA notice, and E2E accounts left in production. The system is one erasure function, one media store, one identity channel, one test-account lifecycle and a CI ratchet. USE WHEN working on any of those five, on AUDIT.md §6 items 3–5 or §7, or when asked to "clean up launch risks". NOT FOR new product features (for example the wait-time analytics Layer 3), or for decisions the owner hasn't made (run owner-gate first).
---

# launch-hygiene

Read first: `backend/CONTEXT.md`, `frontend/CONTEXT.md`, AUDIT.md §6 and §7,
docs/decisions.md, and the add-endpoint skill. Facts checked on 10 Dec 2026 are marked ✓.
Check the rest on the day.

## 0. Start

```bash
python3 ops/scripts/residuals.py --max-open 99    # baseline: all five should be OPEN
```

Then run **owner-gate** at once, before writing code. Every residual has an owner item,
so put them all in one packet: up to 4 questions per AskUserQuestion call, so two
calls. Build the parts that don't depend on the answers while waiting.

## 1. What the residuals really are (correct the premise)

- **R3 is not "data URLs in documents".** ✓ The API decodes uploads (`decode_image`
  and `decode_audio` in `security.py`) and stores raw bytes as `Binary` in the `images`
  collection. The keys are `avatar:<uid>`, `post:<pid>`, `post:<pid>:front|back|side`
  and `voice:<pid>`. They are served by `GET /api/images/avatar/{id}`,
  `/api/images/post/{id}` and `/api/media/voice/{id}`, which are cacheable and need no
  auth. The fix is still to move them to object storage, but **keep those URLs** and
  make them redirect. Then the frontend and the 375 px design don't change.
- **R4 is half done.** ✓ `DELETE /api/auth/me` exists and erases data in 10 collections,
  but nothing in `frontend/src` calls it. The journeys call it directly.
- **R5:** ✓ the journeys register as `E2E PASSENGER|DRIVER|MARSHAL` with random real-looking
  `06…` numbers, and `afterEach` deletes them. Older runs, from before that cleanup
  existed, left accounts behind. A crash before `afterEach` would still leak one.
- **The platform:** ✓ the Vercel team is on the **Hobby** plan, and the project's env
  var names are `ADMIN_PHONES, BHUBEZI_MONGODB_URI, JWT_SECRET, SENTRY_DSN` (no Blob
  token). Request bodies are capped at 4.5 MB per function call, and function time at
  15 s (`vercel.json`).

## 2. The system: five parts, one design

Build these as shared backend modules. Each residual then reduces to a small use of
them.

### 2a. `bhubezi_api/erasure.py`: one erasure path
- Move the body of `delete_account` into `async def erase_user(db, media, uid)`. That
  function is the **only** code that deletes a person. The users of it are
  `DELETE /api/auth/me`, the test-account sweeper (2d) and any admin removal.
- Keep a registry, `USER_REFERENCES = {collection: [fields]}`. **Permanent guard:**
  a pytest test seeds a user with data in every collection the app writes, calls
  `erase_user`, then scans every collection for the uid. It also fails when someone
  adds a collection the registry doesn't list (compare with `db.list_collection_names()`
  after a full journey of writes). This stops erasure drifting as features are added.
- Media deletion goes through `media.delete(keys)`, so object storage is cleaned too.

### 2b. `bhubezi_api/media.py`: one media store
- Write a `MediaStore` protocol with `put(key, data, content_type)`,
  `url(key, ttl_s) -> str`, `delete(keys)` and `public: bool`, plus three adapters:
  - `MongoMediaStore`: today's behaviour, used by tests and as a fallback while R3 is
    unapproved;
  - `BlobMediaStore`: Vercel Blob through its REST API, using `BLOB_READ_WRITE_TOKEN`
    from the env, never logged. Check the API, and whether private stores with
    signed URLs exist, in the Vercel docs on the day. Prefer the standard library
    or a pinned dependency that passes pip-audit;
  - `FakeMediaStore`: for tests, records every put and delete.
- Choose the adapter from the env (`BLOB_READ_WRITE_TOKEN` present means Blob).
- The existing GET routes `302` to `media.url(key, ttl)`. **Sensitive media must stay
  private:** that covers selfies, verification photos and taxi photos. Those routes
  check auth (the owner, a marshal with verification rights, or an admin) and then
  redirect to a short-lived signed URL. If Blob can't sign, stream those bytes through
  the API, which counts against function bandwidth. Record that ceiling, and never
  make them public.
- ✓ **CSP gotcha:** `vercel.json` allows `img-src 'self' data: blob:` plus map tiles, and
  `media-src 'self' blob: data:`. A redirect to `*.blob.vercel-storage.com` is blocked
  until you add that exact host to `img-src` and `media-src`. The journeys and
  design-check won't catch this, because design-check mocks the API. Add an e2e
  assertion that a posted photo's `naturalWidth > 0`.
- **Migration** rewrites production data, so it needs the owner's yes. The script
  `ops/scripts/migrate_media.py` is idempotent with `--dry-run` as the default. It
  copies each `images` doc to Blob, verifies size and sha256, records `migrated_at`,
  and only deletes the Mongo bytes in a second, separate `--purge` run. Without DB
  credentials in the session, run it as an admin-only endpoint that processes N docs
  per call (15 s limit), or ask the owner to run it.
- **Permanent guard:** residuals.py R3 fails on any `Binary(` or `db.images` write.

### 2c. `bhubezi_api/identity.py`: one identity channel
- Write an `IdentityChannel` protocol with `issue(user, purpose)` and
  `verify(user, purpose, secret)`, plus adapters `RecoveryCodeChannel` (no cost) and
  `SmsOtpChannel` (only if the owner approves a provider and spend).
- Routes: `POST /api/auth/password-reset` takes `{phone, secret, new_password}`. It is
  rate-limited per IP **and** per phone (`limit_user`), and locks out after 5
  failures in 1 h. It sets `password_changed_at`, which signs out every session, and
  issues a fresh code. Answer "invalid phone or code" for both an unknown phone and a
  wrong code, so the reply doesn't reveal whether a phone is registered.
- **Audit:** each issue, verify, success and failure writes to `auth_events` with the
  user id, event, hashed IP and time, and a TTL index of 180 days. It never stores the
  code, OTP or phone in clear.
- Recovery codes: 12 characters in a Crockford base32 alphabet, shown **once**, stored
  as a bcrypt hash. New users see theirs right after onboarding, on a new step after
  the protected screens. Existing users get a one-time prompt after sign-in. Keep
  `has_recovery_code: true` in design-check's `me` fixture, so the prompt never
  appears in the protected dashboards.
- SMS later only needs the adapter plus a provider key through `request_credential`.
  The routes and audit stay the same.

### 2d. Test-account lifecycle
- The journeys add the header `X-Bhubezi-E2E: <E2E_SECRET>` with
  `page.setExtraHTTPHeaders`. On register, the API compares it with `E2E_SECRET` from
  the env using `hmac.compare_digest`. On a match it sets `is_test: true` and
  `test_expires_at: now + 2 h`. No header, or a wrong one, means a normal account,
  so a real person can never be marked as a test account.
- The sweeper `erase_expired_test_users()` runs `erase_user` for each expired test
  user. It runs lazily, at most once every 10 min, from `register` and from the
  `prod-check` path, and cheaply thanks to an index on `test_expires_at`. Optionally it
  also runs from a daily Vercel cron; check the Hobby cron limit first.
- **One-time legacy cleanup** needs the owner's yes. The sweeper also erases users
  whose `name` matches `^E2E (PASSENGER|DRIVER|MARSHAL)$` exactly **and**
  `created_at < <date the guard shipped>`. The rule is date-bounded in code, runs
  without DB credentials, and has a test.
- **Permanent guard:** `/api/health` adds `"stale_test_accounts": <count past
  expiry>`, and prod-check fails when it is above 0. A pytest test proves an
  unmarked registration is never swept. `E2E_SECRET` is a new Vercel env var: ask the
  owner, then use `request_credential` or ask them to add it. Never put it in git.

### 2e. CI ratchet
Add `python3 ../ops/scripts/residuals.py --max-open <N>` to the backend CI job. Lower N
with each closure and never raise it (see the residual-check skill).

## 3. Product surfaces (R1 and R4), after the owner's answers

- **Taxi photos (default option a):** `PUT /api/auth/vehicle-photo` takes
  `{side: front|side, image}`, one photo per request because of the 4.5 MB limit. They
  go into the **private** media store, and the verification queue shows them to
  marshals with rights. The onboarding screen stays pixel-identical. It just stops
  discarding the photos.
- **Referral (default option a):** `?ref=<uid>` is carried into `register` as
  `referred_by`, and the backend checks the referrer exists and isn't the user
  themself. Award +50 once per referred account, on a qualifying event (driver or
  marshal verified, or a passenger's first confirmed trip), with an idempotency key
  `referral:<new_uid>` and a cap of 10 per referrer per day. Tests cover self-referral,
  duplicates, the cap and an unverified account getting nothing.
  - If the owner chooses "remove", the test asserts that no rendered text claims points
    per sign-up.
- **Account & privacy screen (R4):** a new screen opens from a surface design-check
  doesn't capture. ✓ The stats modal (`setShowStatsModal` in `App.tsx`) is a candidate.
  It contains the POPIA notice, the password-reset code and **Delete my account**: a
  password field and a typed confirmation ("DELETE"), which calls
  `api('/api/auth/me', { method: 'DELETE', body })`, then signs out and shows the
  notice that it is done.
  - Add `'DELETE'` to `RequestOptions.method` in `frontend/src/lib/api.ts`.
  - Change the journeys' `afterEach` to delete **through the UI** in at least one
    journey. Keep the API fallback for the others.
- **POPIA notice draft** for the owner's approval: who processes the data (the owner's
  entity), what is collected (name, age, gender, phone, photo, trip pings, posts),
  why, how long it is kept, who sees it, the rights to access, correct and delete (in
  the app), and the Information Regulator complaint route.
  - **Wall to raise, not route around:** POPIA s18 expects notice when the data is
    collected, which is onboarding step 2, a protected screen. Show the owner a
    one-line consent link option **with design-check's diff image**. If they approve,
    run `design_check.py --accept --only onboarding-2` and record the reason in
    `ops/design-baseline/accepted.json`. Never accept a mask without that approval.

## 4. PRs (tightly coupled, each shipped with `ship`)

1. **Platform:** erasure, the media store (Mongo adapter active), the identity channel
   (recovery codes), the test-account lifecycle, the health field, the residuals CI
   ratchet, and all the tests. No visible change: design-check passes unchanged.
2. **Surfaces:** the account & privacy screen, deletion through the UI, recovery-code
   screens, referral, taxi photos, and the updated journeys. Run design-check, and
   `--accept` only what the owner approved.
3. **Switch-over (after the R3 yes):** connect a **new** Blob store to the project
   (never reuse `baw-store`), update the CSP, migrate and purge. Run prod-check after
   each step.

Before each ship: ruff and pytest (CI), the typecheck, eslint, the build, design-check,
residuals.py at the PR's N, and prod-check after the merge. Pytest count only goes up
from 92.

## 5. Stop conditions

Stop and report the exact number, without building a workaround, if:
- the Hobby plan bars the use, or a Blob or cron quota is below the projected use;
- an SMS price is unapproved;
- the owner rejects a change to a protected screen that compliance needs.

Then set that decision to "not now", with a test that the product doesn't claim the
missing capability (owner-gate §4).

## 6. Finish

Run `retro`: one dated group in `ops/learnings.md` with a lesson per residual, and the
rule placed in the right CONTEXT.md. Update AUDIT.md §6 and §7, remove the closed
items, and add a short section proving the closure (residuals.py output, PR links,
prod-check). Update the README structure and the CLAUDE.md routing row if files moved.
