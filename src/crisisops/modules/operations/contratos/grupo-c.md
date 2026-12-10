# Contrato con Grupo C (Personal)

D consulta las competencias y las personas elegibles de C, y crea y cambia de estado las asignaciones de personal de sus misiones.

## Consultas (con la sesión de D)

| Función de D | Qué usa de C | Para qué | HU de D |
|---|---|---|---|
| `get_personnel_profiles_from_group_c(db)` | Los códigos de la tabla `skills` (modelo `Skill`, solo lectura) | Validar el perfil de un requisito de personal | HU-02 |
| `get_eligible_responders_from_group_c(db, skills, inicio, fin)` | `PersonnelService.get_eligible_responders(...)` | Ver quién puede ir en ese horario | HU-03, HU-04 |

C no tiene un método para listar sus competencias, así que D lee los códigos con su modelo, sin modificar nada.

## Asignaciones (con una sesión aparte)

| Función de D | Qué llama en C | Estado en C | HU de D |
|---|---|---|---|
| `create_assignment_in_group_c(db, persona, misión, inicio, fin)` | `create_assignment(...)` y después `change_assignment_status(id, RESERVED)` | RESERVED | HU-04 |
| `confirm_assignment_in_group_c(db, id)` | `change_assignment_status(id, ACTIVE)` | ACTIVE | HU-06 |
| `undo_confirm_assignment_in_group_c(db, id)` | `change_assignment_status(id, RESERVED)` | RESERVED | HU-06, si el despacho falla |
| `release_assignment_in_group_c(db, id)` | `change_assignment_status(id, CANCELLED)` | CANCELLED | HU-04 si la reserva falla, HU-07 al cancelar, HU-10 |
| `complete_assignment_in_group_c(db, id)` | `change_assignment_status(id, COMPLETED)` | COMPLETED | HU-07 al completar |

C hace `commit` en cada cambio. Con la sesión de D confirmaría lo que D lleva a medias y soltaría el bloqueo de reservas, así que cada cambio en C usa una sesión aparte.

C crea las asignaciones como ACTIVE y D las pasa a RESERVED enseguida. Si ese segundo paso falla, D cancela la asignación en C para que la persona no quede ocupada.

El id de la asignación de C se guarda en `mission_personnel_assignments.external_ref`, y con ese id D confirma, revierte, cancela o completa.

Liberar y completar se pueden repetir: si C ya no tiene la asignación (`PersonnelNotFoundError`), no queda nada que soltar y D sigue sin error.

C cuenta RESERVED y ACTIVE como ocupada, así que una persona reservada por D no aparece como elegible para otra misión en ese horario.

## Errores

| Qué pasa en C | Qué responde D |
|---|---|
| Al crear, C rechaza a la persona (choque de horario, datos inválidos) | 409 `ReservationRejected`, y se deshace todo lo reservado |
| Al confirmar, C lo rechaza | 409 `ConfirmationRejected`, y se revierte el despacho |
| El perfil no está en `skills` | 422 `InvalidCatalogItem` |
| Falla la base de C | 503 `ReservationServiceUnavailable`, `ConfirmationUnavailable`, `ReleaseUnavailable`, `AvailabilityUnavailable` o `CatalogUnavailable`, según el paso |

## Lo que se guarda

| Columna | Qué guarda |
|---|---|
| `mission_personnel_assignments.responder_id` | El id de la persona en C, sin FK |
| `mission_personnel_requirements.profile` | El código de la competencia, sin FK |
| `personnel_assignments.mission_id` (tabla de C) | El id de la misión de D |
