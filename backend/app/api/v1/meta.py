from app import __version__
from app.api.deps import SettingsDep
from app.schemas.meta import ApiInfo


def api_info(settings: SettingsDep) -> ApiInfo:
    return ApiInfo(
        name=settings.app_name,
        version=__version__,
        api_version="v1",
        docs_url="/docs" if settings.docs_enabled else None,
    )
