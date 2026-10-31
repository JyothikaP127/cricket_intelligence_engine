# Deployment

Status: **deployed and verified live** (first release 2026-10-17; IPL added 2026-10-18; Batter vs
Bowler, account management and the first automatic Cricsheet update 2026-10-31).

| Part | Deployed from | Notes |
|---|---|---|
| Backend (App Service) | commit `0867e20` (2026-10-31) | zip of `app/`, `alembic/`, `alembic.ini`, `requirements.txt`, `pyproject.toml` |
| Frontend (Vercel) | commit `0867e20` (2026-10-31) | deployment `dpl_E4cwQ4ZiDqFo7YDVZfKMNzALCDeF` |
| Database schema | Alembic `0007` (head) | Test 897, ODI 2,607, T20I 3,645 and IPL 1,243 matches (8,392 in total, after the 2026-10-31 update) |

- Website: **https://cricket-intelligence-xi.vercel.app** (Vercel Hobby)
- API: `https://ci-cricket-api.azurewebsites.net`, which only accepts `/api` requests that come
  through the website; health endpoints are public.

Any action that could cause an out-of-pocket charge (payment method, paid subscription, trial,
upgrade, removing the spending limit) needs separate, explicit approval from the project owner.

## Live deployment

All Azure resources are in subscription "Azure for Students" (spending limit **On**, no payment
method), resource group `rg-cricket-intelligence`, region **India South Central**
(`indiasouthcentral`). The university's Azure policy only allows `indonesiacentral`,
`koreacentral`, `indiasouthcentral`, `eastasia` and `uaenorth`, so Central India could not be used.

| Resource | Name | Configuration | Cost |
|---|---|---|---|
| PostgreSQL Flexible Server | `ci-cricket-db` | Burstable Standard_B1ms, PostgreSQL 18.6, 32 GB Premium SSD (P4), auto-grow off, 7-day locally redundant backups, no HA, no geo-backup, no replicas, TLS required. Database `cricket` owned by the app role `ci_app`; the admin login is used only for maintenance | Student free allowance (750 h B1MS + 32 GB storage + 32 GB backup, 12 months) |
| App Service plan | `asp-cricket-intelligence` | Linux B1, 1 instance | $0.018/h ≈ $13.14/month from the $100 student credit (≈ 7.5 months) |
| Web app | `ci-cricket-api` | Python 3.11, Always On, HTTPS only, TLS ≥ 1.2, FTP/basic publishing off, health check intended to be `/health/ready` (see "Known issues"), start command below | included in the plan |
| Vercel project | `cricket-intelligence` (team `jyothika3`) | Hobby; `frontend/vercel.json` proxies `/api/*` to the web app with the origin secret; env var `ORIGIN_SECRET` (Production, sensitive) | $0 |

Database firewall: one rule per App Service outbound IP (31 `appsvc-*` rules). There is no
"allow all Azure services" rule and no rule for any personal IP. To run maintenance from a laptop
(migrations, imports, similarity rebuilds), add a temporary rule for that IP and delete it
afterwards:

```bash
az postgres flexible-server firewall-rule create -g rg-cricket-intelligence --server-name ci-cricket-db \
  --name admin-temp --start-ip-address <your-ip> --end-ip-address <your-ip>
az postgres flexible-server firewall-rule delete -g rg-cricket-intelligence --server-name ci-cricket-db \
  --name admin-temp --yes
```

If the App Service plan is ever scaled or moved and its outbound IPs change
(`az webapp show -g rg-cricket-intelligence -n ci-cricket-api --query possibleOutboundIpAddresses`),
add rules for the new IPs, or `/health/ready` will report the database unavailable.

Secrets (database passwords, `JWT_SECRET`, `TRUSTED_PROXY_SECRET`/`ORIGIN_SECRET`) were generated
locally and written straight into the App Service settings and the Vercel environment. They are
not stored anywhere else. To rotate one:
- Database password: `az postgres flexible-server update --admin-password`, or `ALTER ROLE ci_app PASSWORD` followed by updating `DATABASE_URL`.
- `TRUSTED_PROXY_SECRET`: set the new value on both sides (App Service and Vercel), then redeploy Vercel.
- `JWT_SECRET`: changing it logs everyone out.

Stopping the web app does **not** stop the B1 charge; only deleting the App Service plan does.
When the student credit runs out or the 12-month offer ends, Azure disables the subscription
(the site goes offline) rather than charging, unless it is renewed or upgraded.

## What has to be hosted

