from concurrent.futures import ThreadPoolExecutor
from datetime import date
from unittest.mock import patch

from sqlalchemy.exc import SQLAlchemyError

from crisisops.modules.resources.models import Resource

URL = "/api/v1/resources"


def _cargar_recursos_prueba(db_session):
    db_session.add_all([
        Resource(
            id=1,
            name="Ambulancia Alfa",
            fecha_ingreso=date(2026, 10, 1),
            estado_recurso="DISPONIBLE",
            peso=2500.0,
        ),
        Resource(
            id=2,
            name="Camión Aljibe",
            fecha_ingreso=date(2026, 10, 2),
            estado_recurso="EN MANTENIMIENTO",
            peso=5000.0,
        ),
    ])
    db_session.commit()


def test_reservar_recurso_disponible_exitoso(client, db_session):
    _cargar_recursos_prueba(db_session)

    response = client.post(f"{URL}/1/reservar")

    assert response.status_code == 200
    body = response.json()
    assert body["idRecurso"] == 1
    assert body["estadoAnterior"] == "DISPONIBLE"
    assert body["estadoRecurso"] == "RESERVED"

    recurso_bd = db_session.get(Resource, 1)
    assert recurso_bd.estado_recurso == "RESERVED"


def test_exclusion_doble_reserva_concurrente(client, db_session):
    _cargar_recursos_prueba(db_session)

    def intentar_reserva():
        return client.post(f"{URL}/1/reservar")

    with ThreadPoolExecutor(max_workers=2) as executor:
        futuros = [executor.submit(intentar_reserva), executor.submit(intentar_reserva)]
        respuestas = [f.result() for f in futuros]

    codigos = sorted(r.status_code for r in respuestas)
    assert codigos == [200, 409]

    recurso_bd = db_session.get(Resource, 1)
    assert recurso_bd.estado_recurso == "RESERVED"


def test_rechazar_reserva_recurso_no_disponible(client, db_session):
    _cargar_recursos_prueba(db_session)

    response = client.post(f"{URL}/2/reservar")

    assert response.status_code == 409
    assert "no está disponible" in response.json()["detail"]


def test_rechazar_reserva_recurso_inexistente(client, db_session):
    _cargar_recursos_prueba(db_session)

    response = client.post(f"{URL}/999/reservar")

    assert response.status_code == 404
    assert "no encontrado" in response.json()["detail"]


def test_rollback_si_falla_persistencia(client, db_session):
    _cargar_recursos_prueba(db_session)

    with patch.object(db_session, "commit", side_effect=SQLAlchemyError("Fallo simulado de BD")):
        response = client.post(f"{URL}/1/reservar")

    assert response.status_code == 500
    recurso_bd = db_session.get(Resource, 1)
    assert recurso_bd.estado_recurso == "DISPONIBLE"