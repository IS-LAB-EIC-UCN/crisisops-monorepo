import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from crisisops.core.database import Base, get_db
from crisisops.main import app
from crisisops.modules.evacuation.models import (
    Alert,
    AuditLog,
    EvacuationOrder,
    EvacuationStatus,
    EvacuationZone,
    EvacueeRecord,
    FamilyGroup,
    NotificationAttempt,
    PeopleMovement,
    Shelter,
    ShelterAdmission,
)
from crisisops.modules.evacuation.router import get_affected_zones_provider

TABLAS_EVACUACION = [
    AuditLog.__table__,
    EvacuationOrder.__table__,
    EvacuationZone.__table__,
    Alert.__table__,
    Shelter.__table__,
    PeopleMovement.__table__,
    FamilyGroup.__table__,
    EvacueeRecord.__table__,
    ShelterAdmission.__table__,
    NotificationAttempt.__table__,
]

ZONAS_AFECTADAS_POR_DEFECTO: dict[str, set[str]] = {
    "1": {"Zona Norte", "Zona Centro", "Sector Costero"},
    "2": {"Sector Industrial", "Sector Sur"},
}


@pytest.fixture()
def db_session():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine, tables=TABLAS_EVACUACION)
    session = sessionmaker(bind=engine, expire_on_commit=False)()
    yield session
    session.close()
    Base.metadata.drop_all(bind=engine, tables=TABLAS_EVACUACION)


@pytest.fixture()
def zonas_afectadas_grupo_a():
    return {k: set(v) for k, v in ZONAS_AFECTADAS_POR_DEFECTO.items()}


@pytest.fixture()
def client(db_session, zonas_afectadas_grupo_a):
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_affected_zones_provider] = (
        lambda: lambda emergency_id: zonas_afectadas_grupo_a.get(emergency_id, set())
    )
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture()
def crear_orden_evacuacion(db_session):
    def _crear(
        emergency_id: str = "1",
        estado: str = EvacuationStatus.DRAFT.value,
        personas_en_movimiento: int = 0,
    ) -> EvacuationOrder:
        orden = EvacuationOrder(
            emergency_id=emergency_id,
            status=estado,
            people_in_motion=personas_en_movimiento,
        )
        db_session.add(orden)
        db_session.commit()
        return orden

    return _crear


@pytest.fixture()
def crear_refugio(db_session):
    def _crear(capacidad: int = 10, ocupacion: int = 0, estado: str = "OPEN") -> Shelter:
        refugio = Shelter(
            name="Refugio de prueba",
            location="Zona ficticia",
            capacity=capacidad,
            current_occupancy=ocupacion,
            status=estado,
        )
        db_session.add(refugio)
        db_session.commit()
        return refugio

    return _crear


@pytest.fixture()
def crear_evacuado(db_session):
    def _crear(codigo: str = "CIV-001") -> EvacueeRecord:
        evacuado = db_session.scalar(
            select(EvacueeRecord).where(EvacueeRecord.evacuee_code == codigo)
        )
        if evacuado is None:
            evacuado = EvacueeRecord(evacuee_code=codigo)
            db_session.add(evacuado)
            db_session.commit()
        return evacuado

    return _crear


@pytest.fixture()
def crear_admision(db_session, crear_evacuado):
    def _crear(
        refugio: Shelter, personas: int = 1, codigo: str = "CIV-001", estado: str = "ACTIVE"
    ) -> ShelterAdmission:
        crear_evacuado(codigo)
        admision = ShelterAdmission(
            shelter_id=refugio.id, evacuee_code=codigo, people_count=personas, status=estado
        )
        db_session.add(admision)
        db_session.commit()
        return admision

    return _crear


@pytest.fixture()
def crear_orden(db_session):
    def _crear(estado: str = "ACTIVE") -> EvacuationOrder:
        orden = EvacuationOrder(emergency_id="EM-001", status=estado, people_in_motion=0)
        db_session.add(orden)
        db_session.commit()
        return orden

    return _crear
