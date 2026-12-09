from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict


class AuditLogRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    entity_type: str
    entity_id: str
    event_type: str
    actor: str
    previous_value: Any | None
    new_value: Any | None
    occurred_at: datetime
