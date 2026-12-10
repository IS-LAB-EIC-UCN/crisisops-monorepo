from unittest.mock import Mock

import pytest
from pydantic import ValidationError

from crisisops.modules.personnel.schemas import (
    RequisitoPerfilMision,
    RequisitosMisionEntrada,
    RequisitosMisionTraducidos,
)
from crisisops.modules.personnel.service import PersonnelService

SOLICITUD_OPERACIONES = {
    "mission_id": 7,
    "risk_level": "high",
    "personnel_requirements": [
        {"type": "PERSONNEL", "profile": " rescue ", "quantity": 3},
        {"type": "RESOURCE", "resource_type": "AMBULANCE", "quantity": 2},
        {"type": "PERSONNEL", "profile": "hazmat", "quantity": 1},
    ],
}


class TestRequisitoPerfilMision:
    def test_acepta_nombres_en_espanol(self):
        requisito = RequisitoPerfilMision(perfil="PARAMEDIC", cantidad=2)
        assert requisito.perfil == "PARAMEDIC"
        assert requisito.cantidad == 2

    def test_acepta_contrato_del_grupo_d(self):
        requisito = RequisitoPerfilMision.model_validate({"profile": "DRIVER", "quantity": 1})
        assert requisito.perfil == "DRIVER"
        assert requisito.cantidad == 1

    def test_normaliza_perfil(self):
        requisito = RequisitoPerfilMision(perfil="  paramedic ", cantidad=1)
        assert requisito.perfil == "PARAMEDIC"

    @pytest.mark.parametrize("perfil", ["", "   "])
    def test_rechaza_perfil_vacio(self, perfil):
        with pytest.raises(ValidationError):
            RequisitoPerfilMision(perfil=perfil, cantidad=1)

    def test_rechaza_perfil_demasiado_largo(self):
        with pytest.raises(ValidationError):
            RequisitoPerfilMision(perfil="X" * 101, cantidad=1)

    @pytest.mark.parametrize("cantidad", [0, -1])
    def test_rechaza_cantidad_menor_a_uno(self, cantidad):
        with pytest.raises(ValidationError):
            RequisitoPerfilMision(perfil="DRIVER", cantidad=cantidad)

    def test_rechaza_cantidad_no_numerica(self):
        with pytest.raises(ValidationError):
            RequisitoPerfilMision(perfil="DRIVER", cantidad="muchos")


class TestRequisitosMisionEntrada:
    def test_recibe_solicitud_del_grupo_d(self):
        entrada = RequisitosMisionEntrada.model_validate(SOLICITUD_OPERACIONES)
        assert entrada.mision_id == 7
        assert entrada.nivel_riesgo == "HIGH"
        assert [(r.perfil, r.cantidad) for r in entrada.requisitos_adicionales] == [
            ("RESCUE", 3),
            ("HAZMAT", 1),
        ]

    def test_descarta_requisitos_de_recursos(self):
        entrada = RequisitosMisionEntrada.model_validate(
            {
                "mission_id": 1,
                "risk_level": "LOW",
                "requirements": [{"type": "RESOURCE", "resource_type": "TRUCK", "quantity": 1}],
            }
        )
        assert entrada.requisitos_adicionales == []

    def test_requisito_sin_tipo_se_considera_de_personal(self):
        entrada = RequisitosMisionEntrada.model_validate(
            {
                "mission_id": 1,
                "risk_level": "LOW",
                "requirements": [{"profile": "DRIVER", "quantity": 2}],
            }
        )
        assert entrada.requisitos_adicionales[0].perfil == "DRIVER"

    def test_acepta_severity_como_nivel_de_riesgo(self):
        entrada = RequisitosMisionEntrada.model_validate({"mission_id": 3, "severity": "critical"})
        assert entrada.nivel_riesgo == "CRITICAL"

    def test_sin_requisitos_adicionales_usa_lista_vacia(self):
        entrada = RequisitosMisionEntrada(mision_id=1, nivel_riesgo="LOW")
        assert entrada.requisitos_adicionales == []

    def test_normaliza_nivel_riesgo(self):
        entrada = RequisitosMisionEntrada(mision_id=1, nivel_riesgo="  medium ")
        assert entrada.nivel_riesgo == "MEDIUM"

    @pytest.mark.parametrize("mision_id", [0, -5])
    def test_rechaza_mision_id_invalido(self, mision_id):
        with pytest.raises(ValidationError):
            RequisitosMisionEntrada(mision_id=mision_id, nivel_riesgo="LOW")

    def test_rechaza_mision_id_faltante(self):
        with pytest.raises(ValidationError):
            RequisitosMisionEntrada.model_validate({"risk_level": "LOW"})

    @pytest.mark.parametrize("nivel", ["", "   "])
    def test_rechaza_nivel_riesgo_vacio(self, nivel):
        with pytest.raises(ValidationError):
            RequisitosMisionEntrada(mision_id=1, nivel_riesgo=nivel)

    def test_rechaza_nivel_riesgo_faltante(self):
        with pytest.raises(ValidationError):
            RequisitosMisionEntrada.model_validate({"mission_id": 1})

    def test_rechaza_perfiles_duplicados(self):
        with pytest.raises(ValidationError) as exc:
            RequisitosMisionEntrada.model_validate(
                {
                    "mission_id": 1,
                    "risk_level": "LOW",
                    "requirements": [
                        {"profile": "rescue", "quantity": 1},
                        {"profile": "RESCUE ", "quantity": 2},
                    ],
                }
            )
        assert "Perfiles duplicados" in str(exc.value)
        assert "RESCUE" in str(exc.value)

    def test_rechaza_requisito_de_personal_invalido(self):
        with pytest.raises(ValidationError):
            RequisitosMisionEntrada.model_validate(
                {
                    "mission_id": 1,
                    "risk_level": "LOW",
                    "requirements": [{"type": "PERSONNEL", "profile": "DRIVER", "quantity": 0}],
                }
            )

    def test_rechaza_requisitos_que_no_son_lista(self):
        with pytest.raises(ValidationError):
            RequisitosMisionEntrada.model_validate(
                {"mission_id": 1, "risk_level": "LOW", "requirements": "DRIVER"}
            )


class TestContratoConServicio:
    def test_solicitud_de_riesgo_alto_vincula_competencias_y_dotacion(self):
        servicio = PersonnelService(Mock())
        entrada = RequisitosMisionEntrada.model_validate(SOLICITUD_OPERACIONES)
        resultado = servicio.traducir_requisitos_mision(entrada)
        assert isinstance(resultado, RequisitosMisionTraducidos)
        perfiles = {r.perfil: r.cantidad for r in resultado.perfiles_requeridos}
        assert perfiles == {
            "DRIVER": 1,
            "FIREFIGHTER": 2,
            "PARAMEDIC": 1,
            "RESCUE": 3,
            "HAZMAT": 1,
        }
        assert resultado.dotacion_minima == 8
        assert set(resultado.competencias_requeridas) == set(perfiles)

    def test_salida_es_serializable(self):
        servicio = PersonnelService(Mock())
        entrada = RequisitosMisionEntrada.model_validate(SOLICITUD_OPERACIONES)
        datos = servicio.traducir_requisitos_mision(entrada).model_dump(mode="json")
        assert datos["mision_id"] == 7
        assert datos["nivel_riesgo"] == "HIGH"
        assert isinstance(datos["perfiles_requeridos"], list)
