"""Write the API's OpenAPI schema to frontend/src/api/openapi.json (the frontend's typed contract).

Run from backend/:  python scripts/export_openapi.py
Then regenerate TypeScript types from frontend/:  npm run gen:api
tests/test_openapi_snapshot.py fails if the committed snapshot is out of date.
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import REPO_ROOT, Settings
from app.main import create_app

SNAPSHOT = REPO_ROOT / "frontend" / "src" / "api" / "openapi.json"


def build_schema() -> dict:
    # Docs enabled and no database needed: the schema depends only on the code.
    return create_app(Settings(_env_file=None, app_env="development")).openapi()


def render(schema: dict) -> str:
    return json.dumps(schema, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


if __name__ == "__main__":
    SNAPSHOT.write_text(render(build_schema()), encoding="utf-8")
    print(f"Wrote {SNAPSHOT}")
