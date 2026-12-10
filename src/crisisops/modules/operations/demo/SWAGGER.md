# Demo en Swagger: todo el proceso, paso a paso

Antes de empezar, la app tiene que estar corriendo con la base recién cargada (ver `PASOS.md`, sección "Limpiar todo y levantar de 0"). Así los ids parten en 1 y coinciden con los de esta guía. `probar_demo.py` hace exactamente estos mismos pasos, y todos dan el código esperado.

## Cómo se usa Swagger

1. Abrir http://localhost:8000/docs.
2. Buscar el endpoint en el grupo **"Grupo D - Operaciones y despacho"** (los de B están en "Grupo B" y los de A en "Grupo A").
3. **Try it out**, completar los campos y **Execute**.
4. Mirar el **Code** de la respuesta (201, 409…) y el **Response body**.

Cada endpoint de D tiene el campo `X-Actor` (cabecera). Conviene escribir siempre `ana.coord`: es el nombre que aparece después en la bitácora. Si se deja vacío, queda `system`.

En las rutas, `{operation_id}` y `{mission_id}` son campos que Swagger muestra aparte. Aquí van con su valor puesto, por ejemplo `/missions/1/reserve` es `mission_id = 1`.

## Lo que ya cargó el seed

| Grupo | Id | Qué es | Estado |
|---|---|---|---|
| A | 1 | Incendio cerro norte | ACTIVE |
| A | 2 | Inundación sector bajo | VALIDATED |
| A | 3 | Accidente ruta 5 (cerrada) | CLOSED |
| B | 1 | Camión aljibe (VEHICULO) | DISPONIBLE |
| B | 2 | Camioneta de apoyo (VEHICULO) | DISPONIBLE |
| B | 3 | Motobomba (IMPLEMENTO) | DISPONIBLE |
| C | 1, 2 | Ana Rojas, Luis Pérez (DRIVER) | con turno |
| C | 3 | Carla Muñoz (PARAMEDIC) | con turno |
| C | 4 | Pedro Soto (FIREFIGHTER) | con turno |

Los turnos van del 1-12-2026 al 31-01-2027. Toda misión de esta guía usa el horario del 10-12-2026, de 10:00 a 14:00 UTC.

---

## HU-01 · Crear la operación

**Paso 1.** `POST /api/v1/operations`. Debe dar **201** y crear la operación 1.
```json
{"emergency_id": 1, "name": "Incendio cerro norte", "priority": "HIGH"}
```

**Paso 2.** El mismo endpoint, con la emergencia CLOSED. Debe dar **409**.
```json
{"emergency_id": 3, "name": "Incendio cerro norte", "priority": "HIGH"}
```

**Paso 2b.** Con la emergencia VALIDATED, que tampoco alcanza: **409**.
```json
{"emergency_id": 2, "name": "Incendio cerro norte", "priority": "HIGH"}
```

**Paso 3.** Con una emergencia que no existe: **422**.
```json
{"emergency_id": 99, "name": "Incendio cerro norte", "priority": "HIGH"}
```

`GET /api/v1/operations/1` devuelve la operación (200); con `/operations/99`, **404**.

## Mirar B antes de reservar

**Paso 4.** `GET /api/v1/resources/disponibles` (grupo B), con `tipo = VEHICULO`. Debe dar **200**, con el camión 1 y la camioneta 2.

## HU-02 · Misión y requisitos

**Paso 5.** `POST /api/v1/operations/1/missions`. Debe dar **201** y crear la misión 1, en PLANNED.
```json
{
  "name": "Abastecer agua",
  "priority": "HIGH",
  "planned_start_at": "2026-12-10T10:00:00Z",
  "planned_end_at": "2026-12-10T14:00:00Z"
}
```

**Pasos 6, 7 y 7b.** `POST /api/v1/operations/missions/1/requirements`, una vez con cada body. Cada uno debe dar **201**.
```json
{"type": "RESOURCE", "resource_type": "VEHICULO", "quantity": 1}
```
```json
{"type": "PERSONNEL", "profile": "DRIVER", "quantity": 1}
```
```json
{"type": "PERSONNEL", "profile": "PARAMEDIC", "quantity": 1}
```

