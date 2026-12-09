"""Pruebas de HU-01: crear una operación solo sobre una emergencia ACTIVE de Grupo A (#5, #72)."""

from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from sqlalchemy.exc import OperationalError
from sqlalchemy.exc import TimeoutError as SQLAlchemyTimeoutError

from crisisops.modules.emergencies.enums import EmergencyStatus
from crisisops.modules.operations.dependencies import get_operations_service
from crisisops.modules.operations.exceptions import (
    EmergencyNotActive,
    EmergencyNotFound,
    EmergencyUnavailable,
    OperationNotFound,
)
from crisisops.modules.operations.integrations import get_emergency_status_from_group_a
from crisisops.modules.operations.schemas.operation import OperationCreate
from crisisops.modules.operations.service.operation import OperationsService

URL = "/api/v1/operations"
DATOS = {"emergency_id": 1, "name": "Evacuación del edificio", "priority": "HIGH"}
OPERACION = SimpleNamespace(
    id=3,
    emergency_id=1,
    name="Evacuación del edificio",
    priority="HIGH",
    created_at=datetime(2026, 12, 10, 8, tzinfo=UTC),
)


@pytest.mark.parametrize(
    ("estado", "error_esperado", "codigo"),
    [
        (None, EmergencyNotFound, 422),
        ("REPORTED", EmergencyNotActive, 409),
        ("VALIDATED", EmergencyNotActive, 409),
        ("CLOSED", EmergencyNotActive, 409),
        ("REJECTED", EmergencyNotActive, 409),
    ],
)
def test_emergencia_inexistente_o_no_activa_es_rechazada(estado, error_esperado, codigo) -> None:
    service = OperationsService(Mock(return_value=estado), repository=Mock())

    with pytest.raises(error_esperado) as error:
        service.validate_emergency(42)

    assert error.value.status_code == codigo


def test_emergencia_activa_se_acepta_y_se_consulta_a_grupo_a() -> None:
    consultar_a = Mock(return_value="ACTIVE")
    service = OperationsService(consultar_a, repository=Mock())

    service.validate_emergency(42)

    consultar_a.assert_called_once_with(42)


@pytest.mark.parametrize("falla", [ConnectionError("caído"), TimeoutError("lento")])
def test_grupo_a_sin_respuesta_da_servicio_no_disponible(falla) -> None:
    service = OperationsService(Mock(side_effect=falla), repository=Mock())

    with pytest.raises(EmergencyUnavailable) as error:
        service.validate_emergency(42)

    assert error.value.status_code == 503


@pytest.mark.parametrize(
    ("estado_en_a", "esperado"),
    [
        (EmergencyStatus.ACTIVE, "ACTIVE"),
        (EmergencyStatus.VALIDATED, "VALIDATED"),
        (EmergencyStatus.CLOSED, "CLOSED"),
    ],
)
def test_consulta_real_a_grupo_a_devuelve_el_estado_de_la_emergencia(
    estado_en_a, esperado
) -> None:
    db = Mock()
    db.get.return_value = SimpleNamespace(status=estado_en_a)

    result = get_emergency_status_from_group_a(db, 42)

    assert result == esperado


def test_consulta_real_a_grupo_a_sin_emergencia_devuelve_none() -> None:
    db = Mock()
    db.get.return_value = None

    result = get_emergency_status_from_group_a(db, 42)

    assert result is None


@pytest.mark.parametrize(
    ("falla_de_base", "error_esperado"),
    [
        (OperationalError("SELECT emergencies", {}, RuntimeError("caída")), ConnectionError),
        (SQLAlchemyTimeoutError("sin conexiones libres"), TimeoutError),
    ],
)
def test_consulta_real_a_grupo_a_traduce_las_fallas_de_base(falla_de_base, error_esperado) -> None:
    db = Mock()
    db.get.side_effect = falla_de_base

    with pytest.raises(error_esperado):
        get_emergency_status_from_group_a(db, 42)


