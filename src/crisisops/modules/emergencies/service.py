#from crisisops.modules.emergencies.rules import find_field_issues
from collections.abc import Callable
from datetime import UTC, datetime
from enum import StrEnum
from functools import wraps
from typing import Any, ParamSpec, TypeVar

from sqlalchemy.orm import Session

from crisisops.modules.emergencies.actor import CurrentUser
from crisisops.modules.emergencies.audit import record_audit_event
from crisisops.modules.emergencies.enums import AuditAction, EmergencyStatus, Role
from crisisops.modules.emergencies.exceptions import (
    DuplicateAffectedZone,
    EmergencyNotFound,
    EmergencyValidationError,
    ExceptionActionRequiresJustification,
    InvalidEmergencyUpdate,
    InvalidHistoryFilter,
    InvalidStateTransition,
    UnauthorizedAction,
)
from crisisops.modules.emergencies.models import (
    Emergency,
    EmergencyAffectedZone,
    EmergencyAuditLog,
)
from crisisops.modules.emergencies.repository import EmergenciesRepository
from crisisops.modules.emergencies.schemas import (
    AffectedZoneCreate,
    EmergencyCreate,
    EmergencyOverview,
    EmergencyRead,
    EmergencyUpdate,
    FieldComparison,
    HistoryEntry,
    ValidationDecision,
)
from crisisops.modules.emergencies.validators import schemas_validate_emergency

'''
Esto es un decorador, envuelve un metodo 
para que haga commit() si todo sale bien
y rollback() si algo falla. 
Los parámetros P (nombre que representa 
los parámetros de una función cualquiera) 
y R (representa el tipo de devuelve la función).

func que aparece en wraps(func) primeramente, es la función original 
que vamos a envolver, en este primer caso validate_emergency.
Callable(P,R), 
es algo que se puede llamar que tiene parámetos de entrada y que devuelve R
-> Callable(P,R), Devuelve otra función 
con los mismo parámetros y el mismo retornno

def wrapper(...) es la función que realmente se 
ejecutará cada vez que se llame al metodo decorado.

EJEMPLO: AL LLAMAR EMERGENCIESSERVICE.validate_emergency en realidad corre 
wrapper(self, parametros que le pasamos a la funcion
validation_emergency) ejecuta el método y, 
según el resultado, hace el commit o rollback.

LO DEJO TODO COMENTADO  PARA ANALIZARLO Y DECIDIR SI SE OCUPA O 
SE BUSCA OTRA FORMA PARA REALIZAR TODA LA OPERACIÓN
QUE REQUIERE INTERACTUAR CON LA BASE DE DATOS Y POSIBLE ERRORES.
'''
P = ParamSpec("P")
R = TypeVar("R")

def _transactional(func: Callable[P,R]) -> Callable[P,R]:

    @wraps(func)
    def wrapper(self: "EmergenciesService", *args: P.args, **kwargs: P.kwargs) -> R:
        try:
            result = func(self, *args, **kwargs) #ejercita el método original
            self.db.commit() #Si no hubo error, confirma los cambios
            return result #devuelve lo que devolvio el metodo
        except Exception:
            self.db.rollback() #si hubo culquier error, deshace todo
            raise #propaga el mismo error
    return wrapper
#Quién puede hacer qué? 
REGISTER_ROLES = (Role.OPERATOR, Role.COORDINATOR)
EDIT_ROLES = (Role.OPERATOR, Role.COORDINATOR)
VALIDATE_ROLES = (Role.COORDINATOR,)
OVERVIEW_ROLES = (Role.SUPERVISOR, Role.COORDINATOR)
COMPARISON_FIELDS = (
    "type",
    "type_detail",
    "title",
    "description",
    "severity",
    "location_description",
    "date_time",
)
ZONE_REGISTER_ROLES = (Role.OPERATOR, Role.COORDINATOR)
ZONE_EDITABLE_STATUSES = (
    EmergencyStatus.REPORTED,
    EmergencyStatus.VALIDATED,
    EmergencyStatus.ACTIVE,
    EmergencyStatus.CONTROLLED,
)

def _require_role(actor: CurrentUser, allowed: tuple[Role, ...], action: str) -> None:
    if actor.role not in allowed:
        raise UnauthorizedAction(
            f"El rol {actor.role.value} no puede {action}. "
            f"Roles permitidos: {', '.join(role.value for role in allowed)}."
        )

def _as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _comparable_value(field: str, value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, datetime):
        return _as_utc(value).isoformat()
    if field == "date_time" and isinstance(value, str):
        return _as_utc(datetime.fromisoformat(value)).isoformat()
    if isinstance(value, StrEnum):
        return value.value
    return value

