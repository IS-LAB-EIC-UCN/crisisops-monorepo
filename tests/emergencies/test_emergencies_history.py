from sqlalchemy import select

from crisisops.modules.emergencies.enums import AuditAction
from crisisops.modules.emergencies.models import EmergencyAuditLog

URL = "/api/v1/emergencies"

REPORT = {
    "type": "FIRE",
    "date_time": "2026-10-20T10:00:00Z",
    "reported_by": "operator1",
    "title": "Incendio forestal en cerro",
    "severity": "LOW",
}

def _create(client) -> int:
    response = client.post(URL, json=REPORT)
    assert response.status_code == 201, response.text
    return response.json()["id"]

def _logs(db_session, emergency_id: int) -> list[EmergencyAuditLog]:
    db_session.expire_all()
    statement = (
        select(EmergencyAuditLog)
        .where(EmergencyAuditLog.emergency_id == emergency_id)
        .order_by(EmergencyAuditLog.id)
    )
    return list(db_session.scalars(statement))

def test_creation_keeps_initial_values(client, db_session):
    emergency_id = _create(client)

    (created,) = _logs(db_session, emergency_id)

    assert created.action == AuditAction.CREATED
    assert created.changes["severity"] == {"before": None, "after": "LOW"}
    assert created.changes["title"] == {"before": None, "after": REPORT["title"]}
    assert "description" not in created.changes

def test_updated_do_not_overwrite_previous_records(client, db_session):
    emergency_id = _create(client)
    client.patch(f"{URL}/{emergency_id}", json={"severity": "HIGH"})
    first_two = [(log.id, log.changes) for log in _logs(db_session, emergency_id)]

    response = client.patch(f"{URL}/{emergency_id}", json={"severity": "CRITICAL"})
    assert response.status_code == 200, response.text

    logs = _logs(db_session, emergency_id)
    assert [(log.id, log.changes) for log in logs[:2]] == first_two
    assert [log.changes["severity"]["after"] for log in logs] == ["LOW", "HIGH",
    "CRITICAL"]
