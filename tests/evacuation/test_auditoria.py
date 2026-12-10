import pytest

from crisisops.modules.evacuation.models import AuditLog, EvacuationOrder, Shelter
from crisisops.modules.evacuation.repository import AdmisionRepository

URL_AUDITORIA = "/api/v1/evacuation/audit"


@pytest.fixture(autouse=True)
def evacuados_registrados(crear_evacuado):
    for codigo in ("CIV-001", "CIV-002"):
        crear_evacuado(codigo)


def test_audita_cambios_de_estado_de_refugio_y_consulta_mas_reciente_primero(client, crear_refugio):
    refugio = crear_refugio(estado="OPEN")

    cerrado = client.patch(
        f"/api/v1/evacuation/shelters/{refugio.id}/status",
        json={"status": "CLOSED"},
    )
    abierto = client.patch(
        f"/api/v1/evacuation/shelters/{refugio.id}/status",
        json={"status": "OPEN"},
    )

    assert cerrado.status_code == abierto.status_code == 200
    response = client.get(f"{URL_AUDITORIA}/shelter/{refugio.id}")

    assert response.status_code == 200
    logs = response.json()
    assert [log["new_value"] for log in logs] == ["OPEN", "CLOSED"]
    assert [log["previous_value"] for log in logs] == ["CLOSED", "OPEN"]
    assert all(log["actor"] == "system" for log in logs)


def test_audita_admision_salida_y_no_registra_admision_fallida(client, db_session, crear_refugio):
    refugio = crear_refugio(capacidad=2)
    admision = client.post(
        f"/api/v1/evacuation/shelters/{refugio.id}/admissions",
        json={"evacuee_code": "CIV-001", "people_count": 2},
    )
    assert admision.status_code == 201
    admision_id = admision.json()["id"]

    fallida = client.post(
        f"/api/v1/evacuation/shelters/{refugio.id}/admissions",
        json={"evacuee_code": "CIV-002", "people_count": 1},
    )
    assert fallida.status_code == 409
    assert db_session.query(AuditLog).count() == 2

    salida = client.post(
        f"/api/v1/evacuation/shelters/{refugio.id}/departures",
        json={"admission_id": admision_id},
    )
    assert salida.status_code == 200

    response = client.get(f"{URL_AUDITORIA}/shelter_admission/{admision_id}")
    assert response.status_code == 200
    logs = response.json()
    assert [log["event_type"] for log in logs] == [
        "ADMISSION_DEPARTED",
        "ADMISSION_REGISTERED",
    ]
    assert logs[0]["previous_value"]["status"] == "ACTIVE"
    assert logs[0]["new_value"]["status"] == "DEPARTED"


def test_audita_reasignacion_como_salida_y_nueva_admision(client, crear_refugio, crear_admision):
    origen = crear_refugio(capacidad=2, ocupacion=2, estado="FULL")
    destino = crear_refugio(capacidad=3)
    admision = crear_admision(origen, personas=2)

    response = client.post(
        f"/api/v1/evacuation/shelters/{origen.id}/admissions/{admision.id}/reassign",
        json={"destino_id": destino.id},
    )

    assert response.status_code == 200
    body = response.json()
    salida = client.get(f"{URL_AUDITORIA}/shelter_admission/{body['admision_origen_id']}").json()
    ingreso = client.get(f"{URL_AUDITORIA}/shelter_admission/{body['admision_destino_id']}").json()
    assert salida[0]["event_type"] == "ADMISSION_DEPARTED"
    assert ingreso[0]["event_type"] == "ADMISSION_REGISTERED"


def test_transiciones_de_orden_guardan_el_actor_y_los_estados(client, db_session):
    orden = EvacuationOrder(emergency_id="EM-001", status="DRAFT")
    db_session.add(orden)
    db_session.commit()
    actor = {"X-Actor": "coordinadora.1", "X-Actor-Role": "COORDINATOR"}

    for action in ("issue", "activate", "lift"):
        response = client.post(
            f"/api/v1/evacuation/evacuations/{orden.id}/{action}",
            headers=actor,
        )
        assert response.status_code == 200

    history = client.get(f"{URL_AUDITORIA}/evacuation_order/{orden.id}").json()
    assert [entry["new_value"] for entry in history] == ["LIFTED", "ACTIVE", "ISSUED"]
    assert [entry["previous_value"] for entry in history] == ["ACTIVE", "ISSUED", "DRAFT"]
    assert all(entry["actor"] == "coordinadora.1" for entry in history)


def test_error_al_confirmar_revierte_cambio_y_auditoria(
    client, db_session, crear_refugio, monkeypatch
):
    refugio = crear_refugio()

    def fallar_confirmacion(_: AdmisionRepository) -> None:
        raise RuntimeError("fallo al confirmar")

    monkeypatch.setattr(AdmisionRepository, "confirmar", fallar_confirmacion)

    with pytest.raises(RuntimeError, match="fallo al confirmar"):
        client.post(
            f"/api/v1/evacuation/shelters/{refugio.id}/admissions",
            json={"evacuee_code": "CIV-001", "people_count": 1},
        )

    db_session.expire_all()
    assert db_session.query(AuditLog).count() == 0
    assert db_session.get(Shelter, refugio.id).current_occupancy == 0
