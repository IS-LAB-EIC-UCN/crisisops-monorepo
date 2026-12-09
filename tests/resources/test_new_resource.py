from datetime import date

import pytest
from sqlalchemy import select

from crisisops.modules.resources.models import Resource, implementos

URL = "/api/v1/resources"

FICHA = {
    "nombreRecurso": "Extintor de incendio 6 kg",
    "estadoRecurso": "DISPONIBLE",
    "peso": 9.5,
    "tipoRecurso": "IMPLEMENTO",
    "tipoImplemento": "Extintor de incendio",
    "tipoUso": "Seguridad",
    "estadoFisico": "BUENO",
}

def test_registro_valido(client, db_session):
    # Responde 201 y queda guardado

    response = client.post(URL, json=FICHA)

    assert response.status_code == 201
    body = response.json()
    assert body["idRecurso"] is not None
    assert body["estadoRecurso"] == "DISPONIBLE"
    assert body["tipoRecurso"] == "IMPLEMENTO"
    assert body["fechaIngreso"] == date.today().isoformat()
    assert body["anio"] == date.today().year
    db_session.expire_all()
    recurso = db_session.get(Resource, body["idRecurso"])
    implemento = db_session.get(implementos, body["idRecurso"])
    assert recurso is not None
    assert recurso.estado_recurso == "DISPONIBLE"
    assert implemento is not None
    assert implemento.tipo_uso == "Seguridad"

def test_ficha_incompleta(client, db_session):
    # Responde 422 y no guarda

    ficha_incompleta = {k: v for k, v in FICHA.items() if k != "tipoUso"}

    response = client.post(URL, json=ficha_incompleta)

    assert response.status_code == 422
    assert db_session.scalars(select(Resource)).all() == []

def test_en_mantenimiento_no_aparece(client):
    # Responde 200 y solo muestra los recursos DISPONIBLE

    disponible = client.post(URL, json=FICHA).json()
    client.post(
        URL, json={**FICHA, "nombreRecurso": "Hacha", "estadoRecurso": "EN MANTENIMIENTO"}
    )

    response = client.get(f"{URL}/disponibles")

    assert response.status_code == 200
    ids = [recurso["idRecurso"] for recurso in response.json()]
    assert ids == [disponible["idRecurso"]]

def test_recurso_registrado_inmediato(client):
    # Responde 200 y muestra el recurso registrado

    registrado = client.post(URL, json=FICHA).json()

    response = client.get(f"{URL}/disponibles")

    assert response.status_code == 200
    listado = {recurso["idRecurso"]: recurso for recurso in response.json()}
    assert registrado["idRecurso"] in listado
    assert listado[registrado["idRecurso"]]["nombreRecurso"] == FICHA["nombreRecurso"]
    assert listado[registrado["idRecurso"]]["estadoRecurso"] == "DISPONIBLE"

def test_recurso_inexistente(client):
    # Responde 404 e indica que el id no existe

    response = client.get(f"{URL}/999")

    assert response.status_code == 404
    assert "999" in response.json()["detail"]

def test_consulta_ficha_id(client):
    # Responde 200 con los datos de un implemento

    registrado = client.post(URL, json=FICHA).json()

    response = client.get(f"{URL}/{registrado['idRecurso']}")

    assert response.status_code == 200
    body = response.json()
    assert body["tipoRecurso"] == "IMPLEMENTO"
    assert body["tipoImplemento"] == FICHA["tipoImplemento"]
    assert body["tipoUso"] == FICHA["tipoUso"]
    assert body["estadoFisico"] == FICHA["estadoFisico"]
    assert body["anio"] == registrado["anio"]

@pytest.mark.parametrize("estado", ["RESERVED", "DEPLOYED"])
def test_estado_inicial_no_permitido(client, db_session, estado):
    # Responde 400 y no guarda: un recurso nuevo no puede venir reservado ni desplegado

    response = client.post(URL, json={**FICHA, "estadoRecurso": estado})

    assert response.status_code == 400
    assert estado in response.json()["detail"]
    assert db_session.scalars(select(Resource)).all() == []

@pytest.mark.parametrize("estado", ["EN MANTENIMIENTO", "OUT_OF_SERVICE"])
def test_estado_inicial_permitido(client, estado):
    # Responde 201: además de DISPONIBLE se puede registrar en mantenimiento o fuera de servicio

    response = client.post(URL, json={**FICHA, "estadoRecurso": estado})

    assert response.status_code == 201
    assert response.json()["estadoRecurso"] == estado

def test_id_fuera_de_rango(client):
    # Un id que no cabe en la base responde 422 en vez de un error interno

    response = client.get(f"{URL}/100000000000000000000")

    assert response.status_code == 422
