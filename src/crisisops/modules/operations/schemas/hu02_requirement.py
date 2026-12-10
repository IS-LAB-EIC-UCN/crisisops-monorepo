from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, computed_field, field_validator

from crisisops.modules.operations.models import AssignmentStatus
from crisisops.modules.operations.schemas.hu04_assignment import (
    PersonnelAssignmentRead,
    ResourceAssignmentRead,
)


class RequirementType(StrEnum):
    RESOURCE = "RESOURCE"
    PERSONNEL = "PERSONNEL"


class ResourceRequirementCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    type: Literal[RequirementType.RESOURCE] = RequirementType.RESOURCE
    resource_type: str = Field(min_length=1, max_length=100)
    quantity: int = Field(ge=1, description="Debe ser mayor o igual a 1")


class PersonnelRequirementCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    type: Literal[RequirementType.PERSONNEL] = RequirementType.PERSONNEL
    profile: str = Field(min_length=1, max_length=100)
    quantity: int = Field(ge=1, description="Debe ser mayor o igual a 1")


RequirementCreate = Annotated[
    ResourceRequirementCreate | PersonnelRequirementCreate,
    Field(discriminator="type"),
]


class ResourceRequirementResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    mission_id: int
    resource_type: str
    quantity: int


class PersonnelRequirementResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    mission_id: int
    profile: str
    quantity: int


RequirementResponse = ResourceRequirementResponse | PersonnelRequirementResponse


class _MissionRequirementResponse(BaseModel):  # HU-09
    """Base común para requisitos con asignaciones activas y cobertura (HU-09)."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    mission_id: int
    quantity: int
    assignments: list = Field(default_factory=list)

    @field_validator("assignments", mode="before")
    @classmethod
    def keep_active_assignments(cls, assignments: list) -> list:
        """Muestra solo las asignaciones RESERVED o CONFIRMED; las RELEASED no cuentan."""
        return [a for a in assignments if a.status != AssignmentStatus.RELEASED]

    @computed_field
    @property
    def covered(self) -> bool:
        return len(self.assignments) >= self.quantity


class MissionResourceRequirementResponse(_MissionRequirementResponse):  # HU-09
    resource_type: str
    assignments: list[ResourceAssignmentRead] = Field(default_factory=list)


class MissionPersonnelRequirementResponse(_MissionRequirementResponse):  # HU-09
    profile: str
    assignments: list[PersonnelAssignmentRead] = Field(default_factory=list)
