"""HU-10: crear, emitir, activar, levantar y cancelar órdenes de evacuación (#86)."""

from datetime import UTC, datetime

import pytest

from crisisops.modules.emergencies.enums import EmergencyStatus, EmergencyType
from crisisops.modules.emergencies.models import Emergency
from crisisops.modules.evacuation.models import EvacuationOrder

URL = "/api/v1/evacuation/evacuations"
COORDINADOR = {"X-Actor": "coordinadora.1", "X-Actor-Role": "COORDINATOR"}
ACCIONES = ("issue", "activate", "lift", "cancel")
TRANSICIONES_VALIDAS = {
    ("DRAFT", "issue"): "ISSUED",
    ("ISSUED", "activate"): "ACTIVE",
    ("ACTIVE", "lift"): "LIFTED",
    ("DRAFT", "cancel"): "CANCELLED",
    ("ISSUED", "cancel"): "CANCELLED",
}
TRANSICIONES_INVALIDAS = [
    (estado, accion)
    for estado in ("DRAFT", "ISSUED", "ACTIVE", "LIFTED", "CANCELLED")
    for accion in ACCIONES
    if (estado, accion) not in TRANSICIONES_VALIDAS
]


@pytest.fixture()
def crear_emergencia(db_session):
    """Emergencia real del Grupo A, para probar el contrato sin dobles."""
    Emergency.__table__.create(bind=db_session.get_bind())

    def _crear(estado: EmergencyStatus = EmergencyStatus.VALIDATED) -> int:
        emergencia = Emergency(
            type=EmergencyType.FIRE,
            status=estado,
            date_time=datetime.now(UTC),
            reported_by="operador.1",
        )
        db_session.add(emergencia)
        db_session.commit()
        return emergencia.id

    return _crear


@pytest.fixture()
def crear_orden(db_session):
    def _crear(estado: str) -> int:
        orden = EvacuationOrder(emergency_id="1", status=estado)
        db_session.add(orden)
        db_session.commit()
        return orden.id

    return _crear


def _estado_guardado(db_session, orden_id: int) -> str:
    db_session.expire_all()
    return db_session.get(EvacuationOrder, orden_id).status


def _total_ordenes(db_session) -> int:
    return db_session.query(EvacuationOrder).count()


@pytest.mark.parametrize("estado", [EmergencyStatus.VALIDATED, EmergencyStatus.ACTIVE])
def test_crea_orden_en_draft_para_emergencia_compatible(
    client, db_session, crear_emergencia, estado
):
    emergencia_id = crear_emergencia(estado)

    respuesta = client.post(URL, json={"emergency_id": emergencia_id}, headers=COORDINADOR)

    assert respuesta.status_code == 201
    cuerpo = respuesta.json()
    assert cuerpo["status"] == "DRAFT"
    assert cuerpo["emergency_id"] == str(emergencia_id)
    assert cuerpo["people_in_motion"] == 0
    assert _estado_guardado(db_session, cuerpo["id"]) == "DRAFT"


@pytest.mark.parametrize(
    "estado",
    [
        EmergencyStatus.REPORTED,
        EmergencyStatus.REJECTED,
        EmergencyStatus.CONTROLLED,
        EmergencyStatus.CLOSED,
        EmergencyStatus.CANCELLED,
    ],
)
def test_rechaza_emergencia_en_estado_incompatible(
    client, db_session, crear_emergencia, estado
):
    emergencia_id = crear_emergencia(estado)

    respuesta = client.post(URL, json={"emergency_id": emergencia_id}, headers=COORDINADOR)

    assert respuesta.status_code == 409
    assert estado.value in respuesta.json()["detail"]
    assert _total_ordenes(db_session) == 0


def test_rechaza_emergencia_inexistente(client, db_session, crear_emergencia):
    respuesta = client.post(URL, json={"emergency_id": 999}, headers=COORDINADOR)

    assert respuesta.status_code == 409
    assert _total_ordenes(db_session) == 0


@pytest.mark.parametrize(("estado", "accion"), TRANSICIONES_VALIDAS)
def test_transicion_permitida(client, db_session, crear_orden, estado, accion):
    orden_id = crear_orden(estado)
    esperado = TRANSICIONES_VALIDAS[(estado, accion)]

    respuesta = client.post(f"{URL}/{orden_id}/{accion}", headers=COORDINADOR)

    assert respuesta.status_code == 200
    assert respuesta.json()["status"] == esperado
    assert _estado_guardado(db_session, orden_id) == esperado


@pytest.mark.parametrize(("estado", "accion"), TRANSICIONES_INVALIDAS)
def test_transicion_no_permitida_no_cambia_la_orden(
    client, db_session, crear_orden, estado, accion
):
    orden_id = crear_orden(estado)

    respuesta = client.post(f"{URL}/{orden_id}/{accion}", headers=COORDINADOR)

    assert respuesta.status_code == 409
    assert _estado_guardado(db_session, orden_id) == estado


@pytest.mark.parametrize("accion", ACCIONES)
def test_transicion_sobre_orden_inexistente(client, accion):
    respuesta = client.post(f"{URL}/999/{accion}", headers=COORDINADOR)

    assert respuesta.status_code == 404
    assert "999" in respuesta.json()["detail"]


@pytest.mark.parametrize("rol", ["OPERATOR", "SUPERVISOR"])
def test_crear_sin_rol_autorizado(client, db_session, crear_emergencia, rol):
    emergencia_id = crear_emergencia()

    respuesta = client.post(
        URL,
        json={"emergency_id": emergencia_id},
        headers={"X-Actor": "usuario.1", "X-Actor-Role": rol},
    )

    assert respuesta.status_code == 403
    assert _total_ordenes(db_session) == 0


@pytest.mark.parametrize("rol", ["OPERATOR", "SUPERVISOR"])
@pytest.mark.parametrize(("estado", "accion"), TRANSICIONES_VALIDAS)
def test_transicion_sin_rol_autorizado(client, db_session, crear_orden, estado, accion, rol):
    orden_id = crear_orden(estado)

    respuesta = client.post(
        f"{URL}/{orden_id}/{accion}",
        headers={"X-Actor": "usuario.1", "X-Actor-Role": rol},
    )

    assert respuesta.status_code == 403
    assert _estado_guardado(db_session, orden_id) == estado


def test_una_orden_nueva_es_draft_por_defecto(db_session):
    orden = EvacuationOrder(emergency_id="1")
    db_session.add(orden)
    db_session.commit()

    assert orden.status == "DRAFT"
