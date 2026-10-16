# Cricket Intelligence

A web application for cricket player comparison, recent-form analysis,
head-to-head analysis, match exploration, favorites, and an AI assistant.

Initial formats: men's international **Test**, **ODI** and **T20I**, kept
separate throughout the application.

> **Status:** Phase 1 — project foundation and data plan. No application
> code yet. See the [phased plan](docs/architecture.md#phased-plan).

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
| [docs/deployment.md](docs/deployment.md) | Hosting plan (Vercel/Cloudflare Pages, Render, Neon), env vars |
| [docs/transcript-workflow.md](docs/transcript-workflow.md) | Required transcript export and HTML conversion process |

## Repository layout
```
backend/      FastAPI app, importer, tests        (from Phase 2)
frontend/     React + Vite app                     (from Phase 6)
docs/         project documentation
data/raw/     local Cricsheet downloads — gitignored
transcripts/  exported development transcripts
```

## Local prerequisites
- Python 3.11 (use `python`, not the older `py` launcher target, in a virtual environment)
- Node.js 20+ (developed on 24)
- PostgreSQL (developed on 18)

## Configuration
Copy `.env.example` to `.env` and fill in local values. Never commit `.env`
or real credentials. Production values are set in the hosting dashboards.

## Data and attribution
Ball-by-ball data from [Cricsheet](https://cricsheet.org), licensed under the
[Open Data Commons Attribution License 1.0](http://opendatacommons.org/licenses/by/1.0/).
Statistics on this site cover only matches available in Cricsheet (men's data
from about 2001; matches involving Afghanistan are currently withheld by
Cricsheet), so they may differ from official career records. Raw datasets are
downloaded locally and are not stored in this repository.
