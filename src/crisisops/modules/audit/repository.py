from sqlalchemy import select
from sqlalchemy.orm import Session

from crisisops.modules.audit.models import AuditLog


class AuditRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def add(self, entry: AuditLog) -> AuditLog:
        self.db.add(entry)
        self.db.flush()
        return entry

    def get_history(self, entity_type: str, entity_id: str) -> list[AuditLog]:
        statement = (
            select(AuditLog)
            .where(
                AuditLog.entity_type == entity_type,
                AuditLog.entity_id == entity_id,
            )
            .order_by(AuditLog.occurred_at.desc(), AuditLog.id.desc())
        )
        return list(self.db.scalars(statement).all())
