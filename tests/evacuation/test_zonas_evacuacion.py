"""Pruebas de API e integración para HU-05: asociar y consultar zonas evacuadas."""

from types import SimpleNamespace

import pytest
from sqlalchemy.exc import OperationalError

from crisisops.main import app
from crisisops.modules.emergencies.exceptions import EmergencyNotFound
from crisisops.modules.evacuation.integrations import get_affected_zones_from_group_a
from crisisops.modules.evacuation.models import EvacuationStatus, EvacuationZone
from crisisops.modules.evacuation.router import get_affected_zones_provider


def url_zonas(orden_id: int) -> str:
    return f"/api/v1/evacuation/evacuations/{orden_id}/zones"


def url_orden(orden_id: int) -> str:
    return f"/api/v1/evacuation/evacuations/{orden_id}"


@pytest.mark.parametrize(
    "estado",
    [EvacuationStatus.DRAFT.value, EvacuationStatus.ISSUED.value],
)
def test_asociar_zonas_en_orden_draft_o_issued_responde_201_y_guarda(
    client, db_session, crear_orden_evacuacion, estado
):
    orden = crear_orden_evacuacion(emergency_id="1", estado=estado)

    response = client.post(
        url_zonas(orden.id),
        json={"zones": ["Zona Norte", "Zona Centro"]},
    )

    assert response.status_code == 201
    body = response.json()
    assert body["id"] == orden.id
    assert body["status"] == estado
    assert [z["zone_name"] for z in body["zones"]] == ["Zona Norte", "Zona Centro"]

    guardadas = db_session.query(EvacuationZone).filter_by(evacuation_order_id=orden.id).all()
    assert [z.zone_name for z in guardadas] == ["Zona Norte", "Zona Centro"]


def test_asociar_zona_no_afectada_responde_409_y_no_asocia_ninguna(
    client, db_session, crear_orden_evacuacion
):
    orden = crear_orden_evacuacion(emergency_id="1", estado=EvacuationStatus.DRAFT.value)

    response = client.post(
        url_zonas(orden.id),
        json={"zones": ["Zona Norte", "Zona No Afectada"]},
    )

    assert response.status_code == 409
    assert "Zona No Afectada" in response.json()["detail"]
    assert db_session.query(EvacuationZone).filter_by(evacuation_order_id=orden.id).count() == 0


@pytest.mark.parametrize(
    "estado",
    [
        EvacuationStatus.LIFTED.value,
        EvacuationStatus.CANCELLED.value,
        EvacuationStatus.ACTIVE.value,
    ],
)
def test_asociar_zonas_en_orden_cerrada_o_no_editable_responde_409(
    client, db_session, crear_orden_evacuacion, estado
):
    orden = crear_orden_evacuacion(emergency_id="1", estado=estado)

    response = client.post(
        url_zonas(orden.id),
        json={"zones": ["Zona Norte"]},
    )

    assert response.status_code == 409
    assert estado in response.json()["detail"]
    assert db_session.query(EvacuationZone).filter_by(evacuation_order_id=orden.id).count() == 0


def test_asociar_zonas_orden_inexistente_responde_404(client):
    response = client.post(
        url_zonas(999),
        json={"zones": ["Zona Norte"]},
    )

    assert response.status_code == 404
    assert "999" in response.json()["detail"]


def test_consultar_orden_entrega_fase_y_zonas(client, crear_orden_evacuacion):
    orden = crear_orden_evacuacion(emergency_id="1", estado=EvacuationStatus.ISSUED.value)
    client.post(url_zonas(orden.id), json={"zones": ["Zona Norte", "Sector Costero"]})

    response = client.get(url_orden(orden.id))

    assert response.status_code == 200
    body = response.json()
    assert body["id"] == orden.id
    assert body["emergency_id"] == "1"
    assert body["status"] == "ISSUED"
    assert [z["zone_name"] for z in body["zones"]] == ["Zona Norte", "Sector Costero"]


