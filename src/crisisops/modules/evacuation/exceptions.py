
from crisisops.core.exceptions import DomainError


class RefugioNoEncontrado(DomainError):
    def __init__(self, refugio_id: int) -> None:
        super().__init__(f"Refugio con id {refugio_id} no encontrado.")


class AdmisionNoEncontrada(DomainError):
    def __init__(self, admision_id: int, refugio_id: int) -> None:
        super().__init__(
            f"No existe la admisión {admision_id} en el refugio {refugio_id}."
        )


class SalidaYaRegistrada(DomainError):
    def __init__(self, admision_id: int) -> None:
        super().__init__(
            f"La admisión {admision_id} ya tiene una salida registrada; "
            "no se pueden liberar cupos dos veces."
        )


class OcupacionInconsistente(DomainError):
    def __init__(self, refugio_id: int, ocupacion: int, personas: int) -> None:
        super().__init__(
            f"La ocupación del refugio {refugio_id} ({ocupacion}) es menor que las "
            f"personas de la admisión ({personas}); la salida dejaría ocupación negativa."
        )


class RefugioSinCupos(DomainError):
    def __init__(self, refugio_id: int, cupos_disponibles: int, personas_solicitadas: int) -> None:
        super().__init__(
            f"El refugio {refugio_id} no tiene cupos suficientes. "
            f"Cupos disponibles: {cupos_disponibles}; "
            f"personas solicitadas: {personas_solicitadas}."
        )


class RefugioNoHabilitado(DomainError):
    def __init__(self, refugio_id: int, estado: str) -> None:
        super().__init__(
            f"El refugio {refugio_id} está en estado {estado} y no admite ingresos; "
            "debe estar OPEN para registrar admisiones."
        )

class EvacueeAlreadyExists(DomainError):
    status_code = 409

    def __init__(self, code: str) -> None:
        super().__init__(f"El código del evacuado {code} ya existe.")


class FamilyGroupAlreadyExists(DomainError):
    status_code = 409

    def __init__(self, code: str) -> None:
        super().__init__(f"El código del grupo familiar {code} ya existe.")


class FamilyGroupNotFound(DomainError):
    status_code = 404

    def __init__(self, group_id: int) -> None:
        super().__init__(f"El grupo familiar con ID {group_id} no existe.")


class EvacueeAlreadyAssigned(DomainError):
    status_code = 409

    def __init__(self, code: str) -> None:
        super().__init__(
            f"El evacuado {code} ya pertenece a un grupo familiar."
        )