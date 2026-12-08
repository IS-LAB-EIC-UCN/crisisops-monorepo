from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from crisisops.modules.operations.models import OperationLog


class OperationLogsRepository:
    """Acceso transaccional a los eventos de auditoría de operaciones."""

    def __init__(self, db_session: Session) -> None:
        self.db = db_session

    def create_log(
        self,
        operation_id: int,
        mission_id: int | None,
        event_type: str,
        actor: str,
        previous_status: str | None,
        new_status: str | None,
    ) -> OperationLog:
        operation_log = OperationLog(
            operation_id=operation_id,
            mission_id=mission_id,
            event_type=event_type,
            actor=actor,
            previous_status=previous_status,
            new_status=new_status,
            created_at=datetime.now(UTC),
        )
        self.db.add(operation_log)
        self.db.flush()
        return operation_log

    def list_for_operation(self, operation_id: int) -> list[OperationLog]:
        statement = (
            select(OperationLog)
            .where(OperationLog.operation_id == operation_id)
            .order_by(OperationLog.created_at.asc(), OperationLog.id.asc())
        )
        return list(self.db.scalars(statement).all())
