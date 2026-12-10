from datetime import UTC, datetime

import pytest
from sqlalchemy import delete, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from crisisops.modules.resources.exceptions import RecursoNoEncontrado, TransicionNoPermitida
from crisisops.modules.resources.models import Resource, historial_mantenimiento, implementos
from crisisops.modules.resources.repository import ResourcesRepository
from crisisops.modules.resources.schemas import ResourceStatus
from crisisops.modules.resources.service import TRANSICIONES, ResourcesService

URL = "/api/v1/resources"

FICHA = {
    "nombreRecurso": "Motobomba portátil",
    "estadoRecurso": "DISPONIBLE",
    "peso": 25.0,
    "tipoRecurso": "IMPLEMENTO",
    "tipoImplemento": "Bomba de agua",
    "tipoUso": "Inundaciones",
    "estadoFisico": "BUENO",
}

# Cambios permitidos según las HU, escritos aparte de TRANSICIONES para compararlos
PERMITIDAS = {
    ("DISPONIBLE", "reservar"): "RESERVED",
    ("RESERVED", "desplegar"): "DEPLOYED",
    ("DEPLOYED", "deshacer el despliegue"): "RESERVED",
    ("RESERVED", "liberar"): "DISPONIBLE",
    ("DEPLOYED", "liberar"): "DISPONIBLE",
    ("RESERVED", "liberar a mantenimiento"): "EN MANTENIMIENTO",
    ("DEPLOYED", "liberar a mantenimiento"): "EN MANTENIMIENTO",
    ("DISPONIBLE", "enviar a mantenimiento"): "EN MANTENIMIENTO",
    ("EN MANTENIMIENTO", "retornar a servicio"): "DISPONIBLE",
}

def registrar(client, estado="DISPONIBLE"):
    response = client.post(URL, json={**FICHA, "estadoRecurso": estado})
    assert response.status_code == 201
    return response.json()["idRecurso"]

def poner_estado(db_session, id_recurso, estado):
    # Todavía no hay endpoint de reserva (HU-02): el estado de partida se deja en la base
    db_session.execute(
        update(Resource).where(Resource.id == id_recurso).values(estado_recurso=estado)
    )
    db_session.commit()

def estado_en_bd(db_session, id_recurso):
    # El rollback descarta lo que no se confirmó: solo se lee lo que quedó guardado
    db_session.rollback()
    return db_session.get(Resource, id_recurso).estado_recurso

def test_desplegar_reservado(client, db_session):
    # Responde 200 con el estado anterior y el nuevo, y el recurso queda desplegado

    id_recurso = registrar(client)
    poner_estado(db_session, id_recurso, "RESERVED")

    response = client.post(f"{URL}/{id_recurso}/desplegar")

    assert response.status_code == 200
    assert response.json() == {
        "idRecurso": id_recurso,
        "nombreRecurso": FICHA["nombreRecurso"],
        "estadoAnterior": "RESERVED",
        "estadoActual": "DEPLOYED",
    }
    assert estado_en_bd(db_session, id_recurso) == "DEPLOYED"
    assert client.get(f"{URL}/{id_recurso}").json()["estadoRecurso"] == "DEPLOYED"

def test_desplegar_no_cambia_otros_recursos(client, db_session):
    # Solo se despliega el recurso pedido; otro recurso reservado sigue igual

    id_recurso = registrar(client)
    otro = registrar(client)
    poner_estado(db_session, id_recurso, "RESERVED")
    poner_estado(db_session, otro, "RESERVED")

    response = client.post(f"{URL}/{id_recurso}/desplegar")

    assert response.status_code == 200
    assert estado_en_bd(db_session, otro) == "RESERVED"

@pytest.mark.parametrize("estado", ["DISPONIBLE", "EN MANTENIMIENTO", "OUT_OF_SERVICE"])
def test_desplegar_no_reservado(client, db_session, estado):
    # Responde 409 indicando el estado actual y el recurso no cambia

    id_recurso = registrar(client, estado)

    response = client.post(f"{URL}/{id_recurso}/desplegar")

    assert response.status_code == 409
    assert estado in response.json()["detail"]
    assert "RESERVED" in response.json()["detail"]
    assert estado_en_bd(db_session, id_recurso) == estado

