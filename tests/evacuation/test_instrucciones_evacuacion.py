import socket

import pytest

from crisisops.modules.evacuation.models import NotificationAttempt


def url_instrucciones(orden_id: int) -> str:
    return f"/api/v1/evacuation/evacuations/{orden_id}/instructions"


def intentos_guardados(db_session) -> list[NotificationAttempt]:
    db_session.expire_all()
    return db_session.query(NotificationAttempt).all()


def test_registrar_instrucciones_en_orden_activa(client, db_session, crear_orden):
    orden = crear_orden()

    response = client.post(
        url_instrucciones(orden.id),
        json={"mensaje": "  Diríjase al Liceo Bicentenario por la ruta costera.  "},
    )

    assert response.status_code == 201
    body = response.json()
    assert body["orden_id"] == orden.id
    assert body["mensaje"] == "Diríjase al Liceo Bicentenario por la ruta costera."
    assert body["canal"] == "BANDEJA_INTERNA"
    assert body["estado"] == "ENTREGADA"
    assert body["fecha"] is not None

    intentos = intentos_guardados(db_session)
    assert len(intentos) == 1
    assert intentos[0].id == body["id"]
    assert intentos[0].evacuation_order_id == orden.id
    assert intentos[0].channel == "BANDEJA_INTERNA"
    assert intentos[0].status == "ENTREGADA"


@pytest.mark.parametrize("estado", ["DRAFT", "ISSUED", "LIFTED", "CANCELLED"])
def test_orden_no_activa_responde_409_y_no_guarda(client, db_session, crear_orden, estado):
    orden = crear_orden(estado=estado)

    response = client.post(url_instrucciones(orden.id), json={"mensaje": "Evacúe la zona."})

    assert response.status_code == 409
    assert estado in response.json()["detail"]
    assert "ACTIVE" in response.json()["detail"]
    assert intentos_guardados(db_session) == []


def test_orden_inexistente_responde_404(client, db_session):
    registro = client.post(url_instrucciones(999), json={"mensaje": "Evacúe la zona."})
    consulta = client.get(url_instrucciones(999))

    assert registro.status_code == 404
    assert registro.json()["detail"] == "Orden de evacuación con id 999 no encontrada."
    assert consulta.status_code == 404
    assert "999" in consulta.json()["detail"]
    assert intentos_guardados(db_session) == []


@pytest.mark.parametrize(
    "cuerpo",
    [
        {"mensaje": ""},
        {"mensaje": "   "},
        {"mensaje": "x" * 501},
        {"mensaje": "Evacúe la zona.", "prioridad": "alta"},
        {},
    ],
)
def test_cuerpo_invalido_responde_422(client, db_session, crear_orden, cuerpo):
    orden = crear_orden()

    response = client.post(url_instrucciones(orden.id), json=cuerpo)

    assert response.status_code == 422
    assert intentos_guardados(db_session) == []


def test_civil_consulta_instrucciones_de_la_mas_reciente_a_la_mas_antigua(client, crear_orden):
    orden = crear_orden()
    otra_orden = crear_orden()
    mensajes = [
        "Prepare un bolso de emergencia.",
        "Diríjase al punto de encuentro de la plaza.",
        "Suba al bus de evacuación hacia el Liceo Bicentenario.",
    ]
    for mensaje in mensajes:
        registro = client.post(url_instrucciones(orden.id), json={"mensaje": mensaje})
        assert registro.status_code == 201
    client.post(url_instrucciones(otra_orden.id), json={"mensaje": "Instrucción de otra orden."})

    response = client.get(url_instrucciones(orden.id))

    assert response.status_code == 200
    body = response.json()
    assert [instruccion["mensaje"] for instruccion in body] == list(reversed(mensajes))
    assert all(instruccion["orden_id"] == orden.id for instruccion in body)


def test_no_se_usan_servicios_reales(client, db_session, crear_orden, monkeypatch):
    def conexion_bloqueada(*args, **kwargs):
        raise RuntimeError("No se permiten conexiones de red.")

    monkeypatch.setattr(socket.socket, "connect", conexion_bloqueada)
    orden = crear_orden()

    response = client.post(url_instrucciones(orden.id), json={"mensaje": "Evacúe la zona."})

    assert response.status_code == 201
    assert response.json()["estado"] == "ENTREGADA"
    assert len(intentos_guardados(db_session)) == 1
