from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, model_validator

from crisisops.modules.operations.models import MissionStatus
from crisisops.modules.operations.schemas.hu02_requirement import (
    MissionPersonnelRequirementResponse,
    MissionResourceRequirementResponse,
)
from crisisops.shared.enums import Priority


# --- HU-02: Misiones ---
class MissionCreate(BaseModel):  # HU-02
    model_config = ConfigDict(str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=150)
    priority: Priority
    planned_start_at: datetime | None = None
    planned_end_at: datetime | None = None

    @model_validator(mode="after")
    def validate_planned_window(self) -> "MissionCreate":
        if (
            self.planned_start_at is not None
            and self.planned_end_at is not None
            and self.planned_end_at <= self.planned_start_at
        ):
            raise ValueError("planned_end_at debe ser posterior a planned_start_at")
        return self


class MissionSummaryResponse(BaseModel):  # HU-09
    model_config = ConfigDict(from_attributes=True)
    id: int
    operation_id: int
    name: str
    priority: Priority
    status: MissionStatus
    planned_start_at: datetime | None = None
    planned_end_at: datetime | None = None
    created_at: datetime


class MissionResponse(MissionSummaryResponse):  # HU-02, HU-09
    resource_requirements: list[MissionResourceRequirementResponse] = Field(default_factory=list)
    personnel_requirements: list[MissionPersonnelRequirementResponse] = Field(default_factory=list)


class MissionPriorityUpdate(BaseModel):  # HU-10
    model_config = ConfigDict(str_strip_whitespace=True)
    priority: Priority
    reason: str = Field(min_length=1, max_length=500)


class MissionCancel(BaseModel):  # HU-07
    model_config = ConfigDict(str_strip_whitespace=True)
    reason: str | None = Field(default=None, max_length=500)
