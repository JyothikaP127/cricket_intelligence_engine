# Deployment

Status (2026-10-17): **prepared, not deployed.** The code and configuration below are ready. The
project owner has approved the hosting plan: Azure for Students (PostgreSQL Flexible Server B1MS
and App Service Linux B1, Central India) plus Vercel Hobby. Nothing has been provisioned yet. The
final resource plan is confirmed with the owner before anything is created. Any action that could
cause an out-of-pocket charge (payment method, paid subscription, trial, upgrade) needs separate,
explicit approval.

## What has to be hosted

| Part | Needs |
|---|---|
| Frontend | Static Vite build (`frontend/dist`), HTTPS, SPA fallback for client-side routes, a same-site `/api` proxy (keeps session cookies first-party and `SameSite=Lax`) |
| Backend | Python 3.11 FastAPI app (`uvicorn app.main:create_app --factory`), outbound access to PostgreSQL, a health check on `/health/ready` |
| Database | PostgreSQL 16–18 with **≈ 0.93 GB** today: 943 MB `pg_database_size`, of which 470 MB table data and 464 MB indexes (`deliveries` alone 410 MB data + 415 MB indexes). It grows with every Cricsheet update (≈ 60–70 MB per year: the 2,627 matches from 2023-01 to 2026-10 took 239 MB) and with account activity |

## Hosting options (official sources, checked 2026-10-17)

Prices change; re-check the linked pages before signing up.

