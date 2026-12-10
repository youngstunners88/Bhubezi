# Next session: launch hygiene

Paste everything below the line into a new Claude Code session on
`youngstunners88/Bhubezi`.

---

Close Bhubezi's five residual launch risks as one system, not five tickets.

**Read first, in this order:** `CLAUDE.md`, then `.claude/skills/launch-hygiene/SKILL.md`
(the plan, with facts checked on 10 Dec 2026), `docs/decisions.md`, AUDIT.md §6 and §7,
`backend/CONTEXT.md` and `frontend/CONTEXT.md`.

**The five residuals** are R1 to R5 in `ops/scripts/residuals.py`:
1. Undecided surfaces: the taxi photos taken at driver onboarding are thrown away, and
   "+50 per referral" is never counted.
2. No identity channel: there is no password reset, OTP or phone verification.
3. Media lives in MongoDB: avatars, wash photos, post photos and voice notes are stored
   as bytes in the `images` collection. They are not data URLs, as AUDIT.md used to
   say.
4. Compliance: `DELETE /api/auth/me` exists, but there is no button for it, and there is
   no POPIA notice.
5. Test pollution: old `E2E ...` accounts sit in production, and nothing stops new ones
   leaking if a journey crashes.

**Do this:**
1. Run `python3 ops/scripts/residuals.py --max-open 99` and confirm all five are OPEN.
2. Run the **owner-gate** skill **before writing code**. Ask about all six open
   decisions in docs/decisions.md in one packet, in two AskUserQuestion calls. Put
   current prices and plan limits in the questions, fetched on the day with source and
   date. Facts checked on 10 Dec 2026: the Vercel team is on the Hobby plan; the
   project has no Blob store connected; a request body is capped at 4.5 MB per call.
3. While the owner answers, build PR 1 (platform) from the launch-hygiene skill §2:
   - `erasure.py` (`erase_user` with a test that the reference registry is complete);
   - `media.py` (`MediaStore` with Mongo, Blob and fake adapters, keeping the current
     URLs as redirects);
   - `identity.py` (`IdentityChannel`, recovery codes, `POST /api/auth/password-reset`,
     the `auth_events` audit log);
   - the test-account lifecycle (the `X-Bhubezi-E2E` header with an HMAC check,
     `test_expires_at`, the sweeper, `stale_test_accounts` in /api/health and a
     prod-check rule);
   - the residuals ratchet in CI.
   Follow the add-endpoint skill for every route.
4. Then build PR 2 (surfaces): the account & privacy screen (POPIA notice, the recovery
   code, Delete my account), deletion through the UI in a journey, and taxi photos and
   referrals as the owner decided.
5. Then build PR 3 (switch-over), only after a yes on media storage: a **new** Blob
   store connected to this project, the CSP hosts, and a migration that is a dry run
   by default and purges as a separate step.
6. Ship each PR with the **ship** skill under the standing rule. After each one, run
   **design-check**, **residual-check** (lower the ratchet's count) and **prod-check**.

**Hard invariants:**
- The 92 existing pytest tests, the three journeys, the design-check baseline and
  `/api/health` must not regress.
- No secrets in git. `E2E_SECRET`, `BLOB_READ_WRITE_TOKEN` and any SMS key live in
  Vercel's env settings. Ask the owner for them through `request_credential`, never in
  chat.
- The 375 px screens stay pixel-identical outside the accepted masks. Accept a new mask
  only with the owner's explicit approval, shown with the diff image. POPIA consent at
  onboarding step 2 is the expected case.
- Every closure has a test that would have caught the original residual.
  `residuals.py` closes nothing without a decision in docs/decisions.md that names an
  `Enforced by:` test that exists.

**Stop and report the exact number, without inventing a workaround, if:** the Hobby plan
or a Blob or cron quota rules something out, an SMS cost is unapproved, or the owner
rejects a change to a protected screen that compliance needs. Then record a decision of
"not now", with a test that the product doesn't claim the missing capability.

**Ask first, even under the standing rule:** deleting the legacy E2E accounts and
migrating or purging media (production data), the new Blob store and any SMS provider
(new service, possible cost), `E2E_SECRET` (a new env var), and the POPIA wording
(legal).

**Finish with:**
- the **retro** skill: a dated group in `ops/learnings.md` with a decision and rule per
  residual;
- AUDIT.md §6 and §7 updated, plus a closing section quoting the `residuals.py` output;
- a report with the PR links, the residuals output, design-check and prod-check.
