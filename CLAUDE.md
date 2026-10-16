# Project instructions for Claude Code

## Project
Build Cricket Intelligence, a full-stack cricket analytics application.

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
  non-official T20 internationals and is excluded; club T20 is excluded.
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
- Statistics engine: `backend/app/services/stats/` (pure rules + read-only SQL). Verify
  changes with `python -m app.services.stats.reconcile` (internal checks must be 0).
- Raw datasets live in `data/raw/` (gitignored). Never commit them.
- Hosting candidates: Vercel or Cloudflare Pages (frontend), Render (backend),
  Neon (PostgreSQL). Ask before any paid service.
- Transcript process: `docs/transcript-workflow.md` — export and convert once, at the end of
  the entire project, in this same conversation.
