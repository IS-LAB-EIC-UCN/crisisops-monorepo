# ADR-0001: Registro común del historial de auditoría

- Estado: Propuesta
- Fecha: 2026-12-09
- Responsables: Grupo E; revisión pendiente del Comité de Arquitectura

## Contexto

La HU13 requiere consultar cambios de distintas entidades y confirmar cada evento de auditoría
en la misma transacción que la operación que lo origina. Las tablas de emergencias y operaciones
ya mantienen registros propios, pero no existe un modelo reutilizable para los flujos de
evacuación.

## Alternativas consideradas

1. Crear una tabla de auditoría distinta por módulo.
2. Añadir una tabla común con referencias foráneas a cada entidad auditada.
3. Añadir una tabla común identificando la entidad por tipo e identificador, sin relaciones ORM
   entre módulos.

## Decisión

Crear `audit_logs` con `entity_type`, `entity_id`, `event_type`, `actor`, `previous_value`,
`new_value` y `occurred_at`. Los valores anterior y nuevo se guardan como JSON. El identificador
de entidad se almacena como texto y no se crean claves foráneas hacia tablas de otros módulos.
La tabla y su código viven en el módulo de evacuación (Grupo E). El endpoint de consulta será
`GET /api/v1/evacuation/audit/{entity_type}/{entity_id}` y devolverá el historial del más reciente al
más antiguo.

El servicio de auditoría usa la sesión de base de datos de la operación que lo invoca. No ejecuta
`commit` ni `rollback`; la operación propietaria confirma o deshace ambas escrituras juntas. Los
flujos que todavía no reciben un usuario registran el actor `system`.

## Justificación

La tabla genérica permite reutilizar el mismo contrato sin acoplar los modelos ORM entre módulos.
Compartir la sesión conserva la atomicidad requerida por HU13 y evita que una operación fallida
deje un evento persistido por separado.

## Consecuencias positivas

- Un formato común permite consultar y ordenar eventos de varias entidades.
- Las operaciones existentes controlan la transacción completa.
- No se agregan relaciones ORM cruzadas.

## Consecuencias negativas / trade-offs

- `entity_type` y `entity_id` no garantizan por sí solos que la entidad exista.
- Los registros de auditoría existentes de emergencias y operaciones permanecen separados.
- La migración y el contrato requieren revisión del Comité de Arquitectura antes de integrarse.
