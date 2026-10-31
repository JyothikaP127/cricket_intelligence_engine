# Project instructions for Claude Code

## Project
Build Cricket Atlas, a full-stack cricket analytics application.

Public name (since 2026-10-27): **Cricket Atlas**, used on the website and in user-facing docs.
"Cricket Intelligence" is the original project name and stays in technical identifiers:
- the repository, the Vercel project and Azure resources, the live URLs and package names;
- the database names, the API's `app_name` and the JWT issuer `cricket-intelligence` (changing the
  issuer would log everyone out);
- historical records.

## Working rules
- Inspect the existing repository before making changes.
- Work in small, verifiable phases.
- Explain the plan before substantial changes.
- Do not overwrite or delete existing work without permission.
- Use Git from the beginning and recommend meaningful commits.
- Never commit API keys, passwords, tokens, or environment files.
- Use environment variables for secrets and document required variables.
- Write tests for statistics calculations and important API behavior.
- Never invent cricket statistics or silently replace missing data with zero.
- Document data sources, coverage limitations, and calculation definitions.
- Keep ODI, T20 International, and Test statistics distinct.
- Do not add synthetic match data to production.
- Do not add the AI chatbot until the core analytics works.
- Plan for production deployment of frontend, backend, and database.
- At the end of development sessions, preserve the conversation transcript.
- The final transcript deliverable must be standalone HTML with numbered,
  clickable turns and collapsed response blocks.

## Project decisions (Phase 1, approved)
- Data source: Cricsheet (ODC-BY 1.0; attribute Cricsheet in any public use).
  Details in `docs/data-sources.md`.
- Format rule: Test = `match_type "Test"`, ODI = `"ODI"`, T20I = `"T20"`,
  each with `team_type "international"` and `gender "male"`. `IT20` means
  non-official T20 internationals and is excluded. The only club competition is the IPL
  (format `IPL`: `"T20"` + `team_type "club"` + `info.event.name == "Indian Premier League"`,
  archive `ipl_male_json.zip`); every other club match is excluded.
- IPL (added 2026-10-18): a separate format, **never** part of "all formats" (combined totals,
  unfiltered stats/history/match lists use `INTERNATIONAL_FORMATS` only). Seasons are named by
  the year played (raw Cricsheet labels "2007/08", "2009/10", "2020/21" stay unchanged in the
  database); franchise names stay as recorded (never merge renamed franchises); Impact Player
  substitutes are credited with the match. Check identities with
  `python scripts/check_ipl_identities.py` after an IPL import.
- Players are keyed by Cricsheet registry ID, never by name.
- Local development imports matches from 2000-01-01 onward (match start date; pass `--from 2000-01-01`
  explicitly). Cricsheet data starts 2001-12-19 (Test), 2002-06-27 (ODI), 2005-02-17 (T20I).
  After each import run `python -m app.services.similarity build`.
- Ingestion lives in `backend/app/ingest/` (`python -m app.ingest download|validate|import|report`).
  Imports are idempotent and per-match transactional; never edit imported data by hand.
- Statistic definitions live in `docs/statistics-definitions.md`; update it
  and its tests together.
- Frontend: `frontend/` uses only the API (never compute statistics client-side); render null
  as "—". After API changes run `python scripts/export_openapi.py` and `npm run gen:api`.
- API: `backend/app/api/v1/` (reference in `docs/api.md`). Reuse `StatsService`; never
  compute statistics in routers. Comparisons must keep one shared filter set.
