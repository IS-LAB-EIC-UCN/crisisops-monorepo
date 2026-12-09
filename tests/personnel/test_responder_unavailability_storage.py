from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import create_engine, inspect
from sqlalchemy.exc import IntegrityError, StatementError
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from crisisops.core.database import Base
from crisisops.modules.personnel.models import (
    Responder,
    ResponderUnavailability,
    UnavailabilityReason,
)
from crisisops.modules.personnel.repository import PersonnelRepository

INICIO = datetime(2026, 12, 10, 8, 0, tzinfo=UTC)
FIN = datetime(2026, 12, 12, 8, 0, tzinfo=UTC)


@pytest.fixture()
def engine():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    with engine.connect() as connection:
        connection.exec_driver_sql("PRAGMA foreign_keys=ON")
    Base.metadata.create_all(
        engine, tables=[Responder.__table__, ResponderUnavailability.__table__]
    )
    yield engine
    engine.dispose()


@pytest.fixture()
def db(engine):
    with Session(engine) as session:
        session.connection().exec_driver_sql("PRAGMA foreign_keys=ON")
        for responder_id in (1, 2):
            session.add(
                Responder(
                    id=responder_id,
                    name=f"Brigadista {responder_id}",
                    badge_number=f"B-{responder_id}",
                    role="PARAMEDIC",
                )
            )
        session.commit()
        yield session


@pytest.fixture()
def repo(db):
    return PersonnelRepository(db)


def nueva(responder_id=1, starts_at=INICIO, ends_at=FIN, reason=UnavailabilityReason.DESCANSO):
    return ResponderUnavailability(
        responder_id=responder_id, starts_at=starts_at, ends_at=ends_at, reason=reason
    )


class TestEstructura:
    def test_tabla_tiene_columnas_esperadas(self, engine):
        columnas = {c["name"]: c for c in inspect(engine).get_columns("responder_unavailabilities")}
        assert set(columnas) == {
            "id",
            "responder_id",
            "starts_at",
            "ends_at",
            "reason",
            "notes",
            "created_at",
        }
        assert columnas["notes"]["nullable"] is True
        for obligatoria in ("responder_id", "starts_at", "ends_at", "reason", "created_at"):
            assert columnas[obligatoria]["nullable"] is False

    def test_tabla_tiene_fk_a_responders(self, engine):
        fks = inspect(engine).get_foreign_keys("responder_unavailabilities")
        assert any(
            fk["referred_table"] == "responders" and fk["constrained_columns"] == ["responder_id"]
            for fk in fks
        )

    def test_tabla_tiene_indice_por_brigadista_y_periodo(self, engine):
        indices = inspect(engine).get_indexes("responder_unavailabilities")
        assert any(
            i["name"] == "ix_unavailability_responder_period"
            and i["column_names"] == ["responder_id", "starts_at", "ends_at"]
            for i in indices
        )

    def test_motivos_permitidos(self):
        assert {m.value for m in UnavailabilityReason} == {
            "LICENCIA_MEDICA",
            "DESCANSO",
            "EMERGENCIA_PERSONAL",
        }


class TestRestricciones:
    def test_guarda_registro_valido(self, repo):
        guardada = repo.save_unavailability(nueva(reason=UnavailabilityReason.LICENCIA_MEDICA))
        assert guardada.id is not None
        assert guardada.reason == UnavailabilityReason.LICENCIA_MEDICA
        assert guardada.created_at is not None
        assert guardada.notes is None

    def test_guarda_notas(self, repo):
        registro = nueva()
        registro.notes = "Reposo indicado por 48 horas"
        assert repo.save_unavailability(registro).notes == "Reposo indicado por 48 horas"

    def test_rechaza_fin_anterior_a_inicio(self, repo, db):
        with pytest.raises(IntegrityError):
            repo.save_unavailability(nueva(starts_at=FIN, ends_at=INICIO))
        db.rollback()

    def test_rechaza_fin_igual_a_inicio(self, repo, db):
        with pytest.raises(IntegrityError):
            repo.save_unavailability(nueva(starts_at=INICIO, ends_at=INICIO))
        db.rollback()

    def test_rechaza_brigadista_inexistente(self, repo, db):
        with pytest.raises(IntegrityError):
            repo.save_unavailability(nueva(responder_id=999))
        db.rollback()

    def test_rechaza_motivo_invalido(self, repo, db):
        with pytest.raises((StatementError, LookupError)):
            repo.save_unavailability(nueva(reason="VACACIONES"))
        db.rollback()

    @pytest.mark.parametrize("campo", ["starts_at", "ends_at", "reason"])
    def test_rechaza_campos_obligatorios_nulos(self, repo, db, campo):
        registro = nueva()
        setattr(registro, campo, None)
        with pytest.raises(IntegrityError):
            repo.save_unavailability(registro)
        db.rollback()

    def test_relacion_con_brigadista(self, repo, db):
        repo.save_unavailability(nueva())
        responder = db.get(Responder, 1)
        assert [u.reason for u in responder.unavailabilities] == [UnavailabilityReason.DESCANSO]


