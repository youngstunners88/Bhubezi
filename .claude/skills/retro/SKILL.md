---
name: retro
description: End-of-task retrospective for Bhubezi. It records what broke, why, and the rule that now prevents it, as a dated entry in ops/learnings.md, with the rule itself placed in the right CONTEXT.md, test or script. Use at the end of any task where a check failed, CI went red, production misbehaved, a reviewer asked for changes or something surprised you, and before reporting a task done. Not for writing feature docs or AUDIT.md proof entries.
---

# retro

The learning loop: each task leaves the next session better equipped. A lesson that
lives only in a chat is lost. This skill puts it where the next session will read it.

## 1. Gather the facts

Work from the repository root. List what went wrong in this task, from:
- your own session: failed commands, wrong assumptions, retries, workarounds;
- the PR, using the facts script:

  ```bash
  python3 ops/scripts/signals.py --pr <number>
  ```

  It lists failed checks and CI steps on the PR's commits, human review comments and,
  once merged, new Sentry issues for its release. It needs `gh`, plus `$SENTRY_TOKEN`
  for Sentry;
- the reports from `prod-check` and `design-check`, if you ran them.

If nothing went wrong and nothing surprised you, stop here. Write "retro: nothing new"
in your report. Don't pad `ops/learnings.md`.

## 2. Write each lesson

For each lesson, write four facts:
- **Broke:** what failed, as you saw it (the command, the check, the symptom).
- **Why:** the root cause, not the symptom. Ask "why" until you reach something a
  rule can prevent.
- **Rule:** one imperative sentence a fresh session can follow and check.
- **Lives in:** where the rule is enforced or stated.

## 3. Put the rule where it will be read or enforced

Pick the strongest place that fits, in this order:
1. **A test or a check** (it fails when the rule is broken). Examples:
   `backend/tests/test_platform.py`, a CI step in `.github/workflows/ci.yml`, a
   script in `ops/scripts/`. Strengthen tests; never weaken or skip one.
2. **A skill's steps** (`.claude/skills/<name>/SKILL.md`), when it's about how a
   task is done.
3. **The workspace's `CONTEXT.md`** (`frontend/`, `backend/`, `ops/` or `docs/`),
   under Rules or Gotchas. Keep each file to about a page: replace a line the lesson
   supersedes instead of adding beside it.
4. **`CLAUDE.md`**, only for a project-wide rule. The owner's standing rule in it is
   not yours to change.

## 4. Record it in `ops/learnings.md`

Add a dated entry at the top, under the format block. Use today's date and the
format at the head of that file:

```markdown
## YYYY-MM-DD: <short title>

- **Broke:** ...
- **Why:** ...
- **Rule:** ...
- **Lives in:** ...
- **Source:** youngstunners88/Bhubezi#<pr> or commit <sha>
```

Never put secrets, phone numbers or personal data in an entry.

## 5. Ship it with the task

Commit the learnings entry and the rule change in the **same PR** as the task, with a
subject like `Record the <title> lesson`. They ship with the `ship` skill like any other
change.
