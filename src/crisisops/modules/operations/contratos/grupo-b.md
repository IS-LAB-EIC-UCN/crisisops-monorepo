# Contrato con Grupo B (Recursos)

D consulta el catálogo y los recursos disponibles de B, y cambia el estado de los recursos que asigna a sus misiones.

## Consultas (con la sesión de D)

| Función de D | Qué usa de B | Para qué | HU de D |
|---|---|---|---|
| `get_resource_types_from_group_b()` | El enum `ResourceType` | Validar el tipo de un requisito de recurso | HU-02 |
| `get_available_resources_from_group_b(db, tipo)` | `ResourcesService.listar_recursos_disponibles(tipo)` | Ver qué recursos `DISPONIBLE` hay de ese tipo | HU-03, HU-04 |

## Cambios de estado (con una sesión aparte)

| Función de D | Qué llama en B | Cambio en B | HU de D |
|---|---|---|---|
| `reserve_resource_in_group_b(db, id)` | `ResourcesRepository.cambiar_estado(id, "DISPONIBLE", "RESERVED")` | DISPONIBLE → RESERVED | HU-04 |
| `deploy_resource_in_group_b(db, id)` | `ResourcesService.desplegar(id)` | RESERVED → DEPLOYED | HU-06 |
| `undo_deploy_resource_in_group_b(db, id)` | `ResourcesService.deshacer_despliegue(id)` | DEPLOYED → RESERVED | HU-06, si el despacho falla |
| `release_resource_in_group_b(db, id)` | `ResourcesService.liberar(id)` | RESERVED o DEPLOYED → DISPONIBLE | HU-04 si la reserva falla, HU-07, HU-10 |

B hace `commit` o `rollback` en cada cambio. Si D le pasara su propia sesión, B confirmaría o descartaría lo que D lleva a medias y soltaría el bloqueo de reservas. Por eso cada cambio en B abre una sesión aparte sobre la misma base.

El service de B no tiene un método `reservar`. D usa `cambiar_estado` del repositorio de B, que solo cambia el recurso si sigue `DISPONIBLE`. Es la misma regla de la transición "reservar" de B, y si otro pedido tomó el recurso antes, la reserva de D se rechaza.

Liberar se puede repetir. Si B responde `TransicionNoPermitida` (el recurso ya no está reservado ni desplegado) o `RecursoNoEncontrado`, D lo toma como ya liberado, así que un cierre que se cayó a medias se puede reintentar.

D libera sin pedir mantenimiento. Mandar un recurso a mantenimiento lo decide el despachador en `POST /resources/{id}/liberar`.

## Errores

| Qué pasa en B | Qué responde D |
|---|---|
| Al reservar, el recurso ya no está `DISPONIBLE` | 409 `ReservationRejected`, y se deshace todo lo reservado |
| Al desplegar, B lo rechaza | 409 `ConfirmationRejected`, y se revierte el despacho |
| Falla la base de B | 503 `ReservationServiceUnavailable`, `ConfirmationUnavailable`, `ReleaseUnavailable`, `AvailabilityUnavailable` o `CatalogUnavailable`, según el paso |

## Lo que se guarda

`mission_resource_assignments.resource_id` guarda el id del recurso, sin FK. B no guarda a qué misión pertenece cada recurso; ese vínculo queda en D, y por eso D solo libera los recursos de sus propias asignaciones.
