"""Pruebas de HU-02: definir misiones con sus requisitos de recurso y personal (#6)."""

from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from crisisops.modules.operations.dependencies import get_missions_service
from crisisops.modules.operations.exceptions import (
    CatalogUnavailable,
    InvalidCatalogItem,
    MissionNotFound,
    OperationNotFound,
)
from crisisops.modules.operations.models import MissionResourceRequirement, MissionStatus
from crisisops.modules.operations.schemas.mission import MissionCreate
from crisisops.modules.operations.schemas.requirement import (
    PersonnelRequirementCreate,
    ResourceRequirementCreate,
)
from crisisops.modules.operations.service.mission import MissionsService

URL = "/api/v1/operations"
INICIO = datetime(2026, 12, 10, 8, tzinfo=UTC)
TERMINO = datetime(2026, 12, 10, 12, tzinfo=UTC)
VEHICULO = ResourceRequirementCreate(resource_type="VEHICULO", quantity=2)
CONDUCTOR = PersonnelRequirementCreate(profile="DRIVER", quantity=1)


def crear_servicio(
    tipos_de_b: Mock | None = None, perfiles_de_c: Mock | None = None
) -> tuple[MissionsService, Mock]:
    repository = Mock()
    repository.get_operation.return_value = SimpleNamespace(id=3)
    repository.create_mission.return_value = SimpleNamespace(id=7)
    repository.get_mission.return_value = SimpleNamespace(
        id=7, operation_id=3, status=MissionStatus.PLANNED
    )
    service = MissionsService(
        Mock(return_value="ACTIVE"),
        repository,
        get_resource_types=tipos_de_b or Mock(return_value={"VEHICULO", "IMPLEMENTO"}),
        get_personnel_profiles=perfiles_de_c or Mock(return_value={"DRIVER", "PARAMEDIC"}),
    )
    return service, repository


def test_crear_mision_la_deja_planned_con_su_horario() -> None:
    service, repository = crear_servicio()
    datos = MissionCreate(
        name="Abastecer agua", priority="HIGH", planned_start_at=INICIO, planned_end_at=TERMINO
    )

    service.create_mission(3, datos)

    repository.create_mission.assert_called_once_with(
        operation_id=3,
        name="Abastecer agua",
        priority="HIGH",
        status=MissionStatus.PLANNED,
        planned_start_at=INICIO,
        planned_end_at=TERMINO,
    )
    repository.commit.assert_called_once()


def test_crear_mision_en_operacion_inexistente_no_guarda_nada() -> None:
    service, repository = crear_servicio()
    repository.get_operation.return_value = None

    with pytest.raises(OperationNotFound):
        service.create_mission(99, MissionCreate(name="Abastecer agua", priority="HIGH"))

    repository.create_mission.assert_not_called()
    repository.commit.assert_not_called()


@pytest.mark.parametrize(
    ("requisito", "metodo", "datos_guardados"),
    [
        (
            VEHICULO,
            "add_resource_requirement",
            {"mission_id": 7, "resource_type": "VEHICULO", "quantity": 2},
        ),
        (
            CONDUCTOR,
            "add_personnel_requirement",
            {"mission_id": 7, "profile": "DRIVER", "quantity": 1},
        ),
    ],
)
def test_agregar_requisito_del_catalogo_lo_guarda(requisito, metodo, datos_guardados) -> None:
    service, repository = crear_servicio()

    service.add_requirement(7, requisito)

    getattr(repository, metodo).assert_called_once_with(**datos_guardados)
    repository.commit.assert_called_once()


@pytest.mark.parametrize(
    ("requisito", "grupo"),
    [
        (ResourceRequirementCreate(resource_type="SUBMARINO", quantity=1), "Grupo B"),
        (PersonnelRequirementCreate(profile="ASTRONAUTA", quantity=1), "Grupo C"),
    ],
)
def test_requisito_fuera_del_catalogo_es_rechazado_sin_guardar(requisito, grupo) -> None:
    service, repository = crear_servicio()

    with pytest.raises(InvalidCatalogItem) as error:
        service.add_requirement(7, requisito)

    assert grupo in str(error.value)
    repository.add_resource_requirement.assert_not_called()
    repository.add_personnel_requirement.assert_not_called()
    repository.rollback.assert_called_once()