**Paso 8.** El mismo endpoint, con un perfil que C no tiene: **422**.
```json
{"type": "PERSONNEL", "profile": "ASTRONAUTA", "quantity": 1}
```
Otros 422 para mostrar: `"quantity": 0`, o `"resource_type": "HELICOPTERO"` (B solo tiene VEHICULO e IMPLEMENTO).

## HU-05 (antes de reservar) · Todavía no está lista

**Paso 9.** `POST /api/v1/operations/missions/1/prepare`, sin body. Debe dar **409**: el detalle dice qué falta cubrir.

## HU-03 · Consultar la disponibilidad

**Paso 10.** `GET /api/v1/operations/missions/1/availability`. Debe dar **200**.
- `ready_to_reserve: true`.
- Por cada requisito: `required_quantity`, `available_quantity` e `is_available`.
- No reserva nada: se puede comprobar repitiendo el paso 4.

## HU-04 · Reservar todo o nada

**Paso 11.** `POST /api/v1/operations/missions/1/reserve`, sin body. Debe dar **201**.
- Responde con 3 asignaciones RESERVED: 1 RESOURCE y 2 PERSONNEL.
- En las de personal, `external_ref` es el id de la asignación en C.
- En B: `GET /api/v1/resources/1` muestra `estadoRecurso: "RESERVED"`.

## HU-05 · Pasar a READY

**Paso 12.** `POST /api/v1/operations/missions/1/prepare`. Debe dar **200**, con `status: "READY"`.

## HU-10 · Cambiar la prioridad

**Paso 13.** `PATCH /api/v1/operations/missions/1/priority`. Debe dar **200**, con `priority: "CRITICAL"`.
```json
{"priority": "CRITICAL", "reason": "Cambio el viento"}
```

## HU-04 · Caso rechazado: no alcanza y no queda nada

Sirve para mostrar el "todo o nada". El camión 1 ya está reservado, y esta misión pide **dos** vehículos.

**Paso m2.** `POST /api/v1/operations/1/missions`: **201**, misión 2.
```json
{
  "name": "Segunda",
  "priority": "LOW",
  "planned_start_at": "2026-12-10T10:00:00Z",
  "planned_end_at": "2026-12-10T14:00:00Z"
}
```

**Paso m2r.** `POST /api/v1/operations/missions/2/requirements`: **201**.
```json
{"type": "RESOURCE", "resource_type": "VEHICULO", "quantity": 2}
```

**Opcional.** `GET /api/v1/operations/missions/2/availability`: **200**, con `ready_to_reserve: false` y el motivo.

**Paso m2x.** `POST /api/v1/operations/missions/2/reserve`: **409**.
- Después, `GET /api/v1/resources/2` sigue en **DISPONIBLE**. D alcanzó a reservar la camioneta, pero la soltó al ver que no le alcanzaba.

## HU-06 · Despachar

**Paso 14.** `POST /api/v1/operations/missions/1/dispatch`. Debe dar **200**, con `status: "DISPATCHED"`.
- Antes de confirmar, D le vuelve a preguntar a A si la emergencia sigue ACTIVE.
- En B: `GET /api/v1/resources/1` queda en **DEPLOYED**. En C, la asignación pasa a ACTIVE (se ve con la consulta SQL del final).

## HU-07 · Iniciar

**Paso 15.** `POST /api/v1/operations/missions/1/start`. Debe dar **200**, con `status: "IN_PROGRESS"`.

## HU-09 · Ver el estado

**Paso 16.** `GET /api/v1/operations/missions/1`. Debe dar **200**.
- Cada requisito trae sus `assignments` activas y `covered: true`.

`GET /api/v1/operations/1/missions` lista todas las misiones de la operación, y se puede filtrar con `status`, por ejemplo `READY`. Un estado inválido da **422**.

## HU-07 · Completar

**Paso 17.** `POST /api/v1/operations/missions/1/complete`. Debe dar **200**, con `status: "COMPLETED"`.
- En B: `GET /api/v1/resources/1` vuelve a **DISPONIBLE**. En C, la asignación queda COMPLETED.

## HU-08 · Bitácora

**Paso 18.** `GET /api/v1/operations/1/log`. Debe dar **200**, con todos los eventos en orden, el actor `ana.coord`, y el estado anterior y el nuevo:

`OPERATION_CREATED`, `MISSION_CREATED`, `MISSION_REQUIREMENT_ADDED`, `MISSION_RESERVED`, `MISSION_READY`, `MISSION_PRIORITY_CHANGED`, `MISSION_DISPATCHED`, `MISSION_STARTED`, `MISSION_COMPLETED`…

