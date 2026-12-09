from collections.abc import Callable
from datetime import date
from functools import partial

from fastapi import HTTPException, status

from crisisops.modules.resources.integrations import validar_certificacion_en_grupo_c
from crisisops.modules.resources.models import Resource, Vehiculo, implementos
from crisisops.modules.resources.repository import ResourcesRepository
from crisisops.modules.resources.schemas import (
    ImplementoIn,
    ImplementoOut,
    ResourceBaseOut,
    ResourceDetailOut,
    ResourceType,
    ValidacionCertificacionIn,
    ValidacionCertificacionOut,
    VehiculoOut,
    ReservaRecursoOut,
    ResourceStatus
)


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
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Recurso con id {id_recurso} no encontrado.",
            )
        implemento = self.repository.obtener_implemento(id_recurso)
        if implemento is not None:
            return self._a_implemento_out(recurso, implemento)
        vehiculo = self.repository.obtener_vehiculo(id_recurso)
        if vehiculo is not None:
            return self._a_vehiculo_out(recurso, vehiculo)
        return ResourceBaseOut.model_validate(recurso)

    def registrar_implemento(self, datos: ImplementoIn) -> ImplementoOut:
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

        self.repository.guardar_implemento(recurso, implemento)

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

    def reservar_recurso(self, id_recurso: int) -> ReservaRecursoOut:
            recurso = self.repository.obtener_por_id_con_bloqueo(id_recurso)
            if not recurso:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Recurso con id {id_recurso} no encontrado.",
                )

            if recurso.estado_recurso != ResourceStatus.DISPONIBLE.value:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=(
                        f"El recurso {id_recurso} no está disponible para reservar "
                        f"(estado actual: {recurso.estado_recurso})."
                    ),
                )

            estado_anterior = recurso.estado_recurso
            try:
                recurso_actualizado = self.repository.actualizar_estado_recurso(
                    recurso, ResourceStatus.RESERVED.value
                )
            except Exception as error:
                raise HTTPException(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    detail="Error interno al confirmar la reserva; operación revertida.",
                ) from error

            return ReservaRecursoOut(
                idRecurso=recurso_actualizado.id,
                nombreRecurso=recurso_actualizado.name,
                estadoAnterior=estado_anterior,
                estadoRecurso=recurso_actualizado.estado_recurso,
                mensaje="Recurso reservado exitosamente.",
            )
