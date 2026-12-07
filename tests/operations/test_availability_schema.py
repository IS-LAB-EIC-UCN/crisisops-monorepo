"""Pruebas del esquema de respuesta de disponibilidad de una misión (HU-03, #31)."""

import pytest
from pydantic import ValidationError

from crisisops.modules.operations.schemas.availability import MissionAvailabilityResponse


def requisito_de_recurso(required_quantity: int, available_quantity: int) -> dict:
    return {
        "type": "RESOURCE",
        "requirement_id": 11,
        "resource_type": "VEHICULO",
        "required_quantity": required_quantity,
        "available_quantity": available_quantity,
        "is_available": available_quantity >= required_quantity,
    }


def test_respuesta_distingue_requisitos_de_recurso_y_de_personal() -> None:
    personal = {
        "type": "PERSONNEL",
        "requirement_id": 12,
        "profile": "PARAMEDIC",
        "required_quantity": 1,
        "available_quantity": 1,
        "is_available": True,
    }

    response = MissionAvailabilityResponse.model_validate(
        {
            "mission_id": 7,
            "ready_to_reserve": False,
            "requirements": [requisito_de_recurso(2, 1), personal],
        }
    )

    data = response.model_dump(mode="json")
    assert data["requirements"][0]["resource_type"] == "VEHICULO"
    assert data["requirements"][1]["profile"] == "PARAMEDIC"
    assert data["ready_to_reserve"] is False


def test_respuesta_explica_una_mision_sin_requisitos() -> None:
    response = MissionAvailabilityResponse(
        mission_id=7,
        ready_to_reserve=False,
        reason="La misión no tiene requisitos.",
    )

    assert response.requirements == []
    assert response.reason == "La misión no tiene requisitos."


@pytest.mark.parametrize(
    ("required_quantity", "available_quantity"),
    [
        (1, -1),
        (0, 1),
    ],
)
def test_respuesta_rechaza_cantidades_invalidas(required_quantity, available_quantity) -> None:
    data = {
        "mission_id": 7,
        "ready_to_reserve": False,
        "requirements": [requisito_de_recurso(required_quantity, available_quantity)],
    }

    with pytest.raises(ValidationError):
        MissionAvailabilityResponse.model_validate(data)
