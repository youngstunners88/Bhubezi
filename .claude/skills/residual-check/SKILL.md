---
name: residual-check
description: Report which of Bhubezi's five residual launch risks are still open, using evidence in code. The five are R1 undecided taxi photos and referral rewards, R2 no password reset or OTP channel, R3 media bytes in MongoDB, R4 no in-app account deletion or POPIA notice, and R5 E2E accounts left in production. It runs ops/scripts/residuals.py. USE WHEN starting or finishing launch-hygiene work, before claiming a residual is closed, or when asked "what's still open for launch?". NOT FOR production health (use prod-check) or design drift (use design-check).
---

# residual-check

```bash
python3 ops/scripts/residuals.py                # exit 1 if anything is open
python3 ops/scripts/residuals.py --max-open 2   # ratchet: fail only if more than 2 are open
```

The script reads code, not claims. A residual is CLOSED only when all of these hold:
- the code that caused it is gone, for example no `Binary(` media writes to MongoDB;
- the replacement exists, for example `DELETE /api/auth/me` is called from frontend/src
  and a journey deletes an account through the UI;
- its owner decision in docs/decisions.md is `Status: decided` and names tests under
  `Enforced by:` that exist.

## Use it as a ratchet

When a residual closes, lower the allowed count in CI so it cannot reopen. The backend
job in `.github/workflows/ci.yml` should run:

```bash
python3 ../ops/scripts/residuals.py --max-open <number still open>
```

Once all five are closed, the CI line is `residuals.py` with no flag. Never raise the
number to get CI green. Raising it is weakening a check, which CLAUDE.md forbids.

## When a check is wrong

If the script calls something open that really is closed, for example because a route
was named differently, fix the pattern in `residuals.py`. Add the case to the PR
description and record the lesson with `retro`. Never edit the docs or code just to
satisfy a regex.