- Accounts (Phase 7): design in `docs/security.md`. Never return or log password hashes or
  tokens; scope every `/me` query by user ID (other users' rows are 404); unsafe account
  requests need `X-CSRF-Token`; saved comparisons store configuration only.
- Account management (migration `0007`, live since 2026-10-31; reset email disabled): password reset (hashed single-use
  tokens in `password_reset_tokens`, link token in the URL fragment, the same 202 for every
  email), change password (keeps this session, revokes the others) and delete account (password +
  "DELETE"; explicit per-table deletes of user-owned rows in one transaction, never shared cricket
  data). Wrong current passwords are 403, not 401. Email: `EMAIL_BACKEND` = `disabled` (default),
  `file` (development outbox) or `smtp`; no provider is chosen or paid for yet (comparison in
  `docs/security.md`). Never put SMTP credentials in Git.
- Automatic updates: `python -m app.ingest update|status|changes` (`backend/app/ingest/update.py`,
  docs/data-sources.md §7a). New matches are imported and reconciled in one transaction; changed
  source files of imported matches are only recorded (`source_match_changes`) until an
  administrator applies or dismisses them. The GitHub Actions workflow's daily schedule runs only
  when the repository variable `CRICSHEET_UPDATES_ENABLED` is `true`; manual runs (Run workflow)
  do not need it. Do not change the schedule, recreate the Azure identity (a user-assigned managed
  identity: the IISc tenant forbids app registrations), its role, or GitHub secrets/variables
  without the owner's approval. No HTTP endpoint may start downloads or imports.
- Statistics engine: `backend/app/services/stats/` (pure rules + read-only SQL). Verify
  changes with `python -m app.services.stats.reconcile` (internal checks must be 0).
- Raw datasets live in `data/raw/` (gitignored). Never commit them.
- Hosting (Phase 9, live): see "Production" below and `docs/deployment.md`. Ask before any
  paid service, upgrade, trial or new billable resource.
- Transcript process: `docs/transcript-workflow.md` — export and convert once, at the end of
  the entire project, in this same conversation.
- Player photos: Wikimedia Commons via Wikidata, matched **only** by ESPNcricinfo ID
  (`backend/scripts/fetch_player_photos.py` → `backend/app/data/player_photos.json`; details in
  `docs/data-sources.md` §9). Never assign photos by name or by hand, never use non-free or
  scraped images, and always show the author and licence where a photo appears. Players without
  a verified photo show initials (`frontend/src/components/PlayerAvatar.tsx`).
- Design: Tailwind tokens in `frontend/src/index.css`, with pitch green, ball red, sun gold, sky
  blue and cream. Format colours come from `src/lib/theme.ts` (Test red, ODI blue, T20I gold);
  colour is decoration only, so always show the format name. Keep WCAG AA contrast, visible
  focus, alt text, and layouts that work from 390 px phones up to desktop.

## Production (deployed 2026-10-17; IPL added 2026-10-18; Batter vs Bowler and account management 2026-10-31)
- Scheduled Cricsheet updates are **on** in production since 2026-10-31 (owner set
  `CRICSHEET_UPDATES_ENABLED=true`; daily 02:17 UTC, first scheduled run 2026-11-01). The
  workflow's managed identity `id-cricsheet-updates` (firewall-rule role on `ci-cricket-db` only),
  GitHub secrets and `CRICSHEET_DB_FIREWALL=azure` exist since 2026-10-31. The first supervised
  update ran on 2026-10-31 (31 new matches; record in `docs/deployment.md`). Check runs with
  `python -m app.ingest status` (needs production access) or the Actions tab.
  Password-reset email is disabled (no provider).
- Live: backend and frontend commit `0867e20`, schema `0007`. Production has 8,392
  matches: Test 897, ODI 2,607, T20I 3,645 and IPL 1,243 (after the first automatic update,
  2026-10-31). The rollout record and recovery
  procedure are in `docs/deployment.md`.
- Website: https://cricket-intelligence-xi.vercel.app (Vercel Hobby, project
  `cricket-intelligence`, team `jyothika3`). `frontend/vercel.json` proxies `/api/*` to the
  backend and adds the origin secret.
- API: https://ci-cricket-api.azurewebsites.net (Azure App Service Linux **B1**, web app
  `ci-cricket-api`, plan `asp-cricket-intelligence`). It only accepts `/api` requests that come
  through the website; `/health` and `/health/ready` are public.
