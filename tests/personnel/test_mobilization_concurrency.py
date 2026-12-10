"""T10.3 - Pruebas simuladas de concurrencia ante alertas masivas de movilización (H10)."""
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from crisisops.core.database import Base
from crisisops.modules.personnel.models import (
    MobilizationNotification,
    MobilizationStatus,
    Responder,
)
from crisisops.modules.personnel.repository import PersonnelRepository
from crisisops.modules.personnel.schemas import MobilizationResponseCreate
from crisisops.modules.personnel.service import (
    MobilizationResponseConflictError,
    PersonnelService,
)

MISION = 7
BRIGADISTAS = 20


@pytest.fixture()
def engine(tmp_path):
    # Base en archivo: cada hilo abre su propia sesión, como pedidos HTTP distintos.
    engine = create_engine(
        f"sqlite:///{tmp_path / 'movilizacion.db'}",
        connect_args={"check_same_thread": False, "timeout": 30},
    )
    Base.metadata.create_all(
        engine, tables=[Responder.__table__, MobilizationNotification.__table__]
    )
    yield engine
    engine.dispose()


def alerta_masiva(engine, mision=MISION, cantidad=BRIGADISTAS):
    """Crea una notificación para cada brigadista. Retorna {id: (responder_id, token)}."""
    with Session(engine) as db:
        repo = PersonnelRepository(db)
        notificaciones = {}
        for i in range(1, cantidad + 1):
            if db.get(Responder, i) is None:
                db.add(Responder(id=i, name=f"B{i}", badge_number=f"B-{i}", role="RESCUE"))
                db.commit()
            n = repo.create_mobilization_notification(
                MobilizationNotification(mission_id=mision, responder_id=i)
            )
            notificaciones[n.id] = (i, n.response_token)
        return notificaciones


def responder(engine, responder_id, notification_id, token, decision):
    """Una respuesta = una sesión propia, como un pedido HTTP independiente."""
    with Session(engine) as db:
        servicio = PersonnelService(PersonnelRepository(db))
        try:
            n = servicio.respond_to_mobilization(
                responder_id,
                notification_id,
                MobilizationResponseCreate(response=decision, token=token),
            )
            return n.status
        except MobilizationResponseConflictError:
            return "CONFLICT"


def estados(engine, mision=MISION):
    with Session(engine) as db:
        servicio = PersonnelService(PersonnelRepository(db))
        return [n.status for n in servicio.list_mobilization_notifications(mision)]


def test_alerta_masiva_crea_una_notificacion_pendiente_por_brigadista(engine):
    notificaciones = alerta_masiva(engine)

    assert len(notificaciones) == BRIGADISTAS
    assert len({token for _, token in notificaciones.values()}) == BRIGADISTAS
    assert estados(engine) == [MobilizationStatus.PENDING] * BRIGADISTAS


def test_respuestas_simultaneas_de_toda_la_brigada_quedan_registradas(engine):
    notificaciones = alerta_masiva(engine)

    with ThreadPoolExecutor(max_workers=10) as pool:
        resultados = list(
            pool.map(
                lambda item: responder(
                    engine,
                    item[1][0],
                    item[0],
                    item[1][1],
                    "CONFIRMED" if item[1][0] % 2 else "REJECTED",
                ),
                notificaciones.items(),
            )
        )

    assert "CONFLICT" not in resultados
    final = estados(engine)
    assert final.count(MobilizationStatus.CONFIRMED) == BRIGADISTAS // 2
    assert final.count(MobilizationStatus.REJECTED) == BRIGADISTAS // 2
    assert MobilizationStatus.PENDING not in final


def test_respuestas_contradictorias_simultaneas_solo_gana_una(engine):
    notificaciones = alerta_masiva(engine, cantidad=1)
    notification_id, (responder_id, token) = next(iter(notificaciones.items()))
    decisiones = ["CONFIRMED", "REJECTED"] * 5

    with ThreadPoolExecutor(max_workers=10) as pool:
        resultados = list(
            pool.map(
                lambda d: responder(engine, responder_id, notification_id, token, d),
                decisiones,
            )
        )

    final = estados(engine)[0]
    assert final in (MobilizationStatus.CONFIRMED, MobilizationStatus.REJECTED)
    # Toda respuesta igual a la ganadora se acepta; la contraria se rechaza.
    assert all(r == final or r == "CONFLICT" for r in resultados)
    assert resultados.count("CONFLICT") == 5


def test_reintento_de_la_misma_respuesta_no_cambia_la_fecha(engine):
    notificaciones = alerta_masiva(engine, cantidad=1)
    notification_id, (responder_id, token) = next(iter(notificaciones.items()))

    responder(engine, responder_id, notification_id, token, "CONFIRMED")
    with Session(engine) as db:
        primera = db.get(MobilizationNotification, notification_id).responded_at

    responder(engine, responder_id, notification_id, token, "CONFIRMED")
    with Session(engine) as db:
        segunda = db.get(MobilizationNotification, notification_id).responded_at

    assert primera == segunda


def test_alertas_de_misiones_distintas_no_se_mezclan(engine):
    alerta_masiva(engine, mision=1, cantidad=3)
    otra = alerta_masiva(engine, mision=2, cantidad=3)

    for notification_id, (responder_id, token) in otra.items():
        responder(engine, responder_id, notification_id, token, "CONFIRMED")

    assert estados(engine, mision=1) == [MobilizationStatus.PENDING] * 3
    assert estados(engine, mision=2) == [MobilizationStatus.CONFIRMED] * 3
