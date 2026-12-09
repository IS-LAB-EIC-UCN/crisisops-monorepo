from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from crisisops.modules.personnel.schemas import (
    CertificationCreate,
    CertificationResponse,
    CertificationUpdate,
)


def dt(day: int, hour: int = 10, tz=UTC) -> datetime:
    return datetime(2026, 12, day, hour, 0, tzinfo=tz)


def test_certification_update_valido():
    data = CertificationUpdate(issued_at=dt(1), expires_at=dt(15))
    assert data.issued_at == dt(1)
    assert data.expires_at == dt(15)


def test_certification_update_rechaza_expiracion_anterior_a_emision():
    with pytest.raises(ValidationError) as exc_info:
        CertificationUpdate(issued_at=dt(15), expires_at=dt(1))
    assert "posterior" in str(exc_info.value)


def test_certification_update_rechaza_fechas_iguales():
    with pytest.raises(ValidationError) as exc_info:
        CertificationUpdate(issued_at=dt(10), expires_at=dt(10))
    assert "posterior" in str(exc_info.value)


def test_certification_update_maneja_fechas_con_y_sin_zona_horaria():
    data = CertificationUpdate(
        issued_at=dt(1, tz=None),
        expires_at=dt(10, tz=UTC),
    )
    assert data.expires_at > data.issued_at.replace(tzinfo=UTC)

    with pytest.raises(ValidationError):
        CertificationUpdate(
            issued_at=dt(10, tz=UTC),
            expires_at=dt(1, tz=None),
        )


def test_certification_create_valido_y_normaliza_skill_code():
    data = CertificationCreate(
        skill_code="  PARAMEDIC  ",
        issued_at=dt(1),
        expires_at=dt(20),
    )
    assert data.skill_code == "PARAMEDIC"


def test_certification_create_rechaza_skill_code_en_blanco():
    with pytest.raises(ValidationError):
        CertificationCreate(
            skill_code="   ",
            issued_at=dt(1),
            expires_at=dt(20),
        )


def test_certification_create_rechaza_expiracion_invalida():
    with pytest.raises(ValidationError) as exc_info:
        CertificationCreate(
            skill_code="RESCUE",
            issued_at=dt(20),
            expires_at=dt(5),
        )
    assert "posterior" in str(exc_info.value)


def test_certification_response_serializa_atributos():
    resp = CertificationResponse(
        id=1,
        responder_id=7,
        skill_code="PARAMEDIC",
        issued_at=dt(1),
        expires_at=dt(30),
    )
    assert resp.id == 1
    assert resp.responder_id == 7
    assert resp.skill_code == "PARAMEDIC"
