from datetime import UTC, datetime

from pydantic import BaseModel, ConfigDict, field_validator


class OperationLogResponse(BaseModel):
    """Evento de bitácora devuelto por la API."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    operation_id: int
    mission_id: int | None
    event_type: str
    actor: str
    previous_status: str | None
    new_status: str | None
    reason: str | None = None
    created_at: datetime

    @field_validator("created_at")
    @classmethod
    def ensure_utc_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value.astimezone(UTC)
