from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from crisisops.modules.personnel.models import MobilizationStatus

def _to_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


class AssignmentCreate(BaseModel):
    mission_id: int | None = None
    start_at: datetime
    end_at: datetime

class AssignmentResponse(BaseModel):
    id: int
    responder_id: int
    mission_id: int | None
    start_at: datetime
    end_at: datetime
    status: str

    model_config = ConfigDict(from_attributes=True)

class EligibilityQuery(BaseModel):
    start_time: datetime
    end_time: datetime
    required_skills: list[str] = Field(default_factory=list)

class ResponderOut(BaseModel):
    id: int
    name: str
    badge_number: str
    role: str
    is_active: bool
    model_config = ConfigDict(from_attributes=True)


class AvailableRespondersResponse(BaseModel):
    """Resultado del filtro de personal de turno y disponible (H04)."""
    count: int
    responders: list[ResponderOut]


class BrigadeValidationRequest(BaseModel):
    """Solicitud para comprobar la cobertura de competencias de una brigada (H03 - T3.1)."""
    responder_ids: list[int] = Field(
        ...,
        min_length=1,
        description="Lista de identificadores de brigadistas que conforman la brigada",
    )
    required_skills: list[str] = Field(
        ...,
        min_length=1,
        description="Lista de competencias/habilidades requeridas para la misión",
    )


class BrigadeValidationResponse(BaseModel):
    """Resultado de la validación de cobertura de brigada para los criterios de H03."""
    is_valid: bool = Field(
        ...,
        description="True si la brigada cubre todas las competencias; False en caso contrario",
    )
    missing_skills: list[str] = Field(
        default_factory=list,
        description="Lista de competencias faltantes (vacía si la cobertura es completa)",
    )


class CertificationUpdate(BaseModel):
    issued_at: datetime = Field(
        ...,
        description="Fecha y hora de emision de la certificacion",
    )
    expires_at: datetime = Field(
        ...,
        description="Fecha y hora de expiracion de la certificacion",
    )

    @model_validator(mode="after")
    def validate_dates(self) -> "CertificationUpdate":
        if _to_utc(self.expires_at) <= _to_utc(self.issued_at):
            raise ValueError(
                "La fecha de expiracion debe ser posterior a la fecha de emision."
            )
        return self


class CertificationCreate(BaseModel):
    skill_code: str = Field(
        ...,
        min_length=1,
        description="Codigo de la competencia certificada",
    )
    issued_at: datetime = Field(
        ...,
        description="Fecha y hora de emision de la certificacion",
    )
    expires_at: datetime = Field(
        ...,
        description="Fecha y hora de expiracion de la certificacion",
    )

    @field_validator("skill_code")
    @classmethod
    def validate_skill_code(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("El codigo de competencia no puede estar vacio.")
        return cleaned

    @model_validator(mode="after")
    def validate_dates(self) -> "CertificationCreate":
        if _to_utc(self.expires_at) <= _to_utc(self.issued_at):
            raise ValueError(
                "La fecha de expiracion debe ser posterior a la fecha de emision."
            )
        return self


class CertificationResponse(BaseModel):
    id: int
    responder_id: int
    skill_code: str
    issued_at: datetime
    expires_at: datetime

    model_config = ConfigDict(from_attributes=True)


class MobilizationResponseCreate(BaseModel):
    response: Literal["CONFIRMED", "REJECTED"]

    token: str = Field(
        min_length=43,
        max_length=43,
        pattern=r"^[A-Za-z0-9_-]+$"
    )


class MobilizationNotificationResponse(BaseModel):
    id: int
    mission_id: int
    responder_id: int
    status: MobilizationStatus
    created_at: datetime
    responded_at: datetime | None

    model_config = ConfigDict(from_attributes=True)

    @field_validator("created_at", "responded_at")
    @classmethod
    def normalize_dates(cls, value: datetime | None) -> datetime | None:
        return _to_utc(value) if value is not None else None
