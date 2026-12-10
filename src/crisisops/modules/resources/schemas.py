"""Esquemas Pydantic públicos del módulo.

Los contratos consumidos por otros módulos deben mantenerse pequeños,
explícitos y versionables.
"""
import re
from datetime import date
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

# Límite de una columna INTEGER en PostgreSQL: un valor mayor haría fallar el INSERT.
ENTERO_MAXIMO_BD = 2_147_483_647

# Un texto obligatorio con solo espacios se considera vacío.
TextoObligatorio = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)
]


class ResourceStatus(StrEnum):
    DISPONIBLE = "DISPONIBLE"
    RESERVED = "RESERVED"
    DEPLOYED = "DEPLOYED"
    MAINTENANCE = "MAINTENANCE"
    EN_MANTENIMIENTO = "EN MANTENIMIENTO"
    OUT_OF_SERVICE = "OUT_OF_SERVICE"


class ResourceType(StrEnum):
    IMPLEMENTO = "IMPLEMENTO"
    VEHICULO = "VEHICULO"


class ResourceBaseOut(BaseModel):
    idRecurso: int = Field(validation_alias="id")
    nombreRecurso: str = Field(validation_alias="name")
    fechaIngreso: date = Field(validation_alias="fecha_ingreso")
    estadoRecurso: str = Field(validation_alias="estado_recurso")
    peso: float
    tipoRecurso: Literal["IMPLEMENTO", "VEHICULO"] = "IMPLEMENTO"

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    @property
    def id(self) -> int:
        return self.idRecurso


class ImplementoOut(ResourceBaseOut):
    tipoRecurso: Literal["IMPLEMENTO"] = "IMPLEMENTO"
    tipoImplemento: str = Field(validation_alias="tipo_implemento")
    anio: int = Field(validation_alias="año")
    tipoUso: str = Field(validation_alias="tipo_uso")
    estadoFisico: str = Field(validation_alias="estado_fisico")


class VehiculoOut(ResourceBaseOut):
    tipoRecurso: Literal["VEHICULO"] = "VEHICULO"
    patente: str
    capacidad: int
    modelo: str
    tipoVehiculo: str = Field(validation_alias="tipo_vehiculo")
    anio: int = Field(validation_alias="año")
    ubicacion: str
    ultimaMantencion: date = Field(validation_alias="ultima_mantencion")
    ancho: float
    largo: float
    altura: float


class CambioEstadoOut(BaseModel):
    idRecurso: int
    nombreRecurso: str
    estadoAnterior: str
    estadoActual: str


class LiberacionIn(BaseModel):
    requiereMantenimiento: bool = False

    model_config = ConfigDict(extra="forbid")


class RecursoBaseIn(BaseModel):
    nombreRecurso: TextoObligatorio
    estadoRecurso: ResourceStatus
    peso: float = Field(gt=0)


class ImplementoIn(RecursoBaseIn):
    tipoRecurso: Literal["IMPLEMENTO"]
    tipoImplemento: TextoObligatorio
    tipoUso: TextoObligatorio
    estadoFisico: TextoObligatorio
    anio: int | None = Field(default=None, ge=1900, le=ENTERO_MAXIMO_BD)


class VehiculoIn(RecursoBaseIn):
    tipoRecurso: Literal["VEHICULO"]
    patente: Annotated[
        str, StringConstraints(strip_whitespace=True, to_upper=True, min_length=1, max_length=20)
    ]
    capacidad: int = Field(ge=1, le=ENTERO_MAXIMO_BD)
    modelo: TextoObligatorio
    tipoVehiculo: TextoObligatorio
    anio: int = Field(ge=1900)
    ubicacion: TextoObligatorio
    ultimaMantencion: date
    ancho: float = Field(gt=0)
    largo: float = Field(gt=0)
    altura: float = Field(gt=0)

    @field_validator("patente")
    @classmethod
    def normalizar_patente(cls, valor: str) -> str:
        # AB-CD-12, "ab cd 12" y ABCD12 son la misma patente: se guarda sin separadores.
        normalizada = re.sub(r"[\s.\-]", "", valor)
        if not normalizada:
            raise ValueError("La patente debe tener letras o números")
        return normalizada

    @field_validator("anio")
    @classmethod
    def anio_no_futuro(cls, valor: int) -> int:
        # Se acepta el modelo del próximo año, que se vende desde mediados del año actual.
        maximo = date.today().year + 1
        if valor > maximo:
            raise ValueError(f"El año del vehículo no puede ser posterior a {maximo}")
        return valor

    @field_validator("ultimaMantencion")
    @classmethod
    def mantencion_no_futura(cls, valor: date) -> date:
        if valor > date.today():
            raise ValueError("La última mantención no puede ser una fecha futura")
        return valor


RecursoIn = Annotated[ImplementoIn | VehiculoIn, Field(discriminator="tipoRecurso")]
ResourceDetailOut = ImplementoOut | VehiculoOut | ResourceBaseOut


class ValidacionCertificacionIn(BaseModel):
    responder_id: int = Field(gt=0, description="ID del operador a validar")
    skill_code: str = Field(
        min_length=1,
        max_length=50,
        description="Código de la habilidad requerida",
    )


class ValidacionCertificacionOut(BaseModel):
    valido: bool
    responder_id: int
    skill_code: str
    mensaje: str


class ReservaRecursoIn(BaseModel):
    mission_id: int | None = Field(
        default=None, gt=0, description="ID de la misión asociada (opcional)"
    )


class ReservaRecursoOut(BaseModel):
    idRecurso: int = Field(validation_alias="id")
    nombreRecurso: str = Field(validation_alias="name")
    estadoAnterior: str
    estadoRecurso: str = Field(validation_alias="estado_recurso")
    mensaje: str

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)