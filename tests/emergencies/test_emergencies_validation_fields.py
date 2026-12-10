'''T-4.5: El registro inicial de una emergencia se envía y persiste correctamente'''

from httpx import Response

from crisisops.modules.emergencies.enums import EmergencyStatus
from crisisops.modules.emergencies.models import Emergency

URL_CREATION = "/api/v1/emergencies"
URL_VALIDATIONS_FIELDS = "/api/v1/emergencies/{emergency_id}/fields"

VALID_REPORT = {
    "type":"FIRE",
    "date_time": "2026-10-20T10:00:00Z",
    "reported_by": "operator1",
    "title": "Incendio de prueba",
    "description":("Estamos realizando un reporte de prueba para testing"
                   "dedjedjededededededededededededededededededed"
                   "ddiadjiuadeufiesufhieuhfuisehfuiehfiusehfuiehfiuehfuieshf"
                   "kanowadijwoaidjoawjdowjadowiadjowajdowajdowjodleidjejdiejd"
                   ),
    "location_description":"Zona A, La Serena",
    "severity":"HIGH",
}

def _create_emergency(client, report: dict) -> int: 
    response = client.post(URL_CREATION, json=report) 
    #se enviar el reporte para su creación utilizando 
    #URL_CREATION como ruta en donde se encuentra la función 
    assert  response.status_code == 201, response.text 
    #se comprueba que el status de crespuesta de la creación sea el correcto 201
    body = response.json() #se obtiene el cuerpo de la respuesta de la creación
    assert "id" in body, body #se verifica que el cuerpo tenga una campo llamado "id"
    return body["id"] #se retorna el id

def _validate_fields(client, emergency_id: int) -> Response:
    return client.get(URL_VALIDATIONS_FIELDS.format(emergency_id = emergency_id))


def _reload(db_session, emergency_id: int) -> Emergency | None:
    #expire_all descarta lo cacheado en la sesión: obliga a leer de la BD de verdad.
    db_session.expire_all()
    return db_session.get(Emergency, emergency_id)

def test_missing_fields_update_after_each_correction(client, db_session):
    """HU-05 CA-03: completar los campos por etapas conserva el estado REPORTED."""
    report = VALID_REPORT.copy()
    description = report.pop("description")
    severity = report.pop("severity")
    emergency_id = _create_emergency(client, report)
    url = f"{URL_CREATION}/{emergency_id}"

    initial = _validate_fields(client, emergency_id)
    assert initial.status_code == 200, initial.text
    assert set(initial.json()["errors_fields"]) == {"description", "severity"}
    assert initial.json()["ready_for_validation"] is False

    edited = client.patch(url, json={"description": description})
    assert edited.status_code == 200, edited.text
    partial = _validate_fields(client, emergency_id)
    assert partial.status_code == 200, partial.text
    assert set(partial.json()["errors_fields"]) == {"severity"}
    assert partial.json()["ready_for_validation"] is False

    edited = client.patch(url, json={"severity": severity})
    assert edited.status_code == 200, edited.text
    complete = _validate_fields(client, emergency_id)
    assert complete.status_code == 200, complete.text
    assert complete.json()["errors_fields"] == {}
    assert complete.json()["ready_for_validation"] is True
    assert _reload(db_session, emergency_id).status == EmergencyStatus.REPORTED


def test_valid_report_fields(client, db_session):
    emergency_id = _create_emergency(client, VALID_REPORT)

    response = _validate_fields(client, emergency_id)

    assert response.status_code == 200, response.text
    body = response.json()

    print("\nRESPUESTA DE ENDPOINT")
    print(body)
    
    assert body["emergency_id"] == emergency_id
    assert body["ready_for_validation"] is True
    assert body["errors_fields"] == {}

    emergency = _reload(db_session, emergency_id)

    assert emergency is not None
    assert emergency.status == EmergencyStatus.REPORTED

def test_incomplete_report_fields(client, db_session):
    report = VALID_REPORT.copy()

    report.pop("description")
    report.pop("severity")

    emergency_id = _create_emergency(client, report)

    response = _validate_fields(client, emergency_id)

    assert response.status_code == 200, response.text

    body = response.json()

    assert body["emergency_id"] == emergency_id
    assert body["ready_for_validation"] is False

    assert "description" in body["errors_fields"]
    assert "severity" in body["errors_fields"]

    emergency = _reload(db_session, emergency_id)

    assert emergency is not None
    assert emergency.status == EmergencyStatus.REPORTED


def test_other_type_requires_detail(client):
    emergency_id = _create_emergency(client, {**VALID_REPORT, "type":
    "OTHER"})

    body = _validate_fields(client, emergency_id).json()

    assert body["ready_for_validation"] is False
    assert list(body["errors_fields"]) == ["type_detail"]

def test_blank_is_rejected_when_registering(client):

    response = client.post(
        URL_CREATION, json={**VALID_REPORT, "title": " " * 20}
    )

    assert response.status_code == 422

def test_blank_test_is_rejected_when_editing(client):
    emergency_id = _create_emergency(client, VALID_REPORT)

    response = client.patch(
        f"{URL_CREATION}/{emergency_id}", json={"description": " " * 120}
    )

    assert response.status_code == 422

def test_blank_description_in_database_is_not_ready_for_validation(client,
    db_session):
    emergency_id = _create_emergency(client, VALID_REPORT)
    emergency = _reload(db_session, emergency_id)
    emergency.description = " " * 120
    db_session.commit()

    body = _validate_fields(client, emergency_id).json()

    assert body["ready_for_validation"] is False
    assert "description" in body["errors_fields"]

def test_report_can_be_corrected_and_then_validated(client, db_session):
    incomplete = VALID_REPORT.copy()
    incomplete.pop("description")
    incomplete.pop("severity")
    emergency_id = _create_emergency(client, incomplete)
    url_validation = f"{URL_CREATION}/{emergency_id}/validate"

    #1) Falla: faltan campos, no se puede aprobar y sigue en REPORTED
    first = client.post(url_validation, json={"approved": True})
    assert first.status_code == 422
    assert first.json()["error"] == "emergency_validation_error"
    assert _reload(db_session, emergency_id).status == EmergencyStatus.REPORTED

    #2) Se corrige: se completan los campos faltaban
    fixed = client.patch(
        f"{URL_CREATION}/{emergency_id}",
        json={
            "description": VALID_REPORT["description"],
            "severity": VALID_REPORT["severity"],
        },
    )
    assert fixed.status_code == 200, fixed.text

    #3) Ahora si validamos
    second = client.post(url_validation, json={"approved": True})
    assert second.status_code == 200, second.text
    assert second.json()["status"] == "VALIDATED"

def test_empty_reported_by_is_rejected(client):
    for blank in ("", "   "):
        response = client.post(URL_CREATION, json={**VALID_REPORT,
        "reported_by": blank})

        assert response.status_code == 422