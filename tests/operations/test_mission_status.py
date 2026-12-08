"""Pruebas de HU-09: detalle con asignaciones/cobertura y listado de misiones (#77)."""

import pytest
from sqlalchemy.orm import Session

from crisisops.main import app
from crisisops.modules.operations.dependencies import get_reservation_service
from crisisops.modules.operations.models import (
    AssignmentStatus,
    Mission,
    MissionPersonnelAssignment,
    MissionResourceAssignment,
    MissionStatus,
)
from crisisops.modules.operations.repository.assignment import AssignmentsRepository
from crisisops.modules.operations.service.reservation import ReservationService

URL_OPERATIONS = "/api/v1/operations"


def create_operation(api_client, name: str = "Operación HU-09") -> dict:
    response = api_client.post(
        URL_OPERATIONS,
        json={"emergency_id": 1, "name": name, "priority": "HIGH"},
    )
    assert response.status_code == 201
    return response.json()


def create_mission(
    api_client,
    operation_id: int,
    name: str,
    priority: str,
    *,
    planned_start_at: str | None = None,
    planned_end_at: str | None = None,
) -> dict:
    payload: dict[str, object] = {"name": name, "priority": priority}
    if planned_start_at is not None:
        payload["planned_start_at"] = planned_start_at
    if planned_end_at is not None:
        payload["planned_end_at"] = planned_end_at

    response = api_client.post(f"{URL_OPERATIONS}/{operation_id}/missions", json=payload)
    assert response.status_code == 201
    return response.json()


def add_requirement(api_client, mission_id: int, payload: dict) -> dict:
    response = api_client.post(
        f"{URL_OPERATIONS}/missions/{mission_id}/requirements",
        json=payload,
    )
    assert response.status_code == 201
    return response.json()


@pytest.fixture()
def active_operation(api_client) -> dict:
    return create_operation(api_client)


@pytest.fixture()
def mission_with_assignments(
    api_client,
    active_operation: dict,
    db_session: Session,
) -> int:
    mission = create_mission(
        api_client,
        active_operation["id"],
        name="Misión con requisitos",
        priority="HIGH",
    )
    resource_requirement = add_requirement(
        api_client,
        mission["id"],
        {"type": "RESOURCE", "resource_type": "VEHICULO", "quantity": 2},
    )
    personnel_requirement = add_requirement(
        api_client,
        mission["id"],
        {"type": "PERSONNEL", "profile": "DRIVER", "quantity": 2},
    )

    db_session.add_all(
        [
            MissionResourceAssignment(
                requirement_id=resource_requirement["id"],
                resource_id=701,
                external_ref="B-701",
                status=AssignmentStatus.RESERVED,
            ),
            MissionResourceAssignment(
                requirement_id=resource_requirement["id"],
                resource_id=702,
                external_ref="B-702",
                status=AssignmentStatus.CONFIRMED,
            ),
            # RELEASED no debe aparecer ni sumar para la cobertura.
            MissionResourceAssignment(
                requirement_id=resource_requirement["id"],
                resource_id=703,
                external_ref="B-703",
                status=AssignmentStatus.RELEASED,
            ),
            MissionPersonnelAssignment(
                requirement_id=personnel_requirement["id"],
                responder_id=801,
                external_ref="C-801",
                status=AssignmentStatus.RESERVED,
            ),
            # Personal queda con 1/2 activa (sin cubrir).
            MissionPersonnelAssignment(
                requirement_id=personnel_requirement["id"],
                responder_id=802,
                external_ref="C-802",
                status=AssignmentStatus.RELEASED,
            ),
        ]
    )
    db_session.commit()
    return mission["id"]


def test_get_mission_returns_active_assignments_and_coverage(
    api_client,
    mission_with_assignments: int,
) -> None:
    response = api_client.get(f"{URL_OPERATIONS}/missions/{mission_with_assignments}")

    assert response.status_code == 200
    data = response.json()

    resource = data["resource_requirements"][0]
    assert resource["quantity"] == 2
    assert resource["covered"] is True
    assert [(item["resource_id"], item["status"]) for item in resource["assignments"]] == [
        (701, "RESERVED"),
        (702, "CONFIRMED"),
    ]

    personnel = data["personnel_requirements"][0]
    assert personnel["quantity"] == 2
    assert personnel["covered"] is False
    assert [(item["responder_id"], item["status"]) for item in personnel["assignments"]] == [
        (801, "RESERVED"),
    ]


