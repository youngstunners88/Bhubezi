# Bhubezi - SA's #1 Taxi Network

## Original Problem Statement
Build and maintain "Bhubezi", a South African Uber-like taxi application with three user roles: Passenger, Driver, and Marshal. The app allows ride tracking, community communication, referral rewards, and rank status management.

## Architecture
- **Frontend**: React 19 + TypeScript + Vite + Tailwind CSS, in `frontend/`
- **Backend**: FastAPI (Python 3.12) in `backend/`, MongoDB Atlas for data
- **Hosting**: one Vercel project; the API runs as a Python function at `/api`
- **Data flow**: the app polls `GET /api/snapshot` every 5 s (ETag, 304 when unchanged); every change is an authenticated API call
- **Auth**: phone + password, bcrypt, signed bearer token
- **Original design**: `app/` at commit `deff43b` is the visual reference; screens must match it at 375 px

## Key Files
- `src/App.tsx` - Server state (snapshot), API actions, routing between screens
- `src/lib/api.ts` - API client and types
- `src/hooks/useSnapshot.ts` - Polling with ETag and offline reference cache
- `src/components/Onboarding/OnboardingFlow.tsx` - Multi-step onboarding
- `src/components/PassengerDashboard.tsx` - Passenger view with comms, map, referrals
- `src/components/DriverDashboard.tsx` - Driver view with trip management, comms
- `src/components/MarshalDashboard.tsx` - Marshal view with rank status, comms
- `src/components/ReferralRewards.tsx` - Social sharing and referral links
- `src/components/SocialFeed.tsx` - Tavern community feed with voice notes

## What's Been Implemented (as of Feb 20, 2026)

### Completed Features
- Three-role onboarding flow (Passenger, Driver, Marshal) with back buttons
- "SHO! WE LIVE!" welcome screen for all roles
- Driver signup with color wheel and brand dropdown
- Real-time map with route tracking
- Comms Hub with DRIVERS/MARSHALS/PASSENGERS channels (properly segregated)
- Cross-role review system
- Referral system with Twitter, WhatsApp, Facebook, Instagram sharing
- Copy invite link functionality
- Voice note recording in Tavern
- Marshal rank status updates (+30 points)
- Price board for all roles
- Leaderboard and points system
- Content moderation
- Offline app shell with the last ranks, routes and fares
- GPS tracking
- Daily streak bonuses

### Bug Fixes Completed (Feb 20, 2026)
- Fixed comms message segregation (messages now strictly filtered by channel)
- Fixed Driver comms panel broken JSX structure (was closing prematurely)
- Fixed voice note recording logic (state set after getUserMedia succeeds)
- Added data-testids to all referral buttons and voice note button
- Verified slogan displays "SA'S #1 TAXI NETWORK"
- Verified back buttons on all onboarding steps 2-5
- Verified Marshal dashboard has referral rewards section
- Verified all comms overlays are proper fixed panels above other content

## Testing Status
- Testing agent iteration 4: 16/16 tests passed (100%)
- All P0/P1/P2 issues resolved

## Launch work (Dec 2026)
- Real backend for every feature that was mock data (see `AUDIT.md`)
- Accounts: phone + password, sign in, selfie upload
- Marshals review new drivers; drivers vouch for new marshals
- Voice notes and taxi-wash photos are stored
- Traffic from real alerts; driver position from real GPS
- Security headers, PWA icons, a service worker that never caches the API

## Backlog / Future Tasks
- Store onboarding taxi photos (needs an endpoint)
- Track referral sign-ups and their points
- Shared rate limiting (e.g. Redis) across Vercel instances
- Object storage for photos and voice notes when volume grows
- Push notifications
- Payment integration
