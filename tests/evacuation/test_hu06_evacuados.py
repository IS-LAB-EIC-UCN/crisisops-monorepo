def test_registrar_grupo_familiar(client):
    response = client.post(
        "/api/v1/evacuation/family-groups",
        json={"family_group_code": "FAM-001"},
    )

    assert response.status_code == 201
    assert response.json()["family_group_code"] == "FAM-001"


def test_rechazar_grupo_familiar_duplicado(client):
    datos = {"family_group_code": "FAM-001"}

    primera = client.post(
        "/api/v1/evacuation/family-groups",
        json=datos,
    )
    segunda = client.post(
        "/api/v1/evacuation/family-groups",
        json=datos,
    )

    assert primera.status_code == 201
    assert segunda.status_code == 409


def test_registrar_evacuado_sin_grupo(client):
    response = client.post(
        "/api/v1/evacuation/evacuees",
        json={"evacuee_code": "EVA-001"},
    )

    assert response.status_code == 201
    assert response.json()["evacuee_code"] == "EVA-001"
    assert response.json()["family_group_id"] is None


def test_rechazar_evacuado_duplicado(client):
    datos = {"evacuee_code": "EVA-001"}

    primera = client.post(
        "/api/v1/evacuation/evacuees",
        json=datos,
    )
    segunda = client.post(
        "/api/v1/evacuation/evacuees",
        json=datos,
    )

    assert primera.status_code == 201
    assert segunda.status_code == 409


def test_registrar_evacuado_con_grupo_existente(client):
    grupo = client.post(
        "/api/v1/evacuation/family-groups",
        json={"family_group_code": "FAM-001"},
    ).json()

    response = client.post(
        "/api/v1/evacuation/evacuees",
        json={
            "evacuee_code": "EVA-001",
            "family_group_id": grupo["id"],
        },
    )

    assert response.status_code == 201
    assert response.json()["family_group_id"] == grupo["id"]


def test_rechazar_evacuado_con_grupo_inexistente(client):
    response = client.post(
        "/api/v1/evacuation/evacuees",
        json={
            "evacuee_code": "EVA-001",
            "family_group_id": 999,
        },
    )

    assert response.status_code == 404


def test_asignar_evacuado_a_grupo(client):
    grupo = client.post(
        "/api/v1/evacuation/family-groups",
        json={"family_group_code": "FAM-001"},
    ).json()

    client.post(
        "/api/v1/evacuation/evacuees",
        json={"evacuee_code": "EVA-001"},
    )

    response = client.patch(
        "/api/v1/evacuation/evacuees/EVA-001/family-group",
        json={"family_group_id": grupo["id"]},
    )

    assert response.status_code == 200
    assert response.json()["family_group_id"] == grupo["id"]


def test_rechazar_asignacion_a_otro_grupo(client):
    primer_grupo = client.post(
        "/api/v1/evacuation/family-groups",
        json={"family_group_code": "FAM-001"},
    ).json()

    segundo_grupo = client.post(
        "/api/v1/evacuation/family-groups",
        json={"family_group_code": "FAM-002"},
    ).json()

    client.post(
        "/api/v1/evacuation/evacuees",
        json={
            "evacuee_code": "EVA-001",
            "family_group_id": primer_grupo["id"],
        },
    )

    response = client.patch(
        "/api/v1/evacuation/evacuees/EVA-001/family-group",
        json={"family_group_id": segundo_grupo["id"]},
    )

    assert response.status_code == 409


def test_asignacion_repetida_al_mismo_grupo(client):
    grupo = client.post(
        "/api/v1/evacuation/family-groups",
        json={"family_group_code": "FAM-001"},
    ).json()

    client.post(
        "/api/v1/evacuation/evacuees",
        json={"evacuee_code": "EVA-001"},
    )

    primera = client.patch(
        "/api/v1/evacuation/evacuees/EVA-001/family-group",
        json={"family_group_id": grupo["id"]},
    )

    segunda = client.patch(
        "/api/v1/evacuation/evacuees/EVA-001/family-group",
        json={"family_group_id": grupo["id"]},
    )

    assert primera.status_code == 200
    assert segunda.status_code == 200


def test_asignar_evacuado_inexistente_responde_404(client):
    grupo = client.post(
        "/api/v1/evacuation/family-groups",
        json={"family_group_code": "FAM-001"},
    ).json()

    response = client.patch(
        "/api/v1/evacuation/evacuees/EVA-404/family-group",
        json={"family_group_id": grupo["id"]},
    )

    assert response.status_code == 404
    assert "no está registrado" in response.json()["detail"]


def test_datos_invalidos_responden_422(client):
    sin_codigo = client.post("/api/v1/evacuation/evacuees", json={})
    campo_extra = client.post(
        "/api/v1/evacuation/evacuees",
        json={"evacuee_code": "EVA-001", "nombre": "Juan"},
    )
    grupo_invalido = client.post(
        "/api/v1/evacuation/evacuees",
        json={"evacuee_code": "EVA-001", "family_group_id": 0},
    )

    assert sin_codigo.status_code == 422
    assert campo_extra.status_code == 422
    assert grupo_invalido.status_code == 422
