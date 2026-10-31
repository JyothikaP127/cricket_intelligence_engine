# Cricket Atlas

> **Name:** the public website is called **Cricket Atlas**. The project was developed as
> "Cricket Intelligence", and its technical identifiers keep that name: the repository, the Vercel
> and Azure resources, the live URLs, package names, database names and the API's own name.

A web application for cricket player comparison, recent-form analysis,
head-to-head analysis, match exploration, favorites, and an AI assistant.

Formats: men's international **Test**, **ODI** and **T20I**, and the men's **Indian Premier
League (IPL)**, kept separate throughout the application. IPL statistics are never added to
international totals ("all formats" means Test, ODI and T20I).

> **Status:** deployed and verified live at **https://cricket-intelligence-xi.vercel.app**.
> - Hosting: a Vercel frontend, an Azure App Service backend
>   (`https://ci-cricket-api.azurewebsites.net`) and Azure PostgreSQL in India South Central. See
>   [docs/deployment.md](docs/deployment.md).
> - Data: 8,392 Cricsheet matches (2026-10-31). The 7,149 international matches are targeted from 2000-01-01:
>   Tests start 2001-12-19, ODIs 2002-06-27 and T20Is 2005-02-17. The 1,243 IPL matches cover
>   2008 to 2026, and the IPL was added on 2026-10-18.
> - Features: explainable player similarity, the statistics API, the React frontend and user
>   accounts.
>
> See the [phased plan](docs/architecture.md#phased-plan).

## Requirements
- All statistics must be calculated from verified match data.
- Clearly distinguish unavailable data from zero values.
- Keep the frontend, backend, and database maintainable and testable.
- The finished application must be deployed and accessible in production.
- Preserve development transcripts and create a standalone clickable HTML
  transcript at the end of development sessions.

## Tech stack
React · TypeScript · Vite · Tailwind CSS · Recharts · FastAPI · SQLAlchemy ·
Alembic · PostgreSQL · pytest

## Documentation
| Document | Contents |
|---|---|
| [docs/architecture.md](docs/architecture.md) | System design, decisions, repository layout, phased plan |
| [docs/data-sources.md](docs/data-sources.md) | Cricsheet datasets, licence, schema map, coverage limits, import strategy |
| [docs/statistics-definitions.md](docs/statistics-definitions.md) | How every statistic is calculated |
| [docs/api.md](docs/api.md) | Every API endpoint, parameters, responses, errors, examples |
| [docs/security.md](docs/security.md) | Accounts, password hashing, sessions, CSRF, rate limits, production requirements, limitations |
| [docs/deployment.md](docs/deployment.md) | Live deployment, hosting comparison, production configuration, database transfer, IPL rollout record, recovery procedure, verification, troubleshooting, known issues |
| [docs/transcript-workflow.md](docs/transcript-workflow.md) | Required transcript export and HTML conversion process |

## Repository layout
```
backend/      FastAPI app, Cricsheet ingestion (app/ingest), Alembic migrations, tests
frontend/     React + TypeScript + Vite + Tailwind + Recharts web app
docs/         project documentation
data/raw/     local Cricsheet downloads — gitignored
data/processed/ data-quality reports — gitignored
transcripts/  exported development transcripts
```

## Local prerequisites
- Python 3.11 (use `python`, not the older `py` launcher target, in a virtual environment)
- Node.js 20+ (developed on 24) and npm
- PostgreSQL (developed on 18)

## Configuration
Copy `.env.example` to `.env` (repository root) and fill in local values.
Never commit `.env` or real credentials. Production values are set in the
hosting dashboards. Real environment variables override `.env`.

| Variable | Required | Purpose |
|---|---|---|
| `APP_ENV` | no (`development`) | `development`, `test` or `production` |
| `DATABASE_URL` | production only | PostgreSQL URL; `postgres://`/`postgresql://` are converted to psycopg 3 |
| `TEST_DATABASE_URL` | no | Database for integration tests; name must end in `_test` |
| `DB_CONNECT_TIMEOUT_SECONDS` | no (`5`) | Connection timeout |
| `CORS_ORIGINS` | no (`http://localhost:5173`) | Comma-separated frontend origins |
| `API_DOCS_ENABLED` | no | Defaults to on, except in production |
| `LOG_LEVEL` | no (`info`) | Application log level |
| `CRICSHEET_BASE_URL` | no (`https://cricsheet.org`) | Data source (HTTPS only) |
| `DATA_RAW_DIR` | no (`data/raw`) | Downloaded archives and register files |
| `DATA_PROCESSED_DIR` | no (`data/processed`) | Data-quality reports |
| `IMPORT_FROM_DATE` | no (`2000-01-01`) | Default earliest match start date for imports (pass `--from` to be explicit) |
| `JWT_SECRET` | production only | Signs sessions; ≥ 32 random characters, persistent (see docs/security.md) |
| `AUTH_*` | no | Session lifetimes, cookie flags and rate limits (see `.env.example`) |
| `TRUSTED_PROXY_SECRET` | production behind the `/api` proxy | Shared secret the frontend proxy sends as `X-Origin-Secret`; direct API calls are refused |
| `CLIENT_IP_HEADER` | with the secret | Visitor-IP header set by the proxy (Vercel: `x-real-ip`) for per-IP rate limits |

## Backend setup (Windows, Git Bash or PowerShell)

All commands below run from `backend/`.

```bash
cd backend
python -m venv .venv
# Git Bash:   source .venv/Scripts/activate
# PowerShell: .venv\Scripts\Activate.ps1
# macOS/Linux: source .venv/bin/activate
python -m pip install -r requirements-dev.txt   # production installs use requirements.txt
```

### Local PostgreSQL (one time)

Create a dedicated application role and two databases (development and test),
connecting as the PostgreSQL superuser. Choose your own password and put it
only in `.env`.

```bash
psql -h localhost -U postgres -c "CREATE ROLE cricket_app LOGIN PASSWORD 'choose-a-password';"
psql -h localhost -U postgres -c "CREATE DATABASE cricket_intelligence OWNER cricket_app;"
psql -h localhost -U postgres -c "CREATE DATABASE cricket_intelligence_test OWNER cricket_app;"
```

Then set `DATABASE_URL` and `TEST_DATABASE_URL` in `.env` with that password.

### Migrations

```bash
python -m alembic upgrade head            # apply all migrations to DATABASE_URL
python -m alembic current                 # show the applied revision
python -m alembic downgrade -1            # undo the last migration
python -m alembic revision --autogenerate -m "describe change" --rev-id 0002
python -m alembic upgrade head --sql      # print SQL without connecting
```

Review every autogenerated migration before applying it.

### Run the API

```bash
python -m uvicorn app.main:create_app --factory --reload
```

- Health: <http://localhost:8000/health> (liveness, always 200 while running)
- Readiness: <http://localhost:8000/health/ready> (200 when the database answers, else 503)
- API: <http://localhost:8000/api/v1>
- Interactive docs: <http://localhost:8000/docs> (disabled by default in production)

### Tests and quality checks

```bash
python -m pytest                  # all tests; PostgreSQL tests skip if TEST_DATABASE_URL is unset
python -m pytest -m "not db"      # unit tests only (no database needed)
python -m pytest -m db            # PostgreSQL integration tests only
python -m ruff format .           # format
python -m ruff check .            # lint
```

The PostgreSQL integration tests **reset the schema of the `_test` database**
(downgrade to base, then upgrade to head). They refuse to run against a
database whose name does not end in `_test`.

### Updating dependencies

Direct dependency ranges are in `backend/pyproject.toml`; exact pins for
reproducible installs are in `requirements.txt` (runtime) and
`requirements-dev.txt` (tests and tooling). After changing a dependency,
reinstall it in a fresh virtual environment, run the tests, and update the
pins from `python -m pip freeze`.

## Data ingestion (Cricsheet)

Men's international **Test, ODI and T20I** and men's **IPL** ball-by-ball data from
[Cricsheet](https://cricsheet.org). Details, schema mapping and limitations:
[docs/data-sources.md](docs/data-sources.md).

**IPL** (`--formats ipl`, archive `ipl_male_json.zip`, 1,243 matches from 2008): imported as the
separate format `IPL`. Seasons are named by the year played (Cricsheet's "2007/08", "2009/10" and
"2020/21" labels are stored unchanged), franchise names are kept as recorded (renamed franchises
are not merged), and Impact Player substitutes are credited with the match. After importing, run
`python scripts/check_ipl_identities.py` (read-only identity checks) and
`python -m app.services.similarity build --formats ipl`. The import added about 70 MB to the local
database and 78 MB to production.

Run from `backend/` with the virtual environment active. `download` and `validate` need no
database; `import` and `report` need `DATABASE_URL` and an up-to-date schema.

**Keeping the data current.** `python -m app.ingest update` checks the four archives with
conditional requests, downloads only changed ones, imports genuinely new matches in one
reconciled transaction, holds changes to already-imported matches for a decision
(`python -m app.ingest changes list|apply|dismiss`) and rebuilds similarity features.
`python -m app.ingest status` shows the last attempt, last success, matches added, failures and
pending changes. A GitHub Actions workflow runs it daily at 02:17 UTC (on in production since
2026-10-31; switched by the repository variable `CRICSHEET_UPDATES_ENABLED`) or on demand. Details:
[docs/data-sources.md §7a](docs/data-sources.md#7a-automatic-updates) and
[docs/deployment.md](docs/deployment.md#automatic-cricsheet-updates).

```bash
python -m alembic upgrade head          # once, and after pulling new migrations
python -m app.ingest download           # ~50 MB into data/raw/cricsheet/ (skips valid files)
python -m app.ingest validate --from 2000-01-01   # dry run: checks files + matches, writes a report
python -m app.ingest import --from 2000-01-01     # loads every available match from 2000 onward
python -m app.ingest report             # regenerate the report for the latest import run
python -m app.services.similarity build # rebuild similar-player features (after every import)
python -m app.services.stats.reconcile  # read-only consistency check of every imported match
```

Pass `--from` explicitly: a `.env` that still sets `IMPORT_FROM_DATE=2023-01-01` (the Phase 3
default) would otherwise limit the import to 2023 onward.

Options (`validate` and `import`):

| Option | Meaning |
|---|---|
| `--formats test,odi,t20i` | Limit formats (default: all three) |
| `--from YYYY-MM-DD` | Earliest match **start** date (default `IMPORT_FROM_DATE`, 2000-01-01) |
| `--to YYYY-MM-DD` | Latest match start date (default: none) |
| `--all-dates` | No lower bound: the full history Cricsheet provides (~7,100 matches, ~4 M deliveries) |
| `--force-reload` | (`import`) rewrite matches even if their file is unchanged |

`download --update` re-checks Cricsheet and replaces a file only if the server has a newer copy;
`download --force` always downloads again. Downloads are validated (type, size, zip integrity,
safe member names, CSV columns) before replacing an existing file. Archives are never extracted.

**Rerunning safely.** Imports are idempotent: rerunning inserts only missing matches, updates
matches whose source file changed (in place, same ID), and skips unchanged ones. Each match is
loaded in its own transaction, so an invalid file or a failure in one match never affects other
matches. Interrupted runs can simply be rerun. To widen the range later, run e.g.
`python -m app.ingest import --from 2015-01-01`; existing matches are skipped.

**Historical backfill (Phase 8, measured 2026-10-17 on a Windows laptop with 16 GB RAM).** The
2000+ backfill added 4,491 matches (2,976,250 deliveries) to the 2,627 matches from 2023 onward,
which were left untouched (same IDs, hashes and timestamps). The first attempt was stopped
externally after 26.5 minutes when the *machine* ran low on memory (2,884 matches had been
committed; that run is recorded as `failed` with an explanation); rerunning the same command
finished the remaining 1,607 matches and skipped 5,511 unchanged ones in 19.6 minutes. The
importer's own memory is flat at ~110–130 MB (measured per 50 matches over 753 historical ODIs),
because each match is parsed, loaded in one transaction and released. If a run is interrupted
for any reason, rerun the same command; committed matches are skipped. The database grew from
239 MB to 900 MB (`deliveries` is 824 MB of that).

**Recovery.** If the schema is behind, `import` refuses to run and tells you to run
`python -m alembic upgrade head`. To rebuild the local database from scratch (destructive — only
for your own development database): `python -m alembic downgrade base`, then
`python -m alembic upgrade head`, then `python -m app.ingest import`.

**Data-quality report.** Every run writes `data/processed/quality_reports/<run>.md` and `.json`
(and `latest.*`): files and checksums, matches discovered/selected/rejected/loaded, counts by
format and year, distinct players and deliveries, missing metadata, integrity checks, and every
validation finding. *Errors* reject a match (nothing is guessed); *warnings* are stored unchanged
but flagged; `duplicate_*` and `*_gaps` checks must be 0. See
[docs/data-sources.md §8](docs/data-sources.md#8-data-quality-report).

**Missing is not zero.** Values the source does not supply are NULL ("not available"). Zeros
appear only where the source format defines absence as zero (e.g. extras types).

## Statistics engine

`backend/app/services/stats/` calculates statistics from the imported deliveries. Rules,
formulas and edge cases (dismissals, extras, maidens, phases, missing values) are in
[docs/statistics-definitions.md](docs/statistics-definitions.md); structure and performance in
[docs/architecture.md](docs/architecture.md#statistics-engine-phase-4).

```python
from sqlalchemy import create_engine
from app.core.config import get_settings
from app.ingest.sources import MatchFormat
from app.services.stats import StatsFilter, StatsService

engine = create_engine(get_settings().database_url.get_secret_value())
with engine.connect() as conn:
    stats = StatsService(conn)
    odi = stats.player_stats("ba607b88", StatsFilter(format=MatchFormat.ODI))  # Cricsheet ID
    by_phase = stats.splits("ba607b88", StatsFilter(format=MatchFormat.T20I), "phase")
```

Every result is for one format unless `StatsFilter(combine_formats=True)` is used, and rates
that cannot be calculated (e.g. an average with no dismissals) are `None`, never 0.

Verification (from `backend/`):

```bash
python -m pytest tests/test_stats_engine.py tests/test_stats_db.py   # unit + real-data tests
python -m app.services.stats.reconcile            # recompute and check every imported match
python -m app.services.stats.reconcile --format T20I
```

`reconcile` is read-only. *Internal* checks (totals, wickets, batting/bowling identities, balls)
must report 0 failures; *source* checks list matches where Cricsheet's own target or margin
disagrees with its ball-by-ball records (reported, never altered).

## Statistics API

All endpoints are read-only `GET`s under `/api/v1`; the full reference with examples is
[docs/api.md](docs/api.md), and interactive docs are at <http://localhost:8000/docs> when the API
runs locally.

| Endpoint | Purpose |
|---|---|
| `/players?q=` | Search by name, alias ("Virat Kohli"), Cricsheet ID or Cricinfo ID |
| `/players/{id}` | Profile: aliases, identifiers, formats played |
| `/players/{id}/stats` | Batting/bowling/fielding per format (`format`, `from`, `to`, `opponent`, `venue`, `innings`) |
| `/players/{id}/matches` | Paged match history (`order=newest_first\|oldest_first`) |
| `/players/{id}/form` | Last N matches in a format, oldest first |
| `/players/{id}/splits/{by}` | `opponent`, `venue`, `innings`, `year`, `phase` |
| `/compare?player_a=&player_b=&format=` | Two players under ONE shared set of filters |
| `/matchups?batter=&bowler=&format=` | Batter v bowler: summary, dismissal breakdown and match-by-match (`from`, `to`, `season`, `opponent`, `venue`, `innings`, `phase`) |
| `/matches`, `/matches/{id}` | Match search (format, dates, team, venue, season) and scorecards |
| `/teams`, `/venues`, `/coverage` | IDs for filters; dataset coverage and attribution |

```bash
curl "http://localhost:8000/api/v1/players?q=virat%20kohli"
curl "http://localhost:8000/api/v1/players/ba607b88/stats?format=odi&from=2023-01-01"
curl "http://localhost:8000/api/v1/compare?player_a=ba607b88&player_b=a343262c&format=odi"
curl "http://localhost:8000/api/v1/matches/1384429"
```

Statistics reflect the imported Cricsheet matches (requested from 2000-01-01; actual first match per format in `coverage`) and are not complete
career records; responses include `coverage` and `source` (Cricsheet, ODC-BY 1.0). Unavailable
rates are `null`. Unknown or repeated query parameters return 422.

## Player similarity (Phase 8)

The **Similar players** tab on a player profile (and
`GET /api/v1/players/{id}/similar?format=odi`) lists the players whose recorded statistics are
most alike in one format, within a compatible profile (batting, bowling or all-round), with the
metrics that are closest and those that differ most. It uses standardised engine statistics,
minimum samples, no imputed values, and a deterministic nearest-neighbour ranking; it is not a
prediction and not a skill rating. Method and limitations:
[docs/statistics-definitions.md §14](docs/statistics-definitions.md#14-player-similarity-phase-8).

Features are stored in a rebuildable cache table (migration `0005`); rebuild after each import
with `python -m app.services.similarity build` (about 3 minutes for all formats on the full data,
peak ~225 MB). The API reports `features_stale: true` when matches were imported since.

## Player photos and design

Search results, profiles, comparison cards, Similar Players and favourites show player photos.
They are freely licensed Wikimedia Commons images, matched to players **only** by their
ESPNcricinfo ID through Wikidata, and each one's author and licence are credited. A player
without a verified photo, or whose photo fails to load, gets a coloured initials avatar. 730 of
5,501 players currently have a photo. The source, matching rules and refresh command are in
[docs/data-sources.md §9](docs/data-sources.md#9-player-photos).

The interface uses a cream background with pitch-green, ball-red, sun-gold and sky-blue accents,
colour-coded formats (always labelled), rounded cards and Bricolage Grotesque / Plus Jakarta
Sans fonts. Layouts are checked at 390 px, 820 px and desktop widths, with visible keyboard
focus and AA contrast.

## Accounts, favourites and saved comparisons (Phase 7)

Optional accounts let users keep favourite players and saved comparisons; all statistics stay
public. Design, configuration and limitations: [docs/security.md](docs/security.md).

- **Migration.** `python -m alembic upgrade head` (from `backend/`) applies `0004`, which adds
  `users`, `user_sessions`, `refresh_tokens`, `auth_attempts`, `favorite_players` and
  `saved_comparisons` (additive; existing data is untouched).
- **Configuration.** Nothing is required locally: without `JWT_SECRET` the API uses a random
  per-process secret (restarting it logs everyone out). Production must set `JWT_SECRET`
  (32+ characters) and serve over HTTPS; see the `AUTH_*` variables in `.env.example`.
- **Endpoints.** `/api/v1/auth/{register,login,session,refresh,logout,logout-all}` and
  `/api/v1/me/{favorites,comparisons}` ([docs/api.md](docs/api.md#accounts)).
- **Web app.** Log in / Register in the header; Account, Favourites and Saved pages; "Add to
  favourites" on player profiles; "Save comparison" under a comparison result. Saved
  comparisons store only their configuration and are recalculated on every view.
- **Local testing.** Run the API and `npm run dev` as below and register any account at
  <http://localhost:5173/register>; accounts live in your development database. Leave
  `VITE_API_BASE_URL` empty so cookies stay same-origin through the Vite proxy.
- **Password reset, change and deletion** (migration `0007`). "Forgot password?" on the login
  page emails a single-use link valid for 30 minutes; the Account page has **Change password**
  (other devices are signed out) and **Delete account** (password + typing `DELETE`; removes the
  account, favourites and saved comparisons, never cricket data). Email delivery is off by default
  (`EMAIL_BACKEND=disabled`: the reset page then says it is unavailable). To try the reset flow
  locally set `EMAIL_BACKEND=file` and `EMAIL_FROM="Cricket Atlas <no-reply@localhost>"` in `.env`:
  each email is written to `data/processed/outbox/*.eml` (gitignored); open it, copy the link and
  paste it into the browser. Production needs an SMTP provider first; options and costs are
  compared in [docs/security.md](docs/security.md#email-provider-needed-before-password-reset-can-be-enabled-in-production).

## Frontend (web app)

`frontend/` is a React + TypeScript + Vite + Tailwind CSS + Recharts app that calls the
statistics API; it never calculates or invents statistics. Pages: Home, Players (search and
profiles with summary, recent form, match history and splits), Compare (Player vs Player and
Batter vs Bowler), Matches (search and
scorecards), Coverage & About, and the account pages (Log in, Register, Account, Favourites,
Saved comparisons).

### Run the backend and frontend together (local development)

```bash
# Terminal 1 — API (from backend/, virtual environment active, .env configured)
python -m uvicorn app.main:create_app --factory --reload --port 8000

# Terminal 2 — web app (from frontend/)
npm ci                # first time only (exact versions from package-lock.json)
npm run dev           # http://localhost:5173
```

The Vite dev server proxies `/api` and `/health` to `API_PROXY_TARGET`
(default `http://localhost:8000`), so leave `VITE_API_BASE_URL` empty locally (required for
login: session cookies are then same-origin). For a separately
hosted production frontend set `VITE_API_BASE_URL` to the public API URL at build time and add the
frontend's origin to the backend's `CORS_ORIGINS`.

### Frontend checks

```bash
npm run typecheck     # TypeScript (strict)
npm run lint          # ESLint incl. React hooks and jsx-a11y accessibility rules
npm run format:check  # Prettier
npm test              # Vitest + Testing Library (mocked API responses only)
npm run build         # production build in frontend/dist
npm run preview       # serve the build on http://localhost:4173 (same /api proxy)
```

### Typed API contract

TypeScript types are generated from the backend's OpenAPI schema:

```bash
cd backend && python scripts/export_openapi.py   # writes frontend/src/api/openapi.json
cd ../frontend && npm run gen:api                 # regenerates src/api/schema.ts
```

`backend/tests/test_openapi_snapshot.py` fails if the committed schema is out of date.

## Deployment

Production setup is documented in [docs/deployment.md](docs/deployment.md): hosting options
with verified limits and prices, the recommended plan, environment variables, the database
transfer and its verification (`scripts/compare_databases.py`), similarity rebuilds, and
`scripts/check_deployment.py`, which verifies a live site end to end and measures its response
times. It also has the IPL rollout record, the recovery procedure (rollback, partial failures,
data removal and backups) and the known issues. Any new paid resource or upgrade needs the project
owner's approval first.

## Data and attribution
International and IPL ball-by-ball data from [Cricsheet](https://cricsheet.org), licensed under
the [Open Data Commons Attribution License 1.0](http://opendatacommons.org/licenses/by/1.0/).
"Indian Premier League", "IPL" and the franchise names are trademarks of their owners and are
used only to describe the data; this project is not affiliated with the BCCI or the IPL.
The same attribution is returned by `GET /api/v1` (`data_source`) for display on the website.

Statistics cover only matches available in Cricsheet and imported locally (requested from
2000-01-01; Cricsheet's men's data actually starts 2001-12-19 for Tests, 2002-06-27 for ODIs and
2005-02-17 for T20Is, with gaps after that). Matches involving
Afghanistan's men's team are currently withheld by Cricsheet, so figures may differ from
official career records. This is **not** a complete record of all international cricket. Raw
datasets are downloaded locally and are not stored in this repository.
