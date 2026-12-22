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

Status: decided
Decision: (a) Store the taxi front and side photos privately and show them to marshals with verification rights.
Owner said: Chose "Store, show marshals (Recommended)" (10 Dec 2026).
Question: Should the taxi front and side photos taken at driver sign-up be stored and used, or dropped?
Options: (a) store them through the media store and show them to marshals in the verification queue; (b) keep the screen, which is part of the protected design, but stop asking for photos that go nowhere. That needs the owner's approval of the design change.
Recommended: (a). Marshals verify drivers, and a photo of the taxi is evidence for that. Option (a) keeps the original screen pixel-identical; option (b) changes a protected screen.
Ceiling: each photo is under 1 MB, and the request body limit for Vercel functions is 4.5 MB, so send one photo per request.
Enforced by: backend/tests/test_vehicle_photos.py::test_taxi_photos_are_stored_privately_and_shown_to_verifiers, backend/tests/test_vehicle_photos.py::test_taxi_photos_are_hidden_from_everyone_else, backend/tests/test_vehicle_photos.py::test_only_drivers_upload_taxi_photos_and_bad_input_is_refused

## referral-rewards

Status: decided
Decision: (a) Count +50 per referred account once it qualifies (driver/marshal verified, or a passenger's first confirmed trip), capped at 10 per referrer per day, no self-referral.
Owner said: Chose "Count it, with limits (Recommended)" (10 Dec 2026).
Question: Should "+50 per sign-up" be a real, counted reward, or should the claim be removed?
Options: (a) count it: a `?ref=` sign-up gives the referrer +50 once, only after the new account is verified (drivers and marshals) or has completed its first trip (passengers), with a cap per day; (b) remove the points claim and keep sharing.
Recommended: (a) with the anti-farming rules, because the original shows the reward and no feature of the original may be lost.
Ceiling: none from outside services.
Enforced by: backend/tests/test_referrals.py::test_a_passenger_referral_pays_once_on_the_first_confirmed_trip, backend/tests/test_referrals.py::test_a_driver_referral_pays_only_when_verified, backend/tests/test_referrals.py::test_unknown_or_malformed_referrers_are_ignored, backend/tests/test_referrals.py::test_referral_rewards_are_capped_per_day

## identity-channel

Status: decided
Decision: (b) One-time recovery codes now, behind an IdentityChannel interface so SMS is a provider swap later. No SMS spend approved.
Owner said: Chose "Recovery codes now (Recommended)" (10 Dec 2026).
Question: How does a user who forgot their password get back in, and how are phone numbers verified?
Options: (a) an SMS one-time code through a provider, rate-limited and audited, at a cost per message; (b) one-time recovery codes, shown once after sign-up and stored hashed, at no cost; (c) an admin reset by `ADMIN_PHONES`.
Recommended: (b) now, built behind an `IdentityChannel` interface so that (a) is a provider swap later. Option (b) needs no new service or spend. The owner must approve (a) because it costs money.
Ceiling: price per SMS to a South African number, from the provider's pricing page, re-checked on the day. On 10 Dec 2026 Twilio's list price to a South African mobile was US$0.1355 per outbound SMS (twilio.com/sms/pricing/za); third-party guides quoted US$0.076 to US$0.109. Not approved: SMS stays off until the owner approves a provider and spend.
Enforced by: backend/tests/test_identity.py::test_password_reset_with_the_recovery_code, backend/tests/test_identity.py::test_reset_does_not_reveal_whether_a_phone_is_registered, backend/tests/test_identity.py::test_reset_locks_a_phone_after_five_wrong_codes, backend/tests/test_identity.py::test_auth_events_record_without_secrets

## media-storage

Status: decided
Decision: (a) A new private-by-default Vercel Blob store connected to Bhubezi; old URLs keep working as redirects; purging Mongo copies is a separate confirmed step.
Owner said: Chose "New Blob store (Recommended)" (10 Dec 2026).
Question: Where do photos and voice notes live, now that MongoDB is the wrong place?
Options: (a) a new Vercel Blob store connected to this project (`BLOB_READ_WRITE_TOKEN`), with the API returning short-lived URLs; (b) stay in MongoDB with a size and count ceiling.
Recommended: (a).
Ceiling: the Vercel team is on the **Hobby** plan (checked 10 Dec 2026 through the Vercel API: `billing.plan` = hobby; env var names ADMIN_PHONES, BHUBEZI_MONGODB_URI, JWT_SECRET, SENTRY_DSN; no Blob store connected to Bhubezi). Blob on Hobby includes 1 GB storage per month, 10,000 simple and 2,000 advanced operations and 10 GB data transfer; past that Blob is unavailable for 30 days and nothing is charged (vercel.com/docs/vercel-blob/usage-and-pricing, read 10 Dec 2026). Private stores exist on all plans. Hobby is limited to personal, non-commercial use, and Blob has its own included quota on Hobby. Re-check both on vercel.com/pricing on the day. The Atlas cluster tier, and so its storage cap, is unknown from here; the owner can see it in Atlas. A Blob store named `baw-store` already exists in the team but is not connected to Bhubezi; never reuse another project's store. Created 11 Dec 2026: `bhubezi-media` (`store_P70vNOJdAUWO8shD`), private, region iad1 (where the functions run), connected to Bhubezi in production, preview and development; Vercel added `BLOB_READ_WRITE_TOKEN`. A Blob store is private or public as a whole, so every blob is private and the API streams it after its own checks; the CSP needs no Blob host. Purging the MongoDB copies waits for the owner's separate confirmation.
Enforced by: backend/tests/test_media.py::test_media_bytes_never_go_to_mongodb, backend/tests/test_media.py::test_the_environment_chooses_the_adapter, backend/tests/test_media.py::test_legacy_media_is_still_served_until_migrated, backend/tests/test_media_migration.py::test_the_migration_is_a_dry_run_by_default, backend/tests/test_media_migration.py::test_a_copy_that_does_not_verify_is_never_recorded_or_purged, backend/tests/test_media_migration.py::test_purge_is_a_separate_mode_and_deletes_only_verified_copies

## popia-notice

Status: decided
Decision: Approve the drafted POPIA notice and delete-account wording, shown on an Account & privacy screen; a one-line consent link at onboarding step 2 only after the owner sees the design diff.
Owner said: Chose "Approve the draft" (responsible party: "the Bhubezi operator", contact through the feedback hub) and "Yes, show me the diff first" for the step-2 consent line (10 Dec 2026).
Question: Approve the wording of the in-app POPIA privacy notice and the delete-account confirmation.
Options: the draft that the launch-hygiene session writes (see that skill), shown on a new privacy screen outside the protected screens.
Recommended: approve the draft, or edit it.
Ceiling: none. Legal review is the owner's call.
Enforced by: backend/tests/test_erasure.py::test_delete_account_uses_the_erasure_path, backend/tests/test_erasure.py::test_erase_user_leaves_nothing_in_any_collection, frontend/e2e/journeys.spec.ts::passenger: register and ping a taxi then reset the password and delete the account in the app

## test-pollution

Status: decided
Decision: (a) Erase legacy `E2E PASSENGER|DRIVER|MARSHAL` accounts created before the guard shipped through erase_user, and mark new journey accounts as test accounts (E2E_SECRET) that expire after 2 h.
Owner said: Chose "Yes, delete them (Recommended)" and "Yes, add E2E_SECRET (Recommended)" (10 Dec 2026).
Question: May the leftover `E2E ...` journey accounts in production be deleted? (This deletes production data, so the owner must say yes.)
Options: (a) delete them through the same erasure code as `DELETE /api/auth/me`, then guard against new ones; (b) leave them in place and only add the guard.
Recommended: (a).
Ceiling: Vercel Hobby cron jobs run at most once a day (vercel.com/docs/cron-jobs/usage-and-pricing, 10 Dec 2026), so the sweeper runs lazily from register and /api/health instead, at most every 10 minutes, 20 accounts at a time.
Enforced by: backend/tests/test_testaccounts.py::test_sweeper_erases_expired_test_accounts_but_never_unmarked_ones, backend/tests/test_testaccounts.py::test_legacy_journey_leftovers_are_erased_only_before_the_cutoff, backend/tests/test_testaccounts.py::test_health_reports_stale_test_accounts, backend/tests/test_erasure.py::test_erase_user_leaves_nothing_in_any_collection

## hosting

Status: open
Question: Should production move from Vercel to a server run with Dokploy?
Options: (a) Dokploy on a Johannesburg server, with MongoDB on it and media and backups in Cloudflare R2; (b) stay on Vercel; (c) rebuild on Caffeine AI, whose backends are written in Motoko.
Recommended: (a). It runs the existing code, keeps the main copy of the data in South Africa and costs a fixed amount. The price is patching and backups that someone has to own, and one point of failure. (c) means rewriting the API. The code for (a) is ready in `ops/dokploy`; the steps are in `docs/dokploy-migration.md`.
Ceiling: read 22 Dec 2026, re-check on the day. A 2 vCPU, 4 GB server: about R252 a month at xneelo with 30 GB disk (worked out from growthpulsemedia.co.za, Nov 2026), R419 at Domains.co.za with 100 GB. Self-hosted Dokploy is free. R2 includes 10 GB, 1 million writes and 10 million reads a month (developers.cloudflare.com/r2/pricing). Vercel Hobby is for non-commercial use only.
Needs the owner: the server and domain (spend), a Cloudflare account, copying production data, and the new wording of the privacy notice.