def test_get_mission_after_hu04_reservation_returns_reserved_assignments_and_covered(
    api_client,
    active_operation: dict,
    db_session: Session,
) -> None:
    app.dependency_overrides[get_reservation_service] = lambda: ReservationService(
        AssignmentsRepository(db_session),
        get_available_resources=lambda _resource_type: [501],
        reserve_resource=lambda _resource_id: None,
        release_resource=lambda _resource_id: None,
        get_eligible_responders=lambda _profiles, _start, _end: [601],
        create_assignment=lambda _responder_id, _mission_id, _start, _end: 901,
        release_assignment=lambda _assignment_id: None,
    )

    mission = create_mission(
        api_client,
        active_operation["id"],
        name="Misión reservada",
        priority="HIGH",
        planned_start_at="2026-12-10T08:00:00Z",
        planned_end_at="2026-12-10T12:00:00Z",
    )
    add_requirement(
        api_client,
        mission["id"],
        {"type": "RESOURCE", "resource_type": "VEHICULO", "quantity": 1},
    )
    add_requirement(
        api_client,
        mission["id"],
        {"type": "PERSONNEL", "profile": "DRIVER", "quantity": 1},
    )

    reserve_response = api_client.post(f"{URL_OPERATIONS}/missions/{mission['id']}/reserve")
    assert reserve_response.status_code == 201

    response = api_client.get(f"{URL_OPERATIONS}/missions/{mission['id']}")

    assert response.status_code == 200
    data = response.json()
    assert data["resource_requirements"][0]["covered"] is True
    assert data["resource_requirements"][0]["assignments"][0]["resource_id"] == 501
    assert data["resource_requirements"][0]["assignments"][0]["status"] == "RESERVED"
    assert data["personnel_requirements"][0]["covered"] is True
    assert data["personnel_requirements"][0]["assignments"][0]["responder_id"] == 601
    assert data["personnel_requirements"][0]["assignments"][0]["status"] == "RESERVED"


def test_list_operation_missions_returns_state_priority_and_filters_by_status(
    api_client,
    active_operation: dict,
    db_session: Session,
) -> None:
    other_operation = create_operation(api_client, name="Otra operación")

    planned_mission = create_mission(
        api_client, active_operation["id"], name="Misión planificada", priority="MEDIUM"
    )
    ready_mission = create_mission(
        api_client, active_operation["id"], name="Misión lista", priority="CRITICAL"
    )
    dispatched_mission = create_mission(
        api_client, active_operation["id"], name="Misión despachada", priority="HIGH"
    )
    other_ready_mission = create_mission(
        api_client, other_operation["id"], name="Misión otra op", priority="LOW"
    )

    db_session.get(Mission, ready_mission["id"]).status = MissionStatus.READY
    db_session.get(Mission, dispatched_mission["id"]).status = MissionStatus.DISPATCHED
    db_session.get(Mission, other_ready_mission["id"]).status = MissionStatus.READY
    db_session.commit()

    url = f"{URL_OPERATIONS}/{active_operation['id']}/missions"

    all_response = api_client.get(url)
    assert all_response.status_code == 200
    assert [
        (item["id"], item["status"], item["priority"]) for item in all_response.json()
    ] == [
        (planned_mission["id"], "PLANNED", "MEDIUM"),
        (ready_mission["id"], "READY", "CRITICAL"),
        (dispatched_mission["id"], "DISPATCHED", "HIGH"),
    ]

    ready_response = api_client.get(url, params={"status": "READY"})
    assert ready_response.status_code == 200
    assert [
        (item["id"], item["status"], item["priority"]) for item in ready_response.json()
    ] == [(ready_mission["id"], "READY", "CRITICAL")]

    cancelled_response = api_client.get(url, params={"status": "CANCELLED"})
    assert cancelled_response.status_code == 200
    assert cancelled_response.json() == []


def test_list_operation_missions_for_empty_operation_returns_empty_list(
    api_client,
    active_operation: dict,
) -> None:
    response = api_client.get(f"{URL_OPERATIONS}/{active_operation['id']}/missions")

    assert response.status_code == 200
    assert response.json() == []


def test_list_operation_missions_with_invalid_status_returns_422(
    api_client,
    active_operation: dict,
) -> None:
    response = api_client.get(
        f"{URL_OPERATIONS}/{active_operation['id']}/missions",
        params={"status": "UNKNOWN"},
    )

    assert response.status_code == 422


@pytest.mark.parametrize("params", [None, {"status": "READY"}])
def test_list_missions_for_missing_operation_returns_404(
    api_client,
    params: dict[str, str] | None,
) -> None:
    response = api_client.get(f"{URL_OPERATIONS}/99999/missions", params=params)

    assert response.status_code == 404
    assert response.json()["detail"] == "La operación 99999 no existe."
