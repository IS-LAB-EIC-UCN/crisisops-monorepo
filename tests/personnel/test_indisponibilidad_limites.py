"""T9.3 - Límites temporales de la indisponibilidad excepcional (H09)."""
from datetime import UTC, datetime
from unittest.mock import Mock

from crisisops.modules.personnel.service import PersonnelService


def fecha(hora: int) -> datetime:
    return datetime(2026, 12, 1, hora, 0, tzinfo=UTC)


def servicio_con_brigadistas(*ids):
    repo = Mock()
    repo.get_active_responders.return_value = [Mock(id=i) for i in ids]
    repo.get_covering_shift.return_value = Mock()
    repo.responder_has_skill.return_value = Mock()
    repo.get_skill.return_value = Mock(requires_certification=False)
    repo.get_overlapping_assignments.return_value = []
    repo.get_available_on_shift_responders.return_value = [Mock(id=i) for i in ids]
    return PersonnelService(repo)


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
