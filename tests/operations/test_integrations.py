"""General: pruebas de los cambios en Grupo B y Grupo C (HU-04, HU-06, HU-07 y HU-10).

Se cambian el service de cada grupo y la sesión aparte por Mocks: no se usa base de datos.
"""

from datetime import datetime
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import pytest
from sqlalchemy.exc import OperationalError
from sqlalchemy.exc import TimeoutError as SQLAlchemyTimeoutError

from crisisops.core.exceptions import DomainError
from crisisops.modules.operations import integrations
from crisisops.modules.operations.exceptions import CatalogUnavailable, ReservationRejected
from crisisops.modules.operations.models import MissionStatus
from crisisops.modules.operations.schemas.hu02_requirement import PersonnelRequirementCreate
from crisisops.modules.operations.service.hu02_mission import MissionsService
from crisisops.modules.personnel.models import AssignmentStatus as EstadoAsignacionC
from crisisops.modules.personnel.service import PersonnelNotFoundError
from crisisops.modules.resources.exceptions import RecursoNoEncontrado, TransicionNoPermitida

START = datetime(2026, 12, 10, 8)
END = datetime(2026, 12, 10, 12)
ERROR_DE_BASE = OperationalError("SELECT 1", {}, Exception("sin conexión"))


@pytest.fixture()
def grupo_b(monkeypatch) -> SimpleNamespace:
    """Reemplaza el service y el repositorio de B y la sesión aparte."""
    falsos = SimpleNamespace(service=Mock(), repository=Mock())
    falsos.repository.cambiar_estado.return_value = True
    monkeypatch.setattr(integrations, "Session", MagicMock())
    monkeypatch.setattr(integrations, "ResourcesRepository", Mock(return_value=falsos.repository))
    monkeypatch.setattr(integrations, "ResourcesService", Mock(return_value=falsos.service))
    return falsos


def test_reservar_en_b_solo_cambia_si_el_recurso_sigue_disponible(grupo_b) -> None:
    integrations.reserve_resource_in_group_b(Mock(), 11)

    grupo_b.repository.cambiar_estado.assert_called_once_with(11, "DISPONIBLE", "RESERVED")


def test_reservar_en_b_un_recurso_que_otro_tomo_rechaza_la_reserva(grupo_b) -> None:
    grupo_b.repository.cambiar_estado.return_value = False

    with pytest.raises(ReservationRejected):
        integrations.reserve_resource_in_group_b(Mock(), 11)


@pytest.mark.parametrize(
    ("funcion", "metodo_de_b"),
    [
        (integrations.deploy_resource_in_group_b, "desplegar"),
        (integrations.undo_deploy_resource_in_group_b, "deshacer_despliegue"),
        (integrations.release_resource_in_group_b, "liberar"),
    ],
)
def test_cada_paso_de_d_llama_al_metodo_de_b(grupo_b, funcion, metodo_de_b) -> None:
    funcion(Mock(), 11)

    getattr(grupo_b.service, metodo_de_b).assert_called_once_with(11)


@pytest.mark.parametrize(
    "respuesta_de_b",
    [TransicionNoPermitida("Ya está DISPONIBLE."), RecursoNoEncontrado("No existe.")],
)
def test_liberar_en_b_lo_que_ya_no_esta_reservado_no_falla(grupo_b, respuesta_de_b) -> None:
    grupo_b.service.liberar.side_effect = respuesta_de_b

    result = integrations.release_resource_in_group_b(Mock(), 11)

    assert result is None


@pytest.fixture()
def servicio_c(monkeypatch) -> Mock:
    """Reemplaza el service de C y la sesión aparte; devuelve el service falso."""
    servicio = Mock()
    servicio.create_assignment.return_value = SimpleNamespace(id=55)
    monkeypatch.setattr(integrations, "Session", MagicMock())
    monkeypatch.setattr(integrations, "PersonnelRepository", Mock())
    monkeypatch.setattr(integrations, "PersonnelService", Mock(return_value=servicio))
    return servicio


def test_cambios_en_otro_grupo_usan_una_sesion_aparte_con_la_misma_conexion(monkeypatch) -> None:
    db = Mock()
    sesion = MagicMock()
    monkeypatch.setattr(integrations, "Session", sesion)
    monkeypatch.setattr(integrations, "PersonnelRepository", Mock())
    monkeypatch.setattr(integrations, "PersonnelService", Mock())

    integrations.release_assignment_in_group_c(db, 55)

    sesion.assert_called_once_with(db.get_bind.return_value)


