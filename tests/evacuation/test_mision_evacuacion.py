from datetime import UTC, datetime

import pytest
from sqlalchemy import select

from crisisops.main import app
from crisisops.modules.emergencies.enums import EmergencyStatus, EmergencyType
from crisisops.modules.emergencies.models import Emergency
from crisisops.modules.evacuation.models import EvacuationOrder
from crisisops.modules.evacuation.repository import OrdenEvacuacionRepository
from crisisops.modules.evacuation.router import get_mision_evacuacion_service
from crisisops.modules.evacuation.service import MisionEvacuacionService
from crisisops.modules.operations.models import Mission, MissionStatus, Operation, OperationLog
from crisisops.shared.enums import Priority

URL_ORDENES = "/api/v1/evacuation/evacuations"
URL_REFUGIOS = "/api/v1/evacuation/shelters"
COORDINADOR = {"X-Actor": "coordinadora.1", "X-Actor-Role": "COORDINATOR"}
OPERADOR = {"X-Actor": "operador.1", "X-Actor-Role": "OPERATOR"}
EMERGENCIA = 7
OPERACION = 3
MISION = 501


def _url_mision(orden_id: int) -> str:
    return f"{URL_ORDENES}/{orden_id}/mission"


def _mission_id_guardado(db_session, orden_id: int) -> int | None:
    db_session.expire_all()
    return db_session.get(EvacuationOrder, orden_id).mission_id


@pytest.fixture()
def crear_orden_con_emergencia(db_session):
    def _crear(
        estado: str = "ACTIVE", emergency_id: int = EMERGENCIA, mission_id: int | None = None
    ) -> int:
        orden = EvacuationOrder(
            emergency_id=str(emergency_id), status=estado, mission_id=mission_id
        )
        db_session.add(orden)
        db_session.commit()
        return orden.id

    return _crear


@pytest.fixture()
def operaciones(client, db_session):
    llamadas = []
    estado = {"emergencia": EMERGENCIA, "error_consulta": None, "error_creacion": None}

    def obtener_emergencia(operation_id: int) -> int | None:
        if estado["error_consulta"] is not None:
            raise estado["error_consulta"]
        return estado["emergencia"]

    def crear_mision(operation_id: int, nombre: str, prioridad: str, actor: str) -> int:
        if estado["error_creacion"] is not None:
            raise estado["error_creacion"]
        llamadas.append((operation_id, nombre, prioridad, actor))
        return MISION

    app.dependency_overrides[get_mision_evacuacion_service] = lambda: MisionEvacuacionService(
        OrdenEvacuacionRepository(db_session), obtener_emergencia, crear_mision
    )
    estado["llamadas"] = llamadas
    return estado


def test_solicitar_mision_vincula_la_orden(
    client, db_session, operaciones, crear_orden_con_emergencia
):
    orden_id = crear_orden_con_emergencia()

    respuesta = client.post(
        _url_mision(orden_id), json={"operation_id": OPERACION}, headers=COORDINADOR
    )

    assert respuesta.status_code == 201
    assert respuesta.json() == {
        "orden_id": orden_id,
        "mission_id": MISION,
        "operation_id": OPERACION,
    }
    assert operaciones["llamadas"] == [
        (OPERACION, f"Evacuación orden {orden_id}", "HIGH", "coordinadora.1")
    ]
    assert _mission_id_guardado(db_session, orden_id) == MISION

    vigentes = client.get(URL_ORDENES, params={"status": "ACTIVE"})
    assert vigentes.json()[0]["mission_id"] == MISION


def test_solicitar_mision_respeta_la_prioridad_indicada(
    client, operaciones, crear_orden_con_emergencia
):
    orden_id = crear_orden_con_emergencia()

    respuesta = client.post(
        _url_mision(orden_id),
        json={"operation_id": OPERACION, "priority": "CRITICAL"},
        headers=COORDINADOR,
    )

    assert respuesta.status_code == 201
    assert operaciones["llamadas"][0][2] == "CRITICAL"


@pytest.mark.parametrize("estado", ["DRAFT", "ISSUED", "LIFTED", "CANCELLED"])
def test_orden_no_activa_responde_409(
    client, db_session, operaciones, crear_orden_con_emergencia, estado
):
    orden_id = crear_orden_con_emergencia(estado)

    respuesta = client.post(
        _url_mision(orden_id), json={"operation_id": OPERACION}, headers=COORDINADOR
    )

    assert respuesta.status_code == 409
    assert operaciones["llamadas"] == []
    assert _mission_id_guardado(db_session, orden_id) is None


