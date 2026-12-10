"""Recorre la demo de D en una base SQLite temporal, con los services reales de A, B, C y E.

No toca PostgreSQL: crea las tablas en un archivo demo.db dentro de la carpeta que se indique.
Sirve para comprobar, antes de presentar, que la integración y el seed funcionan juntos.

Uso, desde la raíz del repositorio:
    PYTHONPATH=src .venv/bin/python scripts/probar_demo.py /tmp scripts/seed_presentacion.py

Cada línea dice OK o MAL según el código HTTP esperado.
"""

import importlib.util
import os
import sys

BASE = sys.argv[1]
SEED = sys.argv[2]
os.environ["DATABASE_URL"] = f"sqlite:///{BASE}/demo.db"
if os.path.exists(f"{BASE}/demo.db"):
    os.remove(f"{BASE}/demo.db")

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from crisisops.core.database import Base, engine  # noqa: E402
from crisisops.main import app  # noqa: E402

Base.metadata.create_all(engine)

spec = importlib.util.spec_from_file_location("seed", SEED)
seed = importlib.util.module_from_spec(spec)
spec.loader.exec_module(seed)
seed.main()
seed.main()  # segunda vez: no debe duplicar
with engine.connect() as c:
    for tabla in ["emergencies", "recursos", "skills", "responders"]:
        print(tabla, c.execute(text(f"SELECT count(*) FROM {tabla}")).scalar())

cli = TestClient(app)
H = {"X-Actor": "ana.coord"}
V = "/api/v1/operations"


def paso(n, metodo, url, esperado, **kw):
    r = getattr(cli, metodo)(url, headers=H, **kw)
    ok = "OK " if r.status_code == esperado else "MAL"
    print(f"{ok} {n:>3} {metodo.upper()} {url} -> {r.status_code} (esperado {esperado})")
    if r.status_code != esperado:
        print("     ", r.text[:300])
    return r.json() if r.content else None


def estado_b(id_):
    return cli.get(f"/api/v1/resources/{id_}").json().get("estadoRecurso")


def estado_c():
    with engine.connect() as c:
        return c.execute(
            text("SELECT id, responder_id, mission_id, status FROM personnel_assignments")
        ).all()


paso(
    1, "post", V, 201, json={"emergency_id": 1, "name": "Incendio cerro norte", "priority": "HIGH"}
)
paso(2, "post", V, 409, json={"emergency_id": 3, "name": "x" * 5, "priority": "HIGH"})
paso("2b", "post", V, 409, json={"emergency_id": 2, "name": "x" * 5, "priority": "HIGH"})
paso(3, "post", V, 422, json={"emergency_id": 99, "name": "x" * 5, "priority": "HIGH"})
ventana = {"planned_start_at": "2026-12-10T10:00:00Z", "planned_end_at": "2026-12-10T14:00:00Z"}
paso(
    5,
    "post",
    f"{V}/1/missions",
    201,
    json={"name": "Abastecer agua", "priority": "HIGH", **ventana},
)
paso(
    6,
    "post",
    f"{V}/missions/1/requirements",
    201,
    json={"type": "RESOURCE", "resource_type": "VEHICULO", "quantity": 1},
)
paso(
    7,
    "post",
    f"{V}/missions/1/requirements",
    201,
    json={"type": "PERSONNEL", "profile": "DRIVER", "quantity": 1},
)
paso(
    "7b",
    "post",
    f"{V}/missions/1/requirements",
    201,
    json={"type": "PERSONNEL", "profile": "PARAMEDIC", "quantity": 1},
)
paso(
    8,
    "post",
    f"{V}/missions/1/requirements",
    422,
    json={"type": "PERSONNEL", "profile": "ASTRONAUTA", "quantity": 1},
)
paso(9, "post", f"{V}/missions/1/prepare", 409)
print("     disponibilidad:", paso(10, "get", f"{V}/missions/1/availability", 200))
paso(11, "post", f"{V}/missions/1/reserve", 201)
print("     B camion 1:", estado_b(1), "| C:", estado_c())
paso(12, "post", f"{V}/missions/1/prepare", 200)
paso(
    13,
    "patch",
    f"{V}/missions/1/priority",
    200,
    json={"priority": "CRITICAL", "reason": "Cambio el viento"},
)
# misión 2 compite por el único camión aljibe: hay dos vehículos, así que pide 2
paso("m2", "post", f"{V}/1/missions", 201, json={"name": "Segunda", "priority": "LOW", **ventana})
paso(
    "m2r",
    "post",
    f"{V}/missions/2/requirements",
    201,
    json={"type": "RESOURCE", "resource_type": "VEHICULO", "quantity": 2},
)
paso("m2x", "post", f"{V}/missions/2/reserve", 409)
print("     B tras 409:", estado_b(1), estado_b(2))
paso(14, "post", f"{V}/missions/1/dispatch", 200)
print("     B camion 1:", estado_b(1), "| C:", estado_c())
paso(15, "post", f"{V}/missions/1/start", 200)
print("     HU-09:", paso(16, "get", f"{V}/missions/1", 200))
paso(17, "post", f"{V}/missions/1/complete", 200)
print("     B camion 1:", estado_b(1), "| C:", estado_c())
log = paso(18, "get", f"{V}/1/log", 200)
print("     bitácora:", [(e["event_type"], e["actor"]) for e in log])
# cancelar una misión reservada y HU-10
paso("c1", "post", f"{V}/1/missions", 201, json={"name": "Tercera", "priority": "LOW", **ventana})
paso(
    "c2",
    "post",
    f"{V}/missions/3/requirements",
    201,
    json={"type": "PERSONNEL", "profile": "DRIVER", "quantity": 1},
)
paso("c3", "post", f"{V}/missions/3/reserve", 201)
paso("c4", "post", f"{V}/missions/3/cancel", 200, json={})
print("     C tras cancelar:", estado_c())
