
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


class OrdenEvacuacionNoEncontrada(DomainError):
    def __init__(self, orden_id: int) -> None:
        super().__init__(f"Orden de evacuación con id {orden_id} no encontrada.")


class OrdenEvacuacionNoEditable(DomainError):
    def __init__(self, orden_id: int, estado: str) -> None:
        super().__init__(
            f"La orden de evacuación {orden_id} está en estado {estado} y no permite "
            "asociar zonas; debe estar en DRAFT o ISSUED."
        )


class OrdenEvacuacionNoActiva(DomainError):
    def __init__(self, orden_id: int, estado: str) -> None:
        super().__init__(
            f"La orden de evacuación {orden_id} está en estado {estado}; "
            "solo se registran instrucciones para órdenes ACTIVE."
        )


class ZonaNoAfectada(DomainError):
    def __init__(self, emergency_id: str, zonas: list[str]) -> None:
        zonas_texto = ", ".join(zonas)
        super().__init__(
            f"Las siguientes zonas no pertenecen a las zonas afectadas de la emergencia "
            f"{emergency_id}: {zonas_texto}."
        )


class GrupoANoDisponible(DomainError):
    def __init__(self, detalle: str) -> None:
        super().__init__(detalle)


class AlertaNoEncontrada(DomainError):
    def __init__(self, alerta_id: int) -> None:
        super().__init__(f"Alerta con id {alerta_id} no encontrada.")


class AlertaAllClearOrdenActiva(DomainError):
    def __init__(self, orden_id: int) -> None:
        super().__init__(
            f"No se puede emitir una alerta ALL_CLEAR porque la orden de evacuación "
            f"{orden_id} sigue en estado ACTIVE."
        )


class ReasignacionMismoRefugio(DomainError):
    def __init__(self, refugio_id: int) -> None:
        super().__init__(
            f"La admisión ya está en el refugio {refugio_id}; "
            "el refugio de destino debe ser distinto al de origen."
        )


class RolNoAutorizado(DomainError):
    def __init__(self, rol: str) -> None:
        super().__init__(f"El rol {rol} no puede gestionar órdenes de evacuación.")


class EmergenciaNoCompatible(DomainError):
    def __init__(self, emergency_id: int, estado: str | None) -> None:
        motivo = "no existe" if estado is None else f"está en estado {estado}"
        super().__init__(
            f"No se puede crear la orden: la emergencia {emergency_id} {motivo}."
        )


class TransicionNoPermitida(DomainError):
    def __init__(self, orden_id: int, estado: str, destino: str) -> None:
        super().__init__(
            f"La orden de evacuación {orden_id} está en estado {estado} "
            f"y no puede pasar a {destino}."
        )


class OperacionNoEncontrada(DomainError):
    def __init__(self, operation_id: int) -> None:
        super().__init__(f"La operación {operation_id} no existe en el módulo de Operaciones.")


class OperacionDeOtraEmergencia(DomainError):
    def __init__(
        self, operation_id: int, emergency_id_operacion: int, emergency_id_orden: str
    ) -> None:
        super().__init__(
            f"La operación {operation_id} pertenece a la emergencia {emergency_id_operacion}, "
            f"pero la orden de evacuación es de la emergencia {emergency_id_orden}."
        )


class OrdenYaTieneMision(DomainError):
    def __init__(self, orden_id: int, mission_id: int) -> None:
        super().__init__(
            f"La orden de evacuación {orden_id} ya está vinculada a la misión {mission_id}."
        )


class OperacionesNoDisponible(DomainError):
    def __init__(self, operation_id: int) -> None:
        super().__init__(
            f"No se pudo contactar al módulo de Operaciones para la operación {operation_id}."
        )

class CapacidadInferiorOcupacion(DomainError):
    def __init__(self, refugio_id: int, capacidad: int, ocupacion: int) -> None:
        super().__init__(
            f"No se puede establecer la capacidad del refugio {refugio_id} "
            f"en {capacidad}: su ocupación actual es {ocupacion}."
        )


class EvacueeAlreadyExists(DomainError):
    def __init__(self, code: str) -> None:
        super().__init__(f"El código del evacuado {code} ya existe.")


class EvacueeNotFound(DomainError):
    def __init__(self, code: str) -> None:
        super().__init__(f"El evacuado {code} no está registrado.")


class EvacueeAlreadyAssigned(DomainError):
    def __init__(self, code: str) -> None:
        super().__init__(f"El evacuado {code} ya pertenece a otro grupo familiar.")


class EvacueeAlreadyAdmitted(DomainError):
    def __init__(self, code: str) -> None:
        super().__init__(f"El evacuado {code} ya tiene una admisión activa en un refugio.")


class FamilyGroupAlreadyExists(DomainError):
    def __init__(self, code: str) -> None:
        super().__init__(f"El código del grupo familiar {code} ya existe.")


class FamilyGroupNotFound(DomainError):
    def __init__(self, group_id: int) -> None:
        super().__init__(f"El grupo familiar con id {group_id} no existe.")
