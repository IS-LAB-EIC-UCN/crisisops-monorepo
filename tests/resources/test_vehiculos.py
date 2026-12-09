from datetime import date, timedelta

import pytest
from sqlalchemy import select

from crisisops.modules.resources.models import Resource, Vehiculo
from crisisops.modules.resources.repository import ResourcesRepository
from crisisops.modules.resources.service import ResourcesService

URL = "/api/v1/resources"

FICHA_VEHICULO = {
    "nombreRecurso": "Camioneta 4x4",
    "estadoRecurso": "DISPONIBLE",
    "peso": 2100,
    "tipoRecurso": "VEHICULO",
    "patente": "ABCD12",
    "capacidad": 5,
    "modelo": "Hilux",
    "tipoVehiculo": "Camioneta",
    "anio": 2020,
    "ubicacion": "Primera comisaria",
    "ultimaMantencion": "2026-09-01",
    "ancho": 1.9,
    "largo": 5.3,
    "altura": 1.8,
}

FICHA_IMPLEMENTO = {
    "nombreRecurso": "Motosierra",
    "estadoRecurso": "DISPONIBLE",
    "peso": 6.2,
    "tipoRecurso": "IMPLEMENTO",
    "tipoImplemento": "Herramienta de corte",
    "tipoUso": "Rescate",
    "estadoFisico": "BUENO",
}

CAMPOS_VEHICULO = [
    "patente", "capacidad", "modelo", "tipoVehiculo", "anio",
    "ubicacion", "ultimaMantencion", "ancho", "largo", "altura",
]

def test_registro_vehiculo_valido(client, db_session):
    # Responde 201 con la ficha del vehículo y queda guardado en ambas tablas

    response = client.post(URL, json=FICHA_VEHICULO)

    assert response.status_code == 201
    body = response.json()
    assert body["tipoRecurso"] == "VEHICULO"
    assert body["fechaIngreso"] == date.today().isoformat()
    for campo in CAMPOS_VEHICULO:
        assert body[campo] == FICHA_VEHICULO[campo], campo
    db_session.expire_all()
    recurso = db_session.get(Resource, body["idRecurso"])
    vehiculo = db_session.get(Vehiculo, body["idRecurso"])
    assert recurso is not None
    assert vehiculo is not None
    assert vehiculo.capacidad == FICHA_VEHICULO["capacidad"]

def test_vehiculo_sin_patente(client, db_session):
    # Responde 422 indicando que falta la patente y no guarda nada

    ficha_incompleta = {k: v for k, v in FICHA_VEHICULO.items() if k != "patente"}

    response = client.post(URL, json=ficha_incompleta)

    assert response.status_code == 422
    campos = [error["loc"][-1] for error in response.json()["detail"]]
    assert "patente" in campos
    assert db_session.scalars(select(Resource)).all() == []

def test_mantencion_futura(client, db_session):
    # Responde 422 si la última mantención es una fecha futura y no guarda nada

    manana = (date.today() + timedelta(days=1)).isoformat()

    response = client.post(URL, json={**FICHA_VEHICULO, "ultimaMantencion": manana})

    assert response.status_code == 422
    campos = [error["loc"][-1] for error in response.json()["detail"]]
    assert "ultimaMantencion" in campos
    assert db_session.scalars(select(Resource)).all() == []

def test_mantencion_de_hoy_es_valida(client):
    # Responde 201: una mantención hecha hoy no es futura

    hoy = date.today().isoformat()

    response = client.post(URL, json={**FICHA_VEHICULO, "ultimaMantencion": hoy})

    assert response.status_code == 201

def test_anio_del_proximo_anio_es_valido(client):
    # Responde 201: el modelo del próximo año ya se vende

    proximo = date.today().year + 1

    response = client.post(URL, json={**FICHA_VEHICULO, "anio": proximo})

    assert response.status_code == 201

def test_anio_futuro(client, db_session):
    # Responde 422 si el año es posterior al próximo y no guarda nada

    en_dos_anios = date.today().year + 2

    response = client.post(URL, json={**FICHA_VEHICULO, "anio": en_dos_anios})

    assert response.status_code == 422
    campos = [error["loc"][-1] for error in response.json()["detail"]]
    assert "anio" in campos
    assert db_session.scalars(select(Resource)).all() == []

