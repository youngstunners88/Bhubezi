---
name: add-endpoint
description: Add or change a Bhubezi API endpoint the house way, in backend/bhubezi_api. It covers the request and response models, the route module, auth, `await limit_user(...)`, moderation, account-deletion cleanup and tests for success, not-allowed, not-owner and bad input. Use whenever a route is added to or changed in backend/bhubezi_api/routes/. Not for frontend-only changes, and not for data migrations (those need the owner's approval first).
---

# add-endpoint

Every Bhubezi endpoint follows one pattern (see `backend/CONTEXT.md`). The guard
`tests/test_platform.py::test_every_endpoint_is_exercised_by_a_test` fails the build
if any path in the OpenAPI schema has no test that calls it.

Example used below: `PUT /api/posts/{post_id}`, so a person can edit their own Tavern
post. Replace the names with yours.

## 0. Decide before coding

Write down, in one line each:
- **Path and method:** `/api/<area>/...` in the module for that area
  (`backend/bhubezi_api/routes/<area>.py`). Add a module only for a new area.
- **Who may call it:** signed in? Which roles? Only the owner? Verified drivers or
  legitimate marshals only? Use the helpers in `security.py`: `get_current_user`,
  `require_roles`, `is_admin`, `is_trusted_driver`, `is_legit_marshal`,
  `may_verify_drivers`.
- **Rate limit:** how many per hour per person is generous for real use.
- **Data:** which collection it reads and writes, and whether it stores personal data.
- **Points:** does it award any? Points are only awarded on the server, through
  `serializers.award_points`, with a cooldown where it can be farmed.

## 1. Models (`backend/bhubezi_api/models.py`)

Subclass `Api`: camelCase out, camelCase or snake_case in. Put every limit in `Field`.

```python
class PostEditRequest(Api):
    content: str = Field(min_length=1, max_length=MAX_POST)
```

Reuse an existing response model (here `PostOut`) when one fits.

## 2. Route (`backend/bhubezi_api/routes/<area>.py`)

```python
@router.put("/posts/{post_id}", response_model=PostOut)
async def edit_post(post_id: str, payload: PostEditRequest, request: Request,
                    user: dict = Depends(get_current_user)):           # auth: 401 without a token
    await limit_user(request, "post-edit", user["id"], max_events=30, window_seconds=3600)
    content = clean_text(payload.content, field="Post", max_length=MAX_POST)  # 422 on bad text
    await enforce_moderation(user, content)                            # links 422, explicit words suspend
    db = get_db()
    post = await db.posts.find_one({"id": post_id}, {"_id": 0})
    if post is None:
        raise HTTPException(status_code=404, detail="That post is no longer in the Tavern")
    if post["author_id"] != user["id"]:                                # not the owner: 403
        raise HTTPException(status_code=403, detail="You can only edit your own posts")
    await db.posts.update_one({"id": post_id}, {"$set": {"content": content}})
    return post_out({**post, "content": content}, user["id"])
```

Rules:
- Every endpoint that **changes data** uses `Depends(get_current_user)` and
  `await limit_user(...)` inside the handler. Use a new, unique limit name.
- Check the role or ownership **before** writing anything. Use 403 for "not allowed",
  404 for "not there", 409 for "already done" and 422 for bad input.
- Free text goes through `clean_text` and `enforce_moderation`.
- Never log or return phone numbers, passwords or raw media. Sentry gets no bodies.
- A new module must be added to the tuple in `main.py` (`for module in (...)`).
- A new collection with a lookup key gets an index in `db.ensure_indexes`.
- **Personal data:** if the endpoint stores something tied to a person, delete or
  anonymise it in `erasure.erase_user` (the only code that deletes a person), list the
  collection and field in `erasure.USER_REFERENCES`, and add the write to
  `tests/test_erasure.py::test_erase_user_leaves_nothing_in_any_collection`.
- **Media:** store photos and audio only through `media.get_media().put(...)`; never
  write bytes to MongoDB. Sensitive media uses `private=True`.
- If the app should see the data on its next poll, add it to the snapshot
  (`routes/network.py`) and to `Snapshot` in `frontend/src/lib/api.ts`.

## 3. Tests (`backend/tests/test_<area>.py`)

Use the `register`, `verified_driver` and `admin` fixtures from `tests/conftest.py`.
Write the literal path (or an f-string with the id), so the guard can find it. Cover
at least:

```python
async def test_edit_post(register):
    author, stranger = await register(), await register()
    post = (await author.post("/api/posts", {"content": "Bree is quiet"})).json()

    res = await author.put(f"/api/posts/{post['id']}", {"content": "Bree is full now"})   # success
    assert res.status_code == 200 and res.json()["content"] == "Bree is full now"

    assert (await stranger.put(f"/api/posts/{post['id']}", {"content": "mine now"})).status_code == 403  # not owner
    assert (await author.put(f"/api/posts/{post['id']}", {"content": ""})).status_code == 422            # bad input
    assert (await author.put(f"/api/posts/{post['id']}", {"content": "see www.spam.co.za"})).status_code == 422
    assert (await author.put("/api/posts/missing", {"content": "hello"})).status_code == 404


async def test_edit_post_needs_sign_in(client):                                            # not allowed
    assert (await client.put("/api/posts/any", json={"content": "hello"})).status_code == 401
```

Add a role test too (not allowed for that role → 403) when the endpoint is
role-limited. Add a rate-limit test (the last call gets 429) when the limit is low
enough to reach in a test.

## 4. Check

From `backend/`:

```bash
.venv/bin/ruff check . && .venv/bin/ruff format --check .
```

```bash
.venv/bin/pytest --noconftest -q tests/test_platform.py::test_every_endpoint_is_exercised_by_a_test
```

The guard needs no database, so it runs anywhere; it lists any untested endpoint.
The full suite needs MongoDB:
`MONGODB_URI=mongodb://127.0.0.1:27017 .venv/bin/pytest -q`. If you can't run `mongod`
locally, push and let CI run it. CI must be green before shipping.

## 5. Finish

- If the endpoint is a new rule of the domain, add one line to `backend/CONTEXT.md`.
- If the app uses it, follow `frontend/CONTEXT.md`, and run the `design-check` skill
  for any screen change.
- Ship with the `ship` skill. Run the `retro` skill if anything broke along the way.