@pytest.mark.parametrize(
    ("requisito", "catalogo_caido"),
    [(VEHICULO, "tipos_de_b"), (CONDUCTOR, "perfiles_de_c")],
)
def test_catalogo_sin_respuesta_da_servicio_no_disponible(requisito, catalogo_caido) -> None:
    service, repository = crear_servicio(**{catalogo_caido: Mock(side_effect=ConnectionError())})

    with pytest.raises(CatalogUnavailable):
        service.add_requirement(7, requisito)

    repository.commit.assert_not_called()


def test_requisito_para_mision_inexistente_es_rechazado() -> None:
    service, repository = crear_servicio()
    repository.get_mission.return_value = None

    with pytest.raises(MissionNotFound):
        service.add_requirement(99, VEHICULO)


def test_crear_mision_por_api_responde_201_planned(api_con_servicio, mision) -> None:
    client, service = api_con_servicio(get_missions_service)
    service.create_mission.return_value = mision
    datos = {"name": "Traslado de agua", "priority": "HIGH"}

    response = client.post(f"{URL}/3/missions", json=datos)

    assert response.status_code == 201
    assert response.json()["status"] == "PLANNED"
    service.create_mission.assert_called_once_with(
        3, MissionCreate(name="Traslado de agua", priority="HIGH")
    )


def test_crear_mision_por_api_en_operacion_inexistente_responde_404(api_con_servicio) -> None:
    client, service = api_con_servicio(get_missions_service)
    service.create_mission.side_effect = OperationNotFound("La operación 99 no existe.")

    response = client.post(f"{URL}/99/missions", json={"name": "Traslado", "priority": "LOW"})

    assert response.status_code == 404
    assert response.json() == {"detail": "La operación 99 no existe."}


def test_agregar_requisito_por_api_responde_201(api_con_servicio) -> None:
    client, service = api_con_servicio(get_missions_service)
    service.add_requirement.return_value = MissionResourceRequirement(
        id=1, mission_id=7, resource_type="VEHICULO", quantity=2
    )

    response = client.post(
        f"{URL}/missions/7/requirements",
        json={"type": "RESOURCE", "resource_type": "VEHICULO", "quantity": 2},
    )

    assert response.status_code == 201
    assert response.json() == {"id": 1, "mission_id": 7, "resource_type": "VEHICULO", "quantity": 2}


@pytest.mark.parametrize(
    ("error", "codigo"),
    [(MissionNotFound, 404), (InvalidCatalogItem, 422), (CatalogUnavailable, 503)],
)
def test_agregar_requisito_por_api_responde_el_codigo_de_cada_error(
    api_con_servicio, error, codigo
) -> None:
    client, service = api_con_servicio(get_missions_service)
    service.add_requirement.side_effect = error("No se pudo agregar el requisito.")

    response = client.post(
        f"{URL}/missions/7/requirements",
        json={"type": "PERSONNEL", "profile": "DRIVER", "quantity": 1},
    )

    assert response.status_code == codigo
    assert response.json() == {"detail": "No se pudo agregar el requisito."}


@pytest.mark.parametrize(
    "requisito",
    [
        {"type": "RESOURCE", "resource_type": "VEHICULO", "quantity": 0},
        {"type": "PERSONNEL", "profile": "DRIVER", "quantity": -1},
        {"type": "RESOURCE", "resource_type": "   ", "quantity": 1},
        {"type": "OTRO", "profile": "DRIVER", "quantity": 1},
    ],
)
def test_requisito_invalido_por_api_no_llega_al_service(api_con_servicio, requisito) -> None:
    client, service = api_con_servicio(get_missions_service)

    response = client.post(f"{URL}/missions/7/requirements", json=requisito)

    assert response.status_code == 422
    service.add_requirement.assert_not_called()


def test_consultar_mision_por_api_inexistente_responde_404(api_con_servicio) -> None:
    client, service = api_con_servicio(get_missions_service)
    service.get_mission.side_effect = MissionNotFound("La misión 99 no existe.")

    response = client.get(f"{URL}/missions/99")

    assert response.status_code == 404
    assert response.json() == {"detail": "La misión 99 no existe."}
