"""HU-08 (#11): consulta de antecedentes actuales e históricos para supervisión."""

from time import perf_counter

import pytest
from sqlalchemy import func, select

from crisisops.modules.emergencies.actor import CurrentUser
from crisisops.modules.emergencies.enums import Role
from crisisops.modules.emergencies.exceptions import UnauthorizedAction
from crisisops.modules.emergencies.models import EmergencyAuditLog
from crisisops.modules.emergencies.service import EmergenciesService

URL = "/api/v1/emergencies"

COMPLETE_REPORT = {
    "type": "FIRE",
    "date_time": "2026-10-20T10:00:00Z",
    "reported_by": "operator1",
    "title": "Incendio forestal en cerro",
    "description": "Incendio forestal cercano a viviendas, con avance rapido por el viento. " * 3,
    "location_description": "Cerro Alegre, Valparaíso",
    "severity": "LOW",
}

MINIMAL_REPORT = {
    "type": "FIRE",
    "date_time": "2026-10-20T10:00:00Z",
    "reported_by": "operator1",
}


def _evolve(anonymous_client, headers_for) -> int:
    operator = headers_for("OPERATOR", "operador1")
    coordinator = headers_for("COORDINATOR", "coordinador1")

    created = anonymous_client.post(URL, json=COMPLETE_REPORT, headers=operator)
    assert created.status_code == 201, created.text
    emergency_id = created.json()["id"]

    first_update = anonymous_client.patch(
        f"{URL}/{emergency_id}",
        json={"severity": "HIGH", "title": "Incendio forestal en sector alto"},
        headers=operator,
    )
    assert first_update.status_code == 200, first_update.text

    second_update = anonymous_client.patch(
        f"{URL}/{emergency_id}",
        json={"severity": "CRITICAL"},
        headers=coordinator,
    )
    assert second_update.status_code == 200, second_update.text

    validated = anonymous_client.post(
        f"{URL}/{emergency_id}/validate",
        json={"approved": True},
        headers=coordinator,
    )
    assert validated.status_code == 200, validated.text
    return emergency_id


def _comparison_by_field(body: dict) -> dict[str, dict]:
    return {item["field"]: item for item in body["comparison"]}


def test_supervisor_gets_current_and_historical_records_with_comparison(
    anonymous_client, headers_for
):
    emergency_id = _evolve(anonymous_client, headers_for)
    supervisor = headers_for("SUPERVISOR", "supervisor1")

    response = anonymous_client.get(f"{URL}/{emergency_id}/overview", headers=supervisor)

    assert response.status_code == 200, response.text
    body = response.json()

    assert body["current"]["id"] == emergency_id
    assert body["current"]["status"] == "VALIDATED"
    assert body["current"]["severity"] == "CRITICAL"
    assert body["current"]["title"] == "Incendio forestal en sector alto"

    assert body["total_events"] == 4
    assert [entry["action"] for entry in body["history"]] == [
        "CREATED",
        "UPDATED",
        "UPDATED",
        "VALIDATED",
    ]
    assert [entry["severity_after"] for entry in body["history"]] == [
        "LOW",
        "HIGH",
        "CRITICAL",
        "CRITICAL",
    ]
    assert [entry["status_after"] for entry in body["history"]] == [
        "REPORTED",
        "REPORTED",
        "REPORTED",
        "VALIDATED",
    ]

    comparison = _comparison_by_field(body)
    assert comparison["status"] == {
        "field": "status",
        "initial_value": "REPORTED",
        "current_value": "VALIDATED",
        "changed": True,
        "changes_count": 1,
    }
    assert comparison["severity"] == {
        "field": "severity",
        "initial_value": "LOW",
        "current_value": "CRITICAL",
        "changed": True,
        "changes_count": 2,
    }
    assert comparison["title"] == {
        "field": "title",
        "initial_value": "Incendio forestal en cerro",
        "current_value": "Incendio forestal en sector alto",
        "changed": True,
        "changes_count": 1,
    }
    assert comparison["type"]["changed"] is False
    assert comparison["type"]["changes_count"] == 0
    assert comparison["date_time"]["changed"] is False
    assert comparison["date_time"]["changes_count"] == 0


def test_overview_preserves_intermediate_records_when_value_returns_to_initial(
    anonymous_client, headers_for
):
    operator = headers_for("OPERATOR")
    supervisor = headers_for("SUPERVISOR")

    emergency_id = anonymous_client.post(URL, json=COMPLETE_REPORT, headers=operator).json()["id"]
    anonymous_client.patch(f"{URL}/{emergency_id}", json={"severity": "HIGH"}, headers=operator)
    anonymous_client.patch(f"{URL}/{emergency_id}", json={"severity": "LOW"}, headers=operator)

    response = anonymous_client.get(f"{URL}/{emergency_id}/overview", headers=supervisor)

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["total_events"] == 3
    assert [entry["severity_after"] for entry in body["history"]] == ["LOW", "HIGH", "LOW"]

    severity = _comparison_by_field(body)["severity"]
    assert severity["initial_value"] == "LOW"
    assert severity["current_value"] == "LOW"
    assert severity["changed"] is False
    assert severity["changes_count"] == 2


