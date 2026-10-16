from typing import Literal

from pydantic import BaseModel

DatabaseStatus = Literal["ok", "unavailable", "not_configured"]


class HealthResponse(BaseModel):
    status: Literal["ok"]
    service: str
    version: str
    environment: str


class DatabaseCheck(BaseModel):
    status: DatabaseStatus
    latency_ms: float | None = None


class ReadinessChecks(BaseModel):
    database: DatabaseCheck


class ReadinessResponse(BaseModel):
    status: Literal["ready", "not_ready"]
    checks: ReadinessChecks
