"""T9.3 - Límites temporales de la indisponibilidad excepcional (H09)."""
from datetime import UTC, datetime

from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from crisisops.core.database import Base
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
from crisisops.modules.personnel.service import PersonnelService

TABLAS = [
    Responder,
    Skill,
    ResponderSkill,
    Certification,
    Shift,
    PersonnelAssignment,
    ResponderUnavailability,
]


def fecha(hora: int) -> datetime:
    return datetime(2026, 12, 1, hora, 0, tzinfo=UTC)


def servicio_con_brigadistas(*ids):
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine, tables=[t.__table__ for t in TABLAS])
    session = Session(engine)
    session.add(Skill(code="RESCUE", name="Rescate", requires_certification=False))
    for responder_id in ids:
        session.add(
            Responder(
                id=responder_id,
                name=f"Brigadista {responder_id}",
                badge_number=f"B-{responder_id}",
                role="RESCUE",
            )
        )
        session.add(ResponderSkill(responder_id=responder_id, skill_code="RESCUE"))
        session.add(
            Shift(
                responder_id=responder_id,
                start_time=datetime(2026, 12, 1, 0, 0, tzinfo=UTC),
                end_time=datetime(2026, 12, 2, 0, 0, tzinfo=UTC),
            )
        )
    session.commit()
    return PersonnelService(PersonnelRepository(session))


def elegibles(servicio, inicio, fin):
    return [r.id for r in servicio.get_eligible_responders(["RESCUE"], inicio, fin)]


def test_indisponibilidad_que_empieza_justo_al_terminar_la_mision_no_descarta():
    servicio = servicio_con_brigadistas(1)
    servicio.registrar_indisponibilidad(1, fecha(14), fecha(18), "DESCANSO")

    assert elegibles(servicio, fecha(10), fecha(14)) == [1]


def test_indisponibilidad_que_cubre_toda_la_mision_descarta():
    servicio = servicio_con_brigadistas(1)
    servicio.registrar_indisponibilidad(1, fecha(8), fecha(20), "LICENCIA_MEDICA")

    assert elegibles(servicio, fecha(10), fecha(14)) == []


def test_indisponibilidad_corta_dentro_de_la_mision_descarta():
    servicio = servicio_con_brigadistas(1)
    servicio.registrar_indisponibilidad(1, fecha(11), fecha(12), "EMERGENCIA_PERSONAL")

    assert elegibles(servicio, fecha(10), fecha(14)) == []


def test_varias_indisponibilidades_basta_una_que_choque():
    servicio = servicio_con_brigadistas(1)
    servicio.registrar_indisponibilidad(1, fecha(6), fecha(8), "DESCANSO")
    servicio.registrar_indisponibilidad(1, fecha(13), fecha(15), "DESCANSO")

    assert elegibles(servicio, fecha(10), fecha(14)) == []


def test_indisponibilidad_de_un_brigadista_no_afecta_a_otro():
    servicio = servicio_con_brigadistas(1, 2)
    servicio.registrar_indisponibilidad(1, fecha(10), fecha(14), "LICENCIA_MEDICA")

    assert elegibles(servicio, fecha(10), fecha(14)) == [2]


def test_en_el_instante_exacto_de_inicio_ya_esta_indisponible():
    servicio = servicio_con_brigadistas(1)
    servicio.registrar_indisponibilidad(1, fecha(10), fecha(12), "DESCANSO")

    assert servicio.filter_available_on_shift(moment=fecha(10)) == []


def test_fechas_sin_zona_horaria_se_tratan_como_utc():
    servicio = servicio_con_brigadistas(1)
    servicio.registrar_indisponibilidad(
        1, datetime(2026, 12, 1, 10), datetime(2026, 12, 1, 12), "DESCANSO"
    )

    assert servicio.tiene_indisponibilidad_en_momento(1, fecha(11)) is True
    assert servicio.tiene_indisponibilidad_en_momento(1, fecha(12)) is False
