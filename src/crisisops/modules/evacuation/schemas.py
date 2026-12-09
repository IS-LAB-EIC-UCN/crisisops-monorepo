from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from crisisops.modules.evacuation.models import EvacuationStatus, ShelterStatus


class EvacuationOut(BaseModel):

    model_config = ConfigDict(from_attributes=True)

    id: int
    emergency_id: str
    status: EvacuationStatus
    people_in_motion: int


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