Los pasos que dieron 409 o 422 no aparecen: una acción rechazada no deja evento.

## HU-07 · Cancelar una misión reservada

**Paso c1.** `POST /api/v1/operations/1/missions`: **201**, misión 3.
```json
{
  "name": "Tercera",
  "priority": "LOW",
  "planned_start_at": "2026-12-10T10:00:00Z",
  "planned_end_at": "2026-12-10T14:00:00Z"
}
```

**Paso c2.** `POST /api/v1/operations/missions/3/requirements`: **201**.
```json
{"type": "PERSONNEL", "profile": "DRIVER", "quantity": 1}
```

**Paso c3.** `POST /api/v1/operations/missions/3/reserve`: **201**.

**Paso c4.** `POST /api/v1/operations/missions/3/cancel`: **200**, con `status: "CANCELLED"`. La asignación en C queda CANCELLED.
```json
{}
```
Como la misión no había salido a terreno, el motivo es opcional. En una misión DISPATCHED o IN_PROGRESS, cancelar sin motivo da **422**, y con motivo se manda así:
```json
{"reason": "Se controló el incendio"}
```

**Paso c5.** `POST /api/v1/operations/missions/3/reserve`: **409**, porque una misión cancelada ya no acepta nada.

**Paso c6.** `GET /api/v1/operations/1/missions` con `status = CANCELLED`: **200**, solo la misión 3.

## HU-10 · Liberar una asignación suelta

**Paso r1.** `POST /api/v1/operations/1/missions`: **201**, misión 4.
```json
{
  "name": "Cuarta",
  "priority": "LOW",
  "planned_start_at": "2026-12-10T10:00:00Z",
  "planned_end_at": "2026-12-10T14:00:00Z"
}
```

**Paso r2.** `POST /api/v1/operations/missions/4/requirements`: **201**.
```json
{"type": "RESOURCE", "resource_type": "VEHICULO", "quantity": 1}
```

**Paso r3.** `POST /api/v1/operations/missions/4/reserve`: **201**. La respuesta trae el `id` de la asignación; en una base recién cargada es **2**.

**Paso r4.** `POST /api/v1/operations/missions/4/prepare`: **200**, READY.

**Paso r5.** `POST /api/v1/operations/missions/4/assignments/RESOURCE/2/release`, con `kind = RESOURCE` y `assignment_id = 2`. Debe dar **200**.
- La misión **vuelve a PLANNED**, porque ya no está todo cubierto.
- En B, el camión queda DISPONIBLE.

**Paso r6.** Repetir el paso r5: **409**, porque ya estaba liberada.

---

## Ver lo que quedó en la base

En otra terminal, desde la raíz del repo. C no tiene un GET de asignaciones, así que su lado se ve con SQL:

```bash
docker exec crisisops-monorepo-db-1 psql -U crisisops -d crisisops_demo -c "SELECT id, name, status, priority FROM missions ORDER BY id"
```
```bash
docker exec crisisops-monorepo-db-1 psql -U crisisops -d crisisops_demo -c "SELECT id, name, estado_recurso FROM recursos ORDER BY id"
```
```bash
docker exec crisisops-monorepo-db-1 psql -U crisisops -d crisisops_demo -c "SELECT id, responder_id, mission_id, status FROM personnel_assignments ORDER BY id"
```
```bash
docker exec crisisops-monorepo-db-1 psql -U crisisops -d crisisops_demo -c "SELECT event_type, actor, previous_status, new_status, reason FROM operation_logs ORDER BY id"
```

## Si algo no da lo esperado

| Pasa esto | Por qué | Qué hacer |
|---|---|---|
| Los ids no coinciden | La base ya tenía datos | Levantar de 0 (`PASOS.md`) o usar los ids que devuelve cada respuesta |
| El paso 10 no encuentra personal | El horario está fuera de los turnos | Usar fechas entre el 1-12-2026 y el 31-01-2027 |
| 422 al crear una misión | El término no es posterior al inicio, o la fecha está mal escrita | Copiar el JSON tal cual |
| 409 al reservar la misión 1 | Ya se reservó antes | Seguir con `prepare`, o levantar de 0 |
| 409 "sin horario" | La misión se creó sin `planned_start_at` o `planned_end_at` | Crear otra misión con horario |
