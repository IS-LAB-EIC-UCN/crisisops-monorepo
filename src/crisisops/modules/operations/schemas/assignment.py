from typing import Literal

from pydantic import BaseModel

from crisisops.modules.operations.models import AssignmentStatus


class AssignmentResponse(BaseModel):
    id: int
    requirement_id: int
    kind: Literal["RESOURCE", "PERSONNEL"]
    item_id: int
    external_ref: str | None
    status: AssignmentStatus
