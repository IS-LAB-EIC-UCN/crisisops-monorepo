import pytest
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from crisisops.modules.resources.exceptions import TransicionNoPermitida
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

def test_mantenimiento_registra_transiciones_y_rechaza_estado_invalido(client, db_session):
    id_recurso = registrar(client)

    enviado = client.post(f"{URL}/{id_recurso}/mantenimiento")

    assert enviado.status_code == 200
    assert enviado.json()["estadoAnterior"] == "DISPONIBLE"
    assert enviado.json()["estadoActual"] == "EN MANTENIMIENTO"
    historial = db_session.scalars(select(historial_mantenimiento)).all()
    assert len(historial) == 1
    assert historial[0].estado_anterior == "DISPONIBLE"
    assert historial[0].estado_nuevo == "EN MANTENIMIENTO"
    assert historial[0].descripcion == "enviar a mantenimiento"

    rechazado = client.post(f"{URL}/{id_recurso}/mantenimiento")

    assert rechazado.status_code == 409
    assert len(db_session.scalars(select(historial_mantenimiento)).all()) == 1

    retornado = client.post(f"{URL}/{id_recurso}/retorno-servicio")

    assert retornado.status_code == 200
    assert retornado.json()["estadoAnterior"] == "EN MANTENIMIENTO"
    assert retornado.json()["estadoActual"] == "DISPONIBLE"
    historial = db_session.scalars(select(historial_mantenimiento)).all()
    assert len(historial) == 2
    assert historial[1].descripcion == "retornar a servicio"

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
