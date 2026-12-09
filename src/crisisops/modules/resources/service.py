from collections.abc import Callable
from datetime import date
from functools import partial

from fastapi import HTTPException, status
from sqlalchemy.exc import IntegrityError

from crisisops.modules.resources.integrations import validar_certificacion_en_grupo_c
from crisisops.modules.resources.exceptions import (
    EstadoInicialInvalido,
    PatenteDuplicada,
    RecursoNoEncontrado,
)
from crisisops.modules.resources.models import Resource, Vehiculo, implementos
from crisisops.modules.resources.repository import ResourcesRepository
from crisisops.modules.resources.schemas import (
    ImplementoIn,
    ImplementoOut,
    ResourceBaseOut,
    ResourceDetailOut,
    ResourceStatus,
    ResourceType,
    ValidacionCertificacionIn,
    ValidacionCertificacionOut,
    VehiculoIn,
    VehiculoOut,
)

# Un recurso nuevo no puede entrar ya comprometido con una misión (HU-08 CA-04).
# MAINTENANCE queda fuera a propósito: el estado de mantenimiento que se usa es
# "EN MANTENIMIENTO" y el valor duplicado se elimina en HU-10-T05.
ESTADOS_INICIALES = {
    ResourceStatus.DISPONIBLE,
    ResourceStatus.EN_MANTENIMIENTO,
    ResourceStatus.OUT_OF_SERVICE,
}


