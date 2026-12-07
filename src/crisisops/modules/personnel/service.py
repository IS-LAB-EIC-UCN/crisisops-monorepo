from datetime import UTC, datetime

from crisisops.core.exceptions import DomainError
from crisisops.modules.personnel.models import PersonnelAssignment, Responder
from crisisops.modules.personnel.repository import PersonnelRepository
from crisisops.modules.personnel.schemas import AssignmentCreate, IndisponibilidadExcepcional

MOTIVOS_INDISPONIBILIDAD = {
    "LICENCIA_MEDICA",
    "DESCANSO",
    "EMERGENCIA_PERSONAL",
}


class PersonnelService:
    """Casos de uso y reglas de negocio del módulo personnel."""

    def __init__(self, repository: PersonnelRepository):
        self.repository = repository
        self._indisponibilidades: dict[int, list[IndisponibilidadExcepcional]] = {}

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

            if self.tiene_indisponibilidad_en_rango(responder.id, start_time, end_time):
                continue

            eligible_responders.append(responder)
        return eligible_responders

    def filter_available_on_shift(
        self, moment: datetime | None = None
    ) -> list[Responder]:
        """Retorna el personal de turno y disponible en el momento indicado."""
        target_moment = moment or datetime.now(UTC)
        responders = self.repository.get_available_on_shift_responders(target_moment)
        filtrados = []
        for responder in responders:
            responder_id = getattr(responder, "id", None)
            if responder_id is not None and self.tiene_indisponibilidad_en_momento(
                responder_id, target_moment
            ):
                continue
            filtrados.append(responder)
        return filtrados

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
    def _a_utc(fecha: datetime) -> datetime:
        if fecha.tzinfo is None:
            return fecha.replace(tzinfo=UTC)
        return fecha.astimezone(UTC)

    def _obtener_indisponibilidades_brigadista(
        self, brigadista_id: int
    ) -> list[IndisponibilidadExcepcional]:
        registros = list(self._indisponibilidades.get(brigadista_id, []))
        metodo_repo = getattr(self.repository, "obtener_indisponibilidades", None)
        if callable(metodo_repo):
            desde_repo = metodo_repo(brigadista_id)
            if isinstance(desde_repo, list):
                registros.extend(desde_repo)
        return registros

    def se_intersecta_rango(
        self,
        inicio_a: datetime,
        fin_a: datetime,
        inicio_b: datetime,
        fin_b: datetime,
    ) -> bool:
        a_ini = self._a_utc(inicio_a)
        a_fin = self._a_utc(fin_a)
        b_ini = self._a_utc(inicio_b)
        b_fin = self._a_utc(fin_b)
        if a_ini >= a_fin or b_ini >= b_fin:
            raise DomainError("La fecha de inicio debe ser anterior a la fecha de fin.")
        return a_ini < b_fin and b_ini < a_fin

    def registrar_indisponibilidad(
        self,
        brigadista_id: int,
        inicio: datetime,
        fin: datetime,
        motivo: str,
    ) -> IndisponibilidadExcepcional:
        inicio_utc = self._a_utc(inicio)
        fin_utc = self._a_utc(fin)
        if inicio_utc >= fin_utc:
            raise DomainError("La fecha de inicio debe ser anterior a la fecha de fin.")

        motivo_limpio = motivo.strip().upper()
        if motivo_limpio not in MOTIVOS_INDISPONIBILIDAD:
            raise DomainError(f"Motivo de indisponibilidad invalido: {motivo}.")

        registro = IndisponibilidadExcepcional(
            brigadista_id=brigadista_id,
            inicio=inicio_utc,
            fin=fin_utc,
            motivo=motivo_limpio,
        )
        self._indisponibilidades.setdefault(brigadista_id, []).append(registro)
        return registro

    def tiene_indisponibilidad_en_rango(
        self,
        brigadista_id: int,
        inicio: datetime,
        fin: datetime,
    ) -> bool:
        for registro in self._obtener_indisponibilidades_brigadista(brigadista_id):
            if self.se_intersecta_rango(registro.inicio, registro.fin, inicio, fin):
                return True
        return False

    def tiene_indisponibilidad_en_momento(
        self,
        brigadista_id: int,
        momento: datetime,
    ) -> bool:
        momento_utc = self._a_utc(momento)
        for registro in self._obtener_indisponibilidades_brigadista(brigadista_id):
            if self._a_utc(registro.inicio) <= momento_utc < self._a_utc(registro.fin):
                return True
        return False

    def listar_indisponibilidades(
        self, brigadista_id: int
    ) -> list[IndisponibilidadExcepcional]:
        return self._obtener_indisponibilidades_brigadista(brigadista_id)

