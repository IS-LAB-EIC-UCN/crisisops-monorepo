"""Esquemas Pydantic públicos del módulo.

Los contratos consumidos por otros módulos deben mantenerse pequeños,
explícitos y versionables.
"""
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from crisisops.modules.emergencies.enums import AuditAction, EmergencyStatus, EmergencyType, Role
from crisisops.shared.enums import Severity


class ValidationDecision(BaseModel):

    model_config = ConfigDict(str_strip_whitespace=True)
    approved: bool
    reason: str|None = Field(default=None, description=
    "Obligatorio cuando approved=False porque indica el motivo del rechazo")


class EmergencyCreate(BaseModel):

    model_config = ConfigDict(str_strip_whitespace=True)

    type: EmergencyType

    type_detail: str|None = Field(
        default=None, max_length=150, description="Requerido/util cuando type=OTHER"
    )
    title: str | None = Field(default=None,min_length=5, max_length=150)

    description: str | None = Field(default=None,min_length=10)

    severity : Severity | None = None

    location_description: str | None = Field(
        default=None,
        min_length=3,
        max_length=250,
        description="Ubicacion"
    )

    date_time: datetime

    reported_by : str = Field(min_length=1, max_length=120)




class EmergencyUpdate(BaseModel):

    model_config = ConfigDict(str_strip_whitespace=True)
    type: EmergencyType | None = None

    type_detail: str | None = Field(
        default=None,
        max_length=150
    )

    title: str | None = Field(
        default=None,
        min_length=5,
        max_length=150
    )

    description: str | None = Field(
        default=None,
        min_length=10
    )

    severity: Severity | None = None

    location_description: str | None = Field(
        default=None,
        min_length=3,
        max_length=250
    )

    date_time: datetime | None = None

class EmergencyRead(BaseModel):

    model_config = ConfigDict(from_attributes=True)#Pydantic solo sabe estrcuturar datos cuando se
    # les pasa un diccionario, los ORM guardan datos como atributos

    id: int
    type: EmergencyType
    title: str | None
    type_detail: str | None
    description: str | None
    severity: Severity | None
    location_description: str | None
    date_time: datetime
    status: EmergencyStatus
    reported_by: str
    created_at: datetime
    updated_at: datetime

'''La clase EmergencyValidate la utilizamos para validar que la Emergencia consultada 
   tenga los datos necesarios para pasar a su validación. 
   La función que obtiene los errores en el caso que 
   la emergencia requiera datos es schemas_validate_emergency(emergency: Emergency) -> None:
   presente en el archivo validators.py
'''
class EmergencyValidate(BaseModel):

    model_config = ConfigDict(from_attributes=True, str_strip_whitespace=True)

    type: EmergencyType
    title: str = Field(min_length=15)
    type_detail: str | None
    description: str = Field(min_length=100)
    severity: Severity
    location_description: str=Field(min_length=5)
    date_time: datetime
    status: EmergencyStatus
    reported_by: str
    created_at: datetime

    @field_validator("type_detail")
    @classmethod
    def detail_required_for_other(cls, value, info):
        if info.data.get("type") == EmergencyType.OTHER and not (value or 
        "").strip():
            raise ValueError("type_detail es obligatorio para OTHER")
        return value

    
class AuditLogRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    emergency_id: int
    action: AuditAction
    actor: str
    actor_role: Role
    occurred_at: datetime
    previous_status: EmergencyStatus | None
    new_status: EmergencyStatus | None
    reason: str | None
    changes: dict[str, Any] | None

class HistoryEntry(BaseModel):
    id: int
    occurred_at: datetime
    action: AuditAction
    actor: str
    actor_role: Role
    previous_status: EmergencyStatus | None
    status_after: EmergencyStatus | None
    severity_after: Severity | None
    reason: str | None
    changes: dict[str, Any] | None


class FieldComparison(BaseModel):
    field: str
    initial_value: Any
    current_value: Any
    changed: bool
    changes_count: int


class EmergencyOverview(BaseModel):
    current: EmergencyRead
    history: list[HistoryEntry]
    comparison: list[FieldComparison]
    total_events: int


class AffectedZoneCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(min_length=2, max_length=120)
    description: str | None = Field(default=None, min_length=3, max_length=250)


class AffectedZoneRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    emergency_id: int
    name: str
    description: str | None
    created_at: datetime
