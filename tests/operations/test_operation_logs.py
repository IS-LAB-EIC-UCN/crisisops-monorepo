from datetime import datetime, timedelta

import pytest
from sqlalchemy.orm import Session

from crisisops.modules.operations.models import Operation, OperationLog
from crisisops.modules.operations.repository.operation import OperationsRepository
from crisisops.modules.operations.schemas.operation import OperationCreate
from crisisops.modules.operations.service.operation import OperationsService
from crisisops.shared.enums import Priority

URL_OPERATIONS = "/api/v1/operations"


def test_operation_log_lists_creation_events_in_order_with_utc_timestamps(
    api_client,
) -> None:
    operation_response = api_client.post(
        URL_OPERATIONS,
        json={"emergency_id": 1, "name": "Operación", "priority": "HIGH"},
    )
    assert operation_response.status_code == 201
    operation_id = operation_response.json()["id"]

    mission_response = api_client.post(
        f"{URL_OPERATIONS}/{operation_id}/missions",
        json={"name": "Misión", "priority": "HIGH"},
    )
    assert mission_response.status_code == 201
    mission_id = mission_response.json()["id"]

    requirement_response = api_client.post(
        f"{URL_OPERATIONS}/missions/{mission_id}/requirements",
        json={
            "type": "RESOURCE",
            "resource_type": "VEHICULO",
            "quantity": 1,
        },
    )
    assert requirement_response.status_code == 201

    response = api_client.get(f"{URL_OPERATIONS}/{operation_id}/log")

    assert response.status_code == 200
    events = response.json()
    assert [event["event_type"] for event in events] == [
        "OPERATION_CREATED",
        "MISSION_CREATED",
        "MISSION_REQUIREMENT_ADDED",
    ]
    assert [event["mission_id"] for event in events] == [None, mission_id, mission_id]
    assert [event["previous_status"] for event in events] == [None, None, None]
    assert [event["new_status"] for event in events] == [None, "PLANNED", None]
    assert all(event["actor"] == "system" for event in events)

    timestamps = [
        datetime.fromisoformat(event["created_at"].replace("Z", "+00:00")) for event in events
    ]
    assert all(timestamp.utcoffset() == timedelta(0) for timestamp in timestamps)
    assert timestamps == sorted(timestamps)


def test_operation_log_for_operation_without_events_returns_empty_list(
    api_client,
    db_session: Session,
) -> None:
    operation = Operation(
        emergency_id=1,
        name="Operación sin eventos",
        priority=Priority.HIGH,
    )
    db_session.add(operation)
    db_session.commit()

    response = api_client.get(f"{URL_OPERATIONS}/{operation.id}/log")

    assert response.status_code == 200
    assert response.json() == []


def test_operation_log_for_missing_operation_returns_404(api_client) -> None:
    response = api_client.get(f"{URL_OPERATIONS}/99999/log")

    assert response.status_code == 404


def test_rejected_mission_and_requirement_do_not_add_log_events(
    api_client,
    db_session: Session,
) -> None:
    missing_mission = api_client.post(
        f"{URL_OPERATIONS}/99999/missions",
        json={"name": "Sin operación", "priority": "LOW"},
    )
    assert missing_mission.status_code == 404
    assert db_session.query(OperationLog).count() == 0

    operation = api_client.post(
        URL_OPERATIONS,
        json={"emergency_id": 1, "name": "Operación", "priority": "HIGH"},
    ).json()
    mission = api_client.post(
        f"{URL_OPERATIONS}/{operation['id']}/missions",
        json={"name": "Misión", "priority": "HIGH"},
    ).json()
    event_count_before = db_session.query(OperationLog).count()

    invalid_requirement = api_client.post(
        f"{URL_OPERATIONS}/missions/{mission['id']}/requirements",
        json={
            "type": "RESOURCE",
            "resource_type": "NO_EXISTE",
            "quantity": 1,
        },
    )

    assert invalid_requirement.status_code == 422
    assert db_session.query(OperationLog).count() == event_count_before


def test_failed_commit_rolls_back_operation_and_its_log(
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repository = OperationsRepository(db_session)
    service = OperationsService(lambda _emergency_id: "ACTIVE", repository)

    def fail_commit() -> None:
        raise RuntimeError("commit failed")

    monkeypatch.setattr(repository, "commit", fail_commit)

    with pytest.raises(RuntimeError, match="commit failed"):
        service.create_operation(
            OperationCreate(
                emergency_id=1,
                name="Operación",
                priority="HIGH",
            )
        )

    assert db_session.query(Operation).count() == 0
    assert db_session.query(OperationLog).count() == 0
