from datetime import date

import pytest
from fastapi import HTTPException

from crisisops.modules.resources.models import Resource, Vehiculo, implementos
from crisisops.modules.resources.repository import ResourcesRepository
from crisisops.modules.resources.service import ResourcesService

URL = "/api/v1/resources"


def _crear_vehiculo(
    db_session,
    *,
    nombre: str,
    estado: str,
    patente: str,
    capacidad: int = 5,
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
        modelo="Hilux 4x4",
        tipo_vehiculo="Camioneta",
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
    nombre: str,
    estado: str,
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


def test_filtrar_por_estado_desplegado_devuelve_ficha_completa(client, db_session):
    id_vehiculo = _crear_vehiculo(
        db_session,
        nombre="Ambulancia Desplegada",
        estado="DEPLOYED",
        patente="DESP01",
        capacidad=4,
    )
    id_implemento = _crear_implemento(
        db_session,
        nombre="Generador Desplegado",
        estado="DEPLOYED",
    )
    _crear_vehiculo(
        db_session,
        nombre="Camioneta Disponible",
        estado="DISPONIBLE",
        patente="DISP02",
    )
    _crear_implemento(
        db_session,
        nombre="Motosierra Reservada",
        estado="RESERVED",
    )
    _crear_vehiculo(
        db_session,
        nombre="Camión en Taller",
        estado="EN MANTENIMIENTO",
        patente="MANT03",
    )

    response = client.get(URL, params={"estado": "DEPLOYED"})

    assert response.status_code == 200
    body = {item["idRecurso"]: item for item in response.json()}
    assert set(body.keys()) == {id_vehiculo, id_implemento}
    assert body[id_vehiculo]["tipoRecurso"] == "VEHICULO"
    assert body[id_vehiculo]["estadoRecurso"] == "DEPLOYED"
    assert body[id_vehiculo]["patente"] == "DESP01"
    assert body[id_vehiculo]["capacidad"] == 4
    assert body[id_vehiculo]["ubicacion"] == "Base La Serena"
    assert body[id_implemento]["tipoRecurso"] == "IMPLEMENTO"
    assert body[id_implemento]["estadoRecurso"] == "DEPLOYED"
    assert body[id_implemento]["tipoImplemento"] == "Extintor de incendio"
    assert body[id_implemento]["estadoFisico"] == "BUENO"


def test_sin_recursos_desplegados_retorna_lista_vacia(client, db_session):
    _crear_vehiculo(
        db_session,
        nombre="Camioneta Disponible",
        estado="DISPONIBLE",
        patente="DISP01",
    )
    _crear_implemento(db_session, nombre="Botiquín", estado="RESERVED")

    response = client.get(URL, params={"estado": "DEPLOYED"})

    assert response.status_code == 200
    assert response.json() == []


def test_sin_filtro_retorna_todos_los_estados(client, db_session):
    id_vehiculo = _crear_vehiculo(
        db_session,
        nombre="Carro Bomba",
        estado="DEPLOYED",
        patente="BOMB01",
    )
    id_implemento = _crear_implemento(
        db_session,
        nombre="Linterna",
        estado="EN MANTENIMIENTO",
    )

    response = client.get(URL)

    assert response.status_code == 200
    ids = {item["idRecurso"] for item in response.json()}
    assert ids == {id_vehiculo, id_implemento}


@pytest.mark.parametrize("estado_invalido", ["INEXISTENTE", "EN_CAMINO", "desplegado", ""])
def test_estado_invalido_retorna_422(client, estado_invalido):
    response = client.get(URL, params={"estado": estado_invalido})

    assert response.status_code == 422


def test_servicio_rechaza_estado_invalido_con_422(db_session):
    service = ResourcesService(ResourcesRepository(db_session))

    with pytest.raises(HTTPException) as exc_info:
        service.listar_recursos(estado="NO_EXISTE")

    assert exc_info.value.status_code == 422
