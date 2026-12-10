---
name: owner-gate
description: Put every Bhubezi decision that belongs to the owner into one packet, with the real numbers behind it, ask once, and record the answers in docs/decisions.md. Owner decisions are product choices, spending money, new services or accounts, deleting production data, secrets or Vercel settings, and legal wording. USE WHEN a task reaches an "Ask first" item in CLAUDE.md, a `Status: open` entry in docs/decisions.md, or a ceiling such as pricing, a plan limit or a legal question. NOT FOR choices with a sensible default that you can make yourself, or for merging (use ship).
---

# owner-gate

CLAUDE.md lets work ship without asking, except for the "Ask first" items. This skill
handles those items without stalling the session or turning them into a series of
questions spread over the whole session.

## 1. Collect, don't drip

Before asking anything, list **every** open item the task will hit:

```bash
python3 ops/scripts/residuals.py --max-open 99      # what's still open, and why
grep -n "^Status: open" -B3 docs/decisions.md         # the questions waiting for the owner
```

Add any "Ask first" item the plan would trigger: anything that deletes production data,
costs money, adds a new service or account, or changes a secret or a Vercel setting.

## 2. Put a number on each ceiling

For every item that costs money or meets a platform limit, fetch the current figure from
the source on the day: the provider's pricing page, the Vercel API, or the docs. Record
it in that entry's `Ceiling:` line in docs/decisions.md, as the number, the source
and the date.

- The Vercel plan comes from `GET /v2/teams/<team>`, `billing.plan`. Storage comes from
  `GET /v1/storage/stores`. Env var **names** come from `GET /v10/projects/<id>/env`.
  Never ask for env var values or print them. All of this goes through
  `ops/scripts/bhubezi_ops.py`'s `vercel()`.
- If you cannot verify a number, write "unverified". Never write a number you guessed.

## 3. Ask once

Use AskUserQuestion, with at most 4 questions per call, so batch them. For each question:
- name the item in plain words, and say what the owner would be approving;
- give the options from docs/decisions.md, with the recommended one first, labelled
  "(Recommended)";
- put the ceiling number and the monthly cost at expected volume in the option's
  description.

Ask anything the owner cannot see in the question (a secret value, for example a
provider API key) through `request_credential`, never in chat.

While the answer is pending, build everything that does not depend on it, behind an
interface, so the answer only chooses an adapter.

## 4. Record

For each answer, update its section in docs/decisions.md:
- `Status: decided`
- `Decision:` one line
- `Owner said:` their words and the date
- `Enforced by:` add this once the test exists; residuals.py checks that the test is real

If the owner declines, or the item meets a wall (no budget, a plan limit, a legal
question), set `Status: decided` with the decision "not now". Record the wall's exact
number. Enforce the decision with a test that the shipped product matches it: for
example, that no screen claims a reward that isn't counted. A residual is closed when
the product stops pretending, not only when the feature exists.

## 5. Never

- Never treat a past "yes" as covering a new item, or an approval in one area as an
  approval in another.
- Never create the account, store or secret before the yes.
- Never invent a workaround that brings the risk back. For example, never store media
  "temporarily" somewhere unaudited because the owner hasn't answered yet.