def test_desplegar_dos_veces(client, db_session):
    # El segundo despliegue responde 409 y el recurso sigue desplegado

    id_recurso = registrar(client)
    poner_estado(db_session, id_recurso, "RESERVED")
    primero = client.post(f"{URL}/{id_recurso}/desplegar")

    response = client.post(f"{URL}/{id_recurso}/desplegar")

    assert primero.status_code == 200
    assert response.status_code == 409
    assert estado_en_bd(db_session, id_recurso) == "DEPLOYED"

def test_desplegar_recurso_inexistente(client):
    # Responde 404 e indica que el id no existe

    response = client.post(f"{URL}/999/desplegar")

    assert response.status_code == 404
    assert "999" in response.json()["detail"]

@pytest.mark.parametrize("id_recurso", ["0", "100000000000000000000"])
def test_desplegar_id_fuera_de_rango(client, id_recurso):
    # Un id que no es válido o no cabe en la base responde 422 en vez de un error interno

    response = client.post(f"{URL}/{id_recurso}/desplegar")

    assert response.status_code == 422

def test_desplegar_con_cambio_simultaneo(client, db_session, monkeypatch):
    # Si otra petición libera el recurso entre la lectura y la actualización,
    # responde 409 y se mantiene el cambio de la otra petición

    id_recurso = registrar(client)
    poner_estado(db_session, id_recurso, "RESERVED")
    cambiar_estado = ResourcesRepository.cambiar_estado

    def liberado_antes(self, id_cambio, desde, hacia):
        # La otra petición usa su propia sesión, como dos peticiones reales
        with Session(db_session.get_bind()) as otra:
            poner_estado(otra, id_cambio, "DISPONIBLE")
        return cambiar_estado(self, id_cambio, desde, hacia)

    monkeypatch.setattr(ResourcesRepository, "cambiar_estado", liberado_antes)

    response = client.post(f"{URL}/{id_recurso}/desplegar")

    assert response.status_code == 409
    assert "DISPONIBLE" in response.json()["detail"]
    assert estado_en_bd(db_session, id_recurso) == "DISPONIBLE"

def test_desplegar_recurso_eliminado_durante_la_solicitud(client, db_session, monkeypatch):
    # Si el recurso se elimina entre la lectura y la actualización, responde 404

    id_recurso = registrar(client)
    poner_estado(db_session, id_recurso, "RESERVED")
    cambiar_estado = ResourcesRepository.cambiar_estado

    def eliminado_antes(self, id_cambio, desde, hacia):
        with Session(db_session.get_bind()) as otra:
            otra.execute(delete(implementos).where(implementos.id_recursos == id_cambio))
            otra.execute(delete(Resource).where(Resource.id == id_cambio))
            otra.commit()
        return cambiar_estado(self, id_cambio, desde, hacia)

    monkeypatch.setattr(ResourcesRepository, "cambiar_estado", eliminado_antes)

    response = client.post(f"{URL}/{id_recurso}/desplegar")

    assert response.status_code == 404
    assert str(id_recurso) in response.json()["detail"]

@pytest.mark.parametrize("estado", ["RESERVED", "DEPLOYED"])
def test_liberar_recurso_asignado(client, db_session, estado):
    # Responde 200 y el recurso reservado o desplegado vuelve a estar disponible

    id_recurso = registrar(client)
    poner_estado(db_session, id_recurso, estado)

    response = client.post(f"{URL}/{id_recurso}/liberar")

    assert response.status_code == 200
    assert response.json() == {
        "idRecurso": id_recurso,
        "nombreRecurso": FICHA["nombreRecurso"],
        "estadoAnterior": estado,
        "estadoActual": "DISPONIBLE",
    }
    assert estado_en_bd(db_session, id_recurso) == "DISPONIBLE"