def test_overview_tracks_fields_completed_after_minimal_registration(
    anonymous_client, headers_for
):
    operator = headers_for("OPERATOR")
    supervisor = headers_for("SUPERVISOR")

    emergency_id = anonymous_client.post(URL, json=MINIMAL_REPORT, headers=operator).json()["id"]
    anonymous_client.patch(
        f"{URL}/{emergency_id}",
        json={"title": "Incendio reportado en quebrada", "severity": "HIGH"},
        headers=operator,
    )

    response = anonymous_client.get(f"{URL}/{emergency_id}/overview", headers=supervisor)

    assert response.status_code == 200, response.text
    comparison = _comparison_by_field(response.json())
    assert comparison["severity"] == {
        "field": "severity",
        "initial_value": None,
        "current_value": "HIGH",
        "changed": True,
        "changes_count": 1,
    }
    assert comparison["title"] == {
        "field": "title",
        "initial_value": None,
        "current_value": "Incendio reportado en quebrada",
        "changed": True,
        "changes_count": 1,
    }


def test_overview_for_unmodified_emergency_shows_zero_changes(anonymous_client, headers_for):
    operator = headers_for("OPERATOR")
    supervisor = headers_for("SUPERVISOR")

    emergency_id = anonymous_client.post(URL, json=COMPLETE_REPORT, headers=operator).json()["id"]
    response = anonymous_client.get(f"{URL}/{emergency_id}/overview", headers=supervisor)

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["total_events"] == 1
    assert len(body["history"]) == 1
    assert all(item["changed"] is False for item in body["comparison"])
    assert all(item["changes_count"] == 0 for item in body["comparison"])


def test_overview_filters_history_without_losing_total_events_or_comparison(
    anonymous_client, headers_for
):
    emergency_id = _evolve(anonymous_client, headers_for)
    supervisor = headers_for("SUPERVISOR")

    filtered = anonymous_client.get(
        f"{URL}/{emergency_id}/overview",
        params={"action": "UPDATED"},
        headers=supervisor,
    )
    assert filtered.status_code == 200, filtered.text
    body = filtered.json()
    assert [entry["action"] for entry in body["history"]] == ["UPDATED", "UPDATED"]
    assert body["total_events"] == 4
    assert _comparison_by_field(body)["status"]["current_value"] == "VALIDATED"

    future = anonymous_client.get(
        f"{URL}/{emergency_id}/overview",
        params={"date_from": "2999-01-01T00:00:00Z"},
        headers=supervisor,
    )
    assert future.status_code == 200
    assert future.json()["history"] == []
    assert future.json()["total_events"] == 4


def test_overview_rejects_inverted_date_range(anonymous_client, headers_for):
    emergency_id = _evolve(anonymous_client, headers_for)
    supervisor = headers_for("SUPERVISOR")

    response = anonymous_client.get(
        f"{URL}/{emergency_id}/overview",
        params={"date_from": "2026-12-31T00:00:00Z", "date_to": "2026-01-01T00:00:00Z"},
        headers=supervisor,
    )

    assert response.status_code == 422
    assert response.json()["error"] == "invalid_history_filter"


def test_overview_roles_and_missing_headers(anonymous_client, db_session, headers_for):
    emergency_id = _evolve(anonymous_client, headers_for)

    assert anonymous_client.get(f"{URL}/{emergency_id}/overview").status_code == 422
    assert (
        anonymous_client.get(
            f"{URL}/{emergency_id}/overview", headers=headers_for("SUPERVISOR")
        ).status_code
        == 200
    )
    assert (
        anonymous_client.get(
            f"{URL}/{emergency_id}/overview", headers=headers_for("COORDINATOR")
        ).status_code
        == 200
    )

    operator_response = anonymous_client.get(
        f"{URL}/{emergency_id}/overview", headers=headers_for("OPERATOR")
    )
    assert operator_response.status_code == 403
    assert operator_response.json()["error"] == "unauthorized_action"

    with pytest.raises(UnauthorizedAction):
        EmergenciesService(db_session).get_overview(
            emergency_id, CurrentUser("operador1", Role.OPERATOR)
        )


def test_overview_is_read_only_and_does_not_add_audit_entries(
    anonymous_client, db_session, headers_for
):
    emergency_id = _evolve(anonymous_client, headers_for)
    before_count = db_session.scalar(select(func.count()).select_from(EmergencyAuditLog))

    response = anonymous_client.get(
        f"{URL}/{emergency_id}/overview", headers=headers_for("SUPERVISOR")
    )

    assert response.status_code == 200
    after_count = db_session.scalar(select(func.count()).select_from(EmergencyAuditLog))
    assert after_count == before_count


def test_overview_of_missing_emergency_returns_404(anonymous_client, headers_for):
    response = anonymous_client.get(
        f"{URL}/999999/overview", headers=headers_for("SUPERVISOR")
    )

    assert response.status_code == 404
    assert response.json()["error"] == "emergency_not_found"


def test_overview_response_time_p95_within_three_seconds(anonymous_client, headers_for):
    """RNF-01: al menos el 95 % de las consultas responde en 3 segundos o menos."""
    emergency_id = _evolve(anonymous_client, headers_for)
    supervisor = headers_for("SUPERVISOR")
    overview_url = f"{URL}/{emergency_id}/overview"

    durations = []
    for _ in range(100):
        start = perf_counter()
        response = anonymous_client.get(overview_url, headers=supervisor)
        durations.append(perf_counter() - start)
        assert response.status_code == 200, response.text

    within_limit = sum(elapsed <= 3.0 for elapsed in durations)
    assert within_limit >= 95, (
        f"Solo {within_limit} de 100 consultas respondieron en 3 segundos o menos."
    )


def test_panel_includes_supervisor_overview_section(client):
    response = client.get(f"{URL}/panel")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert 'id="overviewForm"' in response.text
    assert 'id="overviewComparisonBody"' in response.text
    assert 'id="overviewOnlyChanged"' in response.text
    assert 'id="overview_action"' in response.text
    assert 'id="overview_date_from"' in response.text
    assert 'id="overview_date_to"' in response.text
    assert "/overview" in response.text

