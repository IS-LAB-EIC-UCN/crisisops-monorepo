from datetime import UTC, datetime

from crisisops.core.exceptions import DomainError
from crisisops.modules.personnel.models import PersonnelAssignment, Responder
from crisisops.modules.personnel.repository import PersonnelRepository
from crisisops.modules.personnel.schemas import (
    AssignmentCreate,
    RequisitoPerfilMision,
    RequisitosMisionEntrada,
    RequisitosMisionTraducidos,
)
from crisisops.shared.enums import Priority, Severity

PERFILES_POR_RIESGO: dict[Severity, dict[str, int]] = {
    Severity.LOW: {
        "DRIVER": 1,
        "FIREFIGHTER": 1,
    },
    Severity.MEDIUM: {
        "DRIVER": 1,
        "FIREFIGHTER": 1,
        "PARAMEDIC": 1,
    },
    Severity.HIGH: {
        "DRIVER": 1,
        "FIREFIGHTER": 2,
        "PARAMEDIC": 1,
        "RESCUE": 2,
    },
    Severity.CRITICAL: {
        "DRIVER": 1,
        "FIREFIGHTER": 2,
        "PARAMEDIC": 2,
        "RESCUE": 2,
        "HAZMAT": 1,
    },
}


class PersonnelService:
    """Casos de uso y reglas de negocio del módulo personnel."""

    def __init__(self, repository: PersonnelRepository):
        self.repository = repository

    def _assert_no_overlap(
        self,
        responder_id: int,
        start_time,
        end_time,
        exclude_assignment_id: int | None = None,
    ) -> None:
        """Verifica que un brigadista no tenga asignaciones activas solapadas."""

        conflicting_assignments = self.repository.get_overlapping_assignments(
            responder_id=responder_id,
            start_time=start_time,
            end_time=end_time,
            exclude_assignment_id=exclude_assignment_id,
        )

        if conflicting_assignments:
            raise DomainError(
                f"El personal con ID {responder_id} ya posee una asignación "
                "activa que se solapa en este rango horario."
            )

    def create_assignment(
        self,
        responder_id: int,
        data: AssignmentCreate,
    ) -> PersonnelAssignment:
        """Valida y crea una nueva asignación para un brigadista."""

        self._assert_no_overlap(
            responder_id,
            data.start_at,
            data.end_at,
        )

        assignment = PersonnelAssignment(
            responder_id=responder_id,
            mission_id=data.mission_id,
            start_at=data.start_at,
            end_at=data.end_at,
        )

        return self.repository.create_assignment(assignment)

    def get_eligible_responders(
        self,
        required_skills,
        start_time,
        end_time,
    ):
        """
        Retorna solamente el personal que cumple los criterios
        de elegibilidad para una misión.

        RN-4: tener un turno que cubra el período solicitado.
        RN-2: poseer todas las competencias requeridas.
        RN-3: tener certificaciones vigentes cuando sean necesarias.
        RN-1: no tener asignaciones activas solapadas.
        """

        eligible_responders = []

        responders = self.repository.get_active_responders()

        for responder in responders:

           
        
            covering_shift = self.repository.get_covering_shift(
                responder.id,
                start_time,
                end_time,
            )

            if covering_shift is None:
                continue

            skills_valid = True

           
            for required_skill in required_skills:

            
                responder_skill = self.repository.responder_has_skill(
                    responder.id,
                    required_skill,
                )

                
                if responder_skill is None:
                    skills_valid = False
                    break

                
                skill = self.repository.get_skill(required_skill)

                
                if skill is not None and skill.requires_certification:

                    certification = (
                        self.repository.get_valid_certification(
                            responder.id,
                            required_skill,
                            start_time,
                            end_time,
                        )
                    )

                    
                    if certification is None:
                        skills_valid = False
                        break
            if not skills_valid:
                continue          
            overlapping_assignments = (
                self.repository.get_overlapping_assignments(
                    responder_id=responder.id,
                    start_time=start_time,
                    end_time=end_time,
                )
            )
    
            if overlapping_assignments:
                continue

            
            eligible_responders.append(responder)
        return eligible_responders

    def filter_available_on_shift(
        self, moment: datetime | None = None
    ) -> list[Responder]:
        """Retorna el personal de turno y disponible en el momento indicado."""
        target_moment = moment or datetime.now(UTC)
        return self.repository.get_available_on_shift_responders(target_moment)

    def validate_brigade_coverage(
        self,
        responder_ids: list[int],
        required_skills: list[str],
    ) -> list[str]:
        """
        Comprueba que la brigada cubra cada competencia requerida al menos una vez.

        Retorna la lista de competencias faltantes (vacía si la brigada es apta).
        """
        missing_skills = []

        for skill in required_skills:
            covered = any(
                self.repository.responder_has_skill(responder_id, skill) is not None
                for responder_id in responder_ids
            )
            if not covered and skill not in missing_skills:
                missing_skills.append(skill)

        return missing_skills

    @staticmethod
    def _normalizar_nivel_riesgo(nivel_riesgo: str | Severity | Priority) -> Severity:
        if isinstance(nivel_riesgo, Severity):
            return nivel_riesgo
        valor = str(nivel_riesgo).strip().upper()
        try:
            return Severity(valor)
        except ValueError as err:
            raise DomainError(f"Nivel de riesgo invalido: {nivel_riesgo}.") from err

    def traducir_requisitos_mision(
        self, solicitud: RequisitosMisionEntrada
    ) -> RequisitosMisionTraducidos:
        nivel_riesgo = self._normalizar_nivel_riesgo(solicitud.nivel_riesgo)
        cantidades_por_perfil = dict(PERFILES_POR_RIESGO[nivel_riesgo])

        for requisito in solicitud.requisitos_adicionales:
            codigo_perfil = requisito.perfil.strip().upper()
            if not codigo_perfil or requisito.cantidad < 1:
                raise DomainError("Requisito adicional de personal invalido.")
            cantidades_por_perfil[codigo_perfil] = max(
                cantidades_por_perfil.get(codigo_perfil, 0),
                requisito.cantidad,
            )

        perfiles_requeridos = [
            RequisitoPerfilMision(perfil=perfil, cantidad=cantidad)
            for perfil, cantidad in cantidades_por_perfil.items()
        ]
        resultado = RequisitosMisionTraducidos(
            mision_id=solicitud.mision_id,
            nivel_riesgo=nivel_riesgo.value,
            competencias_requeridas=list(cantidades_por_perfil.keys()),
            perfiles_requeridos=perfiles_requeridos,
            dotacion_minima=sum(cantidades_por_perfil.values()),
        )
        guardado = self.repository.guardar_requisitos_mision(resultado)
        if not isinstance(guardado, RequisitosMisionTraducidos):
            PersonnelRepository(None).guardar_requisitos_mision(resultado)
        return resultado

    def actualizar_requisitos_mision(
        self, solicitud: RequisitosMisionEntrada
    ) -> RequisitosMisionTraducidos:
        return self.traducir_requisitos_mision(solicitud)

    def obtener_requisitos_mision(self, mision_id: int) -> RequisitosMisionTraducidos:
        resultado = self.repository.obtener_requisitos_mision(mision_id)
        if resultado is not None and not isinstance(resultado, RequisitosMisionTraducidos):
            resultado = PersonnelRepository(None).obtener_requisitos_mision(mision_id)
        if resultado is None:
            raise DomainError(f"No existen requisitos registrados para la mision {mision_id}.")
        return resultado

