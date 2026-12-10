from sqlalchemy import select
from sqlalchemy.orm import Session

from crisisops.modules.emergencies.models import (
    Emergency,
    EmergencyAffectedZone,
    EmergencyAuditLog,
)
from crisisops.modules.emergencies.schemas import EmergencyCreate


class EmergenciesRepository:
    """Acceso a persistencia del módulo emergencies."""

    def __init__(self, db: Session) -> None:
        self.db = db





    def get(self, emergency_id: int)-> Emergency | None:
        return self.db.get(Emergency, emergency_id)





    def add(self,emergency: EmergencyCreate) -> Emergency:
        self.db.add(emergency)
        self.db.flush()

        return emergency





    def update(self,emergency: Emergency) -> Emergency:
        self.db.add(emergency)
        self.db.flush()
        return emergency

    def list_audit_logs(self, emergency_id: int) -> list[EmergencyAuditLog]:
        statement = (
            select(EmergencyAuditLog)
            .where(EmergencyAuditLog.emergency_id == emergency_id)
            .order_by(EmergencyAuditLog.occurred_at, EmergencyAuditLog.id )
        )
        return list(self.db.scalars(statement))

    def add_affected_zone(self, zone: EmergencyAffectedZone) -> EmergencyAffectedZone:
        self.db.add(zone)
        self.db.flush()
        return zone

    def list_affected_zones(self, emergency_id: int) -> list[EmergencyAffectedZone]:
        statement = (
            select(EmergencyAffectedZone)
            .where(EmergencyAffectedZone.emergency_id == emergency_id)
            .order_by(EmergencyAffectedZone.created_at, EmergencyAffectedZone.id)
        )
        return list(self.db.scalars(statement))

    def affected_zone_exists(self, emergency_id: int, name: str) -> bool:
        normalized = name.lower()
        return any(
            zone.name.lower() == normalized
            for zone in self.list_affected_zones(emergency_id)
        )