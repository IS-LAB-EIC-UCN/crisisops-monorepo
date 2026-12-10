"""Pruebas de API para HU-12: emitir y consultar alertas simuladas."""

import pytest

from crisisops.modules.evacuation.models import (
    Alert,
    AlertAudience,
    AlertStatus,
    AlertType,
    EvacuationStatus,
)

URL_ALERTS = "/api/v1/evacuation/alerts"


def url_alerta(alerta_id: int) -> str:
    return f"/api/v1/evacuation/alerts/{alerta_id}"


@pytest.mark.parametrize(
    ("tipo", "audiencia", "estado_orden"),
    [
        (AlertType.EVACUATION.value, AlertAudience.CITIZENS.value, EvacuationStatus.ISSUED.value),
        (AlertType.WARNING.value, AlertAudience.RESPONDERS.value, EvacuationStatus.ACTIVE.value),
        (AlertType.INFORMATION.value, AlertAudience.SHELTERS.value, EvacuationStatus.DRAFT.value),
        (AlertType.ALL_CLEAR.value, AlertAudience.ALL.value, EvacuationStatus.LIFTED.value),
    ],
)
def test_emitir_alerta_simulada_responde_201_y_registra_en_bandeja_interna(
    client, db_session, crear_orden_evacuacion, tipo, audiencia, estado_orden
):
    orden = crear_orden_evacuacion(emergency_id="1", estado=estado_orden)

    response = client.post(
        URL_ALERTS,
        json={
            "evacuation_order_id": orden.id,
            "alert_type": tipo,
            "audience": audiencia,
            "message": "Instrucciones de evacuación simulada.",
        },
    )

    assert response.status_code == 201
    body = response.json()
    assert body["evacuation_order_id"] == orden.id
    assert body["alert_type"] == tipo
    assert body["audience"] == audiencia
    assert body["status"] == AlertStatus.SIMULATED.value
    assert body["channel"] == "INTERNAL_INBOX"
    assert body["message"] == "Instrucciones de evacuación simulada."

    guardada = db_session.get(Alert, body["id"])
    assert guardada is not None
    assert guardada.alert_type == tipo
    assert guardada.audience == audiencia
    assert guardada.status == AlertStatus.SIMULATED.value
    assert guardada.channel == "INTERNAL_INBOX"


def test_emitir_all_clear_con_orden_active_responde_409_y_no_registra(
    client, db_session, crear_orden_evacuacion
):
    orden = crear_orden_evacuacion(emergency_id="1", estado=EvacuationStatus.ACTIVE.value)

    response = client.post(
        URL_ALERTS,
        json={
            "evacuation_order_id": orden.id,
            "alert_type": AlertType.ALL_CLEAR.value,
            "audience": AlertAudience.CITIZENS.value,
        },
    )

    assert response.status_code == 409
    assert "ACTIVE" in response.json()["detail"]
    assert db_session.query(Alert).count() == 0


@pytest.mark.parametrize(
    "payload_extra",
    [
        {"alert_type": "TSUNAMI", "audience": AlertAudience.CITIZENS.value},
        {"alert_type": AlertType.WARNING.value, "audience": "TOURISTS"},
        {"alert_type": "", "audience": ""},
    ],
)
def test_tipo_o_audiencia_fuera_de_catalogo_responde_422(
    client, db_session, crear_orden_evacuacion, payload_extra
):
    orden = crear_orden_evacuacion(emergency_id="1", estado=EvacuationStatus.ISSUED.value)

    response = client.post(
        URL_ALERTS,
        json={"evacuation_order_id": orden.id, **payload_extra},
    )

    assert response.status_code == 422
    assert db_session.query(Alert).count() == 0


def test_emitir_alerta_orden_inexistente_responde_404(client, db_session):
    response = client.post(
        URL_ALERTS,
        json={
            "evacuation_order_id": 999,
            "alert_type": AlertType.WARNING.value,
            "audience": AlertAudience.ALL.value,
        },
    )

    assert response.status_code == 404
    assert "999" in response.json()["detail"]
    assert db_session.query(Alert).count() == 0


def test_consultar_alerta_entrega_tipo_audiencia_y_estado(client, crear_orden_evacuacion):
    orden = crear_orden_evacuacion(emergency_id="1", estado=EvacuationStatus.ISSUED.value)
    creada = client.post(
        URL_ALERTS,
        json={
            "evacuation_order_id": orden.id,
            "alert_type": AlertType.EVACUATION.value,
            "audience": AlertAudience.CITIZENS.value,
        },
    )
    alerta_id = creada.json()["id"]

    response = client.get(url_alerta(alerta_id))

    assert response.status_code == 200
    body = response.json()
    assert body["id"] == alerta_id
    assert body["alert_type"] == AlertType.EVACUATION.value
    assert body["audience"] == AlertAudience.CITIZENS.value
    assert body["status"] == AlertStatus.SIMULATED.value
    assert body["channel"] == "INTERNAL_INBOX"


def test_consultar_alerta_inexistente_responde_404(client):
    response = client.get(url_alerta(999))

    assert response.status_code == 404
    assert "999" in response.json()["detail"]
