from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from crisisops.core.database import Base, get_db
from crisisops.core.exceptions import DomainError
from crisisops.main import app
from crisisops.modules.personnel.models import Responder, ResponderSkill, Skill
from crisisops.modules.personnel.service import PersonnelService

URL = "/api/v1/personnel/responders/specialists"


@pytest.fixture()
def db():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(
        engine, tables=[Responder.__table__, Skill.__table__, ResponderSkill.__table__]
    )
    with Session(engine) as session:
        for code in ["PARAMEDIC", "DRIVER", "DRONE_OPERATOR", "HAZMAT"]:
            session.add(Skill(code=code, name=code, requires_certification=False))
        session.add(Responder(id=1, name="Ana", badge_number="B-1", role="PARAMEDIC"))
        session.add(Responder(id=2, name="Beto", badge_number="B-2", role="DRIVER"))
        session.add(Responder(id=3, name="Carla", badge_number="B-3", role="PARAMEDIC"))
        session.add(
            Responder(id=4, name="Diego", badge_number="B-4", role="PARAMEDIC", is_active=False)
        )
        session.add(ResponderSkill(responder_id=1, skill_code="PARAMEDIC"))
        session.add(ResponderSkill(responder_id=1, skill_code="DRIVER"))
        session.add(ResponderSkill(responder_id=2, skill_code="DRIVER"))
        session.add(ResponderSkill(responder_id=3, skill_code="PARAMEDIC"))
        session.add(ResponderSkill(responder_id=3, skill_code="HAZMAT"))
        session.add(ResponderSkill(responder_id=4, skill_code="PARAMEDIC"))
        session.commit()
        yield session
    engine.dispose()


@pytest.fixture()
def client(db):
    app.dependency_overrides[get_db] = lambda: db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def ids(respuesta):
    return [r["id"] for r in respuesta.json()]


class TestEndpointEspecialistas:
    def test_filtra_solo_especialistas_calificados(self, client):
        respuesta = client.get(URL, params={"skills": "PARAMEDIC"})
        assert respuesta.status_code == 200
        assert ids(respuesta) == [1, 3]

    def test_varias_competencias_exige_todas(self, client):
        respuesta = client.get(URL, params=[("skills", "PARAMEDIC"), ("skills", "HAZMAT")])
        assert respuesta.status_code == 200
        assert ids(respuesta) == [3]

    def test_respuesta_incluye_datos_del_brigadista(self, client):
        datos = client.get(URL, params={"skills": "DRIVER"}).json()
        assert datos[0] == {
            "id": 1,
            "name": "Ana",
            "badge_number": "B-1",
            "role": "PARAMEDIC",
            "is_active": True,
        }

    def test_excluye_personal_inactivo(self, client):
        assert 4 not in ids(client.get(URL, params={"skills": "PARAMEDIC"}))

    def test_normaliza_codigos(self, client):
        respuesta = client.get(URL, params={"skills": "  paramedic "})
        assert ids(respuesta) == [1, 3]

    def test_competencias_repetidas_no_duplican_resultados(self, client):
        respuesta = client.get(URL, params=[("skills", "DRIVER"), ("skills", "driver")])
        assert ids(respuesta) == [1, 2]

    def test_filtra_por_rol(self, client):
        respuesta = client.get(URL, params={"role": "driver"})
        assert respuesta.status_code == 200
        assert ids(respuesta) == [2]

    def test_combina_rol_y_competencia(self, client):
        respuesta = client.get(URL, params={"skills": "DRIVER", "role": "PARAMEDIC"})
        assert ids(respuesta) == [1]

    def test_competencia_sin_especialistas_retorna_lista_vacia(self, client):
        respuesta = client.get(URL, params={"skills": "DRONE_OPERATOR"})
        assert respuesta.status_code == 200
        assert respuesta.json() == []

    def test_competencia_inexistente_retorna_422(self, client):
        respuesta = client.get(URL, params={"skills": "ASTRONAUTA"})
        assert respuesta.status_code == 422
        assert "ASTRONAUTA" in respuesta.json()["detail"]

    def test_sin_filtros_retorna_422(self, client):
        respuesta = client.get(URL)
        assert respuesta.status_code == 422
        assert "al menos una competencia o un rol" in respuesta.json()["detail"]

    def test_filtros_vacios_retorna_422(self, client):
        assert client.get(URL, params={"skills": "  ", "role": " "}).status_code == 422

    def test_nueva_competencia_registrada_aparece_en_la_busqueda(self, client):
        assert ids(client.get(URL, params={"skills": "DRONE_OPERATOR"})) == []

        alta = client.post(
            "/api/v1/personnel/responders/2/skills", json={"skill_code": "DRONE_OPERATOR"}
        )
        assert alta.status_code == 201

        assert ids(client.get(URL, params={"skills": "DRONE_OPERATOR"})) == [2]


class TestServicioEspecialistas:
    def test_valida_competencias_antes_de_consultar(self):
        repo = Mock()
        repo.get_skill.return_value = None
        with pytest.raises(DomainError, match="X no existe"):
            PersonnelService(repo).find_specialists(["x"])
        repo.find_active_responders_by_skills.assert_not_called()

    def test_consulta_con_codigos_normalizados_y_sin_duplicados(self):
        repo = Mock()
        repo.find_active_responders_by_skills.return_value = []
        PersonnelService(repo).find_specialists([" driver", "DRIVER", "hazmat"])
        repo.find_active_responders_by_skills.assert_called_once_with(["DRIVER", "HAZMAT"])

    def test_ordena_resultados_por_id(self):
        repo = Mock()
        repo.find_active_responders_by_skills.return_value = [
            Mock(id=5, role="DRIVER"),
            Mock(id=2, role="DRIVER"),
        ]
        resultado = PersonnelService(repo).find_specialists(["DRIVER"])
        assert [r.id for r in resultado] == [2, 5]
