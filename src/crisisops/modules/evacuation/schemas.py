from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from crisisops.modules.evacuation.models import (
    AlertAudience,
    AlertStatus,
    AlertType,
    EvacuationStatus,
    NotificationChannel,
    NotificationStatus,
    ShelterStatus,
)
from crisisops.shared.enums import Priority


class EvacuationIn(BaseModel):
    emergency_id: int = Field(gt=0, description="ID de la emergencia (Grupo A)")


class EvacuationOut(BaseModel):

    model_config = ConfigDict(from_attributes=True)

    id: int
    emergency_id: str
    status: EvacuationStatus
    people_in_motion: int
    mission_id: int | None = None


class MovimientoPersonasOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    emergency_id: int | None
    people_count: int
    location: str
    recorded_at: datetime


class SituacionRefugioOut(BaseModel):

    refugio_id: int
    nombre: str
    capacidad: int
    ocupacion_actual: int
    personas_en_movimiento: int
    cupos_disponibles: int
    alerta_sobrecupo: bool
    evacuaciones_activas: list[EvacuationOut]
    movimientos_recientes: list[MovimientoPersonasOut]


class SalidaIn(BaseModel):
    """Datos para registrar la salida de una persona o grupo"""

    admission_id: int = Field(gt=0, description="ID de la admisión ACTIVE que deja el refugio.")


class SalidaOut(BaseModel):
    admision_id: int
    refugio_id: int
    codigo_evacuado: str
    cupos_liberados: int
    ocupacion_actual: int
    capacidad: int
    cupos_disponibles: int
    estado_refugio: ShelterStatus
    fecha_salida: datetime


class AdmisionIn(BaseModel):
    evacuee_code: str = Field(min_length=1, max_length=50)
    people_count: int = Field(gt=0)


class AdmisionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    shelter_id: int
    evacuee_code: str
    people_count: int
    status: str
    admitted_at: datetime


class EstadoRefugioIn(BaseModel):
    status: Literal[ShelterStatus.OPEN, ShelterStatus.CLOSED] = Field(
        description="OPEN habilita las admisiones; CLOSED las deshabilita."
    )


class EstadoRefugioOut(BaseModel):
    refugio_id: int
    nombre: str
    estado_anterior: ShelterStatus
    estado_actual: ShelterStatus
    admite_ingresos: bool
    ocupacion_actual: int
    capacidad: int
    cupos_disponibles: int


class EvacuationZoneOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    evacuation_order_id: int
    zone_name: str
    created_at: datetime


class EvacuationZonesIn(BaseModel):
    zones: list[str] = Field(
        min_length=1,
        description="Lista de nombres o códigos de zonas a asociar a la orden de evacuación.",
    )

    @field_validator("zones")
    @classmethod
    def validate_zones_non_empty(cls, value: list[str]) -> list[str]:
        cleaned: list[str] = []
        for item in value:
            stripped = item.strip()
            if not stripped:
                raise ValueError("Cada zona debe ser un texto no vacío.")
            if len(stripped) > 100:
                raise ValueError("Cada zona no puede superar los 100 caracteres.")
            if stripped not in cleaned:
                cleaned.append(stripped)
        if not cleaned:
            raise ValueError("Debe enviar al menos una zona.")
        return cleaned


class EvacuationOrderDetailOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    emergency_id: str
    status: EvacuationStatus
    people_in_motion: int
    updated_at: datetime
    zones: list[EvacuationZoneOut]


class AlertIn(BaseModel):
    evacuation_order_id: int = Field(gt=0)
    alert_type: AlertType
    audience: AlertAudience
    message: str | None = Field(default=None, max_length=500)


class AlertOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    evacuation_order_id: int
    alert_type: AlertType
    audience: AlertAudience
    status: AlertStatus
    message: str | None
    channel: str
    created_at: datetime


class RefugioDisponibleOut(BaseModel):
    refugio_id: int
    nombre: str
    ubicacion: str
    capacidad: int
    ocupacion_actual: int
    cupos_disponibles: int


class ReasignacionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    destino_id: int = Field(gt=0, description="ID del refugio que recibe a las personas.")


class ReasignacionOut(BaseModel):
    admision_origen_id: int
    admision_destino_id: int
    codigo_evacuado: str
    personas: int
    refugio_origen_id: int
    refugio_destino_id: int
    ocupacion_origen: int
    ocupacion_destino: int
    estado_origen: ShelterStatus
    estado_destino: ShelterStatus


class InstruccionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mensaje: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)
    ] = Field(description="Instrucciones de evacuación para los civiles.")


class InstruccionOut(BaseModel):
    id: int
    orden_id: int
    mensaje: str
    canal: NotificationChannel
    estado: NotificationStatus
    fecha: datetime


class MisionEvacuacionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    operation_id: int = Field(gt=0, description="ID de la operación del Grupo D.")
    priority: Priority = Field(
        default=Priority.HIGH, description="Prioridad de la misión de evacuación."
    )


class MisionEvacuacionOut(BaseModel):
    orden_id: int
    mission_id: int
    operation_id: int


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


class ShelterCreateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)
    ]
    location: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=150)
    ]
    capacity: int = Field(gt=0, description="Capacidad autorizada del refugio.")


class ShelterCapacityUpdateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    capacity: int = Field(gt=0, description="Nueva capacidad autorizada.")


class ShelterOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    location: str
    capacity: int
    current_occupancy: int
    status: ShelterStatus



class FamilyGroupCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    family_group_code: str = Field(min_length=1, max_length=50)


class FamilyGroupOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    family_group_code: str
    created_at: datetime


class EvacueeCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    evacuee_code: str = Field(min_length=1, max_length=50)
    family_group_id: int | None = Field(default=None, gt=0)


class EvacueeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    evacuee_code: str
    family_group_id: int | None
    created_at: datetime


class EvacueeFamilyGroupAssign(BaseModel):
    model_config = ConfigDict(extra="forbid")

    family_group_id: int = Field(gt=0)