class EmergenciesService:
    """Casos de uso y reglas de negocio del módulo emergencies."""

    def __init__(self, db: Session) -> None:
        self.db = db
        self.repo = EmergenciesRepository(db) 

    #Lectura
    def get_or_raise(self,emergency_id: int) -> Emergency:
        emergency = self.repo.get(emergency_id)
        if emergency is None:
            raise EmergencyNotFound(f"No existe una emergencia con id={emergency_id}")
        return emergency

    #función para registrar una emergencia
    @_transactional
    def create_emergency(self, payload: EmergencyCreate, actor: CurrentUser) -> Emergency:

        _require_role(actor, REGISTER_ROLES, "registrar emergencias")

        emergency = Emergency(
            title = payload.title,
            type = payload.type,
            type_detail = payload.type_detail,
            description = payload.description,
            severity = payload.severity,
            location_description = payload.location_description,
            status = EmergencyStatus.REPORTED,
            date_time = payload.date_time,
            reported_by = payload.reported_by

        )

        self.repo.add(emergency)

        initial_fields = (
            "type", 
            "type_detail",
            "title",
            "description",
            "severity",
            "location_description",
            "date_time",
        )
 
        initial_values = {
            field: (None, getattr(emergency, field))
            for field in initial_fields
            if getattr(emergency,field) is not None
        }

        record_audit_event(
            self.db,
            emergency_id=emergency.id,
            action=AuditAction.CREATED,
            actor=actor.username,
            actor_role=actor.role,
            new_status=emergency.status,
            changes=initial_values,
        )
        return emergency

    #función para detecta campos faltantes, incompletos o que no cumplen lo requisitos.
    @_transactional
    def check_emergency_completeness(self, emergency_id: int) -> dict:

        emergency = self.get_or_raise(emergency_id)

        if emergency is None:
            raise EmergencyNotFound(
                f"No existe la emergencia {emergency_id}"
            )
        try:
            schemas_validate_emergency(emergency)

        except EmergencyValidationError as e:

            return{
                "emergency_id": emergency_id,
                "ready_for_validation": False,
                "errors_fields": e.errors
            }
        
        return{
            "emergency_id": emergency_id,
            "ready_for_validation": True,
            "errors_fields": {}
        }
            

    #función para validar una emergencia
    @_transactional
    def validate_emergency(self,
                           emergency_id: int,
                           decision: ValidationDecision,
                           actor: CurrentUser
                           ) -> Emergency:
        _require_role(actor, VALIDATE_ROLES, "validar emergencias")
        # obtenemos la emergencia que deseamos validar por medio de su ID
        emergency = self.get_or_raise(emergency_id)

        # Esta función se encarga de validar que la emergencia
        # tenga los campos requeridos para su validación,
        # en el caso que no lo tenga devuelve
        # un diccionario con los campos requeridos o faltantes
        if decision.approved:  
            schemas_validate_emergency(emergency)

        # Almacena el status VALIDATED en el caso que la decision sea True,
        # en caso contario REJECTED.
        target = EmergencyStatus.VALIDATED if decision.approved else EmergencyStatus.REJECTED


        if not decision.approved and not decision.reason: #si la decision es REJECTED,
            # se debe adjuntar un razón en caso contrario se produce un error
            raise ExceptionActionRequiresJustification(
                "Rechazar una reporte requiere indicar el motivo (reason)."
            )

        if emergency.status != EmergencyStatus.REPORTED: #El status para la validación
            # debe ser REPORTED,
            # no puede ser por ejemplo: CANCELLED
            
            raise InvalidStateTransition(

                f"No es posible validar la emergencia {emergency_id}: estado actual es"
                f"{emergency.status.value}, se esperaba REPORTED"
            )

        previous_status = emergency.status
        emergency.status = target #se asigna a la emergencia su nuevo status

        record_audit_event(
            self.db,
            emergency_id=emergency.id,
            action=AuditAction.VALIDATED if decision.approved else
            AuditAction.REJECTED,
            actor=actor.username,
            actor_role=actor.role,
            previous_status=previous_status,
            new_status=target,
            reason=decision.reason,
        )
        return emergency



    @_transactional
    def update_emergency(
        self,
        emergency_id: int,
        payload: EmergencyUpdate,
        actor: CurrentUser,
    ) -> Emergency:
        _require_role(actor, EDIT_ROLES, "editar emergencias")
        emergency = self.get_or_raise(emergency_id)

        audited_changes = {}
        

        if emergency.status != EmergencyStatus.REPORTED:
            raise InvalidStateTransition(
                f"No se puede editar la emergencia {emergency_id}: "
                f"su estado es {emergency.status.value}; "
                "se esperaba REPORTED."
            )

        changes = payload.model_dump(exclude_unset=True)

        if not changes:
            raise InvalidEmergencyUpdate(
                "Debes enviar al menos un campo para actualizar."
            )

        for field, value in changes.items():
            if value is None:
                raise InvalidEmergencyUpdate(
                    f"El campo {field} no puede ser null."
                )
            previous_value = getattr(emergency, field)
            if previous_value != value:
                audited_changes[field] = (previous_value, value)

            setattr(emergency, field, value)

        self.repo.update(emergency)

        if audited_changes:
            record_audit_event(
                self.db,
                emergency_id=emergency.id,
                action=AuditAction.UPDATED,
                actor=actor.username,
                actor_role=actor.role,
                changes=audited_changes,
            )

        return emergency
    
    @_transactional
    def get_audit_trail(self, emergency_id: int, actor: CurrentUser
    ) -> list[EmergencyAuditLog]:
        _require_role(actor, OVERVIEW_ROLES, "consultar la trazabilidad")
        self.get_or_raise(emergency_id)
        return self.repo.list_audit_logs(emergency_id)
        
    def get_history(
        self,
        emergency_id: int,
        actor: CurrentUser,
        action: AuditAction | None = None,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
    ) -> list[HistoryEntry]:
        _require_role(actor, OVERVIEW_ROLES, "consultar el historial")
        self.get_or_raise(emergency_id)

        date_from = _as_utc(date_from)
        date_to = _as_utc(date_to)
        if date_from and date_to and date_from > date_to:
            raise InvalidHistoryFilter("date_from no puede ser posterior a date_to.")

        current_status = None
        current_severity = None
        history = []

        for log in self.repo.list_audit_logs(emergency_id):
            if log.new_status is not None:
                current_status = log.new_status
            if log.changes and "severity" in log.changes:
                current_severity = log.changes["severity"]["after"]

            occurred_at = _as_utc(log.occurred_at)
            if action is not None and log.action != action:
                continue
            if date_from and occurred_at < date_from:
                continue
            if date_to and occurred_at > date_to:
                continue
            history.append(
                HistoryEntry(
                    id=log.id,
                    occurred_at=occurred_at,
                    action=log.action,
                    actor=log.actor,
                    actor_role=log.actor_role,
                    previous_status=log.previous_status,
                    status_after=current_status,
                    severity_after=current_severity,
                    reason=log.reason,
                    changes=log.changes,
                )
            )

        return history

    def _build_comparison(
        self,
        emergency: Emergency,
        logs: list[EmergencyAuditLog],
    ) -> list[FieldComparison]:
        created_log = logs[0] if logs and logs[0].action == AuditAction.CREATED else None
        initial_status = (
            created_log.new_status.value
            if created_log and created_log.new_status is not None
            else emergency.status.value
        )
        current_status = emergency.status.value
        status_changes = sum(
            1
            for log in logs
            if log.previous_status is not None
            and log.new_status is not None
            and log.previous_status != log.new_status
        )
        items = [
            FieldComparison(
                field="status",
                initial_value=initial_status,
                current_value=current_status,
                changed=initial_status != current_status,
                changes_count=status_changes,
            )
        ]

        for field in COMPARISON_FIELDS:
            current_value = _comparable_value(field, getattr(emergency, field))
            updates = [
                log.changes[field]
                for log in logs
                if log.action == AuditAction.UPDATED and log.changes and field in log.changes
            ]

            if created_log and created_log.changes is not None:
                raw_initial = (
                    created_log.changes[field]["after"]
                    if field in created_log.changes
                    else None
                )
            elif updates:
                raw_initial = updates[0]["before"]
            else:
                raw_initial = current_value

            initial_value = _comparable_value(field, raw_initial)
            items.append(
                FieldComparison(
                    field=field,
                    initial_value=initial_value,
                    current_value=current_value,
                    changed=initial_value != current_value,
                    changes_count=len(updates),
                )
            )

        return items

    def get_overview(
        self,
        emergency_id: int,
        actor: CurrentUser,
        action: AuditAction | None = None,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
    ) -> EmergencyOverview:
        _require_role(actor, OVERVIEW_ROLES, "consultar antecedentes actuales e históricos")
        emergency = self.get_or_raise(emergency_id)
        logs = self.repo.list_audit_logs(emergency_id)
        history = self.get_history(emergency_id, actor, action, date_from, date_to)

        return EmergencyOverview(
            current=EmergencyRead.model_validate(emergency),
            history=history,
            comparison=self._build_comparison(emergency, logs),
            total_events=len(logs),
        )

    @_transactional
    def add_affected_zone(
        self,
        emergency_id: int,
        payload: AffectedZoneCreate,
        actor: CurrentUser,
    ) -> EmergencyAffectedZone:
        _require_role(actor, ZONE_REGISTER_ROLES, "registrar zonas afectadas")
        emergency = self.get_or_raise(emergency_id)

        if emergency.status not in ZONE_EDITABLE_STATUSES:
            raise InvalidStateTransition(
                f"No se pueden registrar zonas afectadas en la emergencia {emergency_id}: "
                f"su estado es {emergency.status.value}."
            )

        if self.repo.affected_zone_exists(emergency_id, payload.name):
            raise DuplicateAffectedZone(
                f"La zona afectada '{payload.name}' ya está registrada en la emergencia "
                f"{emergency_id}."
            )

        zone = EmergencyAffectedZone(
            emergency_id=emergency_id,
            name=payload.name,
            description=payload.description,
        )
        self.repo.add_affected_zone(zone)

        record_audit_event(
            self.db,
            emergency_id=emergency_id,
            action=AuditAction.UPDATED,
            actor=actor.username,
            actor_role=actor.role,
            changes={"affected_zone": (None, zone.name)},
        )
        return zone

    def list_affected_zones(self, emergency_id: int) -> list[EmergencyAffectedZone]:
        self.get_or_raise(emergency_id)
        return self.repo.list_affected_zones(emergency_id)
