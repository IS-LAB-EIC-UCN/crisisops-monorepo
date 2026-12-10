import pytest

from crisisops.modules.evacuation.models import Shelter, ShelterAdmission

URL_DISPONIBLES = "/api/v1/evacuation/shelters/available"


def url_reasignar(refugio_id: int, admision_id: int) -> str:
    return f"/api/v1/evacuation/shelters/{refugio_id}/admissions/{admision_id}/reassign"


def recargar(db_session, refugio: Shelter) -> Shelter:
    db_session.expire_all()
    return db_session.get(Shelter, refugio.id)


def admisiones(db_session) -> list[ShelterAdmission]:
    db_session.expire_all()
    return db_session.query(ShelterAdmission).order_by(ShelterAdmission.id).all()


def test_disponibles_filtra_por_estado_y_cupos_y_ordena(client, crear_refugio):
    pocos_cupos = crear_refugio(capacidad=10, ocupacion=8, estado="OPEN")
    muchos_cupos = crear_refugio(capacidad=10, ocupacion=2, estado="OPEN")
    cupos_medios = crear_refugio(capacidad=10, ocupacion=5, estado="OPEN")
    crear_refugio(capacidad=10, ocupacion=0, estado="CLOSED")
    crear_refugio(capacidad=10, ocupacion=0, estado="PLANNED")
    crear_refugio(capacidad=5, ocupacion=5, estado="FULL")
    empate = crear_refugio(capacidad=20, ocupacion=12, estado="OPEN")

    para_tres = client.get(URL_DISPONIBLES, params={"personas": 3})
    para_uno = client.get(URL_DISPONIBLES)

    assert para_tres.status_code == 200
    assert [r["refugio_id"] for r in para_tres.json()] == [
        muchos_cupos.id,
        empate.id,
        cupos_medios.id,
    ]
    assert [r["refugio_id"] for r in para_uno.json()] == [
        muchos_cupos.id,
        empate.id,
        cupos_medios.id,
        pocos_cupos.id,
    ]
    primero = para_tres.json()[0]
    assert primero == {
        "refugio_id": muchos_cupos.id,
        "nombre": "Refugio de prueba",
        "ubicacion": "Zona ficticia",
        "capacidad": 10,
        "ocupacion_actual": 2,
        "cupos_disponibles": 8,
    }


@pytest.mark.parametrize("personas", ["0", "-1", "abc"])
def test_disponibles_con_personas_invalidas_responde_422(client, personas):
    response = client.get(URL_DISPONIBLES, params={"personas": personas})

    assert response.status_code == 422


def test_reasignacion_exitosa_mueve_la_admision(
    client, db_session, crear_refugio, crear_admision
):
    origen = crear_refugio(capacidad=10, ocupacion=6, estado="OPEN")
    destino = crear_refugio(capacidad=10, ocupacion=1, estado="OPEN")
    admision = crear_admision(origen, personas=3, codigo="GRUPO-FAM-07")

    response = client.post(url_reasignar(origen.id, admision.id), json={"destino_id": destino.id})

    assert response.status_code == 200
    body = response.json()
    assert body["admision_origen_id"] == admision.id
    assert body["codigo_evacuado"] == "GRUPO-FAM-07"
    assert body["personas"] == 3
    assert body["refugio_origen_id"] == origen.id
    assert body["refugio_destino_id"] == destino.id
    assert body["ocupacion_origen"] == 3
    assert body["ocupacion_destino"] == 4
    assert body["estado_origen"] == "OPEN"
    assert body["estado_destino"] == "OPEN"

    assert recargar(db_session, origen).current_occupancy == 3
    assert recargar(db_session, destino).current_occupancy == 4
    anterior, nueva = admisiones(db_session)
    assert anterior.id == admision.id
    assert anterior.status == "DEPARTED"
    assert anterior.departed_at is not None
    assert nueva.id == body["admision_destino_id"]
    assert nueva.shelter_id == destino.id
    assert nueva.status == "ACTIVE"
    assert nueva.evacuee_code == "GRUPO-FAM-07"
    assert nueva.people_count == 3


def test_origen_full_pasa_a_open_y_destino_lleno_pasa_a_full(
    client, db_session, crear_refugio, crear_admision
):
    origen = crear_refugio(capacidad=5, ocupacion=5, estado="FULL")
    destino = crear_refugio(capacidad=4, ocupacion=2, estado="OPEN")
    admision = crear_admision(origen, personas=2)

    response = client.post(url_reasignar(origen.id, admision.id), json={"destino_id": destino.id})

    assert response.status_code == 200
    assert response.json()["estado_origen"] == "OPEN"
    assert response.json()["estado_destino"] == "FULL"
    origen = recargar(db_session, origen)
    destino = recargar(db_session, destino)
    assert (origen.current_occupancy, origen.status) == (3, "OPEN")
    assert (destino.current_occupancy, destino.status) == (4, "FULL")


@pytest.mark.parametrize(
    ("capacidad", "ocupacion", "estado", "texto"),
    [
        (10, 9, "OPEN", "cupos suficientes"),
        (5, 5, "FULL", "cupos suficientes"),
        (10, 0, "CLOSED", "no admite ingresos"),
        (10, 0, "PLANNED", "no admite ingresos"),
    ],
)
def test_destino_rechazado_no_cambia_nada(
    client, db_session, crear_refugio, crear_admision, capacidad, ocupacion, estado, texto
):
    origen = crear_refugio(capacidad=10, ocupacion=6, estado="OPEN")
    destino = crear_refugio(capacidad=capacidad, ocupacion=ocupacion, estado=estado)
    admision = crear_admision(origen, personas=2)

    response = client.post(url_reasignar(origen.id, admision.id), json={"destino_id": destino.id})

    assert response.status_code == 409
    assert texto in response.json()["detail"]
    assert recargar(db_session, origen).current_occupancy == 6
    destino = recargar(db_session, destino)
    assert (destino.current_occupancy, destino.status) == (ocupacion, estado)
    registradas = admisiones(db_session)
    assert len(registradas) == 1
    assert registradas[0].status == "ACTIVE"
    assert registradas[0].departed_at is None


