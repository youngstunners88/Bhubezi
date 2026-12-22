# Backend workspace

The API: FastAPI on Python 3.12, with the async pymongo driver against MongoDB. The
package is `bhubezi_api/`. `main.py` exports `app`, and Vercel loads it through
`../api/index.py`.

## Where things are

- `bhubezi_api/routes/`: one module per area. The areas are auth, verification,
  network (snapshot, rank status, fares), pings, social, comms, feedback and images.
- `models.py`: request and response models. Responses use camelCase; requests accept
  camelCase or snake_case.
- `serializers.py`: turns database documents into safe API models. It also holds the
  only code path that awards points.
- `security.py`: bcrypt, signed tokens, auth dependencies and the rate limiter.
- `db.py`: the Mongo client (one per event loop), indexes, and `reset_for_tests`.
- `config.py`: environment settings. `MONGODB_URI`, `BHUBEZI_MONGODB_URI` and
  `MONGO_URL` are all accepted; the first one set wins.
- `seed.py` and `reference_data.py`: ranks and routes, seeded with fixed-id upserts, so
  cold starts never create duplicates.
- `erasure.py`: `erase_user`, the **only** code that deletes a person, and
  `USER_REFERENCES`, every collection the app writes with its user-id fields.
  `tests/test_erasure.py` fails if a collection is missing from it or a uid survives.
- `media.py`: the media store. With `BLOB_READ_WRITE_TOKEN`, `get_media()` gives a
  `LayeredMediaStore`: writes go to `BlobMediaStore` (a private store: the API streams
  every item after its own checks), reads fall back to `LegacyMongoMedia` (the old
  `images` collection, read and delete only). Without the token uploads answer 503.
  Never write media bytes to MongoDB: `residuals.py` fails on `Binary(` or a write to
  `db.images`. Tests get a fake Blob through the autouse `blob` fixture in conftest.
  Outside Vercel, `S3_BUCKET` (with the other `S3_*` variables) selects `S3MediaStore`
  (Cloudflare R2) instead; `blob_to_s3.py` copies Blob into it once, at the move.
- `media_migration.py`: moves legacy media to Blob in small verified batches from
  `/api/health`; `MEDIA_MIGRATION` is `dry-run` (default), `copy` or `purge`.
- `identity.py`: the identity channel (recovery codes now, SMS later behind the same
  interface) and the `auth_events` audit log (hashed IP, 180-day TTL, no secrets).
- `testaccounts.py`: journey accounts marked by `X-Bhubezi-E2E`, the sweeper and the
  `stale_test_accounts` count in `/api/health`.
- `monitoring.py`: Sentry. It is off unless `SENTRY_DSN` is set, and sends no bodies,
  user details or query values.

## Rules of the domain

- **Trust:** passengers register verified; drivers and marshals register unverified.
  Admins (`ADMIN_PHONES`) and marshals with 3 vouches from verified drivers can verify
  drivers. Verified drivers vouch for marshals. Fares can be edited by verified
  drivers, legitimate marshals and admins.
- **Comms:** passengers read and write the `passengers` channel only. Drivers and
  marshals use all three channels. Alerts come only from drivers and marshals, and
  everyone can see them.
- **Points** are awarded only on the server, with cooldowns.
- **Moderation:** a post with a link gets a 422. Explicit words suspend the account for
  13 days.
- **Account deletion:** `DELETE /api/auth/me` (password required) calls
  `erasure.erase_user`. Answers they gave stay, credited to "Former member"; vouches
  keep counting but no longer name them.
- **Password reset:** `POST /api/auth/password-reset` with the recovery code. Like
  register and login it has no bearer token: the code is the proof. It answers the
  same for an unknown phone and a wrong code, and locks a phone after 5 wrong codes.

## Rules for code

- Every endpoint that changes data requires auth. Every endpoint has a test:
  `test_platform.py::test_every_endpoint_is_exercised_by_a_test` fails the build unless
  each method of each path is called with that method on that exact path. Test the
  not-allowed, not-owner and bad-input cases as well. The `add-endpoint` skill has the
  full pattern. The guard needs no database:
  `.venv/bin/pytest --noconftest tests/test_platform.py::test_every_endpoint_is_exercised_by_a_test`.
- Rate-limit writes with `await limit_user(...)`. The limiter lives in MongoDB
  (`rate_limits`, with hashed keys and a TTL). If the database is down, it falls back
  to in-memory counts.
- Pinned packages go in the root `requirements.txt`. `backend/requirements.txt` only
  includes it, because Vercel cannot read `-r` includes.
- A migration, or anything else that rewrites production data, needs the owner's
  approval first.

## Gotchas (already solved, do not undo)

- The Mongo client uses `tz_aware=True`. Without it, sign-in and suspensions crash.
- Tests set `security.BCRYPT_ROUNDS = 4`. Production keeps 12.
- FastAPI 0.166 wraps included routers lazily, so count endpoints with
  `app.openapi()["paths"]`, not `app.routes`.
- `reset_for_tests` refuses any database whose name doesn't end in `_test`.
- `testaccounts.LEGACY_CUTOFF` must be in the past when it ships: a future cutoff
  would erase live journey accounts in the middle of a run (a test guards it).
- A new collection must be added to `erasure.USER_REFERENCES` and to the list in
  `db.reset_for_tests`, or `test_erasure.py` fails.
- With the async pymongo driver, `aggregate(...)` is a coroutine: write
  `async for doc in await coll.aggregate(...)`. Housekeeping that "never raises" hides
  this, so give it a test that asserts its output appears.
- A Vercel Blob store is private or public as a whole, fixed at creation: the access
  header of every put must match the store (`BLOB_ACCESS`). Verify migrated copies
  against Blob itself (`store.primary`), never through the layered fallback, which
  would read MongoDB's original and pass every copy.

## Checks

```bash
.venv/bin/ruff check . && .venv/bin/ruff format --check .
```

```bash
MONGODB_URI=mongodb://127.0.0.1:27017 .venv/bin/pytest -q
```

```bash
.venv/bin/pip-audit -r ../requirements.txt
```

pytest needs a real MongoDB and uses the database `bhubezi_test`. CI provides one as a
Mongo 7 service. If you can't start `mongod` locally, rely on CI.

## Good work here

The endpoint has auth, a rate limit and tests, including the failure cases. ruff is
clean, and no secret or personal data reaches logs or Sentry.
