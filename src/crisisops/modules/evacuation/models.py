from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import JSON, CheckConstraint, DateTime, ForeignKey, Index, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column

from crisisops.core.database import Base


class EvacuationStatus(StrEnum):
    DRAFT = "DRAFT"
    ISSUED = "ISSUED"
    ACTIVE = "ACTIVE"
    LIFTED = "LIFTED"
    CANCELLED = "CANCELLED"


class ShelterStatus(StrEnum):
    PLANNED = "PLANNED"
    OPEN = "OPEN"
    FULL = "FULL"
    CLOSED = "CLOSED"


class EvacuationOrder(Base):
    """Modelo para el contrato principal GET /evacuations?status=ACTIVE."""

    __tablename__ = "evacuation_orders"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    emergency_id: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    status: Mapped[str] = mapped_column(
        String(30), nullable=False, default=EvacuationStatus.DRAFT.value
    )
    people_in_motion: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
    mission_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)


class Shelter(Base):
    """Tabla shelters definida en el ticket de la Clase 15."""

    __tablename__ = "shelters"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    location: Mapped[str] = mapped_column(String(150), nullable=False)
    capacity: Mapped[int] = mapped_column(Integer, nullable=False)
    current_occupancy: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(
        String(30), nullable=False, default=ShelterStatus.OPEN.value
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class PeopleMovement(Base):
    """Tabla people_movement definida en el ticket de la Clase 15."""

    __tablename__ = "people_movement"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    emergency_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    shelter_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("shelters.id"), nullable=True
    )
    people_count: Mapped[int] = mapped_column(Integer, nullable=False)
    location: Mapped[str] = mapped_column(String(150), nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class AdmissionStatus(StrEnum):
    ACTIVE = "ACTIVE"
    DEPARTED = "DEPARTED"


class ShelterAdmission(Base):

    __tablename__ = "shelter_admissions"
    __table_args__ = (
        CheckConstraint("people_count > 0", name="ck_shelter_admissions_people_count_positive"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    shelter_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("shelters.id"), nullable=False, index=True
    )
    evacuee_code: Mapped[str] = mapped_column(
        String(50), ForeignKey("evacuee_records.evacuee_code"), nullable=False, index=True
    )
    people_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default=AdmissionStatus.ACTIVE.value
    )
    admitted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    departed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class NotificationChannel(StrEnum):
    BANDEJA_INTERNA = "BANDEJA_INTERNA"


class NotificationStatus(StrEnum):
    ENTREGADA = "ENTREGADA"
    FALLIDA = "FALLIDA"


class NotificationAttempt(Base):

    __tablename__ = "notification_attempts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    evacuation_order_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("evacuation_orders.id"), nullable=False, index=True
    )
    message: Mapped[str] = mapped_column(String(500), nullable=False)
    channel: Mapped[str] = mapped_column(
        String(30), nullable=False, default=NotificationChannel.BANDEJA_INTERNA.value
    )
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default=NotificationStatus.ENTREGADA.value
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class AuditLog(Base):
    __tablename__ = "audit_logs"
    __table_args__ = (
        Index(
            "ix_audit_logs_entity_history",
            "entity_type",
            "entity_id",
            "occurred_at",
            "id",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    entity_type: Mapped[str] = mapped_column(String(50), nullable=False)
    entity_id: Mapped[str] = mapped_column(String(100), nullable=False)
    event_type: Mapped[str] = mapped_column(String(50), nullable=False)
    actor: Mapped[str] = mapped_column(String(120), nullable=False)
    previous_value: Mapped[Any | None] = mapped_column(JSON, nullable=True)
    new_value: Mapped[Any | None] = mapped_column(JSON, nullable=True)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class FamilyGroup(Base):
    __tablename__ = "family_groups"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    family_group_code: Mapped[str] = mapped_column(String(50), unique=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class EvacueeRecord(Base):
    __tablename__ = "evacuee_records"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    evacuee_code: Mapped[str] = mapped_column(String(50), unique=True, nullable=False, index=True)
    family_group_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("family_groups.id"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
