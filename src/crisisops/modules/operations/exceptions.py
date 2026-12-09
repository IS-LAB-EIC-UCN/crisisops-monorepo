from crisisops.core.exceptions import DomainError


class EmergencyNotFound(DomainError):
    """La emergencia indicada no existe en Grupo A."""

    status_code = 422


class EmergencyNotActive(DomainError):
    """La emergencia existe, pero su estado no permite crear operaciones."""

    status_code = 409


class EmergencyUnavailable(DomainError):
    """No se pudo consultar a Grupo A (caído o aún no integrado)."""

    status_code = 503


class OperationNotFound(DomainError):
    """No existe una operación con el id consultado."""

    status_code = 404


class MissionNotFound(DomainError):
    """No existe una misión con el id consultado."""

    status_code = 404


class InvalidCatalogItem(DomainError):
    """El tipo de recurso o perfil no existe en el catálogo de Grupo B o C."""

    status_code = 422


class CatalogUnavailable(DomainError):
    """No se pudo consultar el catálogo de Grupo B o C."""

    status_code = 503


class InvalidMissionState(DomainError):
    """El estado actual de la misión no permite la acción pedida."""

    status_code = 409


class MissingMissionWindow(DomainError):
    """La misión no tiene hora de inicio y de término."""

    status_code = 409


class NothingToReserve(DomainError):
    """La misión no tiene requisitos pendientes de cubrir."""

    status_code = 409


class ReservationRejected(DomainError):
    """Grupo B o C no pudo entregar lo que pedía un requisito."""

    status_code = 409


class ReservationServiceUnavailable(DomainError):
    """Grupo B o C no respondió durante la reserva."""

    status_code = 503


class MissionRequirementsNotCovered(DomainError):
    """La misión no tiene todos sus requisitos cubiertos."""

    status_code = 409


class ConfirmationRejected(DomainError):
    """Grupo B o C rechazó confirmar una asignación al despachar."""

    status_code = 409


class ConfirmationUnavailable(DomainError):
    """Grupo B o C no respondió durante el despacho."""

    status_code = 503


class ReleaseUnavailable(DomainError):
    """Grupo B o C no respondió al liberar las asignaciones de la misión."""

    status_code = 503


class CancellationReasonRequired(DomainError):
    """Cancelar una misión DISPATCHED o IN_PROGRESS exige un motivo."""

    status_code = 422


class AssignmentNotFound(DomainError):
    """La asignación no existe o pertenece a otra misión."""

    status_code = 404


class AssignmentAlreadyReleased(DomainError):
    """La asignación ya había sido liberada."""

    status_code = 409


class AvailabilityUnavailable(DomainError):
    """Grupo B o C no respondió al consultar la disponibilidad de una misión."""

    status_code = 503
