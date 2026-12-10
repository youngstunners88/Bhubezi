"""The Tavern (posts, likes, replies, photos) and fare questions / suggestions."""

from __future__ import annotations

from conftest import PNG, PNG_DATA_URL

from bhubezi_api.seed import WELCOME_POST_ID


async def test_post_with_photo(client, register):
    person = await register()
    res = await person.post("/api/posts", {"content": "Bree is flowing", "image": PNG_DATA_URL})
    assert res.status_code == 201
    post = res.json()
    image = await client.get(post["imageUrl"])
    assert image.status_code == 200 and image.content == PNG
    assert (await client.get("/api/images/post/missing")).status_code == 404


async def test_post_validation(register):
    person = await register()
    assert (await person.post("/api/posts", {"content": "   "})).status_code == 422
    assert (await person.post("/api/posts", {"content": "x" * 501})).status_code == 422
    assert (await person.post("/api/posts", {"content": "visit www.scam.co.za"})).status_code == 422
    assert (await person.post("/api/posts", {"content": "hi", "image": "data:image/gif;base64," + "A" * 40})).status_code == 422


async def test_anonymous_post_hides_author_from_others(register):
    author = await register(name="Secret Sipho")
    reader = await register()
    post = (await author.post("/api/posts", {"content": "Marshal at Noord is rude", "isAnonymous": True})).json()
    assert post["authorName"] == "Anonymous"

    seen = next(p for p in (await reader.get("/api/snapshot")).json()["posts"] if p["id"] == post["id"])
    assert seen["authorName"] == "Anonymous" and seen["authorId"] == ""
    assert "Secret Sipho" not in str(seen)
    own = next(p for p in (await author.get("/api/snapshot")).json()["posts"] if p["id"] == post["id"])
    assert own["authorId"] == author.id  # the author can still recognise their own post


async def test_like_toggle_is_consistent_and_cannot_farm(register):
    person = await register()
    url = f"/api/posts/{WELCOME_POST_ID}/like"
    liked = (await person.post(url)).json()
    assert liked["likes"] == 1 and liked["likedByMe"] is True
    unliked = (await person.post(url)).json()
    assert unliked["likes"] == 0 and unliked["likedByMe"] is False
    for _ in range(4):
        await person.post(url)
    assert (await person.get("/api/auth/me")).json()["points"] == 1
    assert (await person.post("/api/posts/missing/like")).status_code == 404


async def test_replies(register):
    person = await register()
    res = await person.post(f"/api/posts/{WELCOME_POST_ID}/replies", {"content": "Sharp sharp!"})
    assert res.status_code == 201 and res.json()["replies"][-1]["content"] == "Sharp sharp!"
    assert (await person.post("/api/posts/missing/replies", {"content": "hi"})).status_code == 404
    assert (await person.post(f"/api/posts/{WELCOME_POST_ID}/replies", {"content": ""})).status_code == 422
    assert (await person.post(f"/api/posts/{WELCOME_POST_ID}/replies", {"content": "x" * 301})).status_code == 422


async def test_points_for_posting_have_a_cooldown(register):
    person = await register()
    for i in range(3):
        await person.post("/api/posts", {"content": f"update {i}"})
    assert (await person.get("/api/auth/me")).json()["points"] == 10


async def test_write_endpoints_need_sign_in(client):
    for url in ["/api/posts", f"/api/posts/{WELCOME_POST_ID}/like", "/api/faqs", "/api/suggestions", "/api/pings"]:
        assert (await client.post(url, json={})).status_code == 401, url


async def test_faq_flow(register, verified_driver):
    asker = await register()
    driver = await verified_driver()
    checker = await register()
    later = await register()

    faq = await asker.post("/api/faqs", {"question": "How much is Bree to Bara?", "routeId": "noord-bara"})
    assert faq.status_code == 201
    faq_id = faq.json()["id"]

    assert (await asker.post(f"/api/faqs/{faq_id}/verify")).status_code == 422  # nothing to verify yet
    assert (await asker.post(f"/api/faqs/{faq_id}/answer", {"answer": "R5"})).status_code == 403  # passengers cannot answer
    answered = await driver.post(f"/api/faqs/{faq_id}/answer", {"answer": "R22 from Bree"})
    assert answered.status_code == 200 and answered.json()["answeredBy"] == driver.user["name"]

    assert (await driver.post(f"/api/faqs/{faq_id}/verify")).status_code == 409  # not your own answer
    first = await checker.post(f"/api/faqs/{faq_id}/verify")
    assert first.status_code == 200 and first.json()["verifiedByMe"] is True
    assert (await checker.post(f"/api/faqs/{faq_id}/verify")).status_code == 409
    await later.post(f"/api/faqs/{faq_id}/verify")
    assert (await checker.get("/api/auth/me")).json()["points"] == 50  # first verifier
    assert (await later.get("/api/auth/me")).json()["points"] == 10

    # A changed answer must be verified again.
    changed = await driver.post(f"/api/faqs/{faq_id}/answer", {"answer": "R24 since Monday"})
    assert changed.json()["verifiedBy"] == []


async def test_faq_validation(register):
    asker = await register()
    assert (await asker.post("/api/faqs", {"question": "hi"})).status_code == 422
    assert (await asker.post("/api/faqs", {"question": "Which route?", "routeId": "nowhere"})).status_code == 404
    assert (await asker.post("/api/faqs/missing/verify")).status_code == 404


async def test_marshal_can_answer_and_unknown_faq_is_404(register):
    marshal = await register("marshal")
    assert (await marshal.post("/api/faqs/missing/answer", {"answer": "R20"})).status_code == 404


async def test_suggestions(register):
    person = await register()
    res = await person.post("/api/suggestions", {"content": "Add Tembisa routes", "kind": "improve"})
    assert res.status_code == 201
    await person.post("/api/suggestions", {"content": "Remove the old map", "kind": "remove"})
    assert (await person.get("/api/auth/me")).json()["points"] == 50  # once a day
    assert (await person.post("/api/suggestions", {"content": "x", "kind": "improve"})).status_code == 422
    assert (await person.post("/api/suggestions", {"content": "valid text", "kind": "delete-db"})).status_code == 422