def test_destino_igual_al_origen_responde_409(client, db_session, crear_refugio, crear_admision):
    origen = crear_refugio(capacidad=10, ocupacion=6, estado="OPEN")
    admision = crear_admision(origen, personas=2)

    response = client.post(url_reasignar(origen.id, admision.id), json={"destino_id": origen.id})

    assert response.status_code == 409
    assert recargar(db_session, origen).current_occupancy == 6
    assert len(admisiones(db_session)) == 1


def test_refugio_de_origen_inexistente_responde_404(client, crear_refugio):
    destino = crear_refugio(capacidad=10, ocupacion=0, estado="OPEN")

    response = client.post(url_reasignar(999, 1), json={"destino_id": destino.id})

    assert response.status_code == 404
    assert "999" in response.json()["detail"]


def test_refugio_de_destino_inexistente_responde_404(
    client, db_session, crear_refugio, crear_admision
):
    origen = crear_refugio(capacidad=10, ocupacion=6, estado="OPEN")
    admision = crear_admision(origen, personas=2)

    response = client.post(url_reasignar(origen.id, admision.id), json={"destino_id": 999})

    assert response.status_code == 404
    assert "999" in response.json()["detail"]
    assert recargar(db_session, origen).current_occupancy == 6
    assert admisiones(db_session)[0].status == "ACTIVE"


def test_admision_inexistente_responde_404(client, crear_refugio):
    origen = crear_refugio(capacidad=10, ocupacion=6, estado="OPEN")
    destino = crear_refugio(capacidad=10, ocupacion=0, estado="OPEN")

    response = client.post(url_reasignar(origen.id, 999), json={"destino_id": destino.id})

    assert response.status_code == 404
    assert "999" in response.json()["detail"]


def test_admision_de_otro_refugio_responde_404(
    client, db_session, crear_refugio, crear_admision
):
    origen = crear_refugio(capacidad=10, ocupacion=6, estado="OPEN")
    otro = crear_refugio(capacidad=10, ocupacion=2, estado="OPEN")
    destino = crear_refugio(capacidad=10, ocupacion=0, estado="OPEN")
    admision_ajena = crear_admision(otro, personas=2)

    response = client.post(
        url_reasignar(origen.id, admision_ajena.id), json={"destino_id": destino.id}
    )

    assert response.status_code == 404
    assert recargar(db_session, otro).current_occupancy == 2
    assert recargar(db_session, destino).current_occupancy == 0
    assert admisiones(db_session)[0].status == "ACTIVE"


def test_admision_ya_departed_responde_409(client, db_session, crear_refugio, crear_admision):
    origen = crear_refugio(capacidad=10, ocupacion=4, estado="OPEN")
    destino = crear_refugio(capacidad=10, ocupacion=0, estado="OPEN")
    admision = crear_admision(origen, personas=2, estado="DEPARTED")

    response = client.post(url_reasignar(origen.id, admision.id), json={"destino_id": destino.id})

    assert response.status_code == 409
    assert recargar(db_session, origen).current_occupancy == 4
    assert recargar(db_session, destino).current_occupancy == 0
    assert len(admisiones(db_session)) == 1


def test_ocupacion_de_origen_inconsistente_responde_409(
    client, db_session, crear_refugio, crear_admision
):
    origen = crear_refugio(capacidad=10, ocupacion=1, estado="OPEN")
    destino = crear_refugio(capacidad=10, ocupacion=2, estado="OPEN")
    admision = crear_admision(origen, personas=3)

    response = client.post(url_reasignar(origen.id, admision.id), json={"destino_id": destino.id})

    assert response.status_code == 409
    assert "ocupación negativa" in response.json()["detail"]
    origen = recargar(db_session, origen)
    destino = recargar(db_session, destino)
    assert (origen.current_occupancy, origen.status) == (1, "OPEN")
    assert (destino.current_occupancy, destino.status) == (2, "OPEN")
    registradas = admisiones(db_session)
    assert len(registradas) == 1
    assert registradas[0].status == "ACTIVE"
    assert registradas[0].departed_at is None


@pytest.mark.parametrize(
    "armar_cuerpo",
    [
        lambda destino_id: {"destino_id": 0},
        lambda destino_id: {"destino_id": destino_id, "prioridad": "alta"},
        lambda destino_id: {},
    ],
)
def test_cuerpo_invalido_responde_422(
    client, db_session, crear_refugio, crear_admision, armar_cuerpo
):
    origen = crear_refugio(capacidad=10, ocupacion=6, estado="OPEN")
    destino = crear_refugio(capacidad=10, ocupacion=0, estado="OPEN")
    admision = crear_admision(origen, personas=2)

    response = client.post(url_reasignar(origen.id, admision.id), json=armar_cuerpo(destino.id))

    assert response.status_code == 422
    assert recargar(db_session, origen).current_occupancy == 6
    assert recargar(db_session, destino).current_occupancy == 0
    assert len(admisiones(db_session)) == 1
