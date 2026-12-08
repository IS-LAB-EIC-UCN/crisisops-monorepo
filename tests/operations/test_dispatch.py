"""HU-06: despacho sobre la estructura de HU-04 y HU-05."""

import pytest

from crisisops.main import app
from crisisops.modules.operations.dependencies import get_dispatch_service
from crisisops.modules.operations.models import (
    AssignmentStatus,
    Mission,
    MissionPersonnelAssignment,
    MissionPersonnelRequirement,
    MissionResourceAssignment,
    MissionResourceRequirement,
    MissionStatus,
    Operation,
)
from crisisops.modules.operations.repository.assignment import AssignmentsRepository
from crisisops.modules.operations.service.dispatch import DispatchService
from crisisops.shared.enums import Priority


class ConfirmationFake:
    def __init__(self):
        self.confirmed = set()
        self.fail = None
        self.down = False

    def confirm(self, item_id):
        if self.down:
            raise ConnectionError("caído")
        if item_id == self.fail:
            raise ValueError("rechazado")
        self.confirmed.add(item_id)

    def undo(self, item_id):
        self.confirmed.discard(item_id)


def setup_dispatch(db_session, get_emergency_status, emergency_id=1,
                   status=MissionStatus.READY):
    operation = Operation(emergency_id=emergency_id, name="Operación", priority=Priority.HIGH)
    mission = Mission(operation=operation, name="Misión", priority=Priority.HIGH, status=status)
    resource = MissionResourceRequirement(mission=mission, resource_type="VEHICULO", quantity=1)
    personnel = MissionPersonnelRequirement(mission=mission, profile="DRIVER", quantity=1)
    ra = MissionResourceAssignment(requirement=resource, resource_id=11, external_ref="11")
    pa = MissionPersonnelAssignment(requirement=personnel, responder_id=22, external_ref="33")
    db_session.add_all([operation, mission, resource, personnel, ra, pa])
    db_session.commit()
    b, c = ConfirmationFake(), ConfirmationFake()
    app.dependency_overrides[get_dispatch_service] = lambda: DispatchService(
        AssignmentsRepository(db_session), get_emergency_status,
        b.confirm, b.undo, c.confirm, c.undo,
    )
    return mission, ra, pa, b, c


def post(client, mission):
    return client.post(f"/api/v1/operations/missions/{mission.id}/dispatch")


def test_dispatch_success(client, db_session, get_emergency_status):
    mission, ra, pa, b, c = setup_dispatch(db_session, get_emergency_status)
    response = post(client, mission)
    assert response.status_code == 200
    assert response.json()["status"] == "DISPATCHED"
    assert (ra.status, pa.status) == (AssignmentStatus.CONFIRMED, AssignmentStatus.CONFIRMED)
    assert b.confirmed == {11} and c.confirmed == {33}


def test_confirmation_rejected_compensates(client, db_session, get_emergency_status):
    mission, ra, pa, b, c = setup_dispatch(db_session, get_emergency_status)
    c.fail = 33
    response = post(client, mission)
    assert response.status_code == 409
    assert "Grupo C" in response.json()["detail"]
    db_session.refresh(mission)
    db_session.refresh(ra)
    db_session.refresh(pa)
    assert mission.status == MissionStatus.READY
    assert ra.status == pa.status == AssignmentStatus.RESERVED
    assert not b.confirmed


def test_group_down_keeps_ready(client, db_session, get_emergency_status):
    mission, _, _, b, c = setup_dispatch(db_session, get_emergency_status)
    c.down = True
    assert post(client, mission).status_code == 503
    db_session.refresh(mission)
    assert mission.status == MissionStatus.READY
    assert not b.confirmed


def test_inactive_emergency_has_no_confirmations(client, db_session, get_emergency_status):
    mission, _, _, b, c = setup_dispatch(db_session, get_emergency_status, emergency_id=2)
    assert post(client, mission).status_code == 409
    assert not b.confirmed and not c.confirmed


@pytest.mark.parametrize("status", [MissionStatus.PLANNED, MissionStatus.CANCELLED])
def test_non_ready_mission_is_rejected(client, db_session, get_emergency_status, status):
    mission, _, _, b, c = setup_dispatch(db_session, get_emergency_status, status=status)
    assert post(client, mission).status_code == 409
    assert not b.confirmed and not c.confirmed
