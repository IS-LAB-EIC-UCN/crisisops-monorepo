"""HU-07 (#10): registrar y consultar zonas afectadas de una emergencia."""

import pytest
from sqlalchemy import func, select

from crisisops.modules.emergencies.actor import CurrentUser
from crisisops.modules.emergencies.enums import AuditAction, Role
from crisisops.modules.emergencies.exceptions import UnauthorizedAction
from crisisops.modules.emergencies.models import EmergencyAuditLog
from crisisops.modules.emergencies.schemas import AffectedZoneCreate
from crisisops.modules.emergencies.service import EmergenciesService

URL = "/api/v1/emergencies"

COMPLETE_REPORT = {
    "type": "FIRE",
    "date_time": "2026-10-20T10:00:00Z",
    "reported_by": "operator1",
    "title": "Incendio forestal en cerro",
    "description": "Incendio forestal cercano a viviendas, con avance rapido por el viento. " * 3,
    "location_description": "Cerro Alegre, Valparaíso",
    "severity": "HIGH",
}


def _create(client) -> int:
    response = client.post(URL, json=COMPLETE_REPORT)
    assert response.status_code == 201, response.text
    return response.json()["id"]


def test_register_and_list_affected_zones_in_order(client):
    emergency_id = _create(client)

    first = client.post(
        f"{URL}/{emergency_id}/zones",
        json={"name": "  Sector Norte  ", "description": "Viviendas cercanas al foco"},
    )
    second = client.post(
        f"{URL}/{emergency_id}/zones",
        json={"name": "Quebrada Sur"},
    )

    assert first.status_code == 201, first.text
    assert second.status_code == 201, second.text
    assert first.json()["name"] == "Sector Norte"
    assert first.json()["description"] == "Viviendas cercanas al foco"
    assert second.json()["description"] is None

    listing = client.get(f"{URL}/{emergency_id}/zones")
    assert listing.status_code == 200, listing.text
    zones = listing.json()
    assert [zone["name"] for zone in zones] == ["Sector Norte", "Quebrada Sur"]
    assert all(zone["emergency_id"] == emergency_id for zone in zones)
    assert all(zone["created_at"] is not None for zone in zones)


def test_list_affected_zones_returns_empty_list_when_none_registered(client):
    emergency_id = _create(client)

    response = client.get(f"{URL}/{emergency_id}/zones")

    assert response.status_code == 200
    assert response.json() == []


def test_register_zone_is_allowed_after_validation(client):
    emergency_id = _create(client)
    validated = client.post(f"{URL}/{emergency_id}/validate", json={"approved": True})
    assert validated.status_code == 200, validated.text

    response = client.post(
        f"{URL}/{emergency_id}/zones",
        json={"name": "Zona Industrial", "description": "Extensión del incendio"},
    )

    assert response.status_code == 201, response.text
    assert response.json()["name"] == "Zona Industrial"


def test_duplicate_zone_name_in_same_emergency_is_rejected_case_insensitively(client):
    first_emergency = _create(client)
    second_emergency = _create(client)

    created = client.post(f"{URL}/{first_emergency}/zones", json={"name": "Sector Norte"})
    assert created.status_code == 201

    duplicate = client.post(f"{URL}/{first_emergency}/zones", json={"name": "  sector norte  "})
    assert duplicate.status_code == 409
    assert duplicate.json()["error"] == "duplicate_affected_zone"

    same_name_other_emergency = client.post(
        f"{URL}/{second_emergency}/zones",
        json={"name": "Sector Norte"},
    )
    assert same_name_other_emergency.status_code == 201


def test_blank_or_too_short_zone_fields_are_rejected(client):
    emergency_id = _create(client)

    assert client.post(f"{URL}/{emergency_id}/zones", json={"name": "   "}).status_code == 422
    assert client.post(f"{URL}/{emergency_id}/zones", json={"name": "A"}).status_code == 422
    assert (
        client.post(
            f"{URL}/{emergency_id}/zones",
            json={"name": "Sector Norte", "description": "   "},
        ).status_code
        == 422
    )


