# Owner decisions

Each open product or spend question gets one `## <key>` section. `ops/scripts/residuals.py`
reads this file, so keep the field names exact:

- `Status:` is `open` or `decided`. Only the owner moves a decision to `decided`. Record
  their words and the date under `Owner said:`.
- `Decision:` is one line.
- `Enforced by:` lists the tests that would fail if the decision were undone, as
  `path::test_name`, separated by commas. A decision with no test that enforces it
  stays open.
- `Ceiling:` gives the numbers that limit the choice, with source and date. Re-check
  prices on the day; they change.

The `owner-gate` skill asks the owner for decisions. The `launch-hygiene` skill puts
them into effect.

## onboarding-taxi-photos

Status: open
Question: Should the taxi front and side photos taken at driver sign-up be stored and used, or dropped?
Options: (a) store them through the media store and show them to marshals in the verification queue; (b) keep the screen, which is part of the protected design, but stop asking for photos that go nowhere. That needs the owner's approval of the design change.
Recommended: (a). Marshals verify drivers, and a photo of the taxi is evidence for that. Option (a) keeps the original screen pixel-identical; option (b) changes a protected screen.
Ceiling: each photo is under 1 MB, and the request body limit for Vercel functions is 4.5 MB, so send one photo per request.
Enforced by:

## referral-rewards

Status: open
Question: Should "+50 per sign-up" be a real, counted reward, or should the claim be removed?
Options: (a) count it: a `?ref=` sign-up gives the referrer +50 once, only after the new account is verified (drivers and marshals) or has completed its first trip (passengers), with a cap per day; (b) remove the points claim and keep sharing.
Recommended: (a) with the anti-farming rules, because the original shows the reward and no feature of the original may be lost.
Ceiling: none from outside services.
Enforced by:

## identity-channel

Status: open
Question: How does a user who forgot their password get back in, and how are phone numbers verified?
Options: (a) an SMS one-time code through a provider, rate-limited and audited, at a cost per message; (b) one-time recovery codes, shown once after sign-up and stored hashed, at no cost; (c) an admin reset by `ADMIN_PHONES`.
Recommended: (b) now, built behind an `IdentityChannel` interface so that (a) is a provider swap later. Option (b) needs no new service or spend. The owner must approve (a) because it costs money.
Ceiling: price per SMS to a South African number, from the provider's pricing page, re-checked on the day.
Enforced by:

## media-storage

Status: open
Question: Where do photos and voice notes live, now that MongoDB is the wrong place?
Options: (a) a new Vercel Blob store connected to this project (`BLOB_READ_WRITE_TOKEN`), with the API returning short-lived URLs; (b) stay in MongoDB with a size and count ceiling.
Recommended: (a).
Ceiling: the Vercel team is on the **Hobby** plan (checked 10 Dec 2026 through the Vercel API). Hobby is limited to personal, non-commercial use, and Blob has its own included quota on Hobby. Re-check both on vercel.com/pricing on the day. The Atlas cluster tier, and so its storage cap, is unknown from here; the owner can see it in Atlas. A Blob store named `baw-store` already exists in the team but is not connected to Bhubezi; never reuse another project's store.
Enforced by:

## popia-notice

Status: open
Question: Approve the wording of the in-app POPIA privacy notice and the delete-account confirmation.
Options: the draft that the launch-hygiene session writes (see that skill), shown on a new privacy screen outside the protected screens.
Recommended: approve the draft, or edit it.
Ceiling: none. Legal review is the owner's call.
Enforced by:

## test-pollution

Status: open
Question: May the leftover `E2E ...` journey accounts in production be deleted? (This deletes production data, so the owner must say yes.)
Options: (a) delete them through the same erasure code as `DELETE /api/auth/me`, then guard against new ones; (b) leave them in place and only add the guard.
Recommended: (a).
Ceiling: none.
Enforced by:
