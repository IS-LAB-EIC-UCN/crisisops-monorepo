from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from crisisops.modules.operations.models import Operation, OperationLog
from crisisops.shared.enums import Priority


class OperationsRepository:
    """Acceso a persistencia del módulo operations."""

    def __init__(self, db_session: Session, actor: str = "system") -> None:
        self.db = db_session
        self.actor = actor

    # HU-01: operaciones

    def create_operation(
        self,
        emergency_id: int,
        name: str,
        priority: Priority,
    ) -> Operation:
        operation = Operation(
            emergency_id=emergency_id,
            name=name,
            priority=priority,
        )
        self.db.add(operation)
        self.db.flush()
        self.db.refresh(operation)
        return operation

    def get_operation(self, operation_id: int) -> Operation | None:
        return self.db.get(Operation, operation_id)

    # HU-08: bitácora

    def add_log(  # HU-08
        self,
        operation_id: int,
        event_type: str,
        mission_id: int | None = None,
        previous_status: str | None = None,
        new_status: str | None = None,
        reason: str | None = None,
    ) -> OperationLog:
        """Guarda un evento en la misma transacción del cambio que lo produce."""
        operation_log = OperationLog(
            operation_id=operation_id,
            mission_id=mission_id,
            event_type=event_type,
            actor=self.actor,
            previous_status=previous_status,
            new_status=new_status,
            reason=reason,
            created_at=datetime.now(UTC),
        )
        self.db.add(operation_log)
        self.db.flush()
        return operation_log

    def list_logs(self, operation_id: int) -> list[OperationLog]:  # HU-08
        statement = (
            select(OperationLog)
            .where(OperationLog.operation_id == operation_id)
            .order_by(OperationLog.created_at, OperationLog.id)
        )
        return list(self.db.scalars(statement))

    def commit(self) -> None:
        self.db.commit()

    def rollback(self) -> None:
        self.db.rollback()
