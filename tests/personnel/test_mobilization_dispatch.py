# tarea T10.1
import time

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
    ResponderSkill,
    Skill,
)
from crisisops.modules.personnel.notifications import (
    ConcurrentNotificationDispatcher,
    SimulatedNotificationProvider,
)
from crisisops.modules.personnel.repository import PersonnelRepository
from crisisops.modules.personnel.router import get_personnel_service
from crisisops.modules.personnel.service import PersonnelService

BASE = "/api/v1/personnel"


@pytest.fixture()
def setup_dispatch():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(
        engine,
        tables=[
            Responder.__table__,
            Skill.__table__,
            ResponderSkill.__table__,
            MobilizationNotification.__table__,
        ],
    )

    provider = SimulatedNotificationProvider(simulated_delay_seconds=0.05)
    dispatcher = ConcurrentNotificationDispatcher(simulated_provider=provider, max_workers=5)

    with Session(engine) as db:
        db.add_all(
            [
                Skill(code="PARAMEDIC", name="Paramédico", requires_certification=False),
                Skill(code="DRIVER", name="Conductor", requires_certification=False),
                Responder(id=1, name="Ana", badge_number="B-101", role="PARAMEDIC", is_active=True),
                Responder(id=2, name="Luis", badge_number="B-102", role="DRIVER", is_active=True),
                Responder(
                    id=3, name="Sofía", badge_number="B-103", role="VOLUNTEER", is_active=True
                ),
                Responder(
                    id=4, name="Inactivo", badge_number="B-104", role="DRIVER", is_active=False
                ),
                ResponderSkill(responder_id=1, skill_code="PARAMEDIC"),
                ResponderSkill(responder_id=2, skill_code="DRIVER"),
            ]
        )
        db.commit()

        def override_service():
            return PersonnelService(
                repository=PersonnelRepository(db),
                notification_dispatcher=dispatcher,
            )

        previous = app.dependency_overrides.copy()
        app.dependency_overrides[get_db] = lambda: db
        app.dependency_overrides[get_personnel_service] = override_service

        try:
            with TestClient(app) as client:
                yield client, provider
        finally:
            app.dependency_overrides = previous

    engine.dispose()


def test_envio_simultaneo_exitoso_e_integracion_con_panel(setup_dispatch):
    client, provider = setup_dispatch

    start = time.perf_counter()
    res = client.post(
        f"{BASE}/missions/200/notifications",
        json={
            "responder_ids": [1, 2, 3],
            "required_skills": ["PARAMEDIC", "DRIVER"],
            "channel": "SIMULATED",
            "message": "Despliegue inmediato sector norte.",
        },
    )
    elapsed = time.perf_counter() - start

    assert res.status_code == 201
    body = res.json()
    assert body["mission_id"] == 200
    assert body["total_notified"] == 3
    assert body["delivered_count"] == 3
    assert body["failed_count"] == 0
    assert len(body["results"]) == 3
    # 3 envíos de 0.05s ejecutados simultáneamente deben demorar menos que 0.15s secuencial
    assert elapsed < 0.14
    assert all("response_token" not in item for item in body["results"])
    assert len(provider.sent_payloads) == 3

    # Integración con T10.2 (Javier): un brigadista confirma usando el token enviado
    sent_first = next(p for p in provider.sent_payloads if p.responder_id == 1)
    confirm = client.patch(
        f"{BASE}/responders/1/notifications/{sent_first.notification_id}/response",
        json={"response": "CONFIRMED", "token": sent_first.response_token},
    )
    assert confirm.status_code == 200

    panel = client.get(f"{BASE}/missions/200/notifications")
    assert panel.status_code == 200
    statuses = {item["responder_id"]: item["status"] for item in panel.json()}
    assert statuses == {1: "CONFIRMED", 2: "PENDING", 3: "PENDING"}


def test_rechaza_brigadista_inexistente(setup_dispatch):
    client, _ = setup_dispatch
    res = client.post(f"{BASE}/missions/201/notifications", json={"responder_ids": [1, 999]})
    assert res.status_code == 404


def test_rechaza_brigadista_inactivo(setup_dispatch):
    client, _ = setup_dispatch
    res = client.post(f"{BASE}/missions/202/notifications", json={"responder_ids": [1, 4]})
    assert res.status_code == 422


def test_rechaza_brigadistas_duplicados(setup_dispatch):
    client, _ = setup_dispatch
    res = client.post(f"{BASE}/missions/203/notifications", json={"responder_ids": [1, 1]})
    assert res.status_code == 422


def test_rechaza_brigada_sin_competencias_requeridas(setup_dispatch):
    client, _ = setup_dispatch
    res = client.post(
        f"{BASE}/missions/204/notifications",
        json={"responder_ids": [1], "required_skills": ["PARAMEDIC", "DRIVER"]},
    )
    assert res.status_code == 422


def test_rechaza_notificacion_duplicada_misma_mision(setup_dispatch):
    client, _ = setup_dispatch
    first = client.post(f"{BASE}/missions/205/notifications", json={"responder_ids": [1, 2]})
    second = client.post(f"{BASE}/missions/205/notifications", json={"responder_ids": [2]})
    assert first.status_code == 201
    assert second.status_code == 409