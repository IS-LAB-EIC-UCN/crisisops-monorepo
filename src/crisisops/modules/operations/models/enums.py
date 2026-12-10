"""Estados de misiones y asignaciones. General: lo usan varias HU."""

from enum import StrEnum

from sqlalchemy import Enum as SAEnum


class MissionStatus(StrEnum):  # General: HU-02 y HU-05 a HU-07
    """Estados de una misión. Toda misión nace en PLANNED."""

    PLANNED = "PLANNED"
    READY = "READY"
    DISPATCHED = "DISPATCHED"
    IN_PROGRESS = "IN_PROGRESS"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"


class AssignmentStatus(StrEnum):  # General: HU-04, HU-06, HU-07 y HU-10
    """Estados de una asignación. Nace RESERVED; se confirma al despachar."""

    RESERVED = "RESERVED"
    CONFIRMED = "CONFIRMED"
    RELEASED = "RELEASED"


def enum_column(enum_type: type[StrEnum]) -> SAEnum:  # General
    """Columna de texto que solo acepta los valores del enum."""
    return SAEnum(enum_type, native_enum=False, length=20, validate_strings=True)
