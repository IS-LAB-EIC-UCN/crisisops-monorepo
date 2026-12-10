"""General: fixtures comunes de las pruebas de D, sirven a todas las HU."""

from collections.abc import Callable, Generator
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from crisisops.main import app


@pytest.fixture()
def api_con_servicio() -> Generator[Callable[[Callable], tuple[TestClient, Mock]], None, None]:
    """Cliente HTTP con un service de D cambiado por un Mock; no usa base de datos."""
    cambiadas: list[Callable] = []

    def preparar(dependencia: Callable) -> tuple[TestClient, Mock]:
        service = Mock()
        app.dependency_overrides[dependencia] = lambda: service
        cambiadas.append(dependencia)
        return TestClient(app), service

    yield preparar
    for dependencia in cambiadas:
        app.dependency_overrides.pop(dependencia, None)


@pytest.fixture()
def mision() -> SimpleNamespace:
    """Misión sin requisitos, con lo justo para armar la respuesta de la API."""
    return SimpleNamespace(
        id=7,
        operation_id=3,
        name="Traslado de agua",
        priority="HIGH",
        status="PLANNED",
        planned_start_at=None,
        planned_end_at=None,
        created_at=datetime(2026, 12, 10, 8, tzinfo=UTC),
        resource_requirements=[],
        personnel_requirements=[],
    )
