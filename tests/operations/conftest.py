"""Fixtures comunes de las pruebas del módulo operations (Grupo D)."""

from collections.abc import Callable, Generator
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from crisisops.core.database import Base, get_db
from crisisops.main import app
from crisisops.modules.operations.dependencies import get_missions_service, get_operations_service
from crisisops.modules.operations.models import (
    Mission,
    MissionPersonnelAssignment,
    MissionPersonnelRequirement,
    MissionResourceAssignment,
    MissionResourceRequirement,
    Operation,
    OperationLog,
)
from crisisops.modules.operations.repository.mission import MissionsRepository
from crisisops.modules.operations.repository.operation import OperationsRepository
from crisisops.modules.operations.service.mission import MissionsService
from crisisops.modules.operations.service.operation import OperationsService

# Solo se crean las tablas de este módulo; las de otros grupos no se tocan.
OPERATIONS_TABLES = [
    Operation.__table__,
    Mission.__table__,
    MissionResourceRequirement.__table__,
    MissionPersonnelRequirement.__table__,
    MissionResourceAssignment.__table__,
    MissionPersonnelAssignment.__table__,
    OperationLog.__table__,
]

# Estados de emergencia simulados de Grupo A. None = la emergencia no existe.
FAKE_EMERGENCIES: dict[int, str] = {
    1: "ACTIVE",
    2: "CLOSED",
    3: "REPORTED",
    4: "REJECTED",
}

# Catálogos simulados: tipos de recurso de Grupo B y perfiles (skills.code) de Grupo C.
FAKE_RESOURCE_TYPES: set[str] = {"IMPLEMENTO", "VEHICULO"}
FAKE_PERSONNEL_PROFILES: set[str] = {"PARAMEDIC", "DRIVER", "FIREFIGHTER"}


@pytest.fixture()
def db_session() -> Generator[Session, None, None]:
    """Sesión sobre una base SQLite en memoria, limpia en cada prueba."""
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine, tables=OPERATIONS_TABLES)
    session = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)()
    yield session
    session.close()
    Base.metadata.drop_all(bind=engine, tables=OPERATIONS_TABLES)
    engine.dispose()


@pytest.fixture()
def client(db_session: Session) -> Generator[TestClient, None, None]:
    """Cliente HTTP de la app usando la base de pruebas."""
    app.dependency_overrides[get_db] = lambda: db_session
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


class FakeEmergencyService:
    """Simula a Grupo A: devuelve el estado, None si no existe o falla si está caído."""

    def __init__(self, emergencies: dict[int, str]) -> None:
        self.emergencies = emergencies
        self.available = True

    def get_status(self, emergency_id: int) -> str | None:
        if not self.available:
            raise ConnectionError("Grupo A no disponible")
        return self.emergencies.get(emergency_id)


class FakeCatalogService:
    """Simula el catálogo de B o C: devuelve los códigos válidos o falla si está caído."""

    def __init__(self, codes: set[str], group: str) -> None:
        self.codes = codes
        self.group = group
        self.available = True

    def get_codes(self) -> set[str]:
        if not self.available:
            raise ConnectionError(f"Grupo {self.group} no disponible")
        return self.codes


@pytest.fixture()
def resource_catalog() -> FakeCatalogService:
    return FakeCatalogService(set(FAKE_RESOURCE_TYPES), "B")


@pytest.fixture()
def personnel_catalog() -> FakeCatalogService:
    return FakeCatalogService(set(FAKE_PERSONNEL_PROFILES), "C")


@pytest.fixture()
def emergency_service() -> FakeEmergencyService:
    return FakeEmergencyService(dict(FAKE_EMERGENCIES))


@pytest.fixture()
def get_emergency_status(
    emergency_service: FakeEmergencyService,
) -> Callable[[int], str | None]:
    """Función lista para pasar a OperationsService(get_emergency_status)."""
    return emergency_service.get_status


@pytest.fixture()
def api_client(
    client: TestClient,
    db_session: Session,
    get_emergency_status: Callable[[int], str | None],
    resource_catalog: FakeCatalogService,
    personnel_catalog: FakeCatalogService,
) -> TestClient:
    """Cliente HTTP cuyo service consulta a los Grupos A, B y C simulados en vez de los reales."""
    app.dependency_overrides[get_operations_service] = lambda: OperationsService(
        get_emergency_status,
        OperationsRepository(db_session),
        get_resource_types=resource_catalog.get_codes,
        get_personnel_profiles=personnel_catalog.get_codes,
    )
    app.dependency_overrides[get_missions_service] = lambda: MissionsService(
        get_emergency_status,
        MissionsRepository(db_session),
        get_resource_types=resource_catalog.get_codes,
        get_personnel_profiles=personnel_catalog.get_codes,
    )
    return client


@pytest.fixture()
def operation_count(db_session: Session) -> Callable[[], int]:
    """Cuenta operaciones guardadas; sirve para probar que no se persistió nada."""
    return lambda: db_session.query(Operation).count()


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
