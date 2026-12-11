# Frontend workspace

The app people use: a React 19 + TypeScript (strict) + Vite 7 + Tailwind 3 PWA, built for
phones first (375 px wide). In development it calls the API through `/api`, which Vite
proxies to `http://127.0.0.1:8000`.

## How it works

- **Server state:** `hooks/useSnapshot.ts` polls `GET /api/snapshot` every 5 s with an
  ETag. An unchanged snapshot comes back as a 304, and polling pauses while the tab is
  hidden. The last ranks, routes and fares are cached for offline use.
- **Changes:** every change is a call through `lib/api.ts`. It sends the bearer token
  (kept in localStorage) and shows the server's `detail` message on errors.
  `App.tsx` holds the action callbacks and routes between the screens.
- **Mapping:** `lib/mappers.ts` turns API data into the original UI types, so the
  components and their markup stayed as they were.
- **Points** come from the server (`me.points`, `me.pointsLog`). The client never awards
  points itself.
- **Media:** `lib/media.ts` shrinks photos to about 1024 px JPEG under 1 MB before upload.
  Vercel's request body limit is 4.5 MB. Voice notes upload as data URLs under 1 MB.
- **Traffic** levels come from recent traffic and police alerts (`lib/traffic.ts`). They
  are never random.
- **Account & privacy** (`AccountPrivacy.tsx`, opened from the points button's monthly
  record): the POPIA notice (`PrivacyNotice.tsx`, owner-approved wording; change it only
  with the owner), a new recovery code, and Delete my account (`DELETE /api/auth/me`).
- **Recovery codes** (`RecoveryCode.tsx`): shown once after sign-up or a reset, never
  stored by the app. Older accounts are asked once (`bhubezi_recovery_prompted`).
  "Forgot password?" on the sign-in screen is step `-1` of `OnboardingFlow`.
- **Private media** (driver taxi photos) load with `fetchPrivateImage` (bearer token →
  object URL, revoked on unmount). A plain `<img src>` cannot send the token.
- **Referrals:** `?ref=<id>` is kept in localStorage (`bhubezi_ref`) until sign-up sends
  it as `referredBy`.
- **Map:** Leaflet is installed from npm and loads lazily (`LazyRouteMap.tsx`).
- **PWA:** `public/sw.js` never caches `/api`. Navigation is network-first and
  `/assets` is cache-first.

## Where things are

- `src/components/`: screens (`PassengerDashboard`, `DriverDashboard`,
  `MarshalDashboard`, `Onboarding/`, `SocialFeed` (the Tavern), `Leaderboard`,
  `FeedbackHub`, `VerificationQueue`) and modals.
- `src/hooks/`: snapshot, geolocation, online status, content moderation.
- `src/lib/`: API client, mappers, media and traffic helpers.
- `src/constants/`: ranks, routes and point values for display.
- `e2e/`: Playwright journeys for passenger, driver and marshal.

## The design (do not drift)

Taxi yellow, black borders with hard shadows, heavy black italic caps, and the voice of
"SHO!" and "WOZA NABANGANE BAKHO". At 375 px the screens must match the original. To
see the original, run `git show deff43b:app/src/components/<File>.tsx`. Before-and-after
comparisons are in `docs/screenshots/`. Never change a colour, font, radius, border or
shadow without the owner's approval. The `design-check` skill
(`python3 ops/scripts/design_check.py`) proves it. It screenshots the eight protected
screens of both builds with the same data and fails on any difference outside the
accepted masks in `ops/design-baseline/`.

## Rules

- Something new on a protected screen goes out of the layout flow (for example
  `absolute top-full`) so the screen does not shift, and only with the owner's approval
  of the design-check diff image. The POPIA consent line on onboarding step 2 is the example.
- Journeys must answer the recovery-code dialog (`saveRecoveryCode`) after every sign-up.
- A journey name must have no commas: `docs/decisions.md` lists `Enforced by:` tests with commas.
- No `console.log` in shipped code.
- Add a runtime dependency only with a clear reason. The app has to work on low data.
- A GPS request goes out only when the person turns tracking on, and only one at a time.
- Hooks follow eslint `react-hooks` v7. Clean up listeners and recorders on unmount.
- Entrance animations start at `opacity: 0.01`, never 0: Chrome records no first
  contentful paint for content revealed only from opacity 0 (Lighthouse NO_FCP).

## Checks

```bash
npm run typecheck && npm run lint && npm run build && npm audit --audit-level=high
```

The journeys run against a deployed URL, at 375×812 with a Johannesburg location. Each
journey deletes the account it creates. Assert on controls that are always on screen:
the comms tabs only render while the comms panel is open. New drivers and marshals
start unverified (`VERIFICATION PENDING`, `LEGITIMACY PENDING`).

```bash
BHUBEZI_URL=<deployed url> npm run e2e -- --trace off
```

Previews are behind Vercel Authentication. To run the journeys against a preview, also
set `VERCEL_AUTOMATION_BYPASS_SECRET` (see `ops/CONTEXT.md`).

## Good work here

It looks identical at 375 px (`design-check` passes), and all four checks are clean. A
change to a user flow passes the journeys. Anything the app shows comes from the server, never from mock data.
