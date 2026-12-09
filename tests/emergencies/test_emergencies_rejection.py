

URL = "/api/v1/emergencies"

INCOMPLETE = {"type": "FIRE", "date_time": "2026-10-20T10:00:00Z", "reported_by":
              "operator1"}

def _create(client):
    return client.post(URL, json=INCOMPLETE).json()["id"]


def test_incomplete_report_can_be_rejected_with_a_reason(client):
    emergency_id = _create(client)

    response = client.post(
        f"{URL}/{emergency_id}/validate",
        json={"approved": False, "reason": "Reporte falso"},
    )

    assert response.status_code == 200, response.text
    assert response.json()["status"] == "REJECTED"

def test_incomplete_report_still_cannot_be_approved(client):
    emergency_id = _create(client)

    response = client.post(f"{URL}/{emergency_id}/validate", json={"approved":True})

    assert response.status_code == 422
    assert response.json()["error"] == "emergency_validation_error"

def test_rejection_still_requires_a_reason(client):
    emergency_id = _create(client)

    response = client.post(f"{URL}/{emergency_id}/validate", json={"approved": False})

    assert response.status_code == 422
    assert response.json()["error"] == "justification_required"