class ResourcesService:

    def __init__(
        self,
        repository: ResourcesRepository,
        validador_personal: Callable[[int, str], None] | None = None,
    ) -> None:
        self.repository = repository
        self._validador_personal = validador_personal

    def listar_recursos_disponibles(
        self,
        tipo: ResourceType | str | None = None,
        capacidad_min: int | None = None,
    ) -> list[ResourceDetailOut]:
        tipo_normalizado: str | None = None
        if tipo is not None:
            try:
                tipo_normalizado = ResourceType(tipo.upper()).value
            except ValueError as error:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=f"Tipo de recurso inválido: '{tipo}'.",
                ) from error

        filas = self.repository.obtener_disponibles(
            tipo=tipo_normalizado, capacidad_minima=capacidad_min
        )
        resultado: list[ResourceDetailOut] = []
        for recurso, vehiculo, implemento in filas:
            if vehiculo is not None:
                resultado.append(self._a_vehiculo_out(recurso, vehiculo))
            elif implemento is not None:
                resultado.append(self._a_implemento_out(recurso, implemento))
            else:
                resultado.append(ResourceBaseOut.model_validate(recurso))
        return resultado

    def obtener_recurso_por_id(self, id_recurso: int) -> ResourceDetailOut:
        recurso = self.repository.obtener_por_id(id_recurso)
        if not recurso:
            raise RecursoNoEncontrado(f"Recurso con id {id_recurso} no encontrado.")
        implemento = self.repository.obtener_implemento(id_recurso)
        if implemento is not None:
            return self._a_implemento_out(recurso, implemento)
        vehiculo = self.repository.obtener_vehiculo(id_recurso)
        if vehiculo is not None:
            return self._a_vehiculo_out(recurso, vehiculo)
        return ResourceBaseOut.model_validate(recurso)

    def registrar_recurso(self, datos: ImplementoIn | VehiculoIn) -> ImplementoOut | VehiculoOut:
        if isinstance(datos, VehiculoIn):
            return self.registrar_vehiculo(datos)
        return self.registrar_implemento(datos)

    def registrar_implemento(self, datos: ImplementoIn) -> ImplementoOut:
        self._validar_estado_inicial(datos.estadoRecurso)
        fecha_ingreso = date.today()
        recurso = Resource(
            name=datos.nombreRecurso,
            fecha_ingreso=fecha_ingreso,
            estado_recurso=datos.estadoRecurso.value,
            peso=datos.peso,
        )

        implemento = implementos(
            tipo_implemento=datos.tipoImplemento,
            año=datos.anio or fecha_ingreso.year,
            tipo_uso=datos.tipoUso,
            estado_fisico=datos.estadoFisico,
        )

        self.repository.guardar_recurso(recurso, implemento)

        return self._a_implemento_out(recurso, implemento)

    def validar_certificacion_operador(
        self, datos: ValidacionCertificacionIn
    ) -> ValidacionCertificacionOut:
        validador = self._validador_personal or partial(
            validar_certificacion_en_grupo_c, self.repository.db
        )
        validador(datos.responder_id, datos.skill_code)

        return ValidacionCertificacionOut(
            valido=True,
            responder_id=datos.responder_id,
            skill_code=datos.skill_code,
            mensaje="Certificación válida.",
        )

    @staticmethod
    def _a_implemento_out(recurso: Resource, implemento: implementos) -> ImplementoOut:
        return ImplementoOut(
            idRecurso=recurso.id,
            nombreRecurso=recurso.name,
            fechaIngreso=recurso.fecha_ingreso,
            estadoRecurso=recurso.estado_recurso,
            peso=recurso.peso,
            tipoImplemento=implemento.tipo_implemento,
            anio=implemento.año,
            tipoUso=implemento.tipo_uso,
            estadoFisico=implemento.estado_fisico,
        )

    def registrar_vehiculo(self, datos: VehiculoIn) -> VehiculoOut:
        self._validar_estado_inicial(datos.estadoRecurso)
        if self.repository.existe_patente(datos.patente):
            raise PatenteDuplicada(f"Ya existe un vehículo con patente {datos.patente}.")

        recurso = Resource(
            name=datos.nombreRecurso,
            fecha_ingreso=date.today(),
            estado_recurso=datos.estadoRecurso.value,
            peso=datos.peso,
        )

        vehiculo = Vehiculo(
            patente=datos.patente,
            capacidad=datos.capacidad,
            modelo=datos.modelo,
            tipo_vehiculo=datos.tipoVehiculo,
            año=datos.anio,
            ubicacion=datos.ubicacion,
            ultima_mantencion=datos.ultimaMantencion,
            ancho=datos.ancho,
            largo=datos.largo,
            altura=datos.altura,
        )

        try:
            self.repository.guardar_recurso(recurso, vehiculo)
        except IntegrityError as error:
            # Dos registros simultáneos pueden pasar la revisión de arriba; la restricción
            # única de la base es la que deja entrar solo a uno.
            raise PatenteDuplicada(f"Ya existe un vehículo con patente {datos.patente}.") from error

        return self._a_vehiculo_out(recurso, vehiculo)

    @staticmethod
    def _a_vehiculo_out(recurso: Resource, vehiculo: Vehiculo) -> VehiculoOut:
        return VehiculoOut(
            idRecurso=recurso.id,
            nombreRecurso=recurso.name,
            fechaIngreso=recurso.fecha_ingreso,
            estadoRecurso=recurso.estado_recurso,
            peso=recurso.peso,
            patente=vehiculo.patente,
            capacidad=vehiculo.capacidad,
            modelo=vehiculo.modelo,
            tipoVehiculo=vehiculo.tipo_vehiculo,
            anio=vehiculo.año,
            ubicacion=vehiculo.ubicacion,
            ultimaMantencion=vehiculo.ultima_mantencion,
            ancho=vehiculo.ancho,
            largo=vehiculo.largo,
            altura=vehiculo.altura,
        )

    @staticmethod
    def _validar_estado_inicial(estado: ResourceStatus) -> None:
        if estado not in ESTADOS_INICIALES:
            permitidos = ", ".join(sorted(e.value for e in ESTADOS_INICIALES))
            raise EstadoInicialInvalido(
                f"Un recurso nuevo no puede registrarse como {estado.value}. "
                f"Estados permitidos: {permitidos}."
            )
