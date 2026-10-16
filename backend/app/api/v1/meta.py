from app import __version__
from app.api.deps import SettingsDep
from app.ingest.sources import ATTRIBUTION, LICENCE_URL
from app.schemas.meta import ApiInfo, DataSource

CRICSHEET = DataSource(
    name="Cricsheet",
    url="https://cricsheet.org",
    licence="Open Data Commons Attribution License 1.0 (ODC-BY)",
    licence_url=LICENCE_URL,
    attribution=ATTRIBUTION,
)


def api_info(settings: SettingsDep) -> ApiInfo:
    return ApiInfo(
        name=settings.app_name,
        version=__version__,
        api_version="v1",
        docs_url="/docs" if settings.docs_enabled else None,
        data_source=CRICSHEET,
    )