def test_orden_ya_vinculada_responde_409(
    client, db_session, operaciones, crear_orden_con_emergencia
):
    orden_id = crear_orden_con_emergencia(mission_id=99)

    respuesta = client.post(
        _url_mision(orden_id), json={"operation_id": OPERACION}, headers=COORDINADOR
    )

    assert respuesta.status_code == 409
    assert "99" in respuesta.json()["detail"]
    assert operaciones["llamadas"] == []
    assert _mission_id_guardado(db_session, orden_id) == 99


def test_orden_inexistente_responde_404(client, operaciones):
    respuesta = client.post(
        _url_mision(9999), json={"operation_id": OPERACION}, headers=COORDINADOR
    )

    assert respuesta.status_code == 404
    assert operaciones["llamadas"] == []


def test_operacion_inexistente_responde_404(
    client, db_session, operaciones, crear_orden_con_emergencia
):
    orden_id = crear_orden_con_emergencia()
    operaciones["emergencia"] = None

    respuesta = client.post(
        _url_mision(orden_id), json={"operation_id": OPERACION}, headers=COORDINADOR
    )

    assert respuesta.status_code == 404
    assert operaciones["llamadas"] == []
    assert _mission_id_guardado(db_session, orden_id) is None


def test_operacion_de_otra_emergencia_responde_409(
    client, db_session, operaciones, crear_orden_con_emergencia
):
    orden_id = crear_orden_con_emergencia()
    operaciones["emergencia"] = EMERGENCIA + 1

    respuesta = client.post(
        _url_mision(orden_id), json={"operation_id": OPERACION}, headers=COORDINADOR
    )

    assert respuesta.status_code == 409
    assert operaciones["llamadas"] == []
    assert _mission_id_guardado(db_session, orden_id) is None


def test_rol_no_autorizado_responde_403(
    client, db_session, operaciones, crear_orden_con_emergencia
):
    orden_id = crear_orden_con_emergencia()

    respuesta = client.post(
        _url_mision(orden_id), json={"operation_id": OPERACION}, headers=OPERADOR
    )

    assert respuesta.status_code == 403
    assert operaciones["llamadas"] == []
    assert _mission_id_guardado(db_session, orden_id) is None


@pytest.mark.parametrize(
    ("clave", "error"),
    [
        ("error_creacion", ConnectionError("Operaciones caído")),
        ("error_consulta", ConnectionError("Operaciones caído")),
        ("error_creacion", TimeoutError("Operaciones lento")),
    ],
)
def test_operaciones_no_disponible_responde_503_sin_modificar_la_orden(
    client, db_session, operaciones, crear_orden_con_emergencia, clave, error
):
    orden_id = crear_orden_con_emergencia()
    operaciones[clave] = error

    respuesta = client.post(
        _url_mision(orden_id), json={"operation_id": OPERACION}, headers=COORDINADOR
    )

    assert respuesta.status_code == 503
    assert _mission_id_guardado(db_session, orden_id) is None


@pytest.mark.parametrize(
    "cuerpo",
    [
        {"operation_id": 0},
        {"operation_id": OPERACION, "extra": "no permitido"},
        {"operation_id": OPERACION, "priority": "URGENTE"},
        {},
    ],
)
def test_body_invalido_responde_422(
    client, db_session, operaciones, crear_orden_con_emergencia, cuerpo
):
    orden_id = crear_orden_con_emergencia()

    respuesta = client.post(_url_mision(orden_id), json=cuerpo, headers=COORDINADOR)

    assert respuesta.status_code == 422
    assert operaciones["llamadas"] == []
    assert _mission_id_guardado(db_session, orden_id) is None


