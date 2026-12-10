"""Pruebas para impedir admisiones cuando un refugio no tiene capacidad."""

import pytest

from crisisops.modules.evacuation.models import Shelter, ShelterAdmission


@pytest.fixture(autouse=True)
def evacuado_registrado(crear_evacuado):
    return crear_evacuado("CIV-001")


def url(refugio_id: int) -> str:
    return f"/api/v1/evacuation/shelters/{refugio_id}/admissions"


def recargar(db_session, refugio: Shelter):
    db_session.expire_all()
    return db_session.get(Shelter, refugio.id)


def test_admision_actualiza_la_ocupacion(client, db_session, crear_refugio):
    refugio = crear_refugio(capacidad=5, ocupacion=2)

    response = client.post(
        url(refugio.id),
        json={"evacuee_code": "CIV-001", "people_count": 2},
    )

    assert response.status_code == 201
    assert response.json()["people_count"] == 2
    refugio = recargar(db_session, refugio)
    assert refugio.current_occupancy == 4
    assert refugio.status == "OPEN"


def test_admision_llena_el_refugio(client, db_session, crear_refugio):
    refugio = crear_refugio(capacidad=5, ocupacion=3)

    response = client.post(
        url(refugio.id),
        json={"evacuee_code": "CIV-001", "people_count": 2},
    )

    assert response.status_code == 201
    refugio = recargar(db_session, refugio)
    assert refugio.current_occupancy == 5
    assert refugio.status == "FULL"


def test_no_permite_superar_capacidad(client, db_session, crear_refugio):
    refugio = crear_refugio(capacidad=3, ocupacion=2)

    response = client.post(
        url(refugio.id),
        json={"evacuee_code": "CIV-001", "people_count": 2},
    )

    assert response.status_code == 409
    assert "cupos" in response.json()["detail"].lower()
    refugio = recargar(db_session, refugio)
    assert refugio.current_occupancy == 2
    assert db_session.query(ShelterAdmission).count() == 0


def test_refugio_inexistente_responde_404(client):
    response = client.post(
        url(999),
        json={"evacuee_code": "CIV-001", "people_count": 1},
    )

    assert response.status_code == 404


def test_datos_de_admision_invalidos_responden_422(client, crear_refugio):
    refugio = crear_refugio()

    sin_codigo = client.post(url(refugio.id), json={"people_count": 1})
    personas_invalidas = client.post(
        url(refugio.id),
        json={"evacuee_code": "CIV-001", "people_count": 0},
    )

    assert sin_codigo.status_code == 422
    assert personas_invalidas.status_code == 422


def test_evacuado_no_registrado_responde_404(client, db_session, crear_refugio):
    refugio = crear_refugio(capacidad=5, ocupacion=1)

    response = client.post(
        url(refugio.id),
        json={"evacuee_code": "CIV-999", "people_count": 1},
    )

    assert response.status_code == 404
    assert "no está registrado" in response.json()["detail"]
    refugio = recargar(db_session, refugio)
    assert refugio.current_occupancy == 1
    assert db_session.query(ShelterAdmission).count() == 0


def test_evacuado_con_admision_activa_responde_409(client, db_session, crear_refugio):
    primer_refugio = crear_refugio(capacidad=5)
    segundo_refugio = crear_refugio(capacidad=5)
    datos = {"evacuee_code": "CIV-001", "people_count": 2}

    primera = client.post(url(primer_refugio.id), json=datos)
    segunda = client.post(url(segundo_refugio.id), json=datos)

    assert primera.status_code == 201
    assert segunda.status_code == 409
    assert "admisión activa" in segunda.json()["detail"]
    segundo_refugio = recargar(db_session, segundo_refugio)
    assert segundo_refugio.current_occupancy == 0
    assert db_session.query(ShelterAdmission).count() == 1


def test_evacuado_puede_volver_a_ingresar_despues_de_salir(client, db_session, crear_refugio):
    refugio = crear_refugio(capacidad=5)
    datos = {"evacuee_code": "CIV-001", "people_count": 1}

    primera = client.post(url(refugio.id), json=datos)
    salida = client.post(
        f"/api/v1/evacuation/shelters/{refugio.id}/departures",
        json={"admission_id": primera.json()["id"]},
    )
    segunda = client.post(url(refugio.id), json=datos)

    assert salida.status_code == 200
    assert segunda.status_code == 201
    refugio = recargar(db_session, refugio)
    assert refugio.current_occupancy == 1
