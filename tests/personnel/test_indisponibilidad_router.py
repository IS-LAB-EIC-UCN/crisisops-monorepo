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
BASE = "/api/v1/personnel"
ELEGIBLES = f"{BASE}/responders/eligible"
DISPONIBLES = f"{BASE}/responders/available"


def url(responder_id):
    return f"{BASE}/responders/{responder_id}/unavailabilities"


def fecha(hora):
    return datetime(2026, 12, 10, hora, 0, tzinfo=UTC)


def periodo(inicio, fin, motivo="DESCANSO", notas=None):
    cuerpo = {"inicio": inicio.isoformat(), "fin": fin.isoformat(), "motivo": motivo}
    if notas is not None:
        cuerpo["notas"] = notas
    return cuerpo


def busqueda(inicio, fin):
    return {
        "required_skills": ["RESCUE"],
        "start_time": inicio.isoformat(),
        "end_time": fin.isoformat(),
    }


@pytest.fixture()
def client():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine, tables=[t.__table__ for t in TABLAS])
    with Session(engine) as session:
        session.add(Skill(code="RESCUE", name="Rescate", requires_certification=False))
        for responder_id in (1, 2):
            session.add(
                Responder(
                    id=responder_id,
                    name=f"Brigadista {responder_id}",
                    badge_number=f"B-{responder_id}",
                    role="RESCUE",
                )
            )
            session.add(ResponderSkill(responder_id=responder_id, skill_code="RESCUE"))
            session.add(
                Shift(
                    responder_id=responder_id,
                    start_time=datetime(2026, 12, 10, 0, 0, tzinfo=UTC),
                    end_time=datetime(2026, 12, 11, 0, 0, tzinfo=UTC),
                )
            )
        session.commit()
        app.dependency_overrides[get_db] = lambda: session
        with TestClient(app) as test_client:
            yield test_client
        app.dependency_overrides.clear()
    engine.dispose()


def ids_elegibles(client, inicio, fin):
    return [r["id"] for r in client.post(ELEGIBLES, json=busqueda(inicio, fin)).json()]


class TestRegistrar:
    def test_registra_y_retorna_201(self, client):
        respuesta = client.post(
            url(1), json=periodo(fecha(10), fecha(14), "licencia_medica", "Reposo")
        )
        assert respuesta.status_code == 201
        datos = respuesta.json()
        assert datos["id"] is not None
        assert datos["brigadista_id"] == 1
        assert datos["motivo"] == "LICENCIA_MEDICA"
        assert datos["notas"] == "Reposo"

    def test_lista_periodos_registrados(self, client):
        client.post(url(1), json=periodo(fecha(15), fecha(16)))
        client.post(url(1), json=periodo(fecha(10), fecha(12)))
        respuesta = client.get(url(1))
        assert respuesta.status_code == 200
        assert [p["motivo"] for p in respuesta.json()] == ["DESCANSO", "DESCANSO"]
        assert len(respuesta.json()) == 2

    def test_lista_vacia_sin_periodos(self, client):
        assert client.get(url(2)).json() == []

    def test_fin_anterior_a_inicio_retorna_422_descriptivo(self, client):
        respuesta = client.post(url(1), json=periodo(fecha(14), fecha(10)))
        assert respuesta.status_code == 422
        assert "posterior a la fecha de inicio" in str(respuesta.json()["detail"])

    def test_fin_igual_a_inicio_retorna_422(self, client):
        assert client.post(url(1), json=periodo(fecha(10), fecha(10))).status_code == 422

    def test_motivo_invalido_retorna_422(self, client):
        respuesta = client.post(url(1), json=periodo(fecha(10), fecha(12), "VACACIONES"))
        assert respuesta.status_code == 422
        assert "LICENCIA_MEDICA" in respuesta.json()["detail"]

    def test_campos_faltantes_retorna_422(self, client):
        assert client.post(url(1), json={"motivo": "DESCANSO"}).status_code == 422

    def test_brigadista_inexistente_retorna_404(self, client):
        assert client.post(url(999), json=periodo(fecha(10), fecha(12))).status_code == 404
        assert client.get(url(999)).status_code == 404


class TestEfectoEnBusquedas:
    def test_durante_el_periodo_se_descarta_de_la_busqueda(self, client):
        assert ids_elegibles(client, fecha(11), fecha(13)) == [1, 2]
        client.post(url(1), json=periodo(fecha(10), fecha(14), "EMERGENCIA_PERSONAL"))
        assert ids_elegibles(client, fecha(11), fecha(13)) == [2]

    def test_solapamiento_parcial_tambien_descarta(self, client):
        client.post(url(1), json=periodo(fecha(13), fecha(16)))
        assert ids_elegibles(client, fecha(10), fecha(14)) == [2]

    def test_al_concluir_el_periodo_se_restablece_la_disponibilidad(self, client):
        client.post(url(1), json=periodo(fecha(8), fecha(10)))
        assert ids_elegibles(client, fecha(10), fecha(14)) == [1, 2]

    def test_personal_disponible_en_turno_respeta_el_periodo(self, client):
        client.post(url(1), json=periodo(fecha(10), fecha(12), "LICENCIA_MEDICA"))
        durante = client.get(DISPONIBLES, params={"moment": fecha(11).isoformat()}).json()
        despues = client.get(DISPONIBLES, params={"moment": fecha(12).isoformat()}).json()
        assert [r["id"] for r in durante["responders"]] == [2]
        assert sorted(r["id"] for r in despues["responders"]) == [1, 2]

    def test_registro_rechazado_no_afecta_la_busqueda(self, client):
        client.post(url(1), json=periodo(fecha(10), fecha(14), "OTRO"))
        assert ids_elegibles(client, fecha(11), fecha(13)) == [1, 2]