- Database: Azure Database for PostgreSQL Flexible Server `ci-cricket-db`, Burstable B1ms,
  PostgreSQL 18, 32 GB, auto-grow off, database `cricket`, app role `ci_app`.
- Region **India South Central** (`indiasouthcentral`). The university's Azure policy only allows
  indonesiacentral, koreacentral, indiasouthcentral, eastasia and uaenorth (not Central India).
  Resource group `rg-cricket-intelligence`.
- Vercel is **not** connected to GitHub: pushing does not deploy.

## Deployment steps (details in `docs/deployment.md`)
- Frontend: from `frontend/`, run `vercel deploy --prod`. The latest commit's author email must
  be `jyothikap@iisc.ac.in` (this repo's `git config user.email`), or Vercel Hobby blocks the
  deployment.
- Backend: zip `app/`, `alembic/`, `alembic.ini`, `requirements.txt` and `pyproject.toml` (no
  `.venv`, tests or caches), then
  `az webapp deploy -g rg-cricket-intelligence -n ci-cricket-api --src-path backend.zip --type zip`.
  After deploying, check `/health/ready`.
- Production `DATABASE_URL` goes only into a single command's environment and is never printed.
  Use `export MSYS_NO_PATHCONV=1` in Git Bash before `az` commands that take paths.
- Schema or data changes: add a temporary firewall rule for your IP, run
  `python -m alembic upgrade head` (before deploying code that needs it), the import and
  `python -m app.services.similarity build` against production, then **delete the rule**.
- After any deployment, verify live with `python scripts/check_deployment.py --site <site>
  --api <api> --expect-direct-forbidden --expect-matches 8392 --expect-ipl-matches 1243`. The project owner runs the
  `--auth` variant, because it creates a test account.

## Testing commands
- Backend (`backend/`): `python -m ruff check .`, `python -m ruff format --check .`,
  `python -m pytest -q`. DB tests use `TEST_DATABASE_URL` only; never reset the dev database.
- Frontend (`frontend/`): `npm run typecheck`, `npm run lint`, `npm run format:check`,
  `npm test`, `npm run build`.
- Data: `python -m app.ingest status` (automatic update history and pending source changes),
  `python -m app.services.stats.reconcile` (0 internal failures; `--format IPL` for the IPL),
  `python scripts/check_ipl_identities.py` and `python scripts/compare_databases.py` (read-only
  comparison of local and production).

## Production security requirements
- Secrets live only in the App Service settings and the Vercel env (`ORIGIN_SECRET`): never in
  chat, Git, logs, docs, `VITE_*` variables or `.env.example`. Generate them locally and pass
  them without printing.
- `APP_ENV=production` needs `JWT_SECRET` (≥ 32 chars, persistent), `TRUSTED_PROXY_SECRET`
  (= Vercel `ORIGIN_SECRET`), `CLIENT_IP_HEADER=x-real-ip`, `CORS_ORIGINS` set to the exact site
  origin, and Secure/HttpOnly/SameSite=Lax cookies.
- The database firewall allows only the App Service outbound IPs. Never add "allow all Azure
  services". Personal IPs are temporary and are removed afterwards. TLS is required.
- API responses are `Cache-Control: no-store`. Keep CSRF and Origin checks on account writes.

## Student-credit limitations
- Azure for Students: $100 credit until 2027-10-17, spending limit **On**, no payment method.
  Never add a payment method, remove the spending limit or upgrade without explicit approval.
- App Service B1 costs about $13.14/month from the credit (about 7.5 months). PostgreSQL B1ms,
  32 GB storage and backups are in the 12-month free allowance; extra storage, auto-grow, high
  availability or replicas would cost credit.
- Stopping the web app does not stop B1 billing; only deleting the plan does. When the credit
  or the offer ends, Azure disables the subscription (the site goes offline) rather than charging.
- Vercel Hobby is free and non-commercial; going over its limits pauses the feature rather than
  billing.
