from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from crisisops.modules.resources.models import (
    Resource,
    Vehiculo,
    historial_mantenimiento,
    implementos,
)


class ResourcesRepository:

    def __init__(self, db: Session) -> None:
        self.db = db

    def obtener_disponibles(
        self,
        tipo: str | None = None,
        capacidad_minima: int | None = None,
    ) -> list[tuple[Resource, Vehiculo | None, implementos | None]]:
        query = (
            select(Resource, Vehiculo, implementos)
            .outerjoin(Vehiculo, Resource.id == Vehiculo.id_recursos)
            .outerjoin(implementos, Resource.id == implementos.id_recursos)
            .where(Resource.estado_recurso == "DISPONIBLE")
        )

        if tipo:
            tipo_upper = tipo.upper()
            if tipo_upper == "VEHICULO":
                query = query.where(Vehiculo.id_recursos.is_not(None))
            elif tipo_upper == "IMPLEMENTO":
                query = query.where(implementos.id_recursos.is_not(None))

        if capacidad_minima is not None:
            query = query.where(Vehiculo.capacidad >= capacidad_minima)

        return [
            (recurso, vehiculo, implemento)
            for recurso, vehiculo, implemento in self.db.execute(query).all()
        ]

    def obtener_por_estado(
        self,
        estado: str | None = None,
    ) -> list[tuple[Resource, Vehiculo | None, implementos | None]]:
        query = (
            select(Resource, Vehiculo, implementos)
            .outerjoin(Vehiculo, Resource.id == Vehiculo.id_recursos)
            .outerjoin(implementos, Resource.id == implementos.id_recursos)
        )

        if estado is not None:
            query = query.where(Resource.estado_recurso == estado)

        return [
            (recurso, vehiculo, implemento)
            for recurso, vehiculo, implemento in self.db.execute(query).all()
        ]

    def obtener_todos(self, tipo: str | None = None) -> list[Any]:
        query = select(Resource)

        if tipo:
            tipo_upper = tipo.upper()
            if tipo_upper == "VEHICULO":
                query = query.join(Vehiculo, Resource.id == Vehiculo.id_recursos)
            elif tipo_upper == "IMPLEMENTO":
                query = query.join(implementos, Resource.id == implementos.id_recursos)

        return list(self.db.scalars(query).all())

    def obtener_por_id(self, id_recurso: int) -> Any | None:
        return self.db.get(Resource, id_recurso)

    def guardar_recurso(self, recurso: Resource, ficha: implementos | Vehiculo) -> Resource:
        try:
            self.db.add(recurso)
            self.db.flush()
            ficha.id_recursos = recurso.id
            self.db.add(ficha)
            self.db.commit()
        except SQLAlchemyError:
            self.db.rollback()
            raise
        self.db.refresh(recurso)
        self.db.refresh(ficha)

        return recurso

    def obtener_implemento(self, id_recurso: int) -> implementos | None:
        return self.db.get(implementos, id_recurso)

    def obtener_vehiculo(self, id_recurso: int) -> Vehiculo | None:
        return self.db.get(Vehiculo, id_recurso)

    def obtener_por_id_con_bloqueo(self, id_recurso: int) -> Resource | None:
        stmt = (
            select(Resource)
            .where(Resource.id == id_recurso)
            .with_for_update()
        )
        return self.db.scalar(stmt)

    def actualizar_estado_recurso(self, recurso: Resource, nuevo_estado: str) -> Resource:
        try:
            recurso.estado_recurso = nuevo_estado
            self.db.add(recurso)
            self.db.commit()
            self.db.refresh(recurso)
            return recurso
        except SQLAlchemyError:
            self.db.rollback()
            raise

    def obtener_tipos_registrados(self) -> list[str]:
        tipos: list[str] = []
        if self.db.scalar(select(implementos.id_recursos).limit(1)) is not None:
            tipos.append("IMPLEMENTO")
        if self.db.scalar(select(Vehiculo.id_recursos).limit(1)) is not None:
            tipos.append("VEHICULO")
        return tipos

    def existe_patente(self, patente: str) -> bool:
        consulta = select(Vehiculo.id_recursos).where(Vehiculo.patente == patente)
        return self.db.scalar(consulta) is not None

    def cambiar_estado(
        self,
        id_recurso: int,
        desde: str,
        hacia: str,
        descripcion: str | None = None,
    ) -> bool:
        # Solo actualiza si el recurso sigue en el estado leído; si otra petición
        # lo cambió antes, no se toca nada y se devuelve False. Con descripción, el
        # cambio queda en el historial en la misma transacción (HU-10).
        try:
            resultado = self.db.execute(
                update(Resource)
                .where(Resource.id == id_recurso, Resource.estado_recurso == desde)
                .values(estado_recurso=hacia)
            )
            if resultado.rowcount != 1:
                self.db.rollback()
                return False

            if descripcion is not None:
                self.db.add(
                    historial_mantenimiento(
                        id_recursos=id_recurso,
                        estado_anterior=desde,
                        estado_nuevo=hacia,
                        fecha_mantenimiento=datetime.now(UTC),
                        descripcion=descripcion,
                    )
                )
            self.db.commit()
        except SQLAlchemyError:
            self.db.rollback()
            raise
        return True
