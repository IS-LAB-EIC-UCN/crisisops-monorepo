from datetime import UTC, datetime

import pytest
from sqlalchemy import create_engine, inspect
from sqlalchemy.exc import IntegrityError, StatementError
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from crisisops.core.database import Base
from crisisops.modules.personnel.models import (
    MobilizationNotification,
    MobilizationStatus,
    Responder,
)

TABLA = "mobilization_notifications"
RESPONDIDA = datetime(2026, 12, 10, 9, 0, tzinfo=UTC)


@pytest.fixture()
def engine():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(
        engine, tables=[Responder.__table__, MobilizationNotification.__table__]
    )
    yield engine
    engine.dispose()


@pytest.fixture()
def db(engine):
    with Session(engine) as session:
        session.connection().exec_driver_sql("PRAGMA foreign_keys=ON")
        session.add(Responder(id=1, name="Brigadista 1", badge_number="B-1", role="RESCUE"))
        session.commit()
        yield session


def guardar(db, **campos):
    notificacion = MobilizationNotification(**{"mission_id": 10, "responder_id": 1, **campos})
    db.add(notificacion)
    db.commit()
    db.refresh(notificacion)
    return notificacion


class TestEstructura:
    def test_columnas(self, engine):
        columnas = {c["name"]: c for c in inspect(engine).get_columns(TABLA)}
        assert set(columnas) == {
            "id",
            "mission_id",
            "responder_id",
            "response_token",
            "status",
            "created_at",
            "responded_at",
        }
        assert columnas["responded_at"]["nullable"] is True
        for obligatoria in ("mission_id", "responder_id", "response_token", "status"):
            assert columnas[obligatoria]["nullable"] is False

    def test_fk_a_responders(self, engine):
        fks = inspect(engine).get_foreign_keys(TABLA)
        assert any(
            fk["referred_table"] == "responders" and fk["constrained_columns"] == ["responder_id"]
            for fk in fks
        )

    def test_indice_por_mision(self, engine):
        indices = inspect(engine).get_indexes(TABLA)
        assert any(i["column_names"] == ["mission_id"] for i in indices)

    def test_estados_permitidos(self):
        assert {s.value for s in MobilizationStatus} == {"PENDING", "CONFIRMED", "REJECTED"}


class TestRestricciones:
    def test_valores_por_defecto(self, db):
        notificacion = guardar(db)
        assert notificacion.status == MobilizationStatus.PENDING
        assert notificacion.responded_at is None
        assert notificacion.created_at is not None
        assert len(notificacion.response_token) >= 32

    def test_tokens_unicos_por_notificacion(self, db):
        assert guardar(db).response_token != guardar(db).response_token

    def test_rechaza_token_duplicado(self, db):
        guardar(db, response_token="token-repetido")
        with pytest.raises(IntegrityError):
            guardar(db, response_token="token-repetido")
        db.rollback()

    @pytest.mark.parametrize("estado", [MobilizationStatus.CONFIRMED, MobilizationStatus.REJECTED])
    def test_respuesta_con_fecha_es_valida(self, db, estado):
        notificacion = guardar(db, status=estado, responded_at=RESPONDIDA)
        assert notificacion.status == estado

    @pytest.mark.parametrize("estado", [MobilizationStatus.CONFIRMED, MobilizationStatus.REJECTED])
    def test_rechaza_respuesta_sin_fecha(self, db, estado):
        with pytest.raises(IntegrityError):
            guardar(db, status=estado)
        db.rollback()

    def test_rechaza_pendiente_con_fecha_de_respuesta(self, db):
        with pytest.raises(IntegrityError):
            guardar(db, responded_at=RESPONDIDA)
        db.rollback()

    def test_rechaza_estado_invalido(self, db):
        with pytest.raises((StatementError, LookupError)):
            guardar(db, status="MAYBE")
        db.rollback()

    def test_rechaza_brigadista_inexistente(self, db):
        with pytest.raises(IntegrityError):
            guardar(db, responder_id=999)
        db.rollback()
