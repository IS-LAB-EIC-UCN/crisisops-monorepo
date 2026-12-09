from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from crisisops.core.database import Base, get_db
from crisisops.main import app
from crisisops.modules.personnel.models import (
    Certification,
    CertificationStatus,
    PersonnelAssignment,
    Responder,
    ResponderSkill,
    Shift,
    Skill,
)
from crisisops.modules.personnel.repository import PersonnelRepository
from crisisops.modules.personnel.schemas import CertificationCreate, CertificationUpdate
from crisisops.modules.personnel.service import PersonnelNotFoundError, PersonnelService

TABLAS = [Responder, Skill, ResponderSkill, Certification, Shift, PersonnelAssignment]
RESPONDER_ID = 1
OTRO_RESPONDER_ID = 2
CERT_ID = 10
CERT_OTRO_ID = 20
AHORA = datetime.now(UTC)


def url_certificacion(responder_id, certification_id):
    return f"/api/v1/personnel/responders/{responder_id}/certifications/{certification_id}"


def url_certificaciones(responder_id):
    return f"/api/v1/personnel/responders/{responder_id}/certifications"


def cuerpo(issued_at, expires_at):
    return {"issued_at": issued_at.isoformat(), "expires_at": expires_at.isoformat()}


def normalizar(dt):
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


@pytest.fixture()
def db():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine, tables=[t.__table__ for t in TABLAS])
    with Session(engine) as session:
        session.add(Skill(code="PARAMEDIC", name="Paramédico", requires_certification=True))
        for responder_id in (RESPONDER_ID, OTRO_RESPONDER_ID):
            session.add(
                Responder(
                    id=responder_id,
                    name=f"Brigadista {responder_id}",
                    badge_number=f"B-{responder_id}",
                    role="PARAMEDIC",
                )
            )
        session.add(
            Certification(
                id=CERT_ID,
                responder_id=RESPONDER_ID,
                skill_code="PARAMEDIC",
                issued_at=AHORA - timedelta(days=400),
                expires_at=AHORA - timedelta(days=5),
            )
        )
        session.add(
            Certification(
                id=CERT_OTRO_ID,
                responder_id=OTRO_RESPONDER_ID,
                skill_code="PARAMEDIC",
                issued_at=AHORA - timedelta(days=100),
                expires_at=AHORA + timedelta(days=200),
            )
        )
        session.commit()
        yield session
    engine.dispose()


@pytest.fixture()
def service(db):
    return PersonnelService(PersonnelRepository(db))


@pytest.fixture()
def client(db):
    app.dependency_overrides[get_db] = lambda: db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


class TestCertificationUpdateSchema:
    def test_acepta_fechas_validas(self):
        data = CertificationUpdate(
            issued_at=datetime(2026, 1, 1, tzinfo=UTC),
            expires_at=datetime(2027, 1, 1, tzinfo=UTC),
        )
        assert data.expires_at > data.issued_at

    def test_rechaza_expiracion_anterior_a_emision(self):
        with pytest.raises(ValidationError) as exc:
            CertificationUpdate(
                issued_at=datetime(2027, 1, 1, tzinfo=UTC),
                expires_at=datetime(2026, 1, 1, tzinfo=UTC),
            )
        assert "posterior a la fecha de emisión" in str(exc.value)

    def test_rechaza_expiracion_igual_a_emision(self):
        fecha = datetime(2026, 6, 1, tzinfo=UTC)
        with pytest.raises(ValidationError) as exc:
            CertificationUpdate(issued_at=fecha, expires_at=fecha)
        assert "posterior a la fecha de emisión" in str(exc.value)

    def test_compara_fechas_con_distinta_zona_horaria(self):
        with pytest.raises(ValidationError):
            CertificationUpdate(
                issued_at=datetime.fromisoformat("2026-06-01T10:00:00-04:00"),
                expires_at=datetime.fromisoformat("2026-06-01T12:00:00+00:00"),
            )

    def test_compara_fecha_naive_con_fecha_con_zona(self):
        data = CertificationUpdate(
            issued_at=datetime(2026, 6, 1, 10, 0),
            expires_at=datetime(2026, 6, 1, 11, 0, tzinfo=UTC),
        )
        assert data.issued_at.tzinfo is None

    def test_rechaza_campos_faltantes(self):
        with pytest.raises(ValidationError):
            CertificationUpdate(issued_at=datetime(2026, 1, 1, tzinfo=UTC))

    def test_rechaza_fecha_invalida(self):
        with pytest.raises(ValidationError):
            CertificationUpdate(issued_at="no-es-fecha", expires_at="2027-01-01T00:00:00Z")

    def test_create_rechaza_expiracion_anterior_a_emision(self):
        with pytest.raises(ValidationError) as exc:
            CertificationCreate(
                skill_code="PARAMEDIC",
                issued_at=datetime(2027, 1, 1, tzinfo=UTC),
                expires_at=datetime(2026, 1, 1, tzinfo=UTC),
            )
        assert "posterior a la fecha de emisión" in str(exc.value)


