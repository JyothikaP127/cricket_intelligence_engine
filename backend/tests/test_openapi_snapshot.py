"""The frontend's typed API contract (frontend/src/api/openapi.json) must match the backend."""

import importlib.util

from app.core.config import BACKEND_DIR

spec = importlib.util.spec_from_file_location(
    "export_openapi", BACKEND_DIR / "scripts" / "export_openapi.py"
)
export_openapi = importlib.util.module_from_spec(spec)
spec.loader.exec_module(export_openapi)


def test_frontend_openapi_snapshot_is_current() -> None:
    expected = export_openapi.render(export_openapi.build_schema())
    actual = export_openapi.SNAPSHOT.read_text(encoding="utf-8")
    assert actual == expected, (
        "frontend/src/api/openapi.json is out of date: run `python scripts/export_openapi.py` "
        "in backend/ and `npm run gen:api` in frontend/"
    )