@pytest.fixture()
def escenario_real(db_session):
    bind = db_session.get_bind()
    for tabla in (
        Emergency.__table__,
        Operation.__table__,
        Mission.__table__,
        OperationLog.__table__,
    ):
        tabla.create(bind=bind)

    emergencia = Emergency(
        type=EmergencyType.FIRE,
        status=EmergencyStatus.ACTIVE,
        date_time=datetime.now(UTC),
        reported_by="operador.1",
    )
    db_session.add(emergencia)
    db_session.commit()

    operacion = Operation(
        emergency_id=emergencia.id, name="Operación incendio forestal", priority=Priority.HIGH
    )
    orden = EvacuationOrder(emergency_id=str(emergencia.id), status="ACTIVE")
    db_session.add_all([operacion, orden])
    db_session.commit()
    return {"emergencia_id": emergencia.id, "operacion_id": operacion.id, "orden_id": orden.id}


def test_integracion_emergencia_evacuacion_operaciones(client, db_session, escenario_real):
    orden_id = escenario_real["orden_id"]

    respuesta = client.post(
        _url_mision(orden_id),
        json={"operation_id": escenario_real["operacion_id"]},
        headers=COORDINADOR,
    )

    assert respuesta.status_code == 201
    mission_id = respuesta.json()["mission_id"]
    db_session.expire_all()
    mision = db_session.get(Mission, mission_id)
    assert mision is not None
    assert mision.status == MissionStatus.PLANNED
    assert mision.operation_id == escenario_real["operacion_id"]
    assert mision.name == f"Evacuación orden {orden_id}"
    assert mision.priority == Priority.HIGH
    assert db_session.get(EvacuationOrder, orden_id).mission_id == mission_id

    bitacora = db_session.scalars(
        select(OperationLog).where(OperationLog.mission_id == mission_id)
    ).all()
    assert [(log.event_type, log.actor) for log in bitacora] == [
        ("MISSION_CREATED", "coordinadora.1")
    ]


def test_integracion_operacion_de_otra_emergencia_no_crea_mision(
    client, db_session, escenario_real
):
    otra = Operation(
        emergency_id=escenario_real["emergencia_id"] + 1,
        name="Operación ajena",
        priority=Priority.LOW,
    )
    db_session.add(otra)
    db_session.commit()

    respuesta = client.post(
        _url_mision(escenario_real["orden_id"]),
        json={"operation_id": otra.id},
        headers=COORDINADOR,
    )

    assert respuesta.status_code == 409
    assert db_session.scalars(select(Mission)).all() == []
    assert _mission_id_guardado(db_session, escenario_real["orden_id"]) is None


def test_integracion_operacion_inexistente_responde_404(client, escenario_real):
    respuesta = client.post(
        _url_mision(escenario_real["orden_id"]),
        json={"operation_id": 9999},
        headers=COORDINADOR,
    )

    assert respuesta.status_code == 404


def test_cierre_del_escenario_con_refugios(
    client, db_session, escenario_real, crear_refugio, crear_evacuado
):
    for codigo in ("FAM-001", "CIV-002", "CIV-003"):
        crear_evacuado(codigo)
    vinculo = client.post(
        _url_mision(escenario_real["orden_id"]),
        json={"operation_id": escenario_real["operacion_id"]},
        headers=COORDINADOR,
    )
    assert vinculo.status_code == 201

    lleno = crear_refugio(capacidad=4)
    alternativo = crear_refugio(capacidad=10)

    familia = client.post(
        f"{URL_REFUGIOS}/{lleno.id}/admissions",
        json={"evacuee_code": "FAM-001", "people_count": 3},
    )
    vecino = client.post(
        f"{URL_REFUGIOS}/{lleno.id}/admissions",
        json={"evacuee_code": "CIV-002", "people_count": 1},
    )
    assert familia.status_code == 201
    assert vecino.status_code == 201

    rechazo = client.post(
        f"{URL_REFUGIOS}/{lleno.id}/admissions",
        json={"evacuee_code": "CIV-003", "people_count": 1},
    )
    assert rechazo.status_code == 409

    reasignacion = client.post(
        f"{URL_REFUGIOS}/{lleno.id}/admissions/{familia.json()['id']}/reassign",
        json={"destino_id": alternativo.id},
    )

    assert reasignacion.status_code == 200
    cuerpo = reasignacion.json()
    assert cuerpo["codigo_evacuado"] == "FAM-001"
    assert cuerpo["personas"] == 3
    assert cuerpo["refugio_destino_id"] == alternativo.id
    assert cuerpo["ocupacion_origen"] == 1
    assert cuerpo["estado_origen"] == "OPEN"
    assert cuerpo["ocupacion_destino"] == 3
    assert cuerpo["estado_destino"] == "OPEN"
