from unittest.mock import Mock

import pytest

from crisisops.core.exceptions import DomainError
from crisisops.modules.personnel.repository import PersonnelRepository
from crisisops.modules.personnel.schemas import (
    RequisitoPerfilMision,
    RequisitosMisionEntrada,
)
from crisisops.modules.personnel.service import PersonnelService


@pytest.fixture(autouse=True)
def limpiar_almacen_requisitos():
    PersonnelRepository.limpiar_requisitos_mision()
    yield
    PersonnelRepository.limpiar_requisitos_mision()


def crear_servicio() -> PersonnelService:
    return PersonnelService(PersonnelRepository(Mock()))


def test_traducir_requisitos_riesgo_bajo():
    servicio = crear_servicio()
    entrada = RequisitosMisionEntrada(mision_id=1, nivel_riesgo="LOW")

    resultado = servicio.traducir_requisitos_mision(entrada)

    assert resultado.mision_id == 1
    assert resultado.nivel_riesgo == "LOW"
    assert set(resultado.competencias_requeridas) == {"DRIVER", "FIREFIGHTER"}
    assert resultado.dotacion_minima == 2


def test_traducir_requisitos_riesgo_medio():
    servicio = crear_servicio()
    entrada = RequisitosMisionEntrada(mision_id=2, nivel_riesgo="MEDIUM")

    resultado = servicio.traducir_requisitos_mision(entrada)

    assert set(resultado.competencias_requeridas) == {"DRIVER", "FIREFIGHTER", "PARAMEDIC"}
    assert resultado.dotacion_minima == 3


def test_traducir_requisitos_riesgo_alto():
    servicio = crear_servicio()
    entrada = RequisitosMisionEntrada(mision_id=3, nivel_riesgo="HIGH")

    resultado = servicio.traducir_requisitos_mision(entrada)

    assert set(resultado.competencias_requeridas) == {
        "DRIVER",
        "FIREFIGHTER",
        "PARAMEDIC",
        "RESCUE",
    }
    assert resultado.dotacion_minima == 6


def test_traducir_requisitos_riesgo_critico():
    servicio = crear_servicio()
    entrada = RequisitosMisionEntrada(mision_id=4, nivel_riesgo="CRITICAL")

    resultado = servicio.traducir_requisitos_mision(entrada)

    assert set(resultado.competencias_requeridas) == {
        "DRIVER",
        "FIREFIGHTER",
        "PARAMEDIC",
        "RESCUE",
        "HAZMAT",
    }
    assert resultado.dotacion_minima == 8


def test_traducir_requisitos_combina_adicionales_de_operaciones():
    servicio = crear_servicio()
    entrada = RequisitosMisionEntrada(
        mision_id=5,
        nivel_riesgo="LOW",
        requisitos_adicionales=[
            RequisitoPerfilMision(perfil="RESCUE", cantidad=2),
            RequisitoPerfilMision(perfil="DRIVER", cantidad=3),
        ],
    )

    resultado = servicio.traducir_requisitos_mision(entrada)
    mapa_perfiles = {item.perfil: item.cantidad for item in resultado.perfiles_requeridos}

    assert mapa_perfiles == {"DRIVER": 3, "FIREFIGHTER": 1, "RESCUE": 2}
    assert resultado.dotacion_minima == 6


def test_actualizar_requisitos_refleja_nuevo_escenario_de_inmediato():
    servicio = crear_servicio()
    servicio.traducir_requisitos_mision(
        RequisitosMisionEntrada(mision_id=10, nivel_riesgo="LOW")
    )

    actualizado = servicio.actualizar_requisitos_mision(
        RequisitosMisionEntrada(mision_id=10, nivel_riesgo="HIGH")
    )
    consultado = servicio.obtener_requisitos_mision(10)

    assert actualizado.nivel_riesgo == "HIGH"
    assert consultado.nivel_riesgo == "HIGH"
    assert "RESCUE" in consultado.competencias_requeridas
    assert consultado.dotacion_minima == 6


def test_nivel_riesgo_invalido_lanza_domain_error():
    servicio = crear_servicio()
    entrada = RequisitosMisionEntrada(mision_id=11, nivel_riesgo="EXTREMO")

    with pytest.raises(DomainError) as exc_info:
        servicio.traducir_requisitos_mision(entrada)

    assert "invalido" in str(exc_info.value).lower()


def test_obtener_requisitos_mision_inexistente_lanza_domain_error():
    servicio = crear_servicio()

    with pytest.raises(DomainError):
        servicio.obtener_requisitos_mision(999)


def test_requisitos_persisten_entre_instancias_distintas_del_servicio():
    servicio_request_1 = crear_servicio()
    servicio_request_1.traducir_requisitos_mision(
        RequisitosMisionEntrada(mision_id=25, nivel_riesgo="LOW")
    )

    servicio_request_2 = crear_servicio()
    servicio_request_2.actualizar_requisitos_mision(
        RequisitosMisionEntrada(mision_id=25, nivel_riesgo="HIGH")
    )

    servicio_request_3 = crear_servicio()
    consultado = servicio_request_3.obtener_requisitos_mision(25)

    assert consultado.mision_id == 25
    assert consultado.nivel_riesgo == "HIGH"
    assert consultado.dotacion_minima == 6