def test_crear_asignacion_la_deja_reservada_en_c_y_devuelve_su_id(servicio_c) -> None:
    result = integrations.create_assignment_in_group_c(Mock(), 9, 7, START, END)

    assert result == 55
    responder_id, datos = servicio_c.create_assignment.call_args.args
    assert (responder_id, datos.mission_id, datos.start_at, datos.end_at) == (9, 7, START, END)
    servicio_c.change_assignment_status.assert_called_once_with(55, EstadoAsignacionC.RESERVED)


@pytest.mark.parametrize(
    "error_de_c", [DomainError("Ya tiene otra asignación"), ValueError("Horario inválido")]
)
def test_crear_asignacion_rechazada_por_c_rechaza_la_reserva(servicio_c, error_de_c) -> None:
    servicio_c.create_assignment.side_effect = error_de_c

    with pytest.raises(ReservationRejected):
        integrations.create_assignment_in_group_c(Mock(), 9, 7, START, END)

    servicio_c.change_assignment_status.assert_not_called()


def test_si_falla_pasar_a_reserved_cancela_la_asignacion_en_c(servicio_c) -> None:
    servicio_c.change_assignment_status.side_effect = [ERROR_DE_BASE, None]

    with pytest.raises(ConnectionError):
        integrations.create_assignment_in_group_c(Mock(), 9, 7, START, END)

    assert servicio_c.change_assignment_status.call_args.args == (
        55,
        EstadoAsignacionC.CANCELLED,
    )


@pytest.mark.parametrize(
    ("funcion", "estado"),
    [
        (integrations.confirm_assignment_in_group_c, EstadoAsignacionC.ACTIVE),
        (integrations.undo_confirm_assignment_in_group_c, EstadoAsignacionC.RESERVED),
        (integrations.release_assignment_in_group_c, EstadoAsignacionC.CANCELLED),
        (integrations.complete_assignment_in_group_c, EstadoAsignacionC.COMPLETED),
    ],
)
def test_cada_paso_de_d_deja_la_asignacion_de_c_en_su_estado(servicio_c, funcion, estado) -> None:
    funcion(Mock(), 55)

    servicio_c.change_assignment_status.assert_called_once_with(55, estado)


@pytest.mark.parametrize(
    "funcion",
    [integrations.release_assignment_in_group_c, integrations.complete_assignment_in_group_c],
)
def test_liberar_una_asignacion_que_c_ya_no_tiene_no_falla(servicio_c, funcion) -> None:
    servicio_c.change_assignment_status.side_effect = PersonnelNotFoundError("No existe.")

    result = funcion(Mock(), 55)

    assert result is None


@pytest.mark.parametrize(
    ("error_de_base", "error_esperado"),
    [
        (SQLAlchemyTimeoutError("lento"), TimeoutError),
        (ERROR_DE_BASE, ConnectionError),
    ],
)
def test_falla_de_base_en_c_se_informa_como_grupo_sin_respuesta(
    servicio_c, error_de_base, error_esperado
) -> None:
    servicio_c.change_assignment_status.side_effect = error_de_base

    with pytest.raises(error_esperado):
        integrations.release_assignment_in_group_c(Mock(), 55)


def test_perfiles_son_los_codigos_de_skills_de_c() -> None:
    db = Mock()
    db.scalars.return_value = ["PARAMEDIC", "DRIVER", "PARAMEDIC"]

    result = integrations.get_personnel_profiles_from_group_c(db)

    assert result == {"PARAMEDIC", "DRIVER"}


def test_service_armado_sin_catalogo_de_c_no_agrega_personal_sin_avisar() -> None:
    repository = Mock()
    repository.get_mission.return_value = SimpleNamespace(id=7, status=MissionStatus.PLANNED)
    service = MissionsService(Mock(), repository)
    data = PersonnelRequirementCreate(profile="DRIVER", quantity=1)

    with pytest.raises(CatalogUnavailable):
        service.add_requirement(7, data)

    repository.add_personnel_requirement.assert_not_called()
