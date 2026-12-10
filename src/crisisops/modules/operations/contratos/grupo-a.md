# Contrato con Grupo A (Emergencias)

D solo lee de A y no cambia nada en sus tablas.

## Qué usa D

| Función de D (`integrations.py`) | Qué llama en A | Para qué | HU de D |
|---|---|---|---|
| `get_emergency_status_from_group_a(db, emergency_id)` | `EmergenciesService(db).get_or_raise(id)` | Saber si la emergencia existe y en qué estado está | HU-01, HU-06 |

La función devuelve el estado como texto (`"ACTIVE"`, `"VALIDATED"`, `"CLOSED"`, ...) y devuelve `None` si A lanza `EmergencyNotFound`. Usa la misma sesión de D, porque solo lee.

## Regla que aplica D

En HU-01 la operación se crea solo si la emergencia está `ACTIVE`. En HU-06 D vuelve a preguntar antes de despachar, y si la emergencia ya no está `ACTIVE` no despacha.

## Errores

| Qué pasa en A | Qué responde D |
|---|---|
| La emergencia no existe | 422 `EmergencyNotFound` |
| Existe, pero no está `ACTIVE` | 409 `EmergencyNotActive` |
| Falla la base de A (`SQLAlchemyError`) | 503 `EmergencyUnavailable` |

## Lo que se guarda

`operations.emergency_id` guarda el id de la emergencia, sin FK. En el proyecto cada módulo es dueño de sus tablas y referencia a los demás por id.
