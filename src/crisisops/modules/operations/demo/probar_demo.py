"""Recorre la demo de D en una base SQLite temporal, con los services reales de A, B, C y E.

No toca PostgreSQL: crea las tablas en un archivo demo.db dentro de la carpeta indicada
(por defecto, la carpeta temporal del sistema), carga el seed y hace los mismos pasos que
la demo en Swagger. Cada línea dice OK o MAL según el código HTTP esperado.

Uso, desde la raíz del repositorio:
    PYTHONPATH=src .venv/bin/python -m crisisops.modules.operations.demo.probar_demo
"""

import os
import sys
import tempfile

V = "/api/v1/operations"
ACTOR = {"X-Actor": "ana.coord"}
HORARIO = {"planned_start_at": "2026-12-10T10:00:00Z", "planned_end_at": "2026-12-10T14:00:00Z"}
RECURSO = {"type": "RESOURCE", "resource_type": "VEHICULO"}
PERSONAL = {"type": "PERSONNEL"}


def main(carpeta: str) -> int:
    # La base se elige antes de importar la app, porque el engine se crea al importarla.
    archivo = os.path.join(carpeta, "demo.db")
    if os.path.exists(archivo):
        os.remove(archivo)
    os.environ["DATABASE_URL"] = f"sqlite:///{archivo}"

    from fastapi.testclient import TestClient
    from sqlalchemy import text

    from crisisops.core.database import Base, engine
    from crisisops.main import app
    from crisisops.modules.operations.demo import seed_presentacion

    Base.metadata.create_all(engine)
    seed_presentacion.main()
    seed_presentacion.main()  # la segunda vez no debe duplicar nada
    with engine.connect() as conexion:
        for tabla in ["emergencies", "recursos", "skills", "responders"]:
            print(tabla, conexion.execute(text(f"SELECT count(*) FROM {tabla}")).scalar())

    cliente = TestClient(app)
    fallas = 0

    def paso(n, metodo, url, esperado, **datos):
        nonlocal fallas
        respuesta = getattr(cliente, metodo)(url, headers=ACTOR, **datos)
        bien = respuesta.status_code == esperado
        fallas += not bien
        print(
            f"{'OK ' if bien else 'MAL'} {n:>3} {metodo.upper()} {url} "
            f"-> {respuesta.status_code} (esperado {esperado})"
        )
        if not bien:
            print("     ", respuesta.text[:300])
        return respuesta.json() if respuesta.content else None

    def estado_b(id_recurso):
        return cliente.get(f"/api/v1/resources/{id_recurso}").json().get("estadoRecurso")

    def estado_c():
        with engine.connect() as conexion:
            consulta = "SELECT id, responder_id, mission_id, status FROM personnel_assignments"
            return conexion.execute(text(consulta)).all()

    operacion = {"name": "Incendio cerro norte", "priority": "HIGH"}
    paso(1, "post", V, 201, json={"emergency_id": 1, **operacion})
    paso(2, "post", V, 409, json={"emergency_id": 3, **operacion})
    paso("2b", "post", V, 409, json={"emergency_id": 2, **operacion})
    paso(3, "post", V, 422, json={"emergency_id": 99, **operacion})
    paso(4, "get", "/api/v1/resources/disponibles?tipo=VEHICULO", 200)

    mision = {"name": "Abastecer agua", "priority": "HIGH", **HORARIO}
    paso(5, "post", f"{V}/1/missions", 201, json=mision)
    requisitos = f"{V}/missions/1/requirements"
    paso(6, "post", requisitos, 201, json={**RECURSO, "quantity": 1})
    paso(7, "post", requisitos, 201, json={**PERSONAL, "profile": "DRIVER", "quantity": 1})
    paso("7b", "post", requisitos, 201, json={**PERSONAL, "profile": "PARAMEDIC", "quantity": 1})
    paso(8, "post", requisitos, 422, json={**PERSONAL, "profile": "ASTRONAUTA", "quantity": 1})
    paso(9, "post", f"{V}/missions/1/prepare", 409)
    print("     disponibilidad:", paso(10, "get", f"{V}/missions/1/availability", 200))
    paso(11, "post", f"{V}/missions/1/reserve", 201)
    print("     B camion 1:", estado_b(1), "| C:", estado_c())
    paso(12, "post", f"{V}/missions/1/prepare", 200)
    prioridad = {"priority": "CRITICAL", "reason": "Cambio el viento"}
    paso(13, "patch", f"{V}/missions/1/priority", 200, json=prioridad)

    # La misión 2 pide dos vehículos, pero el camión ya está reservado: 409 y no queda nada.
    paso(
        "m2", "post", f"{V}/1/missions", 201, json={"name": "Segunda", "priority": "LOW", **HORARIO}
    )
    paso("m2r", "post", f"{V}/missions/2/requirements", 201, json={**RECURSO, "quantity": 2})
    paso("m2x", "post", f"{V}/missions/2/reserve", 409)
    print("     B tras el 409:", estado_b(1), estado_b(2))

    paso(14, "post", f"{V}/missions/1/dispatch", 200)
    print("     B camion 1:", estado_b(1), "| C:", estado_c())
    paso(15, "post", f"{V}/missions/1/start", 200)
    print("     HU-09:", paso(16, "get", f"{V}/missions/1", 200))
    paso(17, "post", f"{V}/missions/1/complete", 200)
    print("     B camion 1:", estado_b(1), "| C:", estado_c())
    bitacora = paso(18, "get", f"{V}/1/log", 200)
    print("     bitácora:", [(evento["event_type"], evento["actor"]) for evento in bitacora])

    # Cancelar una misión reservada deja la asignación de C en CANCELLED.
    paso(
        "c1", "post", f"{V}/1/missions", 201, json={"name": "Tercera", "priority": "LOW", **HORARIO}
    )
    paso(
        "c2",
        "post",
        f"{V}/missions/3/requirements",
        201,
        json={**PERSONAL, "profile": "DRIVER", "quantity": 1},
    )
    paso("c3", "post", f"{V}/missions/3/reserve", 201)
    paso("c4", "post", f"{V}/missions/3/cancel", 200, json={})
    print("     C tras cancelar:", estado_c())
    paso("c5", "post", f"{V}/missions/3/reserve", 409)
    paso("c6", "get", f"{V}/1/missions?status=CANCELLED", 200)

    # HU-10: liberar una asignación de una misión READY la devuelve a PLANNED.
    paso(
        "r1", "post", f"{V}/1/missions", 201, json={"name": "Cuarta", "priority": "LOW", **HORARIO}
    )
    paso("r2", "post", f"{V}/missions/4/requirements", 201, json={**RECURSO, "quantity": 1})
    paso("r3", "post", f"{V}/missions/4/reserve", 201)
    paso("r4", "post", f"{V}/missions/4/prepare", 200)
    liberada = paso("r5", "post", f"{V}/missions/4/assignments/RESOURCE/2/release", 200)
    print("     tras liberar:", liberada and liberada["status"], "| B camion 1:", estado_b(1))
    paso("r6", "post", f"{V}/missions/4/assignments/RESOURCE/2/release", 409)

    print("Todo OK." if fallas == 0 else f"{fallas} paso(s) con MAL.")
    return 1 if fallas else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else tempfile.gettempdir()))
