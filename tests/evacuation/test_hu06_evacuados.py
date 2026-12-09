
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from crisisops.core.database import Base, get_db
from crisisops.main import app
from crisisops.modules.evacuation.models import (
    EvacueeRecord,
    FamilyGroup,
)


@pytest.fixture()
def db_session():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    Base.metadata.create_all(
        bind=engine,
        tables=[
            FamilyGroup.__table__,
            EvacueeRecord.__table__,
        ],
    )

    session = sessionmaker(
        bind=engine,
        expire_on_commit=False,
    )()

    yield session

    session.close()
    Base.metadata.drop_all(
        bind=engine,
        tables=[
            EvacueeRecord.__table__,
            FamilyGroup.__table__,
        ],
    )
    engine.dispose()


@pytest.fixture()
def client(db_session):
    app.dependency_overrides[get_db] = lambda: db_session

    with TestClient(app) as test_client:
        yield test_client

    app.dependency_overrides.clear()


def test_registrar_grupo_familiar(client):
    response = client.post(
        "/api/v1/evacuation/family-groups",
        json={"family_group_code": "FAM-001"},
    )

    assert response.status_code == 201
    assert response.json()["family_group_code"] == "FAM-001"


def test_rechazar_grupo_familiar_duplicado(client):
    datos = {"family_group_code": "FAM-001"}

    primera = client.post(
        "/api/v1/evacuation/family-groups",
        json=datos,
    )
    segunda = client.post(
        "/api/v1/evacuation/family-groups",
        json=datos,
    )

    assert primera.status_code == 201
    assert segunda.status_code == 409


def test_registrar_evacuado_sin_grupo(client):
    response = client.post(
        "/api/v1/evacuation/evacuees",
        json={"evacuee_code": "EVA-001"},
    )

    assert response.status_code == 201
    assert response.json()["evacuee_code"] == "EVA-001"
    assert response.json()["family_group_id"] is None


def test_rechazar_evacuado_duplicado(client):
    datos = {"evacuee_code": "EVA-001"}

    primera = client.post(
        "/api/v1/evacuation/evacuees",
        json=datos,
    )
    segunda = client.post(
        "/api/v1/evacuation/evacuees",
        json=datos,
    )

    assert primera.status_code == 201
    assert segunda.status_code == 409


def test_registrar_evacuado_con_grupo_existente(client):
    grupo = client.post(
        "/api/v1/evacuation/family-groups",
        json={"family_group_code": "FAM-001"},
    ).json()

    response = client.post(
        "/api/v1/evacuation/evacuees",
        json={
            "evacuee_code": "EVA-001",
            "family_group_id": grupo["id"],
        },
    )

    assert response.status_code == 201
    assert response.json()["family_group_id"] == grupo["id"]


def test_rechazar_evacuado_con_grupo_inexistente(client):
    response = client.post(
        "/api/v1/evacuation/evacuees",
        json={
            "evacuee_code": "EVA-001",
            "family_group_id": 999,
        },
    )

    assert response.status_code == 404


def test_asignar_evacuado_a_grupo(client):
    grupo = client.post(
        "/api/v1/evacuation/family-groups",
        json={"family_group_code": "FAM-001"},
    ).json()

    client.post(
        "/api/v1/evacuation/evacuees",
        json={"evacuee_code": "EVA-001"},
    )

    response = client.patch(
        "/api/v1/evacuation/evacuees/EVA-001/family-group",
        json={"family_group_id": grupo["id"]},
    )

    assert response.status_code == 200
    assert response.json()["family_group_id"] == grupo["id"]


def test_rechazar_asignacion_a_otro_grupo(client):
    primer_grupo = client.post(
        "/api/v1/evacuation/family-groups",
        json={"family_group_code": "FAM-001"},
    ).json()

    segundo_grupo = client.post(
        "/api/v1/evacuation/family-groups",
        json={"family_group_code": "FAM-002"},
    ).json()

    client.post(
        "/api/v1/evacuation/evacuees",
        json={
            "evacuee_code": "EVA-001",
            "family_group_id": primer_grupo["id"],
        },
    )

    response = client.patch(
        "/api/v1/evacuation/evacuees/EVA-001/family-group",
        json={"family_group_id": segundo_grupo["id"]},
    )

    assert response.status_code == 409


def test_asignacion_repetida_al_mismo_grupo(client):
    grupo = client.post(
        "/api/v1/evacuation/family-groups",
        json={"family_group_code": "FAM-001"},
    ).json()

    client.post(
        "/api/v1/evacuation/evacuees",
        json={"evacuee_code": "EVA-001"},
    )

    primera = client.patch(
        "/api/v1/evacuation/evacuees/EVA-001/family-group",
        json={"family_group_id": grupo["id"]},
    )

    segunda = client.patch(
        "/api/v1/evacuation/evacuees/EVA-001/family-group",
        json={"family_group_id": grupo["id"]},
    )

    assert primera.status_code == 200
    assert segunda.status_code == 200
