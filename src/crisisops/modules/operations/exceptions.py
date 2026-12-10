"""Errores de dominio de D. General: cada clase indica a qué HU pertenece."""

from crisisops.core.exceptions import DomainError


class EmergencyNotFound(DomainError):  # HU-01
    """La emergencia indicada no existe en Grupo A."""

    status_code = 422


class EmergencyNotActive(DomainError):  # HU-01, HU-06
    """La emergencia existe, pero su estado no permite crear operaciones."""

    status_code = 409


class EmergencyUnavailable(DomainError):  # HU-01, HU-06
    """No se pudo consultar a Grupo A (caído o aún no integrado)."""

    status_code = 503


class OperationNotFound(DomainError):  # HU-01, HU-02, HU-08, HU-09
    """No existe una operación con el id consultado."""

    status_code = 404


class MissionNotFound(DomainError):  # General: HU-02 a HU-10
    """No existe una misión con el id consultado."""

    status_code = 404


class InvalidCatalogItem(DomainError):  # HU-02
    """El tipo de recurso o perfil no existe en el catálogo de Grupo B o C."""

    status_code = 422


class CatalogUnavailable(DomainError):  # HU-02
    """No se pudo consultar el catálogo de Grupo B o C."""

    status_code = 503


class InvalidMissionState(DomainError):  # General: HU-02, HU-04 a HU-07, HU-10
    """El estado actual de la misión no permite la acción pedida."""

    status_code = 409


class MissingMissionWindow(DomainError):  # HU-03, HU-04
    """La misión no tiene hora de inicio y de término."""

    status_code = 409


class NothingToReserve(DomainError):  # HU-04
    """La misión no tiene requisitos pendientes de cubrir."""

    status_code = 409


class ReservationRejected(DomainError):  # HU-04
    """Grupo B o C no pudo entregar lo que pedía un requisito."""

    status_code = 409


class ReservationServiceUnavailable(DomainError):  # HU-04
    """Grupo B o C no respondió durante la reserva."""

    status_code = 503


class MissionRequirementsNotCovered(DomainError):  # HU-05
    """La misión no tiene todos sus requisitos cubiertos."""

    status_code = 409


class ConfirmationRejected(DomainError):  # HU-06
    """Grupo B o C rechazó confirmar una asignación al despachar."""

    status_code = 409


class ConfirmationUnavailable(DomainError):  # HU-06
    """Grupo B o C no respondió durante el despacho."""

    status_code = 503


class ReleaseUnavailable(DomainError):  # HU-07, HU-10
    """Grupo B o C no respondió al liberar las asignaciones de la misión."""

    status_code = 503


class CancellationReasonRequired(DomainError):  # HU-07
    """Cancelar una misión DISPATCHED o IN_PROGRESS exige un motivo."""

    status_code = 422


class AssignmentNotFound(DomainError):  # HU-10
    """La asignación no existe o pertenece a otra misión."""

    status_code = 404


class AssignmentAlreadyReleased(DomainError):  # HU-10
    """La asignación ya había sido liberada."""

    status_code = 409


class AvailabilityUnavailable(DomainError):  # HU-03
    """Grupo B o C no respondió al consultar la disponibilidad de una misión."""

    status_code = 503
