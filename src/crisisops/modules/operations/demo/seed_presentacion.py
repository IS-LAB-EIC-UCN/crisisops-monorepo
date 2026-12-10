"""Datos de prueba para la presentación del módulo de Operaciones (Grupo D).

Crea lo que A, B y C necesitan para recorrer las 10 HU de D en Swagger:

- A: una emergencia ACTIVE (para crear operaciones), una VALIDATED y una CLOSED
  (para mostrar el 409).
- B: dos vehículos y un implemento, todos DISPONIBLE.
- C: las competencias DRIVER, PARAMEDIC y FIREFIGHTER, cuatro personas con su
  competencia, certificación vigente y un turno que cubre todo diciembre y enero.

Se puede correr varias veces: lo que ya existe no se vuelve a crear.

Uso, desde la raíz del repositorio y con DATABASE_URL apuntando a la base de la demo:
    PYTHONPATH=src .venv/bin/python -m crisisops.modules.operations.demo.seed_presentacion
"""

from datetime import UTC, date, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from crisisops.core.database import engine
from crisisops.modules.emergencies.enums import EmergencyStatus, EmergencyType
from crisisops.modules.emergencies.models import Emergency
from crisisops.modules.personnel.models import (
    Certification,
    Responder,
    ResponderSkill,
    Shift,
    Skill,
)
from crisisops.modules.resources.models import Resource, Vehiculo, implementos

# Fechas fijas: la disponibilidad no depende de la hora en que se cargan los datos.
TURNO_INICIO = datetime(2026, 12, 1, 0, 0, tzinfo=UTC)
TURNO_FIN = datetime(2027, 1, 31, 23, 59, tzinfo=UTC)
CERTIFICACION_DESDE = datetime(2026, 1, 1, tzinfo=UTC)
CERTIFICACION_HASTA = datetime(2027, 12, 31, tzinfo=UTC)

EMERGENCIAS = [
    ("Incendio cerro norte", EmergencyType.FIRE, EmergencyStatus.ACTIVE),
    ("Inundación sector bajo", EmergencyType.FLODD, EmergencyStatus.VALIDATED),
    ("Accidente ruta 5 (cerrada)", EmergencyType.MAJOR_ACCIDENT, EmergencyStatus.CLOSED),
]

# (nombre, patente, tipo de vehículo, capacidad)
VEHICULOS = [
    ("Camion aljibe", "ABCD12", "CAMION_ALJIBE", 3),
    ("Camioneta de apoyo", "EFGH34", "CAMIONETA", 5),
]

# (nombre, tipo de implemento)
IMPLEMENTOS = [("Motobomba", "MOTOBOMBA")]

# (código, nombre, requiere certificación)
COMPETENCIAS = [
    ("DRIVER", "Conductor", True),
    ("PARAMEDIC", "Paramédico", True),
    ("FIREFIGHTER", "Bombero", False),
]

# (nombre, placa, competencia)
PERSONAS = [
    ("Ana Rojas", "D-001", "DRIVER"),
    ("Luis Pérez", "D-002", "DRIVER"),
    ("Carla Muñoz", "D-003", "PARAMEDIC"),
    ("Pedro Soto", "D-004", "FIREFIGHTER"),
]


def crear_emergencias(s: Session) -> dict[str, int]:
    ids = {}
    for titulo, tipo, estado in EMERGENCIAS:
        emergencia = s.scalar(select(Emergency).where(Emergency.title == titulo))
        if emergencia is None:
            emergencia = Emergency(
                title=titulo,
                type=tipo,
                status=estado,
                date_time=datetime.now(UTC),
                reported_by="seed",
            )
            s.add(emergencia)
            s.flush()
        ids[f"{titulo} ({estado.value})"] = emergencia.id
    return ids


def crear_recurso(s: Session, nombre: str, peso: float) -> Resource:
    recurso = Resource(
        name=nombre, fecha_ingreso=date(2026, 1, 15), estado_recurso="DISPONIBLE", peso=peso
    )
    s.add(recurso)
    s.flush()
    return recurso


def crear_recursos(s: Session) -> dict[str, int]:
    ids = {}
    for nombre, patente, tipo, capacidad in VEHICULOS:
        vehiculo = s.scalar(select(Vehiculo).where(Vehiculo.patente == patente))
        if vehiculo is None:
            recurso = crear_recurso(s, nombre, 9000)
            vehiculo = Vehiculo(
                id_recursos=recurso.id,
                patente=patente,
                capacidad=capacidad,
                modelo="FH",
                tipo_vehiculo=tipo,
                año=2020,
                ubicacion="Base central",
                ultima_mantencion=date(2026, 11, 1),
                ancho=2.5,
                largo=8,
                altura=3,
            )
            s.add(vehiculo)
            s.flush()
        ids[f"{nombre} (VEHICULO)"] = vehiculo.id_recursos
    for nombre, tipo in IMPLEMENTOS:
        existente = s.scalar(
            select(Resource)
            .join(implementos, implementos.id_recursos == Resource.id)
            .where(Resource.name == nombre)
        )
        if existente is None:
            existente = crear_recurso(s, nombre, 80)
            s.add(
                implementos(
                    id_recursos=existente.id,
                    tipo_implemento=tipo,
                    año=2022,
                    tipo_uso="Bombeo de agua",
                    estado_fisico="Bueno",
                )
            )
            s.flush()
        ids[f"{nombre} (IMPLEMENTO)"] = existente.id
    return ids


def crear_personal(s: Session) -> dict[str, int]:
    requiere = {}
    for codigo, nombre, con_certificacion in COMPETENCIAS:
        if s.scalar(select(Skill).where(Skill.code == codigo)) is None:
            s.add(Skill(code=codigo, name=nombre, requires_certification=con_certificacion))
        requiere[codigo] = con_certificacion
    s.flush()

    ids = {}
    for nombre, placa, competencia in PERSONAS:
        persona = s.scalar(select(Responder).where(Responder.badge_number == placa))
        if persona is None:
            persona = Responder(name=nombre, badge_number=placa, role=competencia, is_active=True)
            s.add(persona)
            s.flush()
            s.add(ResponderSkill(responder_id=persona.id, skill_code=competencia))
            if requiere[competencia]:
                s.add(
                    Certification(
                        responder_id=persona.id,
                        skill_code=competencia,
                        issued_at=CERTIFICACION_DESDE,
                        expires_at=CERTIFICACION_HASTA,
                    )
                )
            s.add(Shift(responder_id=persona.id, start_time=TURNO_INICIO, end_time=TURNO_FIN))
            s.flush()
        ids[f"{nombre} ({competencia})"] = persona.id
    return ids


def main() -> None:
    with Session(engine) as s:
        grupos = {
            "Emergencias (A)": crear_emergencias(s),
            "Recursos (B)": crear_recursos(s),
            "Personal (C)": crear_personal(s),
        }
        s.commit()
    for grupo, ids in grupos.items():
        print(grupo)
        for nombre, id_ in ids.items():
            print(f"  {id_:>3}  {nombre}")
    print("Turnos de personal: 2026-12-01 a 2027-01-31 (UTC).")


if __name__ == "__main__":
    main()
