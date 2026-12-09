from datetime import UTC, datetime
from unittest.mock import Mock

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from crisisops.core.database import Base
from crisisops.core.exceptions import DomainError
from crisisops.modules.personnel.models import (
    Certification,
    PersonnelAssignment,
    Responder,
    ResponderSkill,
    ResponderUnavailability,
    Shift,
    Skill,
)
from crisisops.modules.personnel.repository import PersonnelRepository
from crisisops.modules.personnel.service import PersonnelNotFoundError, PersonnelService

TABLAS = [
    Responder,
    Skill,
    ResponderSkill,
    Certification,
    Shift,
    PersonnelAssignment,
    ResponderUnavailability,
]


def fecha(hora: int, dia: int = 1) -> datetime:
    return datetime(2026, 12, dia, hora, 0, tzinfo=UTC)


@pytest.fixture()
def servicio():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine, tables=[t.__table__ for t in TABLAS])
    with Session(engine) as session:
        session.add(Skill(code="RESCUE", name="Rescate", requires_certification=False))
        session.add(Responder(id=1, name="Brigadista 1", badge_number="B-1", role="RESCUE"))
        session.add(ResponderSkill(responder_id=1, skill_code="RESCUE"))
        session.add(Shift(responder_id=1, start_time=fecha(0), end_time=fecha(0, dia=2)))
        session.commit()
        yield PersonnelService(PersonnelRepository(session))
    engine.dispose()


def test_registrar_indisponibilidad_valida(servicio):
    registro = servicio.registrar_indisponibilidad(
        brigadista_id=1,
        inicio=fecha(10),
        fin=fecha(14),
        motivo="licencia_medica",
    )

    assert registro.id is not None
    assert registro.brigadista_id == 1
    assert registro.motivo == "LICENCIA_MEDICA"
    assert len(servicio.listar_indisponibilidades(1)) == 1


def test_registrar_indisponibilidad_rango_invalido_lanza_error(servicio):
    with pytest.raises(DomainError):
        servicio.registrar_indisponibilidad(1, fecha(14), fecha(10), "DESCANSO")

    with pytest.raises(DomainError):
        servicio.registrar_indisponibilidad(1, fecha(10), fecha(10), "DESCANSO")

    assert servicio.listar_indisponibilidades(1) == []


def test_registrar_indisponibilidad_motivo_invalido_lanza_error(servicio):
    with pytest.raises(DomainError) as exc_info:
        servicio.registrar_indisponibilidad(1, fecha(10), fecha(12), "OTRO")

    assert "invalido" in str(exc_info.value).lower()


def test_registrar_indisponibilidad_brigadista_inexistente(servicio):
    with pytest.raises(PersonnelNotFoundError):
        servicio.registrar_indisponibilidad(999, fecha(10), fecha(12), "DESCANSO")


def test_interseccion_temporal_semiabierta_adr_001():
    servicio = PersonnelService(Mock())

    assert servicio.se_intersecta_rango(fecha(10), fecha(14), fecha(12), fecha(16)) is True
    assert servicio.se_intersecta_rango(fecha(10), fecha(14), fecha(11), fecha(13)) is True
    assert servicio.se_intersecta_rango(fecha(10), fecha(14), fecha(14), fecha(18)) is False
    assert servicio.se_intersecta_rango(fecha(10), fecha(14), fecha(6), fecha(10)) is False


def test_brigadista_con_indisponibilidad_es_descartado_aunque_tenga_turno(servicio):
    servicio.registrar_indisponibilidad(1, fecha(10), fecha(14), "EMERGENCIA_PERSONAL")

    elegibles = servicio.get_eligible_responders(["RESCUE"], fecha(11), fecha(13))

    assert elegibles == []


def test_brigadista_recupera_elegibilidad_automaticamente_al_concluir_indisponibilidad(servicio):
    servicio.registrar_indisponibilidad(1, fecha(8), fecha(10), "DESCANSO")

    elegibles_despues = servicio.get_eligible_responders(["RESCUE"], fecha(10), fecha(14))

    assert len(elegibles_despues) == 1
    assert elegibles_despues[0].id == 1


def test_filtro_disponibles_en_turno_excluye_durante_indisponibilidad_y_restablece_despues(
    servicio,
):
    servicio.registrar_indisponibilidad(1, fecha(10), fecha(12), "LICENCIA_MEDICA")

    durante = servicio.filter_available_on_shift(moment=fecha(11))
    justo_al_final = servicio.filter_available_on_shift(moment=fecha(12))
    despues = servicio.filter_available_on_shift(moment=fecha(13))

    assert durante == []
    assert len(justo_al_final) == 1
    assert len(despues) == 1


def test_indisponibilidad_parcial_al_borde_descarta_brigadista(servicio):
    servicio.registrar_indisponibilidad(1, fecha(13), fecha(16), "EMERGENCIA_PERSONAL")

    elegibles = servicio.get_eligible_responders(["RESCUE"], fecha(10), fecha(14))

    assert elegibles == []


def test_indisponibilidad_persiste_entre_instancias_del_servicio(servicio):
    servicio.registrar_indisponibilidad(1, fecha(10), fecha(14), "DESCANSO")

    otra_instancia = PersonnelService(PersonnelRepository(servicio.repository.db))

    assert otra_instancia.tiene_indisponibilidad_en_momento(1, fecha(11)) is True
    assert otra_instancia.get_eligible_responders(["RESCUE"], fecha(11), fecha(13)) == []
