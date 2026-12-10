"""Modelos ORM propiedad de este módulo.

Regla: este archivo no debe importar modelos ORM de otros módulos sin una
decisión arquitectónica común documentada.
"""
from __future__ import annotations

import enum
from datetime import datetime
from secrets import token_urlsafe

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from crisisops.core.database import Base


class Responder(Base):
    __tablename__ = "responders"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    badge_number: Mapped[str] = mapped_column(String(20), nullable=False, unique=True)
    role: Mapped[str] = mapped_column(String(50), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    skills: Mapped[list[ResponderSkill]] = relationship(back_populates="responder")
    certifications: Mapped[list[Certification]] = relationship(back_populates="responder")
    shifts: Mapped[list[Shift]] = relationship(back_populates="responder")
    assignments: Mapped[list[PersonnelAssignment]] = relationship(back_populates="responder")
    unavailabilities: Mapped[list[ResponderUnavailability]] = relationship(
        back_populates="responder"
    )


class Skill(Base):
    __tablename__ = "skills"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(50), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    requires_certification: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class ResponderSkill(Base):
    __tablename__ = "responder_skills"
    __table_args__ = (UniqueConstraint("responder_id", "skill_code"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    responder_id: Mapped[int] = mapped_column(ForeignKey("responders.id"), nullable=False)
    skill_code: Mapped[str] = mapped_column(ForeignKey("skills.code"), nullable=False)

    responder: Mapped[Responder] = relationship(back_populates="skills")


class CertificationStatus(enum.StrEnum):
    VIGENTE = "VIGENTE"
    POR_VENCER = "POR_VENCER"
    VENCIDA = "VENCIDA"


class Certification(Base):
    __tablename__ = "certifications"

    id: Mapped[int] = mapped_column(primary_key=True)
    responder_id: Mapped[int] = mapped_column(ForeignKey("responders.id"), nullable=False)
    skill_code: Mapped[str] = mapped_column(ForeignKey("skills.code"), nullable=False)
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    responder: Mapped[Responder] = relationship(back_populates="certifications")

    def is_valid_for(self, start: datetime, end: datetime | None = None) -> bool:
        if end is None:
            return self.issued_at <= start < self.expires_at
        return self.issued_at <= start and self.expires_at >= end


class Shift(Base):
    __tablename__ = "shifts"

    id: Mapped[int] = mapped_column(primary_key=True)
    responder_id: Mapped[int] = mapped_column(ForeignKey("responders.id"), nullable=False)
    start_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    end_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    responder: Mapped[Responder] = relationship(back_populates="shifts")

    def covers(self, start: datetime, end: datetime) -> bool:
        return self.start_time <= start and self.end_time >= end


class AssignmentStatus(enum.StrEnum):
    RESERVED = "RESERVED"
    ACTIVE = "ACTIVE"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"


class PersonnelAssignment(Base):
    __tablename__ = "personnel_assignments"
    __table_args__ = (
        CheckConstraint("start_at < end_at", name="ck_assignment_start_before_end"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    responder_id: Mapped[int] = mapped_column(
        ForeignKey("responders.id"), nullable=False, index=True
    )
    mission_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    start_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    end_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[AssignmentStatus] = mapped_column(
        Enum(AssignmentStatus), nullable=False, default=AssignmentStatus.ACTIVE
    )
    responder: Mapped[Responder] = relationship(back_populates="assignments")

    def overlaps(self, start: datetime, end: datetime) -> bool:
        if start >= end:
            raise ValueError("start debe ser anterior a end")
        return self.start_at < end and start < self.end_at


class UnavailabilityReason(enum.StrEnum):
    LICENCIA_MEDICA = "LICENCIA_MEDICA"
    DESCANSO = "DESCANSO"
    EMERGENCIA_PERSONAL = "EMERGENCIA_PERSONAL"


class ResponderUnavailability(Base):
    __tablename__ = "responder_unavailabilities"
    __table_args__ = (
        CheckConstraint("starts_at < ends_at", name="ck_unavailability_start_before_end"),
        Index("ix_unavailability_responder_period", "responder_id", "starts_at", "ends_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    responder_id: Mapped[int] = mapped_column(ForeignKey("responders.id"), nullable=False)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    reason: Mapped[UnavailabilityReason] = mapped_column(
        Enum(UnavailabilityReason, native_enum=False, length=30, validate_strings=True),
        nullable=False,
    )
    notes: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    responder: Mapped[Responder] = relationship(back_populates="unavailabilities")

    def overlaps(self, start: datetime, end: datetime) -> bool:
        if start >= end:
            raise ValueError("start debe ser anterior a end")
        return self.starts_at < end and start < self.ends_at

    def is_active_at(self, moment: datetime) -> bool:
        return self.starts_at <= moment < self.ends_at


class MobilizationStatus(enum.StrEnum):
    PENDING = "PENDING"
    CONFIRMED = "CONFIRMED"
    REJECTED = "REJECTED"


class MobilizationNotification(Base):
    __tablename__ = "mobilization_notifications"
    __table_args__ = (
        CheckConstraint(
            "(status = 'PENDING' AND responded_at IS NULL) OR "
            "(status IN ('CONFIRMED', 'REJECTED') AND responded_at IS NOT NULL)",
            name="ck_mobilization_response_date",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    mission_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    responder_id: Mapped[int] = mapped_column(ForeignKey("responders.id"), nullable=False)
    response_token: Mapped[str] = mapped_column(
        String(64), nullable=False, unique=True, default=lambda: token_urlsafe(32)
    )
    status: Mapped[MobilizationStatus] = mapped_column(
        Enum(
            MobilizationStatus,
            native_enum=False,
            create_constraint=True,
            name="ck_mobilization_status",
            length=10,
        ),
        nullable=False,
        default=MobilizationStatus.PENDING,
        server_default=MobilizationStatus.PENDING.value,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    responded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
