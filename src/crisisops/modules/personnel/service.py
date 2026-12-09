from datetime import UTC, datetime

from crisisops.core.exceptions import DomainError
from crisisops.modules.personnel.models import (
    Certification,
    MobilizationNotification,
    MobilizationStatus,
    PersonnelAssignment,
    Responder,
)
from crisisops.modules.personnel.notifications import (  # tarea T10.1
    ConcurrentNotificationDispatcher,
    NotificationPayload,
)
from crisisops.modules.personnel.repository import PersonnelRepository
from crisisops.modules.personnel.schemas import (
    AssignmentCreate,
    CertificationCreate,
    CertificationUpdate,
    MobilizationDeliveryItem,
    MobilizationDispatchRequest,
    MobilizationDispatchResponse,
    MobilizationResponseCreate,
    _to_utc,
)


class PersonnelNotFoundError(DomainError):
    """El brigadista o la certificación solicitados no existen."""

class MobilizationResponseConflictError(DomainError):
    """La notificación ya fue respondida con otra decisión."""

class PersonnelService: 
    """Casos de uso y reglas de negocio del módulo personnel."""

    def __init__(self, repository: PersonnelRepository,
                 notification_dispatcher: ConcurrentNotificationDispatcher | None = None,
    ):
        self.repository = repository
        self.notification_dispatcher = (
            notification_dispatcher or ConcurrentNotificationDispatcher()
        )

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

        # ---------- H07 (T7.1) ----------

    def _assert_responder_exists(self, responder_id: int):
        if self.repository.get_responder(responder_id) is None:
            raise PersonnelNotFoundError(
                f"No existe un brigadista con ID {responder_id}."
            )

    def list_certifications(self, responder_id: int):
        self._assert_responder_exists(responder_id)

        return self.repository.get_certifications(responder_id)

    def create_certification(self, responder_id: int, data: CertificationCreate):
        self._assert_responder_exists(responder_id)

        if self.repository.get_skill(data.skill_code) is None:
            raise DomainError(
                f"No existe la competencia {data.skill_code}."
            )

        certification = Certification(
            responder_id=responder_id,
            skill_code=data.skill_code,
            issued_at=_to_utc(data.issued_at),
            expires_at=_to_utc(data.expires_at)
        )

        return self.repository.save_certification(certification)

    def update_certification(
        self,
        responder_id: int,
        certification_id: int,
        data: CertificationUpdate
    ):
        self._assert_responder_exists(responder_id)

        certification = self.repository.get_certification(
            responder_id,
            certification_id
        )

        if certification is None:
            raise PersonnelNotFoundError(
                f"No existe la certificación {certification_id} "
                f"para el brigadista {responder_id}."
            )

        certification.issued_at = _to_utc(data.issued_at)
        certification.expires_at = _to_utc(data.expires_at)

        return self.repository.save_certification(certification)

    def respond_to_mobilization(
        self,
        responder_id: int,
        notification_id: int,
        data: MobilizationResponseCreate,
    ) -> MobilizationNotification:

        response = MobilizationStatus(data.response)

        notification = self.repository.record_mobilization_response(
            responder_id=responder_id,
            notification_id=notification_id,
            token=data.token,
            response=response,
            moment=datetime.now(UTC),
        )

        if notification is None:
            raise PersonnelNotFoundError(
                "No existe una notificación válida para este brigadista."
            )

        if notification.status != response:
            raise MobilizationResponseConflictError(
                "La notificación ya fue respondida con otra decisión."
            )

        return notification

    def list_mobilization_notifications(
        self, mission_id: int
    ) -> list[MobilizationNotification]:

        return self.repository.get_mobilization_notifications(mission_id)
    
    # tarea T10.1
    def dispatch_mobilization_notifications(
        self,
        mission_id: int,
        data: MobilizationDispatchRequest,
    ) -> MobilizationDispatchResponse:
        """Valida la brigada, crea las notificaciones en BD y las envía simultáneamente."""
        responders = self.repository.get_responders_by_ids(data.responder_ids)
        responders_by_id = {r.id: r for r in responders}

        missing_ids = [rid for rid in data.responder_ids if rid not in responders_by_id]
        if missing_ids:
            raise PersonnelNotFoundError(
                f"No existen brigadistas con IDs: {missing_ids}."
            )

        inactive_ids = [
            rid for rid in data.responder_ids if not responders_by_id[rid].is_active
        ]
        if inactive_ids:
            raise DomainError(
                f"Los brigadistas {inactive_ids} no se encuentran activos."
            )

        if data.required_skills:
            missing_skills = self.validate_brigade_coverage(
                responder_ids=data.responder_ids,
                required_skills=data.required_skills,
            )
            if missing_skills:
                raise DomainError(
                    "La brigada no cubre todas las competencias requeridas: "
                    f"{missing_skills}."
                )

        existing = self.repository.get_existing_mission_notifications_for_responders(
            mission_id=mission_id,
            responder_ids=data.responder_ids,
        )
        if existing:
            already_notified = sorted({n.responder_id for n in existing})
            raise MobilizationResponseConflictError(
                f"Ya existen alertas emitidas para la misión {mission_id} "
                f"y los brigadistas {already_notified}."
            )

        notifications = [
            MobilizationNotification(
                mission_id=mission_id,
                responder_id=responder_id,
            )
            for responder_id in data.responder_ids
        ]
        saved_notifications = self.repository.create_mobilization_notifications_batch(
            notifications
        )

        payloads = [
            NotificationPayload(
                notification_id=notification.id,
                mission_id=mission_id,
                responder_id=notification.responder_id,
                badge_number=responders_by_id[notification.responder_id].badge_number,
                responder_name=responders_by_id[notification.responder_id].name,
                response_token=notification.response_token,
                message=data.message,
                channel=data.channel,
                webhook_url=data.webhook_url,
            )
            for notification in saved_notifications
        ]

        delivery_results, total_latency_ms = self.notification_dispatcher.dispatch_all(
            payloads
        )
        results_by_notif = {res.notification_id: res for res in delivery_results}

        items = [
            MobilizationDeliveryItem(
                notification_id=notification.id,
                responder_id=notification.responder_id,
                status=notification.status,
                channel=results_by_notif[notification.id].channel,
                delivered=results_by_notif[notification.id].delivered,
                latency_ms=results_by_notif[notification.id].latency_ms,
                detail=results_by_notif[notification.id].detail,
            )
            for notification in saved_notifications
        ]

        delivered_count = sum(1 for item in items if item.delivered)
        return MobilizationDispatchResponse(
            mission_id=mission_id,
            total_notified=len(items),
            delivered_count=delivered_count,
            failed_count=len(items) - delivered_count,
            total_latency_ms=total_latency_ms,
            results=items,
        )
