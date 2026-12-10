from datetime import date

import pytest

from crisisops.modules.resources.models import Resource, Vehiculo, implementos
from crisisops.modules.resources.repository import ResourcesRepository
from crisisops.modules.resources.service import ResourcesService

URL = "/api/v1/resources"


def _crear_vehiculo(
    db_session,
    *,
    nombre: str,
    estado: str = "DISPONIBLE",
    patente: str = "ABCD-12",
    capacidad: int = 5,
    modelo: str = "Hilux 4x4",
    tipo_vehiculo: str = "Camioneta",
) -> int:
    recurso = Resource(
        name=nombre,
        fecha_ingreso=date(2026, 10, 15),
        estado_recurso=estado,
        peso=2100.0,
    )
    db_session.add(recurso)
    db_session.flush()

    vehiculo = Vehiculo(
        id_recursos=recurso.id,
        patente=patente,
        capacidad=capacidad,
        modelo=modelo,
        tipo_vehiculo=tipo_vehiculo,
        año=2024,
        ubicacion="Base La Serena",
        ultima_mantencion=date(2026, 10, 1),
        ancho=1.85,
        largo=5.32,
        altura=1.81,
    )
    db_session.add(vehiculo)
    db_session.commit()
    return recurso.id


def _crear_implemento(
    db_session,
    *,
    nombre: str = "Extintor 6 kg",
    estado: str = "DISPONIBLE",
) -> int:
    recurso = Resource(
        name=nombre,
        fecha_ingreso=date(2026, 10, 15),
        estado_recurso=estado,
        peso=9.5,
    )
    db_session.add(recurso)
    db_session.flush()

    implemento = implementos(
        id_recursos=recurso.id,
        tipo_implemento="Extintor de incendio",
        año=2026,
        tipo_uso="Seguridad",
        estado_fisico="BUENO",
    )
    db_session.add(implemento)
    db_session.commit()
    return recurso.id


def test_disponibles_marca_vehiculos_con_su_tipo_y_excluye_no_disponibles(client, db_session):
    id_vehiculo = _crear_vehiculo(db_session, nombre="Ambulancia 01", patente="AMBU-01")
    _crear_vehiculo(
        db_session,
        nombre="Camión en taller",
        estado="EN MANTENIMIENTO",
        patente="MANT-02",
    )
    _crear_vehiculo(
        db_session,
        nombre="Camioneta reservada",
        estado="RESERVED",
        patente="RESV-03",
    )
    id_implemento = _crear_implemento(db_session, nombre="Motosierra")

    response = client.get(f"{URL}/disponibles")

    assert response.status_code == 200
    body = {item["idRecurso"]: item for item in response.json()}
    assert set(body.keys()) == {id_vehiculo, id_implemento}
    assert body[id_vehiculo]["tipoRecurso"] == "VEHICULO"
    assert body[id_vehiculo]["patente"] == "AMBU-01"
    assert body[id_vehiculo]["capacidad"] == 5
    assert body[id_implemento]["tipoRecurso"] == "IMPLEMENTO"
    assert body[id_implemento]["tipoImplemento"] == "Extintor de incendio"


def test_filtrar_por_tipo_vehiculo(client, db_session):
    id_vehiculo = _crear_vehiculo(db_session, nombre="Camión Aljibe", patente="ALJI-10")
    _crear_implemento(db_session, nombre="Hacha")

    response = client.get(f"{URL}/disponibles", params={"tipo": "VEHICULO"})

    assert response.status_code == 200
    body = response.json()
    assert len(body) == 1
    assert body[0]["idRecurso"] == id_vehiculo
    assert body[0]["tipoRecurso"] == "VEHICULO"
    assert body[0]["patente"] == "ALJI-10"


def test_filtrar_por_tipo_implemento(client, db_session):
    _crear_vehiculo(db_session, nombre="Camión Aljibe", patente="ALJI-10")
    id_implemento = _crear_implemento(db_session, nombre="Hacha")

    response = client.get(f"{URL}/disponibles", params={"tipo": "IMPLEMENTO"})

    assert response.status_code == 200
    body = response.json()
    assert len(body) == 1
    assert body[0]["idRecurso"] == id_implemento
    assert body[0]["tipoRecurso"] == "IMPLEMENTO"