def crear_servicio(estado: str | None = "ACTIVE") -> tuple[OperationsService, Mock]:
    repository = Mock()
    repository.create_operation.return_value = OPERACION
    return OperationsService(Mock(return_value=estado), repository), repository


def test_crear_operacion_con_emergencia_activa_la_guarda_y_confirma() -> None:
    service, repository = crear_servicio()

    result = service.create_operation(OperationCreate(**DATOS))

    assert result is OPERACION
    repository.create_operation.assert_called_once_with(
        emergency_id=1, name="Evacuación del edificio", priority="HIGH"
    )
    repository.commit.assert_called_once()


@pytest.mark.parametrize("estado", [None, "REPORTED", "CLOSED"])
def test_crear_operacion_rechazada_no_guarda_nada(estado) -> None:
    service, repository = crear_servicio(estado)

    with pytest.raises((EmergencyNotFound, EmergencyNotActive)):
        service.create_operation(OperationCreate(**DATOS))

    repository.create_operation.assert_not_called()
    repository.commit.assert_not_called()
    repository.rollback.assert_called_once()


def test_falla_al_confirmar_deshace_y_avisa_el_error() -> None:
    service, repository = crear_servicio()
    repository.commit.side_effect = RuntimeError("Falló el commit")

    with pytest.raises(RuntimeError):
        service.create_operation(OperationCreate(**DATOS))

    repository.rollback.assert_called_once()


def test_consultar_operacion_inexistente_es_rechazada() -> None:
    service, repository = crear_servicio()
    repository.get_operation.return_value = None

    with pytest.raises(OperationNotFound):
        service.get_operation(999)


def test_crear_por_api_responde_201_con_la_operacion(api_con_servicio) -> None:
    client, service = api_con_servicio(get_operations_service)
    service.create_operation.return_value = OPERACION

    response = client.post(URL, json=DATOS)

    assert response.status_code == 201
    assert response.json()["id"] == 3
    assert response.json()["emergency_id"] == 1
    service.create_operation.assert_called_once_with(OperationCreate(**DATOS))


@pytest.mark.parametrize(
    ("error", "codigo"),
    [
        (EmergencyNotFound, 422),
        (EmergencyNotActive, 409),
        (EmergencyUnavailable, 503),
    ],
)
def test_crear_por_api_responde_el_codigo_de_cada_error(api_con_servicio, error, codigo) -> None:
    client, service = api_con_servicio(get_operations_service)
    service.create_operation.side_effect = error("No se pudo crear la operación.")

    response = client.post(URL, json=DATOS)

    assert response.status_code == codigo
    assert response.json() == {"detail": "No se pudo crear la operación."}


@pytest.mark.parametrize(
    "cambio",
    [{"emergency_id": 0}, {"name": "   "}, {"name": "x" * 151}, {"priority": "URGENT"}],
)
def test_crear_por_api_con_datos_invalidos_no_llega_al_service(api_con_servicio, cambio) -> None:
    client, service = api_con_servicio(get_operations_service)

    response = client.post(URL, json={**DATOS, **cambio})

    assert response.status_code == 422
    service.create_operation.assert_not_called()


def test_consultar_por_api_devuelve_la_operacion(api_con_servicio) -> None:
    client, service = api_con_servicio(get_operations_service)
    service.get_operation.return_value = OPERACION

    response = client.get(f"{URL}/3")

    assert response.status_code == 200
    assert response.json()["name"] == "Evacuación del edificio"
    service.get_operation.assert_called_once_with(3)


def test_consultar_por_api_operacion_inexistente_responde_404(api_con_servicio) -> None:
    client, service = api_con_servicio(get_operations_service)
    service.get_operation.side_effect = OperationNotFound("La operación 999 no existe.")

    response = client.get(f"{URL}/999")

    assert response.status_code == 404
    assert response.json() == {"detail": "La operación 999 no existe."}