class TestConsultas:
    def test_lista_por_brigadista_ordenado(self, repo):
        repo.save_unavailability(nueva(starts_at=FIN, ends_at=FIN + timedelta(days=1)))
        repo.save_unavailability(nueva())
        repo.save_unavailability(nueva(responder_id=2))
        resultado = repo.get_responder_unavailabilities(1)
        assert [u.starts_at.replace(tzinfo=UTC) for u in resultado] == [INICIO, FIN]

    def test_lista_vacia_sin_registros(self, repo):
        assert repo.get_responder_unavailabilities(1) == []

    @pytest.mark.parametrize(
        ("inicio", "fin"),
        [
            (INICIO - timedelta(hours=1), INICIO + timedelta(hours=1)),
            (FIN - timedelta(hours=1), FIN + timedelta(hours=1)),
            (INICIO + timedelta(hours=1), FIN - timedelta(hours=1)),
            (INICIO - timedelta(days=1), FIN + timedelta(days=1)),
        ],
    )
    def test_detecta_solapamiento(self, repo, inicio, fin):
        repo.save_unavailability(nueva())
        assert len(repo.get_overlapping_unavailabilities(1, inicio, fin)) == 1

    @pytest.mark.parametrize(
        ("inicio", "fin"),
        [
            (INICIO - timedelta(hours=2), INICIO),
            (FIN, FIN + timedelta(hours=2)),
            (FIN + timedelta(days=1), FIN + timedelta(days=2)),
        ],
    )
    def test_limites_no_se_consideran_solapamiento(self, repo, inicio, fin):
        repo.save_unavailability(nueva())
        assert repo.get_overlapping_unavailabilities(1, inicio, fin) == []

    def test_solapamiento_solo_del_brigadista_consultado(self, repo):
        repo.save_unavailability(nueva(responder_id=2))
        assert repo.get_overlapping_unavailabilities(1, INICIO, FIN) == []

    def test_ids_no_disponibles_en_rango(self, repo):
        repo.save_unavailability(nueva(responder_id=1))
        repo.save_unavailability(
            nueva(
                responder_id=2,
                starts_at=FIN + timedelta(days=5),
                ends_at=FIN + timedelta(days=6),
            )
        )
        assert repo.get_unavailable_responder_ids(INICIO, FIN) == {1}

    def test_periodo_concluido_no_bloquea(self, repo):
        repo.save_unavailability(nueva())
        despues = FIN + timedelta(minutes=1)
        assert repo.get_unavailable_responder_ids(despues, despues + timedelta(hours=8)) == set()


class TestMetodosDelModelo:
    def test_overlaps(self):
        registro = nueva()
        assert registro.overlaps(INICIO + timedelta(hours=1), FIN + timedelta(hours=1))
        assert not registro.overlaps(FIN, FIN + timedelta(hours=1))

    def test_overlaps_rango_invalido(self):
        with pytest.raises(ValueError):
            nueva().overlaps(FIN, INICIO)

    def test_is_active_at(self):
        registro = nueva()
        assert registro.is_active_at(INICIO)
        assert registro.is_active_at(FIN - timedelta(seconds=1))
        assert not registro.is_active_at(FIN)
        assert not registro.is_active_at(INICIO - timedelta(seconds=1))