| Option | Database fits? | Cost | Caveats |
|---|---|---|---|
| **Neon Free** ([pricing](https://neon.com/pricing), [plans](https://neon.com/docs/introduction/plans)) | Barely: 1 GB "logical data size" per project. Whether indexes count is not documented; if they do, 0.93 GB leaves ~7% headroom | $0, no card | Writes **fail** when the limit is reached (logins, favourites would break); 100 CU-hours/month; scale to zero after 5 min; 5 GB egress/month. Not recommended for the full dataset |
| Neon Launch (paid, usage-based) | Yes (no storage cap) | $0.35/GB-month storage (≈ $0.35/month), $0.106/CU-hour compute (scale to zero) — likely a few dollars a month for light use | Requires a payment method; usage-based, so traffic increases cost |
| **Azure for Students** ([offer](https://azure.microsoft.com/en-us/free/students)) — PostgreSQL Flexible Server B1MS | **Yes, easily**: 32 GB storage included | $0 for 12 months: 750 h/month of B1MS (1 vCore, 2 GiB) + 32 GB storage + 32 GB backup are included in the offer; $100 credit for 12 months; **no credit card**; when credit runs out the subscription is disabled, not charged | Full-time students only (school e-mail verification); offer renews yearly while eligible. List price after the free period: B1MS $0.0245/h in Central India (≈ $17.9/month, [Azure retail prices API](https://prices.azure.com/api/retail/prices)) |
| Render Free Postgres ([free tier](https://render.com/docs/free)) | 1 GB | $0 | **Deleted 30 days after creation** (14-day grace). Unsuitable |
| Render paid Postgres + Starter web service ([pricing](https://render.com/pricing)) | Yes | ≈ $6/month (0.1 CPU, 256 MB) + $0.30/GB storage + $7/month web service ≈ $13–15/month | Card required |
| Supabase Free ([pricing](https://supabase.com/pricing)) | No: 500 MB | $0 | Pauses after a week of inactivity |

Backend hosts:

| Option | CPU / memory | Cost | Caveats |
|---|---|---|---|
| Azure App Service, Linux **B1** | 1 core, 1.75 GB, always on | $0.018/h ≈ $13.1/month, paid from the Azure for Students credit (no card) | ~7 months of the $100 credit; can be stopped when not needed |
| Azure App Service F1 (always free) | Shared, 60 CPU-minutes/day, no always-on | $0 | Cold starts; daily CPU quota (long-career statistics cost a few CPU-seconds each) |
| Render Free web service ([free tier](https://render.com/docs/free), [compute](https://render.com/docs/compute-plans)) | **0.1 CPU**, 512 MB | $0 | Spins down after 15 min idle, ~1 min cold start; 0.1 CPU makes long-career statistics (2–5 s on a laptop) potentially 20–50 s |
| Render Starter | 0.5 CPU, 512 MB | ≈ $7/month | Card required |
| Azure Container Apps (consumption) | configurable vCPU/memory per replica, scale to zero | First 180,000 vCPU-s, 360,000 GiB-s and 2 M requests per month free ([pricing](https://azure.microsoft.com/en-us/pricing/details/container-apps/)); then $0.000024/vCPU-s (Central India) from credit | Needs a container image and registry (no Docker here yet); cold starts when scaled to zero |

Frontend: **Vercel Hobby** ([plan](https://vercel.com/docs/plans/hobby)) — free, non-commercial,
100 GB/month data transfer; external rewrites can proxy `/api/*` to the backend
([rewrites](https://vercel.com/docs/rewrites)) and forward the visitor IP (`x-real-ip`). Usage
over the Hobby limits pauses the feature; it is not billed.

## Recommendation

1. **Database: Azure Database for PostgreSQL Flexible Server, B1MS, PostgreSQL 18, Central
   India, via Azure for Students** — holds the full 0.93 GB with 30 GB to spare, no card, $0 for
   12 months, same major version as local (dump/restore is exact).
2. **Backend: Azure App Service (Linux, Python 3.11), same region** — B1 for responsive pages
   (≈ $13/month from the student credit) or F1 at $0 with cold starts and a daily CPU quota.
   Same region as the database keeps query latency low.
3. **Frontend: Vercel Hobby** with `/api/*` proxied to the backend (same-site cookies, no CORS
   in the browser).

If Azure for Students is not available: Neon Launch (database, usage-based, card) + Render
Starter (backend, $7/month) + Vercel Hobby is the low-cost alternative. Fitting the free Neon
tier would require reducing the dataset or dropping integrity indexes, which is a trade-off for
the project owner to decide (not done).

## Configuration

Production values are set only in the providers' dashboards (never in Git, `.env.example`,
`VITE_*` variables, logs or this document). Generate secrets locally, e.g.
`python -c "import secrets; print(secrets.token_urlsafe(48))"`, and paste them directly into the
dashboard.

Backend (App Service / Render environment variables):

| Variable | Value |
|---|---|
| `APP_ENV` | `production` (enforces the checks below; disables `/docs`) |
| `DATABASE_URL` | Provider connection string with `sslmode=require` (`postgres://` and `postgresql://` are accepted) |
| `JWT_SECRET` | Random, ≥ 32 characters, **persistent** (changing it logs everyone out) |
| `TRUSTED_PROXY_SECRET` | Random, ≥ 32 characters; the same value as Vercel's `ORIGIN_SECRET` |
| `CLIENT_IP_HEADER` | `x-real-ip` (set by Vercel; trusted only with the secret above) |
| `CORS_ORIGINS` | The public site origin, e.g. `https://<project>.vercel.app` (used by the Origin check on account writes) |
| `AUTH_COOKIE_SAMESITE` | `lax` (default; correct with the same-site proxy) |
| `AUTH_COOKIE_SECURE` | leave empty (Secure is forced in production) |
| `LOG_LEVEL` | `info` |

Frontend (Vercel project settings): root directory `frontend`, build command `npm run build`,
output `dist`, `VITE_API_BASE_URL` **empty** (same-origin `/api`), and the environment variable
`ORIGIN_SECRET` (used by `vercel.json`, never exposed to the browser). Copy
[`deploy/vercel.example.json`](../deploy/vercel.example.json) to `frontend/vercel.json` and set
the backend host.

Backend start command: `python -m uvicorn app.main:create_app --factory --host 0.0.0.0
--port $PORT --workers 2` (App Service: port `8000`; Render: `$PORT`). Health check path:
`/health/ready` (stays reachable without the proxy secret). Python 3.11, build with
`pip install -r requirements.txt` from `backend/`.

### How the production security settings fit together

- Session cookies are `HttpOnly`, `Secure` (forced when `APP_ENV=production`) and `SameSite=Lax`;
  because the browser talks only to the Vercel origin, they are first-party cookies.
- CSRF: account writes need `X-CSRF-Token` (HMAC of the session) and an allowed `Origin`.
- Rate limits per IP use `CLIENT_IP_HEADER` **only** for requests carrying the correct
  `X-Origin-Secret`; requests to the backend host that bypass Vercel are refused with 403
  (`direct_access_forbidden`), so the IP header cannot be forged. Without this configuration the
  socket peer is used (behind a platform proxy all visitors may share one address, which makes the
  per-IP limit stricter but never weaker).
- Every `/api` response carries `Cache-Control: no-store`, so the CDN never caches personal data.

## Database transfer (after approval)

The production database is created from the verified local database rather than re-imported, so
match IDs, hashes, the import history (`requested_from`) and similarity features are identical.
Account data from development is **not** copied.

```powershell
# 1. Dump cricket data only (prompted for the local password; file is gitignored)
pg_dump --format=custom --no-owner --no-privileges `
  --exclude-table-data=users --exclude-table-data=user_sessions `
  --exclude-table-data=refresh_tokens --exclude-table-data=auth_attempts `
  --exclude-table-data=favorite_players --exclude-table-data=saved_comparisons `
  --host localhost --username cricket_app --dbname cricket_intelligence --file cricket_data.dump

# 2. Restore into the empty production database (connection details from the provider; the
#    password is prompted, not typed on the command line)
pg_restore --no-owner --no-privileges --exit-on-error `
  --host <server>.postgres.database.azure.com --username <admin> --dbname cricket_intelligence `
  cricket_data.dump
```

Then verify (read-only, URLs from environment variables set only in that terminal session):

```powershell
cd backend
$env:SOURCE_DATABASE_URL = "<local URL>"; $env:TARGET_DATABASE_URL = "<production URL>"
python scripts/compare_databases.py              # row counts, revision 0005, match fingerprint
$env:DATABASE_URL = $env:TARGET_DATABASE_URL
python -m app.services.stats.reconcile           # internal checks must be 0 failures
python -m alembic current                        # 0005 (head)
```

Alternative without a dump: `python -m alembic upgrade head` against production, then
`python -m app.ingest import --from 2000-01-01` and `python -m app.services.similarity build`
from a local machine (≈ 45 minutes; same result, new row IDs).

Future migrations: run `python -m alembic upgrade head` against production from a local
terminal **before** deploying code that needs them. The API does not check the schema revision
itself (the importer does), so deploying code ahead of its migration causes errors.

## Updating data and similarity features

1. Locally: `python -m app.ingest download --update`, then
   `python -m app.ingest import --from 2000-01-01`, check the report and run reconciliation.
2. Against production (from a local terminal with `DATABASE_URL` set to production for that
   session only): run the same `import`, then `python -m app.services.similarity build`.
3. The API compares the match count stored with the similarity build against the current count;
   if they differ, `/players/{id}/similar` returns `features_stale: true` and the website shows a
   visible warning ("These similarity results are out of date…") above the results, so stale
   results are never presented silently. Rebuilding clears it.

## Verifying a deployment and measuring performance

```bash
cd backend
python scripts/check_deployment.py --site https://<frontend> --api https://<backend> \
  --expect-direct-forbidden --expect-matches 7118 --auth --runs 3 --json live-check.json
```

It checks health/readiness, refusal of direct API access, deep links (`/players/...`,
`/compare`, `/saved`), coverage (7,118 matches, pre-2005 data, `requested_from`), search,
historical statistics, comparison, matchup, scorecard, similar players (not stale), 404 envelope
and `no-store`; with `--auth` it registers a throwaway account and checks cookie flags, CSRF,
favourites, saved comparisons, refresh and logout. It then times representative requests (first
call and median), including the long-career statistics that take 2–5 s locally, so production
latency is measured rather than assumed.

## Troubleshooting

| Symptom | Likely cause |
|---|---|
| Every API call returns 403 `direct_access_forbidden` | `ORIGIN_SECRET` (Vercel) and `TRUSTED_PROXY_SECRET` (backend) differ, or `vercel.json` is missing the transform |
| Login works but the next request is logged out | `VITE_API_BASE_URL` was set (browser calls the backend host directly, cookies become cross-site); leave it empty |
| 403 `origin_not_allowed` on account writes | `CORS_ORIGINS` does not list the exact site origin |
| `/health/ready` returns 503 | Database unreachable: firewall rule / `sslmode=require` / credentials |
| Startup error about `JWT_SECRET` or `TRUSTED_PROXY_SECRET` | Missing or shorter than 32 characters in production |
| Similar players shows the out-of-date warning | Matches imported without `python -m app.services.similarity build` |
| First request after idle is very slow | Scale-to-zero / sleeping tier cold start |

## Security checklist

- No secrets in Git, `VITE_*` variables or docs; `.env`, dumps and data are gitignored.
- HTTPS only (both providers terminate TLS); Secure cookies forced in production.
- Backend reachable for `/api` only through the frontend proxy (origin secret).
- Database: provider firewall limited to the backend (and, temporarily, the admin's IP during
  the transfer); TLS required.
- Rate limits on login/registration use the real visitor IP.