| Part | Needs |
|---|---|
| Frontend | Static Vite build (`frontend/dist`), HTTPS, SPA fallback for client-side routes, a same-site `/api` proxy (keeps session cookies first-party and `SameSite=Lax`) |
| Backend | Python 3.11 FastAPI app (`uvicorn app.main:create_app --factory`), outbound access to PostgreSQL, a health check on `/health/ready` |
| Database | PostgreSQL 16–18. Production holds **959 MB** since the IPL import (2026-10-18; 881 MB before). Before the IPL import the local database had 943 MB `pg_database_size`, of which 470 MB table data and 464 MB indexes (`deliveries` alone 410 MB data + 415 MB indexes). It grows with every Cricsheet update (≈ 60–70 MB per year: the 2,627 matches from 2023-01 to 2026-10 took 239 MB) and with account activity |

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

This was the recommendation before provisioning. It was approved and deployed in India South
Central instead of Central India, because of the subscription's region policy (see above).

1. **Database: Azure Database for PostgreSQL Flexible Server, B1MS, PostgreSQL 18, via Azure for
   Students** — holds the full 0.93 GB with 30 GB to spare, no card, $0 for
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

Frontend (Vercel): `frontend/vercel.json`, created from
[`deploy/vercel.example.json`](../deploy/vercel.example.json), sets the framework (`vite`), build
command, output directory `dist` and the `/api` proxy. A project created with
`vercel project add` has no framework preset, so without these settings the build looks for
`build/` and fails. `VITE_API_BASE_URL` stays **empty** (same-origin `/api`). The environment
variable `ORIGIN_SECRET` is used only by `vercel.json` and never reaches the browser. Deploy
from `frontend/` with `vercel deploy --prod`. Vercel Hobby only accepts deployments whose latest
Git commit author email belongs to the Vercel account (this repository uses
`jyothikap@iisc.ac.in`); otherwise the deployment is "Blocked".

Backend start command (App Service "startup command"):
`python -m uvicorn app.main:create_app --factory --host 0.0.0.0 --port ${PORT:-8000} --workers 2`.
App settings also include `SCM_DO_BUILD_DURING_DEPLOYMENT=true`, so App Service runs
`pip install -r requirements.txt` on deploy. Health check path: `/health/ready` (reachable
without the proxy secret). Deploy the backend as a zip of `app/`, `alembic/`, `alembic.ini`,
`requirements.txt` and `pyproject.toml` (no `.venv`, tests or caches):
`az webapp deploy -g rg-cricket-intelligence -n ci-cricket-api --src-path backend.zip --type zip`.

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

## Database transfer

The production database was created from the verified local database rather than re-imported, so
match IDs, hashes, the import history (`requested_from`, `import_runs`, `import_issues`) and the
similarity features are identical. Account data from development was **not** copied.

On Azure the `public` schema belongs to `azure_pg_admin`. Before restoring as the app role, run
these as the admin:

```sql
CREATE ROLE ci_app LOGIN PASSWORD '...';
GRANT ci_app TO <admin>;
CREATE DATABASE cricket OWNER ci_app;
GRANT USAGE, CREATE ON SCHEMA public TO ci_app;
```

Then restore with `--username ci_app --dbname cricket`, so the app role owns every table, and
run `ANALYZE`.

Result on 2026-10-17:
- The dump was 47 MB and took 2.5 minutes to restore.
- Production holds 881 MB, with all 28 tables, 51 indexes and 278 constraints.
- `compare_databases.py` reported "IDENTICAL cricket data".
- Reconciliation passed for 7,118 matches and 15,729 innings with 0 internal failures, and showed only the two documented source discrepancies.
- The Alembic revision is `0005 (head)`.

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
terminal **before** deploying code that needs them (the IPL rollout below is a worked example). The API does not check the schema revision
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

## Automatic Cricsheet updates