@pytest.mark.parametrize("estado", ["RESERVED", "DEPLOYED"])
def test_liberar_con_mantenimiento(client, db_session, estado):
    # Si el recurso requiere mantenimiento, responde 200, queda en mantenimiento y el cambio
    # queda en el historial (HU-10)

    id_recurso = registrar(client)
    poner_estado(db_session, id_recurso, estado)

    response = client.post(f"{URL}/{id_recurso}/liberar", json={"requiereMantenimiento": True})

    assert response.status_code == 200
    assert response.json()["estadoAnterior"] == estado
    assert response.json()["estadoActual"] == "EN MANTENIMIENTO"
    assert estado_en_bd(db_session, id_recurso) == "EN MANTENIMIENTO"
    historial = db_session.scalars(select(historial_mantenimiento)).all()
    assert [
        (evento.estado_anterior, evento.estado_nuevo, evento.descripcion) for evento in historial
    ] == [(estado, "EN MANTENIMIENTO", "liberar a mantenimiento")]

@pytest.mark.parametrize("cuerpo", [{"requiereMantenimiento": False}, {}])
def test_liberar_sin_mantenimiento(client, db_session, cuerpo):
    # Con requiereMantenimiento en false, o sin indicarlo, el recurso vuelve a estar disponible

    id_recurso = registrar(client)
    poner_estado(db_session, id_recurso, "DEPLOYED")

    response = client.post(f"{URL}/{id_recurso}/liberar", json=cuerpo)

    assert response.status_code == 200
    assert estado_en_bd(db_session, id_recurso) == "DISPONIBLE"

@pytest.mark.parametrize("cuerpo", [None, {"requiereMantenimiento": True}])
@pytest.mark.parametrize("estado", ["DISPONIBLE", "EN MANTENIMIENTO", "OUT_OF_SERVICE"])
def test_liberar_no_asignado(client, db_session, estado, cuerpo):
    # Responde 409 indicando el estado actual y el recurso no cambia, pida o no mantenimiento

    id_recurso = registrar(client, estado)

    response = client.post(f"{URL}/{id_recurso}/liberar", json=cuerpo)

    assert response.status_code == 409
    assert estado in response.json()["detail"]
    assert estado_en_bd(db_session, id_recurso) == estado

def test_liberar_dos_veces(client, db_session):
    # La segunda liberación responde 409 y el recurso sigue disponible

    id_recurso = registrar(client)
    poner_estado(db_session, id_recurso, "RESERVED")
    primero = client.post(f"{URL}/{id_recurso}/liberar")

    response = client.post(f"{URL}/{id_recurso}/liberar")

    assert primero.status_code == 200
    assert response.status_code == 409
    assert estado_en_bd(db_session, id_recurso) == "DISPONIBLE"

def test_liberar_recurso_inexistente(client):
    # Responde 404 e indica que el id no existe

    response = client.post(f"{URL}/999/liberar")

    assert response.status_code == 404
    assert "999" in response.json()["detail"]

@pytest.mark.parametrize("id_recurso", ["0", "100000000000000000000"])
def test_liberar_id_fuera_de_rango(client, id_recurso):
    # Un id que no es válido o no cabe en la base responde 422 en vez de un error interno

    response = client.post(f"{URL}/{id_recurso}/liberar")

    assert response.status_code == 422

def test_liberar_con_cambio_simultaneo(client, db_session, monkeypatch):
    # Si otra petición despliega el recurso entre la lectura y la actualización,
    # responde 409 y se mantiene el cambio de la otra petición

    id_recurso = registrar(client)
    poner_estado(db_session, id_recurso, "RESERVED")
    cambiar_estado = ResourcesRepository.cambiar_estado

    def desplegado_antes(self, id_cambio, desde, hacia):
        with Session(db_session.get_bind()) as otra:
            poner_estado(otra, id_cambio, "DEPLOYED")
        return cambiar_estado(self, id_cambio, desde, hacia)

    monkeypatch.setattr(ResourcesRepository, "cambiar_estado", desplegado_antes)

    response = client.post(f"{URL}/{id_recurso}/liberar")

    assert response.status_code == 409
    assert "DEPLOYED" in response.json()["detail"]
    assert estado_en_bd(db_session, id_recurso) == "DEPLOYED"

@pytest.mark.parametrize(
    "cuerpo", [{"requiereMantenimiento": "talvez"}, {"requiere_mantenimiento": True}]
)
def test_liberar_cuerpo_invalido(client, db_session, cuerpo):
    # Un valor que no es verdadero o falso, o un campo mal escrito, responde 422 y no cambia nada

    id_recurso = registrar(client)
    poner_estado(db_session, id_recurso, "RESERVED")

    response = client.post(f"{URL}/{id_recurso}/liberar", json=cuerpo)

    assert response.status_code == 422
    assert estado_en_bd(db_session, id_recurso) == "RESERVED"

