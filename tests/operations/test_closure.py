"""HU-07: liberación y estados finales sobre HU-04/HU-05/HU-06."""

import pytest
from test_dispatch import setup_dispatch

from crisisops.main import app
from crisisops.modules.operations.dependencies import get_closure_service
from crisisops.modules.operations.models import AssignmentStatus, MissionStatus
from crisisops.modules.operations.repository.assignment import AssignmentsRepository
from crisisops.modules.operations.service.closure import MissionClosureService


class ReleaseFake:
    def __init__(self):
        self.released = []
        self.down = False

    def release(self, item_id):
        if self.down:
            raise ConnectionError("caído")
        self.released.append(item_id)


def setup_closure(db_session, get_emergency_status, status=MissionStatus.READY):
    mission, ra, pa, _, _ = setup_dispatch(
        db_session, get_emergency_status, status=status
    )
    b, c = ReleaseFake(), ReleaseFake()
    app.dependency_overrides[get_closure_service] = lambda: MissionClosureService(
        AssignmentsRepository(db_session), b.release, c.release
    )
    return mission, ra, pa, b, c


def post(client, mission, action, payload=None):
    return client.post(f"/api/v1/operations/missions/{mission.id}/{action}", json=payload)


def test_cancel_releases_both(client, db_session, get_emergency_status):
    mission, ra, pa, b, c = setup_closure(db_session, get_emergency_status)
    response = post(client, mission, "cancel")
    assert response.status_code == 200
    assert mission.status == MissionStatus.CANCELLED
    assert ra.status == pa.status == AssignmentStatus.RELEASED
    assert ra.released_at and pa.released_at
    assert b.released == [11] and c.released == [33]


@pytest.mark.parametrize("status", [MissionStatus.DISPATCHED, MissionStatus.IN_PROGRESS])
def test_cancel_active_requires_reason(client, db_session, get_emergency_status, status):
    mission, _, _, _, _ = setup_closure(db_session, get_emergency_status, status)
    assert post(client, mission, "cancel", {"reason": "  "}).status_code == 422
    assert mission.status == status
    assert post(client, mission, "cancel", {"reason": "Clima adverso"}).status_code == 200


def test_start_and_complete(client, db_session, get_emergency_status):
    mission, ra, pa, b, c = setup_closure(
        db_session, get_emergency_status, MissionStatus.DISPATCHED
    )
    assert post(client, mission, "start").json()["status"] == "IN_PROGRESS"
    assert post(client, mission, "complete").json()["status"] == "COMPLETED"
    assert ra.status == pa.status == AssignmentStatus.RELEASED
    assert b.released == [11] and c.released == [33]


@pytest.mark.parametrize("status", [MissionStatus.COMPLETED, MissionStatus.CANCELLED])
def test_terminal_rejects_transitions(client, db_session, get_emergency_status, status):
    mission, _, _, _, _ = setup_closure(db_session, get_emergency_status, status)
    for action in ("reserve", "prepare", "dispatch", "cancel", "start", "complete"):
        assert post(client, mission, action).status_code == 409


@pytest.mark.parametrize("action,status", [
    ("cancel", MissionStatus.READY), ("complete", MissionStatus.IN_PROGRESS)
])
def test_release_outage_preserves_state_and_can_retry(
    client, db_session, get_emergency_status, action, status
):
    mission, ra, pa, b, c = setup_closure(db_session, get_emergency_status, status)
    c.down = True
    assert post(client, mission, action).status_code == 503
    db_session.refresh(mission)
    db_session.refresh(ra)
    db_session.refresh(pa)
    assert mission.status == status
    assert ra.status == pa.status == AssignmentStatus.RESERVED
    c.down = False
    assert post(client, mission, action).status_code == 200
    assert b.released == [11, 11]
