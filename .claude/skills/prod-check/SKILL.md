---
name: prod-check
description: Check Bhubezi production at https://bhubezi-chi.vercel.app. It confirms /api/health reports "database":"ok", runs the three Playwright journeys (passenger, driver, marshal; each deletes its own account) and lists new Sentry issues for the release production serves. Use after a deploy, when production may be broken, or when asked "is prod OK?". Not for previews or local builds (see ops/CONTEXT.md), and not for merging (use ship).
---

# prod-check

Answers one question: is production healthy right now? The script is
`ops/scripts/prod_check.py`. It works without Claude and needs only Python 3, `npx`
and the tokens below.

## Before you start

1. Work from the repository root (the folder that holds `CLAUDE.md`).
2. Make sure `frontend/node_modules` exists. The session-start hook installs it. If it
   is missing, run `cd frontend && npm ci && cd ..`.
3. Check that the tokens are set, without printing them:
   `for v in VERCEL SENTRY_TOKEN; do [ -n "${!v}" ] && echo "$v set" || echo "$v MISSING"; done`
   - `VERCEL` finds the release (the commit production serves).
   - `SENTRY_TOKEN` reads issues from Sentry (org `gm-game`, project `bhubezi`).
   - If one is missing, say so. Don't guess, and don't paste tokens into the chat.

## Steps

1. Run the full check:

   ```bash
   python3 ops/scripts/prod_check.py
   ```

   It takes about 30 s. It does three things:
   - **health:** `GET /api/health` must return `"database":"ok"`. It retries 5 times,
     6 s apart, to ride out a cold start.
   - **journeys:** `npx playwright test` in `frontend/` with
     `BHUBEZI_URL=https://bhubezi-chi.vercel.app`. That's 3 tests at 375×812, and each
     one deletes the account it created.
   - **sentry:** finds the commit the production domain points at, then lists the
     unresolved issues first seen in that release. Any new issue fails the check. Older
     issues that also appear in this release are listed for information.
2. Read the summary at the end. `PROD CHECK PASSED` means exit code 0; anything else
   is 1. Each line is `[PASS]`, `[FAIL]` or `[SKIP]`, with the detail.
3. Useful flags:
   - `--no-journeys`: health and Sentry only, when no user flow changed.
   - `--release <full sha>`: check Sentry for another release.
   - `--no-sentry`: when `SENTRY_TOKEN` is unavailable. Report that Sentry wasn't
     checked.

## If something fails

- **health fails** with `"database":"unavailable"`: the Mongo variable is missing or
  wrong in Vercel (`BHUBEZI_MONGODB_URI`, set by the Atlas integration). Say so at once.
  Changing Vercel settings needs the owner's approval.
- **a journey fails:** read the Playwright output above the summary. Run that one
  journey again to rule out a flake:
  `cd frontend && BHUBEZI_URL=https://bhubezi-chi.vercel.app npx playwright test -g "<name>" --trace on`.
  If it fails twice, production is broken.
- **a new Sentry issue:** open its permalink, find the route and the stack, and fix
  forward with a PR. If the last merge broke production, revert the merge commit with a
  new PR (see `ops/CONTEXT.md` runbook step 4).
- Production broken after a merge? Tell the owner straight away. Don't wait until the
  end of the task.

## Report

Paste the summary block (the `PROD CHECK` line and the three check lines) into your
report, with the release SHA. If anything failed, add it to `ops/learnings.md` with the
`retro` skill.