def test_mantenimiento_registra_envio_y_retorno(client, db_session):
    # Responde 200 al enviar y al retornar, y cada cambio queda en el historial del recurso
    # con el estado anterior, el nuevo, la fecha y la descripción

    registrar(client)  # otro recurso, para que el id del historial no coincida por casualidad
    id_recurso = registrar(client)
    antes = datetime.now(UTC)

    enviado = client.post(f"{URL}/{id_recurso}/mantenimiento")

    assert enviado.status_code == 200
    assert enviado.json()["estadoAnterior"] == "DISPONIBLE"
    assert enviado.json()["estadoActual"] == "EN MANTENIMIENTO"
    assert estado_en_bd(db_session, id_recurso) == "EN MANTENIMIENTO"

    retornado = client.post(f"{URL}/{id_recurso}/retorno-servicio")

    assert retornado.status_code == 200
    assert retornado.json()["estadoAnterior"] == "EN MANTENIMIENTO"
    assert retornado.json()["estadoActual"] == "DISPONIBLE"
    assert estado_en_bd(db_session, id_recurso) == "DISPONIBLE"
    historial = db_session.scalars(select(historial_mantenimiento)).all()
    assert [
        (evento.id_recursos, evento.estado_anterior, evento.estado_nuevo, evento.descripcion)
        for evento in historial
    ] == [
        (id_recurso, "DISPONIBLE", "EN MANTENIMIENTO", "enviar a mantenimiento"),
        (id_recurso, "EN MANTENIMIENTO", "DISPONIBLE", "retornar a servicio"),
    ]
    # SQLite devuelve la fecha sin zona horaria; se guarda en UTC
    for evento in historial:
        assert antes <= evento.fecha_mantenimiento.replace(tzinfo=UTC) <= datetime.now(UTC)

def test_mantenimiento_sale_y_vuelve_a_disponibles(client):
    # Un recurso en mantenimiento deja de aparecer entre los disponibles y vuelve al retornar

    id_recurso = registrar(client)

    client.post(f"{URL}/{id_recurso}/mantenimiento")
    en_mantenimiento = client.get(f"{URL}/disponibles").json()
    client.post(f"{URL}/{id_recurso}/retorno-servicio")
    retornado = client.get(f"{URL}/disponibles").json()

    assert id_recurso not in [recurso["idRecurso"] for recurso in en_mantenimiento]
    assert id_recurso in [recurso["idRecurso"] for recurso in retornado]

@pytest.mark.parametrize("estado", ["RESERVED", "DEPLOYED", "EN MANTENIMIENTO", "OUT_OF_SERVICE"])
def test_mantenimiento_no_permitido(client, db_session, estado):
    # Solo se envía a mantenimiento un recurso disponible: si no, responde 409 y no deja historial

    id_recurso = registrar(client)
    poner_estado(db_session, id_recurso, estado)

    response = client.post(f"{URL}/{id_recurso}/mantenimiento")

    assert response.status_code == 409
    assert estado in response.json()["detail"]
    assert estado_en_bd(db_session, id_recurso) == estado
    assert db_session.scalars(select(historial_mantenimiento)).all() == []

@pytest.mark.parametrize("estado", ["DISPONIBLE", "RESERVED", "DEPLOYED", "OUT_OF_SERVICE"])
def test_retorno_no_permitido(client, db_session, estado):
    # Solo vuelve a servicio un recurso en mantenimiento: si no, responde 409 y no deja historial

    id_recurso = registrar(client)
    poner_estado(db_session, id_recurso, estado)

    response = client.post(f"{URL}/{id_recurso}/retorno-servicio")

    assert response.status_code == 409
    assert estado in response.json()["detail"]
    assert estado_en_bd(db_session, id_recurso) == estado
    assert db_session.scalars(select(historial_mantenimiento)).all() == []

