from typing import Annotated

from fastapi import APIRouter, Depends, Path
from sqlalchemy.orm import Session

from crisisops.core.database import get_db
from crisisops.modules.audit.repository import AuditRepository
from crisisops.modules.audit.schemas import AuditLogRead
from crisisops.modules.audit.service import AuditService

router = APIRouter(prefix="/audit", tags=["Auditoría"])


def get_audit_service(db: Annotated[Session, Depends(get_db)]) -> AuditService:
    return AuditService(AuditRepository(db))


AuditServiceDEP = Annotated[AuditService, Depends(get_audit_service)]
EntityTypePath = Annotated[str, Path(min_length=1, max_length=50, pattern=r"^[a-z][a-z0-9_]*$")]
EntityIdPath = Annotated[str, Path(min_length=1, max_length=100)]


@router.get(
    "/{entity_type}/{entity_id}",
    response_model=list[AuditLogRead],
    summary="Consultar el historial de auditoría de una entidad",
)
def consultar_historial(
    entity_type: EntityTypePath,
    entity_id: EntityIdPath,
    service: AuditServiceDEP,
) -> list[AuditLogRead]:
    return [
        AuditLogRead.model_validate(entry) for entry in service.get_history(entity_type, entity_id)
    ]


@router.get("/health", tags=["Health"])
def health_check() -> dict[str, str]:
    return {"status": "ok"}
