from datetime import date, datetime
from enum import Enum
from typing import Any

from crisisops.modules.audit.models import AuditLog
from crisisops.modules.audit.repository import AuditRepository


def _json_value(value: Any) -> Any:
    if isinstance(value, Enum):
        return _json_value(value.value)
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, dict):
        return {str(key): _json_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_value(item) for item in value]
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    raise TypeError(f"Unsupported audit value type: {type(value).__name__}")


class AuditService:
    def __init__(self, repository: AuditRepository) -> None:
        self.repository = repository

    def record_event(
        self,
        *,
        entity_type: str,
        entity_id: int | str,
        event_type: str,
        actor: str = "system",
        previous_value: Any = None,
        new_value: Any = None,
    ) -> AuditLog:
        entry = AuditLog(
            entity_type=entity_type,
            entity_id=str(entity_id),
            event_type=event_type,
            actor=actor,
            previous_value=_json_value(previous_value),
            new_value=_json_value(new_value),
        )
        return self.repository.add(entry)

    def get_history(self, entity_type: str, entity_id: str) -> list[AuditLog]:
        return self.repository.get_history(entity_type, entity_id)
