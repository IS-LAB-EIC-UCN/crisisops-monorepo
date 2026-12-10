# Demo de Operaciones (Grupo D): qué hacer y por qué

La rama `gD/presentacion-final` es develop con la integración de B y C, más esta carpeta `demo/` dentro del módulo de Operaciones:

| Archivo | Qué hace |
|---|---|
| `seed_presentacion.py` | Carga en la base los datos de A, B y C que la demo necesita. Se puede correr varias veces sin duplicar nada. |
| `probar_demo.py` | Recorre la demo entera en una base SQLite temporal y marca cada paso con OK o MAL. No toca PostgreSQL. |
| `PASOS.md` | Este archivo. |
| `SWAGGER.md` | Cada paso de la demo en Swagger, con el JSON para copiar y el código esperado. |

Todo queda dentro de `modules/operations`, así que la rama respeta el alcance de D. No lleva PR: es solo para presentar.

## Limpiar todo y levantar de 0

Un solo comando, desde la raíz del repositorio. Enciende la base, espera a que acepte conexiones, borra `crisisops_demo` (aunque la app la tenga abierta), la crea vacía, aplica las migraciones, carga el seed y levanta la app. Al final queda Swagger en http://localhost:8000/docs con los ids partiendo en 1. Los pasos 3 a 8 de más abajo explican cada parte.

```bash
docker start crisisops-monorepo-db-1 && until docker exec crisisops-monorepo-db-1 pg_isready -U crisisops -q; do sleep 1; done && docker exec crisisops-monorepo-db-1 psql -U crisisops -d postgres -c "DROP DATABASE IF EXISTS crisisops_demo WITH (FORCE)" -c "CREATE DATABASE crisisops_demo" && export DATABASE_URL=postgresql+psycopg://crisisops:crisisops@localhost:5432/crisisops_demo PYTHONPATH=src && .venv/bin/alembic upgrade heads && .venv/bin/python -m crisisops.modules.operations.demo.seed_presentacion && .venv/bin/python -m uvicorn crisisops.main:app --reload
```

Si la app ya estaba corriendo en otra terminal, primero hay que detenerla con `Ctrl+C`, porque el puerto 8000 queda ocupado.

## Por qué se armó así

- **Por qué un seed.** Para recorrer las 10 HU hacen falta datos de otros grupos que no se pueden crear por la API: A no tiene cómo pasar una emergencia a ACTIVE, y C no tiene rutas para cargar turnos ni certificaciones. El seed los inserta directo en sus tablas, una sola vez y antes de la demo.
- **Por qué fechas fijas.** Los turnos van del 1 de diciembre de 2026 al 31 de enero de 2027 y las certificaciones vencen a fines de 2027. Así la disponibilidad no depende de la hora en que se cargaron los datos. Cualquier misión con horario dentro de ese rango encuentra personal.
- **Por qué se puede repetir.** Antes de crear algo, el seed busca si ya existe (por título, patente, código o placa). Correrlo dos veces no duplica nada.
- **Por qué dos vehículos.** Con un solo camión no se puede mostrar que una segunda misión que pide dos vehículos recibe 409, ni que D suelta el que alcanzó a reservar.
- **Por qué una base aparte (`crisisops_demo`).** Para no mezclar la demo con la base de siempre (`crisisops`) y poder borrarla al terminar sin perder nada.
- **Por qué probar primero en SQLite.** `probar_demo.py` hace en segundos lo mismo que se va a mostrar en Swagger, con los services reales de A, B, C y E. Si dice OK en todo, la demo funciona.

Lo que crea el seed (en una base vacía, los ids parten en 1):

| Grupo | Datos | Ids |
|---|---|---|
| A | Emergencias "Incendio cerro norte" (ACTIVE), "Inundación sector bajo" (VALIDATED) y "Accidente ruta 5" (CLOSED) | 1, 2, 3 |
| B | Camión aljibe y camioneta de apoyo (VEHICULO), y motobomba (IMPLEMENTO), todos DISPONIBLE | 1, 2, 3 |
| C | Competencias DRIVER y PARAMEDIC (piden certificación) y FIREFIGHTER (no la pide) | |
| C | Ana Rojas y Luis Pérez (DRIVER), Carla Muñoz (PARAMEDIC) y Pedro Soto (FIREFIGHTER) | 1, 2, 3, 4 |

## Antes de la demo

Todo se corre desde la raíz del repositorio, en la rama `gD/presentacion-final`.

**1. Bajar la rama** (solo si se está en otro computador o en otra rama).

```bash
git fetch origin
```
```bash
git switch gD/presentacion-final
```

**2. Comprobar que todo funciona, sin tocar la base.** Crea `demo.db` en la carpeta temporal del sistema, carga el seed ahí y recorre la demo. Todas las líneas tienen que decir OK y la última, "Todo OK.". Se corre con `-m` porque los scripts son parte del paquete `crisisops`.

