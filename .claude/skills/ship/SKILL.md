---
name: ship
description: Take a finished Bhubezi pull request to production under the owner's standing rule. It waits for CI and the Vercel preview on the PR head, merges only if everything is clear, waits for the production deployment, checks /api/health, runs the journeys if user flows changed and prints a report. Use when a task's PR is ready to go live, or when asked to "ship", "merge when clear" or "deploy". Not for PRs that touch an "ask first" item in CLAUDE.md (production data, secrets or Vercel settings, anything that costs money): ask the owner first.
---

# ship

The standing rule in `CLAUDE.md`, as a script: `ops/scripts/ship.py`. It never merges
over a red or pending check, and it never needs to be forced.

## Before you start

1. The work is committed on your `claude/...` branch and pushed, and there is an
   open PR into `main`. To find its number:
   `gh api "repos/youngstunners88/Bhubezi/pulls?head=youngstunners88:<branch>" --jq '.[].number'`.
2. Read the PR's diff for the **ask-first** items. If any is there, stop and ask the
   owner. The script can't judge these:
   - anything that deletes or rewrites production data (migrations included);
   - changes to secrets or Vercel settings beyond what the task needs;
   - anything that costs money or adds a new service or account.
3. For a screen change, the `design-check` skill must pass first. For an endpoint
   change, follow the `add-endpoint` skill.
4. Check the tools without printing secrets: `gh` must be logged in, and `VERCEL` and
   `SENTRY_TOKEN` must be set:
   `for v in VERCEL SENTRY_TOKEN; do [ -n "${!v}" ] && echo "$v set" || echo "$v MISSING"; done`.

## Steps

1. Optional: run a dry run first. It waits and judges, but never merges:

   ```bash
   python3 ops/scripts/ship.py <pr> --dry-run
   ```

2. Ship:

   ```bash
   python3 ops/scripts/ship.py <pr>
   ```

   What it does, in order:
   1. Waits (up to `--timeout` minutes, default 30) for every check run on the PR head:
      the `backend` and `frontend` GitHub Actions jobs, plus the `Vercel` status for the
      preview. **Any red check stops it at once**, and so does anything still pending at
      the timeout. If the head moves while it waits, it stops too.
   2. Requires the PR to be open into `main`, `mergeable_state` "clean" (no conflict) and
      no review requesting changes. It judges the checks once more right before merging.
   3. Marks a draft ready, then merges (merge commit) at exactly the judged SHA.
   4. Waits until the production domain serves the merge commit (Vercel API, READY).
   5. Runs the `prod-check` steps: health (`"database":"ok"`), the journeys **if the PR
      touches user flows** (app source, API code, `vercel.json`, requirements; see
      `USER_FLOW_PATTERNS` in `ops/scripts/bhubezi_ops.py`), and new Sentry issues for
      the release. Use `--journeys always` to force them.
   6. Prints `SHIP REPORT` with every check.
3. Read the exit code and the last lines:
   - `0`, `SHIPPED`: done. Report it.
   - `1`, `NOT CLEAR, NOT MERGED`: nothing was merged. Fix the cause (a red check,
     a conflict, requested changes), push, and run it again. If a check is only slow,
     run it again later. Never skip, disable or weaken a test or check, force-push, or
     merge by hand to get past this.
   - `2`, `PRODUCTION CHECK FAILED AFTER MERGE`: tell the owner straight away. Then fix
     forward with a new PR, or revert the merge commit with a new PR, and ship that.

## Report

Give the owner the PR link, the merge SHA and the `SHIP REPORT` lines (deploy, health,
journeys, Sentry). Then run the `retro` skill if anything went wrong along the way.
