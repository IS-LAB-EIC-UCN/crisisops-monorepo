"""T6.3 - Integración: búsqueda de personal por competencias especializadas (H06)."""
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from crisisops.core.database import Base
from crisisops.modules.personnel.models import Responder, ResponderSkill, Skill
from crisisops.modules.personnel.repository import PersonnelRepository
from crisisops.modules.personnel.service import PersonnelService


@pytest.fixture()
def db():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(
        engine, tables=[Responder.__table__, Skill.__table__, ResponderSkill.__table__]
    )
    with Session(engine) as session:
        for code in ["PARAMEDIC", "DRIVER", "DRONE_OPERATOR"]:
            session.add(Skill(code=code, name=code, requires_certification=False))
        session.add(Responder(id=1, name="Ana", badge_number="B-1", role="PARAMEDIC"))
        session.add(Responder(id=2, name="Beto", badge_number="B-2", role="DRIVER"))
        session.add(Responder(id=3, name="Carla", badge_number="B-3", role="PARAMEDIC"))
        session.add(
            Responder(id=4, name="Diego", badge_number="B-4", role="PARAMEDIC", is_active=False)
        )
        session.add(ResponderSkill(responder_id=1, skill_code="PARAMEDIC"))
        session.add(ResponderSkill(responder_id=1, skill_code="DRIVER"))
        session.add(ResponderSkill(responder_id=2, skill_code="DRIVER"))
        session.add(ResponderSkill(responder_id=3, skill_code="PARAMEDIC"))
        session.add(ResponderSkill(responder_id=4, skill_code="PARAMEDIC"))
        session.commit()
        yield session


def buscar(db, skills):
    responders = PersonnelRepository(db).find_active_responders_by_skills(skills)
    return sorted(r.id for r in responders)


def test_solo_aparecen_quienes_tienen_la_especialidad(db):
    assert buscar(db, ["PARAMEDIC"]) == [1, 3]


def test_varias_especialidades_exige_tenerlas_todas(db):
    assert buscar(db, ["PARAMEDIC", "DRIVER"]) == [1]


def test_personal_inactivo_no_aparece(db):
    assert 4 not in buscar(db, ["PARAMEDIC"])


def test_especialidad_que_nadie_tiene_retorna_lista_vacia(db):
    assert buscar(db, ["DRONE_OPERATOR"]) == []


def test_nueva_competencia_registrada_aparece_en_la_busqueda(db):
    assert buscar(db, ["DRONE_OPERATOR"]) == []

    PersonnelService(PersonnelRepository(db)).register_responder_skill(2, "DRONE_OPERATOR")

    assert buscar(db, ["DRONE_OPERATOR"]) == [2]
