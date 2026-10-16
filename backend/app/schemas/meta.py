from pydantic import BaseModel


class DataSource(BaseModel):
    name: str
    url: str
    licence: str
    licence_url: str
    attribution: str


class ApiInfo(BaseModel):
    name: str
    version: str
    api_version: str
    docs_url: str | None
    data_source: DataSource
