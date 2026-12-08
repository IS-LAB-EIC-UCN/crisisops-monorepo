from collections.abc import Iterable
from enum import StrEnum
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, computed_field, field_validator

from crisisops.modules.operations.models import AssignmentStatus
from crisisops.modules.operations.schemas.assignment import (
    PersonnelAssignmentRead,
    ResourceAssignmentRead,
)

ACTIVE_ASSIGNMENT_STATUSES = frozenset(
    {
        AssignmentStatus.RESERVED,
        AssignmentStatus.CONFIRMED,
    }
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


def _filter_active_assignments(assignments: Iterable[object] | None) -> list[object]:
    """Mantiene solo asignaciones activas (RESERVED o CONFIRMED), excluyendo RELEASED."""
    active: list[object] = []
    for assignment in assignments or []:
        status = (
            assignment.get("status")
            if isinstance(assignment, dict)
            else getattr(assignment, "status", None)
        )
        if getattr(status, "value", status) in ACTIVE_ASSIGNMENT_STATUSES:
            active.append(assignment)
    return active


class _MissionRequirementResponse(BaseModel):
    """Base común para requisitos con asignaciones activas y cobertura."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    mission_id: int
    quantity: int
    assignments: list[Any] = Field(default_factory=list)

    @field_validator("assignments", mode="before")
    @classmethod
    def keep_active_assignments(
        cls, assignments: Iterable[object] | None
    ) -> list[object]:
        return _filter_active_assignments(assignments)

    @computed_field
    @property
    def covered(self) -> bool:
        return len(self.assignments) >= self.quantity


class MissionResourceRequirementResponse(_MissionRequirementResponse):
    resource_type: str
    assignments: list[ResourceAssignmentRead] = Field(default_factory=list)


class MissionPersonnelRequirementResponse(_MissionRequirementResponse):
    profile: str
    assignments: list[PersonnelAssignmentRead] = Field(default_factory=list)