```bash
PYTHONPATH=src .venv/bin/python -m crisisops.modules.operations.demo.probar_demo
```

Las líneas "B camion 1" y "C:" muestran el estado afuera: el camión pasa por RESERVED, DEPLOYED y DISPONIBLE, y la asignación en C pasa por RESERVED, ACTIVE y COMPLETED (o queda CANCELLED si se cancela).

**3. Encender PostgreSQL.** Levanta el contenedor de la base. Revisen el nombre con `docker ps -a`; aquí es `crisisops-monorepo-db-1`.

```bash
docker start crisisops-monorepo-db-1
```

**4. Crear la base de la demo desde cero.** El primer comando borra `crisisops_demo` si quedó de una demo anterior; el segundo la crea vacía. Hay que partir de cero porque una base vieja puede tener otros ids o estar migrada con una rama que ya no existe, y entonces Alembic falla.

```bash
docker exec crisisops-monorepo-db-1 psql -U crisisops -d postgres -c "DROP DATABASE IF EXISTS crisisops_demo"
```
```bash
docker exec crisisops-monorepo-db-1 psql -U crisisops -d postgres -c "CREATE DATABASE crisisops_demo"
```

**5. Apuntar la app a esa base.** `DATABASE_URL` le dice a la app, a Alembic y al seed qué base usar. `PYTHONPATH=src` les permite encontrar el paquete `crisisops`. Vale solo para esa terminal: si se abre otra, hay que repetirlo.

```bash
export DATABASE_URL=postgresql+psycopg://crisisops:crisisops@localhost:5432/crisisops_demo PYTHONPATH=src
```

**6. Crear las tablas.** Alembic aplica todas las migraciones. Va `heads`, en plural, porque develop tiene dos ramas de migraciones en paralelo (la de D y una de A), y con `head` en singular Alembic no sabría cuál elegir.

```bash
.venv/bin/alembic upgrade heads
```

**7. Cargar los datos.** Al terminar imprime los ids de cada cosa creada.

```bash
.venv/bin/python -m crisisops.modules.operations.demo.seed_presentacion
```

**8. Levantar la app.** `--reload` la reinicia sola si se cambia un archivo, por si en la defensa piden un cambio pequeño.

```bash
.venv/bin/python -m uvicorn crisisops.main:app --reload
```

**9. Abrir Swagger** en http://localhost:8000/docs y seguir `SWAGGER.md`, que trae cada paso con su JSON. En la cabecera `X-Actor` se puede poner un nombre (por ejemplo `ana.coord`) para que salga en la bitácora.

## Ver en la base lo que pasó

En otra terminal, con la app corriendo:

```bash
docker exec crisisops-monorepo-db-1 psql -U crisisops -d crisisops_demo -c "SELECT id, name, status, priority FROM missions"
```
```bash
docker exec crisisops-monorepo-db-1 psql -U crisisops -d crisisops_demo -c "SELECT event_type, actor, previous_status, new_status, reason FROM operation_logs ORDER BY id"
```
```bash
docker exec crisisops-monorepo-db-1 psql -U crisisops -d crisisops_demo -c "SELECT id, name, estado_recurso FROM recursos"
```
```bash
docker exec crisisops-monorepo-db-1 psql -U crisisops -d crisisops_demo -c "SELECT id, responder_id, mission_id, status FROM personnel_assignments"
```

Las dos últimas muestran el lado de B y de C: el estado del camión y la asignación del conductor, con el id de la misión de D.

## Al terminar

`Ctrl+C` detiene la app. Después se borra la base de la demo:

```bash
docker exec crisisops-monorepo-db-1 psql -U crisisops -d postgres -c "DROP DATABASE crisisops_demo"
```

## Si algo falla

| Mensaje | Qué pasa | Qué hacer |
|---|---|---|
| `database "crisisops_demo" already exists` | Quedó de una demo anterior | Paso 4: el `DROP DATABASE IF EXISTS` la borra primero |
| `Can't locate revision ...` | La base se migró con una rama que ya no existe | Paso 4: borrarla y crearla de nuevo |
| `connection refused` en el puerto 5432 | El contenedor está apagado | Paso 3 |
| `ModuleNotFoundError: crisisops` | Falta `PYTHONPATH=src` en esta terminal | Paso 5 |
| `address already in use` en el puerto 8000 | Ya hay otra app corriendo | Cerrarla con `Ctrl+C` en su terminal |
| La disponibilidad no encuentra personal | El horario de la misión está fuera de los turnos | Usar un horario entre el 1-12-2026 y el 31-01-2027 |
| Los ids no parten en 1 | La base tenía datos | Paso 4, o usar los ids que imprime el seed |