class TestUpdateCertificationService:
    def test_renovar_certificacion_vencida_la_deja_vigente(self, service, db):
        nuevas = CertificationUpdate(
            issued_at=AHORA - timedelta(days=1), expires_at=AHORA + timedelta(days=365)
        )
        resultado = service.update_certification(RESPONDER_ID, CERT_ID, nuevas)
        assert resultado.status == CertificationStatus.VIGENTE.value
        db.expire_all()
        guardada = db.get(Certification, CERT_ID)
        assert normalizar(guardada.expires_at) == normalizar(nuevas.expires_at)
        assert normalizar(guardada.issued_at) == normalizar(nuevas.issued_at)

    def test_acortar_vigencia_la_deja_por_vencer(self, service):
        nuevas = CertificationUpdate(
            issued_at=AHORA - timedelta(days=10), expires_at=AHORA + timedelta(days=10)
        )
        resultado = service.update_certification(RESPONDER_ID, CERT_ID, nuevas)
        assert resultado.status == CertificationStatus.POR_VENCER.value

    def test_fecha_pasada_la_deja_vencida(self, service):
        nuevas = CertificationUpdate(
            issued_at=AHORA - timedelta(days=30), expires_at=AHORA - timedelta(days=1)
        )
        resultado = service.update_certification(RESPONDER_ID, CERT_ID, nuevas)
        assert resultado.status == CertificationStatus.VENCIDA.value

    def test_respeta_warning_days(self, service):
        nuevas = CertificationUpdate(
            issued_at=AHORA - timedelta(days=10), expires_at=AHORA + timedelta(days=40)
        )
        resultado = service.update_certification(RESPONDER_ID, CERT_ID, nuevas, warning_days=60)
        assert resultado.status == CertificationStatus.POR_VENCER.value

    def test_usa_fecha_de_referencia(self, service):
        nuevas = CertificationUpdate(
            issued_at=datetime(2026, 1, 1, tzinfo=UTC), expires_at=datetime(2027, 1, 1, tzinfo=UTC)
        )
        resultado = service.update_certification(
            RESPONDER_ID, CERT_ID, nuevas, reference_date=datetime(2027, 2, 1, tzinfo=UTC)
        )
        assert resultado.status == CertificationStatus.VENCIDA.value

    def test_normaliza_fechas_naive_a_utc(self, service, db):
        nuevas = CertificationUpdate(
            issued_at=datetime(2026, 1, 1, 8, 0), expires_at=datetime(2030, 1, 1, 8, 0)
        )
        resultado = service.update_certification(RESPONDER_ID, CERT_ID, nuevas)
        assert normalizar(resultado.expires_at) == datetime(2030, 1, 1, 8, 0, tzinfo=UTC)

    def test_responder_inexistente(self, service):
        nuevas = CertificationUpdate(
            issued_at=AHORA, expires_at=AHORA + timedelta(days=10)
        )
        with pytest.raises(PersonnelNotFoundError, match="999"):
            service.update_certification(999, CERT_ID, nuevas)

    def test_certificacion_inexistente(self, service):
        nuevas = CertificationUpdate(
            issued_at=AHORA, expires_at=AHORA + timedelta(days=10)
        )
        with pytest.raises(PersonnelNotFoundError, match="999"):
            service.update_certification(RESPONDER_ID, 999, nuevas)

    def test_certificacion_de_otro_brigadista(self, service, db):
        nuevas = CertificationUpdate(
            issued_at=AHORA, expires_at=AHORA + timedelta(days=10)
        )
        with pytest.raises(PersonnelNotFoundError):
            service.update_certification(RESPONDER_ID, CERT_OTRO_ID, nuevas)
        db.expire_all()
        intacta = db.get(Certification, CERT_OTRO_ID)
        assert normalizar(intacta.expires_at) > AHORA + timedelta(days=100)

    def test_listar_certificaciones_responder_inexistente(self, service):
        with pytest.raises(PersonnelNotFoundError):
            service.list_certifications(999)


