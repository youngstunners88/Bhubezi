# Bhubezi app

The React + Vite app for Bhubezi, Jozi's taxi network. It talks to the FastAPI backend in
`../backend` through `/api` (proxied to `http://127.0.0.1:8000` in development).

```bash
npm ci
npm run dev
```

```bash
npm run typecheck && npm run lint && npm run build
```

The build goes to `dist/`. On Vercel, the root `vercel.json` builds this folder and
serves the API from the same origin. See the root `README.md` and `AUDIT.md`.