def test_register_zone_in_rejected_emergency_returns_409(client):
    emergency_id = _create(client)
    rejected = client.post(
        f"{URL}/{emergency_id}/validate",
        json={"approved": False, "reason": "Reporte duplicado"},
    )
    assert rejected.status_code == 200

    response = client.post(f"{URL}/{emergency_id}/zones", json={"name": "Sector Centro"})

    assert response.status_code == 409
    assert response.json()["error"] == "invalid_state_transition"


def test_register_zone_writes_audit_entry_and_list_is_read_only(
    anonymous_client, db_session, headers_for
):
    operator = headers_for("OPERATOR", "maria.perez")
    emergency_id = anonymous_client.post(
        URL, json=COMPLETE_REPORT, headers=operator
    ).json()["id"]

    created = anonymous_client.post(
        f"{URL}/{emergency_id}/zones",
        json={"name": "Cerro Alegre"},
        headers=operator,
    )
    assert created.status_code == 201

    logs = list(
        db_session.scalars(
            select(EmergencyAuditLog)
            .where(EmergencyAuditLog.emergency_id == emergency_id)
            .order_by(EmergencyAuditLog.id)
        )
    )
    assert logs[-1].action == AuditAction.UPDATED
    assert logs[-1].actor == "maria.perez"
    assert logs[-1].changes == {"affected_zone": {"before": None, "after": "Cerro Alegre"}}

    before_read = db_session.scalar(select(func.count()).select_from(EmergencyAuditLog))
    assert anonymous_client.get(f"{URL}/{emergency_id}/zones").status_code == 200
    after_read = db_session.scalar(select(func.count()).select_from(EmergencyAuditLog))
    assert after_read == before_read


def test_roles_and_headers_for_affected_zones(anonymous_client, db_session, headers_for):
    operator = headers_for("OPERATOR")
    coordinator = headers_for("COORDINATOR")
    supervisor = headers_for("SUPERVISOR")

    emergency_id = anonymous_client.post(
        URL, json=COMPLETE_REPORT, headers=operator
    ).json()["id"]

    assert (
        anonymous_client.post(f"{URL}/{emergency_id}/zones", json={"name": "Zona A"}).status_code
        == 422
    )
    assert (
        anonymous_client.post(
            f"{URL}/{emergency_id}/zones", json={"name": "Zona A"}, headers=operator
        ).status_code
        == 201
    )
    assert (
        anonymous_client.post(
            f"{URL}/{emergency_id}/zones", json={"name": "Zona B"}, headers=coordinator
        ).status_code
        == 201
    )

    forbidden = anonymous_client.post(
        f"{URL}/{emergency_id}/zones", json={"name": "Zona C"}, headers=supervisor
    )
    assert forbidden.status_code == 403
    assert forbidden.json()["error"] == "unauthorized_action"

    assert anonymous_client.get(f"{URL}/{emergency_id}/zones").status_code == 200
    assert (
        anonymous_client.get(f"{URL}/{emergency_id}/zones", headers=supervisor).status_code == 200
    )

    with pytest.raises(UnauthorizedAction):
        EmergenciesService(db_session).add_affected_zone(
            emergency_id,
            AffectedZoneCreate(name="Zona D"),
            CurrentUser("supervisor1", Role.SUPERVISOR),
        )


def test_zones_for_missing_emergency_returns_404(client):
    post_resp = client.post(f"{URL}/999999/zones", json={"name": "Sector Fantasma"})
    get_resp = client.get(f"{URL}/999999/zones")

    assert post_resp.status_code == 404
    assert post_resp.json()["error"] == "emergency_not_found"
    assert get_resp.status_code == 404
    assert get_resp.json()["error"] == "emergency_not_found"


def test_panel_includes_affected_zones_section(client):
    response = client.get(f"{URL}/panel")

    assert response.status_code == 200
    assert 'id="zonesPanel"' in response.text
    assert 'id="zonesForm"' in response.text
