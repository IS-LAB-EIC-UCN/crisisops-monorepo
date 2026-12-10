import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from crisisops.core.database import Base, get_db
from crisisops.main import app
from crisisops.modules.personnel.models import (
    MobilizationNotification,
    Responder,
)
from crisisops.modules.personnel.repository import PersonnelRepository

BASE = "/api/v1/personnel"


@pytest.fixture()
def setup_notifications():

    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool
    )

    Base.metadata.create_all(
        engine,
        tables=[
            Responder.__table__,
            MobilizationNotification.__table__
        ]
    )

    with Session(engine) as db:

        db.add_all([
            Responder(
                id=1,
                name="Brigadista 1",
                badge_number="B-001",
                role="FIREFIGHTER"
            ),
            Responder(
                id=2,
                name="Brigadista 2",
                badge_number="B-002",
                role="FIREFIGHTER"
            ),
        ])

        db.commit()

        repository = PersonnelRepository(db)

        first = repository.create_mobilization_notification(
            MobilizationNotification(
                mission_id=100,
                responder_id=1
            )
        )

        second = repository.create_mobilization_notification(
            MobilizationNotification(
                mission_id=100,
                responder_id=2
            )
        )

        previous = app.dependency_overrides.copy()
        app.dependency_overrides = {get_db: lambda: db}

        try:
            with TestClient(app) as client:
                yield client, first.response_token, second.response_token
        finally:
            app.dependency_overrides = previous

    engine.dispose()


def respond(
    client,
    decision,
    token,
    responder_id=1,
    notification_id=1
):
    return client.patch(
        f"{BASE}/responders/{responder_id}/notifications/{notification_id}/response",
        json={
            "response": decision,
            "token": token
        },
    )


@pytest.mark.parametrize("decision", ["CONFIRMED", "REJECTED"])
def test_guardar_respuesta(setup_notifications, decision):

    client, token, _ = setup_notifications

    response = respond(client, decision, token)

    assert response.status_code == 200
    assert response.json()["status"] == decision
    assert response.json()["responded_at"] is not None
    assert "response_token" not in response.json()
    assert "token" not in response.json()

    panel = client.get(f"{BASE}/missions/100/notifications")

    assert panel.status_code == 200
    assert [item["status"] for item in panel.json()] == [
        decision, "PENDING"
    ]
    assert panel.json()[1]["responded_at"] is None
    assert all("response_token" not in item for item in panel.json())
    assert client.get(f"{BASE}/missions/999/notifications").json() == []


def test_respuesta_invalida(setup_notifications):

    client, token, _ = setup_notifications

    assert respond(client, "PENDING", token).status_code == 422


def test_notificacion_inexistente(setup_notifications):

    client, token, _ = setup_notifications

    response = respond(
        client,
        "CONFIRMED",
        token,
        notification_id=999
    )

    assert response.status_code == 404


def test_notificacion_de_otro_brigadista(setup_notifications):

    client, token, _ = setup_notifications

    response = respond(
        client,
        "CONFIRMED",
        token,
        responder_id=2
    )

    assert response.status_code == 404


def test_token_incorrecto(setup_notifications):

    client, _, other_token = setup_notifications

    assert respond(
        client,
        "CONFIRMED",
        other_token
    ).status_code == 404


def test_repetir_respuesta_conserva_fecha(setup_notifications):

    client, token, _ = setup_notifications

    first = respond(client, "CONFIRMED", token)
    repeated = respond(client, "CONFIRMED", token)

    assert first.status_code == repeated.status_code == 200
    assert first.json()["responded_at"] == repeated.json()["responded_at"]


def test_no_se_puede_cambiar_respuesta(setup_notifications):

    client, token, _ = setup_notifications

    assert respond(client, "CONFIRMED", token).status_code == 200
    assert respond(client, "REJECTED", token).status_code == 409

    panel = client.get(f"{BASE}/missions/100/notifications")

    assert panel.json()[0]["status"] == "CONFIRMED"