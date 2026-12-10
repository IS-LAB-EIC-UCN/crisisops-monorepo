from datetime import UTC, datetime

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, field_validator, model_validator


def _to_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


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

#H06 - creacion de skill
class ResponderSkillCreate(BaseModel):
    skill_code: str = Field(min_length=1, max_length=50)

# relacion skill con responder
class ResponderSkillOut(BaseModel):
    responder_id: int
    skill_code: str

    model_config = ConfigDict(from_attributes=True)

class EligibilityQuery(BaseModel):
    start_time: datetime
    end_time: datetime
    required_skills: list[str] = Field(default_factory=list)
    critical: bool = Field(
        default=False,
        description="Misión crítica: excluye certificaciones vencidas o próximas a vencer",
    )
    warning_days: int = Field(
        default=30,
        ge=0,
        description="Días antes de la expiración en que una certificación se considera por vencer",
    )

class ResponderOut(BaseModel):
    id: int
    name: str
    badge_number: str
    role: str
    is_active: bool
    model_config = ConfigDict(from_attributes=True)


class AvailableRespondersResponse(BaseModel):
    count: int
    responders: list[ResponderOut]


class BrigadeValidationRequest(BaseModel):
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
    is_valid: bool = Field(
        ...,
        description="True si la brigada cubre todas las competencias; False en caso contrario",
    )
    missing_skills: list[str] = Field(
        default_factory=list,
        description="Lista de competencias faltantes (vacía si la cobertura es completa)",
    )


class SkillAssign(BaseModel):
    skill_code: str = Field(
        ...,
        min_length=1,
        description="Código de la competencia a asignar",
    )


class CertificationCreate(BaseModel):
    skill_code: str = Field(
        ...,
        min_length=1,
        description="Código de la competencia certificada",
    )
    issued_at: datetime = Field(
        ...,
        description="Fecha y hora de emisión de la certificación",
    )
    expires_at: datetime = Field(
        ...,
        description="Fecha y hora de expiración de la certificación",
    )

    @field_validator("skill_code")
    @classmethod
    def validate_skill_code(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("El código de competencia no puede estar vacío.")
        return cleaned

    @model_validator(mode="after")
    def validate_dates(self) -> "CertificationCreate":
        if _to_utc(self.expires_at) <= _to_utc(self.issued_at):
            raise ValueError(
                "La fecha de expiración debe ser posterior a la fecha de emisión."
            )
        return self


class CertificationUpdate(BaseModel):
    issued_at: datetime = Field(
        ...,
        description="Fecha y hora de emisión de la certificación",
    )
    expires_at: datetime = Field(
        ...,
        description="Fecha y hora de expiración de la certificación",
    )

    @model_validator(mode="after")
    def validate_dates(self) -> "CertificationUpdate":
        if _to_utc(self.expires_at) <= _to_utc(self.issued_at):
            raise ValueError(
                "La fecha de expiración debe ser posterior a la fecha de emisión."
            )
        return self


class CertificationResponse(BaseModel):
    id: int
    responder_id: int
    skill_code: str
    issued_at: datetime
    expires_at: datetime

    model_config = ConfigDict(from_attributes=True)


class CertificationValidityOut(BaseModel):
    id: int
    responder_id: int
    skill_code: str
    issued_at: datetime
    expires_at: datetime
    status: str

    model_config = ConfigDict(from_attributes=True)


class ResponderCertificationProfile(BaseModel):
    responder: ResponderOut
    certifications: list[CertificationValidityOut]
    has_certification_alerts: bool = Field(
        ...,
        description="True si alguna certificación está vencida o próxima a vencer",
    )
    eligible_for_critical_missions: bool = Field(
        ...,
        description="False si alguna certificación está vencida o próxima a vencer",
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


class IndisponibilidadCrear(BaseModel):
    inicio: datetime = Field(..., description="Inicio del periodo de indisponibilidad")
    fin: datetime = Field(..., description="Fin del periodo de indisponibilidad (excluido)")
    motivo: str = Field(
        ...,
        min_length=1,
        max_length=30,
        description="LICENCIA_MEDICA, DESCANSO o EMERGENCIA_PERSONAL",
    )
    notas: str | None = Field(default=None, max_length=255)

    @model_validator(mode="after")
    def validar_rango(self) -> "IndisponibilidadCrear":
        if _to_utc(self.fin) <= _to_utc(self.inicio):
            raise ValueError("La fecha de fin debe ser posterior a la fecha de inicio.")
        return self


class IndisponibilidadExcepcional(BaseModel):
    id: int
    brigadista_id: int
    inicio: datetime
    fin: datetime
    motivo: str
    notas: str | None = None

