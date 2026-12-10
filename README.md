# 🦁 Bhubezi - Jozi Taxi Network

> **South Africa's #1 Minibus Taxi App** - Track routes, find rides, and earn rewards.

[![Made in SA](https://img.shields.io/badge/Made%20in-South%20Africa-green?style=for-the-badge)](#)

---

## What is Bhubezi?

Bhubezi is a community-powered app for Johannesburg's minibus taxi industry. It helps passengers find routes, drivers fill seats, and marshals manage ranks — all while earning rewards for contributing.

### Why "Bhubezi"?
"Bhubezi" means **"lion"** in isiZulu — representing strength, pride, and leadership in the Jozi taxi community.

---

## 🎯 Features

### For Passengers
- 📍 **Find taxis** on your route in real-time
- 💰 **Check community-verified prices** — know the fare before you ride
- 📊 **See rank status** (busy/quiet) — avoid long queues
- 💬 **Chat with drivers** and other passengers
- 🔔 **Get alerts** for your regular routes
- 🏆 **Earn points** for using the app

### For Drivers
- 📍 **Share your location** — let passengers find you
- 👥 **See passenger pings** — know where people are waiting
- 💬 **Communicate with ranks** — coordinate with marshals
- 🏆 **Earn points** for contributions and updates
- 📸 **Upload taxi wash photos** — show off your clean ride
- ⭐ **Build your reputation** — get rated by passengers

### For Marshals
- 📊 **Update rank status** — keep the community informed
- ✅ **Approve drivers** — maintain quality standards
- 🚨 **Send route alerts** — warn of issues or changes
- 📈 **Monitor activity** — track rank performance

---

## 🚀 Quick Start

### Prerequisites
- Node.js 20+
- Python 3.12
- A MongoDB database (local `mongod` or MongoDB Atlas)

### Run it locally

```bash
# API (FastAPI) on http://127.0.0.1:8000
cd backend
python3.12 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
MONGODB_URI=mongodb://127.0.0.1:27017 .venv/bin/uvicorn main:app --reload
```

```bash
# App (Vite) on http://localhost:5173, with /api proxied to the API
cd frontend
npm ci
npm run dev
```

### Checks

```bash
cd frontend && npm run typecheck && npm run lint && npm run build
```

```bash
cd backend && .venv/bin/ruff check . && MONGODB_URI=<a test database> .venv/bin/pytest -q
```

---

## ☁️ Deploying (Vercel)

One Vercel project serves both halves (see `vercel.json`):

- the Vite build from `frontend/` as static files, with security headers;
- the FastAPI app as a Python function at `/api` (`api/index.py`).

Set these in the Vercel project settings, never in git:

| Variable | Purpose |
|---|---|
| `MONGODB_URI` | MongoDB Atlas connection string (the Atlas integration's `BHUBEZI_MONGODB_URI` also works) |
| `JWT_SECRET` | 32+ random bytes for signing sign-in tokens |
| `ADMIN_PHONES` | Comma-separated SA numbers with admin rights |
| `DB_NAME` | Optional, default `bhubezi` |
| `TOKEN_TTL_HOURS` | Optional, default 168 |
| `SENTRY_DSN` | Optional: sends API errors to Sentry |

Deploy a preview with `vercel` first, then promote it. What Vercel cannot do is
listed in `AUDIT.md`.

---

## 📱 PWA Support

Bhubezi installs as a Progressive Web App:
- ✅ Install on home screen
- ✅ Opens offline with the last ranks, routes and fares (actions need a connection)
- ✅ Native app feel
- ✅ Low data use: photos are shrunk on the phone, updates are only sent when something changed

---

## 🎨 Tech Stack

| Technology | Purpose |
|------------|---------|
| **React 19 + TypeScript** | App |
| **Tailwind CSS** | Styling |
| **Vite** | Build |
| **Leaflet** | Maps |
| **Lucide** | Icons |
| **FastAPI (Python 3.12)** | API |
| **MongoDB** | Data |
| **Vercel** | Hosting |

---

## 🌍 South African Context

This app is specifically designed for SA's unique minibus taxi industry:

- **No payment system** — Cash only (industry standard)
- **Association-based** — Routes controlled by taxi associations
- **Rank culture** — Taxis operate from designated ranks
- **Community verified** — Prices/info verified by users
- **Low data usage** — Optimized for township connectivity
- **Opens offline** — last known routes and fares

### Key Terms
| Term | Meaning |
|------|---------|
| **Rank** | Taxi station (Bree, Noord, Park Station) |
| **Quantum** | Toyota Quantum minibus |
| **Sharp sharp** | Everything good / OK |
| **Combis** | Minibus taxis |
| **Marshal** | Rank manager |
| **Jozi / eGoli** | Johannesburg |
| **Bara** | Chris Hani Baragwanath Hospital |

---

## 📊 Industry Stats

- **200,000+** minibus taxis operate nationally
- **15 million** passengers daily
- **$1.2+ billion** annual revenue
- **60%** of road commuting in SA is via taxi
- Industry dates back to **1980s** (deregulated in 1987)

---

## 📁 Project Structure

```
Bhubezi/
├── CLAUDE.md              # Start here: what the project is and where each task goes
├── frontend/              # The app (React + Vite); see frontend/CONTEXT.md
│   ├── src/
│   │   ├── components/    # Screens and widgets
│   │   ├── hooks/         # Snapshot polling, GPS, moderation
│   │   ├── lib/           # API client, mappers, media, traffic
│   │   ├── constants/     # Ranks, routes, point values
│   │   └── types/
│   ├── e2e/               # Playwright journeys (passenger, driver, marshal)
│   └── public/            # Icons, manifest, service worker
├── backend/               # The API (FastAPI); see backend/CONTEXT.md
│   ├── bhubezi_api/       # Routes, models, security, database
│   └── tests/             # pytest, against a real MongoDB
├── ops/                   # Deploy, CI, monitoring; see ops/CONTEXT.md
│   ├── scripts/           # ship, prod-check, design-check, signals, residuals (work without Claude)
│   ├── design-baseline/   # Accepted design differences from the original, per screen
│   └── learnings.md       # What broke, why, and the rule that prevents it
├── .claude/               # Project skills (ship, prod-check, design-check, add-endpoint, retro,
│                          #   launch-hygiene, owner-gate, residual-check)
├── api/index.py           # Vercel entry point for the API
├── vercel.json            # Build, routing and security headers
└── docs/                  # Product, domain, history, decisions, prompts; see docs/CONTEXT.md
```

The original design is the `app/` folder at commit `deff43b` (view it with `git show`).

---

## 🛣️ Key Routes (Johannesburg)

| Route | Description |
|-------|-------------|
| Bree → Bara | Soweto route |
| Noord → Dobsonville | Soweto route |
| Bree → Tembisa | Northern route |
| Park → Pretoria | Long distance |
| Bree → Alex | Alexandra route |

---

## 📝 Documentation

- `CLAUDE.md` — what the project is and where each task goes, with a `CONTEXT.md` per workspace
- `AUDIT.md` — launch audit, fixed bugs, proof and Vercel limits
- `memory/PRD.md` — product requirements
- `docs/domain/sa-taxi-context.md` — industry research & terminology
- `docs/history/` — the Vercel launch brief and the Boober → Bhubezi log

---

## 🤝 Contributing

This is a community project for the Jozi taxi industry. Contributions welcome!

1. Fork the repository
2. Create a feature branch (`git checkout -b feature/amazing-feature`)
3. Commit changes (`git commit -m 'Add amazing feature'`)
4. Push to branch (`git push origin feature/amazing-feature`)
5. Open a Pull Request

---

## 📄 License

MIT License

---

Made with 💛 for Johannesburg

**Bhubezi — Keeping Jozi Moving!** 🚕🇿🇦
