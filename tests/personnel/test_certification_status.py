"""T5.3 - Estado de una certificación frente a la fecha actual (H05)."""
from datetime import UTC, datetime, timedelta

from crisisops.modules.personnel.models import Certification

AHORA = datetime(2026, 12, 6, 12, 0, tzinfo=UTC)


def certificacion(issued_at, expires_at):
    return Certification(
        responder_id=1, skill_code="PARAMEDIC", issued_at=issued_at, expires_at=expires_at
    )


def test_certificacion_vigente_hoy():
    cert = certificacion(AHORA - timedelta(days=30), AHORA + timedelta(days=30))
    assert cert.is_valid_for(AHORA) is True


def test_certificacion_vencida_hoy():
    cert = certificacion(AHORA - timedelta(days=60), AHORA - timedelta(days=1))
    assert cert.is_valid_for(AHORA) is False


def test_certificacion_que_aun_no_comienza():
    cert = certificacion(AHORA + timedelta(days=1), AHORA + timedelta(days=60))
    assert cert.is_valid_for(AHORA) is False


def test_vence_justo_ahora_ya_no_es_vigente():
    cert = certificacion(AHORA - timedelta(days=30), AHORA)
    assert cert.is_valid_for(AHORA) is False


def test_emitida_justo_ahora_ya_es_vigente():
    cert = certificacion(AHORA, AHORA + timedelta(days=30))
    assert cert.is_valid_for(AHORA) is True


def test_con_la_fecha_real_de_hoy():
    hoy = datetime.now(UTC)
    vigente = certificacion(hoy - timedelta(days=1), hoy + timedelta(days=1))
    vencida = certificacion(hoy - timedelta(days=10), hoy - timedelta(days=1))
    assert vigente.is_valid_for(hoy) is True
    assert vencida.is_valid_for(hoy) is False
