"""Modelos ORM propiedad de este módulo.

Regla: este archivo no debe importar modelos ORM de otros módulos sin una
decisión arquitectónica común documentada.
"""

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import JSON, DateTime, ForeignKey, String, Text
from sqlalchemy import Enum as SAEnum
from sqlalchemy.orm import Mapped, mapped_column

from crisisops.core.database import Base
from crisisops.modules.emergencies.enums import AuditAction, EmergencyStatus, EmergencyType, Role
from crisisops.shared.enums import Severity


def _utcnow() -> datetime:
    return datetime.now(UTC)

'''
SAEnum convierte entre el valor del enum en python y el texto guardado en la base de datos, 
asi al leer se obtiene el enum y no un String suelto.
SAENum también se encarga de convertir los valores recuperador de la base de datos 
al tipo definido en /models/emergency/enums.
native_enum=False guarda el valr como Varchar en vez de usar el tipo ENUM de POstgreSQL.
'''
def _enum_column(enum_cls: type, length: int):
    return SAEnum(
        enum_cls,
        native_enum=False,
        length=length,
        validate_strings=True)

class Emergency(Base):
    __tablename__ = "emergencies"

    id: Mapped[int] = mapped_column(primary_key=True)
    #Tipo de emergencia, con valores estandarizados en EmergencyType

    type: Mapped[EmergencyType] = mapped_column(
        _enum_column(EmergencyType,30), 
        nullable = False)
    
    #Titulo de la emergencia para tener una primera proximación de la emergencia
    title: Mapped[str | None] = mapped_column(
        String(150), 
        nullable = True)

    #detalles del tipo de emergencia, en el caso que el type anterior sea "OTHER", 
    # por lo que se debe indicar que tipo de emergencia es.
    type_detail: Mapped[str | None] = mapped_column(
        String(200), 
        nullable = True)
    
    #Descripción detallada de la emergencia
    description : Mapped[str | None] = mapped_column(
        Text, 
        nullable = True)

    #Locación de la emergencia
    location_description: Mapped[str | None] = mapped_column(
        String(250), 
        nullable = True)

    #Status de la emergencia, los valores que pueden tomar estan estandarizados 
    # en la clase EmergencyStatus
    status: Mapped[EmergencyStatus] = mapped_column(
        _enum_column(EmergencyStatus, 20), 
        nullable = False, 
        default = EmergencyStatus.REPORTED)
    
    #Severidad
    severity : Mapped[Severity | None] = mapped_column(
        _enum_column(Severity,30), 
        nullable = True)

    #Fecha y hora en que ocurrió la emergencia, informada por quien la reporta.
    date_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable = False)
    
    #Quien es el que reporta. Sirve para la trazabilidad. como la creación de 
    #una tabla Usuarios requiere la coordinación de los demas modulos, por ahora 
    #utilizamos reported_by (un string).
    reported_by: Mapped[str] = mapped_column(
        String(120), 
        nullable = False)

    #Fecha de creación para llevar trazabilidad.
    created_at: Mapped[datetime] =  mapped_column(
        DateTime(timezone=True), 
        default = _utcnow, 
        nullable = False)

    #Fecha que indica la ultima actualización
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), 
        default =_utcnow, 
        onupdate = _utcnow, 
        nullable = False)
    
#Tabla para la trazabilidad de una emergencia
class EmergencyAuditLog(Base):

    __tablename__ = "emergency_audit_logs"

    id: Mapped[int] = mapped_column(primary_key=True)

    #Foreign Key que referencia a la emergencia auditada
    emergency_id: Mapped[int] = mapped_column(
        ForeignKey("emergencies.id"), 
        nullable=False,
        index=True)

    #Acción realizada sobre la emergencia
    action: Mapped[AuditAction] = mapped_column(
        _enum_column(AuditAction,30),
        nullable=False
    )

    #Valor de la cabecera X-Actor
    actor: Mapped[str] = mapped_column(
        String(120),
        nullable=False)
    actor_role: Mapped[Role] = mapped_column(
        _enum_column(Role, 20),
        nullable=False
    )
    
    #fecha de modificación
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default = _utcnow,
        nullable=False
    )

    #Status previo
    previous_status: Mapped[EmergencyStatus | None] = mapped_column(
        _enum_column(EmergencyStatus, 20),
        nullable= True
    )

    #Status actual
    new_status: Mapped[EmergencyStatus | None] = mapped_column(
        _enum_column(EmergencyStatus, 20),
        nullable= True
    )

    reason: Mapped[str | None] = mapped_column(
        Text,
        nullable= True
    )

    changes: Mapped[dict[str, Any] | None]= mapped_column(
        JSON,
        nullable=True
    )


class EmergencyAffectedZone(Base):
    __tablename__ = "emergency_affected_zones"

    id: Mapped[int] = mapped_column(primary_key=True)

    emergency_id: Mapped[int] = mapped_column(
        ForeignKey("emergencies.id"),
        nullable=False,
        index=True,
    )

    name: Mapped[str] = mapped_column(
        String(120),
        nullable=False,
    )

    description: Mapped[str | None] = mapped_column(
        String(250),
        nullable=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=_utcnow,
        nullable=False,
    )
