import time

URL = "/api/v1/emergencies"

REPORT = {
    "type": "FIRE",
    "date_time": "2026-10-20T10:00:00Z",
    "reported_by": "operator1",
    "title": "Incendio forestal en cerro",
    "description": "Incendio forestal de gran magnitud en el cerro. " * 3,
    "location_description": "Cerro Alegre, Valparaíso",
    "severity": "LOW",
}

def _evolve(client) -> int:
    emergency_id = client.post(URL, json=REPORT).json()["id"]
    client.patch(f"{URL}/{emergency_id}", json={"severity": "HIGH"})
    client.post(f"{URL}/{emergency_id}/validate", json={"approved": True})
    return emergency_id

def test_history_follows_the_evolution_in_order(client):
    emergency_id = _evolve(client)

    response = client.get(f"{URL}/{emergency_id}/history")

    assert response.status_code == 200, response.text
    body = response.json()
    assert [entry["action"] for entry in body] == ["CREATED", "UPDATED", "VALIDATED"]
    assert [entry["severity_after"] for entry in body] == ["LOW", "HIGH", "HIGH"]
    assert [entry["status_after"] for entry in body] == ["REPORTED", "REPORTED",
    "VALIDATED"]

def test_history_can_be_filtered_by_action(client):
    emergency_id = _evolve(client)

    response = client.get(f"{URL}/{emergency_id}/history", params={"action":
    "UPDATED"})

    (entry,) = response.json()
    assert entry["severity_after"] == "HIGH"
    assert entry["status_after"] == "REPORTED"

def test_history_can_be_filtered_by_date_range(client):
    emergency_id = _evolve(client)

    future = client.get(
        f"{URL}/{emergency_id}/history", params={"date_from": "2999-01-01T00:00:00Z"}
    )

    past = client.get(
        f"{URL}/{emergency_id}/history", params={"date_to": "2000-01-01T00:00:00Z"}
    )
    assert future.json() == []
    assert past.json() == []

def test_history_rejects_an_inverted_range(client):
    emergency_id = _evolve(client)

    response = client.get(
        f"{URL}/{emergency_id}/history",
        params={"date_from": "2026-12-31T00:00:00Z", "date_to": 
                "2026-01-01T00:00:00Z"},
    )

    assert response.status_code == 422
    assert response.json()["error"] == "invalid_history_filter"

def test_history_of_a_missing_emergency_is_404(client):
    assert client.get(f"{URL}/999999/history").status_code == 404

def test_history_response_time_for_95_percent_of_requests(client):
    emergency_id = _evolve(client)
    history_url = f"{URL}/{emergency_id}/history"

    elapsed_seconds = []
    for _ in range(100):
        started_at = time.perf_counter()
        response = client.get(history_url)
        elapsed_seconds.append(time.perf_counter() - started_at)
        assert response.status_code == 200, response.text

    within_three_seconds = sum(
        elapsed <= 3.0
        for elapsed in elapsed_seconds
    )

    assert within_three_seconds >= 95, (
        f"Solo {within_three_seconds} de 100 consultas al historial "
        "respondieron en menos de 3 segundos."
    )


def test_panel_includes_history_section_and_filters(client):
    response = client.get(f"{URL}/panel")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert 'id="historyForm"' in response.text
    assert 'id="history_action"' in response.text
    assert 'id="history_date_from"' in response.text
    assert 'id="history_date_to"' in response.text
    assert "/history" in response.text

def test_history_is_restricted_by_role(anonymous_client, client, headers_for):
    url = f"{URL}/{_evolve(client)}/history"

    assert anonymous_client.get(url, headers=headers_for("OPERATOR")).status_code == 403
    assert anonymous_client.get(url, headers=headers_for("SUPERVISOR")).status_code == 200
    assert anonymous_client.get(url).status_code == 422