class TestUpdateCertificationEndpoint:
    def test_put_actualiza_y_retorna_nuevo_estado(self, client):
        respuesta = client.put(
            url_certificacion(RESPONDER_ID, CERT_ID),
            json=cuerpo(AHORA - timedelta(days=1), AHORA + timedelta(days=365)),
        )
        assert respuesta.status_code == 200
        datos = respuesta.json()
        assert datos["id"] == CERT_ID
        assert datos["status"] == CertificationStatus.VIGENTE.value

    def test_put_se_refleja_inmediatamente_en_consultas(self, client):
        nueva_expiracion = AHORA + timedelta(days=15)
        client.put(
            url_certificacion(RESPONDER_ID, CERT_ID),
            json=cuerpo(AHORA - timedelta(days=1), nueva_expiracion),
        )
        listado = client.get(url_certificaciones(RESPONDER_ID))
        assert listado.status_code == 200
        guardada = next(c for c in listado.json() if c["id"] == CERT_ID)
        assert normalizar(datetime.fromisoformat(guardada["expires_at"])) == nueva_expiracion
        perfil = client.get(f"{url_certificaciones(RESPONDER_ID)}/profile")
        assert perfil.status_code == 200
        estado = next(c for c in perfil.json()["certifications"] if c["id"] == CERT_ID)
        assert estado["status"] == CertificationStatus.POR_VENCER.value

    def test_put_warning_days_en_query(self, client):
        respuesta = client.put(
            url_certificacion(RESPONDER_ID, CERT_ID),
            params={"warning_days": 60},
            json=cuerpo(AHORA - timedelta(days=1), AHORA + timedelta(days=40)),
        )
        assert respuesta.status_code == 200
        assert respuesta.json()["status"] == CertificationStatus.POR_VENCER.value

    def test_put_warning_days_negativo(self, client):
        respuesta = client.put(
            url_certificacion(RESPONDER_ID, CERT_ID),
            params={"warning_days": -1},
            json=cuerpo(AHORA - timedelta(days=1), AHORA + timedelta(days=40)),
        )
        assert respuesta.status_code == 422

    def test_put_expiracion_anterior_retorna_error_descriptivo(self, client, db):
        respuesta = client.put(
            url_certificacion(RESPONDER_ID, CERT_ID),
            json=cuerpo(AHORA, AHORA - timedelta(days=1)),
        )
        assert respuesta.status_code == 422
        assert "posterior a la fecha de emisión" in str(respuesta.json()["detail"])
        db.expire_all()
        intacta = db.get(Certification, CERT_ID)
        assert normalizar(intacta.expires_at) < AHORA

    def test_put_expiracion_igual_retorna_error(self, client):
        respuesta = client.put(url_certificacion(RESPONDER_ID, CERT_ID), json=cuerpo(AHORA, AHORA))
        assert respuesta.status_code == 422

    def test_put_sin_campos_retorna_422(self, client):
        respuesta = client.put(url_certificacion(RESPONDER_ID, CERT_ID), json={})
        assert respuesta.status_code == 422

    def test_put_responder_inexistente_retorna_404(self, client):
        respuesta = client.put(
            url_certificacion(999, CERT_ID),
            json=cuerpo(AHORA, AHORA + timedelta(days=10)),
        )
        assert respuesta.status_code == 404

    def test_put_certificacion_inexistente_retorna_404(self, client):
        respuesta = client.put(
            url_certificacion(RESPONDER_ID, 999),
            json=cuerpo(AHORA, AHORA + timedelta(days=10)),
        )
        assert respuesta.status_code == 404

    def test_put_certificacion_de_otro_brigadista_retorna_404(self, client):
        respuesta = client.put(
            url_certificacion(RESPONDER_ID, CERT_OTRO_ID),
            json=cuerpo(AHORA, AHORA + timedelta(days=10)),
        )
        assert respuesta.status_code == 404

    def test_post_expiracion_anterior_retorna_error_descriptivo(self, client):
        respuesta = client.post(
            url_certificaciones(RESPONDER_ID),
            json={"skill_code": "PARAMEDIC", **cuerpo(AHORA, AHORA - timedelta(days=1))},
        )
        assert respuesta.status_code == 422
        assert "posterior a la fecha de emisión" in str(respuesta.json()["detail"])

    def test_get_listado_responder_inexistente_retorna_404(self, client):
        assert client.get(url_certificaciones(999)).status_code == 404
