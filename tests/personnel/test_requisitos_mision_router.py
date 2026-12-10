import pytest
from fastapi.testclient import TestClient

from crisisops.core.database import get_db
from crisisops.main import app
from crisisops.modules.personnel.repository import PersonnelRepository


def url(mission_id):
    return f"/api/v1/personnel/missions/{mission_id}/requirements"


def solicitud(mission_id, nivel, requisitos=None):
    return {
        "mission_id": mission_id,
        "risk_level": nivel,
        "personnel_requirements": requisitos or [],
    }


@pytest.fixture()
def client():
    PersonnelRepository.limpiar_requisitos_mision()
    app.dependency_overrides[get_db] = lambda: None
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
    PersonnelRepository.limpiar_requisitos_mision()


class TestRegistrarRequisitos:
    def test_riesgo_alto_vincula_competencias_y_dotacion(self, client):
        respuesta = client.put(url(7), json=solicitud(7, "HIGH"))
        assert respuesta.status_code == 200
        datos = respuesta.json()
        assert datos["mision_id"] == 7
        assert datos["nivel_riesgo"] == "HIGH"
        assert set(datos["competencias_requeridas"]) == {
            "DRIVER",
            "FIREFIGHTER",
            "PARAMEDIC",
            "RESCUE",
        }
        assert datos["dotacion_minima"] == 6

    def test_combina_perfiles_definidos_por_operaciones(self, client):
        cuerpo = solicitud(
            7,
            "HIGH",
            [
                {"type": "PERSONNEL", "profile": "rescue", "quantity": 3},
                {"type": "PERSONNEL", "profile": "hazmat", "quantity": 1},
                {"type": "RESOURCE", "resource_type": "AMBULANCE", "quantity": 2},
            ],
        )
        datos = client.put(url(7), json=cuerpo).json()
        perfiles = {p["perfil"]: p["cantidad"] for p in datos["perfiles_requeridos"]}
        assert perfiles == {"DRIVER": 1, "FIREFIGHTER": 2, "PARAMEDIC": 1, "RESCUE": 3, "HAZMAT": 1}
        assert datos["dotacion_minima"] == 8

    def test_acepta_nombres_en_espanol(self, client):
        cuerpo = {"mision_id": 3, "nivel_riesgo": "low", "requisitos_adicionales": []}
        respuesta = client.put(url(3), json=cuerpo)
        assert respuesta.status_code == 200
        assert respuesta.json()["nivel_riesgo"] == "LOW"

    def test_nivel_de_riesgo_invalido_retorna_422(self, client):
        respuesta = client.put(url(7), json=solicitud(7, "EXTREMO"))
        assert respuesta.status_code == 422
        assert "invalido" in respuesta.json()["detail"].lower()

    def test_id_de_ruta_distinto_al_del_cuerpo_retorna_422(self, client):
        respuesta = client.put(url(7), json=solicitud(8, "LOW"))
        assert respuesta.status_code == 422
        assert "no coincide" in respuesta.json()["detail"]

    def test_perfiles_duplicados_retorna_422(self, client):
        cuerpo = solicitud(
            7,
            "LOW",
            [{"profile": "RESCUE", "quantity": 1}, {"profile": "rescue", "quantity": 2}],
        )
        assert client.put(url(7), json=cuerpo).status_code == 422

    def test_cantidad_invalida_retorna_422(self, client):
        cuerpo = solicitud(7, "LOW", [{"profile": "RESCUE", "quantity": 0}])
        assert client.put(url(7), json=cuerpo).status_code == 422

    def test_sin_nivel_de_riesgo_retorna_422(self, client):
        assert client.put(url(7), json={"mission_id": 7}).status_code == 422

    def test_solicitud_rechazada_no_modifica_criterios_vigentes(self, client):
        client.put(url(7), json=solicitud(7, "LOW"))
        client.put(url(7), json=solicitud(7, "EXTREMO"))
        assert client.get(url(7)).json()["nivel_riesgo"] == "LOW"


class TestActualizarYConsultar:
    def test_consulta_criterios_registrados(self, client):
        client.put(url(5), json=solicitud(5, "MEDIUM"))
        respuesta = client.get(url(5))
        assert respuesta.status_code == 200
        assert respuesta.json()["dotacion_minima"] == 3

    def test_actualizacion_se_refleja_inmediatamente(self, client):
        client.put(url(5), json=solicitud(5, "LOW"))
        actualizado = client.put(url(5), json=solicitud(5, "CRITICAL"))
        assert actualizado.status_code == 200
        consultado = client.get(url(5)).json()
        assert consultado["nivel_riesgo"] == "CRITICAL"
        assert "HAZMAT" in consultado["competencias_requeridas"]
        assert consultado["dotacion_minima"] == 8

    def test_actualizacion_reemplaza_perfiles_anteriores(self, client):
        client.put(url(5), json=solicitud(5, "LOW", [{"profile": "DIVER", "quantity": 2}]))
        client.put(url(5), json=solicitud(5, "LOW"))
        assert "DIVER" not in client.get(url(5)).json()["competencias_requeridas"]

    def test_misiones_independientes(self, client):
        client.put(url(1), json=solicitud(1, "LOW"))
        client.put(url(2), json=solicitud(2, "CRITICAL"))
        assert client.get(url(1)).json()["nivel_riesgo"] == "LOW"
        assert client.get(url(2)).json()["nivel_riesgo"] == "CRITICAL"

    def test_mision_sin_requisitos_retorna_404(self, client):
        respuesta = client.get(url(999))
        assert respuesta.status_code == 404
        assert "999" in respuesta.json()["detail"]