**Status: live.** Daily at 02:17 UTC since the owner set `CRICSHEET_UPDATES_ENABLED=true` on
2026-10-31 (first scheduled run 2026-11-01), after the supervised update recorded below. What the update does,
its checks and its audit trail: [data-sources.md §7a](data-sources.md#7a-automatic-updates).

### Scheduler: GitHub Actions

`.github/workflows/cricsheet-update.yml` runs `python -m app.ingest update` daily at 02:17 UTC
(`SCHEDULE_CRON` in `backend/app/ingest/update.py`; a test keeps the two in sync) and on demand
(**Actions → Cricsheet update → Run workflow**, with optional formats and "check only").

- **Two switches.** *Scheduled* runs happen only when the repository variable
  `CRICSHEET_UPDATES_ENABLED` is `true`. *Manual* runs (Run workflow) always run, so a supervised
  update needs no schedule; starting one needs write access to the repository. To stop scheduled
  updates, set the variable to `false` (or delete it) or disable the workflow in the Actions tab.
  Turning it off never affects the website or the data already imported.
- **No overlap.** The workflow's `concurrency` group queues a second run, and the database
  advisory lock also stops a manual run from overlapping (exit code 3, reported as a notice).
- **Time limits.** The update stops itself after 75 minutes (`--timeout-minutes`; everything not
  yet committed is rolled back) and the job after 90.
- **Database access.** The production firewall only admits the App Service. Two options, both
  needing the owner's approval before they are set up:
  1. *Temporary rule per run* (prepared in the workflow; setup in "Azure identity for the
     workflow" below). Each run logs in to Azure with OpenID Connect (no stored password),
     removes `gha-*` rules left by a runner that died, adds `gha-<run id>-<attempt>` for its own
     IPv4 address through the REST API, waits until the rule exists, and **always** deletes it at
     the end (`if: always()`: success, failure, timeout or cancellation). The close step reports
     success only on a NotFound answer, otherwise the job fails visibly.
  2. *Run it from a trusted machine* (no GitHub setup): an administrator runs the same command
     locally with the procedure in "Running maintenance against production safely" below.
- **Secret.** `CRICSHEET_DATABASE_URL`: the app role's connection string with
  `sslmode=require`, stored only as a GitHub Actions secret (never in the workflow file, logs or
  Git). The command never prints it.

### Azure identity for the workflow (set up 2026-10-31)

**Created with the owner's approval on 2026-10-31:** provider `Microsoft.ManagedIdentity`
registered; identity `id-cricsheet-updates` (India South Central, client ID
`af8e8b33-cd29-44ee-b21d-7265ccbfe8a7`); federated credential `github-main`; custom role
"Cricket DB firewall rule operator" assigned on `ci-cricket-db` only (its only role assignment).
GitHub: the four secrets below and `CRICSHEET_DB_FIREWALL=azure`; `CRICSHEET_UPDATES_ENABLED` is
set to `true` by the owner on 2026-10-31 after the supervised update below.

**OIDC subject.** This repository uses GitHub's immutable subject format (`gh api
repos/JyothikaP127/cricket_intelligence_engine/actions/oidc/customization/sub`), which includes
the owner and repository IDs, so the credential's subject is
`repo:JyothikaP127@181403514/cricket_intelligence_engine@1422158109:ref:refs/heads/main`. The plain
`repo:<owner>/<repo>:…` form would be rejected. Renaming the repository keeps working; recreating
it would need a new subject.

Checked 2026-10-31. The IISc tenant does **not** let ordinary users register applications
(`allowedToCreateApps: false`, no directory roles), so an app registration or service principal is
not possible without the university's IT. A **user-assigned managed identity** is: it is an Azure
resource that the subscription Owner can create, it is free, and it supports GitHub OIDC
federation. The only subscription policy is "Allowed resource deployment regions" (India South
Central is allowed); there are no deny assignments; federated credentials are offered in India
South Central. No suitable identity exists to reuse (the only role assignment is the owner's; the
web app has no managed identity). `Microsoft.ManagedIdentity` is not yet registered.

Permissions: a custom role with exactly three actions, assigned on `ci-cricket-db` only. It cannot
read data, change the server's settings, stop or delete it, or touch any other resource. It can
add a firewall rule for any IP, so the federated credential trusts only workflows on this private
repository's `main` branch.

```json
{
  "Name": "Cricket DB firewall rule operator",
  "Description": "Read, add and delete firewall rules of ci-cricket-db (GitHub Cricsheet updates).",
  "Actions": [
    "Microsoft.DBforPostgreSQL/flexibleServers/firewallRules/read",
    "Microsoft.DBforPostgreSQL/flexibleServers/firewallRules/write",
    "Microsoft.DBforPostgreSQL/flexibleServers/firewallRules/delete"
  ],
  "NotActions": [], "DataActions": [], "NotDataActions": [],
  "AssignableScopes": ["/subscriptions/<subscription-id>/resourceGroups/rg-cricket-intelligence"]
}
```

Setup commands (as run; all free):

```bash
export MSYS_NO_PATHCONV=1
RG=rg-cricket-intelligence
SERVER_ID=$(az postgres flexible-server show -g $RG -n ci-cricket-db --query id -o tsv)
az provider register --namespace Microsoft.ManagedIdentity --wait
az identity create -g $RG -n id-cricsheet-updates -l indiasouthcentral
az identity federated-credential create -g $RG --identity-name id-cricsheet-updates   --name github-main --issuer https://token.actions.githubusercontent.com   --subject "repo:JyothikaP127@181403514/cricket_intelligence_engine@1422158109:ref:refs/heads/main"   --audiences api://AzureADTokenExchange
az role definition create --role-definition @cricket-db-firewall-role.json   # the JSON above
PRINCIPAL=$(az identity show -g $RG -n id-cricsheet-updates --query principalId -o tsv)
az role assignment create --assignee-object-id "$PRINCIPAL" --assignee-principal-type ServicePrincipal   --role "Cricket DB firewall rule operator" --scope "$SERVER_ID"
az identity show -g $RG -n id-cricsheet-updates --query clientId -o tsv   # → AZURE_CLIENT_ID
```

GitHub settings (Settings → Secrets and variables → Actions):

| Name | Kind | Value |
|---|---|---|
| `CRICSHEET_DATABASE_URL` | secret | The App Service `DATABASE_URL` (`ci_app`, `sslmode=require`), copied without printing |
| `AZURE_CLIENT_ID` | secret | The managed identity's client ID |
| `AZURE_TENANT_ID` | secret | The IISc tenant ID |
| `AZURE_SUBSCRIPTION_ID` | secret | The Azure for Students subscription ID |
| `CRICSHEET_DB_FIREWALL` | variable | `azure` |
| `CRICSHEET_UPDATES_ENABLED` | variable | unset until the supervised run succeeded; then `true` |

The three IDs are identifiers, not credentials, but the workflow reads them as secrets so they are
masked in logs. To remove everything again: delete the role assignment, the custom role and the
identity, and the GitHub secrets and variables.

**Pricing (checked 2026-10-31).** The repository is private. GitHub Free includes about
**2,000 Linux minutes per month** for private repositories (expressed as $12 of included usage);
when it is used up, jobs are **blocked, not billed**, because the account has no payment method.
A no-change run takes about 1–2 minutes (setup, install, conditional requests: the local test
took 9 s); a day with new matches about 5 minutes (the local test with 31 new matches, all
archives downloaded and three similarity rebuilds took under 4 minutes). Expected use: roughly
40–90 minutes a month, well inside the allowance. Scheduled runs can start late at busy times,
and GitHub disables schedules in **public** repositories after 60 days without activity (not an
issue for this private repository).

**Azure resource use.** No new resource and no plan change. Each update writes about
120 KB per new match (the database grew from 881 to 959 MB for 1,243 IPL matches) and uses a
few minutes of the existing B1ms server's CPU; downloads go from Cricsheet to the GitHub runner,
not through Azure. Option 1 uses an Azure AD app registration and firewall rules, which are free.
Expected extra cost: **$0**.

### Manual update and status

```bash
cd backend
python -m app.ingest status            # last attempt/success, running?, matches added, failures,
                                       # pending source changes, next scheduled check, versions
python -m app.ingest update            # same as the scheduled run (records trigger "manual")
python -m app.ingest update --check-only    # report changed archives; import nothing
python -m app.ingest changes list      # Cricsheet revisions of imported matches awaiting a decision
python -m app.ingest changes apply <id> --by "<name>" --note "<why>"
python -m app.ingest changes dismiss <id> --by "<name>" --note "<why>"
```

There is deliberately **no HTTP endpoint** that starts a download or import. Triggering an update
needs either write access to the GitHub repository (workflow dispatch) or the production database
credentials, so anonymous users cannot start one, and no admin role or CSRF-protected admin API
had to be added. Exit codes: 0 success (including "no changes"), 1 failed, 2 configuration error,
3 another update is running.

### Failures and recovery

- **Download, archive or licence problems** fail the run before anything is written.
- **Validation failures** of single new matches are reported (`import_issues`) and skipped; the
  rest are imported.
- **Reconciliation or identity failures, timeouts and crashes** roll back the whole import: the
  website keeps showing the previous, consistent data. A killed run is marked `abandoned` by the
  next one. Fix the cause and run `update` again: it picks up exactly the same new matches.
- **Similarity rebuild failures** leave correct statistics and a visible "out of date" note on
  similar players; run `python -m app.services.similarity build --formats <f>`.
- **Backups.** Azure keeps 7 days of point-in-time backups of `ci-cricket-db` (included). An
  automatic import only adds rows; a source change is applied only after a human decision.
  Before applying a material source change in production, take the read-only snapshot described
  below. A point-in-time restore creates a new server (cost: needs explicit approval).

## First automatic Cricsheet update (2026-10-31)

Both runs were started by the owner with **Run workflow** on `main` (`4756690`); the daily schedule
stayed off (`CRICSHEET_UPDATES_ENABLED` unset).

1. **Check only** ([run 41176113047](https://github.com/JyothikaP127/cricket_intelligence_engine/actions/runs/41176113047),
   74 s). OIDC login as `id-cricsheet-updates`, rule `gha-41176113047-1` opened and removed
   (confirmed NotFound), database reached; all four archives reported changed since the
   October import; nothing imported (update run #1).
2. **Update** ([run 41176283513](https://github.com/JyothikaP127/cricket_intelligence_engine/actions/runs/41176283513),
   7 min 27 s; update run #2, import run 7):
   - Archives (Last-Modified, SHA-256 prefix): tests 2026-10-25 `cb8593cdad57`, odis 2026-10-25
     `8518aa42ff38`, t20is 2026-10-25 `691f1f42b86c`, ipl 2026-10-07 `6fe9142db9e1`, people
     2026-10-25 `ffacf43c141d`, names 2026-10-07 `cde5292c15be`.
   - 32 new match files, 8,361 unchanged (every stored hash matched), 0 changed at source.
   - **31 imported** (ODI 11, 2026-10-15 to 25; T20I 19, 2026-10-14 to 25; Test 1, 2026-10-18), the
     same 31 as the local rehearsal. **1 rejected**: T20I `1229824` ("a player is listed for both
     teams" in the Cricsheet file), recorded in `import_issues`, as locally.
   - Reconciliation of the new matches inside the import transaction: 0 internal failures, 0
     source discrepancies; identity checks passed.
   - Similar Players rebuilt for Test (897), ODI (2,607) and T20I (3,645); IPL unchanged.
   - Rule `gha-41176283513-1` removed; no database URL in either log.
3. **Independent checks** (from a local terminal through `admin-temp`, then deleted):
   - Matches 8,361 → 8,392; IPL 1,243 and its 295,732 deliveries unchanged; 0 duplicate source
     IDs; users, favourites and saved comparisons unchanged; database 959 → 963 MB.
   - `reconcile`: 8,392 matches, 18,305 innings, 0 internal failures; only the two known source
     discrepancies (1457218 target, 1495657 margin). `reconcile --format IPL`: 2,514 innings, 0
     failures. `check_ipl_identities.py`: OK. Identical to the local rehearsal.
   - `check_deployment.py --expect-matches 8392`: 28/28; similarity not stale; Batter vs Bowler
     figures unchanged.
4. **Note:** `import_runs.finished_at` of run 7 equals its `started_at` because both are set in
   the update's single transaction (`now()` is the transaction time); `data_update_runs` has the
   real times.

## Account management release record (2026-10-31)

Deployed with the owner's approval: migration `0007`, backend and frontend from `0867e20`.
Password-reset email stays **disabled** (no `EMAIL_*`/`SMTP_*` settings), so
`POST /auth/password-reset/request` answers 503 `email_unavailable` ("not available yet") and
creates no token.

1. **Pre-checks.** `main` = `origin/main` = `0867e20`. Backend: ruff, format, 447 tests.
   Frontend: typecheck, lint, Prettier, 101 tests, build. OpenAPI and the generated client had no
   drift. On the local test database: `0006 → 0007 → 0006 → 0007` and `alembic check` (no diff).
   The backend zip was `git archive` of `0867e20` (96 files: the 91 of `15d8f9f` plus the five new
   modules; no tests, caches, `.env` or credentials; requirements unchanged). Azure: subscription
   Enabled, spending limit On, credit US$100.00 (costs not yet reported), server Ready, 7-day
   point-in-time restore from 2026-10-24. Production: revision `0006`, 8,361 matches.
2. **Migration** `0006 → 0007` through `admin-temp`, as `ci_app`. Afterwards only the three new
   (empty) tables differed from the snapshot. Every other row count, the matches and deliveries
   per format and the similarity builds were identical; the database stayed at 959 MB.
3. **Backend** deployed from `0867e20` (OneDeploy succeeded). `/health/ready` ready; anonymous
   `/me/*` writes 401; password reset 503 `email_unavailable`.
4. **Frontend** deployed with `vercel deploy --prod` (`dpl_E4cwQ4ZiDqFo7YDVZfKMNzALCDeF`, Ready,
   aliased to `cricket-intelligence-xi.vercel.app`).
5. **Verification.** `check_deployment.py` 28/28. Batter vs Bowler unchanged (Kohli v Anderson
   Test 305 runs, SR 42.96, 7 dismissals; Kohli v Bumrah IPL 159, SR 147.2, 5 dismissals; T20I
   0 balls). `--auth` now also changes the password (a second login must end) and deletes its
   throwaway account (old cookies must be refused); it passed against a local API. The live
   `--auth` run is the owner's, because it creates an account.
6. **Firewall:** `admin-temp` deleted; the 31 `appsvc-*` rules remain.

Rollback: redeploy `15d8f9f` (backend zip and frontend); it works with `0007`. Only if `0007`
itself must go: `alembic downgrade 0006` (drops the three tables, reset tokens and update
history).

### Original release plan

1. Snapshot production (revision `0006`, counts per table), then with the temporary `admin-temp`
   rule: `python -m alembic upgrade head` (0006 → 0007: three new tables and one widened CHECK
   constraint; no existing row changes). The 0006 code keeps working on 0007, so the migration
   can go first.
2. Deploy the backend zip, then the frontend (`vercel deploy --prod`).
3. App Service settings: leave `EMAIL_BACKEND` unset (= disabled) until a provider is approved;
   then add `EMAIL_BACKEND=smtp`, `EMAIL_FROM`, `SMTP_*` and
   `PUBLIC_SITE_URL=https://cricket-intelligence-xi.vercel.app`.
4. Verify with `check_deployment.py` and the owner's `--auth` run; delete `admin-temp`.
5. Optional, separately approved: enable the scheduled updates (above).

Rollback: redeploy the previous backend and frontend; the extra tables are harmless to older
code. `alembic downgrade 0006` drops them (and any reset tokens and update history) and removes
the new rate-limit rows first.

## Running maintenance against production safely

Commands that need the production database (migrations, imports, similarity builds,
reconciliation, `compare_databases.py`) run from a local terminal:

1. Add the temporary firewall rule `admin-temp` for your own IP (see "Live deployment").
2. Put the production `DATABASE_URL` into the environment of **that one command only**, for
   example by reading it from the App Service settings
   (`az webapp config appsettings list ... --query "[?name=='DATABASE_URL'].value | [0]" -o tsv`)
   into a shell variable inside a small wrapper script that then runs the command. Never echo it,
   write it to a file, paste it into chat or put it on the command line. Environment variables
   override the local `.env`, so the local file stays unchanged.
3. Take a read-only snapshot first (revision, match and delivery counts per format, row counts per
   table, database size), so every later step can be compared against it.
4. Delete `admin-temp` as soon as the work is done and confirm that only the 31 `appsvc-*` rules
   remain.

In Git Bash, run `export MSYS_NO_PATHCONV=1` before `az` commands that take paths or resource
IDs. Otherwise Git Bash rewrites arguments that start with `/`, for example `/health/ready`
becomes `C:/Program Files/Git/health/ready`.

## IPL rollout record (2026-10-18)

Each step was checked before the next one started.

1. **Pre-checks.**
   - Local: backend tests, frontend tests, lint, format, type check and build passed.
   - Archive: the SHA-256 of `ipl_male_json.zip` matched the manifest.
   - Compatibility: the previous release (`a069684`) was tested against schema `0006` with IPL
     data and worked, so a code rollback stays possible.
   - Azure: the subscription is enabled and the spending limit is on.
2. **Migration** `0005 → 0006`. It only widens three format check constraints
   (`ck_matches_format_valid`, `ck_player_format_features_format_valid`,
   `ck_saved_comparisons_format_valid`). Afterwards, all 28 tables and every row count were the
   same as in the snapshot, and `check_deployment.py --expect-matches 7118` passed.
3. **Backend** deployed from `fe5cd80`. Health was ready, 24/24 checks passed, `format=ipl`
   returned 0 matches, and Kohli's international totals were unchanged.
4. **Import:** `python -m app.ingest import --formats ipl --all-dates`. It took about 50 minutes,
   and the archive hash was checked again first.
   - Results: 1,243 inserted, 0 rejected, 295,732 deliveries, 0 errors. The 6 warnings are all
     the documented `retired out` dismissal kind.
   - Test, ODI and T20I match and delivery counts, people, users, favourites and saved
     comparisons were unchanged.
   - Teams went from 111 to 130 and the database from 881 MB to 959 MB.
5. **Derived data and checks.**
   - `similarity build --formats ipl`: 816 IPL players.
   - `reconcile --format IPL`: 2,514 innings, 0 internal failures, and all 1,201 targets, 545
     margins and 16 ties check out.
   - `check_ipl_identities.py`: 809 players, all in the register, and no shared ESPNcricinfo IDs.
   - `compare_databases.py`: local and production have **IDENTICAL** cricket data at revision
     `0006`.
6. **Firewall:** `admin-temp` was deleted, and 31 `appsvc-*` rules remain.
7. **Frontend** deployed with `vercel deploy --prod`.
8. **Live verification** found that `coverage.requested_from` had become empty. The import target
   was taken from every import, including the IPL-only one with no start date. This was fixed in
   `9b51715` (IPL-only imports are now ignored, with a regression test). The backend was
   redeployed without touching the database, and `requested_from` is `2000-01-01` again.

## Batter vs Bowler release record (2026-10-31)

A code-only release: no migration, data import, firewall rule, setting or resource change. The
schema stays `0006`. The previous production code was backend `9b51715` and the frontend built
after the Cricket Atlas rename (`02f6f17`).

1. **Pre-checks.** `main` = `origin/main` = `15d8f9f`. The backend zip was byte-identical to
   `git archive` of `15d8f9f` (106 files; no tests, caches, `.env` or credentials). Locally:
   405 backend tests, 94 frontend tests, lint, format, type check, build and an unchanged
   OpenAPI export; the page was checked in a real (headless) Chrome at 390, 768 and 1280 px.
2. **Backend** deployed from `15d8f9f` (`az webapp deploy`, status `RuntimeSuccessful`).
   `/health/ready` was ready. `/matchups` kept every field of the previous response, including
   the compact `stats` block, so the old frontend kept working until step 3.
3. **Frontend** deployed with `vercel deploy --prod` (deployment
   `dpl_56V2zTdtBjvTWvSTpAaQxeSqhdUG`, Ready, aliased to `cricket-intelligence-xi.vercel.app`).
4. **Live verification.** `check_deployment.py` passed 28/28 (matchup median 0.40 s). In the
   browser, the live figures matched the local SQL-checked results: Kohli v Anderson Test 305
   off 710, 7 dismissals; Kohli v Malinga ODI 225 off 218, 243 conceded; Kohli v Bumrah IPL 159
   off 108, 5 dismissals, 2 super-over balls excluded; Kohli v Bumrah T20I 0 balls with rates
   shown as "—"; Smith v Anderson Test 479 off 1,086, 8 credited dismissals and 1 run out listed
   separately. Pickers, filters, shareable URLs, empty/loading/error/retry states, photos and
   credits, Player vs Player and the other pages also worked, with no console errors. The `--auth`
   run (it creates a test account) is left to the project owner.

## Recovery procedure

When something fails, stop and inspect the current state before retrying. Prefer the least
destructive option, and never roll back automatically.

| Problem | Safest recovery |
|---|---|
| A backend release misbehaves | Redeploy the previous good commit as a zip (`git archive --format=zip -o backend.zip <commit>:backend app alembic alembic.ini requirements.txt pyproject.toml`, then `az webapp deploy ...`). Releases from `a069684` onward work with schema `0006`. Check any older commit against `0006` first. The release before Batter vs Bowler was `9b51715`. Its `/matchups` lacks the fields the new Batter vs Bowler page needs, so if both parts are reverted, roll back the frontend first. |
| A frontend release misbehaves | Vercel keeps earlier deployments. Use `vercel rollback` (or `vercel promote <deployment-url>`), or deploy an earlier commit from `frontend/`. |
| A migration fails part-way | PostgreSQL DDL is transactional, so Alembic rolls back a failed migration. Check `alembic current` and the format constraints before running anything again. |
| An import fails part-way | Imports are per-match transactions and idempotent. Read the `import_runs` / `import_issues` rows and the report, then run the same import again: unchanged matches are skipped. |
| IPL data must be removed | **Never run `DELETE FROM matches WHERE format='IPL'` automatically.** First inspect the foreign keys in the target database (`pg_constraint`). Locally, `matches` cascades to innings, deliveries, wickets, wicket_fielders, match_players, match_officials and match_awards. `player_format_features` and `similarity_builds` rows for IPL are separate, and IPL-only `teams` would remain (NO ACTION). Saved comparisons may use the `ipl` format. This needs the owner's explicit approval. |
| Schema `0006` must be undone | Rarely needed, because older code works with `0006`. The downgrade re-adds the old checks as `NOT VALID`, so it does not touch existing rows. |
| Data is lost or corrupted | Azure keeps 7 days of point-in-time backups. A restore always creates a **new** server, which costs money, so it needs the owner's explicit approval. |

## Verifying a deployment and measuring performance

```bash
cd backend
python scripts/check_deployment.py --site https://<frontend> --api https://<backend> \
  --expect-direct-forbidden --expect-matches 8392 --expect-ipl-matches 1243 \
  --auth --runs 3 --json live-check.json
```

It checks health/readiness, refusal of direct API access, deep links (`/players/...`,
`/compare`, `/saved`), coverage (the match total, the IPL count and its 2008 start, pre-2005
data, `requested_from`), that unfiltered statistics are international only and IPL statistics
are served separately, search,
historical statistics, comparison, matchup, scorecard, similar players (not stale), 404 envelope
and `no-store`; with `--auth` it registers a throwaway account and checks cookie flags, CSRF,
favourites, saved comparisons, refresh and logout. It then times representative requests (first
call and median), including the long-career statistics that take 2–5 s locally, so production
latency is measured rather than assumed.

Live results, 2026-10-17, measured through the Vercel site from the IISc network:
- All 23 non-account checks passed.
- Medians of 3 runs:
  - Search, profile, form, matchup, scorecard, similar players and coverage: 0.3–0.8 s.
  - Kohli's ODI statistics for 2008–09: 0.5 s.
  - Splits: 2.9 s.
  - Longest Test career statistics: 4.1 s.
  - All-formats statistics: 4.3 s.
  - Test comparison: 4.4 s.
- First calls after a restart are slower (up to 19 s for a Test comparison) while the
  database's cache warms up.

Live results, 2026-10-18, after the IPL rollout (backend `9b51715`, no `--auth`):
- All 28 checks passed: 8,361 matches, 1,243 IPL, and `requested_from` 2000-01-01.
- Medians of 2 runs:
  - Search, profile, form, match history, matchup, scorecard, similar players and coverage:
    0.3–0.7 s.
  - Splits: 2.6 s.
  - Longest Test career statistics: 2.7 s.
  - All-formats statistics: 4.0 s.
  - Test comparison: 4.2 s.
- Spot checks:
  - Kohli: Test 123, ODI 314 and T20I 118 matches, 555 in all formats, and IPL 282 kept
    separate. In IPL 2016 he scored 973 runs with 4 hundreds.
  - Match lists: IPL 2020 has 60 matches, and the default list has 7,118 international matches.
  - Filters: a `season` with a non-IPL format returns 422, and there are 19 IPL franchises.

The `--auth` checks register a throwaway account (`deploy-check-…@example.com`). The project owner
runs them, and they leave that test account in the production database.

## Troubleshooting

| Symptom | Likely cause |
|---|---|
| Every API call returns 403 `direct_access_forbidden` | `ORIGIN_SECRET` (Vercel) and `TRUSTED_PROXY_SECRET` (backend) differ, or `vercel.json` is missing the transform |
| Login works but the next request is logged out | `VITE_API_BASE_URL` was set (browser calls the backend host directly, cookies become cross-site); leave it empty |
| 403 `origin_not_allowed` on account writes | `CORS_ORIGINS` does not list the exact site origin |
| `/health/ready` returns 503 | Database unreachable: firewall rule / `sslmode=require` / credentials |
| Startup error about `JWT_SECRET` or `TRUSTED_PROXY_SECRET` | Missing or shorter than 32 characters in production |
| Similar players shows the out-of-date warning | Matches imported without `python -m app.services.similarity build` |
| First request after idle is very slow | Scale-to-zero / sleeping tier cold start, or a cold database cache after a restart |
| Vercel deployment "Blocked: the commit author doesn't have permission" | The latest commit's author email is not an email on the Vercel account; fix the repository `git config user.email` for new commits (never rewrite history) |
| Vercel build "No Output Directory named build" | `vercel.json` is missing `framework`/`outputDirectory` (see Configuration) |
| `az webapp deploy` reports "site failed to start within 10 mins" | The health check failed because the database was unreachable (missing firewall rules); add the rules and restart the app |
| `/coverage` has `requested_from: null` after an IPL import | Backend older than `9b51715` (the import target included the IPL-only import); deploy `9b51715` or later |
| A path argument to `az` became `C:/Program Files/Git/...` | Git Bash path conversion; `export MSYS_NO_PATHCONV=1` and set it again |
| `pg_restore`: permission denied for schema public | Run the `GRANT USAGE, CREATE ON SCHEMA public` step above |
| Resource creation denied by policy | The subscription only allows certain regions (`az policy assignment list`) |

## Known issues

- **Health check path.** The web app's health-check setting is `C:/Program Files/Git/health/ready`
  instead of `/health/ready`. Git Bash rewrote the path when it was first set, and it was noticed
  on 2026-10-18. The platform's probe of that path gets a 404, but the site works and
  `/health/ready` itself reports ready. The fix is free, but it changes a production setting and
  restarts the app, so it needs the owner's approval:
  `MSYS_NO_PATHCONV=1 az webapp config set -g rg-cricket-intelligence -n ci-cricket-api --generic-configurations '{"healthCheckPath": "/health/ready"}'`.
- **Logging.** Application and HTTP logging is off on the App Service. Only platform and container
  start-up logs are kept.
- **Azure costs** were not yet reported on 2026-10-18. The credit showed US$100.00, and the cost
  APIs returned no rows, which means "not yet reported", not $0.

## Security checklist

- No secrets in Git, `VITE_*` variables or docs; `.env`, dumps and data are gitignored.
- HTTPS only (both providers terminate TLS); Secure cookies forced in production.
- Backend reachable for `/api` only through the frontend proxy (origin secret).
- Database: firewall limited to the backend's outbound IPs. The admin's IP was allowed only
  during the transfer and the IPL rollout, and was removed each time. TLS is required, and the app uses its own role, not
  the admin login.
- Rate limits on login/registration use the real visitor IP.
