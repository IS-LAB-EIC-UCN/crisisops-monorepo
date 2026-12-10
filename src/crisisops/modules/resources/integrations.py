"""Integración del módulo de recursos (Grupo B) con Personal (Grupo C)."""

from datetime import UTC, datetime

from sqlalchemy.orm import Session

from crisisops.core.exceptions import DomainError
from crisisops.modules.personnel.repository import PersonnelRepository
from crisisops.modules.personnel.service import PersonnelService


def _normalizar_utc(fecha: datetime) -> datetime:
    if fecha.tzinfo is None:
        return fecha.replace(tzinfo=UTC)
    return fecha.astimezone(UTC)


def validar_certificacion_en_grupo_c(
    db: Session,
    responder_id: int,
    skill_code: str,
    momento: datetime | None = None,
) -> None:
    """Valida operador activo, habilidad y certificación vigente usando PersonnelService."""
    ahora = _normalizar_utc(momento or datetime.now(UTC))
    codigo = skill_code.strip().upper()
    if not codigo:
        raise DomainError("Debe indicar un código de habilidad válido.")

    personnel_service = PersonnelService(PersonnelRepository(db))

    perfil = personnel_service.get_responder_certification_profile(
        responder_id=responder_id,
        reference_date=ahora,
    )

    if not perfil.responder.is_active:
        raise DomainError(f"El operador con ID {responder_id} se encuentra inactivo.")

    especialistas = personnel_service.find_specialists(skill_codes=[codigo])
    if all(operador.id != responder_id for operador in especialistas):
        raise DomainError(
            f"El operador {responder_id} no posee la habilidad requerida '{skill_code}'."
        )

    certificaciones = [
        cert for cert in perfil.certifications if cert.skill_code.upper() == codigo
    ]
    if not certificaciones:
        raise DomainError(
            f"El operador {responder_id} no cuenta con certificación para '{skill_code}'."
        )

    vigente = any(
        _normalizar_utc(cert.issued_at) <= ahora < _normalizar_utc(cert.expires_at)
        for cert in certificaciones
    )
    if not vigente:
        raise DomainError(
            f"La certificación del operador {responder_id} "
            f"para '{skill_code}' está vencida o no vigente."
        )
