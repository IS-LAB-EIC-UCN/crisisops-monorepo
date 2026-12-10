# Contrato con Grupo E (Evacuación)

La relación con E va en las dos direcciones, pero la que se usa es la de E hacia D.

## E usa a D

E crea una misión en D para una orden de evacuación, con `POST /api/v1/evacuation/evacuations/{orden_id}/mission`. Desde su `integrations.py` usa esto:

| Qué hace E | Qué usa de D |
|---|---|
| Ver de qué emergencia es una operación | `MissionsService(...).get_operation(operation_id)` |
| Crear la misión | `MissionsService(...).create_mission(operation_id, MissionCreate(name, priority))` |

La misión queda en PLANNED, con su evento `MISSION_CREATED` en la bitácora y el usuario de E como actor. E guarda el id de la misión en `evacuation_orders.mission_id`, sin FK.

E no manda horario. A la misión se le pueden agregar requisitos, pero su disponibilidad y su reserva responden 409 `MissingMissionWindow` hasta que tenga horario.

E arma el `MissionsService` sin el catálogo de C. Si con ese service se intentara agregar un requisito de personal, D responde 503 en vez de validar contra una lista vieja. E no agrega requisitos, así que hoy no le afecta.

E depende de clases internas de D (`MissionsService`, `MissionsRepository`, `MissionCreate`). Si cambian sus firmas, el código de E se rompe.

## D usa a E

| Función de D | Qué llama en E | Estado |
|---|---|---|
| `get_active_evacuation_orders_from_group_e(db)` | `SituacionService.listar_evacuaciones_vigentes(ACTIVE)` | Lista, pero ninguna HU de D la usa todavía |