def test_filtrar_por_capacidad_minima(client, db_session):
    id_cap_5 = _crear_vehiculo(db_session, nombre="Camioneta 5p", patente="CAP5-01", capacidad=5)
    id_cap_8 = _crear_vehiculo(db_session, nombre="Furgón 8p", patente="CAP8-02", capacidad=8)
    _crear_vehiculo(db_session, nombre="Camioneta 3p", patente="CAP3-03", capacidad=3)
    _crear_implemento(db_session, nombre="Generador")

    response = client.get(f"{URL}/disponibles", params={"capacidad": 5})

    assert response.status_code == 200
    ids = {item["idRecurso"] for item in response.json()}
    assert ids == {id_cap_5, id_cap_8}


def test_filtrar_por_tipo_vehiculo_y_capacidad_juntos(client, db_session):
    id_apto = _crear_vehiculo(db_session, nombre="Furgón Rescate", patente="RESC-05", capacidad=6)
    _crear_vehiculo(db_session, nombre="Pickup 3p", patente="PICK-03", capacidad=3)
    _crear_vehiculo(
        db_session,
        nombre="Bus en mantenimiento",
        estado="EN MANTENIMIENTO",
        patente="BUSM-20",
        capacidad=20,
    )
    _crear_implemento(db_session, nombre="Botiquín")

    response = client.get(f"{URL}/disponibles", params={"tipo": "VEHICULO", "capacidad": 5})

    assert response.status_code == 200
    body = response.json()
    assert [item["idRecurso"] for item in body] == [id_apto]
    assert body[0]["tipoRecurso"] == "VEHICULO"
    assert body[0]["capacidad"] == 6


def test_filtro_sin_coincidencias_retorna_lista_vacia(client, db_session):
    _crear_vehiculo(db_session, nombre="Pickup 3p", patente="PICK-03", capacidad=3)
    _crear_implemento(db_session, nombre="Linterna")

    sin_capacidad = client.get(f"{URL}/disponibles", params={"tipo": "VEHICULO", "capacidad": 10})
    implemento_con_capacidad = client.get(
        f"{URL}/disponibles", params={"tipo": "IMPLEMENTO", "capacidad": 5}
    )

    assert sin_capacidad.status_code == 200
    assert sin_capacidad.json() == []
    assert implemento_con_capacidad.status_code == 200
    assert implemento_con_capacidad.json() == []


@pytest.mark.parametrize("tipo_invalido", ["AVION", "DRON", "inexistente", ""])
def test_filtrar_por_tipo_invalido_retorna_422(client, tipo_invalido):
    response = client.get(f"{URL}/disponibles", params={"tipo": tipo_invalido})

    assert response.status_code == 422


@pytest.mark.parametrize("capacidad_invalida", [0, -1])
def test_filtrar_por_capacidad_invalida_retorna_422(client, capacidad_invalida):
    response = client.get(f"{URL}/disponibles", params={"capacidad": capacidad_invalida})

    assert response.status_code == 422


def test_consulta_ficha_completa_vehiculo_por_id(client, db_session):
    id_vehiculo = _crear_vehiculo(
        db_session,
        nombre="Carro Bomba B1",
        patente="BOMB-01",
        capacidad=7,
        modelo="Mercedes Atego",
        tipo_vehiculo="Carro Bomba",
    )

    response = client.get(f"{URL}/{id_vehiculo}")

    assert response.status_code == 200
    body = response.json()
    assert body["idRecurso"] == id_vehiculo
    assert body["tipoRecurso"] == "VEHICULO"
    assert body["patente"] == "BOMB-01"
    assert body["capacidad"] == 7
    assert body["modelo"] == "Mercedes Atego"
    assert body["tipoVehiculo"] == "Carro Bomba"
    assert body["ubicacion"] == "Base La Serena"
    assert body["anio"] == 2024


def test_servicio_mantiene_atributo_id_para_integracion_externa(db_session):
    id_vehiculo = _crear_vehiculo(db_session, nombre="Camión Aljibe", patente="ALJI-99")
    service = ResourcesService(ResourcesRepository(db_session))

    disponibles = service.listar_recursos_disponibles(tipo="VEHICULO")

    assert [recurso.id for recurso in disponibles] == [id_vehiculo]
