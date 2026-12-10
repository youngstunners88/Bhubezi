---
name: design-check
description: Pixel-diff Bhubezi's protected screens at 375×812 against the original design (app/ at commit deff43b) and fail on any difference not already accepted. The eight screens are onboarding steps 1 and 2, the passenger, driver and marshal dashboards, the Tavern, the leaderboard and the feedback hub. Use before shipping any change under frontend/src, frontend/index.html or the Tailwind/CSS config, or when asked whether the design still matches. Not for checking behaviour (use the journeys) or for designing new screens.
---

# design-check

At 375 px the protected screens must keep the original design. This check proves
it. The script is `ops/scripts/design_check.py`; it drives
`ops/scripts/design-capture.mjs`. Both work without Claude.

## How it works (read once)

- It builds the original (`app/` at `deff43b`) once into `.cache/design-check/original`,
  and builds the current app with `npm run build`.
- It serves both builds locally and screenshots each screen at 375×812. Both builds get
  the same data, a fixed clock (10:00 in Johannesburg), `Math.random() = 0.3` and no
  network.
  - The original keeps its demo data in memory, so the script onboards it through its
    own screens as "Thabo".
  - The current app gets the same people, posts and questions from a mocked `/api`.
    The fixtures are in `design_check.py` (`fixtures()`).
  - The original loads Leaflet 1.9.4 from unpkg; the capture serves it the identical
    file from `frontend/node_modules`.
- It compares the two images with ImageMagick at 2 % fuzz, the same method as
  AUDIT.md §5.
- `ops/design-baseline/<screen>.png` is the mask of pixels **accepted** to differ, for
  the reasons in `ops/design-baseline/accepted.json` (the same as AUDIT.md §5). A pixel
  that differs from the original **outside** its mask is a new difference, and any new
  difference fails the check.

## Steps

1. Work from the repository root. Check that the tools are there:
   `command -v node npx compare convert git`. `compare` and `convert` come from
   ImageMagick. Also check that `frontend/node_modules` exists (the session-start hook
   installs it; otherwise run `cd frontend && npm ci`).
2. Run:

   ```bash
   python3 ops/scripts/design_check.py
   ```

   It takes about a minute (two builds, 16 screenshots). Add `--no-build` to reuse
   `frontend/dist`, or `--only passenger,driver` to check fewer screens.
3. Read the table. For each screen you get the changed pixels against the original,
   the **new** pixels (outside the accepted mask) and PASS or FAIL. The last line is
   `DESIGN CHECK PASSED` (exit 0) or `DESIGN CHECK FAILED` (exit 1).
4. On a FAIL, open `.cache/design-check/run/compare/<screen>.png`. It shows the
   original, the current build and the diff side by side, with differences in red.
   `<screen>.new.png` shows only the new pixels.
   - If your change caused it, fix the change. Never change a colour, font, radius,
     border or shadow without the owner's approval.
   - If a screenshot is missing or shows the wrong screen, the capture failed. Look for
     `FAILED <build> <screen>` in the output and at `<screen>.error.png` in
     `.cache/design-check/run/original/` or `current/`. A changed label in the current
     app can break a locator in `design-capture.mjs`; update the locator, not the design.

## Accepting a new difference (owner approval needed)

Only when the owner approves a visible change:

1. `python3 ops/scripts/design_check.py --accept --update-screenshots`
2. Add the reason to `ops/design-baseline/accepted.json` and to AUDIT.md §5, with the
   new pixel counts from the table.
3. Commit the masks, `accepted.json`, AUDIT.md and `docs/screenshots/` together.

Never run `--accept` to make a failing check pass without that approval.

## Known limits

- The mask covers every accepted pixel. A later change **inside** an accepted area,
  such as the onboarding column (it moved about 40 px), would not fail. For changes
  to onboarding, also look at the comparison image.
- Only the first 812 px of each screen is compared, as in AUDIT.md §5.
- Screens and states that aren't listed (modals, the comms panel, guides) aren't
  covered.

## Report

Paste the table and the final line into your report. If it failed and you fixed
something, record it with the `retro` skill.
