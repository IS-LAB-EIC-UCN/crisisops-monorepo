# Pruebas del módulo operations (Grupo D)

Hay un archivo por HU, que lleva el número en el nombre (`test_hu04_reservation.py` es de HU-04), y uno general para los cambios en otros grupos. Son 146 casos en total. En el código del módulo pasa lo mismo: los archivos `huNN_*` son de esa HU, y los compartidos (`dependencies.py`, `exceptions.py`, `integrations.py`, los routers) marcan con un comentario la HU de cada parte.

```bash
PYTHONPATH=src .venv/bin/python -m pytest tests/operations
```

## Qué prueba cada archivo

| Archivo | HU | Casos | Rutas | Qué revisa |
|---|---|---|---|---|
| `test_hu01_operation.py` | HU-01 Crear una operación | 16 | `POST /operations` | Solo se crea si A dice que la emergencia está ACTIVE; la consulta a A y sus errores; nada se guarda si se rechaza |
| `test_hu02_mission.py` | HU-02 Misiones con requisitos | 11 | `POST /operations/{id}/missions`, `POST /missions/{id}/requirements` | La misión nace PLANNED con su horario; los requisitos se validan contra los catálogos de B y C |
| `test_hu03_availability.py` | HU-03 Verificar la disponibilidad | 14 | `GET /missions/{id}/availability` | Cuánto hay disponible por requisito y por qué no se puede reservar; no cuenta dos veces lo mismo ni ofrece lo que D ya usa; no guarda nada |
| `test_hu04_reservation.py` | HU-04 Reserva todo o nada | 14 | `POST /missions/{id}/reserve` | Si falla B o C, se libera lo ya reservado y no se guarda nada |
| `test_hu05_lifecycle.py` | HU-05 Pasar a READY | 9 | `POST /missions/{id}/prepare` | Solo pasa a READY si está PLANNED y con todo cubierto; fuera de PLANNED no se agregan requisitos |
| `test_hu06_dispatch.py` | HU-06 Despachar | 11 | `POST /missions/{id}/dispatch` | Confirma en B y C y deja la misión DISPATCHED; si algo falla, revierte lo confirmado; vuelve a revisar la emergencia en A |
| `test_hu07_closure.py` | HU-07 Cancelar, iniciar y completar | 15 | `POST /missions/{id}/cancel`, `/start`, `/complete` | Qué estados se pueden cerrar; motivo obligatorio para cancelar algo despachado; cancelar libera en C y completar cierra en C |
| `test_hu08_operation_logs.py` | HU-08 Bitácora | 12 | `GET /operations/{id}/log` | Cada cambio deja su evento con actor y motivo; lo rechazado no deja evento; hora en UTC; el actor sale de la cabecera `X-Actor` |
| `test_hu09_mission_status.py` | HU-09 Estado de las misiones | 7 | `GET /operations/{id}/missions` | Un requisito muestra solo las asignaciones activas y si está cubierto; filtro por estado |
| `test_hu10_readjustment.py` | HU-10 Reajustar asignaciones | 15 | `PATCH /missions/{id}/priority`, `POST /missions/{id}/assignments/{kind}/{id}/release` | El cambio de prioridad exige motivo; liberar una asignación en READY devuelve la misión a PLANNED; no libera dos veces ni de otra misión |
| `test_integrations.py` | Contratos con B y C | 22 | (no son rutas) | Qué método de B y C se llama en cada paso, la sesión aparte, y que liberar se pueda repetir |

Las rutas de la tabla van bajo `/api/v1/operations`.

## Cómo está ordenado cada archivo

Cada archivo va de lo más simple a lo más amplio:

1. Reglas (`validar_*`, `motivo_*`, `elegir_*`): funciones sin dependencias, probadas con `parametrize` y un caso por camino distinto.
2. Service: el repositorio y los otros grupos son `Mock`. Se revisa qué se guarda, qué se confirma (`commit`) y qué se deshace (`rollback` y compensación).
3. API: el service se cambia por un `Mock` con `api_con_servicio` (en `conftest.py`) y se revisa el código HTTP de cada error.

Todas siguen el formato preparar, actuar y revisar, separados por una línea en blanco.

## `conftest.py`

| Fixture | Para qué |
|---|---|
| `api_con_servicio` | Cliente HTTP con el service de D cambiado por un `Mock`, sin base de datos |
| `mision` | Una misión mínima para armar respuestas de la API |
