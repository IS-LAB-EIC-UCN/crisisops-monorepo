URL = "/api/v1/resources"

FICHA_IMPLEMENTO = {
    "nombreRecurso": "Extintor de incendio 6 kg",
    "estadoRecurso": "DISPONIBLE",
    "peso": 9.5,
    "tipoRecurso": "IMPLEMENTO",
    "tipoImplemento": "Extintor de incendio",
    "tipoUso": "Seguridad",
    "estadoFisico": "BUENO",
}

FICHA_VEHICULO = {
    "nombreRecurso": "Camioneta 4x4",
    "estadoRecurso": "DISPONIBLE",
    "peso": 2100.0,
    "tipoRecurso": "VEHICULO",
    "patente": "ABCD-12",
    "capacidad": 5,
    "modelo": "Hilux",
    "tipoVehiculo": "Camioneta",
    "anio": 2024,
    "ubicacion": "Base La Serena",
    "ultimaMantencion": "2026-10-01",
    "ancho": 1.85,
    "largo": 5.32,
    "altura": 1.81,
}


def test_sin_recursos_retorna_lista_vacia(client):
    response = client.get(f"{URL}/tipos")

    assert response.status_code == 200
    assert response.json() == []


def test_solo_implementos_retorna_sin_repetidos_y_excluye_vehiculo(client):
    assert client.post(URL, json=FICHA_IMPLEMENTO).status_code == 201
    assert (
        client.post(
            URL,
            json={**FICHA_IMPLEMENTO, "nombreRecurso": "Hacha forestal"},
        ).status_code
        == 201
    )

    response = client.get(f"{URL}/tipos")

    assert response.status_code == 200
    assert response.json() == ["IMPLEMENTO"]


def test_solo_vehiculos_retorna_sin_repetidos_y_excluye_implemento(client):
    assert client.post(URL, json=FICHA_VEHICULO).status_code == 201
    assert (
        client.post(
            URL,
            json={**FICHA_VEHICULO, "nombreRecurso": "Carro Bomba", "patente": "EFGH-34"},
        ).status_code
        == 201
    )

    response = client.get(f"{URL}/tipos")

    assert response.status_code == 200
    assert response.json() == ["VEHICULO"]


def test_ambos_tipos_registrados_retorna_lista_sin_repetidos(client):
    assert client.post(URL, json=FICHA_IMPLEMENTO).status_code == 201
    assert (
        client.post(
            URL,
            json={
                **FICHA_IMPLEMENTO,
                "nombreRecurso": "Motosierra",
                "estadoRecurso": "EN MANTENIMIENTO",
            },
        ).status_code
        == 201
    )
    assert client.post(URL, json=FICHA_VEHICULO).status_code == 201
    assert (
        client.post(
            URL,
            json={
                **FICHA_VEHICULO,
                "nombreRecurso": "Ambulancia 01",
                "patente": "IJKL-56",
                "estadoRecurso": "OUT_OF_SERVICE",
            },
        ).status_code
        == 201
    )

    response = client.get(f"{URL}/tipos")

    assert response.status_code == 200
    assert response.json() == ["IMPLEMENTO", "VEHICULO"]


def test_ruta_tipos_documentada_en_openapi(client):
    response = client.get("/openapi.json")

    assert response.status_code == 200
    rutas = response.json()["paths"]
    assert f"{URL}/tipos" in rutas
    operacion = rutas[f"{URL}/tipos"]["get"]
    assert operacion["summary"]
    assert operacion["description"]
    assert "200" in operacion["responses"]
