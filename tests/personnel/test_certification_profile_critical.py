from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from crisisops.core.database import Base, get_db
from crisisops.main import app
from crisisops.modules.personnel.models import (
    Certification,
    PersonnelAssignment,
    Responder,
    ResponderSkill,
    ResponderUnavailability,
    Shift,
    Skill,
)

TABLAS = [
    Responder,
    Skill,
    ResponderSkill,
    Certification,
    Shift,
    PersonnelAssignment,
    ResponderUnavailability,
]
HOY = datetime(2026, 12, 7, 12, 0, tzinfo=UTC)
INICIO = datetime(2026, 12, 10, 8, 0, tzinfo=UTC)
FIN = datetime(2026, 12, 10, 16, 0, tzinfo=UTC)
ELEGIBLES = "/api/v1/personnel/responders/eligible"

VIGENTE = 1
POR_VENCER = 2
VENCIDA = 3
SIN_CERTIFICACIONES = 4


def perfil_url(responder_id):
    return f"/api/v1/personnel/responders/{responder_id}/certifications/profile"


def agregar_brigadista(session, responder_id, expires_at=None):
    session.add(
        Responder(
            id=responder_id,
            name=f"Brigadista {responder_id}",
            badge_number=f"B-{responder_id}",
            role="PARAMEDIC",
        )
    )
    session.add(ResponderSkill(responder_id=responder_id, skill_code="PARAMEDIC"))
    session.add(
        Shift(
            responder_id=responder_id,
            start_time=datetime(2026, 12, 10, 0, 0, tzinfo=UTC),
            end_time=datetime(2026, 12, 11, 0, 0, tzinfo=UTC),
        )
    )
    if expires_at is not None:
        session.add(
            Certification(
                responder_id=responder_id,
                skill_code="PARAMEDIC",
                issued_at=datetime(2025, 1, 1, tzinfo=UTC),
                expires_at=expires_at,
            )
        )


@pytest.fixture()
def db():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine, tables=[t.__table__ for t in TABLAS])
    with Session(engine) as session:
        session.add(Skill(code="PARAMEDIC", name="Paramédico", requires_certification=True))
        agregar_brigadista(session, VIGENTE, datetime(2027, 6, 1, tzinfo=UTC))
        agregar_brigadista(session, POR_VENCER, datetime(2026, 12, 20, tzinfo=UTC))
        agregar_brigadista(session, VENCIDA, datetime(2026, 12, 1, tzinfo=UTC))
        session.add(
            Responder(
                id=SIN_CERTIFICACIONES,
                name="Brigadista sin certificaciones",
                badge_number="B-4",
                role="DRIVER",
            )
        )
        session.commit()
        yield session


@pytest.fixture()
def client(db):
    anteriores = app.dependency_overrides.copy()
    app.dependency_overrides = {get_db: lambda: db}
    yield TestClient(app)
    app.dependency_overrides = anteriores


def obtener_perfil(client, responder_id, **params):
    return client.get(
        perfil_url(responder_id),
        params={"reference_date": HOY.isoformat(), **params},
    )


def buscar_elegibles(client, **extra):
    body = {
        "start_time": INICIO.isoformat(),
        "end_time": FIN.isoformat(),
        "required_skills": ["PARAMEDIC"],
        **extra,
    }
    response = client.post(ELEGIBLES, json=body)
    assert response.status_code == 200
    return sorted(r["id"] for r in response.json())


def test_perfil_con_certificacion_vigente_no_tiene_alertas(client):
    response = obtener_perfil(client, VIGENTE)

    assert response.status_code == 200
    body = response.json()
    assert body["responder"]["id"] == VIGENTE
    assert [c["status"] for c in body["certifications"]] == ["VIGENTE"]
    assert body["has_certification_alerts"] is False
    assert body["eligible_for_critical_missions"] is True


def test_perfil_destaca_certificacion_por_vencer(client):
    body = obtener_perfil(client, POR_VENCER).json()

    assert [c["status"] for c in body["certifications"]] == ["POR_VENCER"]
    assert body["has_certification_alerts"] is True
    assert body["eligible_for_critical_missions"] is False


def test_perfil_destaca_certificacion_vencida(client):
    body = obtener_perfil(client, VENCIDA).json()

    assert [c["status"] for c in body["certifications"]] == ["VENCIDA"]
    assert body["has_certification_alerts"] is True
    assert body["eligible_for_critical_missions"] is False


def test_perfil_respeta_los_dias_de_aviso_configurados(client):
    body = obtener_perfil(client, POR_VENCER, warning_days=5).json()

    assert [c["status"] for c in body["certifications"]] == ["VIGENTE"]
    assert body["eligible_for_critical_missions"] is True


def test_perfil_sin_certificaciones_no_tiene_alertas(client):
    body = obtener_perfil(client, SIN_CERTIFICACIONES).json()

    assert body["certifications"] == []
    assert body["has_certification_alerts"] is False
    assert body["eligible_for_critical_missions"] is True


def test_perfil_de_brigadista_inexistente_retorna_404(client):
    assert obtener_perfil(client, 999).status_code == 404


def test_perfil_con_dias_de_aviso_negativos_retorna_422(client):
    assert obtener_perfil(client, VIGENTE, warning_days=-1).status_code == 422


def test_mision_no_critica_mantiene_a_quien_tiene_certificacion_por_vencer(client):
    assert buscar_elegibles(client) == [VIGENTE, POR_VENCER]


def test_mision_critica_excluye_certificaciones_por_vencer_y_vencidas(client):
    assert buscar_elegibles(client, critical=True) == [VIGENTE]


def test_mision_critica_respeta_los_dias_de_aviso_configurados(client):
    assert buscar_elegibles(client, critical=True, warning_days=5) == [VIGENTE, POR_VENCER]


def test_busqueda_con_dias_de_aviso_negativos_retorna_422(client):
    response = client.post(
        ELEGIBLES,
        json={
            "start_time": INICIO.isoformat(),
            "end_time": FIN.isoformat(),
            "required_skills": ["PARAMEDIC"],
            "critical": True,
            "warning_days": -1,
        },
    )

    assert response.status_code == 422
