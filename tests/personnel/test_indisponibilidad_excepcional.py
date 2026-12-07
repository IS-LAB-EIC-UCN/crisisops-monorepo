from datetime import UTC, datetime
from unittest.mock import Mock

import pytest

from crisisops.core.exceptions import DomainError
from crisisops.modules.personnel.service import PersonnelService


def fecha(hora: int, dia: int = 1) -> datetime:
    return datetime(2026, 12, dia, hora, 0, tzinfo=UTC)


def repo_con_brigadista_apto(brigadista_id: int = 1):
    repo = Mock()
    repo.get_active_responders.return_value = [Mock(id=brigadista_id)]
    repo.get_covering_shift.return_value = Mock()
    repo.responder_has_skill.return_value = Mock()
    repo.get_skill.return_value = Mock(requires_certification=False)
    repo.get_overlapping_assignments.return_value = []
    repo.get_available_on_shift_responders.return_value = [Mock(id=brigadista_id)]
    return repo


def test_registrar_indisponibilidad_valida():
    servicio = PersonnelService(Mock())
    registro = servicio.registrar_indisponibilidad(
        brigadista_id=1,
        inicio=fecha(10),
        fin=fecha(14),
        motivo="licencia_medica",
    )

    assert registro.brigadista_id == 1
    assert registro.motivo == "LICENCIA_MEDICA"
    assert len(servicio.listar_indisponibilidades(1)) == 1


def test_registrar_indisponibilidad_rango_invalido_lanza_error():
    servicio = PersonnelService(Mock())

    with pytest.raises(DomainError):
        servicio.registrar_indisponibilidad(1, fecha(14), fecha(10), "DESCANSO")

    with pytest.raises(DomainError):
        servicio.registrar_indisponibilidad(1, fecha(10), fecha(10), "DESCANSO")


def test_registrar_indisponibilidad_motivo_invalido_lanza_error():
    servicio = PersonnelService(Mock())

    with pytest.raises(DomainError) as exc_info:
        servicio.registrar_indisponibilidad(1, fecha(10), fecha(12), "OTRO")

    assert "invalido" in str(exc_info.value).lower()


def test_interseccion_temporal_semiabierta_adr_001():
    servicio = PersonnelService(Mock())

    assert servicio.se_intersecta_rango(fecha(10), fecha(14), fecha(12), fecha(16)) is True
    assert servicio.se_intersecta_rango(fecha(10), fecha(14), fecha(11), fecha(13)) is True
    assert servicio.se_intersecta_rango(fecha(10), fecha(14), fecha(14), fecha(18)) is False
    assert servicio.se_intersecta_rango(fecha(10), fecha(14), fecha(6), fecha(10)) is False


def test_brigadista_con_indisponibilidad_es_descartado_aunque_tenga_turno():
    repo = repo_con_brigadista_apto(1)
    servicio = PersonnelService(repo)
    servicio.registrar_indisponibilidad(1, fecha(10), fecha(14), "EMERGENCIA_PERSONAL")

    elegibles = servicio.get_eligible_responders(["RESCUE"], fecha(11), fecha(13))

    assert elegibles == []


def test_brigadista_recupera_elegibilidad_automaticamente_al_concluir_indisponibilidad():
    repo = repo_con_brigadista_apto(1)
    servicio = PersonnelService(repo)
    servicio.registrar_indisponibilidad(1, fecha(8), fecha(10), "DESCANSO")

    elegibles_despues = servicio.get_eligible_responders(["RESCUE"], fecha(10), fecha(14))

    assert len(elegibles_despues) == 1
    assert elegibles_despues[0].id == 1


def test_filtro_disponibles_en_turno_excluye_durante_indisponibilidad_y_restablece_despues():
    repo = repo_con_brigadista_apto(1)
    servicio = PersonnelService(repo)
    servicio.registrar_indisponibilidad(1, fecha(10), fecha(12), "LICENCIA_MEDICA")

    durante = servicio.filter_available_on_shift(moment=fecha(11))
    justo_al_final = servicio.filter_available_on_shift(moment=fecha(12))
    despues = servicio.filter_available_on_shift(moment=fecha(13))

    assert durante == []
    assert len(justo_al_final) == 1
    assert len(despues) == 1


def test_indisponibilidad_parcial_al_borde_descarta_brigadista():
    repo = repo_con_brigadista_apto(1)
    servicio = PersonnelService(repo)
    servicio.registrar_indisponibilidad(1, fecha(13), fecha(16), "EMERGENCIA_PERSONAL")

    elegibles = servicio.get_eligible_responders(["RESCUE"], fecha(10), fecha(14))

    assert elegibles == []