def test_patente_duplicada(client, db_session):
    # Responde 409 si la patente ya existe, aunque venga con guiones, espacios o minúsculas

    primero = client.post(URL, json=FICHA_VEHICULO)
    otra_ficha = {**FICHA_VEHICULO, "nombreRecurso": "Camioneta 2", "patente": " ab-cd 12 "}

    response = client.post(URL, json=otra_ficha)

    assert primero.status_code == 201
    assert response.status_code == 409
    assert "ABCD12" in response.json()["detail"]
    assert len(db_session.scalars(select(Vehiculo)).all()) == 1

def test_patente_se_guarda_normalizada(client, db_session):
    # La patente se guarda en mayúsculas y sin guiones, puntos ni espacios

    response = client.post(URL, json={**FICHA_VEHICULO, "patente": "ab-cd.12"})

    assert response.status_code == 201
    assert response.json()["patente"] == "ABCD12"
    db_session.expire_all()
    assert db_session.get(Vehiculo, response.json()["idRecurso"]).patente == "ABCD12"

def test_patente_sin_letras_ni_numeros(client, db_session):
    # Una patente hecha solo de separadores es inválida: 422 y no se guarda nada

    response = client.post(URL, json={**FICHA_VEHICULO, "patente": "- . -"})

    assert response.status_code == 422
    assert db_session.scalars(select(Resource)).all() == []

def test_patente_duplicada_detectada_por_la_bd(client, db_session, monkeypatch):
    # Si la revisión previa no ve el duplicado (dos registros a la vez), la restricción
    # única de la base lo rechaza y la API responde 409 sin dejar datos a medias

    client.post(URL, json=FICHA_VEHICULO)
    monkeypatch.setattr(ResourcesRepository, "existe_patente", lambda self, patente: False)

    response = client.post(URL, json={**FICHA_VEHICULO, "nombreRecurso": "Camioneta 2"})

    assert response.status_code == 409
    assert len(db_session.scalars(select(Vehiculo)).all()) == 1
    assert len(db_session.scalars(select(Resource)).all()) == 1

def test_vehiculo_estado_inicial_desplegado(client, db_session):
    # Responde 400 y no guarda un vehículo nuevo que viene como desplegado

    response = client.post(URL, json={**FICHA_VEHICULO, "estadoRecurso": "DEPLOYED"})

    assert response.status_code == 400
    assert db_session.scalars(select(Vehiculo)).all() == []

@pytest.mark.parametrize("campo", [c for c in CAMPOS_VEHICULO if c != "patente"])
def test_vehiculo_ficha_incompleta(client, db_session, campo):
    # Cada dato de la ficha del vehículo es obligatorio: si falta uno, 422 y no se guarda nada

    ficha_incompleta = {k: v for k, v in FICHA_VEHICULO.items() if k != campo}

    response = client.post(URL, json=ficha_incompleta)

    assert response.status_code == 422
    campos = [error["loc"][-1] for error in response.json()["detail"]]
    assert campo in campos
    assert db_session.scalars(select(Resource)).all() == []

@pytest.mark.parametrize("campo", ["nombreRecurso", "modelo"])
def test_texto_solo_con_espacios(client, db_session, campo):
    # Un texto obligatorio con solo espacios cuenta como vacío: 422 y no se guarda nada

    response = client.post(URL, json={**FICHA_VEHICULO, campo: "   "})

    assert response.status_code == 422
    assert db_session.scalars(select(Resource)).all() == []

def test_tipo_recurso_desconocido(client, db_session):
    # Responde 422 si tipoRecurso no es IMPLEMENTO ni VEHICULO

    response = client.post(URL, json={**FICHA_VEHICULO, "tipoRecurso": "BARCO"})

    assert response.status_code == 422
    assert db_session.scalars(select(Resource)).all() == []

def test_numero_fuera_del_rango_de_la_bd(client, db_session):
    # Un número que no cabe en la columna responde 422 y no un error interno

    response = client.post(URL, json={**FICHA_VEHICULO, "capacidad": 10**12})

    assert response.status_code == 422
    assert db_session.scalars(select(Resource)).all() == []

def test_listado_para_operaciones_entrega_ids(client, db_session):
    # Operaciones (Grupo D) usa listar_recursos_disponibles y el .id de cada recurso

    vehiculo = client.post(URL, json=FICHA_VEHICULO).json()
    client.post(URL, json=FICHA_IMPLEMENTO)
    service = ResourcesService(ResourcesRepository(db_session))

    recursos = service.listar_recursos_disponibles(tipo="VEHICULO")

    assert [recurso.id for recurso in recursos] == [vehiculo["idRecurso"]]
