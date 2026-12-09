"""Pruebas unitarias de HU-08: bitácora operacional (#75)."""

from datetime import UTC, datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from crisisops.modules.operations.dependencies import ActorDEP, get_operations_service
from crisisops.modules.operations.exceptions import (
    EmergencyNotActive,
    EmergencyNotFound,
    InvalidCatalogItem,
    OperationNotFound,
)
from crisisops.modules.operations.models import MissionStatus
from crisisops.modules.operations.repository.operation import OperationsRepository
from crisisops.modules.operations.schemas.mission import MissionCreate
from crisisops.modules.operations.schemas.operation import OperationCreate
from crisisops.modules.operations.schemas.operation_log import OperationLogResponse
from crisisops.modules.operations.schemas.requirement import ResourceRequirementCreate
from crisisops.modules.operations.service.mission import MissionsService

OPERACION = OperationCreate(emergency_id=1, name="Incendio forestal", priority="HIGH")


def crear_servicio(emergency_status: str | None = "ACTIVE") -> tuple[MissionsService, Mock]:
    repository = Mock()
    repository.create_operation.return_value = SimpleNamespace(id=3)
    repository.get_operation.return_value = SimpleNamespace(id=3)
    repository.create_mission.return_value = SimpleNamespace(id=7)
    repository.get_mission.return_value = SimpleNamespace(
        id=7, operation_id=3, status=MissionStatus.PLANNED
    )
    service = MissionsService(
        Mock(return_value=emergency_status),
        repository,
        get_resource_types=Mock(return_value={"VEHICULO"}),
        get_personnel_profiles=Mock(return_value={"DRIVER"}),
    )
    return service, repository


def test_crear_operacion_queda_en_la_bitacora() -> None:
    service, repository = crear_servicio()

    service.create_operation(OPERACION)

    repository.add_log.assert_called_once_with(3, "OPERATION_CREATED")
    repository.commit.assert_called_once()


@pytest.mark.parametrize(
    ("emergency_status", "expected_error"),
    [
        (None, EmergencyNotFound),
        ("REPORTED", EmergencyNotActive),
        ("CLOSED", EmergencyNotActive),
    ],
)
def test_operacion_rechazada_no_deja_evento(emergency_status, expected_error) -> None:
    service, repository = crear_servicio(emergency_status)

    with pytest.raises(expected_error):
        service.create_operation(OPERACION)

    repository.add_log.assert_not_called()
    repository.commit.assert_not_called()


def test_crear_mision_queda_en_la_bitacora_como_planned() -> None:
    service, repository = crear_servicio()

    service.create_mission(3, MissionCreate(name="Controlar foco norte", priority="HIGH"))

    repository.add_log.assert_called_once_with(
        3, "MISSION_CREATED", mission_id=7, new_status="PLANNED"
    )


def test_agregar_requisito_queda_en_la_bitacora() -> None:
    service, repository = crear_servicio()

    service.add_requirement(7, ResourceRequirementCreate(resource_type="VEHICULO", quantity=1))

    repository.add_log.assert_called_once_with(3, "MISSION_REQUIREMENT_ADDED", mission_id=7)


def test_requisito_rechazado_no_deja_evento() -> None:
    service, repository = crear_servicio()

    with pytest.raises(InvalidCatalogItem):
        service.add_requirement(7, ResourceRequirementCreate(resource_type="AVION", quantity=1))

    repository.add_log.assert_not_called()
    repository.rollback.assert_called_once()


def test_consultar_bitacora_devuelve_los_eventos_del_repositorio() -> None:
    service, repository = crear_servicio()
    repository.list_logs.return_value = ["evento 1", "evento 2"]

    result = service.get_operation_log(3)

    assert result == ["evento 1", "evento 2"]
    repository.list_logs.assert_called_once_with(3)


def test_consultar_bitacora_de_operacion_inexistente_es_rechazado() -> None:
    service, repository = crear_servicio()
    repository.get_operation.return_value = None

    with pytest.raises(OperationNotFound):
        service.get_operation_log(99999)

    repository.list_logs.assert_not_called()


@pytest.mark.parametrize(
    ("created_at", "expected"),
    [
        (datetime(2026, 12, 10, 8, 0), datetime(2026, 12, 10, 8, 0, tzinfo=UTC)),
        (datetime(2026, 12, 10, 8, 0, tzinfo=UTC), datetime(2026, 12, 10, 8, 0, tzinfo=UTC)),
        (
            datetime(2026, 12, 10, 5, 0, tzinfo=timezone(timedelta(hours=-3))),
            datetime(2026, 12, 10, 8, 0, tzinfo=UTC),
        ),
    ],
)
def test_evento_se_muestra_en_hora_utc(created_at, expected) -> None:
    evento = SimpleNamespace(
        id=1,
        operation_id=3,
        mission_id=7,
        event_type="MISSION_READY",
        actor="system",
        previous_status="PLANNED",
        new_status="READY",
        reason=None,
        created_at=created_at,
    )

    response = OperationLogResponse.model_validate(evento)

    assert response.created_at == expected
    assert response.created_at.utcoffset() == timedelta(0)


@pytest.mark.parametrize(("argumentos", "actor"), [([], "system"), (["ana.perez"], "ana.perez")])
def test_evento_guarda_el_actor_del_repositorio_y_el_motivo(argumentos, actor) -> None:
    repository = OperationsRepository(Mock(), *argumentos)

    evento = repository.add_log(3, "MISSION_CANCELLED", mission_id=7, reason="Clima adverso")

    assert (evento.actor, evento.reason) == (actor, "Clima adverso")
    repository.db.add.assert_called_once_with(evento)


@pytest.mark.parametrize(
    ("cabeceras", "status_code", "actor"),
    [
        ({}, 200, "system"),
        ({"X-Actor": "ana.perez"}, 200, "ana.perez"),
        ({"X-Actor": "ab"}, 422, None),
        ({"X-Actor": "ana perez"}, 422, None),
    ],
)
def test_actor_sale_de_la_cabecera_x_actor(cabeceras, status_code, actor) -> None:
    app = FastAPI()

    @app.get("/actor")
    def leer_actor(actor: ActorDEP) -> str:
        return actor

    response = TestClient(app).get("/actor", headers=cabeceras)

    assert response.status_code == status_code
    if actor:
        assert response.json() == actor


def test_bitacora_por_api_de_operacion_inexistente_responde_404(api_con_servicio) -> None:
    client, service = api_con_servicio(get_operations_service)
    service.get_operation_log.side_effect = OperationNotFound("La operación 3 no existe.")

    response = client.get("/api/v1/operations/3/log")

    assert response.status_code == 404
    assert response.json() == {"detail": "La operación 3 no existe."}


def test_bitacora_por_api_devuelve_los_eventos_en_orden(api_con_servicio) -> None:
    client, service = api_con_servicio(get_operations_service)
    service.get_operation_log.return_value = [
        SimpleNamespace(
            id=i,
            operation_id=3,
            mission_id=7,
            event_type=evento,
            actor="ana.coord",
            previous_status=None,
            new_status=None,
            reason=None,
            created_at=datetime(2026, 12, 10, 8, i, tzinfo=UTC),
        )
        for i, evento in enumerate(["MISSION_CREATED", "MISSION_RESERVED"], start=1)
    ]

    response = client.get("/api/v1/operations/3/log")

    assert response.status_code == 200
    assert [e["event_type"] for e in response.json()] == ["MISSION_CREATED", "MISSION_RESERVED"]
    service.get_operation_log.assert_called_once_with(3)
