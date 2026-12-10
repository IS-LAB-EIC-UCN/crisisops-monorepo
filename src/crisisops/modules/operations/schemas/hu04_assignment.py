from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict

from crisisops.modules.operations.models import AssignmentStatus


class AssignmentResponse(BaseModel):
    id: int
    requirement_id: int
    kind: Literal["RESOURCE", "PERSONNEL"]
    item_id: int
    external_ref: str | None
    status: AssignmentStatus


class ResourceAssignmentRead(BaseModel):  # HU-09
    model_config = ConfigDict(from_attributes=True)

    id: int
    resource_id: int
    external_ref: str | None
    status: AssignmentStatus
    assigned_at: datetime


class PersonnelAssignmentRead(BaseModel):  # HU-09
    model_config = ConfigDict(from_attributes=True)

    id: int
    responder_id: int
    external_ref: str | None
    status: AssignmentStatus
    assigned_at: datetime
