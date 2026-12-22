# Docs workspace

What Bhubezi is for, the world it serves and how it got here. Code-level notes live in
each workspace's own `CONTEXT.md`, not here.

## Which file holds what

| File | Holds | Keep it |
|------|-------|---------|
| `../README.md` | What the app is, how to run and deploy it | Current |
| `../AUDIT.md` | Every fix with its proof, the design comparison, Vercel limits, and what's left for the owner | Current: update it in the same PR as the change |
| `../memory/PRD.md` | Product requirements: roles, features and what's built | Current |
| `../ops/learnings.md` | Lessons: what broke, why, and the rule that prevents it | Add a dated entry per lesson (`retro` skill) |
| `decisions.md` | Owner decisions: question, options, ceiling, answer and the test that enforces it | Only the owner moves an entry to `decided` (`owner-gate` skill) |
| `dokploy-migration.md` | How to run Bhubezi on a server with Dokploy, and how to move production there | Current until the move is done |
| `prompts/` | Prompts for the next session on a large job, for example `launch-hygiene.md` | Replace when the job is done |
| `domain/sa-taxi-context.md` | The minibus-taxi industry, ranks, routes and local terms | Reference |
| `history/vercel-launch-handoff.md` | The brief for the Vercel launch (done) | As written |
| `history/boober-to-bhubezi.md` | The rebrand from Boober to Bhubezi | As written |
| `screenshots/` | Before, after and diff images at 375 px, made by `ops/scripts/design_check.py` | Regenerate with `--update-screenshots` when an accepted change lands |

Files under `history/` are records. Don't edit them to match today; write today's
truth in the current files instead.

## Domain in brief

Bhubezi serves Johannesburg's minibus taxis. Quantums run between ranks such as Bree,
Noord and Bara, and marshals run each rank. Payment is cash only. Riders are often on
low data and cheap phones. Use the local terms (rank, marshal, Quantum, "sharp sharp")
as the app does; `domain/sa-taxi-context.md` lists them.

## Writing standards

- Plain, short sentences. Say what happened and what proves it.
- `AUDIT.md` entries give the finding, the fix and the proof: a test name, a command
  result or a screenshot.
- Never put secrets, phone numbers or personal data in any doc.
- New docs use `kebab-case.md` in this folder. Only `README.md`, `CLAUDE.md` and
  `AUDIT.md` sit at the root.
