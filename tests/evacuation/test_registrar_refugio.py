import pytest

from crisisops.modules.evacuation.models import Shelter


def url_registro() -> str:
    return "/api/v1/evacuation/shelters"


def test_registrar_refugio_correctamente(client, db_session):
    datos = {
        "name": "Refugio Norte",
        "location": "Coquimbo",
        "capacity": 100,
    }

    response = client.post(url_registro(), json=datos)

    assert response.status_code == 201

    body = response.json()
    assert body["name"] == "Refugio Norte"
    assert body["location"] == "Coquimbo"
    assert body["capacity"] == 100
    assert body["current_occupancy"] == 0
    assert body["status"] == "PLANNED"

    refugio = db_session.query(Shelter).filter_by(name="Refugio Norte").one()
    assert refugio.current_occupancy == 0
    assert refugio.status == "PLANNED"


@pytest.mark.parametrize(
    "datos",
    [
        {"name": "", "location": "Coquimbo", "capacity": 100},
        {"name": "Refugio Norte", "location": "", "capacity": 100},
        {"name": "Refugio Norte", "location": "Coquimbo", "capacity": 0},
        {"name": "Refugio Norte", "location": "Coquimbo", "capacity": -5},
        {"location": "Coquimbo", "capacity": 100},
        {"name": "Refugio Norte", "capacity": 100},
    ],
)
def test_rechazar_datos_invalidos(client, db_session, datos):
    cantidad_antes = db_session.query(Shelter).count()

    response = client.post(url_registro(), json=datos)

    assert response.status_code == 422
    assert db_session.query(Shelter).count() == cantidad_antes

def url_capacidad(refugio_id: int) -> str:
    return f"/api/v1/evacuation/shelters/{refugio_id}/capacity"


def test_actualizar_capacidad_correctamente(client, db_session, crear_refugio):
    refugio = crear_refugio(capacidad=10, ocupacion=5, estado="OPEN")

    response = client.patch(
        url_capacidad(refugio.id),
        json={"capacity": 20},
    )

    assert response.status_code == 200
    assert response.json()["capacity"] == 20
    assert response.json()["current_occupancy"] == 5

    db_session.refresh(refugio)
    assert refugio.capacity == 20


def test_rechazar_capacidad_inferior_a_ocupacion(client, db_session, crear_refugio):
    refugio = crear_refugio(capacidad=10, ocupacion=5, estado="OPEN")

    response = client.patch(
        url_capacidad(refugio.id),
        json={"capacity": 4},
    )

    assert response.status_code == 409

    db_session.refresh(refugio)
    assert refugio.capacity == 10
    assert refugio.current_occupancy == 5


def test_rechazar_capacidad_cero(client, db_session, crear_refugio):
    refugio = crear_refugio(capacidad=10, ocupacion=5, estado="OPEN")

    response = client.patch(
        url_capacidad(refugio.id),
        json={"capacity": 0},
    )

    assert response.status_code == 422

    db_session.refresh(refugio)
    assert refugio.capacity == 10

def test_actualizar_capacidad_refugio_inexistente(client):
    response = client.patch(
        url_capacidad(999),
        json={"capacity": 20},
    )

    assert response.status_code == 404
    assert "999" in response.json()["detail"]


def test_cambio_de_capacidad_queda_en_la_auditoria(client, crear_refugio):
    refugio = crear_refugio(capacidad=10, ocupacion=4)

    cambio = client.patch(
        f"/api/v1/evacuation/shelters/{refugio.id}/capacity", json={"capacity": 20}
    )
    rechazado = client.patch(
        f"/api/v1/evacuation/shelters/{refugio.id}/capacity", json={"capacity": 2}
    )
    historial = client.get(f"/api/v1/evacuation/audit/shelter/{refugio.id}")

    assert cambio.status_code == 200
    assert rechazado.status_code == 409
    eventos = historial.json()
    assert [evento["event_type"] for evento in eventos] == ["CAPACITY_CHANGED"]
    assert eventos[0]["previous_value"] == 10
    assert eventos[0]["new_value"] == 20


def test_registrar_refugio_queda_en_la_auditoria(client):
    creado = client.post(
        "/api/v1/evacuation/shelters",
        json={"name": "Refugio Norte", "location": "Coquimbo", "capacity": 15},
    )
    historial = client.get(f"/api/v1/evacuation/audit/shelter/{creado.json()['id']}")

    assert creado.status_code == 201
    assert [evento["event_type"] for evento in historial.json()] == ["SHELTER_CREATED"]
