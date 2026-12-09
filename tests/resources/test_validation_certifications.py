from datetime import UTC, datetime, timedelta
from unittest.mock import Mock

import pytest

from crisisops.core.exceptions import DomainError
from crisisops.modules.personnel.models import Certification, Responder, ResponderSkill, Skill
from crisisops.modules.resources.schemas import ValidacionCertificacionIn
from crisisops.modules.resources.service import ResourcesService

URL = "/api/v1/resources"


def _cargar_operadores_prueba(db_session):
    ahora = datetime.now(UTC)

    db_session.add_all(
        [
            Skill(code="OP_GRUA", name="Operación de Grúa", requires_certification=True),
            Skill(code="OP_DRON", name="Piloto de Dron", requires_certification=True),
            Responder(
                id=1,
                name="Carlos Ruiz",
                badge_number="B-001",
                role="OPERADOR",
                is_active=True,
            ),
            Responder(
                id=2,
                name="Ana Soto",
                badge_number="B-002",
                role="OPERADOR",
                is_active=True,
            ),
            Responder(
                id=3,
                name="Luis Díaz",
                badge_number="B-003",
                role="OPERADOR",
                is_active=True,
            ),
            Responder(
                id=4,
                name="Pedro Mora",
                badge_number="B-004",
                role="OPERADOR",
                is_active=False,
            ),
            Responder(
                id=5,
                name="Sofía Vera",
                badge_number="B-005",
                role="OPERADOR",
                is_active=True,
            ),
        ]
    )
    db_session.flush()

    db_session.add_all(
        [
            ResponderSkill(responder_id=1, skill_code="OP_GRUA"),
            ResponderSkill(responder_id=2, skill_code="OP_GRUA"),
            ResponderSkill(responder_id=3, skill_code="OP_GRUA"),
            ResponderSkill(responder_id=4, skill_code="OP_GRUA"),
            ResponderSkill(responder_id=5, skill_code="OP_GRUA"),
            Certification(
                responder_id=1,
                skill_code="OP_GRUA",
                issued_at=ahora - timedelta(days=30),
                expires_at=ahora + timedelta(days=335),
            ),
            Certification(
                responder_id=3,
                skill_code="OP_GRUA",
                issued_at=ahora - timedelta(days=400),
                expires_at=ahora - timedelta(days=35),
            ),
            Certification(
                responder_id=4,
                skill_code="OP_GRUA",
                issued_at=ahora - timedelta(days=10),
                expires_at=ahora + timedelta(days=100),
            ),
            Certification(
                responder_id=5,
                skill_code="OP_GRUA",
                issued_at=ahora + timedelta(days=10),
                expires_at=ahora + timedelta(days=100),
            ),
        ]
    )
    db_session.commit()


def test_operador_con_certificacion_valida(client, db_session):
    _cargar_operadores_prueba(db_session)

    response = client.post(
        f"{URL}/validacion",
        json={"responder_id": 1, "skill_code": "OP_GRUA"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["valido"] is True
    assert body["responder_id"] == 1
    assert body["skill_code"] == "OP_GRUA"


def test_operador_sin_certificacion(client, db_session):
    _cargar_operadores_prueba(db_session)

    response = client.post(
        f"{URL}/validacion",
        json={"responder_id": 2, "skill_code": "OP_GRUA"},
    )

    assert response.status_code == 400
    assert "no cuenta con certificación" in response.json()["detail"].lower()


def test_certificacion_vencida(client, db_session):
    _cargar_operadores_prueba(db_session)

    response = client.post(
        f"{URL}/validacion",
        json={"responder_id": 3, "skill_code": "OP_GRUA"},
    )

    assert response.status_code == 400
    assert "vencida" in response.json()["detail"].lower()


def test_certificacion_aun_no_vigente(client, db_session):
    _cargar_operadores_prueba(db_session)

    response = client.post(
        f"{URL}/validacion",
        json={"responder_id": 5, "skill_code": "OP_GRUA"},
    )

    assert response.status_code == 400
    assert "no vigente" in response.json()["detail"].lower()


def test_operador_inexistente(client, db_session):
    _cargar_operadores_prueba(db_session)

    response = client.post(
        f"{URL}/validacion",
        json={"responder_id": 999, "skill_code": "OP_GRUA"},
    )

    assert response.status_code == 400
    assert "no existe" in response.json()["detail"].lower()


def test_operador_inactivo(client, db_session):
    _cargar_operadores_prueba(db_session)

    response = client.post(
        f"{URL}/validacion",
        json={"responder_id": 4, "skill_code": "OP_GRUA"},
    )

    assert response.status_code == 400
    assert "inactivo" in response.json()["detail"].lower()


def test_habilidad_incorrecta(client, db_session):
    _cargar_operadores_prueba(db_session)

    response = client.post(
        f"{URL}/validacion",
        json={"responder_id": 1, "skill_code": "OP_DRON"},
    )

    assert response.status_code == 400
    assert "no posee la habilidad" in response.json()["detail"].lower()


def test_habilidad_inexistente(client, db_session):
    _cargar_operadores_prueba(db_session)

    response = client.post(
        f"{URL}/validacion",
        json={"responder_id": 1, "skill_code": "NO_EXISTE"},
    )

    assert response.status_code == 400
    assert "no existe" in response.json()["detail"].lower()


def test_servicio_delega_en_validador_sin_usar_repositorio():
    repositorio = Mock()
    validador = Mock()
    service = ResourcesService(repositorio, validador_personal=validador)

    resultado = service.validar_certificacion_operador(
        ValidacionCertificacionIn(responder_id=7, skill_code="OP_GRUA")
    )

    validador.assert_called_once_with(7, "OP_GRUA")
    repositorio.assert_not_called()
    assert resultado.valido is True


def test_servicio_propaga_error_del_validador():
    repositorio = Mock()
    validador = Mock(side_effect=DomainError("Certificación vencida"))
    service = ResourcesService(repositorio, validador_personal=validador)

    with pytest.raises(DomainError, match="vencida"):
        service.validar_certificacion_operador(
            ValidacionCertificacionIn(responder_id=7, skill_code="OP_GRUA")
        )
