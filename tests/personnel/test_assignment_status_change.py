from datetime import UTC, datetime

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from crisisops.core.database import Base
from crisisops.core.exceptions import DomainError
from crisisops.modules.personnel.models import (
    AssignmentStatus,
    PersonnelAssignment,
    Responder,
)
from crisisops.modules.personnel.repository import PersonnelRepository
from crisisops.modules.personnel.service import PersonnelNotFoundError, PersonnelService

INICIO = datetime(2026, 12, 10, 8, 0, tzinfo=UTC)
FIN = datetime(2026, 12, 10, 16, 0, tzinfo=UTC)


@pytest.fixture()
def engine():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(
        engine, tables=[Responder.__table__, PersonnelAssignment.__table__]
    )
    yield engine
    engine.dispose()


@pytest.fixture()
def db(engine):
    with Session(engine) as session:
        session.add(Responder(id=1, name="Brigadista 1", badge_number="B-1", role="RESCUE"))
        session.commit()
        yield session


@pytest.fixture()
def repo(db):
    return PersonnelRepository(db)


@pytest.fixture()
def service(repo):
    return PersonnelService(repo)


def asignar(db, estado=AssignmentStatus.RESERVED, mision=10):
    asignacion = PersonnelAssignment(
        responder_id=1, mission_id=mision, start_at=INICIO, end_at=FIN, status=estado
    )
    db.add(asignacion)
    db.commit()
    db.refresh(asignacion)
    return asignacion


def estado_guardado(engine, assignment_id):
    with Session(engine) as otra_sesion:
        return otra_sesion.get(PersonnelAssignment, assignment_id).status


class TestRepositorio:
    def test_cambia_el_estado_y_hace_commit(self, engine, db, repo):
        asignacion = asignar(db)
        resultado = repo.change_assignment_status(asignacion.id, AssignmentStatus.ACTIVE)
        assert resultado.status == AssignmentStatus.ACTIVE
        assert estado_guardado(engine, asignacion.id) == AssignmentStatus.ACTIVE

    def test_asignacion_inexistente_retorna_none(self, repo):
        assert repo.change_assignment_status(999, AssignmentStatus.ACTIVE) is None

    def test_obtiene_asignacion_por_id(self, db, repo):
        asignacion = asignar(db)
        assert repo.get_assignment(asignacion.id).id == asignacion.id
        assert repo.get_assignment(999) is None


class TestFlujoDeOperaciones:
    def test_confirmar_reserva(self, engine, db, service):
        asignacion = asignar(db)
        service.change_assignment_status(asignacion.id, AssignmentStatus.ACTIVE)
        assert estado_guardado(engine, asignacion.id) == AssignmentStatus.ACTIVE

    def test_deshacer_confirmacion(self, engine, db, service):
        asignacion = asignar(db, AssignmentStatus.ACTIVE)
        service.change_assignment_status(asignacion.id, AssignmentStatus.RESERVED)
        assert estado_guardado(engine, asignacion.id) == AssignmentStatus.RESERVED

    def test_liberar_asignacion(self, engine, db, service):
        asignacion = asignar(db, AssignmentStatus.ACTIVE)
        service.change_assignment_status(asignacion.id, AssignmentStatus.CANCELLED)
        assert estado_guardado(engine, asignacion.id) == AssignmentStatus.CANCELLED

    def test_completar_asignacion(self, engine, db, service):
        asignacion = asignar(db, AssignmentStatus.ACTIVE)
        service.change_assignment_status(asignacion.id, AssignmentStatus.COMPLETED)
        assert estado_guardado(engine, asignacion.id) == AssignmentStatus.COMPLETED

    def test_mismo_estado_es_idempotente(self, engine, db, service):
        asignacion = asignar(db, AssignmentStatus.ACTIVE)
        service.change_assignment_status(asignacion.id, AssignmentStatus.ACTIVE)
        assert estado_guardado(engine, asignacion.id) == AssignmentStatus.ACTIVE

    def test_liberada_deja_de_bloquear_al_brigadista(self, db, repo, service):
        asignacion = asignar(db, AssignmentStatus.ACTIVE)
        inicio, fin = asignacion.start_at, asignacion.end_at
        assert repo.get_overlapping_assignments(1, inicio, fin)
        service.change_assignment_status(asignacion.id, AssignmentStatus.CANCELLED)
        assert repo.get_overlapping_assignments(1, inicio, fin) == []


class TestValidaciones:
    @pytest.mark.parametrize("estado", ["active", " CANCELLED ", "Reserved"])
    def test_acepta_texto_sin_importar_mayusculas(self, db, service, estado):
        asignacion = asignar(db)
        resultado = service.change_assignment_status(asignacion.id, estado)
        assert resultado.status == AssignmentStatus(estado.strip().upper())

    @pytest.mark.parametrize("estado", ["CONFIRMED", "", "PENDING"])
    def test_estado_invalido(self, engine, db, service, estado):
        asignacion = asignar(db)
        with pytest.raises(DomainError, match="Estado de asignación inválido"):
            service.change_assignment_status(asignacion.id, estado)
        assert estado_guardado(engine, asignacion.id) == AssignmentStatus.RESERVED

    def test_asignacion_inexistente(self, service):
        with pytest.raises(PersonnelNotFoundError):
            service.change_assignment_status(999, AssignmentStatus.ACTIVE)

    def test_no_reactiva_si_choca_con_otra_asignacion(self, engine, db, service):
        cancelada = asignar(db, AssignmentStatus.CANCELLED, mision=10)
        asignar(db, AssignmentStatus.ACTIVE, mision=20)
        with pytest.raises(DomainError, match="se solapa"):
            service.change_assignment_status(cancelada.id, AssignmentStatus.RESERVED)
        assert estado_guardado(engine, cancelada.id) == AssignmentStatus.CANCELLED

    def test_reactiva_si_no_hay_choque(self, engine, db, service):
        cancelada = asignar(db, AssignmentStatus.CANCELLED)
        service.change_assignment_status(cancelada.id, AssignmentStatus.RESERVED)
        assert estado_guardado(engine, cancelada.id) == AssignmentStatus.RESERVED
