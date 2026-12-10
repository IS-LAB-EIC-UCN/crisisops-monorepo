# Grupo B — Recursos y equipamiento

Este directorio es propiedad del **Grupo B**.

Estructura recomendada:

- `router.py`: recepción HTTP y traducción de errores.
- `service.py`: casos de uso y reglas de negocio.
- `repository.py`: persistencia.
- `models.py`: modelos ORM del dominio.
- `schemas.py`: contratos Pydantic.
- `exceptions.py`: errores de dominio, cada uno con su código HTTP.

No se debe implementar lógica de negocio de otros módulos aquí. La integración
se realiza mediante contratos explícitos.

## Cambios de estado

Los cambios de estado permitidos están en `TRANSICIONES` (`service.py`): para cada
acción, desde qué estados se puede hacer y a cuál lleva. Un cambio no permitido
responde 409 y no modifica el recurso.

Enviar a mantenimiento (`POST /resources/{id}/mantenimiento`), retornar a servicio
(`POST /resources/{id}/retorno-servicio`) y liberar con `requiereMantenimiento` dejan
un registro en `historial_mantenimiento` con el estado anterior, el nuevo, la fecha y
la acción. El registro y el cambio de estado se guardan juntos: si uno falla, no queda
ninguno.

## Uso desde Operaciones (Grupo D)

Operaciones cambia el estado de los recursos llamando a `ResourcesService`:

| Momento en Operaciones | Método | Cambio |
|---|---|---|
| Despachar una misión | `desplegar(id)` | RESERVED -> DEPLOYED |
| Revertir un despacho fallido | `deshacer_despliegue(id)` | DEPLOYED -> RESERVED |
| Cancelar o completar una misión, liberar una asignación o deshacer una reserva fallida | `liberar(id)` | RESERVED o DEPLOYED -> DISPONIBLE |
| Reservar | Aún no existe; el método y sus parámetros se definen en HU-02 (#103) | DISPONIBLE -> RESERVED |

- Cada método confirma su propio cambio: si falla, hace rollback. Por eso conviene llamarlo
  con una sesión aparte de la de Operaciones, por ejemplo
  `Session(db.get_bind(), expire_on_commit=False)`. Con la misma sesión, el `commit` de
  Recursos confirmaría, y su rollback descartaría, lo que Operaciones lleve a medias.
- Si el cambio no corresponde al estado actual, lanza `TransicionNoPermitida` (409) y no
  modifica nada. Al liberar, eso significa que el recurso ya no está reservado ni
  desplegado (está disponible, en mantenimiento o fuera de servicio): para Operaciones
  equivale a "ya liberado". Operaciones libera sin pedir mantenimiento; eso lo decide el
  despachador con `POST /resources/{id}/liberar`.
- Si el recurso no existe, lanza `RecursoNoEncontrado` (404). Al liberar no hay nada que
  liberar; al reservar o desplegar es un rechazo. No conviene devolverlo tal cual, porque
  parecería que la que no existe es la misión.
- Recursos todavía no sabe a qué misión pertenece cada recurso (HU-06 CA-03, depende de
  HU-02): `liberar` libera cualquier recurso reservado o desplegado. Es seguro mientras
  Operaciones libere solo los recursos de sus propias asignaciones.
- Los errores de la base de datos se propagan como `SQLAlchemyError`.
