from datetime import UTC, datetime, timedelta
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from crisisops.core.database import Base, get_db
from crisisops.core.exceptions import DomainError
from crisisops.main import app
from crisisops.modules.personnel.models import (
    Certification,
    CertificationStatus,
    Responder,
    Skill,
)
from crisisops.modules.personnel.repository import PersonnelRepository
from crisisops.modules.personnel.service import PersonnelService

AHORA = datetime(2026, 12, 7, 12, 0, tzinfo=UTC)


def make_cert(
    issued_at: datetime,
    expires_at: datetime,
    cert_id: int = 1,
    responder_id: int = 1,
    skill_code: str = "PARAMEDIC",
) -> Certification:
    return Certification(
        id=cert_id,
        responder_id=responder_id,
        skill_code=skill_code,
        issued_at=issued_at,
        expires_at=expires_at,
    )


def test_estado_vigente_fuera_de_ventana_de_alerta():
    service = PersonnelService(Mock())
    cert = make_cert(AHORA - timedelta(days=30), AHORA + timedelta(days=60))
    assert (
        service.get_certification_status(cert, reference_date=AHORA, warning_days=30)
        == CertificationStatus.VIGENTE
    )


def test_estado_por_vencer_dentro_de_ventana_de_alerta():
    service = PersonnelService(Mock())
    cert = make_cert(AHORA - timedelta(days=30), AHORA + timedelta(days=15))
    assert (
        service.get_certification_status(cert, reference_date=AHORA, warning_days=30)
        == CertificationStatus.POR_VENCER
    )


def test_estado_por_vencer_en_el_limite_exacto():
    service = PersonnelService(Mock())
    cert = make_cert(AHORA - timedelta(days=30), AHORA + timedelta(days=30))
    assert (
        service.get_certification_status(cert, reference_date=AHORA, warning_days=30)
        == CertificationStatus.POR_VENCER
    )


def test_estado_vencida_cuando_fecha_supera_expiracion():
    service = PersonnelService(Mock())
    cert = make_cert(AHORA - timedelta(days=90), AHORA - timedelta(days=1))
    assert (
        service.get_certification_status(cert, reference_date=AHORA, warning_days=30)
        == CertificationStatus.VENCIDA
    )


def test_estado_vencida_justo_en_momento_de_expiracion():
    service = PersonnelService(Mock())
    cert = make_cert(AHORA - timedelta(days=90), AHORA)
    assert (
        service.get_certification_status(cert, reference_date=AHORA, warning_days=30)
        == CertificationStatus.VENCIDA
    )


def test_warning_days_negativo_lanza_domain_error():
    service = PersonnelService(Mock())
    cert = make_cert(AHORA - timedelta(days=30), AHORA + timedelta(days=60))
    with pytest.raises(DomainError):
        service.get_certification_status(cert, reference_date=AHORA, warning_days=-1)


@pytest.fixture()
def db():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(
        engine, tables=[Responder.__table__, Skill.__table__, Certification.__table__]
    )
    with Session(engine) as session:
        session.add(Skill(code="PARAMEDIC", name="Paramédico", requires_certification=True))
        session.add(Skill(code="RESCUE", name="Rescatista", requires_certification=True))
        session.add(
            Responder(id=1, name="Ana", badge_number="B-10", role="PARAMEDIC", is_active=True)
        )
        session.add(
            Responder(id=2, name="Luis", badge_number="B-20", role="RESCUE", is_active=False)
        )
        session.add(
            Certification(
                id=1,
                responder_id=1,
                skill_code="PARAMEDIC",
                issued_at=AHORA - timedelta(days=100),
                expires_at=AHORA - timedelta(days=5),
            )
        )
        session.add(
            Certification(
                id=2,
                responder_id=1,
                skill_code="RESCUE",
                issued_at=AHORA - timedelta(days=30),
                expires_at=AHORA + timedelta(days=10),
            )
        )
        session.add(
            Certification(
                id=3,
                responder_id=1,
                skill_code="PARAMEDIC",
                issued_at=AHORA - timedelta(days=10),
                expires_at=AHORA + timedelta(days=90),
            )
        )
        session.add(
            Certification(
                id=4,
                responder_id=2,
                skill_code="RESCUE",
                issued_at=AHORA - timedelta(days=100),
                expires_at=AHORA - timedelta(days=10),
            )
        )
        session.commit()
        yield session


def test_lista_solo_vencidas_y_por_vencer_de_personal_activo(db):
    service = PersonnelService(PersonnelRepository(db))
    resultados = service.list_expiring_or_expired_certifications(
        warning_days=30, reference_date=AHORA
    )

    ids_y_estados = {item.id: item.status for item in resultados}
    assert ids_y_estados == {
        1: CertificationStatus.VENCIDA.value,
        2: CertificationStatus.POR_VENCER.value,
    }


def test_endpoint_lista_certificaciones_vencidas_y_por_vencer(db):
    anteriores = app.dependency_overrides.copy()
    app.dependency_overrides = {get_db: lambda: db}
    try:
        client = TestClient(app)
        resp = client.get(
            "/api/v1/personnel/certifications/expiring",
            params={"warning_days": 30, "reference_date": AHORA.isoformat()},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert {item["id"]: item["status"] for item in data} == {
            1: "VENCIDA",
            2: "POR_VENCER",
        }
    finally:
        app.dependency_overrides = anteriores
