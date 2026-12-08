from datetime import datetime

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, field_validator, model_validator


class AssignmentCreate(BaseModel):
    mission_id: int | None = None
    start_at: datetime
    end_at: datetime

class AssignmentResponse(BaseModel):
    id: int
    responder_id: int
    mission_id: int | None
    start_at: datetime
    end_at: datetime
    status: str

    model_config = ConfigDict(from_attributes=True)

class EligibilityQuery(BaseModel):
    start_time: datetime
    end_time: datetime
    required_skills: list[str] = Field(default_factory=list)

class ResponderOut(BaseModel):
    id: int
    name: str
    badge_number: str
    role: str
    is_active: bool
    model_config = ConfigDict(from_attributes=True)


class AvailableRespondersResponse(BaseModel):
    """Resultado del filtro de personal de turno y disponible (H04)."""
    count: int
    responders: list[ResponderOut]


class BrigadeValidationRequest(BaseModel):
    """Solicitud para comprobar la cobertura de competencias de una brigada (H03 - T3.1)."""
    responder_ids: list[int] = Field(
        ...,
        min_length=1,
        description="Lista de identificadores de brigadistas que conforman la brigada",
    )
    required_skills: list[str] = Field(
        ...,
        min_length=1,
        description="Lista de competencias/habilidades requeridas para la misión",
    )


class BrigadeValidationResponse(BaseModel):
    """Resultado de la validación de cobertura de brigada para los criterios de H03."""
    is_valid: bool = Field(
        ...,
        description="True si la brigada cubre todas las competencias; False en caso contrario",
    )
    missing_skills: list[str] = Field(
        default_factory=list,
        description="Lista de competencias faltantes (vacía si la cobertura es completa)",
    )


class RequisitoPerfilMision(BaseModel):
    model_config = ConfigDict(populate_by_name=True, str_strip_whitespace=True)

    perfil: str = Field(
        ...,
        min_length=1,
        max_length=100,
        validation_alias=AliasChoices("perfil", "profile"),
        description="Código del perfil o competencia exigida (catálogo del Grupo C)",
    )
    cantidad: int = Field(
        ...,
        ge=1,
        validation_alias=AliasChoices("cantidad", "quantity"),
        description="Cantidad mínima de brigadistas con el perfil",
    )

    @field_validator("perfil")
    @classmethod
    def normalizar_perfil(cls, value: str) -> str:
        return value.upper()


class RequisitosMisionEntrada(BaseModel):
    model_config = ConfigDict(populate_by_name=True, str_strip_whitespace=True)

    mision_id: int = Field(
        ...,
        ge=1,
        validation_alias=AliasChoices("mision_id", "mission_id"),
        description="Identificador de la misión en el módulo de operaciones (Grupo D)",
    )
    nivel_riesgo: str = Field(
        ...,
        min_length=1,
        max_length=20,
        validation_alias=AliasChoices("nivel_riesgo", "risk_level", "severity"),
        description="Nivel de riesgo del incidente: LOW, MEDIUM, HIGH o CRITICAL",
    )
    requisitos_adicionales: list[RequisitoPerfilMision] = Field(
        default_factory=list,
        validation_alias=AliasChoices(
            "requisitos_adicionales", "personnel_requirements", "requirements"
        ),
        description="Perfiles y dotación mínima definidos por operaciones",
    )

    @field_validator("nivel_riesgo")
    @classmethod
    def normalizar_nivel_riesgo(cls, value: str) -> str:
        return value.upper()

    @field_validator("requisitos_adicionales", mode="before")
    @classmethod
    def filtrar_requisitos_de_personal(cls, value):
        if not isinstance(value, list):
            return value
        return [item for item in value if cls._es_requisito_de_personal(item)]

    @staticmethod
    def _es_requisito_de_personal(item) -> bool:
        if not isinstance(item, dict):
            return True
        return str(item.get("type", "PERSONNEL")).strip().upper() == "PERSONNEL"

    @model_validator(mode="after")
    def validar_perfiles_unicos(self) -> "RequisitosMisionEntrada":
        perfiles = [requisito.perfil for requisito in self.requisitos_adicionales]
        duplicados = sorted({perfil for perfil in perfiles if perfiles.count(perfil) > 1})
        if duplicados:
            raise ValueError(
                f"Perfiles duplicados en los requisitos de la misión: {', '.join(duplicados)}."
            )
        return self


class RequisitosMisionTraducidos(BaseModel):
    mision_id: int
    nivel_riesgo: str
    competencias_requeridas: list[str]
    perfiles_requeridos: list[RequisitoPerfilMision]
    dotacion_minima: int

