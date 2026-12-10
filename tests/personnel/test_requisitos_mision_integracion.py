"""T8.3 - Integración: requisitos de misión del Grupo D sincronizados con personal (H08)."""
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from crisisops.core.database import Base
from crisisops.modules.operations.schemas.hu02_requirement import (
    PersonnelRequirementCreate,
    ResourceRequirementCreate,
)
from crisisops.modules.personnel.models import Responder, ResponderSkill, Skill
from crisisops.modules.personnel.repository import PersonnelRepository
from crisisops.modules.personnel.schemas import RequisitosMisionEntrada
from crisisops.modules.personnel.service import PersonnelService


@pytest.fixture(autouse=True)
def limpiar_requisitos():
    PersonnelRepository.limpiar_requisitos_mision()
    yield
    PersonnelRepository.limpiar_requisitos_mision()


def solicitud_del_grupo_d(mision_id, severidad, requisitos):
    """Arma la solicitud tal como la enviaría el módulo de operaciones (Grupo D)."""
    return RequisitosMisionEntrada.model_validate(
        {
            "mission_id": mision_id,
            "severity": severidad,
            "requirements": [r.model_dump(mode="json") for r in requisitos],
        }
    )


def servicio():
    return PersonnelService(PersonnelRepository(None))


def test_requisitos_creados_por_el_grupo_d_llegan_a_personal():
    solicitud = solicitud_del_grupo_d(
        7,
        "HIGH",
        [
            PersonnelRequirementCreate(profile="drone_operator", quantity=2),
            ResourceRequirementCreate(resource_type="AMBULANCE", quantity=1),
        ],
    )

    resultado = servicio().traducir_requisitos_mision(solicitud)

    assert "DRONE_OPERATOR" in resultado.competencias_requeridas
    assert "AMBULANCE" not in resultado.competencias_requeridas
    assert resultado.dotacion_minima == 8  # 6 del riesgo HIGH + 2 drones


def test_requisitos_guardados_se_pueden_consultar_desde_otra_instancia():
    solicitud = solicitud_del_grupo_d(
        7, "MEDIUM", [PersonnelRequirementCreate(profile="PARAMEDIC", quantity=3)]
    )
    servicio().traducir_requisitos_mision(solicitud)

    guardado = servicio().obtener_requisitos_mision(7)

    assert guardado.nivel_riesgo == "MEDIUM"
    assert {"perfil": "PARAMEDIC", "cantidad": 3} in [
        p.model_dump() for p in guardado.perfiles_requeridos
    ]


def test_cambio_de_complejidad_en_el_grupo_d_se_refleja_de_inmediato():
    svc = servicio()
    svc.traducir_requisitos_mision(solicitud_del_grupo_d(7, "LOW", []))

    svc.actualizar_requisitos_mision(solicitud_del_grupo_d(7, "CRITICAL", []))

    assert svc.obtener_requisitos_mision(7).nivel_riesgo == "CRITICAL"
    assert "HAZMAT" in svc.obtener_requisitos_mision(7).competencias_requeridas


def test_misiones_distintas_no_se_mezclan():
    svc = servicio()
    svc.traducir_requisitos_mision(solicitud_del_grupo_d(1, "LOW", []))
    svc.traducir_requisitos_mision(solicitud_del_grupo_d(2, "CRITICAL", []))

    assert svc.obtener_requisitos_mision(1).nivel_riesgo == "LOW"
    assert svc.obtener_requisitos_mision(2).nivel_riesgo == "CRITICAL"


def test_competencias_traducidas_sirven_para_validar_una_brigada():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(
        engine, tables=[Responder.__table__, Skill.__table__, ResponderSkill.__table__]
    )
    with Session(engine) as db:
        for code in ["DRIVER", "FIREFIGHTER"]:
            db.add(Skill(code=code, name=code, requires_certification=False))
        db.add(Responder(id=1, name="Ana", badge_number="B-1", role="DRIVER"))
        db.add(ResponderSkill(responder_id=1, skill_code="DRIVER"))
        db.commit()

        svc = PersonnelService(PersonnelRepository(db))
        requisitos = svc.traducir_requisitos_mision(solicitud_del_grupo_d(7, "LOW", []))

        faltantes = svc.validate_brigade_coverage([1], requisitos.competencias_requeridas)

    assert faltantes == ["FIREFIGHTER"]