def test_mantenimiento_sin_historial_no_cambia_estado(client, db_session):
    # Si el historial no se puede guardar (por ejemplo, falta la tabla), el estado tampoco cambia

    id_recurso = registrar(client)
    historial_mantenimiento.__table__.drop(db_session.get_bind())

    with pytest.raises(SQLAlchemyError):
        client.post(f"{URL}/{id_recurso}/mantenimiento")

    assert estado_en_bd(db_session, id_recurso) == "DISPONIBLE"

@pytest.mark.parametrize("accion", ["mantenimiento", "retorno-servicio"])
def test_mantenimiento_recurso_inexistente(client, db_session, accion):
    # Responde 404 e indica que el id no existe, sin dejar nada en el historial

    response = client.post(f"{URL}/999/{accion}")

    assert response.status_code == 404
    assert "999" in response.json()["detail"]
    assert db_session.scalars(select(historial_mantenimiento)).all() == []

@pytest.mark.parametrize("id_recurso", ["0", "100000000000000000000"])
@pytest.mark.parametrize("accion", ["mantenimiento", "retorno-servicio"])
def test_mantenimiento_id_fuera_de_rango(client, accion, id_recurso):
    # Un id que no es válido o no cabe en la base responde 422 en vez de un error interno

    response = client.post(f"{URL}/{id_recurso}/{accion}")

    assert response.status_code == 422

def test_deshacer_despliegue(client, db_session):
    # Operaciones revierte un despliegue cuando su despacho falla: el recurso vuelve a reservado

    id_recurso = registrar(client)
    poner_estado(db_session, id_recurso, "DEPLOYED")

    cambio = ResourcesService(ResourcesRepository(db_session)).deshacer_despliegue(id_recurso)

    assert cambio.estadoAnterior == "DEPLOYED"
    assert cambio.estadoActual == "RESERVED"
    assert estado_en_bd(db_session, id_recurso) == "RESERVED"

@pytest.mark.parametrize(
    "estado", ["DISPONIBLE", "RESERVED", "EN MANTENIMIENTO", "OUT_OF_SERVICE"]
)
def test_deshacer_despliegue_no_desplegado(client, db_session, estado):
    # Si el recurso no está desplegado responde 409 indicando el estado actual y no cambia

    id_recurso = registrar(client)
    poner_estado(db_session, id_recurso, estado)

    with pytest.raises(TransicionNoPermitida) as error:
        ResourcesService(ResourcesRepository(db_session)).deshacer_despliegue(id_recurso)

    assert error.value.status_code == 409
    assert estado in str(error.value)
    assert estado_en_bd(db_session, id_recurso) == estado

def test_deshacer_despliegue_recurso_inexistente(db_session):
    # Si el recurso no existe responde 404 e indica el id

    with pytest.raises(RecursoNoEncontrado) as error:
        ResourcesService(ResourcesRepository(db_session)).deshacer_despliegue(999)

    assert error.value.status_code == 404
    assert "999" in str(error.value)

@pytest.mark.parametrize("estado", ["EN MANTENIMIENTO", "OUT_OF_SERVICE"])
@pytest.mark.parametrize("accion", ["reservar", "desplegar"])
def test_no_operativo_no_se_reserva_ni_despliega(estado, accion):
    # Un recurso en mantenimiento o fuera de servicio no se reserva ni se despliega (409).
    # La reserva se prueba con la regla; la prueba por HTTP llega con su endpoint (HU-02)

    with pytest.raises(TransicionNoPermitida) as error:
        ResourcesService.validar_transicion(estado, accion)

    assert error.value.status_code == 409
    assert estado in str(error.value)

def test_tabla_tiene_todas_las_acciones():
    # TRANSICIONES y PERMITIDAS tienen las mismas acciones

    acciones = {accion for _, accion in PERMITIDAS}

    assert set(TRANSICIONES) == acciones

@pytest.mark.parametrize("accion", list(TRANSICIONES))
@pytest.mark.parametrize("estado", [estado.value for estado in ResourceStatus])
def test_tabla_de_transiciones(estado, accion):
    # Cada acción solo se permite desde los estados esperados; el resto se rechaza con 409

    permitido = PERMITIDAS.get((estado, accion))

    if permitido:
        assert ResourcesService.validar_transicion(estado, accion) == permitido
    else:
        with pytest.raises(TransicionNoPermitida):
            ResourcesService.validar_transicion(estado, accion)
