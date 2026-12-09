from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from crisisops.modules.resources.models import Resource, Vehiculo, implementos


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

    def guardar_implemento(self, recurso: Resource, implemento: implementos) -> Resource:
        self.db.add(recurso)
        self.db.flush()
        implemento.id_recursos = recurso.id
        self.db.add(implemento)
        self.db.commit()
        self.db.refresh(recurso)
        self.db.refresh(implemento)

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
