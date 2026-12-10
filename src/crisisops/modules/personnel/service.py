from datetime import UTC, datetime, timedelta

from crisisops.core.exceptions import DomainError
from crisisops.modules.personnel.models import (
    AssignmentStatus,
    Certification,
    CertificationStatus,
    MobilizationNotification,
    MobilizationStatus,
    PersonnelAssignment,
    Responder,
    ResponderSkill,
    ResponderUnavailability,
    UnavailabilityReason,
)
from crisisops.modules.personnel.notifications import (
    ConcurrentNotificationDispatcher,
    NotificationPayload,
)
from crisisops.modules.personnel.repository import PersonnelRepository
from crisisops.modules.personnel.schemas import (
    AssignmentCreate,
    CertificationCreate,
    CertificationUpdate,
    CertificationValidityOut,
    IndisponibilidadExcepcional,
    MobilizationDeliveryItem,
    MobilizationDispatchRequest,
    MobilizationDispatchResponse,
    MobilizationResponseCreate,
    RequisitoPerfilMision,
    RequisitosMisionEntrada,
    RequisitosMisionTraducidos,
    ResponderCertificationProfile,
    ResponderOut,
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

    def change_assignment_status(
        self, assignment_id: int, status: AssignmentStatus | str
    ) -> PersonnelAssignment:
        try:
            new_status = AssignmentStatus(str(status).strip().upper())
        except ValueError as e:
            raise DomainError(
                f"Estado de asignación inválido: {status}. "
                "Use RESERVED, ACTIVE, COMPLETED o CANCELLED."
            ) from e
        assignment = self.repository.get_assignment(assignment_id)
        if assignment is None:
            raise PersonnelNotFoundError(f"No existe la asignación {assignment_id}.")
        reactivates = assignment.status in (
            AssignmentStatus.COMPLETED,
            AssignmentStatus.CANCELLED,
        ) and new_status in (AssignmentStatus.RESERVED, AssignmentStatus.ACTIVE)
        if reactivates:
            self._assert_no_overlap(
                assignment.responder_id,
                assignment.start_at,
                assignment.end_at,
                exclude_assignment_id=assignment.id,
            )
        return self.repository.change_assignment_status(assignment_id, new_status)
    #------H06 (T6.1)--------
    def register_responder_skill(
        self, responder_id: int, skill_code: str
    ) -> ResponderSkill:
        if self.repository.get_responder(responder_id) is None:
            raise DomainError(f"Brigadista con ID {responder_id} no encontrado.")

        if self.repository.get_skill(skill_code) is None:
            raise DomainError(f"Competencia {skill_code} no encontrada.")

        existing = self.repository.responder_has_skill(responder_id, skill_code)
        if existing is not None:
            return existing

        return self.repository.add_responder_skill(
            ResponderSkill(responder_id=responder_id, skill_code=skill_code)
        )
    #fin H06 (T6.1)----------

    def find_specialists(
        self, skill_codes: list[str] | None = None, role: str | None = None
    ) -> list[Responder]:
        codes = list(
            dict.fromkeys(code.strip().upper() for code in (skill_codes or []) if code.strip())
        )
        role_code = role.strip().upper() if role and role.strip() else None
        if not codes and role_code is None:
            raise DomainError("Debe indicar al menos una competencia o un rol para la búsqueda.")

        for code in codes:
            if self.repository.get_skill(code) is None:
                raise DomainError(f"La competencia {code} no existe.")

        responders = self.repository.find_active_responders_by_skills(codes)
        if role_code is not None:
            responders = [r for r in responders if r.role.upper() == role_code]
        return sorted(responders, key=lambda r: r.id)
    def get_eligible_responders(
        self,
        required_skills,
        start_time,
        end_time,
        critical: bool = False,
        warning_days: int = 30,
    ):
        """
        Retorna solamente el personal que cumple los criterios
        de elegibilidad para una misión.

        RN-4: tener un turno que cubra el período solicitado.
        RN-2: poseer todas las competencias requeridas.
        RN-3: tener certificaciones vigentes cuando sean necesarias.
        RN-1: no tener asignaciones activas solapadas.
        """

        # ajustes H06 (T6.2)--------
        eligible_responders = []

        # RN-2: cada candidato posee todas las competencias solicitadas.
        responders = self.repository.find_active_responders_by_skills(required_skills)
        if not responders:
            return eligible_responders

        unavailable_ids = self.repository.get_unavailable_responder_ids(start_time, end_time)

        # RN-3: el requisito de certificación depende de la competencia.
        skills_requiring_certification = []
        for skill_code in dict.fromkeys(required_skills):
            skill = self.repository.get_skill(skill_code)
            if skill is not None and skill.requires_certification:
                skills_requiring_certification.append(skill_code)

        for responder in responders:
            if responder.id in unavailable_ids:
                continue

            covering_shift = self.repository.get_covering_shift(
                responder.id,
                start_time,
                end_time,
            )

            if covering_shift is None:
                continue

            # RN-3: cada certificación exigida debe cubrir todo el período.
            certifications_valid = True
            for skill_code in skills_requiring_certification:
                certification = self.repository.get_valid_certification(
                    responder.id,
                    skill_code,
                    start_time,
                    end_time,
                )
                if certification is None or (
                    critical
                    and self.get_certification_status(
                        certification,
                        reference_date=start_time,
                        warning_days=warning_days,
                    )
                    != CertificationStatus.VIGENTE
                ):
                    certifications_valid = False
                    break
            if not certifications_valid:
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
        responders = self.repository.get_available_on_shift_responders(target_moment)
        unavailable_ids = self.repository.get_unavailable_responder_ids(
            target_moment, target_moment + timedelta(microseconds=1)
        )
        return [responder for responder in responders if responder.id not in unavailable_ids]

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

    def _assert_responder_exists(self, responder_id: int) -> Responder:
        responder = self.repository.get_responder(responder_id)
        if responder is None:
            raise PersonnelNotFoundError(
                f"No existe un brigadista con ID {responder_id}."
            )
        return responder

    def list_certifications(self, responder_id: int) -> list[Certification]:
        self._assert_responder_exists(responder_id)
        return self.repository.get_responder_certifications(responder_id)

    def update_certification(
        self,
        responder_id: int,
        certification_id: int,
        data: CertificationUpdate,
        warning_days: int = 30,
        reference_date: datetime | None = None,
    ) -> CertificationValidityOut:
        self._assert_responder_exists(responder_id)

        certification = self.repository.get_certification(responder_id, certification_id)
        if certification is None:
            raise PersonnelNotFoundError(
                f"No existe la certificación {certification_id} "
                f"para el brigadista {responder_id}."
            )

        certification.issued_at = self._to_utc(data.issued_at)
        certification.expires_at = self._to_utc(data.expires_at)
        updated = self.repository.save_certification(certification)

        return self._to_validity_out(
            updated,
            self.get_certification_status(
                updated, reference_date=reference_date, warning_days=warning_days
            ),
        )

    def add_skill_to_responder(self, responder_id: int, skill_code: str) -> ResponderSkill:
        self._assert_responder_exists(responder_id)

        existing = self.repository.responder_has_skill(responder_id, skill_code)
        if existing is not None:
            raise DomainError(f"La competencia {skill_code} ya está asociada al brigadista.")

        skill = self.repository.get_skill(skill_code)
        if skill is None:
            raise DomainError(f"La competencia {skill_code} no existe.")

        assoc = ResponderSkill(responder_id=responder_id, skill_code=skill_code)
        return self.repository.add_responder_skill(assoc)

    def add_certification(self, responder_id: int, data: CertificationCreate) -> Certification:
        self._assert_responder_exists(responder_id)

        skill = self.repository.get_skill(data.skill_code)
        if skill is None:
            raise DomainError(f"La competencia {data.skill_code} no existe.")

        cert = Certification(
            responder_id=responder_id,
            skill_code=data.skill_code,
            issued_at=self._to_utc(data.issued_at),
            expires_at=self._to_utc(data.expires_at),
        )
        return self.repository.save_certification(cert)

    @staticmethod
    def _to_utc(dt: datetime) -> datetime:
        if dt.tzinfo is None:
            return dt.replace(tzinfo=UTC)
        return dt.astimezone(UTC)

    def get_certification_status(
        self,
        certification: Certification,
        reference_date: datetime | None = None,
        warning_days: int = 30,
    ) -> CertificationStatus:
        if warning_days < 0:
            raise DomainError("warning_days debe ser mayor o igual a 0.")

        now = self._to_utc(reference_date or datetime.now(UTC))
        expires_at = self._to_utc(certification.expires_at)

        if now >= expires_at:
            return CertificationStatus.VENCIDA
        if expires_at - now <= timedelta(days=warning_days):
            return CertificationStatus.POR_VENCER
        return CertificationStatus.VIGENTE

    def list_expiring_or_expired_certifications(
        self,
        warning_days: int = 30,
        reference_date: datetime | None = None,
    ) -> list[CertificationValidityOut]:
        if warning_days < 0:
            raise DomainError("warning_days debe ser mayor o igual a 0.")

        now = self._to_utc(reference_date or datetime.now(UTC))
        certifications = self.repository.get_active_responders_certifications()
        results: list[CertificationValidityOut] = []

        for cert in certifications:
            cert_status = self.get_certification_status(
                cert,
                reference_date=now,
                warning_days=warning_days,
            )
            if cert_status in (CertificationStatus.VENCIDA, CertificationStatus.POR_VENCER):
                results.append(self._to_validity_out(cert, cert_status))

        return results

    @staticmethod
    def _to_validity_out(
        cert: Certification, cert_status: CertificationStatus
    ) -> CertificationValidityOut:
        return CertificationValidityOut(
            id=cert.id,
            responder_id=cert.responder_id,
            skill_code=cert.skill_code,
            issued_at=cert.issued_at,
            expires_at=cert.expires_at,
            status=cert_status.value,
        )

    def get_responder_certification_profile(
        self,
        responder_id: int,
        warning_days: int = 30,
        reference_date: datetime | None = None,
    ) -> ResponderCertificationProfile:
        responder = self._assert_responder_exists(responder_id)

        now = self._to_utc(reference_date or datetime.now(UTC))
        certifications = [
            self._to_validity_out(
                cert,
                self.get_certification_status(
                    cert, reference_date=now, warning_days=warning_days
                ),
            )
            for cert in self.repository.get_responder_certifications(responder_id)
        ]
        has_alerts = any(
            cert.status != CertificationStatus.VIGENTE.value for cert in certifications
        )

        return ResponderCertificationProfile(
            responder=ResponderOut.model_validate(responder),
            certifications=certifications,
            has_certification_alerts=has_alerts,
            eligible_for_critical_missions=not has_alerts,
        )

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
            raise PersonnelNotFoundError(
                f"No existen requisitos registrados para la mision {mision_id}."
            )
        return resultado

    def se_intersecta_rango(
        self,
        inicio_a: datetime,
        fin_a: datetime,
        inicio_b: datetime,
        fin_b: datetime,
    ) -> bool:
        a_ini, a_fin = self._to_utc(inicio_a), self._to_utc(fin_a)
        b_ini, b_fin = self._to_utc(inicio_b), self._to_utc(fin_b)
        if a_ini >= a_fin or b_ini >= b_fin:
            raise DomainError("La fecha de inicio debe ser anterior a la fecha de fin.")
        return a_ini < b_fin and b_ini < a_fin

    @staticmethod
    def _to_indisponibilidad_out(registro: ResponderUnavailability) -> IndisponibilidadExcepcional:
        return IndisponibilidadExcepcional(
            id=registro.id,
            brigadista_id=registro.responder_id,
            inicio=registro.starts_at,
            fin=registro.ends_at,
            motivo=UnavailabilityReason(registro.reason).value,
            notas=registro.notes,
        )

    def registrar_indisponibilidad(
        self,
        brigadista_id: int,
        inicio: datetime,
        fin: datetime,
        motivo: str,
        notas: str | None = None,
    ) -> IndisponibilidadExcepcional:
        inicio_utc = self._to_utc(inicio)
        fin_utc = self._to_utc(fin)
        if inicio_utc >= fin_utc:
            raise DomainError("La fecha de inicio debe ser anterior a la fecha de fin.")

        motivo_limpio = motivo.strip().upper()
        try:
            razon = UnavailabilityReason(motivo_limpio)
        except ValueError as err:
            raise DomainError(
                f"Motivo de indisponibilidad invalido: {motivo}. "
                "Use LICENCIA_MEDICA, DESCANSO o EMERGENCIA_PERSONAL."
            ) from err

        self._assert_responder_exists(brigadista_id)
        registro = self.repository.save_unavailability(
            ResponderUnavailability(
                responder_id=brigadista_id,
                starts_at=inicio_utc,
                ends_at=fin_utc,
                reason=razon,
                notes=notas,
            )
        )
        return self._to_indisponibilidad_out(registro)

    def listar_indisponibilidades(self, brigadista_id: int) -> list[IndisponibilidadExcepcional]:
        self._assert_responder_exists(brigadista_id)
        return [
            self._to_indisponibilidad_out(registro)
            for registro in self.repository.get_responder_unavailabilities(brigadista_id)
        ]

    def tiene_indisponibilidad_en_rango(
        self, brigadista_id: int, inicio: datetime, fin: datetime
    ) -> bool:
        inicio_utc = self._to_utc(inicio)
        fin_utc = self._to_utc(fin)
        if inicio_utc >= fin_utc:
            raise DomainError("La fecha de inicio debe ser anterior a la fecha de fin.")
        return bool(
            self.repository.get_overlapping_unavailabilities(brigadista_id, inicio_utc, fin_utc)
        )

    def tiene_indisponibilidad_en_momento(self, brigadista_id: int, momento: datetime) -> bool:
        momento_utc = self._to_utc(momento)
        return self.tiene_indisponibilidad_en_rango(
            brigadista_id, momento_utc, momento_utc + timedelta(microseconds=1)
        )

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
