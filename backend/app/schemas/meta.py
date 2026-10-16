from pydantic import BaseModel


class ApiInfo(BaseModel):
    name: str
    version: str
    api_version: str
    docs_url: str | None