def test_consultar_orden_sin_zonas_responde_200_con_lista_vacia(client, crear_orden_evacuacion):
    orden = crear_orden_evacuacion(emergency_id="1", estado=EvacuationStatus.DRAFT.value)

    response = client.get(url_orden(orden.id))

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "DRAFT"
    assert body["zones"] == []


def test_consultar_orden_inexistente_responde_404(client):
    response = client.get(url_orden(999))

    assert response.status_code == 404
    assert "999" in response.json()["detail"]


def test_asociar_zonas_repetidas_es_idempotente(client, db_session, crear_orden_evacuacion):
    orden = crear_orden_evacuacion(emergency_id="1", estado=EvacuationStatus.DRAFT.value)

    primera = client.post(url_zonas(orden.id), json={"zones": ["Zona Norte", "Zona Norte"]})
    segunda = client.post(url_zonas(orden.id), json={"zones": ["Zona Norte", "Zona Centro"]})

    assert primera.status_code == 201
    assert segunda.status_code == 201
    assert [z["zone_name"] for z in segunda.json()["zones"]] == ["Zona Norte", "Zona Centro"]
    assert db_session.query(EvacuationZone).filter_by(evacuation_order_id=orden.id).count() == 2


@pytest.mark.parametrize("payload", [{"zones": []}, {"zones": ["   "]}, {}])
def test_payload_zonas_invalido_responde_422(client, crear_orden_evacuacion, payload):
    orden = crear_orden_evacuacion(emergency_id="1", estado=EvacuationStatus.DRAFT.value)

    response = client.post(url_zonas(orden.id), json=payload)

    assert response.status_code == 422


def test_grupo_a_no_disponible_responde_503(client, crear_orden_evacuacion):
    orden = crear_orden_evacuacion(emergency_id="1", estado=EvacuationStatus.DRAFT.value)

    def fallo(_emergency_id: str) -> set[str]:
        raise ConnectionError("Grupo A no disponible")

    app.dependency_overrides[get_affected_zones_provider] = lambda: fallo

    response = client.post(url_zonas(orden.id), json={"zones": ["Zona Norte"]})

    assert response.status_code == 503
    assert "Grupo A" in response.json()["detail"]


def test_integracion_grupo_a_consulta_affected_zones_desde_emergencies_service(monkeypatch):
    class FakeService:
        def __init__(self, _db) -> None:
            pass

        def get_or_raise(self, emergency_id: int):
            assert emergency_id == 7
            return SimpleNamespace(
                affected_zones=[
                    SimpleNamespace(name="Zona Norte"),
                    SimpleNamespace(zone_name="Sector Costero"),
                ]
            )

    monkeypatch.setattr(
        "crisisops.modules.evacuation.integrations.EmergenciesService",
        FakeService,
    )

    zonas = get_affected_zones_from_group_a(db=None, emergency_id="7")

    assert zonas == {"Zona Norte", "Sector Costero"}


def test_integracion_grupo_a_retorna_vacio_si_emergencia_no_existe(monkeypatch):
    class FakeService:
        def __init__(self, _db) -> None:
            pass

        def get_or_raise(self, emergency_id: int):
            raise EmergencyNotFound(f"No existe {emergency_id}")

    monkeypatch.setattr(
        "crisisops.modules.evacuation.integrations.EmergenciesService",
        FakeService,
    )

    assert get_affected_zones_from_group_a(db=None, emergency_id="99") == set()


def test_integracion_grupo_a_traduce_error_sql_a_connection_error(monkeypatch):
    class FakeService:
        def __init__(self, _db) -> None:
            pass

        def get_or_raise(self, emergency_id: int):
            raise OperationalError("SELECT 1", {}, Exception("db down"))

    monkeypatch.setattr(
        "crisisops.modules.evacuation.integrations.EmergenciesService",
        FakeService,
    )

    with pytest.raises(ConnectionError):
        get_affected_zones_from_group_a(db=None, emergency_id="7")
