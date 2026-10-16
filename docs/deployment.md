# Deployment Plan

Status: **candidate plan** (Phase 1). Nothing is deployed yet. Free-tier
limits change often — re-check each provider's current terms before signing
up. Any paid upgrade requires the project owner's approval.

## Target

| Component | Candidate | Why | Free-tier caveats |
|---|---|---|---|
| Frontend | **Vercel** or **Cloudflare Pages** | Static Vite build, HTTPS, deploy on Git push, preview URLs | Bandwidth/build limits are generous for a course project |
| Backend | **Render** (free web service) | Runs FastAPI with `uvicorn`, env-var UI, deploys from GitHub | Sleeps after inactivity → cold start of ~30–60 s; limited RAM/CPU |
| Database | **Neon** (free Postgres) | Persistent serverless Postgres, branching, standard connection string | Storage cap (0.5 GB at last check); compute suspends when idle (fast resume) |

Avoided: **Render free Postgres** (free databases expire after about 30 days),
**Supabase free** for this use (pauses projects after a week of inactivity).

## Database size risk

Measured (Phase 8, 2026-10-17): the full available Test + ODI + T20I dataset is 7,118 matches and
3.9 million deliveries, and the local database is **900 MB** (`deliveries` alone 824 MB with its
indexes; 239 MB for the 2023+ subset). That is **above** Neon's free storage cap (0.5 GB at last
check), so production needs one of the options below — a decision for the deployment phase.
Options, in order:

1. Compact schema: integer surrogate keys, `smallint` counters, no repeated
   text on delivery rows. Measure real size after the Phase 3 import.
2. Load production with a date-limited subset (e.g. last N seasons) and state
   the coverage window clearly in the UI.
3. Keep full ball-by-ball data only locally; ship derived per-innings tables
   (much smaller) to production. Head-to-head batter-vs-bowler would then
   need a compact pre-aggregated table.
4. Paid tier — only with explicit approval.

## Environment variables

See [`.env.example`](../.env.example). Production values are set in each
provider's dashboard, never committed.

| Variable | Where | Notes |
|---|---|---|
| `DATABASE_URL` | Render | Neon connection string, `sslmode=require` |
| `APP_ENV` | Render | `production` |
| `CORS_ORIGINS` | Render | The deployed frontend URL(s) only |
| `JWT_SECRET` | Render | Required, 32+ random characters ([security.md](security.md)) |
| `AUTH_COOKIE_SAMESITE` | Render | `lax` with a same-site `/api` rewrite (preferred); `none` only for a cross-site frontend |
| `ANTHROPIC_API_KEY` | Render | Phase 9 only |
| `VITE_API_BASE_URL` | Vercel/Cloudflare | Public Render URL; **no secrets** in `VITE_*` |

## Process (deployment phase)

1. Create the Neon project; run Alembic migrations against it.
2. Run the importer from a local machine against Neon (keeps the free
   backend instance from doing heavy work).
3. Create the Render web service from `backend/` (root directory `backend`;
   build: `pip install -r requirements.txt`; migrations:
   `python -m alembic upgrade head` as a pre-deploy command if the plan
   offers one, otherwise run it locally against Neon before deploying; start:
   `python -m uvicorn app.main:create_app --factory --host 0.0.0.0 --port $PORT --proxy-headers`;
   health check path: `/health/ready`, so traffic is only routed once the
   database is reachable). Set `APP_ENV=production`.
4. Create the Vercel/Cloudflare project from `frontend/` with
   `VITE_API_BASE_URL` set.
5. Restrict CORS to the frontend origin; verify HTTPS end to end.
6. Before a demo or grading, open the site once to wake the backend.

## Security checklist

- No secrets in Git (enforced by `.gitignore`, checked before each commit).
- Database user for the app has only the privileges it needs.
- HTTPS only; CORS limited to known origins.
- Rate limiting on auth endpoints (done in Phase 7, database-based) and the AI assistant endpoint.
- Session cookies `Secure` + `HttpOnly`; run uvicorn with `--proxy-headers` so rate limits see client IPs.
